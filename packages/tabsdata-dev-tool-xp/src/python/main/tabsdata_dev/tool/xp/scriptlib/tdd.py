#
# Copyright 2026 Tabsdata Inc.
#
"""`tdd`, for an xp check script: every tdd tool, one function away.

    from tdd import listing, note, tdd

    versions = listing("table", "versions", "--proj", proj, ...)   # every row, paged
    tdd("pqt", "csv", "t.parquet", out=Path("t.csv"))
    note("1000000 rows, 3201 rows/s")   # the step's note in xp's progress line

`tdd` is a shell function and cannot be exec'd; `tdd-exe` is the executable
behind it, and xp puts it on the script's PATH. xp runs a python step with
`uv run --no-project --with REQ...` and this module's directory on its
PYTHONPATH, so it is there whatever the step asked for: standard library only,
so it works in any of them.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

__all__ = ["TddError", "listing", "note", "tdd"]

#: xp reads a stdout line so marked as the step's note (xp's actions.NOTE_MARK).
NOTE_MARK = "xp-note:"
#: The VIRTUAL_ENV xp started under (xp's state.STEP_VENV_ENV).
STEP_VENV_ENV = "_TDD_XP_VENV"


def _env() -> dict[str, str] | None:
    """The environment tdd-exe runs in: this one, with the VIRTUAL_ENV xp started
    under put back. `uv run --with` points VIRTUAL_ENV at the ephemeral env it
    made for the step, and the tdk launcher would take that for the user's venv.
    None (inherit) outside an xp step."""
    if STEP_VENV_ENV not in os.environ:
        return None
    env = dict(os.environ)
    venv = env[STEP_VENV_ENV]
    if venv:
        env["VIRTUAL_ENV"] = venv
    else:
        env.pop("VIRTUAL_ENV", None)
    return env


class TddError(RuntimeError):
    """A tdd command that failed, with what it said."""

    def __init__(self, args: tuple[str, ...], status: int, output: str):
        self.status = status
        self.output = output
        super().__init__(f"tdd {' '.join(args)} exited {status}:\n{output}")


def tdd(*args: str, out: Path | None = None, check: bool = True) -> str:
    """Run `tdd ARGS...` and return its stdout, or write it to `out` (and return
    it too). A failure raises TddError with what the command said -- or, with
    ``check=False``, returns its stdout anyway."""
    done = subprocess.run(
        ["tdd-exe", *args],
        check=False,
        capture_output=True,
        env=_env(),
        encoding="utf-8",
    )
    if done.returncode != 0 and check:
        raise TddError(args, done.returncode, done.stderr or done.stdout)
    if out is not None:
        Path(out).write_text(done.stdout, encoding="utf-8")
    return done.stdout


def listing(*args: str) -> list:
    """Every row of the tdk listing `tdk ARGS...`, in tdk's order.

    It asks for them all (``--max-result 0``, JSON). In an attended shell tdk
    prints the whole list. Under an agent (``CLAUDECODE``, ``TDK_AGENT``) it
    prints a page, ``{"items": [...], "truncated": bool, "next": cursor}``, cut
    to the agent's document size whatever ``--max-result`` says -- a table's
    hundreds of versions come back as the first hundred or so -- and ``next``
    continues it; this follows it to the end. A cut page with no cursor to go
    on, or one that brings nothing, raises TddError rather than pass a part
    for the whole."""
    rows: list = []
    cursor: str | None = None
    while True:
        command = ("tdk", *args, "--max-result", "0", "--format", "json")
        if cursor:
            command += ("--cursor", cursor)
        page = json.loads(tdd(*command) or "[]") or []
        if isinstance(page, list):
            return rows + page
        items = page.get("items") or []
        rows += items
        cursor = page.get("next")
        if not cursor and not page.get("truncated"):
            return rows
        if not cursor or not items:
            raise TddError(
                command,
                0,
                f"tdk cut the listing at {len(rows)} row(s) and gave no way on",
            )


def note(text: str) -> None:
    """Say `text` in the step's note -- the free column of xp's progress line,
    for a figure the pass or fail does not carry. One line; the last one said
    is the note. It does not decide the outcome: the exit code does."""
    print(f"{NOTE_MARK} {' '.join(str(text).split())}", flush=True)


if __name__ == "__main__":  # `python tdd.py ARGS...`: the same, from a shell
    sys.stdout.write(tdd(*sys.argv[1:]))
