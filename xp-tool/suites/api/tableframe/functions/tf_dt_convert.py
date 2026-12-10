#
# Copyright 2026 Tabsdata Inc.
#
"""Expr datetime conversion — dt.to_string/strftime/epoch/timestamp/cast_time_unit."""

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
    inputs={"dv_in": _INPUT},
    checks=[
        Check(
            "dv_to_string",
            lambda f, t: t.select(f.col("ts").dt.to_string("%Y-%m-%d").alias("r")),
            unordered_equal,
        ),
        Check(
            "dv_strftime",
            lambda f, t: t.select(f.col("ts").dt.strftime("%H:%M").alias("r")),
            unordered_equal,
        ),
        Check(
            "dv_epoch",
            lambda f, t: t.select(f.col("ts").dt.epoch("s").alias("r")),
            unordered_equal,
        ),
        Check(
            "dv_timestamp",
            lambda f, t: t.select(f.col("ts").dt.timestamp("ms").alias("r")),
            unordered_equal,
        ),
        Check(
            "dv_cast_unit",
            lambda f, t: t.select(f.col("ts").dt.cast_time_unit("ms").alias("r")),
            unordered_equal,
        ),
    ],
)
