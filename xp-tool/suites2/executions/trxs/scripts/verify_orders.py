#
# Copyright 2026 Tabsdata Inc.
#
"""Check what the orders lifecycle's twelve runs left behind.

    verify_orders.py [--state FILE] [--time-out D] [--profile NAME]

Against ``functions/_orders_plan.py``, after ``run_orders.py`` made every run
(``--state``, default ``$XP_WORK_DIR/orders_runs.json``):

- runs: twelve made; the cancelled run's audit now reads Canceled, and the
  other failed run's plan is still Stalled, its audit Failed;
- ``orders_src/orders``: a version per run, oldest first; the run that returned
  None changed no data; every other holds its run's schema -- channel from run
  4, amount a float from run 7, created gone from run 10 -- and ``ROWS`` rows, or
  none for an empty run;
- ``orders_dq_summary``: a version per run that published a frame; the ones
  that classified rows, in order, hold exactly the plan's tallies per classifier
  for the runs with rows; the empty runs' classified none;
- ``orders_dq_summary_trends``: caught up with the summaries (polled up to
  ``--time-out``), its run, week, month and folded rows adding up (the dataquality
  trends suites' check, ``verify_dq_trends.check``);
- ``orders_ops/orders_clean_dq_summary``: both categorizers in a version per run
  with rows at least, each version's bins adding up to its total;
- ``orders_ops/orders_clean``: its latest version carries the schema changes
  downstream -- channel, no created, and ``amount_usd``.

The files read are left under ``$XP_WORK_DIR/orders/``.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from tdd import TddError, note, tdd  # on the path: xp runs a python step with it

# The plan beside the suite, and the trend checks the dataquality trends suites share.
_SUITES = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "functions"))
sys.path.insert(0, str(_SUITES / "api" / "data-quality" / "_trends" / "scripts"))
import _orders_plan as plan
import verify_dq_trends as v

SRC, OPS = "orders_src", "orders_ops"
#: A version's columns that are Tabsdata's own, not the table's.
SYSTEM_PREFIX = "$td."


def tdk(*args: str, fmt: str = "json") -> object:
    return json.loads(tdd("tdk", *args, "--format", fmt, *v.PROFILE))


def columns(proj: str, coll: str, table: str, version: str) -> list[tuple[str, str]]:
    """A version's columns and types, Tabsdata's own left out."""
    found = tdk(
        "table",
        "schema",
        "--proj",
        proj,
        "--coll",
        coll,
        "--name",
        table,
        "--version",
        version,
    )
    return [
        (c["name"], str(c["type"]))
        for c in found
        if not str(c["name"]).startswith(SYSTEM_PREFIX)
    ]


def row_count(proj: str, coll: str, table: str, version: dict) -> int:
    """A version's rows: as the listing says, else counted."""
    if version.get("row_count") is not None:
        return int(version["row_count"])
    data = tdk(
        "table",
        "data",
        "--proj",
        proj,
        "--coll",
        coll,
        "--name",
        table,
        "--version",
        version["id"],
        "--sql",
        f'SELECT COUNT(*) AS n FROM "{table}"',
        fmt="jsonb",
    )
    [row] = data["rows"]
    return int(row["n"] if isinstance(row, dict) else row[0])


def is_float(dtype: str) -> bool:
    return "float" in dtype.lower() or dtype.lower() in ("f64", "f32", "double")


def check_runs(proj: str, state: dict) -> tuple[list[str], str]:
    problems = []
    made = [r["run"] for r in state["runs"]]
    if made != list(range(1, plan.RUNS + 1)):
        return [f"runs made: {made}, expected 1..{plan.RUNS}"], ""
    for r in state["runs"]:
        if r["run"] not in plan.FAIL_RUNS:
            continue
        document = tdk("plan", "get", "--plan", r["plan"])
        head = document.get("plan", {})
        audit = {str(f.get("name")): f for f in document.get("function_runs", [])}.get(
            "orders_audit", {}
        )
        got = (v_status(head), v_status(audit))
        # A cancelled plan's own status is the server's to name; its audit's is not.
        want = (
            (got[0], "Canceled")
            if r["run"] in plan.CANCEL_RUNS
            else ("Stalled", "Failed")
        )
        if got != want:
            problems.append(
                f"run {r['run']} plan {r['plan']}: plan {got[0]}, orders_audit {got[1]}; expected {want}"
            )
    stalled = [
        r["plan"]
        for r in state["runs"]
        if r["run"] in plan.FAIL_RUNS - plan.CANCEL_RUNS
    ]
    return (
        problems,
        f"{len(made)} runs, plans cancelled {sorted(plan.CANCEL_RUNS)}, stalled {stalled}",
    )


