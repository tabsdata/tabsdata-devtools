#
# Copyright 2026 Tabsdata Inc.
#
"""Expr str deeper params — to_integer(base) / replace(n) / to_datetime(fmt, time_zone)."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame(
    {
        "h": ["ff", "10", "2a"],
        "dt": ["2021-01-01 10:00:00", "2021-06-15 12:30:00", "2021-12-31 23:59:59"],
        "s": ["aXaXa", "bYb", "cZc"],
    }
)
CASE = TFCase(
    inputs={"spm_in": _INPUT},
    checks=[
        Check(
            "spm_to_int_base",
            lambda f, t: t.select(f.col("h").str.to_integer(base=16).alias("r")),
            unordered_equal,
        ),
        Check(
            "spm_replace_n2",
            lambda f, t: t.select(f.col("s").str.replace("a", "_", n=2).alias("r")),
            unordered_equal,
        ),
        Check(
            "spm_to_datetime_fmt",
            lambda f, t: t.select(
                f.col("dt").str.to_datetime("%Y-%m-%d %H:%M:%S").alias("r")
            ),
            unordered_equal,
        ),
        Check(
            "spm_to_datetime_tz",
            lambda f, t: t.select(
                f.col("dt")
                .str.to_datetime("%Y-%m-%d %H:%M:%S", time_zone="UTC")
                .alias("r")
            ),
            unordered_equal,
        ),
    ],
)
