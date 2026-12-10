#
# Copyright 2026 Tabsdata Inc.
#
"""Expr power/exponential/logarithm methods — sqrt/cbrt/exp and log/log(base)/log10/log1p."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"x": [1.0, 2.0, 4.0]})
CASE = TFCase(
    inputs={"el_in": _INPUT},
    checks=[
        Check(
            "el_sqrt",
            lambda f, t: t.select(f.col("x").sqrt().alias("r")),
            unordered_equal,
        ),
        Check(
            "el_cbrt",
            lambda f, t: t.select(f.col("x").cbrt().alias("r")),
            unordered_equal,
        ),
        Check(
            "el_exp",
            lambda f, t: t.select(f.col("x").exp().alias("r")),
            unordered_equal,
        ),
        Check(
            "el_log",
            lambda f, t: t.select(f.col("x").log().alias("r")),
            unordered_equal,
        ),
        Check(
            "el_log_base",
            lambda f, t: t.select(f.col("x").log(10).alias("r")),
            unordered_equal,
        ),
        Check(
            "el_log10",
            lambda f, t: t.select(f.col("x").log10().alias("r")),
            unordered_equal,
        ),
        Check(
            "el_log1p",
            lambda f, t: t.select(f.col("x").log1p().alias("r")),
            unordered_equal,
        ),
    ],
)
