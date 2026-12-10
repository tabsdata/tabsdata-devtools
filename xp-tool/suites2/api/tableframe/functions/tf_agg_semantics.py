#
# Copyright 2026 Tabsdata Inc.
#
"""Every aggregation, by group and over the frame, its result written out: a
table per aggregation function, over values with nulls -- one group all null --
so how each treats a null is pinned, not re-derived from polars.

A null is skipped by ``sum`` (all null: 0), ``mean``, ``median``, ``min`` and
``max`` (all null: null) and ``count``; counted by ``len``; a value of its own to
``n_unique``. Counts are cast to Int64: their own type is the row index's,
UInt32 or UInt64 depending on the polars build.

Rows::

    id  g  v
    1   a  1
    2   a  null
    3   a  3
    4   b  null
    5   b  null
    6   c  5
"""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, frame

_T = pl.DataFrame(
    {
        "id": [1, 2, 3, 4, 5, 6],
        "g": ["a", "a", "a", "b", "b", "c"],
        "v": [1, None, 3, None, None, 5],
    }
)


def _by_g(values, dtype=pl.Int64):
    return frame({"g": ["a", "b", "c"], "r": values}, schema={"g": pl.String, "r": dtype})


def _whole(value, dtype=pl.Int64):
    return frame({"r": [value]}, schema={"r": dtype})


def _agg(t, expr):
    return t.group_by("g").agg(expr.alias("r"))


def _all(t, expr):
    return t.select(expr.alias("r"))


CASE = TFCase(
    inputs={"ags_in": _T},
    checks=[
        Check("ags_sum", lambda f, t: _agg(t, f.col("v").sum()), expected=_by_g([4, 0, 5])),
        Check(
            "ags_mean",
            lambda f, t: _agg(t, f.col("v").mean()),
            expected=_by_g([2.0, None, 5.0], pl.Float64),
        ),
        Check(
            "ags_median",
            lambda f, t: _agg(t, f.col("v").median()),
            expected=_by_g([2.0, None, 5.0], pl.Float64),
        ),
        Check("ags_min", lambda f, t: _agg(t, f.col("v").min()), expected=_by_g([1, None, 5])),
        Check("ags_max", lambda f, t: _agg(t, f.col("v").max()), expected=_by_g([3, None, 5])),
        Check(
            "ags_count",
            lambda f, t: _agg(t, f.col("v").count().cast(pl.Int64)),
            expected=_by_g([2, 0, 1]),
        ),
        Check(
            "ags_len",
            lambda f, t: _agg(t, f.len().cast(pl.Int64)),
            expected=_by_g([3, 2, 1]),
        ),
        Check(
            "ags_n_unique",
            lambda f, t: _agg(t, f.col("v").n_unique().cast(pl.Int64)),
            expected=_by_g([3, 1, 1]),
        ),
        Check(
            "ags_first",
            lambda f, t: _agg(t, f.col("v").sort_by("id").first()),
            expected=_by_g([1, None, 5]),
        ),
        Check(
            "ags_last",
            lambda f, t: _agg(t, f.col("v").sort_by("id").last()),
            expected=_by_g([3, None, 5]),
        ),
        Check("agf_sum", lambda f, t: _all(t, f.col("v").sum()), expected=_whole(9)),
        Check(
            "agf_mean",
            lambda f, t: _all(t, f.col("v").mean()),
            expected=_whole(3.0, pl.Float64),
        ),
        Check(
            "agf_median",
            lambda f, t: _all(t, f.col("v").median()),
            expected=_whole(3.0, pl.Float64),
        ),
        Check("agf_min", lambda f, t: _all(t, f.col("v").min()), expected=_whole(1)),
        Check("agf_max", lambda f, t: _all(t, f.col("v").max()), expected=_whole(5)),
        Check(
            "agf_count",
            lambda f, t: _all(t, f.col("v").count().cast(pl.Int64)),
            expected=_whole(3),
        ),
        Check(
            "agf_len",
            lambda f, t: _all(t, f.len().cast(pl.Int64)),
            expected=_whole(6),
        ),
        Check(
            "agf_n_unique",
            lambda f, t: _all(t, f.col("v").n_unique().cast(pl.Int64)),
            expected=_whole(4),
        ),
    ],
)
