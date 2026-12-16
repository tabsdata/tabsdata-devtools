#
# Copyright 2026 Tabsdata Inc.
#
"""Write, or check, the database connectors' lanes, their functions and their
check step: a SQL connector's ``source.json`` and ``destination.json``
(`CONNECTORS`), a bulk one's ``destination_<staging>.json`` per staging store
(`BULK`, `STAGINGS`), a document store's ``destination.json`` (`DOC_STORES`),
and the bulk sources' lanes (`BULK_SOURCES`): ``source_<staging>.json`` beside
a container connector's other lanes, ``../cloud-connectors/<c>_source.json``
for a warehouse's, and ``../cloud-connectors/<c>_source_<staging>.json`` for a
warehouse that can export to a cloud location of the connection's
(`WAREHOUSE_STAGINGS`).

    python xp-tool/suites/container-connectors/gen.py write
    python xp-tool/suites/container-connectors/gen.py check

The connectors differ in their classes, collection types, system, the clause
that limits a page and the driver the check step reads the database with;
everything else is one lane each (`SOURCE`, `DEST`). Standard library only.

SOURCE. The ``world`` model's seed read through the connector
(`xpharness.sqlsource`): the three tables, a watermark-paged read of ``city``
run three times, a query that matches nothing, two queries on separate
connections, one query with and without its metadata. ``<p>_verify``, run
last by hand, writes ``source_verdict``; the verdict step judges it, and a
check step compares each table's rows with the database's.

BULK SOURCE. The ``employees`` model's seed read through a source that has
its system export each query into a staging store (`xpharness.bulksource`):
SOURCE's reads over ``employees``, ``departments`` and ``salaries``, the paged
one two queries carrying a value each, plus a query naming
``:td_snapshot_time`` and one whose binds the connector writes into the query.
``<c>_named`` (`NAMES`), in a file and a collection of its own, names its
tables as far as the system lets it, over a connection that leaves its optional
fields out (`MINIMAL`). ``<c>_verify`` writes ``source_verdict``; the verdict
step and a check step (``bulk-source``) judge it as SOURCE's do.

DEST. Three rows published twice; a subscriber each to ``cap_append``
(append), ``cap_replace`` (replace) and ``cap_none`` (returns None), and for a
document store ``cap_upsert`` (upserted by ``code``). A setup step drops them
first, and creates the two a destination cannot create on write (StarRocks);
the check step reads them back from the database (`xpharness.conncheck`): the
rows twice, once, no table, and once more with ``_id`` the ``code``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
HEADER = "#\n# Copyright 2026 Tabsdata Inc.\n#\n"
SQLALCHEMY = "sqlalchemy==2.0.55"

#: connector -> its module, classes, system, collection kind, page clause, driver.
CONNECTORS = {
    "postgres": ("postgres", "PostgresSrc", "PostgresDest", "postgres", "postgres_sql",
                 "LIMIT 10", ["psycopg2-binary==2.9.13"]),
    "mysql": ("mysql", "MySQLSrc", "MySQLDest", "mysql", "mysql_sql",
              "LIMIT 10", ["pymysql==1.2.3"]),
    "mssql": ("mssql", "MSSQLSrc", "MSSQLDest", "mssqlserver", "mssql_sql",
              "OFFSET 0 ROWS FETCH NEXT 10 ROWS ONLY", ["pyodbc==5.3.0"]),
    "oracle": ("oracle", "OracleSrc", "OracleDest", "oracle", "oracle_sql",
               "FETCH FIRST 10 ROWS ONLY", ["oracledb==26.1.0"]),
    "db2": ("db2", "Db2Src", "Db2Dest", "db2", "db2_sql",
            "FETCH FIRST 10 ROWS ONLY", ["ibm_db==3.3.0", "ibm_db_sa==0.4.4"]),
}  # fmt: skip

#: The destination-only connectors: module, class, system, collection kind,
#: the check step's driver. A document store upserts by id as well.
DOC_STORES = {
    "mongodb": ("mongodb", "MongoDBDest", "mongodb", "mongodb", ["pymongo==4.19.0"]),
}

#: The bulk destinations, writing through a staging store: module, class,
#: system, the check step's driver, and whether the table must exist first
#: (StarRocks creates none on write, so the setup step creates them).
BULK = {
    "clickhouse": ("clickhouse", "ClickHouseDest", "clickhouse", ["clickhouse-connect==1.11.0"], False),
    "starrocks": ("starrocks", "StarRocksDest", "starrocks", ["pymysql==1.2.3"], True),
}
#: A bulk lane per staging store: its connection's suffix and its system.
STAGINGS = {"s3": "s3", "az": "azureblob", "gcs": "gcs"}
#: The suite groups every lane written here declares: smoke-km.sh runs @smoke_km.
SUITE_GROUPS = ["smoke_km"]

#: The bulk sources: module, class, system, whether a lane per staging store
#: (`STAGINGS`, the store a second domain), the check step's driver, and what
#: the two-query publisher adds (Redshift's one snapshot for both, Snowflake's
#: size of an exported file). A container connector's lanes go beside its
#: others; a warehouse's, which stage in the warehouse's own store, in
#: cloud-connectors/.
BULK_SOURCES = {
    "clickhouse": ("clickhouse", "ClickHouseSrc", "clickhouse", True, [SQLALCHEMY, "clickhouse-connect==1.11.0"], ""),
    "starrocks": ("starrocks", "StarRocksSrc", "starrocks", True, [SQLALCHEMY, "pymysql==1.2.3"], ""),
    "bigquery": ("bigquery", "BigQuerySrc", "bigquery", False, ["google-cloud-bigquery==3.44.0"], ""),
    "snowflake": ("snowflake", "SnowflakeSrc", "snowflake", False, ["snowflake-connector-python==4.7.3"],
                  "src_cfg=B.FILE_SIZE"),
    "redshiftprovisioned": ("redshift", "RedshiftSrc", "redshiftprovisioned", False,
                            ["psycopg2-binary==2.9.13"], "transactional_read=True"),
    "redshiftserverless": ("redshift", "RedshiftSrc", "redshiftserverless", False,
                           ["psycopg2-binary==2.9.13"], "transactional_read=True"),
    "databricks": ("databricks", "DatabricksSrc", "databricks", False, ["databricks-sql-connector==4.5.0"], ""),
}  # fmt: skip
#: A system's table, named in part and in full. The names are the domain's own,
#: which xp writes into a function's file, never into the local_pkg.
NAMES = {
    "clickhouse": ("${D0__DATABASE}.departments", "${D0__DATABASE}.departments"),
    "starrocks": ("${D0__DATABASE}.departments", "default_catalog.${D0__DATABASE}.departments"),
    "bigquery": ("`${D0__DATASET}.departments`", "`${D0__PROJECT}.${D0__DATASET}.departments`"),
    "snowflake": ("${D0__SCHEMA}.departments", "${D0__DATABASE}.${D0__SCHEMA}.departments"),
    "redshiftprovisioned": (
        "${D0__SCHEMA}.departments",
        "${D0__DATABASE}.${D0__SCHEMA}.departments",
    ),
    "redshiftserverless": (
        "${D0__SCHEMA}.departments",
        "${D0__DATABASE}.${D0__SCHEMA}.departments",
    ),
    "databricks": ("`${D0__SCHEMA}`.departments", "`${D0__CATALOG}`.`${D0__SCHEMA}`.departments"),
}
#: The bulk source connections with a template, ``<kind>_min.yaml``, that leaves
#: out what qualified names make optional. The others' is the lane's own.
MINIMAL = (
    "clickhouse_bulk_in_s3",
    "bigquery_bulk_in",
    "snowflake_bulk_in_s3",
    "databricks_bulk_in_s3",
)
#: The rows of a bulk source lane's verdict (`xpharness.bulksource.CHECKS`).
BULK_CHECKS = 13
#: Where a warehouse's bulk source lane goes, and the groups it declares, as
#: every lane there does: the EKS, GKE and Snowflake smokes run cloud-connectors/ too.
CLOUD = HERE.parent / "cloud-connectors"
CLOUD_SUITE_GROUPS = ["smoke_eks", "smoke_gke", "smoke_km", "smoke_snow"]
#: The AKS smoke runs only the lanes there that stage in Azure.
AZURE_SUITE_GROUPS = ["smoke_aks", *CLOUD_SUITE_GROUPS]
#: The warehouses whose bulk source can export to a cloud location the
#: connection names: the staging stores it has a lane for, `None` the lane
#: without one, on a store of the warehouse's own (Databricks' managed volume;
#: a Snowflake source always exports to a location). Databricks reaches a
#: location only through an external volume over it, which the databricks system
#: gives a domain when it has an external location (EXTERNAL_VOLUME,
#: EXTERNAL_LOCATION).
WAREHOUSE_STAGINGS = {
    "snowflake": ["s3", "az"],
    "databricks": [None, "s3"],
}

#: The connectors whose read of no rows publishes no table, and why.
UNTYPED_EMPTY = {
    "oracle": "oracledb gives a zero-row result's columns no type, so there is no frame",
}

CHECK_STEP = (
    HEADER
    + '''"""A connector lane's check step (xpharness.conncheck, from the suite's local_pkg)."""

import sys

from xpharness.conncheck import main

sys.exit(main())
'''
)
VERDICT_STEP = (
    HEADER
    + '''"""Judge the lane's verdict table (xpharness.verdict, from the suite's local_pkg)."""

import sys

from xpharness.verdict import main

sys.exit(main())
'''
)


def _trigger(name: str, coll: str, fn: str) -> dict:
    return {
        "tdd": {
            "name": name,
            "tool": "tdk",
            "command": "fn",
            "options": [
                "trigger", "--proj", "${xp:project}", "--coll", coll, "--name", fn,
                "--wait", "--timeout", "900", "--profile", "${td:profile}",
            ],
        }
    }  # fmt: skip


def _check(
    name: str, action: str, system: str, domain: str, reqs: list[str], *extra: str
) -> dict:
    return {
        "python": {
            "name": name,
            "tags": ["check"],
            "script": "scripts/check.py",
            "params": [
                action, "--system", system, "--domain", domain,
                "--proj", "${xp:project}", "--profile", "${td:profile}", *extra,
            ],
            "reqs": reqs,
        }
    }  # fmt: skip


def source_functions(c: str) -> str:
    mod, src, _dest, _system, _kind, limit, _reqs = CONNECTORS[c]
    # Oracle and Db2 fold an unquoted identifier to upper case.
    ident = "ID" if c in ("oracle", "db2") else "id"
    why = UNTYPED_EMPTY.get(c)
    untyped = f",\n        untyped_empty={why!r}," if why else ""
    return (
        HEADER
        + f'''"""{c}: the world seed read through {src} (xpharness.sqlsource).

