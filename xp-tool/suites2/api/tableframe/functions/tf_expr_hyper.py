#
# Copyright 2026 Tabsdata Inc.
#
"""Expr hyperbolic methods — sinh/cosh/tanh, inverses arcsinh/arccosh/arctanh, and degrees/radians."""

from __future__ import annotations

import polars as pl
from xpharness.cases import Check, TFCase, unordered_equal

_INPUT = pl.DataFrame(
    {"x": [0.2, 0.5, 0.8], "g": [1.5, 2.0, 3.0], "deg": [0.0, 90.0, 180.0]}
)
CASE = TFCase(
    inputs={"hy_in": _INPUT},
    checks=[
        Check(
            "hy_sinh",
            lambda f, t: t.select(f.col("x").sinh().alias("r")),
            unordered_equal,
        ),
        Check(
            "hy_cosh",
            lambda f, t: t.select(f.col("x").cosh().alias("r")),
            unordered_equal,
        ),
        Check(
            "hy_tanh",
            lambda f, t: t.select(f.col("x").tanh().alias("r")),
            unordered_equal,
        ),
        Check(
            "hy_arcsinh",
            lambda f, t: t.select(f.col("x").arcsinh().alias("r")),
            unordered_equal,
        ),
        Check(
            "hy_arccosh",
            lambda f, t: t.select(f.col("g").arccosh().alias("r")),
            unordered_equal,
        ),
        Check(
            "hy_arctanh",
            lambda f, t: t.select(f.col("x").arctanh().alias("r")),
            unordered_equal,
        ),
        Check(
            "hy_degrees",
            lambda f, t: t.select(f.col("x").degrees().alias("r")),
            unordered_equal,
        ),
        Check(
            "hy_radians",
            lambda f, t: t.select(f.col("deg").radians().alias("r")),
            unordered_equal,
        ),
    ],
)
