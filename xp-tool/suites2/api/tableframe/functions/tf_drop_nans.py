#
# Copyright 2026 Tabsdata Inc.
#
"""TableFrame.drop_nans — across all columns and restricted to a subset."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"a": [1.0, float("nan"), 3.0], "b": [4.0, 5.0, float("nan")]})
CASE = TFCase(
    inputs={"dnan_in": _INPUT},
    checks=[
        Check("dnan_all", lambda f, t: t.drop_nans(), unordered_equal),
        Check("dnan_subset", lambda f, t: t.drop_nans(subset="a"), unordered_equal),
    ],
)