Generated by container-connectors/gen.py: do not edit."""

from __future__ import annotations

from tabsdatak.api import (
    TableFrameSpec,
    TableFramesSpec,
    TablesTrigger,
    TransactionCtx,
    publisher,
    transformer,
)
from tabsdatak.conn.{mod} import {src}
from xpharness import sqlsource as S


@publisher(
    source={src}(queries=list(S.QUERIES.values())),
    output_tables=list(S.QUERIES),
)
def {c}_in(
    country: TableFrameSpec, city: TableFrameSpec, language: TableFrameSpec
) -> tuple[TableFrameSpec, TableFrameSpec, TableFrameSpec]:
    return country, city, language


@publisher(
    source={src}(
        queries=["SELECT * FROM city WHERE id > :wm ORDER BY id {limit}"],
        initial_values={{"wm": 0}},
    ),
    output_tables=["city_inc"],
)
def {c}_in_inc(city: TableFrameSpec, ctx: TransactionCtx) -> TableFrameSpec:
    # The watermark moves to the page's last id, so the next run reads the next page.
    if city is not None:
        top = city.max_for("{ident}")
        if top is not None and top["{ident}"] is not None:
            ctx.set_attr("wm", int(top["{ident}"]))
    return city


@publisher(source={src}(queries=[S.NONE_QUERY]), output_tables=["none_rows"])
def {c}_in_none(city: TableFrameSpec) -> TableFrameSpec:
    return city


@publisher(
    source={src}(queries=list(S.SLIM_QUERIES.values()), transactional=False),
    output_tables=list(S.SLIM_QUERIES),
)
def {c}_in_multi(
    country: TableFrameSpec, city: TableFrameSpec
) -> tuple[TableFrameSpec, TableFrameSpec]:
    return country, city


@publisher(source={src}(queries=[S.META_QUERY]), output_tables=["meta_keep"])
def {c}_meta_keep(country: TableFrameSpec) -> TableFrameSpec:
    return country


@publisher(
    source={src}(queries=[S.META_QUERY], src_cfg=S.DROP_METADATA),
    output_tables=["meta_drop"],
)
def {c}_meta_drop(country: TableFrameSpec) -> TableFrameSpec:
    return country


@transformer(
    input_tables=list(S.INPUTS),
    output_tables=[S.VERDICT],
    trigger_by=TablesTrigger(tables=[]),
)
def {c}_verify(
    country: TableFrameSpec,
    city: TableFrameSpec,
    language: TableFrameSpec,
    pages: TableFramesSpec,
    none_rows: TableFrameSpec,
    country_slim: TableFrameSpec,
    city_slim: TableFrameSpec,
    keep: TableFrameSpec,
    drop: TableFrameSpec,
) -> TableFrameSpec:
    return S.verdict(
        country, city, language, pages, none_rows, country_slim, city_slim, keep, drop{untyped}
    )
'''
    )


def bulk_source_functions(c: str) -> str:
    mod, src, system, _staged, _reqs, multi = BULK_SOURCES[c]
    # Snowflake folds an unquoted identifier to upper case.
    fold = str.upper if system == "snowflake" else str.lower
    emp, dept = fold("emp_no"), fold("dept_no")
    multi = f", {multi}" if multi else ""
    return (
        HEADER
        + f'''"""{c}: the employees seed read through {src}, which has {system} export each
