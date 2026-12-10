#
# Copyright 2026 Tabsdata Inc.
#
"""Expr str length — ``len_bytes`` (UTF-8 byte count) and ``len_chars`` (code points)."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"s": ["a", "bb", "ccc", "déf"]})
CASE = TFCase(
    inputs={"sn_in": _INPUT},
    checks=[
        Check(
            "sn_bytes",
            lambda f, t: t.select(f.col("s").str.len_bytes().alias("r")),
            unordered_equal,
        ),
        Check(
            "sn_chars",
            lambda f, t: t.select(f.col("s").str.len_chars().alias("r")),
            unordered_equal,
        ),
    ],
)
