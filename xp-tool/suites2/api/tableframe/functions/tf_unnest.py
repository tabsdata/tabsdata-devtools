#
# Copyright 2026 Tabsdata Inc.
#
"""TableFrame.unnest — expand one struct column, and several struct columns at
once, into their fields."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame(
    {
        "s": [{"x": 1, "y": 2}, {"x": 3, "y": 4}, {"x": 5, "y": 6}],
        "t": [{"m": 7}, {"m": 8}, {"m": 9}],
    }
)
CASE = TFCase(
    inputs={"uns_in": _INPUT},
    checks=[
        Check("uns_one", lambda f, t: t.unnest("s"), unordered_equal),
        Check("uns_two", lambda f, t: t.unnest("s", "t"), unordered_equal),
    ],
)
