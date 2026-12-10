#
# Copyright 2026 Tabsdata Inc.
#
"""Expr digest — ``sha256`` of strings, binary values and whole rows.

polars has no ``sha256``, so the expectation is computed with ``hashlib`` instead
of by re-running the op: the digest of the UTF-8 bytes, as lowercase hex.
"""
from __future__ import annotations

import hashlib

import polars as pl
from tabsdatak.api import TableFrameSpec, TableFramesSpec, publisher, subscriber, transformer
from tabsdatak.conn.dev import DataGenSrc, TrashDest
from tabsdatak.tableframe import TableFrame
from tabsdatak.tableframe.functions import concat

try:
    from ._harness import OPS, SRC, Check, TFCase, unordered_equal
except ImportError:
    from _harness import OPS, SRC, Check, TFCase, unordered_equal

def _sha256(value):
    if value is None:
        return None
    data = value.encode() if isinstance(value, str) else value
    return hashlib.sha256(data).hexdigest()


def _digest(expr: pl.Expr) -> pl.Expr:
    return expr.map_elements(_sha256, return_dtype=pl.String)


_INPUT = pl.DataFrame({"id": [1, 2, 3, 4], "s": ["", "abc", None, "€uro"], "n": [10, None, 30, 40]})
CASE = TFCase(
    inputs={"sh_in": _INPUT},
    checks=[
        Check("sh_string", lambda f, t: t.select("id", f.sha256(f.col("s")).alias("r")), unordered_equal,
              expected=lambda t: t.select("id", _digest(pl.col("s")).alias("r"))),
        Check("sh_name", lambda f, t: t.select("id", f.sha256("s").alias("r")), unordered_equal,
              expected=lambda t: t.select("id", _digest(pl.col("s")).alias("r"))),
        Check("sh_binary", lambda f, t: t.select("id", f.sha256(f.col("s").cast(pl.Binary)).alias("r")), unordered_equal,
              expected=lambda t: t.select("id", _digest(pl.col("s")).alias("r"))),
        Check("sh_cast", lambda f, t: t.select("id", f.sha256(f.col("n").cast(pl.String)).alias("r")), unordered_equal,
              expected=lambda t: t.select("id", _digest(pl.col("n").cast(pl.String)).alias("r"))),
        Check("sh_row", lambda f, t: t.select("id", f.sha256(f.struct("id", "s").struct.json_encode()).alias("r")), unordered_equal,
              expected=lambda t: t.select("id", _digest(pl.struct("id", "s").struct.json_encode()).alias("r"))),
        Check("sh_whole_row", lambda f, t: t.select("id", f.sha256(f.struct(f.all()).struct.json_encode()).alias("r")), unordered_equal,
              expected=lambda t: t.select("id", _digest(pl.struct(pl.all()).struct.json_encode()).alias("r"))),
        Check("sh_with_columns", lambda f, t: t.with_columns(f.sha256(f.col("s")).alias("r")), unordered_equal,
              expected=lambda t: t.with_columns(_digest(pl.col("s")).alias("r"))),
    ],
)


@publisher(source=DataGenSrc(data=CASE.data), output_tables=["sh_in"])
def sh_pub(t: TableFrameSpec) -> TableFrameSpec:
    return t


@transformer(input_tables=[f"{SRC}/sh_in@NEW"], output_tables=CASE.output_names)
def sh_tfr(
    t_versions: TableFramesSpec,
) -> tuple[
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
]:
    t = concat(t_versions or [])
    return CASE.transform(t)


@subscriber(destination=TrashDest(), input_tables=[f"{OPS}/{n}" for n in CASE.output_names])
def sh_sub(
    c0: TableFrameSpec,
    c1: TableFrameSpec,
    c2: TableFrameSpec,
    c3: TableFrameSpec,
    c4: TableFrameSpec,
    c5: TableFrameSpec,
    c6: TableFrameSpec,
) -> TableFrameSpec:
    CASE.verify([c0, c1, c2, c3, c4, c5, c6])
    return TableFrame.empty()
