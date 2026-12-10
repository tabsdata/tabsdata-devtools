#
# Copyright 2026 Tabsdata Inc.
#
"""Expr timezone ops — dt.replace_time_zone/convert_time_zone/base_utc_offset/dst_offset."""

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
    inputs={"dz_in": _INPUT},
    checks=[
        Check(
            "dz_replace_tz",
            lambda f, t: t.select(f.col("ts").dt.replace_time_zone("UTC").alias("r")),
            unordered_equal,
        ),
        Check(
            "dz_convert_tz",
            lambda f, t: t.select(
                f.col("ts")
                .dt.replace_time_zone("UTC")
                .dt.convert_time_zone("America/New_York")
                .alias("r")
            ),
            unordered_equal,
        ),
        Check(
            "dz_base_offset",
            lambda f, t: t.select(
                f.col("ts").dt.replace_time_zone("UTC").dt.base_utc_offset().alias("r")
            ),
            unordered_equal,
        ),
        Check(
            "dz_dst_offset",
            lambda f, t: t.select(
                f.col("ts").dt.replace_time_zone("UTC").dt.dst_offset().alias("r")
            ),
            unordered_equal,
        ),
    ],
)
