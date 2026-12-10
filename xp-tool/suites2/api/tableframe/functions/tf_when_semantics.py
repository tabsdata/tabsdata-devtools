#
# Copyright 2026 Tabsdata Inc.
#
"""Conditional expressions with their results written out -- not polars re-run.

What ``when``/``then``/``otherwise`` mean where it is easy to guess wrong: a
null predicate takes the ``otherwise`` branch, no ``otherwise`` is a null, the
first matching branch wins, the branches' types are promoted to one, several
predicates are and-ed, keyword constraints are equalities; and a conditional
nested in a branch, inside an aggregation, against a window, in ``coalesce`` and
in a filter.

Rows::

    id  g  a     b     s
    1   a  0     1.5   x
    2   a  2     2.5   null
    3   b  null  3.5   z
    4   b  5     null  w
    5   b  1     0.5   null
"""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, frame

_T = pl.DataFrame(
    {
        "id": [1, 2, 3, 4, 5],
        "g": ["a", "a", "b", "b", "b"],
        "a": [0, 2, None, 5, 1],
        "b": [1.5, 2.5, 3.5, None, 0.5],
        "s": ["x", None, "z", "w", None],
    }
)
_ID = [1, 2, 3, 4, 5]


def _r(values, dtype):
    return frame({"id": _ID, "r": values}, schema={"id": pl.Int64, "r": dtype})


def _by_id(t, expr):
    return t.select("id", expr.alias("r"))


CASE = TFCase(
    inputs={"cs_in": _T},
    checks=[
        Check(
            "cs_null_predicate",
            lambda f, t: _by_id(
                t, f.when(f.col("a") > 1).then(f.lit("big")).otherwise(f.lit("small"))
            ),
            expected=_r(["small", "big", "small", "big", "small"], pl.String),
        ),
        Check(
            "cs_no_otherwise",
            lambda f, t: _by_id(t, f.when(f.col("a") > 1).then(f.col("a"))),
            expected=_r([None, 2, None, 5, None], pl.Int64),
        ),
        Check(
            "cs_promote_int_float",
            lambda f, t: _by_id(
                t, f.when(f.col("a") > 1).then(f.col("a")).otherwise(f.col("b"))
            ),
            expected=_r([1.5, 2.0, 3.5, 5.0, 0.5], pl.Float64),
        ),
        Check(
            "cs_then_null",
            lambda f, t: _by_id(
                t, f.when(f.col("a") > 1).then(f.lit(None)).otherwise(f.col("a"))
            ),
            expected=_r([0, None, None, None, 1], pl.Int64),
        ),
        # An integer literal is Int32.
        Check(
            "cs_first_match_wins",
            lambda f, t: _by_id(
                t,
                f.when(f.col("a") > 0)
                .then(f.lit(1))
                .when(f.col("a") > 1)
                .then(f.lit(2))
                .otherwise(f.lit(0)),
            ),
            expected=_r([0, 1, 0, 1, 1], pl.Int32),
        ),
        Check(
            "cs_nested",
            lambda f, t: _by_id(
                t,
                f.when(f.col("a") > 1)
                .then(f.when(f.col("b") > 2).then(f.lit("ab")).otherwise(f.lit("a")))
                .otherwise(f.lit("-")),
            ),
            expected=_r(["-", "ab", "-", "a", "-"], pl.String),
        ),
        Check(
            "cs_fill_string",
            lambda f, t: _by_id(
                t, f.when(f.col("s").is_null()).then(f.lit("?")).otherwise(f.col("s"))
            ),
            expected=_r(["x", "?", "z", "w", "?"], pl.String),
        ),
        Check(
            "cs_several_predicates",
            lambda f, t: _by_id(
                t,
                f.when(f.col("a") > 0, f.col("b") > 1)
                .then(f.lit(True))
                .otherwise(f.lit(False)),
            ),
            expected=_r([False, True, False, False, False], pl.Boolean),
        ),
        Check(
            "cs_constraint",
            lambda f, t: _by_id(t, f.when(g="b").then(f.lit(1)).otherwise(f.lit(0))),
            expected=_r([0, 0, 1, 1, 1], pl.Int32),
        ),
        Check(
            "cs_coalesce",
            lambda f, t: _by_id(
                t, f.coalesce(f.when(f.col("a") > 1).then(f.col("a")), f.lit(-1))
            ),
            expected=_r([-1, 2, -1, 5, -1], pl.Int64),
        ),
        # Against a window: b over its group's mean (a: 2.0, b: 2.0); a null b
        # compares to null, so takes otherwise.
        Check(
            "cs_against_window",
            lambda f, t: _by_id(
                t,
                f.when(f.col("b") > f.col("b").mean().over("g"))
                .then(f.lit("above"))
                .otherwise(f.lit("not")),
            ),
            expected=_r(["not", "above", "above", "not", "not"], pl.String),
        ),
        Check(
            "cs_in_aggregation",
            lambda f, t: t.group_by("g").agg(
                f.when(f.col("a") > 1)
                .then(f.col("a"))
                .otherwise(f.lit(0))
                .sum()
                .alias("r")
            ),
            expected=frame({"g": ["a", "b"], "r": [2, 5]}),
        ),
        Check(
            "cs_in_filter",
            lambda f, t: t.filter(
                f.when(f.col("a").is_null())
                .then(f.lit(False))
                .otherwise(f.col("a") > 0)
            ).select("id"),
            expected=frame({"id": [2, 4, 5]}),
        ),
    ],
)
