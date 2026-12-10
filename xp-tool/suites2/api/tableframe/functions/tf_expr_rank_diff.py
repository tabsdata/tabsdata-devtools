#
# Copyright 2026 Tabsdata Inc.
#
"""Expr rank/diff — rank methods (average/min/max/dense/ordinal) and diff n.

Order-sensitive: every check sorts on a unique id first, then verifies with
ordered_equal."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, ordered_equal

_INPUT = pl.DataFrame({"id": [1, 2, 3, 4, 5], "v": [10, 10, 30, 20, 20]})
CASE = TFCase(
    inputs={"rk_in": _INPUT},
    checks=[
        Check(
            "rk_average",
            lambda f, t: t.sort("id").select(f.col("v").rank().alias("r")),
            ordered_equal,
        ),
        Check(
            "rk_min",
            lambda f, t: t.sort("id").select(f.col("v").rank("min").alias("r")),
            ordered_equal,
        ),
        Check(
            "rk_max",
            lambda f, t: t.sort("id").select(f.col("v").rank("max").alias("r")),
            ordered_equal,
        ),
        Check(
            "rk_dense",
            lambda f, t: t.sort("id").select(f.col("v").rank("dense").alias("r")),
            ordered_equal,
        ),
        Check(
            "rk_ordinal",
            lambda f, t: t.sort("id").select(f.col("v").rank("ordinal").alias("r")),
            ordered_equal,
        ),
        Check(
            "rk_diff1",
            lambda f, t: t.sort("id").select(f.col("v").diff().alias("r")),
            ordered_equal,
        ),
        Check(
            "rk_diff2",
            lambda f, t: t.sort("id").select(f.col("v").diff(2).alias("r")),
            ordered_equal,
        ),
    ],
)
