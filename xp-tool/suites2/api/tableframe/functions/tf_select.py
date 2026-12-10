#
# Copyright 2026 Tabsdata Inc.
#
"""TableFrame.select — by name, by expression with alias, and by several names."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"a": [3, 1, 2], "b": ["x", "y", "z"]})
CASE = TFCase(
    inputs={"select_in": _INPUT},
    checks=[
        Check("select_name", lambda f, t: t.select("a"), unordered_equal),
        Check(
            "select_alias",
            lambda f, t: t.select((f.col("a") * 2).alias("a2")),
            unordered_equal,
        ),
        Check("select_multi", lambda f, t: t.select("a", "b"), unordered_equal),
    ],
)