query into its staging store (xpharness.bulksource).

Generated by container-connectors/gen.py: do not edit."""

from __future__ import annotations

from tabsdatak.api import (
    TableFrameSpec,
    TableFramesSpec,
    TablesTrigger,
    TransactionCtx,
    publisher,
    transformer,
)
from tabsdatak.conn.{mod} import {src}
from xpharness import bulksource as B


@publisher(
    source={src}(queries=list(B.QUERIES.values())),
    output_tables=list(B.QUERIES),
)
def {c}_in(
    departments: TableFrameSpec, employees: TableFrameSpec, salaries: TableFrameSpec
) -> tuple[TableFrameSpec, TableFrameSpec, TableFrameSpec]:
    return departments, employees, salaries


@publisher(
    source={src}(queries=list(B.INC_QUERIES.values()), initial_values=B.INC_START),
    output_tables=list(B.INC_QUERIES),
)
def {c}_in_inc(
    employees: TableFrameSpec, departments: TableFrameSpec, ctx: TransactionCtx
) -> tuple[TableFrameSpec, TableFrameSpec]:
    # Each watermark moves to its page's last key, so the next run reads the next page.
    if employees is not None:
        top = employees.max_for("{emp}")
        if top is not None and top["{emp}"] is not None:
            ctx.set_attr("wm", int(top["{emp}"]))
    if departments is not None:
        top = departments.max_for("{dept}")
        if top is not None and top["{dept}"] is not None:
            ctx.set_attr("dept", top["{dept}"])
    return employees, departments


@publisher(source={src}(queries=[B.NONE_QUERY]), output_tables=["none_rows"])
def {c}_in_none(employees: TableFrameSpec) -> TableFrameSpec:
    return employees


@publisher(
    source={src}(queries=list(B.SLIM_QUERIES.values()){multi}),
    output_tables=list(B.SLIM_QUERIES),
)
def {c}_in_multi(
    departments: TableFrameSpec, employees: TableFrameSpec
) -> tuple[TableFrameSpec, TableFrameSpec]:
    return departments, employees


@publisher(source={src}(queries=[B.META_QUERY]), output_tables=["meta_keep"])
def {c}_meta_keep(departments: TableFrameSpec) -> TableFrameSpec:
    return departments


@publisher(
    source={src}(queries=[B.META_QUERY], src_cfg=B.DROP_METADATA),
    output_tables=["meta_drop"],
)
def {c}_meta_drop(departments: TableFrameSpec) -> TableFrameSpec:
    return departments


@publisher(
    source={src}(queries=[B.snapshot_query("{system}")]),
    output_tables=["snapshot"],
)
def {c}_snapshot(employees: TableFrameSpec) -> TableFrameSpec:
    return employees


@publisher(
    source={src}(queries=[B.BINDS_QUERY], initial_values=B.BINDS),
    output_tables=["binds"],
)
def {c}_binds(employees: TableFrameSpec) -> TableFrameSpec:
    return employees


@transformer(
    input_tables=list(B.INPUTS),
    output_tables=[B.VERDICT],
    trigger_by=TablesTrigger(tables=[]),
)
def {c}_verify(
    departments: TableFrameSpec,
    employees: TableFrameSpec,
    salaries: TableFrameSpec,
    pages: TableFramesSpec,
    department_pages: TableFramesSpec,
    none_rows: TableFrameSpec,
    departments_slim: TableFrameSpec,
    employees_slim: TableFrameSpec,
    keep: TableFrameSpec,
    drop: TableFrameSpec,
    snapshot: TableFrameSpec,
    binds: TableFrameSpec,
    qualified: TableFrameSpec,
) -> TableFrameSpec:
    return B.verdict(
        departments, employees, salaries, pages, department_pages, none_rows,
        departments_slim, employees_slim, keep, drop, snapshot, binds, qualified,
    )
'''
    )


def bulk_source_named(c: str) -> str:
    mod, src, *_ = BULK_SOURCES[c]
    part, full = NAMES[c]
    return (
        HEADER
        + f'''"""{c}: departments read through {src} by its qualified names, over a connection that
