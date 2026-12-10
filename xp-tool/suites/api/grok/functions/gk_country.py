#
# Copyright 2026 Tabsdata Inc.
#
"""Messy real lines: ``%{GREEDYDATA}`` / ``%{DATA}``, values with spaces, and
an expression instead of a column name.

``country`` is the entity a comma-counting pattern gets wrong: polars quotes a
field holding the delimiter, so some lines have more commas than fields
(``AUS,...,"Constitutional Monarchy, Federation",...``) and such a pattern
silently misaligns them (a wrong parse, not a null). What a log parser can
safely do is take the fields up to the first quoted one and keep the rest
verbatim, which is what ``%{GREEDYDATA}`` is for; the probes pin known lines
rather than every row.

The quoting-proof ``code`` + rest split; the leading fields, two of them with
spaces ``%{WORD}`` could not capture; and the split over ``col("message")``.
"""

from __future__ import annotations

import polars as pl
from tabsdatak.tableframe import datatypes as td
from tabsdatak.tableframe.grok import ColumnDefinition as CD
from xpharness.asserts import dtypes, filled, has_columns, holds, row
from xpharness.cases import Check

try:
    from .gk_world import MESSAGE, grok, lines_case
except ImportError:  # the worker imports a function file top-level
    from gk_world import MESSAGE, grok, lines_case

# The rest of the ABW line, verbatim, its two empty fields (`,,`) kept.
_ABW_REST = (
    "Aruba,North America,Caribbean,193.0,,103000,78.4,828.0,793.0,Aruba,"
    "Nonmetropolitan Territory of The Netherlands,Beatrix,,AW"
)
# The AUS line's quoting survives inside a capture: its rest after the code,
# and after the four leading fields.
_AUS_TAIL = (
    "Australia,Oceania,Australia and New Zealand,"
    "7741220.0,1901,18886000,79.8,351182.0,392911.0,Australia,"
    '"Constitutional Monarchy, Federation",Elisabeth II,,AU'
)
_AUS_REST = (
    "7741220.0,1901,18886000,79.8,351182.0,392911.0,Australia,"
    '"Constitutional Monarchy, Federation",Elisabeth II,,AU'
)
_HEADER_REST = (
    "name,continent,region,surface_area,indep_year,population,"
    "life_expectancy,gnp,gnp_old,local_name,government_form,"
    "head_of_state,capital,code2"
)

# `%{WORD:code}` then everything else: no claim about what follows the first
# comma, so every line matches, the header too (its first field is `code`).
HEAD_REST = r"^%{WORD:code},%{GREEDYDATA:rest}$"
_HEAD_REST_SCHEMA = {"code": CD("code", td.String), "rest": CD("rest", td.String)}

CASE = lines_case(
    "country",
    [
        Check(
            "country_greedy",
            grok(HEAD_REST, _HEAD_REST_SCHEMA),
            holds(
                has_columns(MESSAGE, "code", "rest"),
                dtypes(code=pl.String, rest=pl.String),
                filled("code", "rest"),
                row(pl.col("code") == "ABW", rest=_ABW_REST),
                row(pl.col("code") == "AUS", rest=_AUS_TAIL),
                row(pl.col("code") == "code", rest=_HEADER_REST),
            ),
        ),
        Check(
            "country_spaces",
            # Three non-greedy `%{DATA}`s, each up to the next comma, then the
            # rest; `continent` and `region` hold spaces.
            grok(
                r"^%{WORD:code},%{DATA:name},%{DATA:continent},%{DATA:region},"
                r"%{GREEDYDATA:rest}$",
                {
                    "code": CD("code", td.String),
                    "name": CD("name", td.String),
                    "continent": CD("continent", td.String),
                    "region": CD("region", td.String),
                    "rest": CD("rest", td.String),
                },
            ),
            holds(
                row(
                    pl.col("code") == "ABW",
                    name="Aruba",
                    continent="North America",
                    region="Caribbean",
                ),
                row(
                    pl.col("code") == "AFG",
                    name="Afghanistan",
                    continent="Asia",
                    region="Southern and Central Asia",
                ),
                row(
                    pl.col("code") == "AUS",
                    name="Australia",
                    continent="Oceania",
                    region="Australia and New Zealand",
                    rest=_AUS_REST,
                ),
            ),
        ),
        Check(
            "country_expr",
            # What grok parses may be any expression of one string column.
            grok(HEAD_REST, _HEAD_REST_SCHEMA, expr=lambda f: f.col(MESSAGE)),
            holds(
                has_columns("code", "rest"),
                filled("code", "rest"),
                row(
                    pl.col("code") == "AND",
                    rest=(
                        "Andorra,Europe,Southern Europe,468.0,1278,78000,83.5,1630.0,,"
                        'Andorra,Parliamentary Coprincipality,"",55,AD'
                    ),
                ),
            ),
        ),
    ],
)
