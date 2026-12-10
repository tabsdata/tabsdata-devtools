#
# Copyright 2026 Tabsdata Inc.
#

"""EXAMPLE — Databricks source: WHEN THE QUERY MATCHES NOTHING.

Zero rows still hands a frame: an EMPTY one with the query's columns, typed by
the database. Returning it publishes a version with no rows, so a reader of
this table at `@NEW` gets no batch — which is what "nothing arrived this run"
should mean.

Do NOT turn it into `None`. A table returned as `None` keeps its previous data:
the new version stands for the one before, so a reader at `@HEAD` sees the old
rows and a reader at `@NEW` receives them AGAIN. `None` is for a table whose
current rows are still right, never for "no rows this run".

The slot itself is `None` only when the result leaves a column untyped and no
earlier run typed them all; returning it then keeps the table without data.
"""
from __future__ import annotations

from tabsdatak.api import TableFrameSpec, publisher
from tabsdatak.conn.databricks import DatabricksSrc


@publisher(
    source=DatabricksSrc(queries=["SELECT * FROM city WHERE 1 = 0"]),
    output_tables=["city_empty"],
)
def read_no_rows(city: TableFrameSpec) -> TableFrameSpec:
    return city
