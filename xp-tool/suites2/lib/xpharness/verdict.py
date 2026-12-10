#
# Copyright 2026 Tabsdata Inc.
#
"""The verdict: one row per check, and the python step that judges it.

Standard library only -- the step runs under ``uv run`` with no tabsdatak --
and imported by `area` for the statuses, so both sides spell them alike.

A verdict table's columns: ``name`` (the check), ``source`` (the module that
defines it), ``status`` and ``detail``. The statuses:

* ``ok``        -- the result is the expected one.
* ``failed``    -- it is not; ``detail`` says how.
* ``error``     -- the operation raised while the function built its result.
* ``known``     -- a known divergence (``Check(known=...)``) still diverges.
* ``fixed``     -- a known divergence now matches: it fails the lane, so the
                   catalog of divergences says only what is still true.
* ``unchecked`` -- the check runs but is not compared (``IGNORE``).
"""

from __future__ import annotations

import argparse
import json
import sys

OK = "ok"
FAILED = "failed"
ERROR = "error"
KNOWN = "known"
FIXED = "fixed"
UNCHECKED = "unchecked"
STATUSES = (OK, FAILED, ERROR, KNOWN, FIXED, UNCHECKED)
#: The statuses that fail a lane.
FAILING = (FAILED, ERROR, FIXED)
#: A detail is cut to this many characters: the step reads the failing rows
#: back through tdk, whose output an agent's run caps at 24 KiB.
DETAIL_MAX = 400
COLUMNS = ("name", "source", "status", "detail")


def summary(counts: dict[str, int]) -> str:
    """``57 ok, 2 known`` -- the statuses present, in `STATUSES` order."""
    return ", ".join(f"{counts[s]} {s}" for s in STATUSES if counts.get(s))


def judge(counts: dict[str, int], problems: list[dict], expected: int) -> list[str]:
    """What is wrong with a verdict: a failing check each, and a count that is
    not the number of checks the lane defines (a check that wrote no row is a
    check that did not run)."""
    lines = [
        f"{p['status']}: {p['name']} ({p['source']}): {p['detail']}" for p in problems
    ]
    total = sum(counts.values())
    if total != expected:
        lines.append(f"the verdict holds {total} check(s), the lane defines {expected}")
    unknown = sorted(set(counts) - set(STATUSES))
    if unknown:
        lines.append(f"unknown status(es) in the verdict: {', '.join(unknown)}")
    return lines


def _read(args: argparse.Namespace, sql: str) -> list[dict]:
    from tdd import tdd  # on a python step's path: xp's scriptlib

    profile = ["--profile", args.profile] if args.profile else []
    out = tdd(
        "tdk",
        "table",
        "data",
        "--proj",
        args.proj,
        "--coll",
        args.coll,
        "--name",
        args.table,
        "--sql",
        sql,
        "--len",
        "1000",
        "--format",
        "jsonb",
        *profile,
    )
    return list(json.loads(out).get("rows", []))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Judge a verdict table.")
    parser.add_argument("--proj", required=True)
    parser.add_argument("--coll", required=True)
    parser.add_argument("--table", required=True)
    parser.add_argument("--checks", type=int, required=True)
    parser.add_argument("--profile", default="")
    args = parser.parse_args(argv)

    from tdd import TddError, note

    try:
        counts = {
            str(r["status"]): int(r["n"])
            for r in _read(
                args, f"SELECT status, COUNT(*) AS n FROM {args.table} GROUP BY status"
            )
        }
        failing = ", ".join(f"'{s}'" for s in FAILING)
        problems = _read(
            args,
            f"SELECT name, source, status, detail FROM {args.table} "
            f"WHERE status IN ({failing}) ORDER BY name",
        )
    except TddError as exc:
        print(f"cannot read {args.coll}/{args.table}: {exc}", file=sys.stderr)
        return 1
    lines = judge(counts, problems, args.checks)
    note(summary(counts) or "no checks")
    for line in lines:
        print(line, file=sys.stderr)
    return 1 if lines else 0


if __name__ == "__main__":
    sys.exit(main())
