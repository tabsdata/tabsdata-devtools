#
# Copyright 2026 Tabsdata Inc.
#
"""The core split: one CSV line read as a log becomes typed columns.

``city`` is the clean case -- ``id,name,country_code,district,population``, no
field ever quoted -- so a comma-delimited pattern parses every data line, and
the header line is the only non-match (its captures are null). The full split,
and a subset: the fields in between matched but not named, so not extracted.
"""

from __future__ import annotations

import polars as pl
from tabsdatak.tableframe import datatypes as td
from tabsdatak.tableframe.grok import ColumnDefinition as CD
from xpharness.asserts import dtypes, filled, has_columns, holds, nulls, row
from xpharness.cases import Check

try:
    from .gk_world import FILE, MESSAGE, grok, is_data, is_header, lines_case
except ImportError:  # the worker imports a function file top-level
    from gk_world import FILE, MESSAGE, grok, is_data, is_header, lines_case

_HEADER = is_header("city")
_DATA = is_data("city")

# Anchored, so a pattern matches a WHOLE line: unanchored, `%{INT:id}` would
# match the digits inside another field. `%{DATA}` (non-greedy) carries values
# with spaces or dashes (`Mazar-e-Sharif`); `%{WORD}` would stop at the first.
FIELDS = (
    r"^%{INT:id},%{DATA:name},%{WORD:country_code},%{DATA:district},%{INT:population}$"
)

CASE = lines_case(
    "city",
    [
        Check(
            "split_fields",
            # Dict order is the output column order; each definition renames
            # the capture and casts it (every capture is text before).
            grok(
                FIELDS,
                {
                    "id": CD("city_id", td.Int64),
                    "name": CD("city_name", td.String),
                    "country_code": CD("country_code", td.String),
                    "district": CD("district", td.String),
                    "population": CD("population", td.Int64),
                },
            ),
            holds(
                # grok appends columns: the log's own two survive.
                has_columns(
                    FILE,
                    MESSAGE,
                    "city_id",
                    "city_name",
                    "country_code",
                    "district",
                    "population",
                ),
                dtypes(
                    message=pl.String,
                    city_id=pl.Int64,
                    city_name=pl.String,
                    country_code=pl.String,
                    district=pl.String,
                    population=pl.Int64,
                ),
                row(
                    pl.col("city_id") == 1,
                    city_name="Kabul",
                    country_code="AFG",
                    district="Kabol",
                    population=1780000,
                ),
                row(
                    pl.col("city_id") == 4,
                    city_name="Mazar-e-Sharif",
                    district="Balkh",
                    population=127800,
                ),
                row(
                    pl.col("city_id") == 5,
                    city_name="Amsterdam",
                    district="Noord-Holland",
                    population=731200,
                ),
                filled("city_id", "city_name", "population", where=_DATA),
                nulls(
                    _HEADER, "city_id", "city_name", "country_code", "district", "population"
                ),
            ),
        ),
        Check(
            "split_subset",
            # Only the first and last fields named; an un-named `%{DATA}` is
            # consumed but makes no column.
            grok(
                r"^%{INT:id},%{DATA},%{DATA},%{DATA},%{INT:population}$",
                {
                    "id": CD("city_id", td.Int64),
                    "population": CD("population", td.Int64),
                },
            ),
            holds(
                has_columns(MESSAGE, "city_id", "population"),
                dtypes(city_id=pl.Int64, population=pl.Int64),
                row(pl.col("city_id") == 2, population=237500),
                filled("city_id", "population", where=_DATA),
                nulls(_HEADER, "city_id", "population"),
            ),
        ),
    ],
)
