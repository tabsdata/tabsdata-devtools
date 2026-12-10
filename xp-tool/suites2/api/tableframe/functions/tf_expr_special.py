#
# Copyright 2026 Tabsdata Inc.
#
"""Expr special functions — erf/erfc."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"x": [-1.0, 0.0, 0.5, 2.0]})
CASE = TFCase(
    inputs={"sf_in": _INPUT},
    checks=[
        Check(
            "sf_erf",
            lambda f, t: t.select(f.col("x").erf().alias("r")),
            unordered_equal,
        ),
        Check(
            "sf_erfc",
            lambda f, t: t.select(f.col("x").erfc().alias("r")),
            unordered_equal,
        ),
    ],
)
