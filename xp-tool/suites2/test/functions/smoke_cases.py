#
# Copyright 2026 Tabsdata Inc.
#
"""The smoke lane's checks: the published rows come back as they were sent, and
one filter and one aggregation over them give the results written here."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, frame

_T = pl.DataFrame({"a": [1, 2, 3], "b": [4.5, 5.5, 6.5]})

CASE = TFCase(
    inputs={"smoke_in": _T},
    checks=[
        Check(
            "smoke_rows",
            lambda f, t: t,
            expected=frame({"a": [1, 2, 3], "b": [4.5, 5.5, 6.5]}),
        ),
        Check(
            "smoke_filter",
            lambda f, t: t.filter(f.col("a") > 1),
            expected=frame({"a": [2, 3], "b": [5.5, 6.5]}),
        ),
        Check(
            "smoke_sum",
            lambda f, t: t.select(f.col("a").sum().alias("a_sum")),
            expected=frame({"a_sum": [6]}),
        ),
    ],
)
