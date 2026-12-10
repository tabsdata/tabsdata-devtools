#
# Copyright 2026 Tabsdata Inc.
#
"""Expr row-wise functions — ``coalesce struct concat_list any_horizontal all_horizontal len int_range``.

``struct`` of a wildcard is compared with the polars struct of every column: it
matches only while the wildcard leaves out the ``$td.*`` system columns.
"""
from __future__ import annotations

import polars as pl
from tabsdatak.api import TableFrameSpec, TableFramesSpec, publisher, subscriber, transformer
from tabsdatak.conn.dev import DataGenSrc, TrashDest
from tabsdatak.tableframe import TableFrame
from tabsdatak.tableframe.functions import concat

try:
    from ._harness import OPS, SRC, Check, TFCase, unordered_equal
except ImportError:
    from _harness import OPS, SRC, Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"a": [1, None, 3, 4], "b": [10, 20, None, 40], "c": [7, 8, 9, 10]})
CASE = TFCase(
    inputs={"hz_in": _INPUT},
    checks=[
        Check("hz_coalesce", lambda f, t: t.select("c", f.coalesce("a", "b").alias("r")), unordered_equal),
        Check("hz_coalesce_lit", lambda f, t: t.select("c", f.coalesce(f.col("a") * 2, f.lit(0)).alias("r")), unordered_equal),
        Check("hz_struct", lambda f, t: t.select("c", f.struct("a", "b").alias("r")), unordered_equal),
        Check("hz_struct_named", lambda f, t: t.select("c", f.struct(double=f.col("c") * 2, first="a").alias("r")), unordered_equal),
        Check("hz_struct_star", lambda f, t: t.select("c", f.struct("*").alias("r")), unordered_equal),
        Check("hz_struct_all", lambda f, t: t.select("c", f.struct(f.all()).alias("r")), unordered_equal),
        Check("hz_concat_list", lambda f, t: t.select("c", f.concat_list("a", "b").alias("r")), unordered_equal),
        Check("hz_any", lambda f, t: t.select("c", f.any_horizontal(f.col("a").is_null(), f.col("b").is_null()).alias("r")), unordered_equal),
        Check("hz_any_star", lambda f, t: t.select("c", f.any_horizontal(f.col("*").is_null()).alias("r")), unordered_equal),
        Check("hz_all", lambda f, t: t.select("c", f.all_horizontal(f.col("a") > 0, f.col("b") > 15).alias("r")), unordered_equal),
        Check("hz_len", lambda f, t: t.select(f.len().alias("r")), unordered_equal),
        Check("hz_len_agg", lambda f, t: t.group_by(f.col("a").is_null().alias("missing")).agg(f.len().alias("r")), unordered_equal),
        Check("hz_int_range", lambda f, t: t.sort("c").select("c", f.int_range(f.len()).alias("r")), unordered_equal),
    ],
)


@publisher(source=DataGenSrc(data=CASE.data), output_tables=["hz_in"])
def hz_pub(t: TableFrameSpec) -> TableFrameSpec:
    return t


@transformer(input_tables=[f"{SRC}/hz_in@NEW"], output_tables=CASE.output_names)
def hz_tfr(
    t_versions: TableFramesSpec,
) -> tuple[
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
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
def hz_sub(
    c0: TableFrameSpec,
    c1: TableFrameSpec,
    c2: TableFrameSpec,
    c3: TableFrameSpec,
    c4: TableFrameSpec,
    c5: TableFrameSpec,
    c6: TableFrameSpec,
    c7: TableFrameSpec,
    c8: TableFrameSpec,
    c9: TableFrameSpec,
    c10: TableFrameSpec,
    c11: TableFrameSpec,
    c12: TableFrameSpec,
) -> TableFrameSpec:
    CASE.verify([c0, c1, c2, c3, c4, c5, c6, c7, c8, c9, c10, c11, c12])
    return TableFrame.empty()
