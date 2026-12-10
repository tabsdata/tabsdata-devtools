#
# Copyright 2026 Tabsdata Inc.
#
"""Expr str matching — ``contains`` (regex + literal) / ``starts_with`` / ``ends_with`` / ``count_matches`` / ``find``."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"s": ["cat", "category", "dog", "a.b"]})
CASE = TFCase(
    inputs={"sm_in": _INPUT},
    checks=[
        Check(
            "sm_contains",
            lambda f, t: t.select(f.col("s").str.contains("cat").alias("r")),
            unordered_equal,
        ),
        Check(
            "sm_contains_lit",
            lambda f, t: t.select(
                f.col("s").str.contains("a.b", literal=True).alias("r")
            ),
            unordered_equal,
        ),
        Check(
            "sm_starts",
            lambda f, t: t.select(f.col("s").str.starts_with("cat").alias("r")),
            unordered_equal,
        ),
        Check(
            "sm_ends",
            lambda f, t: t.select(f.col("s").str.ends_with("g").alias("r")),
            unordered_equal,
        ),
        Check(
            "sm_count",
            lambda f, t: t.select(f.col("s").str.count_matches("a").alias("r")),
            unordered_equal,
        ),
        Check(
            "sm_find",
            lambda f, t: t.select(f.col("s").str.find("a").alias("r")),
            unordered_equal,
        ),
    ],
)
