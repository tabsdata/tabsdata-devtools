#
# Copyright 2026 Tabsdata Inc.
#

"""The live script's evolving graph, step 3: lab/tfr_watch, a function more,
on the table step 2 added and on the Kafka departments -- the graph grows a
node and two edges; step 4 deletes it, and its table."""

from __future__ import annotations

from tabsdatak.api import TableFrameSpec, transformer
from tabsdatak.tableframe.functions import col


@transformer(
    input_tables=["lab/events_by_status@HEAD", "events_kafka/departments_events@HEAD"],
    output_tables=["watchlist"],
)
def tfr_watch(by_status: TableFrameSpec, departments: TableFrameSpec) -> TableFrameSpec:
    # The statuses that want a look; it runs again with each departments batch.
    if by_status is None:
        return None
    return by_status.filter(col("status").is_in(["review", "pending"]))
