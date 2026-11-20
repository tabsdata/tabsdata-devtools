#
# Copyright 2026 Tabsdata Inc.
#
"""Check that a subscriber started only once the transaction it read had committed.

    verify_subscriber_committed_dependencies_execution.py --proj P --ops C --sink C --fast FN --slow FN --sub FN
                                [--min-gap SECS] [--profile NAME]

OS-5796. ``--fast`` and ``--slow`` are two transformers of collection ``--ops``,
one transaction; ``--sub`` a subscriber in ``--sink`` reading the fast one's
table. The verdict is in the workers' own times (``tdk worker list``):

- the scenario happened: one worker each, all Done, the two transformers in one
  transaction and the subscriber in another, and the fast one ended at least
  ``--min-gap`` seconds before the slow one -- less, and a subscriber that did
  not wait would look the same as one that did;
- that transaction is Committed;
- the subscriber's worker started after the slow transformer's ended, and after
  the transaction's own end.

The server keeps no commit time: a transaction's ``ended_on`` is its last run's.
A transaction commits once its last run is done, so a subscriber that started
after that run ended and found the transaction Committed waited for the commit;
one that did not wait starts ``--min-gap`` seconds or more before.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime

from tdd import note, tdd  # on the path: xp runs a python step with it

#: `--profile NAME` for every tdk call, or nothing.
PROFILE: list[str] = []

#: `tdk worker list` / `tdk trx list` statuses: the code (`status`) and its name
#: (`status_name`). tdk 2.5 lists the name only.
WORKER_DONE, TRX_COMMITTED = ("D", "Done"), ("C", "Committed")


def has_status(row: dict, status: tuple[str, str]) -> bool:
    return row.get("status") == status[0] or row.get("status_name") == status[1]


def rows(*args: str) -> list[dict]:
    """A tdk listing's rows: the bare array, or a page's `items` (the scenario is
    a handful of rows, never a second page)."""
    data = json.loads(tdd("tdk", *args, "--format", "json", *PROFILE) or "[]") or []
    if isinstance(data, dict):
        data = data.get("items") or []
    return data


def millis(value) -> int | None:
    """A `*_on` time as epoch milliseconds: what tdk's JSON carries, or an ISO
    string should a tdk say it that way."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value)
    if text.lstrip("-").isdigit():
        return int(text)
    return int(datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp() * 1000)


def state(row: dict) -> str:
    return str(row.get("status_name") or row.get("status") or "?")


def the_worker(proj: str, coll: str, fn: str, problems: list[str]) -> dict | None:
    """The function's one worker, Done and timed -- or None, with why."""
    found = rows("worker", "list", "--proj", proj, "--coll", coll, "--fn", fn)
    if len(found) != 1:
        ran = ", ".join(f"{w.get('id')} {state(w)}" for w in found) or "none"
        problems.append(f"{coll}/{fn}: expected one worker, found {len(found)} ({ran})")
        return None
    worker = found[0]
    if not has_status(worker, WORKER_DONE):
        problems.append(f"{coll}/{fn}: worker {worker.get('id')} is {state(worker)}, not Done")
        return None
    start, end = millis(worker.get("started_on")), millis(worker.get("ended_on"))
    if start is None or end is None:
        problems.append(f"{coll}/{fn}: worker {worker.get('id')} has no start or end time")
        return None
    return {"id": worker.get("id"), "trx": worker.get("transaction_id"), "start": start, "end": end}


def check(args) -> tuple[list[str], str]:
    problems: list[str] = []
    fast = the_worker(args.proj, args.ops, args.fast, problems)
    slow = the_worker(args.proj, args.ops, args.slow, problems)
    sub = the_worker(args.proj, args.sink, args.sub, problems)
    if not (fast and slow and sub):
        return problems, "the scenario did not run"

    # The premise: without it the times below prove nothing.
    if fast["trx"] != slow["trx"]:
        problems.append(
            f"{args.fast} and {args.slow} ran in different transactions "
            f"({fast['trx']}, {slow['trx']}): nothing held the subscriber's input uncommitted"
        )
    if sub["trx"] == slow["trx"]:
        problems.append(f"{args.sub} ran in the transformers' transaction ({sub['trx']})")
    gap = (slow["end"] - fast["end"]) / 1000
    if gap < args.min_gap:
        problems.append(
            f"{args.fast} ended {gap:.1f}s before {args.slow}, under the {args.min_gap}s that "
            "tell a subscriber that waited from one that did not"
        )

    trx = [t for t in rows("trx", "list", "--proj", args.proj, "--coll", args.ops)
           if t.get("id") == slow["trx"]]
    if not trx:
        problems.append(f"transaction {slow['trx']} of {args.ops} is not listed")
    elif not has_status(trx[0], TRX_COMMITTED):
        problems.append(f"transaction {slow['trx']} of {args.ops} is {state(trx[0])}, not Committed")

    # The verdict.
    waited = (sub["start"] - slow["end"]) / 1000
    if waited < 0:
        problems.append(
            f"{args.sub} started {-waited:.1f}s BEFORE {args.slow} ended: it ran on "
            f"{args.fast}'s table while their transaction {slow['trx']} was not committed "
            f"(it started {(sub['start'] - fast['end']) / 1000:.1f}s after {args.fast} ended)"
        )
    trx_end = millis(trx[0].get("ended_on")) if trx else None
    if waited >= 0 and trx_end is not None and sub["start"] < trx_end:
        problems.append(
            f"{args.sub} started {(trx_end - sub['start']) / 1000:.1f}s before transaction "
            f"{slow['trx']} ended"
        )
    return problems, (
        f"{args.sub} started {waited:.1f}s after {args.slow} ended, "
        f"{gap:.0f}s after {args.fast} did"
    )


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--proj", required=True, help="the run's project")
    parser.add_argument("--ops", required=True, help="the transformers' collection")
    parser.add_argument("--sink", required=True, help="the subscriber's collection")
    parser.add_argument("--fast", required=True, help="the transformer the subscriber reads")
    parser.add_argument("--slow", required=True, help="the transformer that holds the transaction")
    parser.add_argument("--sub", required=True, help="the subscriber")
    parser.add_argument("--min-gap", type=float, default=60.0,
                        help="seconds the fast transformer must end before the slow one (default 60)")
    parser.add_argument("--profile", default="", help="tdk's --profile; empty: its default connection")
    args = parser.parse_args(argv)
    if args.profile:
        PROFILE[:] = ["--profile", args.profile]

    problems, summary = check(args)
    if problems:
        print("subscriber commit check failed:", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        note(f"{len(problems)} problem(s)")
        return 1
    print(summary)
    note(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
