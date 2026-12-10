#
# Copyright 2026 Tabsdata Inc.
#
"""Expr arithmetic operators — ``+ - * / // % **`` via col-to-col and col-to-literal."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"a": [6, 7, 8], "b": [2, 3, 4]})
CASE = TFCase(
    inputs={"arith_in": _INPUT},
    checks=[
        Check(
            "ar_add",
            lambda f, t: t.select((f.col("a") + f.col("b")).alias("r")),
            unordered_equal,
        ),
        Check(
            "ar_sub",
            lambda f, t: t.select((f.col("a") - f.col("b")).alias("r")),
            unordered_equal,
        ),
        Check(
            "ar_mul",
            lambda f, t: t.select((f.col("a") * f.col("b")).alias("r")),
            unordered_equal,
        ),
        Check(
            "ar_truediv",
            lambda f, t: t.select((f.col("a") / f.col("b")).alias("r")),
            unordered_equal,
        ),
        Check(
            "ar_floordiv",
            lambda f, t: t.select((f.col("a") // f.col("b")).alias("r")),
            unordered_equal,
        ),
        Check(
            "ar_mod",
            lambda f, t: t.select((f.col("a") % f.col("b")).alias("r")),
            unordered_equal,
        ),
        Check(
            "ar_pow",
            lambda f, t: t.select((f.col("a") ** 2).alias("r")),
            unordered_equal,
        ),
    ],
)
