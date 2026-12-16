#
# Copyright 2026 Tabsdata Inc.
#
"""A bulk SQL source lane's checks of what its publishers wrote: the verdict.

A bulk source has its system export each query's result as parquet into a
staging store and serves the staged files: ClickHouse, StarRocks, BigQuery,
Snowflake, Redshift and Databricks. Their lanes read the ``employees`` model's
seed, the one model every one of those systems seeds (BigQuery and Redshift
seed no other), the way `xpharness.sqlsource` reads ``world``: the three
tables, a watermark-paged read, a query that matches nothing, two queries in
one publisher, and one query with and without its source metadata. The paged
read is two queries in one publisher, ``employees`` ten rows a run and
``departments`` three, each from a value of its own, a number and a string,
carried from run to run. Three more are a bulk source's own:

* the ``:td_snapshot_time`` bind the source gives itself, in the form the
  system reads a table as of a time (`SNAPSHOT`), which must read every
  employee;
* binds written into the query: a string no quoting may turn into SQL, echoed
  back as a column, and two numbers bounding ``emp_no``. Most of these systems
  take no bound parameters in an export, so the connector writes each value as
  a literal of its type; ``@td.sql.initial_values`` must report them;
* ``departments`` joined to itself by its qualified names, in part and in full,
  over a connection that leaves its optional fields out (``<c>_named``, in the
  ``named`` collection).

The verifier, on ``TablesTrigger(tables=[])`` and run by the lane after every
publisher, reads them all and writes a row per check. What the tables hold
against the database itself -- its row counts and totals -- the check step
compares (``conncheck.py bulk-source``).

Column names are compared without case: Snowflake folds an unquoted
identifier to upper case.
"""

from __future__ import annotations

import json
from collections.abc import Sequence

import polars as pl
from tabsdatak.conn.common.constants import SRC_META_DROP_KEY, TD_META_COLUMN_PREFIX
from tabsdatak.conn.common.sql.constants import SQL_META_INITIAL_VALUES, SQL_META_QUERY
from tabsdatak.tableframe import TableFrame

from . import verdict as _verdict
from .cases import materialize

#: The src_cfg that drops a source's metadata columns, from the connector's own key.
DROP_METADATA: dict[str, bool] = {SRC_META_DROP_KEY: True}
#: Snowflake's src_cfg for the size, in bytes, of an exported file.
FILE_SIZE: dict[str, int] = {"snowflake.max_file_size": 65536}
SQL_META: tuple[str, ...] = (SQL_META_QUERY, SQL_META_INITIAL_VALUES)
#: What a query without binds reports as its initial values.
NO_BINDS = "{}"

DEPARTMENTS = ("dept_no", "dept_name")
EMPLOYEES = ("emp_no", "birth_date", "first_name", "last_name", "gender", "hire_date")
SALARIES = ("emp_no", "salary", "from_date", "to_date")

#: The tables the lane's first publisher reads whole.
QUERIES = {
    "departments": "SELECT * FROM departments",
    "employees": "SELECT * FROM employees",
    "salaries": "SELECT * FROM salaries",
}
#: The watermark-paged read: a page of each a run, from where the last run stopped.
INC_QUERIES = {
    "employees_inc": "SELECT * FROM employees WHERE emp_no > :wm ORDER BY emp_no LIMIT 10",
    "departments_inc": "SELECT * FROM departments WHERE dept_no > :dept ORDER BY dept_no LIMIT 3",
}
#: Where the first run starts: below every key (10001, d001).
INC_START = {"wm": 0, "dept": "d000"}
NONE_QUERY = "SELECT * FROM employees WHERE 1 = 0"
SLIM_QUERIES = {
    "departments_slim": "SELECT dept_no, dept_name FROM departments",
    "employees_slim": "SELECT emp_no, first_name FROM employees",
}
META_QUERY = "SELECT dept_no, dept_name FROM departments"

#: How a query reads ``employees`` as of ``:td_snapshot_time``, by system: as
#: of that time where the system has time travel, else bounded by it (every
#: employee was hired before the run started).
SNAPSHOT = {
    "bigquery": "SELECT * FROM employees FOR SYSTEM_TIME AS OF :td_snapshot_time",
    "snowflake": "SELECT * FROM employees AT(TIMESTAMP => :td_snapshot_time)",
}
SNAPSHOT_BOUNDED = "SELECT * FROM employees WHERE hire_date <= :td_snapshot_time"

