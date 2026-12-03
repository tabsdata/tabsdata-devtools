#
# Copyright 2026 Tabsdata Inc.
#
"""Check that Redshift's ``booking_fare`` holds every row the generated files hold.

    verify_booking_redshift.py --domain DOMAIN --manifest FILE

After the suite's monitor: ``functions/booking_volume.py`` loaded the files
``gen_booking_files.py`` wrote and listed in ``--manifest``, added
``fare_class`` and replaced ``booking_fare`` in the redshiftserverless domain.
Read straight from Redshift, as the system's administrator (on a workgroup the
table belongs to the database user the access key maps to, ``IAM:<name>``,
which the domain's own user cannot read): the columns are the booking's and
``fare_class``, the row count and the distinct ``booking_id`` count are the
manifest's, and every ``fare_class`` is one of the three. Counting, not
comparing rows: at billions of rows an aggregate is all that can be read back.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from tdd import TddError, note, tdd  # on the path: xp runs a python step with it

TABLE = "booking_fare"
COLUMNS = ["booking_id", "flight_id", "seat", "passenger_id", "price", "fare_class"]
FARE_CLASSES = ("first", "business", "economy")


def domain_meta(domain: str) -> dict[str, str]:
    """The domain descriptor's meta, from the `ok` event of tdd's JSON stream."""
    out = tdd("domain", "info", "--domain", domain, "--format", "json")
    for line in out.splitlines():
        event = json.loads(line) if line.startswith("{") else {}
        if event.get("event") == "ok" and event.get("descriptors"):
            return event["descriptors"][0]["meta"]
    raise TddError(("domain", "info", "--domain", domain), 0, f"no descriptor in:\n{out}")


def connect(meta: dict[str, str]):
    import psycopg2

    conn = psycopg2.connect(
        host=meta["HOST"],
        port=int(meta["PORT"]),
        dbname=meta["DATABASE"],
        user=meta["SYS_ADMIN_USER"],
        password=meta["SYS_ADMIN_PASSWORD"],
        sslmode="require",
        connect_timeout=30,
    )
    conn.autocommit = True
    return conn


def check(cursor, schema: str, expected_rows: int) -> list[str]:
    """What is wrong with the table, one line each; empty when it is as loaded."""
    cursor.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = %s AND table_name = %s ORDER BY ordinal_position",
        (schema, TABLE),
    )
    columns = [row[0] for row in cursor.fetchall()]
    if not columns:
        return [f"{schema}.{TABLE} does not exist"]
    if columns != COLUMNS:
        return [f"{TABLE} has the columns {columns}, expected {COLUMNS}"]
    cursor.execute(
        f'SELECT COUNT(*), COUNT(DISTINCT booking_id), '
        f"SUM(CASE WHEN fare_class IN %s THEN 0 ELSE 1 END) "
        f'FROM "{schema}"."{TABLE}"',
        (FARE_CLASSES,),
    )
    rows, distinct, bad_class = cursor.fetchone()
    problems = []
    if rows != expected_rows:
        problems.append(f"{TABLE} holds {rows} row(s), the files {expected_rows}")
    if distinct != rows:
        problems.append(f"{TABLE} holds {rows - distinct} duplicate booking_id(s)")
    if bad_class:
        problems.append(f"{TABLE} holds {bad_class} row(s) whose fare_class is not one of {FARE_CLASSES}")
    return problems


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--domain", required=True, help="the redshift domain written to")
    parser.add_argument("--manifest", required=True, type=Path, help="gen_booking_files.py's --manifest")
    args = parser.parse_args(argv)

    try:
        expected = json.loads(args.manifest.read_text(encoding="utf-8"))["rows"]
        meta = domain_meta(args.domain)
    except (OSError, ValueError, KeyError, TddError) as e:
        print(e, file=sys.stderr)
        return 1
    schema = meta.get("SCHEMA") or "public"
    try:
        conn = connect(meta)
    except Exception as e:  # the driver's own: no route, no login, ...
        print(f"redshift {meta.get('HOST', '')}: cannot connect: {e}", file=sys.stderr)
        return 1
    try:
        problems = check(conn.cursor(), schema, expected)
    finally:
        conn.close()
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    note(f"{TABLE}: {expected} rows, as the files")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
