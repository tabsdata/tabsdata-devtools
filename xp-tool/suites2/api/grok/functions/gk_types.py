#
# Copyright 2026 Tabsdata Inc.
#
"""The dtype half of a ``ColumnDefinition``: every capture is text, and the
definition's dtype is the cast on the way out.

The same two numeric ``city`` fields asked for as signed, unsigned, floating
and the default (String). A value that does not fit fails the cast, so the
types are ones the ``world`` data always fits (``city.id`` <= 4079, the
largest population about 10M).
"""

from __future__ import annotations

import polars as pl
from tabsdatak.tableframe import datatypes as td
from tabsdatak.tableframe.grok import ColumnDefinition as CD
from xpharness.asserts import dtypes, filled, holds, nulls, row
from xpharness.cases import Check

try:
    from .gk_world import grok, is_data, is_header, lines_case
except ImportError:  # the worker imports a function file top-level
    from gk_world import grok, is_data, is_header, lines_case

_HEADER = is_header("city")
_DATA = is_data("city")

# Two named numeric captures, the string fields consumed un-named between.
PATTERN = r"^%{INT:id},%{DATA},%{DATA},%{DATA},%{INT:pop}$"

CASE = lines_case(
    "city",
    [
        Check(
            "types_signed",
            grok(PATTERN, {"id": CD("id_i16", td.Int16), "pop": CD("pop_i64", td.Int64)}),
            holds(
                dtypes(id_i16=pl.Int16, pop_i64=pl.Int64),
                row(pl.col("id_i16") == 1, pop_i64=1780000),
                filled("id_i16", "pop_i64", where=_DATA),
                nulls(_HEADER, "id_i16", "pop_i64"),
            ),
        ),
        Check(
            "types_unsigned",
            grok(PATTERN, {"id": CD("id_u16", td.UInt16), "pop": CD("pop_u32", td.UInt32)}),
            holds(
                dtypes(id_u16=pl.UInt16, pop_u32=pl.UInt32),
                row(pl.col("id_u16") == 6, pop_u32=593321),
                filled("id_u16", "pop_u32", where=_DATA),
            ),
        ),
        Check(
            "types_float",
            # The same digits as floating point: an integer capture is not tied
            # to an integer column.
            grok(
                PATTERN, {"id": CD("id_f32", td.Float32), "pop": CD("pop_f64", td.Float64)}
            ),
            holds(
                dtypes(id_f32=pl.Float32, pop_f64=pl.Float64),
                row(pl.col("id_f32") == 2.0, pop_f64=237500.0),
                filled("id_f32", "pop_f64", where=_DATA),
            ),
        ),
        Check(
            "types_default",
            # No dtype: a definition defaults to String, the matched text.
            grok(PATTERN, {"id": CD("id_str"), "pop": CD("pop_str")}),
            holds(
                dtypes(id_str=pl.String, pop_str=pl.String),
                row(pl.col("id_str") == "3", pop_str="186800"),
                filled("id_str", "pop_str", where=_DATA),
                nulls(_HEADER, "id_str", "pop_str"),
            ),
        ),
    ],
)
