#
# Copyright 2026 Tabsdata Inc.
#
"""Expr reflected operators — right-hand ``+ - * / // % **`` and ``& | ^``."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"a": [6, 7, 8, 9], "p": [True, False, True, False]})
CASE = TFCase(
    inputs={"rf_in": _INPUT},
    checks=[
        Check(
            "rf_radd",
            lambda f, t: t.select((5 + f.col("a")).alias("r")),
            unordered_equal,
        ),
        Check(
            "rf_rsub",
            lambda f, t: t.select((100 - f.col("a")).alias("r")),
            unordered_equal,
        ),
        Check(
            "rf_rmul",
            lambda f, t: t.select((3 * f.col("a")).alias("r")),
            unordered_equal,
        ),
        Check(
            "rf_rtruediv",
            lambda f, t: t.select((60 / f.col("a")).alias("r")),
            unordered_equal,
        ),
        Check(
            "rf_rfloordiv",
            lambda f, t: t.select((100 // f.col("a")).alias("r")),
            unordered_equal,
        ),
        Check(
            "rf_rmod",
            lambda f, t: t.select((100 % f.col("a")).alias("r")),
            unordered_equal,
        ),
        Check(
            "rf_rpow",
            lambda f, t: t.select((2 ** f.col("a")).alias("r")),
            unordered_equal,
        ),
        Check(
            "rf_rand",
            lambda f, t: t.select((True & f.col("p")).alias("r")),
            unordered_equal,
        ),
        Check(
            "rf_ror",
            lambda f, t: t.select((True | f.col("p")).alias("r")),
            unordered_equal,
        ),
        Check(
            "rf_rxor",
            lambda f, t: t.select((True ^ f.col("p")).alias("r")),
            unordered_equal,
        ),
    ],
)
