#
# Copyright 2026 Tabsdata Inc.
#
"""Expr wildcards — ``col("*")``, a regex and a datatype in ``col()``, ``all()``: never the internal columns.

A wildcard matches the user and ``@td.*`` meta columns, never the ``$td.*``
internal columns. The frames a transformer works on carry internal columns that
the polars re-run does not have, so each check fails if a wildcard reaches one:
the result would hold an extra column, or the operation would fail on its type.
"""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame(
    {"a": [1, 2, 3, 4], "b": [10, None, 30, 40], "s": ["x", "y", None, "w"]}
)
CASE = TFCase(
    inputs={"wl_in": _INPUT},
    checks=[
        Check("wl_star", lambda f, t: t.select(f.col("*")), unordered_equal),
        Check("wl_all", lambda f, t: t.select(f.all()), unordered_equal),
        Check("wl_regex", lambda f, t: t.select(f.col("^.*$")), unordered_equal),
        Check(
            "wl_regex_op", lambda f, t: t.select(f.col("^(a|b)$") * 2), unordered_equal
        ),
        Check(
            "wl_dtype_op", lambda f, t: t.select(f.col(pl.Int64) + 1), unordered_equal
        ),
        Check(
            "wl_string_dtype",
            lambda f, t: t.select(f.col(pl.String).str.to_uppercase()),
            unordered_equal,
        ),
        Check(
            "wl_cast_all",
            lambda f, t: t.with_columns(f.col("*").cast(pl.String)),
            unordered_equal,
        ),
        Check("wl_nulls", lambda f, t: t.select(f.col("*").is_null()), unordered_equal),
        Check(
            "wl_named_and_regex",
            lambda f, t: t.select(f.col("s"), f.col("^(a|b)$") + 1),
            unordered_equal,
        ),
    ],
)