leaves its optional fields out where one can (xpharness.bulksource). Apart from
{c}_source.py, whose transformer's collection has no domain to take the names from.

Generated by container-connectors/gen.py: do not edit."""

from __future__ import annotations

import logging

from tabsdatak.api import TableFrameSpec, publisher
from tabsdatak.conn.{mod} import {src}

QUERY = (
    "SELECT a.dept_no AS dept_no, b.dept_name AS dept_name"
    " FROM {part} a"
    " JOIN {full} b ON a.dept_no = b.dept_no"
)


@publisher(
    source={src}(queries=[QUERY], src_cfg={{"{mod}.logging_level": logging.DEBUG}}),
    output_tables=["qualified"],
)
def {c}_named(departments: TableFrameSpec) -> TableFrameSpec:
    return departments
'''
    )


def _dest(c: str) -> tuple[str, str, str, str, list[str], bool]:
    """A destination's module, class, system, kind, check-step reqs, and
    whether it upserts by id (a document store)."""
    if c in DOC_STORES:
        mod, dest, system, kind, reqs = DOC_STORES[c]
        return mod, dest, system, kind, reqs, True
    if c in BULK:
        mod, dest, system, reqs, _create = BULK[c]
        return mod, dest, system, f"{c}_bulk", [SQLALCHEMY, *reqs], False
    mod, _src, dest, system, kind, _limit, reqs = CONNECTORS[c]
    return mod, dest, system, kind, [SQLALCHEMY, *reqs], False


def _subscriber(c: str, dest: str, mode: str, table: str, doc: bool, ret: str) -> str:
    if doc:
        id_field = "K.UPSERT_ID" if mode == "upsert" else "None"
        exists = "append" if mode in ("upsert", "none") else mode
        args = (
            f"collections_with_ids=[({table}, {id_field})],\n"
            f'        if_collection_exists="{exists}",\n'
            f"        update_existing={mode == 'upsert'},\n    "
        )
        destination = f"{dest}(\n        {args})"
    else:
        exists = "append" if mode == "none" else mode
        destination = f'{dest}(tables=[{table}], if_table_exists="{exists}")'
    return f"""

