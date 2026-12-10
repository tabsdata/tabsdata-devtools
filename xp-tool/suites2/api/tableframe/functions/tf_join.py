#
# Copyright 2026 Tabsdata Inc.
#
"""TableFrame.join — inner / left / right / full / outer / semi / anti / cross
strategies, the ``left_on`` / ``right_on`` key form, and ``suffix`` for an
overlapping column (two input tables)."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_LEFT = pl.DataFrame({"id": [3, 1, 2, 9], "name": ["c", "a", "b", "z"]})
_RIGHT = pl.DataFrame({"id": [1, 2, 3], "country": ["US", "ES", "JP"]})
CASE = TFCase(
    inputs={"join_left_in": _LEFT, "join_right_in": _RIGHT},
    checks=[
        Check(
            "join_inner",
            lambda f, l, r: l.join(r, on="id", how="inner"),
            unordered_equal,
        ),
        Check(
            "join_left", lambda f, l, r: l.join(r, on="id", how="left"), unordered_equal
        ),
        Check(
            "join_right",
            lambda f, l, r: l.join(r, on="id", how="right"),
            unordered_equal,
        ),
        Check(
            "join_full", lambda f, l, r: l.join(r, on="id", how="full"), unordered_equal
        ),
        Check(
            "join_semi", lambda f, l, r: l.join(r, on="id", how="semi"), unordered_equal
        ),
        Check(
            "join_anti", lambda f, l, r: l.join(r, on="id", how="anti"), unordered_equal
        ),
        Check("join_cross", lambda f, l, r: l.join(r, how="cross"), unordered_equal),
        Check(
            "join_on_keys",
            lambda f, l, r: l.join(
                r.rename({"id": "rid"}), left_on="id", right_on="rid"
            ),
            unordered_equal,
        ),
        Check(
            "join_suffix",
            lambda f, l, r: l.join(r.rename({"country": "name"}), on="id", suffix="_r"),
            unordered_equal,
        ),
    ],
)
