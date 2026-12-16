#
# Copyright 2026 Tabsdata Inc.
#
"""A connector lane's check step: what it read and wrote, against the system.

    check.py source --system S --domain D --proj P [--profile NAME]
    check.py bulk-source --system S --domain D --proj P [--profile NAME]
    check.py dest-setup --system S --domain D
    check.py dest --system S --domain D [--proj P] [--profile NAME]

``source`` compares the lane's source tables with the domain's seed, read from
the database itself (`xpharness.systems`): the same row count for each, and
the same total of a numeric column; ``bulk-source`` the same for a bulk source
lane's tables, read from the ``employees`` model (`BULK_SOURCES`). ``dest-setup`` drops the destination
tables, so a run starts from nothing however often it runs, and with
``--create`` makes the two a destination writes into when it creates none
itself (StarRocks); ``dest`` reads them
back after the lane wrote `ROWS` twice through each mode, and fails unless
append holds them twice, replace once, and the subscriber that returned None
made no table at all; with ``--upsert`` (MongoDB) also that the upserted
collection holds them once, each document's ``_id`` its ``code``.

Standard library at import; the database client comes with the step's
``reqs`` and is imported by `xpharness.systems`.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from decimal import Decimal

from . import systems

#: What the destination lanes write, each run: a column of each kind.
ROWS = (
    ("USA", "United States", 331002651),
    ("ESP", "Spain", 47351567),
    ("JPN", "Japan", 125836021),
)
ROW_COLUMNS = ("code", "name", "population")
#: Their SQL types, for a destination that cannot create its table on write.
ROW_TYPES = ("VARCHAR(255)", "VARCHAR(255)", "BIGINT")
#: How many times the destination lane runs its publisher.
RUNS = 2
APPEND, REPLACE, NONE = "cap_append", "cap_replace", "cap_none"
#: MongoDB's upsert by id: ``code`` the document's ``_id``.
UPSERT, UPSERT_ID = "cap_upsert", "code"
#: A document store's own key, not one of the rows' columns.
DOC_ID = "_id"

#: A source table, the seed table it reads, and a numeric column to total.
SOURCES = (
    ("country", "country", "population"),
    ("city", "city", "population"),
    ("language", "country_language", None),
)
#: The same for a bulk source lane, which reads the ``employees`` model.
BULK_SOURCES = (
    ("departments", "departments", None),
    ("employees", "employees", "emp_no"),
    ("salaries", "salaries", "salary"),
)


def _value(v):
    """A value as the expectation spells it: an integral number an int,
    whatever type the driver read it as (Oracle's NUMBER, ...)."""
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, (int, float, Decimal)) and v == int(v):
        return int(v)
    if isinstance(v, str):
        return v.rstrip()  # a CHAR column pads
    return v


def _tdk(proj: str, table: str, profile: list[str], *args: str) -> dict:
    from tdd import tdd  # on a python step's path: xp's scriptlib

    out = tdd(
        "tdk", "table", "data", "--proj", proj, "--coll", "src", "--name", table,
        *args, "--format", "jsonb", *profile,
    )  # fmt: skip
    return json.loads(out)


def _column(proj: str, table: str, name: str, profile: list[str]) -> str:
    """`name` as the table spells it: Oracle and Db2 publish an unquoted
    identifier upper-cased, and the table's SQL tells the two apart."""
    columns = [c["name"] for c in _tdk(proj, table, profile, "--len", "1")["columns"]]
    return next(c for c in columns if c.lower() == name)


def _db_rows(db: systems.Db, table: str) -> tuple[list[str], list[tuple]]:
    columns, rows = db.read(table)
    return [c.lower() for c in columns], rows


