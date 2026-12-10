#
# Copyright 2026 Tabsdata Inc.
#
"""functions.concat — vertical / diagonal stacking, plus the tabsdata-specific
None/empty contract that polars cannot express:

    concat(None)        -> None
    concat([tf, None])  -> concat([tf])   (None elements are skipped)
    concat([])          -> None

Those three use an ``expected`` override (polars would raise on None / []). They
are the contract a function with nothing new stands on: ``concat`` of an ``@NEW``
input with no version is None, and returning None keeps the table's data."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_LEFT = pl.DataFrame({"x": [1, 2], "y": ["a", "b"]})
_RIGHT = pl.DataFrame({"x": [3, 4], "y": ["c", "d"]})
CASE = TFCase(
    inputs={"cc_left": _LEFT, "cc_right": _RIGHT},
    checks=[
        Check(
            "cc_vertical",
            lambda f, l, r: f.concat([l, r], how="vertical"),
            unordered_equal,
        ),
        Check(
            "cc_diagonal",
            lambda f, l, r: f.concat([l, r], how="diagonal"),
            unordered_equal,
        ),
        # concat(None) -> None
        Check(
            "cc_none",
            lambda f, l, r: f.concat(None),
            unordered_equal,
            expected=lambda l, r: None,
        ),
        # concat([tf, None]) -> concat([tf]): None elements are dropped
        Check(
            "cc_skip_none",
            lambda f, l, r: f.concat([l, None]),
            unordered_equal,
            expected=lambda l, r: pl.concat([l]),
        ),
        # concat([]) -> None
        Check(
            "cc_empty",
            lambda f, l, r: f.concat([]),
            unordered_equal,
            expected=lambda l, r: None,
        ),
    ],
)
