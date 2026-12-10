#
# Copyright 2026 Tabsdata Inc.
#
"""Keep the live_local project changing, a cycle at a time, until killed.

    live.py --proj P --billing D --bank D --events D --files D
            [--every SECS] [--cycles N] [--profile NAME]

Each cycle (every ``--every`` seconds, 60 by default):

- MySQL (``--billing``): a few Mix change sets, read by the cron publisher on its
  next minute -- regular queries over a changing database;
- Postgres (``--bank``): a few Mix change sets on accounts and ledger, which
  the CDC stream flushes;
- Kafka (``--events``): messages to departments and employees; every fourth
  cycle in varied shapes (a field added, dropped, retyped -- the retyped ones
  go to the dead-letter topic), so the stream's tables change schema;
- local files (``--files``): new files of append events, period snapshots,
  upserted rows and log lines, but not every third cycle, whose publisher run
  then has no data; and a control file, ``fail=1`` every fifth cycle, which
  fails the audit.

Then it triggers pub_events, and the other file publishers in its plan,
without waiting. Every second cycle the graph itself takes a step (`EVOLUTION`,
round and round): a collection ``lab`` is created with a transformer and a
subscriber of its table; the transformer is updated to read a table more and
write one more; a transformer more is registered on that table; it is deleted,
and its table; the subscriber and the collection are deleted, its function and
tables with it. Each of these is a step on its own: one failing is said in
the cycle's note and the others still run. A failed audit is left Stalled for
a cycle, for the UI to show, then its plan is cancelled so the next audit does
not queue behind it.

``--cycles 0`` (the default) runs until the step is killed; ``LIVE_CYCLES`` in
the environment overrides it, to try the suite for a few cycles.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from tdd import TddError, note, tdd  # on the path: xp runs a python step with it

FILES_SRC, FILES_PUB = "files_src", "pub_events"
#: What each cycle adds to the files domain: a new file each, in every format.
FILE_ENTITIES = "brz_append_events,brz_period_snapshot,brz_insup_no_delete,brz_log_lines"
SKIP_FILES_EVERY, FAIL_EVERY, VARY_EVERY = 3, 5, 4
#: A plan stalled on the audit stays this many seconds before it is cancelled.
STALLED_FOR = 90.0
#: Every this many cycles the graph takes its next step (`EVOLUTION`).
EVOLVE_EVERY = 2
#: The evolving graph's function files, a dir each (tdk bundles a function's dir).
EVOLVE = Path(__file__).resolve().parents[1] / "functions" / "evolve"
LAB = "lab"

PROFILE: list[str] = []


def tdk(*args: str) -> object:
    out = tdd("tdk", *args, "--format", "json", *PROFILE)
    return json.loads(out) if out.strip() else None


def modify(domain: str, *options: str) -> None:
    tdd("domain", "modify-data", "--domain", domain, *options)


def base_path(domain: str) -> Path:
    """The root of a file domain, where its files are staged."""
    from xpharness.systems import domain_meta  # the suite's local_pkg (lib)

    return Path(domain_meta(domain)["BASE_PATH"])


def write_control(root: Path, cycle: int, fail: bool) -> None:
    """A control file for the cycle, written whole and then renamed, so the
    publisher never reads half of one."""
    folder = root / "control"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    final = folder / f"control_{stamp}_{cycle:06d}.csv"
    partial = final.with_suffix(".tmp")
    partial.write_text(f"cycle,fail,written_at\n{cycle},{int(fail)},{stamp}\n", encoding="utf-8")
    os.replace(partial, final)


def stalled_plans(proj: str) -> list[dict]:
    plans = tdk("plan", "list", "--proj", proj, "--status", "Stalled") or []
    if isinstance(plans, dict):
        plans = plans.get("items") or []
    return [p for p in plans if isinstance(p, dict)]


def cancel_old_stalls(proj: str, since: dict[str, float]) -> int:
    """Cancel each plan stalled for more than STALLED_FOR; `since` remembers
    when each was first seen stalled."""
    now, cancelled = time.monotonic(), 0
    for plan in stalled_plans(proj):
        ref = str(plan.get("id") or plan.get("name") or "")
        if not ref:
            continue
        first = since.setdefault(ref, now)
        if now - first >= STALLED_FOR:
            tdd(
                "tdk", "plan", "cancel", "--plan", ref, "--confirm", "cancel", *PROFILE, check=False
            )
            since.pop(ref, None)
            cancelled += 1
    return cancelled


def _quietly(*args: str) -> None:
    # A delete of what may not be there (a run restarted mid-evolution).
    tdd("tdk", *args, *PROFILE, check=False)


def _register(proj: str, coll: str, rel: str, name: str) -> None:
    tdk("fn", "register", "--proj", proj, "--coll", coll, "--path", f"{EVOLVE / rel}::{name}")


def _grow(proj: str) -> str:
    """Step 1: a collection, a transformer in it and a subscriber of its table --
    from a clean slate, whatever a run before left."""
    _quietly(
        "fn",
        "delete",
        "--proj",
        proj,
        "--coll",
        "out",
        "--name",
        "sub_rollup",
        "--confirm",
        "delete",
    )
    _quietly("collection", "delete", "--proj", proj, "--name", LAB, "--confirm", "delete")
    tdk(
        "collection",
        "create",
        "--proj",
        proj,
        "--name",
        LAB,
        "--group",
        "ops",
        "--description",
        "the live script's evolving corner of the graph",
    )
    _register(proj, LAB, "rollup_v1/rollup.py", "tfr_rollup")
    _register(proj, "out", "sub/sub_rollup.py", "sub_rollup")
    return "graph +lab +tfr_rollup +sub_rollup"


def _change(proj: str) -> str:
    """Step 2: tfr_rollup updated -- an input more, an output table more."""
    tdk(
        "fn",
        "update",
        "--proj",
        proj,
        "--coll",
        LAB,
        "--name",
        "tfr_rollup",
        "--path",
        f"{EVOLVE / 'rollup_v2/rollup.py'}::tfr_rollup",
    )
    return "graph ~tfr_rollup (+files_src/events, +events_by_status)"


def _extend(proj: str) -> str:
    """Step 3: a transformer more, on the new table and the Kafka departments."""
    _register(proj, LAB, "watch/watch.py", "tfr_watch")
    return "graph +tfr_watch"


def _prune(proj: str) -> str:
    """Step 4: that transformer deleted, and then its table, left without one."""
    tdk("fn", "delete", "--proj", proj, "--coll", LAB, "--name", "tfr_watch", "--confirm", "delete")
    tdk(
        "table",
        "delete",
        "--proj",
        proj,
        "--coll",
        LAB,
        "--name",
        "watchlist",
        "--confirm",
        "delete",
    )
    return "graph -tfr_watch -watchlist"


def _reset(proj: str) -> str:
    """Step 5: the subscriber, then the whole collection, its function and
    tables with it: the graph is back where it began."""
    tdk(
        "fn",
        "delete",
        "--proj",
        proj,
        "--coll",
        "out",
        "--name",
        "sub_rollup",
        "--confirm",
        "delete",
    )
    tdk("collection", "delete", "--proj", proj, "--name", LAB, "--confirm", "delete")
    return "graph -sub_rollup -lab"


#: The steps the graph takes, one every EVOLVE_EVERY cycles, round and round.
EVOLUTION = (_grow, _change, _extend, _prune, _reset)


def evolve(proj: str, cycle: int) -> str | None:
    """The graph's step for this cycle, if it takes one."""
    if cycle % EVOLVE_EVERY:
        return None
    return EVOLUTION[(cycle // EVOLVE_EVERY - 1) % len(EVOLUTION)](proj)


def cycle_once(args: argparse.Namespace, cycle: int, root: Path, since: dict) -> str:
    """One cycle: each source changed, the files published, old stalls
    cancelled -- each step on its own, so one failing (a database busy, a
    trigger refused) is said in the note and the others still run."""
    did: list[str] = []

    def step(label: str, action) -> None:
        try:
            said = action()
            did.append(said or label)
        except TddError as error:
            did.append(f"{label} FAILED")
            print(f"cycle {cycle}: {label} failed: {error}", file=sys.stderr, flush=True)

    step("billing", lambda: modify(args.billing, "--ops", "Mix", "--sets", "3"))
    step(
        "bank",
        lambda: modify(args.bank, "--entity", "accounts,ledger", "--ops", "Mix", "--sets", "3"),
    )
    varied = cycle % VARY_EVERY == 0
    step(
        "events varied" if varied else "events",
        lambda: modify(
            args.events,
            "--entity",
            "departments,employees",
            *(("--schema-changes", "ALL") if varied else ()),
        ),
    )
    if cycle % SKIP_FILES_EVERY != 0:
        step("files", lambda: modify(args.files, "--entity", FILE_ENTITIES, "--ops", "Insert"))
    else:
        did.append("no files")
    fail = cycle % FAIL_EVERY == 0
    write_control(root, cycle, fail)
    if fail:
        did.append("audit fails")
    step(
        "trigger",
        lambda: (
            tdk(
                "fn",
                "trigger",
                "--proj",
                args.proj,
                "--coll",
                FILES_SRC,
                "--name",
                FILES_PUB,
                "--plan-name",
                f"live-{cycle:06d}",
                "--no-wait",
            )
            and None
        ),
    )

    if cycle % EVOLVE_EVERY == 0:
        step("graph", lambda: evolve(args.proj, cycle))

    def cancel() -> str | None:
        n = cancel_old_stalls(args.proj, since)
        return f"{n} stalled plan(s) cancelled" if n else "no stall"

    step("stalls", cancel)
    return ", ".join(d for d in did if d != "no stall")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--proj", required=True)
    for name in ("billing", "bank", "events", "files"):
        parser.add_argument(f"--{name}", required=True, metavar="DOMAIN")
    parser.add_argument("--every", type=float, default=60.0)
    parser.add_argument("--cycles", type=int, default=0)
    parser.add_argument("--profile", default="")
    args = parser.parse_args(argv)
    if args.profile:
        PROFILE[:] = ["--profile", args.profile]
    cycles = int(os.environ.get("LIVE_CYCLES") or args.cycles)

    root = base_path(args.files)
    since: dict[str, float] = {}
    cycle = 0
    while cycles <= 0 or cycle < cycles:
        cycle += 1
        started = time.monotonic()
        try:
            did = cycle_once(args, cycle, root, since)
        except (TddError, OSError) as error:
            # A cycle that fails past its steps (the control file not written)
            # is said and the project goes on changing: the run is only ever
            # killed.
            did = f"failed: {error}"
            print(f"cycle {cycle}: {did}", file=sys.stderr, flush=True)
        print(f"cycle {cycle}: {did}", flush=True)
        note(f"cycle {cycle}: {did}")
        rest = args.every - (time.monotonic() - started)
        if rest > 0 and (cycles <= 0 or cycle < cycles):
            time.sleep(rest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
