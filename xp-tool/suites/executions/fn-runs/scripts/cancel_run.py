#
# Copyright 2026 Tabsdata Inc.
#
"""Trigger a function, cancel its plan while the function's run is in flight.

    cancel_run.py --proj P --coll C --fn F --plan-out FILE
                  [--start-timeout SECS] [--cancel-timeout SECS] [--profile NAME]

Triggers ``--fn`` without waiting, polls the plan (``tdk plan get``) until the
function's run is Running, cancels the plan (``tdk plan cancel``) and polls
until that run is Canceled. The plan id goes to ``--plan-out`` for the check.

It fails, rather than cancel something else, when the run finishes before it
is seen running -- the function must take longer than a poll -- or when the
run never starts or never reads as Canceled within the timeouts: a suite that
did not cancel a run in flight proves nothing about what a cancel leaves.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from tdd import note, tdd  # on the path: xp runs a python step with it

#: `--profile NAME` for every tdk call, or nothing.
PROFILE: list[str] = []

#: Seconds between two looks at the plan.
POLL_SECS = 2.0

#: A function run's status, by name (`status_name`) and, where known, by the
#: code older tdks list (`status`): td-schema's X is Canceled, Y Yanked.
RUNNING = {"Running", "R"}
CANCELED = {"Canceled", "X"}
#: Statuses a run never leaves: seen before the cancel, the run is past it.
TERMINAL = {"Committed", "Canceled", "Yanked", "C", "X", "Y"}


def tdk(*args: str) -> object:
    return json.loads(tdd("tdk", *args, "--format", "json", *PROFILE))


def plan_id(triggered: object) -> str:
    """The plan id in `tdk fn trigger --no-wait`'s JSON: the plan itself, or a
    document holding it."""
    if isinstance(triggered, dict):
        for key in ("id", "plan_id", "execution_id"):
            if isinstance(triggered.get(key), str) and triggered[key]:
                return triggered[key]
        for value in triggered.values():
            if isinstance(value, dict):
                found = plan_id(value)
                if found:
                    return found
    return ""


def status(run: dict) -> str:
    return str(run.get("status_name") or run.get("status") or "?")


def the_run(plan: str, coll: str, fn: str) -> dict | None:
    """The plan's run of `coll/fn`, or None while the plan lists none."""
    document = tdk("plan", "get", "--plan", plan)
    runs = document.get("function_runs", []) if isinstance(document, dict) else []
    # A function run names its function `name` (the server's FunctionRun);
    # `function` is what some other tdk listings call it. The plan is the
    # trigger of this one function, so the name alone picks its run.
    found = [r for r in runs if fn in (r.get("name"), r.get("function"))]
    return found[0] if found else None


def poll(plan: str, args, want: set[str], seconds: float, what: str) -> dict:
    """Look at the plan until its run's status is in `want`; fail on a status
    it can no longer leave, or at `seconds`."""
    deadline = time.monotonic() + seconds
    last = "not listed"
    while True:
        run = the_run(plan, args.coll, args.fn)
        if run is not None:
            last = status(run)
            if last in want or (run.get("status") in want):
                return run
            if last in TERMINAL or run.get("status") in TERMINAL:
                raise SystemExit(
                    f"{args.coll}/{args.fn} in plan {plan} is {last}, so it cannot be {what}: "
                    "the function must still be running when the cancel arrives"
                )
        if time.monotonic() >= deadline:
            raise SystemExit(
                f"{args.coll}/{args.fn} in plan {plan} was not {what} after {seconds:.0f}s "
                f"(last: {last})"
            )
        time.sleep(POLL_SECS)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--proj", required=True, help="the run's project")
    parser.add_argument("--coll", required=True, help="the function's collection")
    parser.add_argument("--fn", required=True, help="the function to trigger and cancel")
    parser.add_argument("--plan-out", required=True, type=Path,
                        help="file the cancelled plan's id is written to")
    parser.add_argument("--start-timeout", type=float, default=300.0,
                        help="seconds for the run to be Running (default 300)")
    parser.add_argument("--cancel-timeout", type=float, default=120.0,
                        help="seconds for the run to read as Canceled (default 120)")
    parser.add_argument("--profile", default="", help="tdk's --profile; empty: its default connection")
    args = parser.parse_args(argv)
    if args.profile:
        PROFILE[:] = ["--profile", args.profile]

    triggered = tdk("fn", "trigger", "--proj", args.proj, "--coll", args.coll,
                    "--name", args.fn, "--no-wait")
    plan = plan_id(triggered)
    if not plan:
        print(f"no plan id in tdk fn trigger's output: {triggered!r}", file=sys.stderr)
        return 1
    args.plan_out.parent.mkdir(parents=True, exist_ok=True)
    args.plan_out.write_text(plan + "\n", encoding="utf-8")

    poll(plan, args, RUNNING, args.start_timeout, "Running")
    tdd("tdk", "plan", "cancel", "--plan", plan, "--confirm", "cancel", *PROFILE)
    poll(plan, args, CANCELED, args.cancel_timeout, "Canceled")

    summary = f"plan {plan}: {args.coll}/{args.fn} cancelled while Running"
    print(summary)
    note(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
