#
# Copyright 2026 Tabsdata Inc.
#
"""Expr str padding — ``pad_start`` / ``pad_end`` (custom fill char) and ``zfill`` (zero-fill)."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"s": ["1", "22", "333"]})
CASE = TFCase(
    inputs={"sd_in": _INPUT},
    checks=[
        Check(
            "sd_pad_start",
            lambda f, t: t.select(f.col("s").str.pad_start(4, "0").alias("r")),
            unordered_equal,
        ),
        Check(
            "sd_pad_end",
            lambda f, t: t.select(f.col("s").str.pad_end(4, "-").alias("r")),
            unordered_equal,
        ),
        Check(
            "sd_zfill",
            lambda f, t: t.select(f.col("s").str.zfill(4).alias("r")),
            unordered_equal,
        ),
    ],
)
