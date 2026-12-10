#
# Copyright 2026 Tabsdata Inc.
#
"""Check that a cancelled run's @NEW versions went to the function's next run.

    verify_cancelled_run_new_versions.py --proj P --src C --rows T --ops C --seen T
                                         --reader F --cancelled-plan FILE [--profile NAME]

OS-6010. The suite wrote ``--rows`` three times (v1..v3, each one row whose
``id`` is the run's number) and ran ``--reader``, which reads ``--rows@NEW`` and
writes the ids it was handed to ``--seen``: R1 after v1, R2 after v2 and
cancelled in flight (its plan in ``--cancelled-plan``), R3 after v3. It fails
unless:

- the scenario happened: ``--rows`` has the three versions [1], [2], [3], and
  R2's run is Canceled;
- ``--seen`` has two committed versions, R1's and R3's -- a cancelled run's
  output is hidden from every read;
- R1 was handed [1] and R3 [2, 3]. R3 handed [3] alone is the bug: the @NEW
  cutoff was the cancelled run, so v2 was read by no run at all.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from tdd import listing, note, tdd  # on the path: xp runs a python step with it

#: `--profile NAME` for every tdk call, or nothing.
PROFILE: list[str] = []

#: A function run's Canceled status, by name and by td-schema's code.
CANCELED = {"Canceled", "X"}


def tdk(*args: str) -> object:
    return json.loads(tdd("tdk", *args, "--format", "json", *PROFILE))


def ids_by_version(proj: str, coll: str, table: str) -> list[list[int]]:
    """Each committed version's ids, oldest first. `table data` is read as its
    jsonb document, the same whoever runs tdk (its json is tdk 2.2's bare rows
    for a person)."""
    where = ["--proj", proj, "--coll", coll, "--name", table]
    versions = list(reversed(listing("table", "versions", *where, *PROFILE)))
    out: list[list[int]] = []
    for version in versions:
        data = json.loads(tdd("tdk", "table", "data", *where, "--version", version["id"],
                              "--format", "jsonb", *PROFILE))
        out.append(sorted(int(row["id"]) for row in data["rows"]))
    return out


def cancelled_run(plan: str, coll: str, fn: str) -> str:
    """The status of `coll/fn`'s run in `plan`, or why there is none."""
    document = tdk("plan", "get", "--plan", plan)
    runs = document.get("function_runs", []) if isinstance(document, dict) else []
    # A function run names its function `name` (the server's FunctionRun);
    # `function` is what some other tdk listings call it. The plan is the
    # trigger of this one function, so the name alone picks its run.
    found = [r for r in runs if fn in (r.get("name"), r.get("function"))]
    if not found:
        return "not in the plan"
    return str(found[0].get("status_name") or found[0].get("status") or "?")


def check(args) -> tuple[list[str], str]:
    problems: list[str] = []

    # The premise: without it the reader's ids prove nothing.
    rows = ids_by_version(args.proj, args.src, args.rows)
    if rows != [[1], [2], [3]]:
        problems.append(f"{args.src}/{args.rows} versions hold {rows}, not [[1], [2], [3]]: "
                        "the publisher did not write one id per run")
    plan = args.cancelled_plan.read_text(encoding="utf-8").strip()
    state = cancelled_run(plan, args.ops, args.reader)
    if state not in CANCELED:
        problems.append(f"{args.ops}/{args.reader}'s run in plan {plan} is {state}, not Canceled")
    if problems:
        return problems, "the scenario did not run"

    # The verdict.
    seen = ids_by_version(args.proj, args.ops, args.seen)
    if len(seen) != 2:
        problems.append(f"{args.ops}/{args.seen} has {len(seen)} committed version(s) {seen}, "
                        "expected 2: R1's and R3's (the cancelled R2 writes none)")
    if seen and seen[0] != [1]:
        problems.append(f"R1 was handed {seen[0]}, expected [1]")
    last = seen[-1] if len(seen) >= 2 else None
    if last == [3]:
        problems.append(
            "R3 was handed [3] only: v2, which the cancelled R2 held, went to no run -- "
            "the @NEW cutoff took the Canceled run (OS-6010)"
        )
    elif last is not None and last != [2, 3]:
        problems.append(f"R3 was handed {last}, expected [2, 3]")
    return problems, f"R1 handed {seen[0] if seen else '?'}, R3 handed {last} after R2 was cancelled"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--proj", required=True, help="the run's project")
    parser.add_argument("--src", required=True, help="the publisher's collection")
    parser.add_argument("--rows", required=True, help="the table the reader reads at @NEW")
    parser.add_argument("--ops", required=True, help="the reader's collection")
    parser.add_argument("--seen", required=True, help="the table the reader writes")
    parser.add_argument("--reader", required=True, help="the reader function")
    parser.add_argument("--cancelled-plan", required=True, type=Path,
                        help="file holding the cancelled plan's id (cancel_run.py --plan-out)")
    parser.add_argument("--profile", default="", help="tdk's --profile; empty: its default connection")
    args = parser.parse_args(argv)
    if args.profile:
        PROFILE[:] = ["--profile", args.profile]

    problems, summary = check(args)
    if problems:
        print("cancelled run @NEW check failed:", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        note(f"{len(problems)} problem(s)")
        return 1
    print(summary)
    note(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