#: A string no escaping rule may turn into SQL: quotes, a backslash, comment
#: markers, other systems' bind tokens and non-ASCII letters.
HOSTILE = "O'Brien a''b back\\slash \\'; DROP TABLE employees; -- /* c */ $$ %s {x:String} @x ? :x Ñandú"
BINDS = {"hostile": HOSTILE, "low": 10050.5, "high": 10060}
BINDS_QUERY = (
    "SELECT emp_no, :hostile AS echoed FROM employees WHERE emp_no > :low AND emp_no < :high"
)

#: How many runs the lane gives the incremental publisher, and its page sizes.
PAGES = 3
PAGE = 10
DEPARTMENTS_PAGE = 3

#: What the verifier reads, in its parameters' order.
INPUTS = (
    "src/departments",
    "src/employees",
    "src/salaries",
    f"src/employees_inc@HEAD~{PAGES - 1}..HEAD",
    f"src/departments_inc@HEAD~{PAGES - 1}..HEAD",
    "src/none_rows",
    "src/departments_slim",
    "src/employees_slim",
    "src/meta_keep",
    "src/meta_drop",
    "src/snapshot",
    "src/binds",
    "named/qualified",
)
VERDICT = "source_verdict"
CHECKS = 13


def snapshot_query(system: str) -> str:
    return SNAPSHOT.get(system, SNAPSHOT_BOUNDED)


def _columns(df: pl.DataFrame) -> list[str]:
    return [c for c in df.columns if not c.startswith(TD_META_COLUMN_PREFIX)]


def _same_columns(df: pl.DataFrame, want: Sequence[str]) -> str:
    got = sorted(c.lower() for c in _columns(df))
    return "" if got == sorted(want) else f"data columns {got}, expected {sorted(want)}"


def _meta(df: pl.DataFrame) -> list[str]:
    return sorted(c for c in df.columns if c.startswith(TD_META_COLUMN_PREFIX))


def _col(df: pl.DataFrame, name: str) -> str:
    return next(c for c in df.columns if c.lower() == name)


def _ids(df: pl.DataFrame) -> list[int]:
    return sorted(int(i) for i in df[_col(df, "emp_no")].to_list())


def _dept_nos(df: pl.DataFrame) -> list[str]:
    return sorted(df[_col(df, "dept_no")].to_list())


def _dept_names(df: pl.DataFrame) -> list[tuple]:
    return sorted(df.select(_col(df, c) for c in DEPARTMENTS).rows())


def _pages(got, key) -> list:
    versions = [materialize(v) for v in (got if isinstance(got, list) else [got])]
    return [None if v is None else key(v) for v in versions]


