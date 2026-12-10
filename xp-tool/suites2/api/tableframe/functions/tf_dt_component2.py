#
# Copyright 2026 Tabsdata Inc.
#
"""Expr datetime components — dt.weekday/ordinal_day/iso_year/millennium/century/millisecond/microsecond/nanosecond."""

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
    inputs={"dc2_in": _INPUT},
    checks=[
        Check(
            "dc2_weekday",
            lambda f, t: t.select(f.col("ts").dt.weekday().alias("r")),
            unordered_equal,
        ),
        Check(
            "dc2_ordinal",
            lambda f, t: t.select(f.col("ts").dt.ordinal_day().alias("r")),
            unordered_equal,
        ),
        Check(
            "dc2_isoyear",
            lambda f, t: t.select(f.col("ts").dt.iso_year().alias("r")),
            unordered_equal,
        ),
        Check(
            "dc2_millennium",
            lambda f, t: t.select(f.col("ts").dt.millennium().alias("r")),
            unordered_equal,
        ),
        Check(
            "dc2_century",
            lambda f, t: t.select(f.col("ts").dt.century().alias("r")),
            unordered_equal,
        ),
        Check(
            "dc2_ms",
            lambda f, t: t.select(f.col("ts").dt.millisecond().alias("r")),
            unordered_equal,
        ),
        Check(
            "dc2_us",
            lambda f, t: t.select(f.col("ts").dt.microsecond().alias("r")),
            unordered_equal,
        ),
        Check(
            "dc2_ns",
            lambda f, t: t.select(f.col("ts").dt.nanosecond().alias("r")),
            unordered_equal,
        ),
    ],
)
