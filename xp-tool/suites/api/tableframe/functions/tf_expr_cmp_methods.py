#
# Copyright 2026 Tabsdata Inc.
#
"""Expr comparison methods — ``eq ne lt le gt ge eq_missing ne_missing``."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"a": [1, 2, 3], "b": [2, 2, 2]})
CASE = TFCase(
    inputs={"eqm_in": _INPUT},
    checks=[
        Check(
            "eqm_eq",
            lambda f, t: t.select(f.col("a").eq(f.col("b")).alias("r")),
            unordered_equal,
        ),
        Check(
            "eqm_ne",
            lambda f, t: t.select(f.col("a").ne(f.col("b")).alias("r")),
            unordered_equal,
        ),
        Check(
            "eqm_lt",
            lambda f, t: t.select(f.col("a").lt(f.col("b")).alias("r")),
            unordered_equal,
        ),
        Check(
            "eqm_le",
            lambda f, t: t.select(f.col("a").le(f.col("b")).alias("r")),
            unordered_equal,
        ),
        Check(
            "eqm_gt",
            lambda f, t: t.select(f.col("a").gt(f.col("b")).alias("r")),
            unordered_equal,
        ),
        Check(
            "eqm_ge",
            lambda f, t: t.select(f.col("a").ge(f.col("b")).alias("r")),
            unordered_equal,
        ),
        Check(
            "eqm_eqm",
            lambda f, t: t.select(f.col("a").eq_missing(f.col("b")).alias("r")),
            unordered_equal,
        ),
        Check(
            "eqm_nem",
            lambda f, t: t.select(f.col("a").ne_missing(f.col("b")).alias("r")),
            unordered_equal,
        ),
    ],
)
