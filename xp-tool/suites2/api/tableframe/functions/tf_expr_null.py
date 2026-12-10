#
# Copyright 2026 Tabsdata Inc.
#
"""Expr null handling — ``is_null is_not_null fill_null``."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"a": [1, None, 3]})
CASE = TFCase(
    inputs={"nl_in": _INPUT},
    checks=[
        Check(
            "nl_is_null",
            lambda f, t: t.select(f.col("a").is_null().alias("r")),
            unordered_equal,
        ),
        Check(
            "nl_is_not_null",
            lambda f, t: t.select(f.col("a").is_not_null().alias("r")),
            unordered_equal,
        ),
        Check(
            "nl_fill",
            lambda f, t: t.select(f.col("a").fill_null(0).alias("r")),
            unordered_equal,
        ),
    ],
)
