#
# Copyright 2026 Tabsdata Inc.
#
"""TableFrame.cast — int->float, float->int (truncating), and numeric->string,
each via a {column: dtype} mapping."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"a": [1, 2, 3], "b": [4.5, 5.5, 6.5]})
CASE = TFCase(
    inputs={"ct_in": _INPUT},
    checks=[
        Check(
            "ct_int_to_float", lambda f, t: t.cast({"a": pl.Float64}), unordered_equal
        ),
        Check("ct_float_to_int", lambda f, t: t.cast({"b": pl.Int64}), unordered_equal),
        Check("ct_to_str", lambda f, t: t.cast({"a": pl.String}), unordered_equal),
    ],
)
