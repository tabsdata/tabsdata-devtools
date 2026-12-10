#
# Copyright 2026 Tabsdata Inc.
#
"""Expr aggregations — min/max/sum/mean/median/n_unique/count/len."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"a": [3, 1, 2, 4, 4]})
CASE = TFCase(
    inputs={"ag_in": _INPUT},
    checks=[
        Check(
            "ag_min",
            lambda f, t: t.select(f.col("a").min().alias("r")),
            unordered_equal,
        ),
        Check(
            "ag_max",
            lambda f, t: t.select(f.col("a").max().alias("r")),
            unordered_equal,
        ),
        Check(
            "ag_sum",
            lambda f, t: t.select(f.col("a").sum().alias("r")),
            unordered_equal,
        ),
        Check(
            "ag_mean",
            lambda f, t: t.select(f.col("a").mean().alias("r")),
            unordered_equal,
        ),
        Check(
            "ag_median",
            lambda f, t: t.select(f.col("a").median().alias("r")),
            unordered_equal,
        ),
        Check(
            "ag_nunique",
            lambda f, t: t.select(f.col("a").n_unique().alias("r")),
            unordered_equal,
        ),
        Check(
            "ag_count",
            lambda f, t: t.select(f.col("a").count().alias("r")),
            unordered_equal,
        ),
        Check(
            "ag_len",
            lambda f, t: t.select(f.col("a").len().alias("r")),
            unordered_equal,
        ),
    ],
)
