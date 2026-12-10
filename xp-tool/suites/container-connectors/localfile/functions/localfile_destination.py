#
# Copyright 2026 Tabsdata Inc.
#
"""localfile destination: three rows written in every format, then read back.

- ``lf_rows`` (DataGenSrc) publishes `conncheck.ROWS`.
- ``lf_out_<fmt>`` write them to the file domain: CSV, JSON, Avro, Parquet,
  a CSV with ``;`` as its separator, and one returning None (no file).
- ``lf_rt_<fmt>``, run once the writers committed, read each file back
  through ``LocalFileSrc`` in its format.
- ``lf_verify`` (``TablesTrigger(tables=[])``, run last) writes
  ``lf_dest_verdict``: each read-back holds the rows. The check step reads
  the files themselves (`xpharness.filecheck`): the separator, the header,
  and no file from the subscriber that returned None.
"""

from __future__ import annotations

import polars as pl
from tabsdatak.api import (
    TableFrame,
    TableFrameSpec,
    TableFramesSpec,
    TablesTrigger,
    publisher,
    subscriber,
    transformer,
)
from tabsdatak.conn.common.file.typing_ import DestFileFormat, SrcFileFormat
from tabsdatak.conn.dev import Data, DataGenSrc
from tabsdatak.conn.localfile import LocalFileDest, LocalFileSrc
from xpharness import conncheck as K
from xpharness import filecheck as F
from xpharness import verdict as _verdict
from xpharness.cases import materialize

ROWS = pl.DataFrame([list(r) for r in K.ROWS], schema=list(K.ROW_COLUMNS), orient="row")
#: The formats read back, in lf_verify's parameters' order.
READ_BACK = ("csv", "json", "avro", "parquet")
CHECKS = len(READ_BACK)


@publisher(source=DataGenSrc(data=[Data(ROWS)]), output_tables=["rows"])
def lf_rows(rows: TableFrameSpec) -> TableFrameSpec:
    return rows


@subscriber(
    destination=LocalFileDest(paths=[F.OUT["csv"]], format=DestFileFormat.CSV),
    input_tables=["src/rows"],
)
def lf_out_csv(rows: TableFrameSpec) -> TableFrameSpec:
    return rows


@subscriber(
    destination=LocalFileDest(paths=[F.OUT["json"]], format=DestFileFormat.JSON),
    input_tables=["src/rows"],
)
def lf_out_json(rows: TableFrameSpec) -> TableFrameSpec:
    return rows


@subscriber(
    destination=LocalFileDest(paths=[F.OUT["avro"]], format=DestFileFormat.AVRO),
    input_tables=["src/rows"],
)
def lf_out_avro(rows: TableFrameSpec) -> TableFrameSpec:
    return rows


@subscriber(
    destination=LocalFileDest(paths=[F.OUT["parquet"]], format=DestFileFormat.PARQUET),
    input_tables=["src/rows"],
)
def lf_out_parquet(rows: TableFrameSpec) -> TableFrameSpec:
    return rows


@subscriber(
    destination=LocalFileDest(
        paths=[F.OUT["csv_opts"]],
        format=DestFileFormat.CSV,
        # CSV is the one format that takes format_cfg, keyed by the format.
        format_cfg={DestFileFormat.CSV: {"separator": F.OPTS_SEPARATOR, "include_header": True}},
    ),
    input_tables=["src/rows"],
)
def lf_out_csv_opts(rows: TableFrameSpec) -> TableFrameSpec:
    return rows


@subscriber(
    destination=LocalFileDest(paths=[F.OUT["none"]], format=DestFileFormat.PARQUET),
    input_tables=["src/rows"],
)
def lf_out_none(rows: TableFrameSpec) -> TableFrameSpec:
    return None


@publisher(
    source=LocalFileSrc(paths=[F.OUT["csv"]], format=SrcFileFormat.CSV),
    output_tables=["rt_csv"],
)
def lf_rt_csv(rows: TableFramesSpec) -> TableFrameSpec:
    return rows[0] if rows else None


@publisher(
    source=LocalFileSrc(paths=[F.OUT["json"]], format=SrcFileFormat.JSON),
    output_tables=["rt_json"],
)
def lf_rt_json(rows: TableFramesSpec) -> TableFrameSpec:
    return rows[0] if rows else None


@publisher(
    source=LocalFileSrc(paths=[F.OUT["avro"]], format=SrcFileFormat.AVRO),
    output_tables=["rt_avro"],
)
def lf_rt_avro(rows: TableFramesSpec) -> TableFrameSpec:
    return rows[0] if rows else None


@publisher(
    source=LocalFileSrc(paths=[F.OUT["parquet"]], format=SrcFileFormat.PARQUET),
    output_tables=["rt_parquet"],
)
def lf_rt_parquet(rows: TableFramesSpec) -> TableFrameSpec:
    return rows[0] if rows else None


def judge(*frames) -> pl.DataFrame:
    out: dict[str, list[str]] = {c: [] for c in _verdict.COLUMNS}
    want = sorted(ROWS.rows())
    for fmt, got in zip(READ_BACK, frames, strict=True):
        df = materialize(got)
        if df is None:
            problem = "nothing read back"
        elif sorted(c for c in df.columns if not c.startswith("@td.")) != sorted(ROWS.columns):
            problem = f"columns {df.columns}, expected {ROWS.columns}"
        else:
            rows = sorted(df.select(ROWS.columns).rows())
            problem = "" if rows == want else f"rows {rows}, expected {want}"
        out["name"].append(f"read_back_{fmt}")
        out["source"].append("localfile")
        out["status"].append(_verdict.FAILED if problem else _verdict.OK)
        out["detail"].append(problem[: _verdict.DETAIL_MAX])
    return pl.DataFrame(out, schema={c: pl.String for c in _verdict.COLUMNS})


@transformer(
    input_tables=[f"rt/rt_{fmt}" for fmt in READ_BACK],
    output_tables=["lf_dest_verdict"],
    trigger_by=TablesTrigger(tables=[]),
)
def lf_verify(
    csv: TableFrameSpec,
    json: TableFrameSpec,
    avro: TableFrameSpec,
    parquet: TableFrameSpec,
) -> TableFrameSpec:
    return TableFrame.from_polars(judge(csv, json, avro, parquet))
