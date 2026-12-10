#
# Copyright 2026 Tabsdata Inc.
#
"""A SQL source lane's checks of what its publishers wrote: the verdict.

The lane's publishers read the ``world`` model's seed through the connector:
the three tables, a watermark-paged read of ``city`` ten rows a run, a query
that matches nothing, two queries on separate connections
(``transactional=False``), and one query with and without its source
metadata. Its verifier, on ``TablesTrigger(tables=[])`` and run by the lane
after every publisher, reads them all and writes a row per check: the columns,
the three pages, the empty read, the two-query read, and the metadata columns
(``@td.sql.query`` holding the query that ran, ``@td.sql.initial_values``
its binds) present on one side and absent on the other. What the tables hold
against the database itself -- its row counts -- the check step compares
(`xpharness.conncheck`).

Column names are compared without case: Oracle and Db2 fold an unquoted
identifier to upper case.
"""

from __future__ import annotations

from collections.abc import Sequence

import polars as pl
from tabsdatak.conn.common.constants import SRC_META_DROP_KEY, TD_META_COLUMN_PREFIX
from tabsdatak.conn.common.sql.constants import SQL_META_INITIAL_VALUES, SQL_META_QUERY
from tabsdatak.tableframe import TableFrame

from . import verdict as _verdict
from .cases import materialize

#: The src_cfg that drops a source's metadata columns, from the connector's own key.
DROP_METADATA: dict[str, bool] = {SRC_META_DROP_KEY: True}
SQL_META: tuple[str, ...] = (SQL_META_QUERY, SQL_META_INITIAL_VALUES)
#: What a query without binds reports as its initial values.
NO_BINDS = "{}"

COUNTRY = (
    "code", "name", "continent", "region", "surface_area", "indep_year", "population",
    "life_expectancy", "gnp", "gnp_old", "local_name", "government_form",
    "head_of_state", "capital", "code2",
)  # fmt: skip
CITY = ("id", "name", "country_code", "district", "population")
LANGUAGE = ("country_code", "language", "is_official", "percentage")

#: The queries the lane's publishers run (the incremental one is the
#: connector's: its row-limit clause differs).
QUERIES = {
    "country": "SELECT * FROM country",
    "city": "SELECT * FROM city",
    "language": "SELECT * FROM country_language",
}
NONE_QUERY = "SELECT * FROM city WHERE 1 = 0"
SLIM_QUERIES = {"country_slim": "SELECT code, name FROM country", "city_slim": "SELECT id, name FROM city"}
META_QUERY = "SELECT code, name FROM country"
#: How many runs the lane gives the incremental publisher, and its page size.
PAGES = 3
PAGE = 10

#: What the verifier reads, in its parameters' order.
INPUTS = (
    "src/country",
    "src/city",
    "src/language",
    f"src/city_inc@HEAD~{PAGES - 1}..HEAD",
    "src/none_rows",
    "src/country_slim",
    "src/city_slim",
    "src/meta_keep",
    "src/meta_drop",
)
VERDICT = "source_verdict"
CHECKS = 9


def _columns(df: pl.DataFrame) -> list[str]:
    return [c for c in df.columns if not c.startswith(TD_META_COLUMN_PREFIX)]


def _same_columns(df: pl.DataFrame, want: Sequence[str]) -> str:
    got = sorted(c.lower() for c in _columns(df))
    return "" if got == sorted(want) else f"data columns {got}, expected {sorted(want)}"


def _meta(df: pl.DataFrame) -> list[str]:
    return sorted(c for c in df.columns if c.startswith(TD_META_COLUMN_PREFIX))


def judge(
    country,
    city,
    language,
    pages,
    none_rows,
    country_slim,
    city_slim,
    keep,
    drop,
    untyped_empty: str = "",
) -> pl.DataFrame:
    """A row per check of the lane's tables. `untyped_empty` is why a read of
    no rows leaves no table on this connector, when it does: the driver gives
    no column types without a row, so there is no frame to publish."""
    rows: dict[str, list[str]] = {c: [] for c in _verdict.COLUMNS}

    def row(name: str, problem: str) -> None:
        rows["name"].append(name)
        rows["source"].append("sqlsource")
        rows["status"].append(_verdict.FAILED if problem else _verdict.OK)
        rows["detail"].append(problem[: _verdict.DETAIL_MAX])

    def frame(name: str, got) -> pl.DataFrame | None:
        df = materialize(got)
        if df is None:
            row(name, "the table holds no data")
        return df

    for name, got, want in (
        ("country", country, COUNTRY),
        ("city", city, CITY),
        ("language", language, LANGUAGE),
    ):
        df = frame(f"{name}_read", got)
        if df is not None:
            problem = _same_columns(df, want) or ("" if df.height else "no rows")
            row(f"{name}_read", problem)

    # The pages: a version a run, ids 1-10, 11-20, 21-30.
    versions = [materialize(v) for v in (pages if isinstance(pages, list) else [pages])]
    ids = [
        None if v is None else sorted(int(i) for i in v[_id(v)].to_list()) for v in versions
    ]
    want = [list(range(p * PAGE + 1, (p + 1) * PAGE + 1)) for p in range(PAGES)]
    row("inc_pages", "" if ids == want else f"the pages' ids {ids}, expected {want}")

    df = materialize(none_rows)
    if untyped_empty:
        problem = "" if df is None else f"a table of {df.height} row(s), expected none: {untyped_empty}"
    elif df is None:
        problem = "the read of no rows left no table, expected an empty one of city's columns"
    else:
        problem = _same_columns(df, CITY) or (f"{df.height} row(s), expected none" if df.height else "")
    row("none_read", problem)

    cdf, tdf = materialize(country), materialize(city)
    for name, got, cols, full in (
        ("country_slim", country_slim, ("code", "name"), cdf),
        ("city_slim", city_slim, ("id", "name"), tdf),
    ):
        df = frame(name, got)
        if df is not None:
            problem = _same_columns(df, cols)
            if not problem and full is not None and df.height != full.height:
                problem = f"{df.height} row(s), the full read {full.height}"
            row(name, problem)

    df = frame("meta_keep", keep)
    if df is not None:
        problem = ""
        if _meta(df) != sorted(SQL_META):
            problem = f"metadata columns {_meta(df)}, expected {sorted(SQL_META)}"
        else:
            queries = set(df[SQL_META_QUERY].to_list())
            binds = set(df[SQL_META_INITIAL_VALUES].to_list())
            if queries != {META_QUERY}:
                problem = f"{SQL_META_QUERY} holds {sorted(map(str, queries))}"
            elif binds != {NO_BINDS}:
                problem = f"{SQL_META_INITIAL_VALUES} holds {sorted(map(str, binds))}"
        row("meta_keep", problem or _same_columns(df, ("code", "name")))

    df = frame("meta_drop", drop)
    if df is not None:
        meta = _meta(df)
        row(
            "meta_drop",
            f"{SRC_META_DROP_KEY} set, still {meta}" if meta else _same_columns(df, ("code", "name")),
        )
    out = pl.DataFrame(rows, schema={c: pl.String for c in _verdict.COLUMNS})
    assert out.height == CHECKS, f"{out.height} verdict rows, CHECKS says {CHECKS}"
    return out


def _id(df: pl.DataFrame) -> str:
    return next(c for c in df.columns if c.lower() == "id")


def verdict(*frames, untyped_empty: str = "") -> TableFrame:
    return TableFrame.from_polars(judge(*frames, untyped_empty=untyped_empty))
