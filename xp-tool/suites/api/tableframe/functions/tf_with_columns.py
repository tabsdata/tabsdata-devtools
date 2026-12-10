#
# Copyright 2026 Tabsdata Inc.
#
"""TableFrame.with_columns — add a column, replace one, named_exprs, and several
at once."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({"a": [3, 1, 2], "b": [10, 20, 30]})
CASE = TFCase(
    inputs={"wc_in": _INPUT},
    checks=[
        Check(
            "wc_add",
            lambda f, t: t.with_columns((f.col("a") + 1).alias("c")),
            unordered_equal,
        ),
        Check(
            "wc_replace",
            lambda f, t: t.with_columns((f.col("a") * 0).alias("a")),
            unordered_equal,
        ),
        Check(
            "wc_named",
            lambda f, t: t.with_columns(c=f.col("a") + f.col("b")),
            unordered_equal,
        ),
        Check(
            "wc_multi",
            lambda f, t: t.with_columns(
                (f.col("a") + 1).alias("x"), (f.col("b") - 1).alias("y")
            ),
            unordered_equal,
        ),
    ],
)