def v_status(entry: dict) -> str:
    return str(entry.get("status_name") or entry.get("status") or "?")


def check_orders(proj: str) -> tuple[list[str], str]:
    problems = []
    found = v.all_versions(proj, SRC, "orders")
    if len(found) != plan.RUNS:
        return [f"orders: {len(found)} version(s), expected {plan.RUNS}"], ""
    for run, version in enumerate(found, start=1):
        say = f"orders run {run} ({version['id']})"
        changed = bool(version.get("data_changed"))
        if changed != (run not in plan.NONE_RUNS):
            problems.append(f"{say}: data_changed {changed}")
            continue
        if not changed:
            continue
        cols = columns(proj, SRC, "orders", version["id"])
        names = [n for n, _ in cols]
        if names != plan.columns(run):
            problems.append(f"{say}: columns {names}, expected {plan.columns(run)}")
        amount = dict(cols).get("amount", "")
        if is_float(amount) != (plan.amount_type(run) == "Float64"):
            problems.append(
                f"{say}: amount is {amount}, expected {plan.amount_type(run)}"
            )
        want = 0 if run in plan.EMPTY_RUNS else plan.ROWS
        got = row_count(proj, SRC, "orders", version)
        if got != want:
            problems.append(f"{say}: {got} row(s), expected {want}")
    return problems, f"orders {len(found)} versions"


def by_classifier(got: list[dict]) -> dict[str, dict]:
    return {r["dq.classifier"]: r for r in got if r.get("dq.type") == "boolean"}


def check_summaries(proj: str, work: Path, time_out: float) -> tuple[list[str], str]:
    problems = []
    table = "orders"
    summaries = v.Summaries()
    deadline = time.monotonic() + time_out
    while True:
        summaries.update(proj, SRC, f"{table}_dq_summary", work)
        trend = v.latest_trend(proj, SRC, f"{table}_dq_summary_trends", work)
        lag = v.behind(summaries, trend)
        if summaries.runs and not lag:
            break
        if time.monotonic() > deadline:
            return [
                f"{table}: the trend did not catch up in {time_out:g}s -- "
                + (
                    ", ".join(f"{c} {h}/{w}" for c, (h, w) in sorted(lag.items()))
                    or "no summary"
                )
            ], ""
        time.sleep(v.POLL_SECS)

    # Each summary version, in order: the ones that classified rows are the runs with rows.
    versions = v.changed_versions(proj, SRC, f"{table}_dq_summary")
    read = [
        (
            x["id"],
            by_classifier(v.rows(proj, SRC, f"{table}_dq_summary", x["id"], work)),
        )
        for x in versions
    ]
    full = [
        (vid, rows)
        for vid, rows in read
        if any(v.num(r.get("dq.total", "")) > 0 for r in rows.values())
    ]
    empty = [vid for vid, rows in read if (vid, rows) not in full]
    with_rows = [run for run in range(1, plan.RUNS + 1) if plan.has_rows(run)]
    if len(full) != len(with_rows):
        problems.append(
            f"{table}_dq_summary: {len(full)} version(s) classified rows, expected {len(with_rows)}"
        )
    for run, (vid, rows) in zip(with_rows, full):
        for classifier, want in plan.expected(run).items():
            r = rows.get(classifier)
            if r is None:
                problems.append(
                    f"{table}_dq_summary run {run} ({vid}): no {classifier}"
                )
                continue
            got = {k: int(v.num(r.get(k, ""))) for k in want}
            if got != want:
                problems.append(
                    f"{table}_dq_summary run {run} ({vid}): {classifier} {got}, expected {want}"
                )
    if len(empty) != len(plan.EMPTY_RUNS):
        problems.append(
            f"{table}_dq_summary: {len(empty)} version(s) classified no rows, "
            f"expected {len(plan.EMPTY_RUNS)} (runs {sorted(plan.EMPTY_RUNS)})"
        )

    # The empty runs' summaries are expected; every other trend check holds.
    problems += [
        p
        for p in v.check(table, summaries, trend, len(with_rows))
        if "classified no rows" not in p
    ]
    missing = {plan.summarized(c) for c in plan.CLASSIFIERS} - set(summaries.runs)
    if missing:
        problems.append(f"{table}: no trend for {sorted(missing)}")
    pcts = {}
    for r in trend:
        if (
            r["grain"] == v.RUN
            and r["classifier"] == plan.summarized(plan.DISCOUNT_IN_RANGE)
            and r["pass_pct"] not in ("", None)
        ):
            pcts[r["bucket"]] = float(r["pass_pct"])
    worst = min(pcts.values()) if pcts else None
    return problems, (
        f"{table}_dq_summary {len(full)}+{len(empty)} empty versions, trend {len(trend)} rows"
        + (f", discount_in_range worst {worst:.1f}%" if worst is not None else "")
    )


