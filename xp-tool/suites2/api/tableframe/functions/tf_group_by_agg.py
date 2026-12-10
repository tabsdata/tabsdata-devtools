#
# Copyright 2026 Tabsdata Inc.
#
"""TableFrame.group_by(...).agg — sum / mean / min / max / count / n_unique
aggregations keyed by a group column."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"k": ["x", "x", "y", "y", "z"], "v": [1, 2, 3, 4, 5]})
CASE = TFCase(
    inputs={"gba_in": _INPUT},
    checks=[
        Check(
            "gba_sum",
            lambda f, t: t.group_by("k").agg(f.col("v").sum().alias("s")),
            unordered_equal,
        ),
        Check(
            "gba_mean",
            lambda f, t: t.group_by("k").agg(f.col("v").mean().alias("m")),
            unordered_equal,
        ),
        Check(
            "gba_min",
            lambda f, t: t.group_by("k").agg(f.col("v").min().alias("mn")),
            unordered_equal,
        ),
        Check(
            "gba_max",
            lambda f, t: t.group_by("k").agg(f.col("v").max().alias("mx")),
            unordered_equal,
        ),
        Check(
            "gba_count",
            lambda f, t: t.group_by("k").agg(f.col("v").count().alias("c")),
            unordered_equal,
        ),
        Check(
            "gba_nunique",
            lambda f, t: t.group_by("k").agg(f.col("v").n_unique().alias("nu")),
            unordered_equal,
        ),
    ],
)
