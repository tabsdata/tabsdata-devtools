#
# Copyright 2026 Tabsdata Inc.
#
"""TableFrame.clear — an empty same-schema frame and an n-row null frame."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"a": [1, 2, 3], "b": [4, 5, 6]})
CASE = TFCase(
    inputs={"cl_in": _INPUT},
    checks=[
        Check("cl_zero", lambda f, t: t.clear(), unordered_equal),
        Check("cl_n", lambda f, t: t.clear(2), unordered_equal),
    ],
)