def judge(
    departments,
    employees,
    salaries,
    pages,
    department_pages,
    none_rows,
    departments_slim,
    employees_slim,
    keep,
    drop,
    snapshot,
    binds,
    qualified,
) -> pl.DataFrame:
    """A row per check of the lane's tables."""
    rows: dict[str, list[str]] = {c: [] for c in _verdict.COLUMNS}

    def row(name: str, problem: str) -> None:
        rows["name"].append(name)
        rows["source"].append("bulksource")
        rows["status"].append(_verdict.FAILED if problem else _verdict.OK)
        rows["detail"].append(problem[: _verdict.DETAIL_MAX])

    def frame(name: str, got) -> pl.DataFrame | None:
        df = materialize(got)
        if df is None:
            row(name, "the table holds no data")
        return df

    full: dict[str, pl.DataFrame | None] = {}
    for name, got, want in (
        ("departments", departments, DEPARTMENTS),
        ("employees", employees, EMPLOYEES),
        ("salaries", salaries, SALARIES),
    ):
        df = full[name] = frame(f"{name}_read", got)
        if df is not None:
            row(f"{name}_read", _same_columns(df, want) or ("" if df.height else "no rows"))

    everyone = full["employees"]
    every_id = [] if everyone is None else _ids(everyone)
    every_dept = [] if full["departments"] is None else _dept_nos(full["departments"])

    # The pages: a version a run, the first, second and third ten employees, and
    # the first, second and third three departments.
    for name, got, key, every, size in (
        ("inc_pages", pages, _ids, every_id, PAGE),
        ("inc_departments", department_pages, _dept_nos, every_dept, DEPARTMENTS_PAGE),
    ):
        got_pages = _pages(got, key)
        want_pages = [every[p * size : (p + 1) * size] for p in range(PAGES)]
        same = got_pages == want_pages
        row(name, "" if same else f"the pages' keys {got_pages}, expected {want_pages}")

    df = materialize(none_rows)
    if df is None:
        problem = "the read of no rows left no table, expected an empty one of employees' columns"
    else:
        problem = _same_columns(df, EMPLOYEES) or (
            f"{df.height} row(s), expected none" if df.height else ""
        )
    row("none_read", problem)

    for name, got, cols, whole in (
        ("departments_slim", departments_slim, ("dept_no", "dept_name"), full["departments"]),
        ("employees_slim", employees_slim, ("emp_no", "first_name"), everyone),
    ):
        df = frame(name, got)
        if df is not None:
            problem = _same_columns(df, cols)
            if not problem and whole is not None and df.height != whole.height:
                problem = f"{df.height} row(s), the full read {whole.height}"
            row(name, problem)

    df = frame("meta_keep", keep)
    if df is not None:
        problem = ""
        if _meta(df) != sorted(SQL_META):
            problem = f"metadata columns {_meta(df)}, expected {sorted(SQL_META)}"
        else:
            queries = set(df[SQL_META_QUERY].to_list())
            values = set(df[SQL_META_INITIAL_VALUES].to_list())
            if queries != {META_QUERY}:
                problem = f"{SQL_META_QUERY} holds {sorted(map(str, queries))}"
            elif values != {NO_BINDS}:
                problem = f"{SQL_META_INITIAL_VALUES} holds {sorted(map(str, values))}"
        row("meta_keep", problem or _same_columns(df, DEPARTMENTS))

    df = frame("meta_drop", drop)
    if df is not None:
        meta = _meta(df)
        row(
            "meta_drop",
            f"{SRC_META_DROP_KEY} set, still {meta}" if meta else _same_columns(df, DEPARTMENTS),
        )

    df = frame("snapshot_read", snapshot)
    if df is not None:
        problem = _same_columns(df, EMPLOYEES)
        if not problem and _ids(df) != every_id:
            problem = f"{df.height} employee(s) as of :td_snapshot_time, the full read {len(every_id)}"
        row("snapshot_read", problem)

    df = frame("binds", binds)
    if df is not None:
        problem = _same_columns(df, ("emp_no", "echoed"))
        want_ids = [i for i in every_id if BINDS["low"] < i < BINDS["high"]]
        if not problem and _ids(df) != want_ids:
            problem = f"emp_no {_ids(df)}, expected {want_ids}"
        if not problem:
            echoed = set(df[_col(df, "echoed")].to_list())
            if echoed != {HOSTILE}:
                problem = f"echoed {sorted(map(repr, echoed))}, expected {HOSTILE!r}"
        if not problem and SQL_META_INITIAL_VALUES in df.columns:
            values = {json.dumps(json.loads(v), sort_keys=True) for v in df[SQL_META_INITIAL_VALUES].to_list()}
            if values != {json.dumps(BINDS, sort_keys=True)}:
                problem = f"{SQL_META_INITIAL_VALUES} holds {sorted(values)}, expected {BINDS}"
        row("binds", problem)

    df = frame("qualified", qualified)
    if df is not None:
        problem = _same_columns(df, DEPARTMENTS)
        want = [] if full["departments"] is None else _dept_names(full["departments"])
        if not problem and _dept_names(df) != want:
            problem = f"{_dept_names(df)} by the qualified names, the full read {want}"
        row("qualified", problem)

    out = pl.DataFrame(rows, schema={c: pl.String for c in _verdict.COLUMNS})
    assert out.height == CHECKS, f"{out.height} verdict rows, CHECKS says {CHECKS}"
    return out


def verdict(*frames) -> TableFrame:
    return TableFrame.from_polars(judge(*frames))
