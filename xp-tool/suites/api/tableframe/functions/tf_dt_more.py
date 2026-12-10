#
# Copyright 2026 Tabsdata Inc.
#
"""Expr datetime extras — dt.add_business_days / combine / replace_time_zone(None)."""

from __future__ import annotations

from datetime import datetime, time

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
    inputs={"dmr_in": _INPUT},
    checks=[
        Check(
            "dmr_add_bdays",
            lambda f, t: t.select(f.col("ts").dt.add_business_days(3).alias("r")),
            unordered_equal,
        ),
        Check(
            "dmr_combine",
            lambda f, t: t.select(f.col("ts").dt.combine(time(6, 30)).alias("r")),
            unordered_equal,
        ),
        Check(
            "dmr_naive",
            lambda f, t: t.select(f.col("ts").dt.replace_time_zone(None).alias("r")),
            unordered_equal,
        ),
    ],
)
