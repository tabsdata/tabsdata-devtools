#
# Copyright 2026 Tabsdata Inc.
#
"""What a ``ColumnDefinition`` schema controls: the output column's name, and
the output column order.

The same four captures over ``country_language`` renamed, not renamed and
reordered. A capture's name lives only in the pattern; the schema says what
the column is called, and the schema's dict order -- not the order the
captures occur in the line -- is the column order.
"""

from __future__ import annotations

import polars as pl
from tabsdatak.tableframe import datatypes as td
from tabsdatak.tableframe.grok import ColumnDefinition as CD
from xpharness.asserts import dtypes, has_columns, holds, no_columns, nulls, order, row
from xpharness.cases import Check

try:
    from .gk_world import grok, is_header, lines_case
except ImportError:  # the worker imports a function file top-level
    from gk_world import grok, is_header, lines_case

# Short capture names, so a renamed column is not confused with its capture.
# `%{DATA:lang}`: a language may hold spaces (`Crioulo Portugues`).
PATTERN = r"^%{WORD:cc},%{DATA:lang},%{WORD:official},%{NUMBER:pct}$"


def _is(cc: str, lang: str, *, cc_col: str = "country_code", lang_col: str = "language"):
    return (pl.col(cc_col) == cc) & (pl.col(lang_col) == lang)


CASE = lines_case(
    "country_language",
    [
        Check(
            "rename_renamed",
            grok(
                PATTERN,
                {
                    "cc": CD("country_code", td.String),
                    "lang": CD("language", td.String),
                    "official": CD("is_official", td.String),
                    "pct": CD("percentage", td.Float64),
                },
            ),
            holds(
                has_columns("country_code", "language", "is_official", "percentage"),
                # The capture names do not leak into the output.
                no_columns("cc", "lang", "official", "pct"),
                order("country_code", "language", "is_official", "percentage"),
                dtypes(
                    country_code=pl.String,
                    language=pl.String,
                    is_official=pl.String,
                    percentage=pl.Float64,
                ),
                row(_is("ABW", "Papiamento"), is_official="F", percentage=76.7),
                row(_is("AFG", "Dari"), is_official="T", percentage=32.1),
                nulls(
                    is_header("country_language"),
                    "country_code",
                    "language",
                    "is_official",
                    "percentage",
                ),
            ),
        ),
        Check(
            "rename_capture_names",
            # No name in the definition: the column keeps the capture's name,
            # and only the dtype applies.
            grok(
                PATTERN,
                {
                    "cc": CD(dtype=td.String),
                    "lang": CD(dtype=td.String),
                    "official": CD(dtype=td.String),
                    "pct": CD(dtype=td.Float64),
                },
            ),
            holds(
                has_columns("cc", "lang", "official", "pct"),
                no_columns("country_code", "language", "is_official", "percentage"),
                dtypes(cc=pl.String, lang=pl.String, official=pl.String, pct=pl.Float64),
                row(
                    _is("ABW", "Dutch", cc_col="cc", lang_col="lang"),
                    official="T",
                    pct=5.3,
                ),
            ),
        ),
        Check(
            "rename_schema_order",
            # The captures occur in line order; the schema lists them reversed.
            # The output follows the schema, each value still in its capture's
            # column.
            grok(
                PATTERN,
                {
                    "pct": CD("percentage", td.Float64),
                    "official": CD("is_official", td.String),
                    "lang": CD("language", td.String),
                    "cc": CD("country_code", td.String),
                },
            ),
            holds(
                order("percentage", "is_official", "language", "country_code"),
                row(_is("ABW", "English"), is_official="F", percentage=9.5),
            ),
        ),
    ],
)
