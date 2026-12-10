#
# Copyright 2026 Tabsdata Inc.
#
"""TableFrame.group_by(...) reduction shortcuts that are SAFE on a TableFrame:
count / len.

The value-reducing shortcuts (sum / min / max / mean / median / n_unique) are NOT
tested here: the shortcut reduces EVERY column of the frame, including the hidden
``$TD.*`` system columns. Through the storage round-trip one of those is a
``list[binary]`` column (plus a string one), which those reductions cannot handle
— the transformer builds a valid lazy plan that then raises at WRITE time
(``min operation not supported for dtype list[binary]``, etc.), stalling the
transaction. (This does not show up offline: ``from_polars`` builds different,
reducible system columns than storage does.) Column reductions must go through
``agg(col(...).<reduction>())`` — see tf_group_by_agg — which touches only the
named column. ``count()`` / ``len()`` are safe because they count rows rather than
reducing column values."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"k": ["x", "x", "y", "y", "z"], "v": [1, 2, 3, 4, 5]})
CASE = TFCase(
    inputs={"gbr_in": _INPUT},
    checks=[
        Check("gbr_len", lambda f, t: t.group_by("k").len(), unordered_equal),
    ],
)
