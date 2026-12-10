#
# Copyright 2026 Tabsdata Inc.
#
"""Expr.reinterpret — reinterpret 64-bit integer bits as unsigned and as signed."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"a": [1, 2, 3, 4]})
CASE = TFCase(
    inputs={"ri_in": _INPUT},
    checks=[
        Check(
            "ri_unsigned",
            lambda f, t: t.select(f.col("a").reinterpret(signed=False).alias("r")),
            unordered_equal,
        ),
        Check(
            "ri_signed",
            lambda f, t: t.select(f.col("a").reinterpret(signed=True).alias("r")),
            unordered_equal,
        ),
    ],
)