@subscriber(
    destination={destination},
    input_tables=["src/rows"],
)
def {c}_out_{mode}(rows: TableFrameSpec) -> TableFrameSpec:
    return {ret}
"""


def _modes(doc: bool) -> list[tuple[str, str, str]]:
    """Each subscriber's mode, table and return."""
    modes = [("append", "K.APPEND", "rows"), ("replace", "K.REPLACE", "rows")]
    if doc:
        modes.append(("upsert", "K.UPSERT", "rows"))
    return modes + [("none", "K.NONE", "None")]


def dest_functions(c: str) -> str:
    mod, dest, _system, _kind, _reqs, doc = _dest(c)
    upsert = ", upserted by code" if doc else ""
    return (
        HEADER
        + f'''"""{c}: three rows written twice through {dest}'s modes{upsert} (xpharness.conncheck).

Generated by container-connectors/gen.py: do not edit."""

from __future__ import annotations

import polars as pl
from tabsdatak.api import TableFrameSpec, publisher, subscriber
from tabsdatak.conn.{mod} import {dest}
from tabsdatak.conn.dev import Data, DataGenSrc
from xpharness import conncheck as K

_ROWS = pl.DataFrame(
    [list(r) for r in K.ROWS], schema=list(K.ROW_COLUMNS), orient="row"
)


@publisher(source=DataGenSrc(data=[Data(_ROWS)]), output_tables=["rows"])
def {c}_rows(rows: TableFrameSpec) -> TableFrameSpec:
    return rows
'''
        + "".join(_subscriber(c, dest, m, t, doc, r) for m, t, r in _modes(doc))
    )


