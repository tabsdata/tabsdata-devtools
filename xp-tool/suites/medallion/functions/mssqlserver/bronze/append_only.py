#
# Copyright 2026 Tabsdata Inc.
#

"""mssqlserver · bronze · append_only — append-only bronze (build_append_only_cdc_bronze).

Part of the mssqlserver medallion pipeline (source Microsoft SQL Server, domain mssqlserver_bronze_xs). Collection mssqlserver_in_bronze; tables are referenced cross-collection between layers and bare within a layer."""


from __future__ import annotations

import tabsdatak.tableframe.datatypes as td_types
from tabsdatak._medallion.bronze.append_only_cdc import (
    build_append_only_cdc_bronze,
)
from tabsdatak.api import TableFrameSpec, TableFramesSpec, transformer


@transformer(
    input_tables=[
        "mssqlserver_in_src/append_raw@NEW",
        "mssqlserver_in_src/append_raw@HEAD",
    ],
    output_tables=["append_bronze"],
)
def tfr_append_bronze(new: TableFramesSpec, head: TableFrameSpec) -> TableFrameSpec:
    # `head` gives the columns for a run with no new version: the table then
    # gets no rows instead of None, which would hand its @NEW readers the last
    # batch again.
    return build_append_only_cdc_bronze(
        new=new,
        pk=[{"sim_counter": td_types.Int64}],
        event_ts_col="data_ts",
        head=head,
    )
