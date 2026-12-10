#
# Copyright 2026 Tabsdata Inc.
#
"""TableFrame.join — multi-way chains (triple, quadruple) and joining against an
aggregated table (group_by(...).agg then join). Four input tables."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_A = pl.DataFrame({"id": [1, 2, 3], "av": [10, 20, 30]})
_B = pl.DataFrame({"id": [1, 2, 3], "bv": [100, 200, 300]})
_C = pl.DataFrame({"id": [1, 2, 3], "cv": [1000, 2000, 3000]})
_E = pl.DataFrame({"id": [1, 1, 2, 2, 3], "amt": [5, 7, 10, 12, 15]})
CASE = TFCase(
    inputs={"jm_a": _A, "jm_b": _B, "jm_c": _C, "jm_e": _E},
    checks=[
        Check(
            "jm_triple",
            lambda f, a, b, c, e: a.join(b, on="id").join(c, on="id"),
            unordered_equal,
        ),
        Check(
            "jm_quad",
            lambda f, a, b, c, e: (
                a.join(b, on="id")
                .join(c, on="id")
                .join(e.group_by("id").agg(f.col("amt").sum().alias("amt")), on="id")
            ),
            unordered_equal,
        ),
        Check(
            "jm_agg",
            lambda f, a, b, c, e: a.join(
                e.group_by("id").agg(f.col("amt").sum().alias("total")), on="id"
            ),
            unordered_equal,
        ),
    ],
)
