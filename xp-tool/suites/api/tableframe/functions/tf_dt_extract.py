#
# Copyright 2026 Tabsdata Inc.
#
"""Expr datetime extraction — dt.date/time/is_leap_year."""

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
    inputs={"dx_in": _INPUT},
    checks=[
        Check(
            "dx_date",
            lambda f, t: t.select(f.col("ts").dt.date().alias("r")),
            unordered_equal,
        ),
        Check(
            "dx_time",
            lambda f, t: t.select(f.col("ts").dt.time().alias("r")),
            unordered_equal,
        ),
        Check(
            "dx_isleap",
            lambda f, t: t.select(f.col("ts").dt.is_leap_year().alias("r")),
            unordered_equal,
        ),
    ],
)
