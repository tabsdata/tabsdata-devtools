#
# Copyright 2026 Tabsdata Inc.
#
"""The null contract: a line the pattern does not match keeps its row, with
null captures. grok never drops a row and never raises on a bad line, which is
what makes it usable on real logs, headers and junk included.

Over ``city``: a pattern with a literal in it, matching only the Dutch cities
(every other line null: one pass partitions the file); an optional capture
(raw regex ``(?:...)?`` around a grok pattern) that nothing satisfies; and the
split followed by a ``filter`` that drops the unparsed lines, the idiomatic
way to keep only what parsed.
"""

from __future__ import annotations

import polars as pl
from tabsdatak.tableframe import datatypes as td
from tabsdatak.tableframe.grok import ColumnDefinition as CD
from xpharness.asserts import count, dtypes, filled, has_columns, holds, nulls, row
from xpharness.cases import Check

try:
    from .gk_split import FIELDS
    from .gk_world import MESSAGE, grok, is_data, is_header, lines_case
except ImportError:  # the worker imports a function file top-level
    from gk_split import FIELDS
    from gk_world import MESSAGE, grok, is_data, is_header, lines_case

_HEADER = is_header("city")
_DATA = is_data("city")
# Over the raw line, so independent of what grok extracted, and true at any
# size: the file always has AFG and NLD cities among its first rows.
_NLD = pl.col(MESSAGE).str.contains(",NLD,")
_AFG = pl.col(MESSAGE).str.contains(",AFG,")

CASE = lines_case(
    "city",
    [
        Check(
            "nomatch_literal",
            # `NLD` is a literal, not a capture: only a Dutch city matches.
            grok(
                r"^%{INT:id},%{DATA:name},NLD,%{DATA:district},%{INT:population}$",
                {
                    "id": CD("nld_id", td.Int64),
                    "name": CD("nld_name", td.String),
                    "district": CD("nld_district", td.String),
                    "population": CD("nld_population", td.Int64),
                },
            ),
            holds(
                filled("nld_id", "nld_name", "nld_district", "nld_population", where=_NLD),
                row(
                    pl.col("nld_name") == "Amsterdam",
                    nld_id=5,
                    nld_district="Noord-Holland",
                    nld_population=731200,
                ),
                nulls(_AFG, "nld_id", "nld_name", "nld_district", "nld_population"),
                nulls(_HEADER, "nld_id", "nld_name"),
            ),
        ),
        Check(
            "nomatch_optional",
            # `city` has five fields, so the sixth never appears: `extra` is
            # null on every line, and the five real captures still parse. An
            # unmatched optional group is a null, not an empty string.
            grok(
                r"^%{INT:id},%{DATA:name},%{WORD:country_code},%{DATA:district},"
                r"%{INT:population}(?:,%{WORD:extra})?$",
                {
                    "id": CD("city_id", td.Int64),
                    "name": CD("city_name", td.String),
                    "country_code": CD("country_code", td.String),
                    "district": CD("district", td.String),
                    "population": CD("population", td.Int64),
                    "extra": CD("extra", td.String),
                },
            ),
            holds(
                has_columns("city_id", "extra"),
                dtypes(city_id=pl.Int64, extra=pl.String),
                filled("city_id", "city_name", "population", where=_DATA),
                nulls(_DATA, "extra"),
            ),
        ),
        Check(
            "nomatch_filtered",
            # Drop what did not parse: the header line is gone, not null.
            grok(
                FIELDS,
                {
                    "id": CD("city_id", td.Int64),
                    "name": CD("city_name", td.String),
                    "population": CD("population", td.Int64),
                },
                then=lambda f, t: t.filter(f.col("city_id").is_not_null()),
            ),
            holds(
                count(_HEADER, 0),
                filled("city_id", "city_name", "population"),
                row(pl.col("city_id") == 1, city_name="Kabul", population=1780000),
            ),
        ),
    ],
)
