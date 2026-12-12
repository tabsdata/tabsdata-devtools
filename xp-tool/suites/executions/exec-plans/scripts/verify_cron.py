#
# Copyright 2026 Tabsdata Inc.
#
"""Check that the cron lane's schedules fired, and what followed them did.

    verify_cron.py --proj P [--minutes N] [--profile NAME]

Waits up to ``--minutes`` (default 6) for the schedules to have worked, then
fails unless:

* ``cron_src/cron_chunk`` (``* * * * *``, 20 rows 5 a run) has at least 3
  versions, a minute or more apart, holding 5 rows each until the 20 are
  handed out and none after;
* ``cron_src/cron_rows`` (``*/2 * * * *``) has at least one;
* ``cron_src/cron_hourly`` (``@hourly``, run once by hand) has that one, and
  one more for each hour the run crossed;
* ``cron_ops/cron_checked`` (``TablesTrigger`` on cron_chunk) has at least 2
  versions, and every chunk from its first on has a version of it made by the
  same tick, holding the same rows. The tick before it may predate the
  transformer's registration, so nothing was there to trigger.

The lane's ``--keep`` is not needed: this step holds the run open while the
schedules fire.
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime, timezone

from tdd import TddError, listing, note  # on the path: xp runs a python step with it

PROFILE: list[str] = []
CHUNK, TOTAL = 5, 20


def versions(proj: str, coll: str, table: str) -> list[dict]:
    """The table's committed versions, oldest first; none when it has none yet."""
    try:
        rows = listing(
            "table", "versions", "--proj", proj, "--coll", coll, "--name", table, *PROFILE
        )
    except TddError as e:
        if "not found" in str(e).lower():
            return []
        raise
    return sorted(rows, key=_when)


def _when(v: dict) -> datetime:
    """The tick that made a version: its plan's time. tdk's JSON carries it as
    epoch milliseconds; an ISO string is read too. Never an all-digit string to
    `fromisoformat`, which takes it for a basic-format date (``1765393823000``:
    the year 1765, month 39) and fails."""
    value = v["created_at"]
    if isinstance(value, (int, float)) or str(value).lstrip("-").isdigit():
        return datetime.fromtimestamp(int(value) / 1000, tz=timezone.utc)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _unmirrored(chunks: list[dict], checked: list[dict]) -> list[str]:
    """The chunks from cron_checked's first version on that it has no version
    for: one made by the same tick, holding as many rows."""
    if not checked:
        return [str(_when(c)) for c in chunks]
    made = {_when(v): int(v["row_count"]) for v in checked}
    first = min(made)
    return [
        f"{_when(c)} ({c['row_count']} rows; cron_checked {made.get(_when(c))})"
        for c in chunks
        if _when(c) >= first and made.get(_when(c)) != int(c["row_count"])
    ]


def wait(proj: str, minutes: int) -> None:
    deadline = time.monotonic() + minutes * 60
    while time.monotonic() < deadline:
        chunks = versions(proj, "cron_src", "cron_chunk")
        checked = versions(proj, "cron_ops", "cron_checked")
        if len(chunks) >= 3 and len(checked) >= 2 and not _unmirrored(chunks, checked):
            return
        note(f"cron_chunk {len(chunks)} version(s), cron_checked {len(checked)}: waiting")
        time.sleep(20)


def check(proj: str) -> list[str]:
    problems: list[str] = []
    chunks = versions(proj, "cron_src", "cron_chunk")
    if len(chunks) < 3:
        problems.append(f"cron_chunk: {len(chunks)} version(s), expected 3 or more")
    else:
        times = [_when(v) for v in chunks]
        gaps = [(b - a).total_seconds() for a, b in zip(times, times[1:])]
        if min(gaps) < 50:
            problems.append(f"cron_chunk: versions {min(gaps):.0f}s apart, a schedule a minute")
        got = [int(v["row_count"]) for v in chunks]
        runs = TOTAL // CHUNK
        want = [CHUNK] * min(len(got), runs) + [0] * max(0, len(got) - runs)
        if got != want:
            problems.append(f"cron_chunk: versions hold {got} row(s), expected {want}")
    rows = versions(proj, "cron_src", "cron_rows")
    if not rows:
        problems.append("cron_rows: no version, its */2 schedule never fired")
    hourly = versions(proj, "cron_src", "cron_hourly")
    # The run by hand, plus the schedule's own run at each hour the lane crossed.
    start = min((_when(v) for v in chunks + hourly), default=None)
    now = datetime.now(timezone.utc)
    crossed = 0 if start is None else int(now.timestamp() // 3600 - start.timestamp() // 3600)
    if not 1 <= len(hourly) <= 1 + crossed:
        problems.append(
            f"cron_hourly: {len(hourly)} version(s), expected the one run by hand"
            + (f" and up to {crossed} at the hour" if crossed else "")
        )
    checked = versions(proj, "cron_ops", "cron_checked")
    if len(checked) < 2:
        problems.append(f"cron_checked: {len(checked)} version(s), expected 2 or more")
    missed = _unmirrored(chunks, checked)
    if missed:
        problems.append(f"cron_checked: its TablesTrigger missed the chunks of {missed}")
    return problems


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--proj", required=True)
    parser.add_argument("--minutes", type=int, default=6)
    parser.add_argument("--profile", default="")
    args = parser.parse_args(argv)
    if args.profile:
        PROFILE.extend(["--profile", args.profile])
    wait(args.proj, args.minutes)
    problems = check(args.proj)
    for p in problems:
        note(p)
    if problems:
        return 1
    note("cron: every schedule fired and what follows them ran")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
