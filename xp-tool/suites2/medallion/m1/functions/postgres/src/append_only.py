#
# Copyright 2026 Tabsdata Inc.
#

"""postgres · src · append_only — append-only event publisher.

Part of the postgres medallion pipeline (source PostgreSQL, domain postgres_bronze_xs). Collection postgres_in_src; tables are referenced cross-collection between layers and bare within a layer."""


from __future__ import annotations

from tabsdatak.api import TableFrameSpec, publisher
from tabsdatak.conn.postgres import PostgresSrc


@publisher(
    source=PostgresSrc(queries=["SELECT * FROM brz_append_events"]),
    output_tables=["append_raw"],
)
def pub_append_events(df: TableFrameSpec) -> TableFrameSpec:
    # A full SELECT, not a watermark query: the suite triggers it once. A
    # re-trigger would land the same events again and duplicate facts in gold.
    return df
