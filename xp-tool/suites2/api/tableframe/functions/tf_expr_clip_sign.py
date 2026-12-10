#
# Copyright 2026 Tabsdata Inc.
#
"""Expr clip/sign/abs — clip both/lower/upper bounds, sign, abs."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"a": [-5, 2, 10, -1]})
CASE = TFCase(
    inputs={"cs_in": _INPUT},
    checks=[
        Check(
            "cs_clip_both",
            lambda f, t: t.select(f.col("a").clip(0, 5).alias("r")),
            unordered_equal,
        ),
        Check(
            "cs_clip_lo",
            lambda f, t: t.select(f.col("a").clip(0).alias("r")),
            unordered_equal,
        ),
        Check(
            "cs_clip_hi",
            lambda f, t: t.select(f.col("a").clip(None, 5).alias("r")),
            unordered_equal,
        ),
        Check(
            "cs_sign",
            lambda f, t: t.select(f.col("a").sign().alias("r")),
            unordered_equal,
        ),
        Check(
            "cs_abs",
            lambda f, t: t.select(f.col("a").abs().alias("r")),
            unordered_equal,
        ),
    ],
)
