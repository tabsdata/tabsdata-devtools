#
# Copyright 2026 Tabsdata Inc.
#
"""A domain's system, read and changed from a check step: the readback.

A check step reads what a lane wrote from the system itself -- not through
tabsdata, which is what is under test. The connection is the domain's own,
from ``tdd domain info --format json``: the ``ok`` event carries the
descriptor. A SQL system is reached through SQLAlchemy over the descriptor's
credential-bearing URI, with the driver the step's ``reqs`` provide; a
warehouse or MongoDB through its own client, and AWS Glue through the pyiceberg catalog
the descriptor defines. Redshift is read as the system's administrator, whose
credentials the descriptor carries: on a serverless workgroup the tables belong
to the database user the access key maps to (``IAM:<name>``), which the
domain's own user can neither read nor drop. Each client is imported only for
the system asked for.

Standard library at import: the clients are imported by the class that uses
them, and ``tdd`` (xp's scriptlib, on a python step's path) by `domain_meta`.
"""

from __future__ import annotations

import json
import re


def domain_meta(domain: str) -> dict[str, str]:
    from tdd import TddError, tdd  # on a python step's path: xp's scriptlib

    out = tdd("domain", "info", "--domain", domain, "--format", "json")
    for line in out.splitlines():
        event = json.loads(line) if line.startswith("{") else {}
        if event.get("event") == "ok" and event.get("descriptors"):
            return event["descriptors"][0]["meta"]
    raise TddError(("domain", "info", "--domain", domain), 0, f"no descriptor in:\n{out}")


# ------------------------------------------------------------- databases ----


class Db:
    """A lane's database: read a table, drop one, run a statement."""

    def read(self, table: str) -> tuple[list[str], list[tuple]]:
        raise NotImplementedError

    def read_model(self, table: str) -> tuple[list[str], list[tuple]]:
        """A table of the domain's model, which `tdd domain create-model`
        made with the system's own DDL: as `read` reads a table, unless the
        two name it differently."""
        return self.read(table)

    def drop(self, table: str) -> None:
        raise NotImplementedError

    def execute(self, sql: str) -> None:
        raise NotImplementedError

    def close(self) -> None:
        pass


class SqlAlchemyDb(Db):
    # A missing table, as each database without DROP TABLE IF EXISTS says it.
    _MISSING = re.compile(r"ORA-00942|SQL0204N", re.IGNORECASE)

    def __init__(self, meta: dict[str, str]):
        from sqlalchemy import create_engine

        uri = meta.get("SQLALCHEMY_URI") or meta.get("EXTERNAL_SQLALCHEMY_URI")
        if not uri:
            raise RuntimeError("the domain descriptor has no SQLALCHEMY_URI")
        self.engine = create_engine(uri)
        # The quoting the connector's own SQLAlchemy writes with: a lower-case
        # name goes unquoted, so Oracle and Db2 fold it as they folded the table.
        self.quote = self.engine.dialect.identifier_preparer.quote
        self.if_exists = self.engine.dialect.name not in ("oracle", "ibm_db_sa")

    def read(self, table):
        from sqlalchemy import text

        with self.engine.connect() as conn:
            result = conn.execute(text(f"SELECT * FROM {self.quote(table)}"))
            return list(result.keys()), [tuple(row) for row in result]

    def drop(self, table):
        if self.if_exists:
            self.execute(f"DROP TABLE IF EXISTS {self.quote(table)}")
            return
        try:
            self.execute(f"DROP TABLE {self.quote(table)}")
        except Exception as e:  # the driver's own
            if not self._MISSING.search(str(e)):
                raise

    def execute(self, sql):
        from sqlalchemy import text

        with self.engine.begin() as conn:
            conn.execute(text(sql))

    def close(self):
        self.engine.dispose()


class BigQueryDb(Db):
    def __init__(self, meta):
        from google.cloud import bigquery

        key = meta["SERVICE_ACCOUNT_KEY"]
        if key.lstrip().startswith("{"):
            self.client = bigquery.Client.from_service_account_info(
                json.loads(key), project=meta["PROJECT"]
            )
        else:
            self.client = bigquery.Client.from_service_account_json(key, project=meta["PROJECT"])
        self.prefix = f"{meta['PROJECT']}.{meta['DATASET']}"

    def read(self, table):
        result = self.client.query(f"SELECT * FROM `{self.prefix}.{table}`").result()
        return [field.name for field in result.schema], [tuple(row.values()) for row in result]

    def drop(self, table):
        self.execute(f"DROP TABLE IF EXISTS `{self.prefix}.{table}`")

    def execute(self, sql):
        self.client.query(sql).result()


class SnowflakeDb(Db):
    """The connector double-quotes a table name as written, so the tables are the
    lower-case ``"evo_..."``; database and schema are set as it sets them."""

    def __init__(self, meta):
        import snowflake.connector

        def ident(name: str) -> str:
            return (
                name
                if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]*", name)
                else '"' + name.replace('"', '""') + '"'
            )

        self.conn = snowflake.connector.connect(
            account=meta["ACCOUNT"],
            user=meta["USERNAME"],
            password=meta["PAT"],
            warehouse=meta["WAREHOUSE"],
        )
        self.cursor = self.conn.cursor()
        self.cursor.execute(f"USE DATABASE {ident(meta['DATABASE'])}")
        self.cursor.execute(f"USE SCHEMA {ident(meta['SCHEMA'])}")

    def read(self, table):
        self.cursor.execute(f'SELECT * FROM "{table}"')
        return [column[0] for column in self.cursor.description], self.cursor.fetchall()

    def read_model(self, table):
        # The model's DDL names its tables bare, so Snowflake folded them to upper case.
        self.cursor.execute(f"SELECT * FROM {table}")
        return [column[0] for column in self.cursor.description], self.cursor.fetchall()

    def drop(self, table):
        self.execute(f'DROP TABLE IF EXISTS "{table}"')

    def execute(self, sql):
        self.cursor.execute(sql)

    def close(self):
        self.conn.close()


