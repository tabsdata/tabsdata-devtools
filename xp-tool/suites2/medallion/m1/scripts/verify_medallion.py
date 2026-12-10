#
# Copyright 2026 Tabsdata Inc.
#
"""Check that a medallion run went through: every plan finished, and every
layer's table holds data.

    verify_medallion.py --proj P [--layers bronze,silver,gold] [--profile NAME]

Fails unless every plan of the project is ``Finished``, and every table of
every collection whose name ends in ``_<layer>`` has a latest version that is
``Committed`` with rows (a table matching ``--may-be-empty`` may have none:
an SCD2 expired table holds nothing on a first run). A pipeline that ran but lost a layer -- a transformer
that wrote nothing, a join that matched nothing -- leaves an empty table, which
the monitor alone would not see.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from fnmatch import fnmatch

from tdd import TddError, listing, note  # on the path: xp runs a python step with it


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--proj", required=True)
    parser.add_argument("--layers", default="bronze,silver,gold")
    parser.add_argument(
        "--may-be-empty",
        default="*expired*",
        help="comma-separated table patterns that may hold no rows: an SCD2 expired "
        "table has none until a later run changes an entity",
    )
    parser.add_argument("--profile", default="")
    args = parser.parse_args(argv)
    profile = ["--profile", args.profile] if args.profile else []
    layers = tuple(f"_{layer}" for layer in args.layers.split(","))
    empty_ok = [p for p in args.may_be_empty.split(",") if p]
    problems: list[str] = []

    plans = listing("plan", "list", "--proj", args.proj, *profile)
    statuses = Counter(p.get("status_name") for p in plans)
    unfinished = {s: n for s, n in statuses.items() if s != "Finished"}
    if unfinished:
        problems.append(f"plans not Finished: {unfinished} of {len(plans)}")

    colls = [
        c["name"]
        for c in listing("collection", "list", "--proj", args.proj, *profile)
        if c["name"].endswith(layers)
    ]
    if not colls:
        problems.append(f"no collection ends in any of {layers}")
    tables = 0
    for coll in sorted(colls):
        for table in listing("table", "list", "--proj", args.proj, "--coll", coll, *profile):
            name = table["name"]
            tables += 1
            try:
                versions = listing(
                    "table", "versions", "--proj", args.proj, "--coll", coll, "--name", name,
                    *profile,
                )  # fmt: skip
            except TddError as e:
                problems.append(f"{coll}/{name}: versions not readable: {str(e)[:160]}")
                continue
            latest = versions[0] if versions else None
            if latest is None:
                problems.append(f"{coll}/{name}: no version")
            elif latest.get("status_name") != "Committed":
                problems.append(f"{coll}/{name}: latest version {latest.get('status_name')}")
            elif not int(latest.get("row_count") or 0) and not any(
                fnmatch(name, pattern) for pattern in empty_ok
            ):
                problems.append(f"{coll}/{name}: latest version holds no rows")
    for p in problems[:40]:
        note(p)
    if problems:
        note(f"{len(problems)} problem(s) over {len(plans)} plan(s) and {tables} table(s)")
        return 1
    note(
        f"{len(plans)} plan(s) Finished; {tables} table(s) over {len(colls)} "
        "layer collection(s) committed with rows"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
