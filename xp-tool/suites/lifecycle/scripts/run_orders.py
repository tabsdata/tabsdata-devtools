#
# Copyright 2026 Tabsdata Inc.
#
"""Make the next run of the orders lifecycle: trigger it, wait for its plan, and
leave it as the plan says.

    run_orders.py [--state FILE] [--time-out SECS] [--profile NAME]

The suite loops over this step once per run; ``--state`` (default
``$XP_WORK_DIR/orders_runs.json``) counts the runs made, and keeps each one's
plan id and statuses for the check. A run triggers ``orders_feed`` without
waiting, then reads its plan (``tdk plan get``) until the plan is Finished or
Stalled and every function run in it is final -- an Error is a run being
retried, not yet final. Then, against ``functions/_orders_plan.py``:

- ``orders_feed``, ``orders_daily`` and any function the server adds (the DQ
  trend's fold) are Committed;
- ``orders_audit`` is Failed on a run that holds a discount past 100%, Committed
  on any other, and nothing else failed;
- a failed run in ``CANCEL_RUNS`` has its plan cancelled (``tdk plan cancel``),
  so the next run's audit does not queue behind it; its failed run reads as
  Canceled after. Any other failed run is left Stalled, for the UI to show.

The step's note says the run's plan, what the run did and each function's status.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from tdd import note, tdd  # on the path: xp runs a python step with it

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "functions"))
import _orders_plan as plan

SRC, FEED = "orders_src", "orders_feed"
EXPECTED_FUNCTIONS = ("orders_feed", "orders_daily", "orders_audit")
POLL_SECS = 3.0
#: A plan's status (`status`, or by name): Finished, or Stalled on a failed run.
PLAN_ENDED = {"F", "L", "Finished", "Stalled"}

#: `--profile NAME` for every tdk call, or nothing.
PROFILE: list[str] = []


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


def status(entry: dict) -> str:
    return str(entry.get("status_name") or entry.get("status") or "?")


def runs_of(document: object) -> dict[str, dict]:
    """The plan's function runs by function name."""
    found = document.get("function_runs", []) if isinstance(document, dict) else []
    return {str(r.get("name") or r.get("function")): r for r in found}


def wait_ended(plan_ref: str, seconds: float) -> tuple[dict, dict[str, dict]]:
    """Read the plan until it has ended and its every function run is final."""
    deadline = time.monotonic() + seconds
    while True:
        document = tdk("plan", "get", "--plan", plan_ref)
        head = document.get("plan", {}) if isinstance(document, dict) else {}
        runs = runs_of(document)
        ended = (
            head.get("status") in PLAN_ENDED or head.get("status_name") in PLAN_ENDED
        )
        if ended and runs and all(r.get("final") for r in runs.values()):
            return head, runs
        if time.monotonic() >= deadline:
            raise SystemExit(
                f"plan {plan_ref} has not ended after {seconds:.0f}s: plan {status(head)}, "
                + (
                    ", ".join(f"{n} {status(r)}" for n, r in sorted(runs.items()))
                    or "no function run"
                )
            )
        time.sleep(POLL_SECS)


def problems_of(run: int, runs: dict[str, dict]) -> list[str]:
    problems = []
    for fn in EXPECTED_FUNCTIONS:
        want = (
            "Failed" if fn == "orders_audit" and run in plan.FAIL_RUNS else "Committed"
        )
        got = status(runs[fn]) if fn in runs else "not in the plan"
        if got != want:
            problems.append(f"{fn}: {got}, expected {want}")
    # The server adds functions of its own to a plan -- the DQ trend's fold,
    # <table>_dq_summary_trends_trend -- and those must commit like the rest.
    for fn in sorted(set(runs) - set(EXPECTED_FUNCTIONS)):
        if status(runs[fn]) != "Committed":
            problems.append(f"{fn}: {status(runs[fn])}, expected Committed")
    return problems


def what(run: int) -> str:
    """What the run does, in a few words."""
    parts = []
    if run in plan.EMPTY_RUNS:
        parts.append("no rows")
    elif run in plan.NONE_RUNS:
        parts.append("no new data")
    else:
        parts.append(f"{plan.ROWS} rows")
    if run in plan.SCHEMA_CHANGES:
        parts.append(plan.SCHEMA_CHANGES[run])
    if run in plan.FAIL_RUNS:
        parts.append(
            "audit refuses"
            + (", plan cancelled" if run in plan.CANCEL_RUNS else ", left Stalled")
        )
    return "; ".join(parts)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--state",
        type=Path,
        default=None,
        help="the runs made so far (default $XP_WORK_DIR/orders_runs.json)",
    )
    parser.add_argument(
        "--time-out",
        type=float,
        default=900.0,
        help="seconds a run's plan may take to end (default 900)",
    )
    parser.add_argument(
        "--profile", default="", help="tdk's --profile; empty: its default connection"
    )
    args = parser.parse_args(argv)
    if args.profile:
        PROFILE[:] = ["--profile", args.profile]
    proj = os.environ["XP_PROJECT"]
    state_file = args.state or Path(os.environ["XP_WORK_DIR"]) / "orders_runs.json"
    state = (
        json.loads(state_file.read_text(encoding="utf-8"))
        if state_file.exists()
        else {"runs": []}
    )
    run = len(state["runs"]) + 1
    if run > plan.RUNS:
        print(
            f"{plan.RUNS} runs made already ({state_file}); the lifecycle is {plan.RUNS} runs",
            file=sys.stderr,
        )
        return 1

    triggered = tdk(
        "fn",
        "trigger",
        "--proj",
        proj,
        "--coll",
        SRC,
        "--name",
        FEED,
        "--plan-name",
        f"orders-run-{run:02d}",
        "--no-wait",
    )
    plan_ref = plan_id(triggered)
    if not plan_ref:
        print(
            f"run {run}: no plan id in tdk fn trigger's output: {triggered!r}",
            file=sys.stderr,
        )
        return 1
    head, runs = wait_ended(plan_ref, args.time_out)
    problems = problems_of(run, runs)
    statuses = {n: status(r) for n, r in sorted(runs.items())}

    cancelled = False
    if not problems and run in plan.CANCEL_RUNS:
        tdd(
            "tdk", "plan", "cancel", "--plan", plan_ref, "--confirm", "cancel", *PROFILE
        )
        cancelled = True

    state["runs"].append(
        {
            "run": run,
            "plan": plan_ref,
            "plan_status": status(head),
            "statuses": statuses,
            "cancelled": cancelled,
        }
    )
    state_file.parent.mkdir(parents=True, exist_ok=True)
    tmp = state_file.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, state_file)

    summary = (
        f"run {run} ({what(run)}): plan {plan_ref} {status(head)}"
        + (" -> cancelled" if cancelled else "")
        + "; "
        + ", ".join(f"{n} {s}" for n, s in statuses.items())
    )
    print(summary)
    if problems:
        print(f"run {run}:", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        note(f"run {run}: {len(problems)} problem(s)")
        return 1
    note(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
