#
# Copyright 2026 Tabsdata Inc.
#
"""Expr comparison operators — ``== != < <= > >=`` producing boolean columns."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"a": [1, 2, 3], "b": [2, 2, 2]})
CASE = TFCase(
    inputs={"cmp_in": _INPUT},
    checks=[
        Check(
            "cmp_eq",
            lambda f, t: t.select((f.col("a") == f.col("b")).alias("r")),
            unordered_equal,
        ),
        Check(
            "cmp_ne",
            lambda f, t: t.select((f.col("a") != f.col("b")).alias("r")),
            unordered_equal,
        ),
        Check(
            "cmp_lt",
            lambda f, t: t.select((f.col("a") < f.col("b")).alias("r")),
            unordered_equal,
        ),
        Check(
            "cmp_le",
            lambda f, t: t.select((f.col("a") <= f.col("b")).alias("r")),
            unordered_equal,
        ),
        Check(
            "cmp_gt",
            lambda f, t: t.select((f.col("a") > f.col("b")).alias("r")),
            unordered_equal,
        ),
        Check(
            "cmp_ge",
            lambda f, t: t.select((f.col("a") >= f.col("b")).alias("r")),
            unordered_equal,
        ),
    ],
)
