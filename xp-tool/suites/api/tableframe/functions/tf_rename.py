#
# Copyright 2026 Tabsdata Inc.
#
"""TableFrame.rename — a single-key mapping and a multi-key mapping.

The callable form (``rename(<callable>)``) diverges from polars (it renames the
hidden $TD.* system columns too); it is cataloged in the ``failing`` sub-suite and
should be reintroduced here as a passing test once fixed in tabsdatak."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"a": [1, 2, 3], "b": [4, 5, 6]})
CASE = TFCase(
    inputs={"rn_in": _INPUT},
    checks=[
        Check("rn_map", lambda f, t: t.rename({"a": "x"}), unordered_equal),
        Check("rn_multi", lambda f, t: t.rename({"a": "x", "b": "y"}), unordered_equal),
    ],
)
