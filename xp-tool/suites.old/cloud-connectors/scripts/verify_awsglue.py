#
# Copyright 2026 Tabsdata Inc.
#
"""Check the tables the AWS Glue suite wrote against the phase just run.

    verify_awsglue.py --domain DOMAIN --phase first|again|evolved

Reads every target straight from the Glue Data Catalog with pyiceberg -- not
through tabsdata, which is what is under test, and which has no Glue source to
read them back with -- and fails unless each holds exactly the rows and columns
its phase says:

- ``first``: after the suite's triggers and its monitor. Every subscriber of
  ``functions/caps_awsglue.py`` has written once; ``cap_none``, whose function
  returns None, does not exist.
- ``again``: after a second ``caps_rows``. The appended tables hold the rows
  twice, the replaced one once.
- ``evolved``: after ``caps_evo_v2``. ``cap_evolve`` has gained ``population``,
  NULL in the rows written before it.

Loading a table through an Iceberg catalog is itself the check that Glue holds
it as an Iceberg table. Each must also sit under the domain's own prefix, where
the connection's ``base_path`` puts it and destroying the domain clears it.

The catalog is the domain's own, from ``tdd domain info --format json``: its
``CATALOG_DEFINITION`` is the ``pyiceberg.catalog.load_catalog`` keywords tdd
records for it, and ``GLUE_DATABASE`` the database the suite's connection
template names. The JSON is tdd's event stream; the descriptor is a field of its
``ok`` event.

The rows are the frames of ``functions/caps_datagen.py``, repeated here: that
module needs polars and tabsdata to import, and a drift between the two fails
this check.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter

from tdd import TddError, note, tdd  # on the path: xp runs a python step with it

ROWS = [
    {"code": "USA", "name": "United States", "population": 331002651},
    {"code": "ESP", "name": "Spain", "population": 47351567},
    {"code": "JPN", "name": "Japan", "population": 125836021},
]
NAMES = [{"code": row["code"], "name": row["name"]} for row in ROWS]
EVO_V1 = [
    {"code": "USA", "name": "United States"},
    {"code": "ESP", "name": "Spain"},
]
EVO_V2 = [
    {"code": "JPN", "name": "Japan", "population": 125836021},
    {"code": "DEU", "name": "Germany", "population": 83240525},
]
WIDE = ["code", "name", "population"]
NARROW = ["code", "name"]

# phase -> table -> (columns in order, rows), or None for a table that must not
# exist. A phase lists every table it can vouch for, not only the ones it changed.
PHASES: dict[str, dict[str, tuple[list[str], list[dict]] | None]] = {
    "first": {
        "cap_append": (WIDE, ROWS),
        "cap_replace": (WIDE, ROWS),
        "cap_none": None,
        "cap_multi_rows": (WIDE, ROWS),
        "cap_multi_names": (NARROW, NAMES),
        "cap_evolve": (NARROW, EVO_V1),
    },
    "again": {
        "cap_append": (WIDE, ROWS * 2),
        "cap_replace": (WIDE, ROWS),
        "cap_none": None,
        "cap_multi_rows": (WIDE, ROWS * 2),
        "cap_multi_names": (NARROW, NAMES * 2),
    },
    "evolved": {
        "cap_evolve": (WIDE, [{**row, "population": None} for row in EVO_V1] + EVO_V2),
    },
}


def domain_meta(domain: str) -> dict[str, str]:
    """The domain descriptor's meta. `--format json` is tdd's event stream, one
    JSON object a line; the descriptors are fields of the run's `ok` event."""
    out = tdd("domain", "info", "--domain", domain, "--format", "json")
    for line in out.splitlines():
        event = json.loads(line) if line.startswith("{") else {}
        if event.get("event") == "ok" and event.get("descriptors"):
            return event["descriptors"][0]["meta"]
    raise TddError(("domain", "info", "--domain", domain), 0, f"no descriptor in:\n{out}")


def _counted(rows: list[dict]) -> Counter[str]:
    """Rows as a multiset: a scan promises no order, and a table may hold a row twice."""
    return Counter(json.dumps(row, sort_keys=True) for row in rows)


def check(catalog, database: str, root: str, table: str, expected) -> list[str]:
    """What is wrong with `table`, one line each; empty when it is as planned."""
    ident = (database, table)
    if expected is None:
        return [f"{table} exists, and nothing was written to it"] if catalog.table_exists(ident) else []
    if not catalog.table_exists(ident):
        return [f"{table} does not exist"]
    columns, rows = expected
    held = catalog.load_table(ident)
    problems = []
    location = held.location().rstrip("/")
    if not location.startswith(root.rstrip("/") + "/"):
        problems.append(f"{table} is at {location}, outside the domain's {root}")
    actual_columns = [field.name for field in held.schema().fields]
    if actual_columns != columns:
        return problems + [f"{table} has the columns {actual_columns}, expected {columns}"]
    actual = _counted(held.scan().to_arrow().to_pylist())
    wanted = _counted(rows)
    if actual != wanted:
        problems.append(f"{table} holds {actual.total()} row(s), expected {wanted.total()}:")
        problems += [f"  {n} too many of {row}" for row, n in sorted((actual - wanted).items())]
        problems += [f"  {n} too few of {row}" for row, n in sorted((wanted - actual).items())]
    return problems


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--domain", required=True, help="the awsglue domain the suite writes to")
    parser.add_argument("--phase", required=True, choices=sorted(PHASES))
    args = parser.parse_args(argv)

    try:
        meta = domain_meta(args.domain)
    except TddError as e:
        print(e, file=sys.stderr)
        return 1

    from pyiceberg.catalog import load_catalog

    definition = json.loads(meta["CATALOG_DEFINITION"])
    catalog = load_catalog(definition.pop("name", "default"), **definition)
    database, root = meta["GLUE_DATABASE"], meta["TABLE_LOCATION"]

    problems = []
    tables = PHASES[args.phase]
    for table, expected in tables.items():
        try:
            problems += check(catalog, database, root, table, expected)
        except Exception as e:  # the catalog's or the store's own error: no access, ...
            problems.append(f"{table}: cannot read it: {e}")
    if problems:
        print(f"awsglue {database} after {args.phase}:", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        note(f"{args.phase}: {len(problems)} problem(s) in {database}")
        return 1
    note(f"{args.phase}: {len(tables)} table(s) in {database} as planned")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
