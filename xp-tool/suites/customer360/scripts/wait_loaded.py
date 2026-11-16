#
# Copyright 2026 Tabsdata Inc.
#

"""Wait until both sources of the customer360 medallion have loaded through silver.

    wait_loaded.py PROJECT COLL/TABLE... [--time-out SECONDS] [--profile NAME]

Passes once every named table has a version and no transaction of the project
is still scheduled or running; fails at the time-out. The gold layer and its
Snowflake subscribers are registered after this: a function that runs before
one of its sources has loaded gets no table for it, and a subscriber handed no
table fails its transaction. A sentinel cannot say this -- the CDC stream does
not track the sentinel table, and the S3 files have none -- and the monitor
stage sees only the transactions that have started, while the stream's initial
load may not have flushed yet.
"""

from __future__ import annotations

import argparse
import json
import sys
import time

from tdd import TddError, note, tdd  # on the path: xp runs a python step with it

POLL_SECONDS = 10
BUSY = {"Scheduled", "Running"}


def _rows(out: str) -> list[dict]:
    data = json.loads(out)
    return data["items"] if isinstance(data, dict) else data


def _versions(project: str, where: str, profile: list[str]) -> int:
    coll, table = where.split("/", 1)
    out = tdd(
        "tdk", "table", "versions", "--proj", project, "--coll", coll, "--name", table,
        "--max-result", "0", "--format", "json", *profile,
        check=False,
    )
    try:
        return len(_rows(out))
    except (ValueError, KeyError, TypeError):
        return 0  # not created yet: no version to list


def _busy(project: str, profile: list[str]) -> int:
    out = tdd("tdk", "trx", "list", "--proj", project, "--max-result", "0", "--format", "json", *profile)
    rows = _rows(out)
    return sum(1 for t in rows if (t.get("status_name") or t.get("status")) in BUSY | {"S", "R"})


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("project")
    ap.add_argument("tables", nargs="+", metavar="COLL/TABLE")
    ap.add_argument("--time-out", type=float, default=1200.0)
    ap.add_argument("--profile", default="")
    args = ap.parse_args()
    profile = ["--profile", args.profile] if args.profile else []
    deadline = time.monotonic() + args.time_out
    missing: list[str] = list(args.tables)
    busy = 0
    while True:
        try:
            missing = [t for t in args.tables if _versions(args.project, t, profile) == 0]
            busy = _busy(args.project, profile) if not missing else 0
        except TddError as exc:
            print(f"cannot read the project yet: {exc}", file=sys.stderr)
        if not missing and busy == 0:
            note(f"{len(args.tables)} table(s) loaded")
            return 0
        if time.monotonic() >= deadline:
            what = f"no version of {', '.join(missing)}" if missing else f"{busy} transaction(s) still running"
            print(f"not loaded after {args.time_out:g}s: {what}", file=sys.stderr)
            return 1
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    sys.exit(main())
