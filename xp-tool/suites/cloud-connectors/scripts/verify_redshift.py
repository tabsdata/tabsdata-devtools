#
# Copyright 2026 Tabsdata Inc.
#
"""Check the tables a Redshift capability lane wrote against the phase just run.

    verify_redshift.py --lane provisioned|serverless --domain DOMAIN --phase first|again

Reads every target straight from Redshift -- not through tabsdata, which is
what is under test, and which has no Redshift source to read them back with --
and fails unless each holds exactly the rows and columns its phase says, and
unless the subscribers left nothing in the domain's staging prefix (a write
empties its folder before and after it runs):

- ``first``: after the suite's triggers and its monitor. Every subscriber of
  the lane's ``functions/caps_redshift<lane>.py`` has written once; a table
  whose function returns None does not exist.
- ``again``: after a second ``caps_rows``. The appended tables hold the rows
  twice, the replaced one once; on the provisioned lane ``cap_watermark``
  holds each batch under the id of its own transaction.

The lanes split the connector's settings: provisioned writes in a transaction
(a replace DELETEs), stamps a watermark column and returns None; serverless
writes with ``transactional=False`` (a replace TRUNCATEs) and two tables from
one function.

The connection is the domain's, from ``tdd domain info --format json``, as the
system's administrator: on a serverless workgroup the tables belong to the
database user the access key maps to (``IAM:<name>``), which the domain's own
user cannot read. The JSON is tdd's event stream; the descriptor is a field of
its ``ok`` event. The rows are the frames of ``functions/caps_datagen.py``,
repeated here: that module needs polars and tabsdata to import, and a drift
between the two fails this check.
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
WIDE = ["code", "name", "population"]
NARROW = ["code", "name"]
#: The provisioned lane's watermark column (``redshift_out_watermark``).
WATERMARK = "td_trx"

#: A table's expectation: its columns in order, its rows, and for a watermarked
#: table the number of distinct transaction ids its rows carry, each on an
#: equal share. None: the table must not exist.
Expected = tuple[list[str], list[dict], int] | None

# lane -> phase -> table -> what it holds. A phase lists every table it can
# vouch for, not only the ones it changed.
LANES: dict[str, dict[str, dict[str, Expected]]] = {
    "provisioned": {
        "first": {
            "cap_append": (WIDE, ROWS, 0),
            "cap_replace": (WIDE, ROWS, 0),
            "cap_none": None,
            "cap_watermark": ([*WIDE, WATERMARK], ROWS, 1),
        },
        "again": {
            "cap_append": (WIDE, ROWS * 2, 0),
            "cap_replace": (WIDE, ROWS, 0),
            "cap_none": None,
            "cap_watermark": ([*WIDE, WATERMARK], ROWS * 2, 2),
        },
    },
    "serverless": {
        "first": {
            "cap_append": (WIDE, ROWS, 0),
            "cap_replace": (WIDE, ROWS, 0),
            "cap_multi_rows": (WIDE, ROWS, 0),
            "cap_multi_names": (NARROW, NAMES, 0),
        },
        "again": {
            "cap_append": (WIDE, ROWS * 2, 0),
            "cap_replace": (WIDE, ROWS, 0),
            "cap_multi_rows": (WIDE, ROWS * 2, 0),
            "cap_multi_names": (NARROW, NAMES * 2, 0),
        },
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


def _counted(rows: list[dict]) -> Counter[str]:
    """Rows as a multiset: a scan promises no order, and a table may hold a row twice."""
    return Counter(json.dumps(row, sort_keys=True) for row in rows)


def check(cursor, schema: str, table: str, expected: Expected) -> list[str]:
    """What is wrong with `table`, one line each; empty when it is as planned."""
    cursor.execute(
        "SELECT 1 FROM information_schema.tables WHERE table_schema = %s AND table_name = %s",
        (schema, table),
    )
    exists = cursor.fetchone() is not None
    if expected is None:
        return [f"{table} exists, and nothing was written to it"] if exists else []
    if not exists:
        return [f"{table} does not exist"]
    columns, rows, stamps = expected
    cursor.execute(f'SELECT * FROM "{schema}"."{table}"')
    actual_columns = [column[0] for column in cursor.description]
    if actual_columns != columns:
        return [f"{table} has the columns {actual_columns}, expected {columns}"]
    held = [dict(zip(actual_columns, row)) for row in cursor.fetchall()]
    problems = []
    if stamps:
        ids = Counter(row.pop(WATERMARK) for row in held)
        share = len(rows) // stamps
        if None in ids or len(ids) != stamps or set(ids.values()) != {share}:
            problems.append(
                f"{table}: {WATERMARK} holds {dict(ids)}, expected {stamps} transaction id(s) "
                f"on {share} row(s) each"
            )
    actual, wanted = _counted(held), _counted(rows)
    if actual != wanted:
        problems.append(f"{table} holds {actual.total()} row(s), expected {wanted.total()}:")
        problems += [f"  {n} too many of {row}" for row, n in sorted((actual - wanted).items())]
        problems += [f"  {n} too few of {row}" for row, n in sorted((wanted - actual).items())]
    return problems


def staged(meta: dict[str, str]) -> list[str]:
    """What is left under the domain's staging prefix: nothing, once every write
    has ended."""
    import boto3

    s3 = boto3.client(
        "s3",
        region_name=meta["REGION"],
        aws_access_key_id=meta["ACCESS_KEY"],
        aws_secret_access_key=meta["SECRET_KEY"],
    )
    prefix = meta["STAGING_PATH"].strip("/") + "/"
    got = s3.list_objects_v2(Bucket=meta["BUCKET"], Prefix=prefix, MaxKeys=20)
    return [item["Key"] for item in got.get("Contents", [])]


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--lane", required=True, choices=sorted(LANES))
    parser.add_argument("--domain", required=True, help="the redshift domain the lane writes to")
    parser.add_argument("--phase", required=True, choices=("first", "again"))
    args = parser.parse_args(argv)

    try:
        meta = domain_meta(args.domain)
    except TddError as e:
        print(e, file=sys.stderr)
        return 1

    tables = LANES[args.lane][args.phase]
    schema = meta.get("SCHEMA") or "public"
    problems = []
    try:
        conn = connect(meta)
    except Exception as e:  # the driver's own: no route, no login, ...
        print(f"redshift {meta.get('HOST', '')}: cannot connect: {e}", file=sys.stderr)
        return 1
    try:
        cursor = conn.cursor()
        for table, expected in tables.items():
            try:
                problems += check(cursor, schema, table, expected)
            except Exception as e:  # the driver's own error: no access, ...
                problems.append(f"{table}: cannot read it: {e}")
    finally:
        conn.close()
    try:
        left = staged(meta)
    except Exception as e:  # boto3's own: no access, ...
        problems.append(f"the staging prefix cannot be listed: {e}")
    else:
        if left:
            problems.append(f"the writes left {len(left)} or more file(s) staged: {', '.join(left[:5])}")
    database = meta.get("DATABASE", args.domain)
    if problems:
        print(f"redshift {args.lane} {database} after {args.phase}:", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        note(f"{args.phase}: {len(problems)} problem(s) in {database}")
        return 1
    note(f"{args.phase}: {len(tables)} table(s) in {database} as planned, nothing left staged")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