def check_clean(proj: str, work: Path) -> tuple[list[str], str]:
    problems = []
    summaries = v.Summaries()
    summaries.update(proj, OPS, "orders_clean_dq_summary", work)
    with_rows = sum(1 for run in range(1, plan.RUNS + 1) if plan.has_rows(run))
    found, _ = v.check_categories(
        "orders_clean", summaries, with_rows, moving=False, out_of_range=False
    )
    problems += [p for p in found if "classified no rows" not in p]
    if set(summaries.categories) != {plan.summarized(c) for c in plan.CATEGORIZERS}:
        problems.append(
            f"orders_clean_dq_summary: categorizers {sorted(summaries.categories)}"
        )
    latest = v.changed_versions(proj, OPS, "orders_clean")
    if not latest:
        return problems + ["orders_clean: no version with data"], ""
    names = [n for n, _ in columns(proj, OPS, "orders_clean", latest[-1]["id"])]
    for want in ("channel", "amount_usd"):
        if want not in names:
            problems.append(f"orders_clean latest: no {want} in {names}")
    if "created" in names:
        problems.append(f"orders_clean latest: still has created: {names}")
    return problems, f"orders_clean {len(latest)} versions"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--state",
        type=Path,
        default=None,
        help="run_orders.py's state (default $XP_WORK_DIR/orders_runs.json)",
    )
    parser.add_argument(
        "--time-out",
        type=v.seconds,
        default=v.seconds("10m"),
        help="how long the trend may take to catch up (default 10m)",
    )
    parser.add_argument(
        "--profile", default="", help="tdk's --profile; empty: its default connection"
    )
    args = parser.parse_args(argv)
    if args.profile:
        v.PROFILE[:] = ["--profile", args.profile]
    proj = os.environ["XP_PROJECT"]
    work = Path(os.environ["XP_WORK_DIR"]) / "orders"
    work.mkdir(parents=True, exist_ok=True)
    state_file = args.state or Path(os.environ["XP_WORK_DIR"]) / "orders_runs.json"

    problems, figures = [], []
    try:
        state = json.loads(state_file.read_text(encoding="utf-8"))
        for check in (
            lambda: check_runs(proj, state),
            lambda: check_orders(proj),
            lambda: check_summaries(proj, work, args.time_out),
            lambda: check_clean(proj, work),
        ):
            found, figure = check()
            problems += found
            if figure:
                figures.append(figure)
    except (OSError, ValueError, TddError) as e:
        print(e, file=sys.stderr)
        return 1
    if problems:
        print("\n".join(problems), file=sys.stderr)
        note(f"{len(problems)} problem(s)")
        return 1
    note("; ".join(figures))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