def check_source(args, db: systems.Db, sources=SOURCES) -> list[str]:
    problems: list[str] = []
    for table, seed, total in sources:
        columns, rows = db.read_model(seed)
        columns = [c.lower() for c in columns]
        want_n = len(rows)
        want_sum = (
            sum(_value(r[columns.index(total)]) or 0 for r in rows) if total else None
        )
        select = "count(*) AS n"
        if total:
            column = _column(args.proj, table, total, args.prof)
            # Summed as BIGINT: the world's population overflows the 32-bit column,
            # and the server's SQL then panics on the sum (a 500) instead of widening.
            select += f', sum(CAST("{column}" AS BIGINT)) AS s'
        sql = f"SELECT {select} FROM {table}"
        got = _tdk(args.proj, table, args.prof, "--sql", sql).get("rows", [])
        got_n = int(got[0]["n"]) if got else None
        if got_n != want_n:
            problems.append(f"{table}: {got_n} row(s), the database's {seed} {want_n}")
        if total and got and _value(got[0]["s"]) != want_sum:
            problems.append(
                f"{table}: {total} totals {got[0]['s']}, the database's {seed} {want_sum}"
            )
    return problems


def check_dest(args, db: systems.Db) -> list[str]:
    problems: list[str] = []
    want_once = Counter(ROWS)
    tables = [(APPEND, RUNS), (REPLACE, 1)] + ([(UPSERT, 1)] if args.upsert else [])
    for table, times in tables:
        try:
            columns, rows = _db_rows(db, table)
        except Exception as e:  # the driver's own: the table is not there
            problems.append(f"{table}: not readable: {type(e).__name__}: {str(e)[:200]}")
            continue
        if table == UPSERT:
            ids = [r[columns.index(DOC_ID)] for r in rows]
            codes = [r[columns.index(UPSERT_ID)] for r in rows]
            if ids != codes:
                problems.append(f"{table}: _id {ids}, expected each document's {UPSERT_ID} {codes}")
        if DOC_ID in columns:
            keep = [i for i, c in enumerate(columns) if c != DOC_ID]
            columns = [columns[i] for i in keep]
            rows = [tuple(r[i] for i in keep) for r in rows]
        if sorted(columns) != sorted(ROW_COLUMNS):
            problems.append(f"{table}: columns {columns}, expected {list(ROW_COLUMNS)}")
            continue
        got = Counter(tuple(_value(r[columns.index(c)]) for c in ROW_COLUMNS) for r in rows)
        want = Counter({row: n * times for row, n in want_once.items()})
        if got != want:
            problems.append(f"{table}: holds {dict(got)}, expected {dict(want)}")
    try:
        db.read(NONE)
        problems.append(f"{NONE}: exists, but its subscriber returned None")
    except Exception:  # noqa: BLE001 -- not there, as it should be
        pass
    return problems


def main(argv: list[str] | None = None) -> int:
    from tdd import note  # on a python step's path: xp's scriptlib

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=("source", "bulk-source", "dest-setup", "dest"))
    parser.add_argument("--system", required=True)
    parser.add_argument("--domain", required=True)
    parser.add_argument("--proj", default="")
    parser.add_argument("--profile", default="")
    parser.add_argument(
        "--create",
        action="store_true",
        help=f"dest-setup also creates {APPEND} and {REPLACE} (StarRocks)",
    )
    parser.add_argument(
        "--upsert", action="store_true", help=f"also {UPSERT}: upserted by {UPSERT_ID} as _id"
    )
    args = parser.parse_args(argv)
    args.prof = ["--profile", args.profile] if args.profile else []
    db = systems.open_db(args.system, systems.domain_meta(args.domain))
    try:
        if args.action == "dest-setup":
            tables = (APPEND, REPLACE, NONE) + ((UPSERT,) if args.upsert else ())
            for table in tables:
                db.drop(table)
            note(f"dropped {', '.join(tables)}")
            if args.create:
                spec = ", ".join(
                    f"{db.quote(c)} {t}" for c, t in zip(ROW_COLUMNS, ROW_TYPES, strict=True)
                )
                for table in (APPEND, REPLACE):
                    db.execute(f"CREATE TABLE {db.quote(table)} ({spec})")
                note(f"created {APPEND} and {REPLACE}: the destination makes none on write")
            return 0
        if args.action == "source":
            problems = check_source(args, db)
        elif args.action == "bulk-source":
            problems = check_source(args, db, BULK_SOURCES)
        else:
            problems = check_dest(args, db)
    finally:
        db.close()
    for p in problems:
        note(p)
    if problems:
        return 1
    note(f"{args.action}: the {args.system} tables hold what the lane read and wrote")
    return 0


if __name__ == "__main__":
    sys.exit(main())
