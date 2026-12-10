#
# Copyright 2026 Tabsdata Inc.
#

"""EXAMPLE — SQL Server source: THE INCREMENTAL READ, one page per run.

THE THREE PIECES
    1. BIND the watermark into the SQL as `:name` — a real, typed statement
       parameter, never string interpolation. No injection, no quoting, no
       dialect-specific literal formatting.
    2. SEED it with `initial_values`. This is the FIRST-RUN value ONLY: on every
       run the plugin reads `ctx.get_attr(name)` first and falls back to the seed
       when the store has no entry — so editing the seed later does NOT rewind a
       function that has already run.
    3. ADVANCE it from the batch you just read, with `ctx.set_attr`. The value
       persists on the flow's scratch state across transactions.

    A function that wants `ctx` just declares a parameter named `ctx`, after the
    table slots. (A `@stream_publisher` may NOT declare one.)

    `OFFSET 0 ROWS FETCH NEXT 10 ROWS ONLY` is this dialect's row limit.

    SQL Server has no `LIMIT`: it wants either `SELECT TOP (n) ...` or the
    ANSI `OFFSET n ROWS FETCH NEXT m ROWS ONLY` used here, which REQUIRES an
    `ORDER BY` — no bad thing, since a paging read needs one anyway.

GETTING THE NEW WATERMARK: `max_for()` returns the requested columns OF THE
TOP-RANKING ROW as a `{column: value}` dict, or `None` when the frame is empty.
Read it off THE DATA YOU ACTUALLY PUBLISHED, never off a separate
`SELECT max(...)`: a second query could see rows this batch did not, and those
rows would be skipped forever.

`ORDER BY` is not optional. Without it "the next 10 rows" is undefined and a
paging read silently loses data.

RUN THE PROJECT SEVERAL TIMES and watch the table grow by one page each time.
"""
from __future__ import annotations

from tabsdatak.api import TableFrameSpec, TransactionCtx, publisher
from tabsdatak.conn.mssql import MSSQLSrc


@publisher(
    source=MSSQLSrc(
        queries=[
            "SELECT * FROM city WHERE id > :wm "
            "ORDER BY id OFFSET 0 ROWS FETCH NEXT 10 ROWS ONLY"
        ],
        initial_values={"wm": 0},
    ),
    output_tables=["city_page"],
)
def read_watermark_by_id(city: TableFrameSpec, ctx: TransactionCtx) -> TableFrameSpec:
    # None only when the result leaves a column untyped and no run typed them.
    if city is None:
        return None
    top = city.max_for("id")
    if top is not None and top["id"] is not None:
        ctx.set_attr("wm", int(top["id"]))
    return city
