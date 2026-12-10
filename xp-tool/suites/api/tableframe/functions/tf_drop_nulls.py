#
# Copyright 2026 Tabsdata Inc.
#
"""TableFrame.drop_nulls — across all columns and restricted to a subset."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"a": [1, None, 3], "b": [4, 5, None]})
CASE = TFCase(
    inputs={"dn_in": _INPUT},
    checks=[
        Check("dn_all", lambda f, t: t.drop_nulls(), unordered_equal),
        Check("dn_subset", lambda f, t: t.drop_nulls(subset="a"), unordered_equal),
    ],
)
