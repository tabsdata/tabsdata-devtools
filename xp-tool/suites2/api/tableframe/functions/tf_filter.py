#
# Copyright 2026 Tabsdata Inc.
#
"""TableFrame.filter — single predicate, an AND of predicates, an is_in
predicate, and an equality **constraints** keyword."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"a": [1, 2, 3, 4, 5], "g": ["x", "x", "y", "y", "z"]})
CASE = TFCase(
    inputs={"flt_in": _INPUT},
    checks=[
        Check("flt_gt", lambda f, t: t.filter(f.col("a") > 2), unordered_equal),
        Check(
            "flt_and",
            lambda f, t: t.filter((f.col("a") > 1) & (f.col("a") < 5)),
            unordered_equal,
        ),
        Check(
            "flt_isin",
            lambda f, t: t.filter(f.col("g").is_in(["x", "y"])),
            unordered_equal,
        ),
        Check("flt_constraint", lambda f, t: t.filter(g="x"), unordered_equal),
    ],
)
