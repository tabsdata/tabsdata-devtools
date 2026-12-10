#
# Copyright 2026 Tabsdata Inc.
#

"""The live script's evolving graph, step 2: lab/tfr_rollup updated -- a new
input (the file events) and a new output table (events_by_status), so the
graph gains an edge and a table without a new function."""

from __future__ import annotations

from tabsdatak.api import TableFrameSpec, transformer
from tabsdatak.tableframe.functions import col


@transformer(
    input_tables=["ops/live_subscriptions@HEAD", "files_src/events@HEAD"],
    output_tables=["subscription_rollup", "events_by_status"],
)
def tfr_rollup(
    live: TableFrameSpec, events: TableFrameSpec
) -> tuple[TableFrameSpec, TableFrameSpec]:
    rollup = (
        None
        if live is None
        else live.group_by("status")
        .agg(
            col("subscription_id").count().alias("subscriptions"),
            col("total_amount").sum().alias("total_amount"),
        )
        .sort("status")
    )
    by_status = (
        None
        if events is None
        else events.group_by("status")
        .agg(col("sim_counter").count().alias("events"), col("amount").sum().alias("amount"))
        .sort("status")
    )
    return rollup, by_status
