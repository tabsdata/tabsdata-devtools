#
# Copyright 2026 Tabsdata Inc.
#
"""TableFrame.drop — one column, several columns, and a list of columns."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"a": [1, 2, 3], "b": [4, 5, 6], "c": [7, 8, 9]})
CASE = TFCase(
    inputs={"dr_in": _INPUT},
    checks=[
        Check("dr_one", lambda f, t: t.drop("a"), unordered_equal),
        Check("dr_multi", lambda f, t: t.drop("a", "b"), unordered_equal),
        Check("dr_list", lambda f, t: t.drop(["b", "c"]), unordered_equal),
    ],
)
