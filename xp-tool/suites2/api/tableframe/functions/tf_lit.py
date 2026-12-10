#
# Copyright 2026 Tabsdata Inc.
#
"""functions.lit — literal scalars with default dtype, explicit dtype, string, and float."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"a": [1, 2, 3]})
CASE = TFCase(
    inputs={"lt_in": _INPUT},
    checks=[
        Check(
            "lt_int", lambda f, t: t.with_columns(f.lit(7).alias("c")), unordered_equal
        ),
        Check(
            "lt_dtype",
            lambda f, t: t.select(f.lit(7, pl.Int16).alias("r")),
            unordered_equal,
        ),
        Check(
            "lt_str",
            lambda f, t: t.with_columns(f.lit("z").alias("c")),
            unordered_equal,
        ),
        Check(
            "lt_float", lambda f, t: t.select(f.lit(1.5).alias("r")), unordered_equal
        ),
    ],
)
