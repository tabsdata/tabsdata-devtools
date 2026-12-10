#
# Copyright 2026 Tabsdata Inc.
#
"""Expr conditionals — ``when then otherwise``, chained, and without ``otherwise``."""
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

_INPUT = pl.DataFrame({"a": [1, 5, 50, 500, None], "b": [1, 2, 3, 4, 5], "s": ["u", "v", "w", "x", "y"]})
CASE = TFCase(
    inputs={"wh_in": _INPUT},
    checks=[
        Check("wh_otherwise", lambda f, t: t.select("b", f.when(f.col("a") > 10).then(f.lit("high")).otherwise(f.lit("low")).alias("r")), unordered_equal),
        Check("wh_no_otherwise", lambda f, t: t.select("b", f.when(f.col("a") > 10).then(f.col("s")).alias("r")), unordered_equal),
        Check("wh_chained", lambda f, t: t.select("b", f.when(f.col("a") > 100).then(3).when(f.col("a") > 10).then(2).when(f.col("a") > 0).then(1).otherwise(0).alias("r")), unordered_equal),
        Check("wh_chained_no_otherwise", lambda f, t: t.select("b", f.when(f.col("a") > 100).then(3).when(f.col("a") > 10).then(2).alias("r")), unordered_equal),
        Check("wh_predicates", lambda f, t: t.select("b", f.when(f.col("a") > 1, f.col("b") < 4).then(1).otherwise(0).alias("r")), unordered_equal),
        Check("wh_constraint", lambda f, t: t.select("b", f.when(b=2).then(f.col("a")).otherwise(-1).alias("r")), unordered_equal),
        Check("wh_then_as_expr", lambda f, t: t.select("b", (f.when(f.col("a") > 10).then(f.col("a")) * 2).fill_null(0).alias("r")), unordered_equal),
        Check("wh_with_columns", lambda f, t: t.with_columns(f.when(f.col("a").is_null()).then(f.col("b")).otherwise(f.col("a")).alias("a")), unordered_equal),
        Check("wh_filter", lambda f, t: t.filter(f.when(f.col("a").is_null()).then(False).otherwise(f.col("a") > 10)), unordered_equal),
    ],
)


@publisher(source=DataGenSrc(data=CASE.data), output_tables=["wh_in"])
def wh_pub(t: TableFrameSpec) -> TableFrameSpec:
    return t


@transformer(input_tables=[f"{SRC}/wh_in@NEW"], output_tables=CASE.output_names)
def wh_tfr(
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
]:
    t = concat(t_versions or [])
    return CASE.transform(t)


@subscriber(destination=TrashDest(), input_tables=[f"{OPS}/{n}" for n in CASE.output_names])
def wh_sub(
    c0: TableFrameSpec,
    c1: TableFrameSpec,
    c2: TableFrameSpec,
    c3: TableFrameSpec,
    c4: TableFrameSpec,
    c5: TableFrameSpec,
    c6: TableFrameSpec,
    c7: TableFrameSpec,
    c8: TableFrameSpec,
) -> TableFrameSpec:
    CASE.verify([c0, c1, c2, c3, c4, c5, c6, c7, c8])
    return TableFrame.empty()
