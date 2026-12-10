#
# Copyright 2026 Tabsdata Inc.
#
"""TableFrame.__getitem__ — row slicing (``t[a:b]``).

The TableFrame is lazy, so only slicing is supported (column subscription like
``t[["a"]]`` raises); slices are order-sensitive, so each sorts on a unique key
first and verifies with ordered_equal."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, ordered_equal

_INPUT = pl.DataFrame({"id": [3, 1, 2, 4, 5], "v": [30, 10, 20, 40, 50]})
CASE = TFCase(
    inputs={"gi_in": _INPUT},
    checks=[
        Check("gi_head2", lambda f, t: t.sort("id")[:2], ordered_equal),
        Check("gi_mid", lambda f, t: t.sort("id")[1:3], ordered_equal),
    ],
)
