#
# Copyright 2026 Tabsdata Inc.
#
"""Expr str extraction — ``extract`` (regex group), ``contains_any`` (multi-pattern), ``replace_many`` (mapping)."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"s": ["id=12", "id=34", "id=56"]})
CASE = TFCase(
    inputs={"sx_in": _INPUT},
    checks=[
        Check(
            "sx_extract",
            lambda f, t: t.select(f.col("s").str.extract(r"id=(\d+)", 1).alias("r")),
            unordered_equal,
        ),
        Check(
            "sx_contains_any",
            lambda f, t: t.select(f.col("s").str.contains_any(["12", "34"]).alias("r")),
            unordered_equal,
        ),
        Check(
            "sx_replace_many",
            lambda f, t: t.select(f.col("s").str.replace_many({"id": "ID"}).alias("r")),
            unordered_equal,
        ),
    ],
)
