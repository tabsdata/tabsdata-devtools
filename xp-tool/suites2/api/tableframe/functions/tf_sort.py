#
# Copyright 2026 Tabsdata Inc.
#
"""TableFrame.sort — ascending, descending, nulls_last, and multi-column.

Order-sensitive, so every check verifies with ordered_equal; the sort keys are
unique so no tie makes the result ambiguous."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, ordered_equal

_INPUT = pl.DataFrame({"k": [3, 1, 2, 4], "n": [10, None, 30, 20]})
CASE = TFCase(
    inputs={"so_in": _INPUT},
    checks=[
        Check("so_asc", lambda f, t: t.sort("k"), ordered_equal),
        Check("so_desc", lambda f, t: t.sort("k", descending=True), ordered_equal),
        Check(
            "so_nulls_last", lambda f, t: t.sort("n", nulls_last=True), ordered_equal
        ),
        Check("so_multi", lambda f, t: t.sort(["k", "n"]), ordered_equal),
    ],
)
