#
# Copyright 2026 Tabsdata Inc.
#
"""Expr first/last/is_unique — sorted by a unique id, so order-sensitive."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, ordered_equal

_INPUT = pl.DataFrame({"id": [3, 1, 2], "v": [30, 10, 20]})
CASE = TFCase(
    inputs={"fl_in": _INPUT},
    checks=[
        Check(
            "fl_first",
            lambda f, t: t.sort("id").select(f.col("v").first().alias("r")),
            ordered_equal,
        ),
        Check(
            "fl_last",
            lambda f, t: t.sort("id").select(f.col("v").last().alias("r")),
            ordered_equal,
        ),
        Check(
            "fl_is_unique",
            lambda f, t: t.sort("id").select(f.col("v").is_unique().alias("r")),
            ordered_equal,
        ),
    ],
)
