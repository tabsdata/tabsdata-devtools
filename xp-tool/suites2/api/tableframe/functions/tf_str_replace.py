#
# Copyright 2026 Tabsdata Inc.
#
"""Expr str replacement — ``replace`` (first match) and ``replace_all``, each in regex and literal form."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"s": ["aXaXa", "bYb", "cZc"]})
CASE = TFCase(
    inputs={"sr_in": _INPUT},
    checks=[
        Check(
            "sr_replace",
            lambda f, t: t.select(f.col("s").str.replace("a", "_").alias("r")),
            unordered_equal,
        ),
        Check(
            "sr_replace_lit",
            lambda f, t: t.select(
                f.col("s").str.replace("a", "_", literal=True).alias("r")
            ),
            unordered_equal,
        ),
        Check(
            "sr_replace_all",
            lambda f, t: t.select(f.col("s").str.replace_all("a", "_").alias("r")),
            unordered_equal,
        ),
        Check(
            "sr_replace_all_lit",
            lambda f, t: t.select(
                f.col("s").str.replace_all("X", "_", literal=True).alias("r")
            ),
            unordered_equal,
        ),
    ],
)
