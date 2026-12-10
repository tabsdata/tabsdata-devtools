#
# Copyright 2026 Tabsdata Inc.
#

"""The live script's evolving graph, step 1: lab/tfr_rollup, first version --
the live subscriptions rolled up by status. A dir of its own: tdk bundles a
function's folder, and finds the function by its ``def``, so its second
version (../rollup_v2) is the same name in another file."""

from __future__ import annotations

from tabsdatak.api import TableFrameSpec, transformer
from tabsdatak.tableframe.functions import col


@transformer(
    input_tables=["ops/live_subscriptions@HEAD"],
    output_tables=["subscription_rollup"],
)
def tfr_rollup(live: TableFrameSpec) -> TableFrameSpec:
    if live is None:
        return None
    return (
        live.group_by("status")
        .agg(
            col("subscription_id").count().alias("subscriptions"),
            col("total_amount").sum().alias("total_amount"),
        )
        .sort("status")
    )
