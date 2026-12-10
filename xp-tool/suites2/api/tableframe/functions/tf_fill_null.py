#
# Copyright 2026 Tabsdata Inc.
#
"""TableFrame.fill_null — literal value, min/max strategies, and forward/backward
(sorted first so the directional fills are deterministic)."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, ordered_equal, unordered_equal

_INPUT = pl.DataFrame({"id": [1, 2, 3, 4], "v": [10, None, None, 40]})
CASE = TFCase(
    inputs={"fn_in": _INPUT},
    checks=[
        Check("fn_value", lambda f, t: t.fill_null(0), unordered_equal),
        Check("fn_min", lambda f, t: t.fill_null(strategy="min"), unordered_equal),
        Check("fn_max", lambda f, t: t.fill_null(strategy="max"), unordered_equal),
        Check(
            "fn_forward",
            lambda f, t: t.sort("id").fill_null(strategy="forward"),
            ordered_equal,
        ),
        Check(
            "fn_backward",
            lambda f, t: t.sort("id").fill_null(strategy="backward"),
            ordered_equal,
        ),
    ],
)
