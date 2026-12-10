#
# Copyright 2026 Tabsdata Inc.
#
"""Expr str stripping — ``strip_chars`` / ``strip_chars_start`` / ``strip_chars_end`` / ``strip_prefix`` / ``strip_suffix``."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame(
    {"ws": ["  ab  ", "  cd  ", "  ef  "], "px": ["preA", "preB", "xxC"]}
)
CASE = TFCase(
    inputs={"sp_in": _INPUT},
    checks=[
        Check(
            "sp_strip",
            lambda f, t: t.select(f.col("ws").str.strip_chars().alias("r")),
            unordered_equal,
        ),
        Check(
            "sp_start",
            lambda f, t: t.select(f.col("ws").str.strip_chars_start().alias("r")),
            unordered_equal,
        ),
        Check(
            "sp_end",
            lambda f, t: t.select(f.col("ws").str.strip_chars_end().alias("r")),
            unordered_equal,
        ),
        Check(
            "sp_prefix",
            lambda f, t: t.select(f.col("px").str.strip_prefix("pre").alias("r")),
            unordered_equal,
        ),
        Check(
            "sp_suffix",
            lambda f, t: t.select(f.col("px").str.strip_suffix("A").alias("r")),
            unordered_equal,
        ),
    ],
)
