#
# Copyright 2026 Tabsdata Inc.
#
"""Expr arithmetic methods — add/sub/mul/truediv/floordiv/mod/pow/neg."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"a": [6, 7, 8], "b": [2, 3, 4]})
CASE = TFCase(
    inputs={"arm_in": _INPUT},
    checks=[
        Check(
            "arm_add",
            lambda f, t: t.select(f.col("a").add(f.col("b")).alias("r")),
            unordered_equal,
        ),
        Check(
            "arm_sub",
            lambda f, t: t.select(f.col("a").sub(f.col("b")).alias("r")),
            unordered_equal,
        ),
        Check(
            "arm_mul",
            lambda f, t: t.select(f.col("a").mul(f.col("b")).alias("r")),
            unordered_equal,
        ),
        Check(
            "arm_truediv",
            lambda f, t: t.select(f.col("a").truediv(f.col("b")).alias("r")),
            unordered_equal,
        ),
        Check(
            "arm_floordiv",
            lambda f, t: t.select(f.col("a").floordiv(f.col("b")).alias("r")),
            unordered_equal,
        ),
        Check(
            "arm_mod",
            lambda f, t: t.select(f.col("a").mod(f.col("b")).alias("r")),
            unordered_equal,
        ),
        Check(
            "arm_pow",
            lambda f, t: t.select(f.col("a").pow(2).alias("r")),
            unordered_equal,
        ),
        Check(
            "arm_neg",
            lambda f, t: t.select(f.col("a").neg().alias("r")),
            unordered_equal,
        ),
    ],
)
