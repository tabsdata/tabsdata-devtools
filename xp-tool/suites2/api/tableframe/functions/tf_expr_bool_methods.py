#
# Copyright 2026 Tabsdata Inc.
#
"""Expr boolean methods — ``and_ or_ xor not_`` producing boolean columns."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame(
    {"p": [True, True, False, False], "q": [True, False, True, False]}
)
CASE = TFCase(
    inputs={"bm_in": _INPUT},
    checks=[
        Check(
            "bm_and",
            lambda f, t: t.select(f.col("p").and_(f.col("q")).alias("r")),
            unordered_equal,
        ),
        Check(
            "bm_or",
            lambda f, t: t.select(f.col("p").or_(f.col("q")).alias("r")),
            unordered_equal,
        ),
        Check(
            "bm_xor",
            lambda f, t: t.select(f.col("p").xor(f.col("q")).alias("r")),
            unordered_equal,
        ),
        Check(
            "bm_not",
            lambda f, t: t.select(f.col("p").not_().alias("r")),
            unordered_equal,
        ),
    ],
)
