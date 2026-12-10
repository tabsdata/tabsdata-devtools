#
# Copyright 2026 Tabsdata Inc.
#
"""Expr trigonometric methods — sin/cos/tan/cot and their inverses arcsin/arccos/arctan."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"x": [0.2, 0.5, 0.8]})
CASE = TFCase(
    inputs={"tg_in": _INPUT},
    checks=[
        Check(
            "tg_sin",
            lambda f, t: t.select(f.col("x").sin().alias("r")),
            unordered_equal,
        ),
        Check(
            "tg_cos",
            lambda f, t: t.select(f.col("x").cos().alias("r")),
            unordered_equal,
        ),
        Check(
            "tg_tan",
            lambda f, t: t.select(f.col("x").tan().alias("r")),
            unordered_equal,
        ),
        Check(
            "tg_cot",
            lambda f, t: t.select(f.col("x").cot().alias("r")),
            unordered_equal,
        ),
        Check(
            "tg_arcsin",
            lambda f, t: t.select(f.col("x").arcsin().alias("r")),
            unordered_equal,
        ),
        Check(
            "tg_arccos",
            lambda f, t: t.select(f.col("x").arccos().alias("r")),
            unordered_equal,
        ),
        Check(
            "tg_arctan",
            lambda f, t: t.select(f.col("x").arctan().alias("r")),
            unordered_equal,
        ),
    ],
)
