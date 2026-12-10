#
# Copyright 2026 Tabsdata Inc.
#
"""TableFrame.fill_nan — replacing NaN entries with a literal value."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"a": [1.0, float("nan"), 3.0]})
CASE = TFCase(
    inputs={"fnan_in": _INPUT},
    checks=[
        Check("fnan_zero", lambda f, t: t.fill_nan(0.0), unordered_equal),
        Check("fnan_neg", lambda f, t: t.fill_nan(-1.0), unordered_equal),
    ],
)
