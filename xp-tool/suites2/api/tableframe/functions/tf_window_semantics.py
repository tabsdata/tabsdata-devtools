#
# Copyright 2026 Tabsdata Inc.
#
"""Window expressions with their results written out -- not polars re-run, so a
polars upgrade that moves them fails here.

``over`` with one partition key and with two, ordered and not, under each
mapping strategy (``group_to_rows``, ``join``, ``explode``); ``rank``, ``diff``,
``shift`` (by a literal and by an expression), ``cum_sum`` and ``forward_fill``
inside a window. A rank is cast to Int64: its own type is the row index's,
UInt32 or UInt64 depending on the polars build (tabsdata 2.6 runs 64-bit
indexes), and the semantics under test are the ranks.

Rows (``v`` null once, tied twice)::

    id  g  h  v
    1   a  x  10
    2   a  y  null
    3   a  x  30
    4   b  x  5
    5   b  x  5
    6   c  y  7
    7   c  y  1
"""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, frame, ordered_equal

_T = pl.DataFrame(
    {
        "id": [1, 2, 3, 4, 5, 6, 7],
        "g": ["a", "a", "a", "b", "b", "c", "c"],
        "h": ["x", "y", "x", "x", "x", "y", "y"],
        "v": [10, None, 30, 5, 5, 7, 1],
    }
)
_ID = [1, 2, 3, 4, 5, 6, 7]


def _r(values, dtype=pl.Int64):
    """The input with `r` beside it, in id order."""
    return frame(
        {"id": _ID, "r": values},
        schema={"id": pl.Int64, "r": dtype},
    )


def _by_id(f, t, expr):
    return t.select("id", expr.alias("r"))


CASE = TFCase(
    inputs={"ws_in": _T},
    checks=[
        # A null is no rank; ties share it (dense: no gap after them).
        Check(
            "ws_rank_dense_over",
            lambda f, t: _by_id(f, t, f.col("v").rank("dense").over("g").cast(pl.Int64)),
            expected=_r([1, None, 2, 1, 1, 2, 1]),
        ),
        Check(
            "ws_rank_min_over_desc",
            lambda f, t: _by_id(
                f, t, f.col("v").rank("min", descending=True).over("g").cast(pl.Int64)
            ),
            expected=_r([2, None, 1, 1, 1, 1, 2]),
        ),
        Check(
            "ws_rank_average_over",
            lambda f, t: _by_id(f, t, f.col("v").rank("average").over("g")),
            expected=_r([1.0, None, 2.0, 1.5, 1.5, 2.0, 1.0], pl.Float64),
        ),
        # diff in id order within g: the first row of a group has none, and a
        # null on either side makes none.
        Check(
            "ws_diff_over",
            lambda f, t: _by_id(f, t, f.col("v").diff().over("g", order_by="id")),
            expected=_r([None, None, None, None, 0, None, -6]),
        ),
        Check(
            "ws_shift_lit_over",
            lambda f, t: _by_id(f, t, f.col("id").shift(1).over("g", order_by="id")),
            expected=_r([None, 1, 2, None, 4, None, 6]),
        ),
        Check(
            "ws_shift_expr_over",
            lambda f, t: _by_id(
                f, t, f.col("id").shift(f.lit(2)).over("g", order_by="id")
            ),
            expected=_r([None, None, 1, None, None, None, None]),
        ),
        Check(
            "ws_shift_fill_over_desc",
            lambda f, t: _by_id(
                f,
                t,
                f.col("id")
                .shift(1, fill_value=0)
                .over("g", order_by="id", descending=True),
            ),
            expected=_r([2, 3, 0, 5, 0, 7, 0]),
        ),
        # Two keys: (a,x) is ids 1 and 3, (b,x) 4 and 5, the rest alone.
        Check(
            "ws_cum_sum_two_keys",
            lambda f, t: _by_id(f, t, f.col("id").cum_sum().over(["g", "h"], order_by="id")),
            expected=_r([1, 2, 4, 4, 9, 6, 13]),
        ),
        Check(
            "ws_ffill_over",
            lambda f, t: _by_id(f, t, f.col("v").forward_fill().over("g", order_by="id")),
            expected=_r([10, 10, 30, 5, 5, 7, 1]),
        ),
        # A group aggregate on every row of its group (group_to_rows).
        Check(
            "ws_sum_over",
            lambda f, t: _by_id(f, t, f.col("v").sum().over("g")),
            expected=_r([40, 40, 40, 10, 10, 8, 8]),
        ),
        Check(
            "ws_mean_over_expr_key",
            lambda f, t: _by_id(f, t, f.col("v").mean().over(f.col("id") > 3)),
            expected=_r([20.0, 20.0, 20.0, 4.5, 4.5, 4.5, 4.5], pl.Float64),
        ),
        # join: every row gets its group's values as a list, in their order.
        Check(
            "ws_over_join",
            lambda f, t: _by_id(f, t, f.col("v").over("g", mapping_strategy="join")),
            expected=_r(
                [[10, None, 30]] * 3 + [[5, 5]] * 2 + [[7, 1]] * 2,
                pl.List(pl.Int64),
            ),
        ),
        # explode: the groups' rows one after another, each group sorted by v
        # (a null first, a tie by id). Sorted on g, stably, so only the order within a group
        # is compared.
        Check(
            "ws_over_explode",
            lambda f, t: t.select(
                f.col("g").over("g", mapping_strategy="explode"),
                f.col("id")
                .sort_by("v", "id")
                .over("g", mapping_strategy="explode")
                .alias("r"),
            ).sort("g", maintain_order=True),
            ordered_equal,
            expected=frame({"g": ["a", "a", "a", "b", "b", "c", "c"], "r": [2, 1, 3, 4, 5, 7, 6]}),
        ),
        # The first id per group by v then id, highest first, nulls last.
        Check(
            "ws_sort_by_first",
            lambda f, t: t.group_by("g").agg(
                f.col("id")
                .sort_by("v", "id", descending=True, nulls_last=True)
                .first()
                .alias("r")
            ),
            expected=frame({"g": ["a", "b", "c"], "r": [3, 5, 6]}),
        ),
    ],
)