def source_suite(c: str) -> list:
    _mod, src, _dest, system, kind, _limit, reqs = CONNECTORS[c]
    world = "${xp:name(world_xs)}"
    fn = f"functions/{c}_source.py"
    publishers = ["in", "in_none", "in_multi", "meta_keep", "meta_drop"]
    return [
        {
            "_comment": f"CONTAINER CONNECTORS -- {c} source: the world seed (system {system}, "
            f"model world, size 1) read through {src}: the three tables, a watermark-paged read "
            "of city run three times (ten rows a run), a query matching nothing, two queries "
            "with transactional=False, one query with and without its source metadata. "
            f"{c}_verify (TablesTrigger(tables=[]), run last) writes source_verdict, a row per "
            "check (lib/xpharness/sqlsource.py), the verdict step judges it, and the check step "
            "compares each table's rows and totals with the database's own "
            "(lib/xpharness/conncheck.py). Generated by container-connectors/gen.py.",
        },
        {"local_pkg": "lib"},
        {"suite_groups": SUITE_GROUPS},
        {"domain-manifest": {"domains": [{"name": world, "system": system, "model": "world", "size": 1}]}},
        {
            "collections": [
                {
                    "name": "src",
                    "type": f"{kind}_in",
                    "connection_template": f"connection-file:connections/{kind}_in.yaml",
                    "group": "sources",
                    "domains": {"D0": world},
                },
                {"name": "ops", "type": "transform", "group": "ops"},
            ]
        },
        {
            "functions": [
                *[{"collection": "src", "functionpath": f"{fn}::{c}_{p}"} for p in publishers],
                {"collection": "src", "functionpath": f"{fn}::{c}_in_inc"},
                {"collection": "ops", "functionpath": f"{fn}::{c}_verify"},
            ]
        },
        {
            "actions": [
                *[_trigger(p, "src", f"{c}_{p}") for p in publishers],
                *[_trigger(f"in_inc-{i}", "src", f"{c}_in_inc") for i in (1, 2, 3)],
                _trigger("verify", "ops", f"{c}_verify"),
            ]
        },
        {"monitor": {"time_out": "30m"}},
        {
            "actions": [
                {
                    "python": {
                        "name": "verdict",
                        "tags": ["check"],
                        "script": "scripts/verdict.py",
                        "params": [
                            "--proj", "${xp:project}", "--coll", "ops", "--table",
                            "source_verdict", "--checks", "9", "--profile", "${td:profile}",
                        ],
                    }
                },
                _check("check-source", "source", system, world, [SQLALCHEMY, *reqs]),
            ]
        },
    ]  # fmt: skip


