#
# Copyright 2026 Tabsdata Inc.
#

"""mssqlserver · bronze · periodic_snapshot — periodic-snapshot bronze (build_period_snapshot_bronze).

Part of the mssqlserver medallion pipeline (source Microsoft SQL Server, domain mssqlserver_bronze_xs). Collection mssqlserver_in_bronze; tables are referenced cross-collection between layers and bare within a layer."""


from __future__ import annotations

import tabsdatak.tableframe.datatypes as td_types
from tabsdatak._medallion.bronze.period_snapshot import (
    build_period_snapshot_bronze,
)
from tabsdatak.api import TableFrameSpec, TableFramesSpec, transformer


@transformer(
    input_tables=[
        "mssqlserver_in_src/periodic_raw@NEW",
        "mssqlserver_in_src/periodic_raw@HEAD",
    ],
    output_tables=["periodic_bronze"],
)
def tfr_period_bronze(new: TableFramesSpec, head: TableFrameSpec) -> TableFrameSpec:
    # `head` gives the columns for a run with no new version: the table then
    # gets no rows instead of None, which would hand its @NEW readers the last
    # batch again.
    return build_period_snapshot_bronze(
        new=new,
        pk=[{"tenant_id": td_types.String}, {"entity_id": td_types.Int64}],
        head=head,
    )
