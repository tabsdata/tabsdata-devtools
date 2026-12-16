#
# Copyright 2026 Tabsdata Inc.
#

"""caps_datagen — dev DataGenSrc publishers that feed the per-connector CAPABILITY
suites with controlled, in-process data (no external system).

Collection ``caps_input``: tiny, fixed frames, so a destination's write modes are
observable. Subscribers read them as ``caps_input/<table>``.
- ``caps_rows``   -> ``cap_rows``   : a small row-set for append/replace/create.
- ``caps_evo_v1`` -> ``cap_evo_v1`` : NARROW schema (code, name).
- ``caps_evo_v2`` -> ``cap_evo_v2`` : WIDENED schema (code, name, population) —
  driving schema-evolution when written to the same target as v1 (awsglue.json).

DataGenSrc is single-mode: one frame per ``Data`` slot (params are ``TableFrameSpec``,
no ``[0]`` indexing).
"""
from __future__ import annotations

import polars as pl
from tabsdatak.api import TableFrameSpec, publisher
from tabsdatak.conn.dev import Data, DataGenSrc

# --- controlled input frames -------------------------------------------------
# Small so append (grows) vs replace (stays) is obvious by row count.
_ROWS = pl.DataFrame(
    {
        "code": ["USA", "ESP", "JPN"],
        "name": ["United States", "Spain", "Japan"],
        "population": [331002651, 47351567, 125836021],
    }
)
# Schema-evolution pair: v2 adds a `population` column absent from v1.
_EVO_V1 = pl.DataFrame(
    {
        "code": ["USA", "ESP"],
        "name": ["United States", "Spain"],
    }
)
_EVO_V2 = pl.DataFrame(
    {
        "code": ["JPN", "DEU"],
        "name": ["Japan", "Germany"],
        "population": [125836021, 83240525],
    }
)


# --- subscriber INPUT generators (collection `caps_input`) -------------------
@publisher(source=DataGenSrc(data=[Data(_ROWS)]), output_tables=["cap_rows"])
def caps_rows(rows: TableFrameSpec) -> TableFrameSpec:
    # Fixed small row-set; every re-run republishes the same 3 rows.
    return rows


@publisher(source=DataGenSrc(data=[Data(_EVO_V1)]), output_tables=["cap_evo_v1"])
def caps_evo_v1(v1: TableFrameSpec) -> TableFrameSpec:
    # NARROW schema (code, name) -> written first to create the target.
    return v1


@publisher(source=DataGenSrc(data=[Data(_EVO_V2)]), output_tables=["cap_evo_v2"])
def caps_evo_v2(v2: TableFrameSpec) -> TableFrameSpec:
    # WIDENED schema (code, name, population) -> evolves the target created by v1.
    return v2
