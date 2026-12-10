#
# Copyright 2026 Tabsdata Inc.
#
"""Expr NaN / infinity handling — ``is_nan is_not_nan is_finite is_infinite fill_nan``."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"a": [1.0, float("nan"), float("inf"), float("-inf")]})
CASE = TFCase(
    inputs={"nan_in": _INPUT},
    checks=[
        Check(
            "nan_is_nan",
            lambda f, t: t.select(f.col("a").is_nan().alias("r")),
            unordered_equal,
        ),
        Check(
            "nan_is_not_nan",
            lambda f, t: t.select(f.col("a").is_not_nan().alias("r")),
            unordered_equal,
        ),
        Check(
            "nan_is_finite",
            lambda f, t: t.select(f.col("a").is_finite().alias("r")),
            unordered_equal,
        ),
        Check(
            "nan_is_infinite",
            lambda f, t: t.select(f.col("a").is_infinite().alias("r")),
            unordered_equal,
        ),
        Check(
            "nan_fill",
            lambda f, t: t.select(f.col("a").fill_nan(0.0).alias("r")),
            unordered_equal,
        ),
    ],
)
