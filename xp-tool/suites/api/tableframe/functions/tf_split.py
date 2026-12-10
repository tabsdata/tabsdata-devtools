#
# Copyright 2026 Tabsdata Inc.
#
"""TableFrame.select — multi-output: one input projected into two result tables."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"a": [3, 1, 2], "b": ["x", "y", "z"]})
CASE = TFCase(
    inputs={"split_in": _INPUT},
    checks=[
        Check("split_a", lambda f, t: t.select("a"), unordered_equal),
        Check("split_b", lambda f, t: t.select("b"), unordered_equal),
    ],
)
