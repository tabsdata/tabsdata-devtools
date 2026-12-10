#
# Copyright 2026 Tabsdata Inc.
#
"""Expr str casing — ``to_uppercase`` / ``to_lowercase`` / ``to_titlecase`` / ``reverse``."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"s": ["aB", "Cd", "eF gh"]})
CASE = TFCase(
    inputs={"sc_in": _INPUT},
    checks=[
        Check(
            "sc_upper",
            lambda f, t: t.select(f.col("s").str.to_uppercase().alias("r")),
            unordered_equal,
        ),
        Check(
            "sc_lower",
            lambda f, t: t.select(f.col("s").str.to_lowercase().alias("r")),
            unordered_equal,
        ),
        Check(
            "sc_title",
            lambda f, t: t.select(f.col("s").str.to_titlecase().alias("r")),
            unordered_equal,
        ),
        Check(
            "sc_reverse",
            lambda f, t: t.select(f.col("s").str.reverse().alias("r")),
            unordered_equal,
        ),
    ],
)