class DatabricksDb(Db):
    def __init__(self, meta):
        from databricks import sql

        host = meta["HOST"].replace("https://", "").replace("http://", "").rstrip("/")
        self.conn = sql.connect(
            server_hostname=host,
            http_path=f"/sql/1.0/warehouses/{meta['WAREHOUSE_ID']}",
            access_token=meta["TOKEN"],
            catalog=meta["CATALOG"],
            schema=meta["SCHEMA"],
        )

    def read(self, table):
        with self.conn.cursor() as cursor:
            cursor.execute(f"SELECT * FROM {table}")
            return [column[0] for column in cursor.description], [
                tuple(r) for r in cursor.fetchall()
            ]

    def drop(self, table):
        self.execute(f"DROP TABLE IF EXISTS {table}")

    def execute(self, sql):
        with self.conn.cursor() as cursor:
            cursor.execute(sql)

    def close(self):
        self.conn.close()


class GlueDb(Db):
    """The domain's Glue database, through the pyiceberg catalog its descriptor
    defines (``CATALOG_DEFINITION``: the ``load_catalog`` keywords). It creates
    nothing: a write makes its Iceberg table, 32-bit columns included."""

    def __init__(self, meta):
        from pyiceberg.catalog import load_catalog

        definition = json.loads(meta["CATALOG_DEFINITION"])
        self.catalog = load_catalog(definition.pop("name", "default"), **definition)
        self.database = meta["GLUE_DATABASE"]

    def read(self, table):
        held = self.catalog.load_table((self.database, table))
        columns = [field.name for field in held.schema().fields]
        rows = held.scan().to_arrow().to_pylist()
        return columns, [tuple(row[c] for c in columns) for row in rows]

    def drop(self, table):
        from pyiceberg.exceptions import NoSuchTableError

        try:
            # purge: the table's files too, or a re-created table would sit on them.
            self.catalog.purge_table((self.database, table))
        except NoSuchTableError:
            pass

    def execute(self, sql):
        raise NotImplementedError("the awsglue lane runs no SQL: its writes create the tables")


class RedshiftDb(Db):
    """The domain's database, as the system's administrator. The connector
    lower-cases every name, so the tables are ``evo_...`` in the connection's
    schema; it creates them, 32-bit columns as INTEGER."""

    def __init__(self, meta):
        import psycopg2

        self.conn = psycopg2.connect(
            host=meta["HOST"],
            port=int(meta["PORT"]),
            dbname=meta["DATABASE"],
            user=meta["SYS_ADMIN_USER"],
            password=meta["SYS_ADMIN_PASSWORD"],
            sslmode="require",
            connect_timeout=30,
        )
        self.conn.autocommit = True
        self.schema = meta.get("SCHEMA") or "public"

    def read(self, table):
        with self.conn.cursor() as cursor:
            cursor.execute(f'SELECT * FROM "{self.schema}"."{table}"')
            return [column[0] for column in cursor.description], cursor.fetchall()

    def drop(self, table):
        self.execute(f'DROP TABLE IF EXISTS "{self.schema}"."{table}"')

    def execute(self, sql):
        with self.conn.cursor() as cursor:
            cursor.execute(sql)

    def close(self):
        self.conn.close()


class MongoDb(Db):
    """A MongoDB domain: its database, as the domain's own user (created in it,
    so it authenticates there). A collection reads as the union of its
    documents' fields, ``_id`` included; a missing one raises LookupError."""

    def __init__(self, meta: dict[str, str]):
        from pymongo import MongoClient

        self.client = MongoClient(
            host=meta["HOST"],
            port=int(meta["PORT"]),
            username=meta["USER"],
            password=meta["PASSWORD"],
            authSource=meta["DB"],
        )
        self.db = self.client[meta["DB"]]

    def read(self, table):
        if table not in self.db.list_collection_names():
            raise LookupError(f"no collection {table}")
        docs = list(self.db[table].find())
        columns = sorted({key for doc in docs for key in doc})
        return columns, [tuple(doc.get(c) for c in columns) for doc in docs]

    def drop(self, table):
        self.db.drop_collection(table)

    def close(self):
        self.client.close()


#: The systems a SQLAlchemy URI does not reach, and their client.
WAREHOUSES = {
    "bigquery": BigQueryDb,
    "snowflake": SnowflakeDb,
    "databricks": DatabricksDb,
    "awsglue": GlueDb,
    "redshiftprovisioned": RedshiftDb,
    "redshiftserverless": RedshiftDb,
    "mongodb": MongoDb,
}


def open_db(system: str, meta: dict[str, str]) -> Db:
    """The client for a domain of `system` (its descriptor's `meta`): a
    warehouse's own, SQLAlchemy for every other."""
    return WAREHOUSES.get(system, SqlAlchemyDb)(meta)
