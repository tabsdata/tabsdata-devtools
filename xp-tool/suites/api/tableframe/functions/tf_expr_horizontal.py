#
# Copyright 2026 Tabsdata Inc.
#
"""Expr row-wise functions — ``coalesce struct concat_list any_horizontal all_horizontal len int_range``.

``struct`` of a wildcard is compared with the polars struct of every column: it
matches only while the wildcard leaves out the ``$td.*`` system columns.
"""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame(
    {"a": [1, None, 3, 4], "b": [10, 20, None, 40], "c": [7, 8, 9, 10]}
)
CASE = TFCase(
    inputs={"hz_in": _INPUT},
    checks=[
        Check(
            "hz_coalesce",
            lambda f, t: t.select("c", f.coalesce("a", "b").alias("r")),
            unordered_equal,
        ),
        Check(
            "hz_coalesce_lit",
            lambda f, t: t.select("c", f.coalesce(f.col("a") * 2, f.lit(0)).alias("r")),
            unordered_equal,
        ),
        Check(
            "hz_struct",
            lambda f, t: t.select("c", f.struct("a", "b").alias("r")),
            unordered_equal,
        ),
        Check(
            "hz_struct_named",
            lambda f, t: t.select(
                "c", f.struct(double=f.col("c") * 2, first="a").alias("r")
            ),
            unordered_equal,
        ),
        Check(
            "hz_struct_star",
            lambda f, t: t.select("c", f.struct("*").alias("r")),
            unordered_equal,
        ),
        Check(
            "hz_struct_all",
            lambda f, t: t.select("c", f.struct(f.all()).alias("r")),
            unordered_equal,
        ),
        Check(
            "hz_concat_list",
            lambda f, t: t.select("c", f.concat_list("a", "b").alias("r")),
            unordered_equal,
        ),
        Check(
            "hz_any",
            lambda f, t: t.select(
                "c",
                f.any_horizontal(f.col("a").is_null(), f.col("b").is_null()).alias("r"),
            ),
            unordered_equal,
        ),
        Check(
            "hz_any_star",
            lambda f, t: t.select(
                "c", f.any_horizontal(f.col("*").is_null()).alias("r")
            ),
            unordered_equal,
        ),
        Check(
            "hz_all",
            lambda f, t: t.select(
                "c", f.all_horizontal(f.col("a") > 0, f.col("b") > 15).alias("r")
            ),
            unordered_equal,
        ),
        Check("hz_len", lambda f, t: t.select(f.len().alias("r")), unordered_equal),
        Check(
            "hz_len_agg",
            lambda f, t: t.group_by(f.col("a").is_null().alias("missing")).agg(
                f.len().alias("r")
            ),
            unordered_equal,
        ),
        Check(
            "hz_int_range",
            lambda f, t: t.sort("c").select("c", f.int_range(f.len()).alias("r")),
            unordered_equal,
        ),
    ],
)
