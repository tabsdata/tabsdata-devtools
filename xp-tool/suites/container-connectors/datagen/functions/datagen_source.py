#
# Copyright 2026 Tabsdata Inc.
#
"""datagen: the dev DataGenSrc source's contract, judged by ``dg_verify``.

- ``dg_in``: two ``Data`` slots, a frame each, published as they were given.
- ``dg_none``: returns None, so its table has a version and no data.
- ``dg_chunk``: ``Data(df, chunk_size=5)`` over 20 rows, run five times: the
  next 5 rows a run, then an empty frame of the same columns.

``dg_verify`` (``TablesTrigger(tables=[])``, run last) writes ``dg_verdict``,
a row per check, and the lane's verdict step judges it.
"""

from __future__ import annotations

import polars as pl
from tabsdatak.api import (
    TableFrame,
    TableFrameSpec,
    TableFramesSpec,
    TablesTrigger,
    publisher,
    transformer,
)
from tabsdatak.conn.dev import Data, DataGenSrc
from xpharness import verdict as _verdict
from xpharness.cases import materialize

ROWS = pl.DataFrame(
    {
        "code": ["USA", "ESP", "JPN"],
        "name": ["United States", "Spain", "Japan"],
        "population": [331002651, 47351567, 125836021],
    }
)
NARROW = pl.DataFrame({"code": ["USA", "ESP"], "name": ["United States", "Spain"]})
CHUNK = pl.DataFrame(
    {"id": list(range(1, 21)), "name": [f"row-{i:02d}" for i in range(1, 21)]}
)
CHUNK_SIZE, CHUNK_RUNS = 5, 5
#: The ids each chunk run hands out, oldest first: the last finds none left.
EXPECTED_CHUNKS = [list(range(i, i + CHUNK_SIZE)) for i in range(1, 21, CHUNK_SIZE)] + [[]]
CHECKS = 5


@publisher(
    source=DataGenSrc(data=[Data(ROWS), Data(NARROW)]),
    output_tables=["rows", "narrow"],
)
def dg_in(rows: TableFrameSpec, narrow: TableFrameSpec) -> tuple[TableFrameSpec, TableFrameSpec]:
    return rows, narrow


@publisher(source=DataGenSrc(data=[Data(ROWS)]), output_tables=["none_out"])
def dg_none(rows: TableFrameSpec) -> TableFrameSpec:
    return None


@publisher(
    source=DataGenSrc(data=[Data(CHUNK, chunk_size=CHUNK_SIZE)]),
    output_tables=["chunk"],
)
def dg_chunk(chunk: TableFrameSpec) -> TableFrameSpec:
    return chunk


def judge(rows, narrow, none_out, chunks) -> pl.DataFrame:
    out: dict[str, list[str]] = {c: [] for c in _verdict.COLUMNS}

    def add(name: str, problem: str) -> None:
        out["name"].append(name)
        out["source"].append("datagen")
        out["status"].append(_verdict.FAILED if problem else _verdict.OK)
        out["detail"].append(problem[: _verdict.DETAIL_MAX])

    for name, got, want in (("rows", rows, ROWS), ("narrow", narrow, NARROW)):
        df = materialize(got)
        if df is None:
            add(name, "no data")
        elif df.columns != want.columns or df.dtypes != want.dtypes:
            add(name, f"schema {dict(df.schema)}, expected {dict(want.schema)}")
        else:
            add(name, "" if df.equals(want) else f"rows {df.rows()}, expected {want.rows()}")

    df = materialize(none_out)
    add("none_out", "" if df is None else f"a returned None published {df.height} row(s)")

    versions = [materialize(v) for v in (chunks if isinstance(chunks, list) else [chunks])]
    ids = [None if v is None else v["id"].to_list() for v in versions]
    add(
        "chunk_runs",
        "" if ids == EXPECTED_CHUNKS else f"the runs handed ids {ids}, expected {EXPECTED_CHUNKS}",
    )
    last = versions[-1] if versions else None
    add(
        "chunk_exhausted",
        "no last version"
        if last is None
        else ("" if last.columns == CHUNK.columns else f"columns {last.columns}, expected {CHUNK.columns}"),
    )
    verdict = pl.DataFrame(out, schema={c: pl.String for c in _verdict.COLUMNS})
    assert verdict.height == CHECKS, f"{verdict.height} verdict rows, CHECKS says {CHECKS}"
    return verdict


@transformer(
    input_tables=[
        "src/rows",
        "src/narrow",
        "src/none_out",
        f"src/chunk@HEAD~{CHUNK_RUNS - 1}..HEAD",
    ],
    output_tables=["dg_verdict"],
    trigger_by=TablesTrigger(tables=[]),
)
def dg_verify(
    rows: TableFrameSpec,
    narrow: TableFrameSpec,
    none_out: TableFrameSpec,
    chunks: TableFramesSpec,
) -> TableFrameSpec:
    return TableFrame.from_polars(judge(rows, narrow, none_out, chunks))
