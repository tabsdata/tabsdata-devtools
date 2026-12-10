#
# Copyright 2026 Tabsdata Inc.
#
"""Expr membership/range — is_in and is_between across all closed variants."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"a": [1, 2, 3, 4, 5]})
CASE = TFCase(
    inputs={"ib_in": _INPUT},
    checks=[
        Check(
            "ib_isin",
            lambda f, t: t.select(f.col("a").is_in([2, 4]).alias("r")),
            unordered_equal,
        ),
        Check(
            "ib_between_both",
            lambda f, t: t.select(f.col("a").is_between(2, 4).alias("r")),
            unordered_equal,
        ),
        Check(
            "ib_between_left",
            lambda f, t: t.select(
                f.col("a").is_between(2, 4, closed="left").alias("r")
            ),
            unordered_equal,
        ),
        Check(
            "ib_between_right",
            lambda f, t: t.select(
                f.col("a").is_between(2, 4, closed="right").alias("r")
            ),
            unordered_equal,
        ),
        Check(
            "ib_between_none",
            lambda f, t: t.select(
                f.col("a").is_between(2, 4, closed="none").alias("r")
            ),
            unordered_equal,
        ),
    ],
)
