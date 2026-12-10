#
# Copyright 2026 Tabsdata Inc.
#
"""Expr datetime boundaries — dt.month_start/month_end/truncate/offset_by/replace."""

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
    inputs={"db_in": _INPUT},
    checks=[
        Check(
            "db_month_start",
            lambda f, t: t.select(f.col("ts").dt.month_start().alias("r")),
            unordered_equal,
        ),
        Check(
            "db_month_end",
            lambda f, t: t.select(f.col("ts").dt.month_end().alias("r")),
            unordered_equal,
        ),
        Check(
            "db_truncate",
            lambda f, t: t.select(f.col("ts").dt.truncate("1mo").alias("r")),
            unordered_equal,
        ),
        Check(
            "db_offset",
            lambda f, t: t.select(f.col("ts").dt.offset_by("1d").alias("r")),
            unordered_equal,
        ),
        Check(
            "db_replace",
            lambda f, t: t.select(f.col("ts").dt.replace(day=1).alias("r")),
            unordered_equal,
        ),
    ],
)
