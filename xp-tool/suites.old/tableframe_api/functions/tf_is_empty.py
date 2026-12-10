#
# Copyright 2026 Tabsdata Inc.
#
"""TableFrame.is_empty — a frame with rows, without rows, and after a filter or an aggregation.

``is_empty`` gives a bool, not a frame, so each check writes it into a one-row
frame; an eager polars ``DataFrame`` has the same method for the re-run.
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

_INPUT = pl.DataFrame({"a": [1, 2, 3], "g": ["x", "y", "x"]})
CASE = TFCase(
    inputs={"ie_in": _INPUT},
    checks=[
        Check("ie_rows", lambda f, t: t.select(f.lit(t.is_empty()).alias("r")), unordered_equal),
        Check("ie_filter_some", lambda f, t: t.select(f.lit(t.filter(f.col("a") > 2).is_empty()).alias("r")), unordered_equal),
        Check("ie_filter_none", lambda f, t: t.select(f.lit(t.filter(f.col("a") > 3).is_empty()).alias("r")), unordered_equal),
        Check("ie_cleared", lambda f, t: t.select(f.lit(t.clear().is_empty()).alias("r")), unordered_equal),
        Check("ie_sorted", lambda f, t: t.select(f.lit(t.sort("a").is_empty()).alias("r")), unordered_equal),
        Check("ie_grouped", lambda f, t: t.select(f.lit(t.group_by("g").agg(f.col("a").sum()).is_empty()).alias("r")), unordered_equal),
        Check("ie_grouped_none", lambda f, t: t.select(f.lit(t.filter(f.col("a") > 3).group_by("g").agg(f.col("a").sum()).is_empty()).alias("r")), unordered_equal),
    ],
)


@publisher(source=DataGenSrc(data=CASE.data), output_tables=["ie_in"])
def ie_pub(t: TableFrameSpec) -> TableFrameSpec:
    return t


@transformer(input_tables=[f"{SRC}/ie_in@NEW"], output_tables=CASE.output_names)
def ie_tfr(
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
def ie_sub(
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
