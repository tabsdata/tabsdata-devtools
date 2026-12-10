#
# Copyright 2026 Tabsdata Inc.
#
"""TableFrame.unique — subset duplicate removal.

The no-subset forms (``unique()`` and ``unique(keep="none")``) diverge from polars
(they dedup over the hidden $TD.* system columns, so nothing is removed); they are
cataloged in the ``failing`` sub-suite and should be reintroduced here as passing
tests once fixed in tabsdatak."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"a": [1, 1, 2, 3], "b": [10, 10, 20, 30]})
CASE = TFCase(
    inputs={"un_in": _INPUT},
    checks=[
        Check("un_subset", lambda f, t: t.unique(subset="a"), unordered_equal),
    ],
)
