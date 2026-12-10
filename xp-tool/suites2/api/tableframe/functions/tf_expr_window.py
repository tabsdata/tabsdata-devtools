#
# Copyright 2026 Tabsdata Inc.
#
"""Expr window functions — ``over shift cum_sum forward_fill sort_by``.

The order-dependent ones take their order from ``order_by`` in ``over`` or from a
``sort`` on a unique key inside the op, so the result does not depend on the order
the rows arrive in.
"""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame(
    {
        "id": [1, 2, 3, 4, 5, 6],
        "g": ["x", "y", "x", "x", "y", "z"],
        "v": [20, 5, None, 30, 50, 50],
    }
)
CASE = TFCase(
    inputs={"wn_in": _INPUT},
    checks=[
        Check(
            "wn_sum_over",
            lambda f, t: t.with_columns(f.col("v").sum().over("g").alias("r")),
            unordered_equal,
        ),
        Check(
            "wn_len_over",
            lambda f, t: t.with_columns(f.len().over("g").alias("r")),
            unordered_equal,
        ),
        Check(
            "wn_over_expr",
            lambda f, t: t.with_columns(
                f.col("v").max().over(f.col("g") == "x").alias("r")
            ),
            unordered_equal,
        ),
        Check(
            "wn_shift_over",
            lambda f, t: t.with_columns(
                f.col("id").shift(1).over("g", order_by="id").alias("r")
            ),
            unordered_equal,
        ),
        Check(
            "wn_shift_over_desc",
            lambda f, t: t.with_columns(
                f.col("id")
                .shift(1)
                .over("g", order_by="id", descending=True)
                .alias("r")
            ),
            unordered_equal,
        ),
        Check(
            "wn_cum_sum_over",
            lambda f, t: t.with_columns(
                f.col("id").cum_sum().over("g", order_by="id").alias("r")
            ),
            unordered_equal,
        ),
        Check(
            "wn_ffill_over",
            lambda f, t: t.with_columns(
                f.col("v").forward_fill().over("g", order_by="id").alias("r")
            ),
            unordered_equal,
        ),
        Check(
            "wn_row_number",
            lambda f, t: t.with_columns(
                f.int_range(f.len()).over("g", order_by="id").alias("r")
            ),
            unordered_equal,
        ),
        Check(
            "wn_select_over",
            lambda f, t: t.select("id", f.col("v").sum().over("g").alias("r")),
            unordered_equal,
        ),
        Check(
            "wn_shift",
            lambda f, t: t.sort("id").with_columns(f.col("v").shift(1).alias("r")),
            unordered_equal,
        ),
        Check(
            "wn_shift_fill",
            lambda f, t: t.sort("id").with_columns(
                f.col("v").shift(-1, fill_value=0).alias("r")
            ),
            unordered_equal,
        ),
        Check(
            "wn_cum_sum",
            lambda f, t: t.sort("id").with_columns(f.col("id").cum_sum().alias("r")),
            unordered_equal,
        ),
        Check(
            "wn_cum_sum_reverse",
            lambda f, t: t.sort("id").with_columns(
                f.col("id").cum_sum(reverse=True).alias("r")
            ),
            unordered_equal,
        ),
        Check(
            "wn_forward_fill",
            lambda f, t: t.sort("id").with_columns(
                f.col("v").forward_fill().alias("r")
            ),
            unordered_equal,
        ),
        Check(
            "wn_sort_by_agg",
            lambda f, t: t.group_by("g").agg(
                f.col("id")
                .sort_by("v", "id", descending=True, nulls_last=True)
                .first()
                .alias("r")
            ),
            unordered_equal,
        ),
    ],
)
