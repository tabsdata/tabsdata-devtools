#
# Copyright 2026 Tabsdata Inc.
#
"""Expr duration totals — dt.total_days/hours/minutes/seconds/milliseconds/microseconds/nanoseconds."""

from __future__ import annotations

from datetime import timedelta

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame(
    {"dur": [timedelta(days=1, hours=2), timedelta(hours=5), timedelta(minutes=90)]}
)
CASE = TFCase(
    inputs={"dd_in": _INPUT},
    checks=[
        Check(
            "dd_days",
            lambda f, t: t.select(f.col("dur").dt.total_days().alias("r")),
            unordered_equal,
        ),
        Check(
            "dd_hours",
            lambda f, t: t.select(f.col("dur").dt.total_hours().alias("r")),
            unordered_equal,
        ),
        Check(
            "dd_minutes",
            lambda f, t: t.select(f.col("dur").dt.total_minutes().alias("r")),
            unordered_equal,
        ),
        Check(
            "dd_seconds",
            lambda f, t: t.select(f.col("dur").dt.total_seconds().alias("r")),
            unordered_equal,
        ),
        Check(
            "dd_ms",
            lambda f, t: t.select(f.col("dur").dt.total_milliseconds().alias("r")),
            unordered_equal,
        ),
        Check(
            "dd_us",
            lambda f, t: t.select(f.col("dur").dt.total_microseconds().alias("r")),
            unordered_equal,
        ),
        Check(
            "dd_ns",
            lambda f, t: t.select(f.col("dur").dt.total_nanoseconds().alias("r")),
            unordered_equal,
        ),
    ],
)
