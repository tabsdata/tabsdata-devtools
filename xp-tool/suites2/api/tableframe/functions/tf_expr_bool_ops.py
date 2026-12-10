#
# Copyright 2026 Tabsdata Inc.
#
"""Expr boolean operators — ``& | ^ ~`` producing boolean columns."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame(
    {"p": [True, True, False, False], "q": [True, False, True, False]}
)
CASE = TFCase(
    inputs={"bo_in": _INPUT},
    checks=[
        Check(
            "bo_and",
            lambda f, t: t.select((f.col("p") & f.col("q")).alias("r")),
            unordered_equal,
        ),
        Check(
            "bo_or",
            lambda f, t: t.select((f.col("p") | f.col("q")).alias("r")),
            unordered_equal,
        ),
        Check(
            "bo_xor",
            lambda f, t: t.select((f.col("p") ^ f.col("q")).alias("r")),
            unordered_equal,
        ),
        Check(
            "bo_not", lambda f, t: t.select((~f.col("p")).alias("r")), unordered_equal
        ),
    ],
)
