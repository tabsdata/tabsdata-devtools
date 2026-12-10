#
# Copyright 2026 Tabsdata Inc.
#
"""Expr rounding — floor/ceil/round (digits + mode)/round_sig_figs."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"a": [1.4, 2.5, -1.6, 3.14159]})
CASE = TFCase(
    inputs={"rd_in": _INPUT},
    checks=[
        Check(
            "rd_floor",
            lambda f, t: t.select(f.col("a").floor().alias("r")),
            unordered_equal,
        ),
        Check(
            "rd_ceil",
            lambda f, t: t.select(f.col("a").ceil().alias("r")),
            unordered_equal,
        ),
        Check(
            "rd_round0",
            lambda f, t: t.select(f.col("a").round(0).alias("r")),
            unordered_equal,
        ),
        Check(
            "rd_round2",
            lambda f, t: t.select(f.col("a").round(2).alias("r")),
            unordered_equal,
        ),
        Check(
            "rd_round_mode",
            lambda f, t: t.select(
                f.col("a").round(0, mode="half_away_from_zero").alias("r")
            ),
            unordered_equal,
        ),
        Check(
            "rd_sigfigs",
            lambda f, t: t.select(f.col("a").round_sig_figs(2).alias("r")),
            unordered_equal,
        ),
    ],
)
