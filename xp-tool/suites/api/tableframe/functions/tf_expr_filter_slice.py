#
# Copyright 2026 Tabsdata Inc.
#
"""Expr.filter and Expr.slice — predicate-filtered aggregation input and positional expr slice."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, ordered_equal, unordered_equal

_INPUT = pl.DataFrame(
    {"id": [1, 2, 3, 4], "g": ["x", "y", "x", "y"], "v": [10, 20, 30, 40]}
)
CASE = TFCase(
    inputs={"ef_in": _INPUT},
    checks=[
        Check(
            "ef_filter",
            lambda f, t: t.select(f.col("v").filter(f.col("g") == "x").alias("r")),
            unordered_equal,
        ),
        Check(
            "ef_slice",
            lambda f, t: t.sort("id").select(f.col("v").slice(1, 2).alias("r")),
            ordered_equal,
        ),
    ],
)
