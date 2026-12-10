#
# Copyright 2026 Tabsdata Inc.
#
"""Expr unary operators — negation ``-``, unary plus ``+`` and builtin ``abs``."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"a": [-5, 2, -8, 3]})
CASE = TFCase(
    inputs={"uy_in": _INPUT},
    checks=[
        Check(
            "uy_neg", lambda f, t: t.select((-f.col("a")).alias("r")), unordered_equal
        ),
        Check(
            "uy_pos", lambda f, t: t.select((+f.col("a")).alias("r")), unordered_equal
        ),
        Check(
            "uy_abs", lambda f, t: t.select(abs(f.col("a")).alias("r")), unordered_equal
        ),
    ],
)
