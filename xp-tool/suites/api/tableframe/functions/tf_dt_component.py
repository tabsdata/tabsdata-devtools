#
# Copyright 2026 Tabsdata Inc.
#
"""Expr datetime components — dt.year/month/day/hour/minute/second/quarter/week."""

from __future__ import annotations

from datetime import datetime

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame(
    {
        "ts": [
            datetime(2021, 1, 5, 10, 30, 15),
            datetime(2021, 6, 15, 12, 0, 0),
            datetime(2020, 12, 31, 23, 59, 59),
        ]
    }
)
CASE = TFCase(
    inputs={"dc_in": _INPUT},
    checks=[
        Check(
            "dc_year",
            lambda f, t: t.select(f.col("ts").dt.year().alias("r")),
            unordered_equal,
        ),
        Check(
            "dc_month",
            lambda f, t: t.select(f.col("ts").dt.month().alias("r")),
            unordered_equal,
        ),
        Check(
            "dc_day",
            lambda f, t: t.select(f.col("ts").dt.day().alias("r")),
            unordered_equal,
        ),
        Check(
            "dc_hour",
            lambda f, t: t.select(f.col("ts").dt.hour().alias("r")),
            unordered_equal,
        ),
        Check(
            "dc_minute",
            lambda f, t: t.select(f.col("ts").dt.minute().alias("r")),
            unordered_equal,
        ),
        Check(
            "dc_second",
            lambda f, t: t.select(f.col("ts").dt.second().alias("r")),
            unordered_equal,
        ),
        Check(
            "dc_quarter",
            lambda f, t: t.select(f.col("ts").dt.quarter().alias("r")),
            unordered_equal,
        ),
        Check(
            "dc_week",
            lambda f, t: t.select(f.col("ts").dt.week().alias("r")),
            unordered_equal,
        ),
    ],
)