def bulk_source_suite(c: str, staging: str | None = None) -> list:
    mod, src, system, staged, reqs, _multi = BULK_SOURCES[c]
    cloud_groups = AZURE_SUITE_GROUPS if staging == "az" else CLOUD_SUITE_GROUPS
    groups = SUITE_GROUPS if staged else cloud_groups
    seed = "${xp:name(employees_xs)}"
    stage = staging and f"${{xp:name({STAGINGS[staging]})}}"
    # Redshift's two deployments share one connector, and a template each.
    kind = f"{mod}_bulk_in" + (
        f"_{system.removeprefix(mod)}" if system != mod else f"_{staging}" if staging else ""
    )
    named_kind = f"{kind}_min" if kind in MINIMAL else kind
    fn = f"functions/{c}_source.py"
    publishers = ["in", "in_none", "in_multi", "meta_keep", "meta_drop", "snapshot", "binds"]
    domains = {"D0": seed, **({"D1": stage} if staging else {})}
    return [
        {
            "_comment": f"BULK SOURCE -- {c}: the employees seed (system {system}, model employees, "
            f"size 1) read through {src}, which has {system} export each query as parquet into "
            + (f"{STAGINGS[staging]} staging (domain D1)" if staging else "its staging store")
            + ": departments, employees and salaries whole, a watermark-paged read of employees and "
            "departments run three times (ten and three rows a run, a value carried for each), a "
            "query matching nothing, two queries in one publisher, one query with and without its "
            "source metadata, a read as of :td_snapshot_time, and a query whose binds the connector "
            "writes into it (a hostile string echoed back, two numbers bounding emp_no). The named "
            "collection reads departments by its qualified names"
            + (", over a connection without its optional fields" if named_kind != kind else "")
            + f". {c}_verify (TablesTrigger(tables=[]), run last) writes "
            "source_verdict, a row per check (lib/xpharness/bulksource.py), the verdict step "
            "judges it, and the check step compares each table's rows and totals with the "
            "database's own (lib/xpharness/conncheck.py bulk-source). Generated by "
            "container-connectors/gen.py.",
        },
        {"local_pkg": "lib"},
        *([{"suite_groups": groups}] if groups else []),
        {
            "domain-manifest": {
                "domains": [{"name": seed, "system": system, "model": "employees", "size": 1}]
                + ([{"name": stage, "system": STAGINGS[staging]}] if staging else [])
            }
        },
        {
            "collections": [
                {
                    "name": "src",
                    "type": kind,
                    "connection_template": f"connection-file:connections/{kind}.yaml",
                    "group": "sources",
                    "domains": domains,
                },
                {
                    "name": "named",
                    "type": named_kind,
                    "connection_template": f"connection-file:connections/{named_kind}.yaml",
                    "group": "sources",
                    "domains": domains,
                },
                {"name": "ops", "type": "transform", "group": "ops"},
            ]
        },
        {
            "functions": [
                *[{"collection": "src", "functionpath": f"{fn}::{c}_{p}"} for p in publishers],
                {"collection": "src", "functionpath": f"{fn}::{c}_in_inc"},
                {"collection": "named", "functionpath": f"functions/{c}_named.py::{c}_named"},
                {"collection": "ops", "functionpath": f"{fn}::{c}_verify"},
            ]
        },
        {
            "actions": [
                *[_trigger(p, "src", f"{c}_{p}") for p in publishers],
                *[_trigger(f"in_inc-{i}", "src", f"{c}_in_inc") for i in (1, 2, 3)],
                _trigger("named", "named", f"{c}_named"),
                _trigger("verify", "ops", f"{c}_verify"),
            ]
        },
        {"monitor": {"time_out": "30m"}},
        {
            "actions": [
                {
                    "python": {
                        "name": "verdict",
                        "tags": ["check"],
                        "script": "scripts/verdict.py",
                        "params": [
                            "--proj", "${xp:project}", "--coll", "ops", "--table",
                            "source_verdict", "--checks", str(BULK_CHECKS), "--profile", "${td:profile}",
                        ],
                    }
                },
                _check("check-source", "bulk-source", system, seed, reqs),
            ]
        },
    ]  # fmt: skip


