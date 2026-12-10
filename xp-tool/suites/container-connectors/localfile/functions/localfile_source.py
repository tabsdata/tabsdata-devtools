#
# Copyright 2026 Tabsdata Inc.
#
"""localfile source: the world seed's parquet files read every way LocalFileSrc
selects them.

- ``lf_glob``: a wildcard, ``city*``, one slot of every match.
- ``lf_since``: ``country_2*`` modified after 2000.
- ``lf_multi``: every parquet file, unioned.
- ``lf_none``: a cutoff in 2999, so nothing matches and it publishes None.
- ``lf_meta_keep`` / ``lf_meta_drop``: one file with and without its
  ``@td.file.path`` metadata.

``lf_verify`` (``TablesTrigger(tables=[])``, run last) writes
``lf_src_verdict``, a row per check of the columns, the empty read and the
metadata; the check step counts the seed files' rows on disk and compares
(`xpharness.filecheck`).
"""

from __future__ import annotations

from datetime import datetime, timezone

import polars as pl
from tabsdatak.api import (
    TableFrame,
    TableFrameSpec,
    TableFramesSpec,
    TablesTrigger,
    publisher,
    transformer,
)
from tabsdatak.conn.common.constants import SRC_META_DROP_KEY, TD_META_COLUMN_PREFIX
from tabsdatak.conn.common.file.constants import FILE_META_PATH
from tabsdatak.conn.localfile import LocalFileSrc
from tabsdatak.tableframe.functions import concat
from xpharness import filecheck as F
from xpharness import sqlsource as S
from xpharness import verdict as _verdict
from xpharness.cases import materialize

CITY_COLUMNS = S.CITY
CHECKS = 6


@publisher(source=LocalFileSrc(paths=[F.SOURCES["glob"]]), output_tables=["glob"])
def lf_glob(matches: TableFramesSpec) -> TableFrameSpec:
    return concat(matches, how="diagonal") if matches else None


@publisher(
    source=LocalFileSrc(
        paths=[F.SOURCES["since"]],
        initial_last_modified=datetime(2000, 1, 1, tzinfo=timezone.utc),
    ),
    output_tables=["since"],
)
def lf_since(country: TableFramesSpec) -> TableFrameSpec:
    return concat(country, how="diagonal") if country else None


@publisher(source=LocalFileSrc(paths=[F.SOURCES["multi"]]), output_tables=["multi"])
def lf_multi(matches: TableFramesSpec) -> TableFrameSpec:
    return concat(matches, how="diagonal") if matches else None


@publisher(
    source=LocalFileSrc(
        paths=[F.SOURCES["since"]],
        initial_last_modified=datetime(2999, 1, 1, tzinfo=timezone.utc),
    ),
    output_tables=["none_out"],
)
def lf_none(country: TableFramesSpec) -> TableFrameSpec:
    return concat(country, how="diagonal") if country else None


@publisher(source=LocalFileSrc(paths=[F.SOURCES["since"]]), output_tables=["meta_keep"])
def lf_meta_keep(country: TableFramesSpec) -> TableFrameSpec:
    return country[0] if country else None


@publisher(
    source=LocalFileSrc(paths=[F.SOURCES["since"]], src_cfg={SRC_META_DROP_KEY: True}),
    output_tables=["meta_drop"],
)
def lf_meta_drop(country: TableFramesSpec) -> TableFrameSpec:
    return country[0] if country else None


def _data(df: pl.DataFrame) -> list[str]:
    return sorted(c for c in df.columns if not c.startswith(TD_META_COLUMN_PREFIX))


def _meta(df: pl.DataFrame) -> list[str]:
    return sorted(c for c in df.columns if c.startswith(TD_META_COLUMN_PREFIX))


def judge(glob, since, multi, none_out, keep, drop) -> pl.DataFrame:
    out: dict[str, list[str]] = {c: [] for c in _verdict.COLUMNS}

    def add(name: str, problem: str) -> None:
        out["name"].append(name)
        out["source"].append("localfile")
        out["status"].append(_verdict.FAILED if problem else _verdict.OK)
        out["detail"].append(problem[: _verdict.DETAIL_MAX])

    def columns(name: str, got, want) -> None:
        df = materialize(got)
        if df is None or not df.height:
            add(name, "no rows read")
        else:
            data = _data(df)
            add(name, "" if data == sorted(want) else f"data columns {data}, expected {sorted(want)}")

    columns("glob", glob, CITY_COLUMNS)
    columns("since", since, S.COUNTRY)
    df = materialize(multi)
    missing = sorted((set(CITY_COLUMNS) | set(S.COUNTRY)) - set(_data(df))) if df is not None else None
    add("multi", "no rows read" if df is None else (f"misses columns {missing}" if missing else ""))
    df = materialize(none_out)
    add("none_out", "" if df is None else f"a read of no files published {df.height} row(s)")
    df = materialize(keep)
    if df is None:
        add("meta_keep", "no rows read")
    elif _meta(df) != [FILE_META_PATH]:
        add("meta_keep", f"metadata columns {_meta(df)}, expected [{FILE_META_PATH}]")
    else:
        nulls = df[FILE_META_PATH].null_count()
        paths = {str(p).rsplit("/", 1)[-1] for p in df[FILE_META_PATH].to_list()}
        add(
            "meta_keep",
            f"{FILE_META_PATH} null in {nulls} row(s)"
            if nulls
            else ("" if all(p.startswith("country_2") for p in paths) else f"paths {sorted(paths)}"),
        )
    df = materialize(drop)
    add(
        "meta_drop",
        "no rows read"
        if df is None
        else (f"{SRC_META_DROP_KEY} set, still {_meta(df)}" if _meta(df) else ""),
    )
    verdict = pl.DataFrame(out, schema={c: pl.String for c in _verdict.COLUMNS})
    assert verdict.height == CHECKS, f"{verdict.height} verdict rows, CHECKS says {CHECKS}"
    return verdict


@transformer(
    input_tables=[f"src/{t}" for t in ("glob", "since", "multi", "none_out", "meta_keep", "meta_drop")],
    output_tables=["lf_src_verdict"],
    trigger_by=TablesTrigger(tables=[]),
)
def lf_verify(
    glob: TableFrameSpec,
    since: TableFrameSpec,
    multi: TableFrameSpec,
    none_out: TableFrameSpec,
    keep: TableFrameSpec,
    drop: TableFrameSpec,
) -> TableFrameSpec:
    return TableFrame.from_polars(judge(glob, since, multi, none_out, keep, drop))
