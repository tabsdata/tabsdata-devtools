#
# Copyright 2026 Tabsdata Inc.
#
"""Expr str slicing — ``slice`` (offset, offset+length) and ``head`` / ``tail`` (leading/trailing chars)."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"s": ["abcdef", "ghijkl", "mnopqr"]})
CASE = TFCase(
    inputs={"ss_in": _INPUT},
    checks=[
        Check(
            "ss_slice_off",
            lambda f, t: t.select(f.col("s").str.slice(2).alias("r")),
            unordered_equal,
        ),
        Check(
            "ss_slice_len",
            lambda f, t: t.select(f.col("s").str.slice(1, 3).alias("r")),
            unordered_equal,
        ),
        Check(
            "ss_head",
            lambda f, t: t.select(f.col("s").str.head(2).alias("r")),
            unordered_equal,
        ),
        Check(
            "ss_tail",
            lambda f, t: t.select(f.col("s").str.tail(2).alias("r")),
            unordered_equal,
        ),
    ],
)