def dest_suite(c: str, staging: str | None = None) -> list:
    _mod, dest, system, kind, reqs, doc = _dest(c)
    create = c in BULK and BULK[c][4]
    extra = ["--upsert"] if doc else ["--create"] if create else []
    dev, out = "${xp:name(dev)}", "${xp:name(%s)}" % c
    stage = staging and ("${xp:name(%s)}" % STAGINGS[staging])
    ctype = f"{kind}_out" + (f"_{staging}" if staging else "")
    fn = f"functions/{c}_destination.py"
    return [
        {
            "_comment": f"CONTAINER CONNECTORS -- {c} destination: three rows published twice, "
            f"written by {dest} to cap_append (append), cap_replace (replace) and cap_none (its "
            "subscriber returns None). A setup step drops the three tables; the check step reads "
            f"them back from the {system} database (lib/xpharness/conncheck.py): cap_append the "
            "rows twice, cap_replace once, cap_none not there"
            + (
                "; cap_upsert (upserted with code as _id) once, each document's _id its code"
                if doc
                else ""
            )
            + (
                f". It writes through {STAGINGS[staging]} staging (domain D1)"
                if staging
                else ""
            )
            + (
                "; the setup step creates cap_append and cap_replace, which "
                f"{dest} cannot create on write"
                if create
                else ""
            )
            + ". Generated by container-connectors/gen.py.",
        },
        {"local_pkg": "lib"},
        {"suite_groups": SUITE_GROUPS},
        {
            "domain-manifest": {
                "domains": [{"name": dev, "system": "dev"}, {"name": out, "system": system}]
                + ([{"name": stage, "system": STAGINGS[staging]}] if staging else [])
            }
        },
        {"actions": [_check("setup", "dest-setup", system, out, reqs, *extra)]},
        {
            "collections": [
                {
                    "name": "src",
                    "type": "datagen_in",
                    "connection_template": "connection-file:connections/datagen_in.yaml",
                    "group": "sources",
                    "domains": {"D0": dev},
                },
                {
                    "name": "out",
                    "type": ctype,
                    "connection_template": f"connection-file:connections/{ctype}.yaml",
                    "group": "destinations",
                    "domains": {"D0": out, **({"D1": stage} if staging else {})},
                },
            ]
        },
        {
            "functions": [
                {"collection": "src", "functionpath": f"{fn}::{c}_rows"},
                *[
                    {"collection": "out", "functionpath": f"{fn}::{c}_out_{m}"}
                    for m, _t, _r in _modes(doc)
                ],
            ]
        },
        {"actions": [_trigger(f"rows-{i}", "src", f"{c}_rows") for i in (1, 2)]},
        {"monitor": {"time_out": "30m"}},
        {"actions": [_check("check-dest", "dest", system, out, reqs, *extra)]},
    ]


def files() -> dict[Path, str]:
    out: dict[Path, str] = {}
    for c in CONNECTORS:
        d = HERE / c
        out[d / "functions" / f"{c}_source.py"] = source_functions(c)
        out[d / "functions" / f"{c}_destination.py"] = dest_functions(c)
        out[d / "source.json"] = json.dumps(source_suite(c), indent=2) + "\n"
        out[d / "destination.json"] = json.dumps(dest_suite(c), indent=2) + "\n"
        out[d / "scripts" / "check.py"] = CHECK_STEP
        out[d / "scripts" / "verdict.py"] = VERDICT_STEP
    for c in BULK:
        d = HERE / c
        out[d / "functions" / f"{c}_destination.py"] = dest_functions(c)
        for staging in STAGINGS:
            out[d / f"destination_{staging}.json"] = (
                json.dumps(dest_suite(c, staging), indent=2) + "\n"
            )
        out[d / "scripts" / "check.py"] = CHECK_STEP
    for c in DOC_STORES:
        d = HERE / c
        out[d / "functions" / f"{c}_destination.py"] = dest_functions(c)
        out[d / "destination.json"] = json.dumps(dest_suite(c), indent=2) + "\n"
        out[d / "scripts" / "check.py"] = CHECK_STEP
    for c, (_mod, _src, _system, staged, _reqs, _multi) in BULK_SOURCES.items():
        d = HERE / c if staged else CLOUD
        out[d / "functions" / f"{c}_source.py"] = bulk_source_functions(c)
        out[d / "functions" / f"{c}_named.py"] = bulk_source_named(c)
        prefix = "" if staged else f"{c}_"
        for staging in STAGINGS if staged else WAREHOUSE_STAGINGS.get(c, [None]):
            name = f"{prefix}source_{staging}.json" if staging else f"{prefix}source.json"
            out[d / name] = json.dumps(bulk_source_suite(c, staging), indent=2) + "\n"
        out[d / "scripts" / "check.py"] = CHECK_STEP
        out[d / "scripts" / "verdict.py"] = VERDICT_STEP
    return out


def main(argv: list[str]) -> int:
    action = argv[0] if argv else "check"
    stale = 0
    for path, text in files().items():
        if action == "write":
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
        elif not path.is_file() or path.read_text(encoding="utf-8") != text:
            print(f"STALE {path.relative_to(HERE.parent)}: run `gen.py write`")
            stale += 1
    print(f"{'wrote' if action == 'write' else 'checked'} {len(files())} file(s)")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
