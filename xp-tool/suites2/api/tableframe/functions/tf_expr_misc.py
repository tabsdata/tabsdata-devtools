#
# Copyright 2026 Tabsdata Inc.
#
"""Expr misc — ``hash alias cast``."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"a": [1, 2, 3, 4]})
CASE = TFCase(
    inputs={"ms_in": _INPUT},
    checks=[
        Check(
            "ms_hash",
            lambda f, t: t.select(f.col("a").hash(seed=0).alias("r")),
            unordered_equal,
        ),
        Check(
            "ms_alias", lambda f, t: t.select(f.col("a").alias("r")), unordered_equal
        ),
        Check(
            "ms_cast",
            lambda f, t: t.select(f.col("a").cast(pl.Float64).alias("r")),
            unordered_equal,
        ),
    ],
)
