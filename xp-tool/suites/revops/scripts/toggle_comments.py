#
# Copyright 2026 Tabsdata Inc.
#

"""Re-register a suite's functions with a comment in their bodies, or without.

    toggle_comments.py SUITE PROJECT --state on|off [--profile NAME]

Every function the suite registers outside a ``sources`` collection is
registered again with ``tdk fn register --update``. ``on`` registers a copy of
the suite's ``functions/`` under the run's scratch dir (``XP_WORK_DIR``) where
each decorated function's body starts with one comment line; ``off`` registers
the suite's own files, as the functions stage did. A comment is the only
difference, so the update gives every function a new version that does the
same thing -- the change a live run is meant to cross, not a change in what it
computes. Publishers are left alone: updating the stream publisher would
restart its stream.
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import shutil
import sys
from pathlib import Path

from tdd import TddError, note, tdd  # on the path: xp runs a python step with it

COMMENT = "# xp: comment-only update -- this body is otherwise the registered one"
DECORATORS = {"transformer", "subscriber"}


def _targets(suite: list) -> list[tuple[str, str]]:
    """(collection, functionpath) for every function outside the sources."""
    sources = {
        c["name"]
        for stage in suite
        for c in stage.get("collections", [])
        if c.get("group") == "sources"
    }
    return [
        (f["collection"], f["functionpath"])
        for stage in suite
        for f in stage.get("functions", [])
        if f["collection"] not in sources
    ]


def _decorated(fn: ast.FunctionDef) -> bool:
    for d in fn.decorator_list:
        target = d.func if isinstance(d, ast.Call) else d
        name = target.attr if isinstance(target, ast.Attribute) else getattr(target, "id", "")
        if name in DECORATORS:
            return True
    return False


def comment_bodies(path: Path) -> int:
    """Insert COMMENT as the first line of every decorated function's body
    (after its docstring); returns how many it commented."""
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    tree = ast.parse(text)
    at: list[tuple[int, int]] = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and _decorated(node):
            first = node.body[0]
            is_doc = (
                isinstance(first, ast.Expr)
                and isinstance(first.value, ast.Constant)
                and isinstance(first.value.value, str)
            )
            line = first.end_lineno if is_doc else first.lineno - 1
            at.append((line, first.col_offset))
    for line, indent in sorted(at, reverse=True):
        lines.insert(line, " " * indent + COMMENT + "\n")
    path.write_text("".join(lines), encoding="utf-8", newline="")
    return len(at)


def _commented_copy(src: Path, dest: Path) -> int:
    shutil.rmtree(dest, ignore_errors=True)
    shutil.copytree(src, dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    return sum(comment_bodies(py) for py in sorted(dest.rglob("*.py")))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("suite", help="the suite file, relative to the suite's directory")
    ap.add_argument("project")
    ap.add_argument("--state", choices=["on", "off"], required=True)
    ap.add_argument("--profile", default="")
    args = ap.parse_args()
    profile = ["--profile", args.profile] if args.profile else []
    suite_dir = Path.cwd()  # xp runs a python step in the suite's directory
    suite = json.loads((suite_dir / args.suite).read_text(encoding="utf-8"))
    targets = _targets(suite)
    root = suite_dir
    if args.state == "on":
        root = Path(os.environ["XP_WORK_DIR"]) / "comments-on"
        commented = _commented_copy(suite_dir / "functions", root / "functions")
        print(f"commented {commented} function bodies under {root}")
    failed = []
    for coll, fpath in targets:
        try:
            tdd(
                "tdk", "fn", "register", "--update",
                "--proj", args.project, "--coll", coll,
                "--path", str(root / fpath), *profile,
            )
        except TddError as exc:
            print(f"{coll}/{fpath}: {exc}", file=sys.stderr)
            failed.append(f"{coll}/{fpath}")
    if failed:
        print(f"{len(failed)} of {len(targets)} function(s) not updated", file=sys.stderr)
        return 1
    note(f"{len(targets)} function(s) updated, comments {args.state}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
