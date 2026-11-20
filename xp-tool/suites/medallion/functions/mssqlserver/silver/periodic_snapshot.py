#
# Copyright 2026 Tabsdata Inc.
#

"""mssqlserver · silver · periodic_snapshot — periodic-snapshot silver (build_periodic_snapshot_silver).

Part of the mssqlserver medallion pipeline (source Microsoft SQL Server, domain mssqlserver_bronze_xs). Collection mssqlserver_in_silver; tables are referenced cross-collection between layers and bare within a layer."""


from __future__ import annotations

from tabsdatak._medallion.silver.periodic_snapshot import (
    build_periodic_snapshot_silver,
)
from tabsdatak.api import TableFrameSpec, TableFramesSpec, transformer


@transformer(
    input_tables=[
        "mssqlserver_in_bronze/periodic_bronze@NEW",
        "mssqlserver_in_bronze/periodic_bronze@HEAD",
    ],
    output_tables=["periodic_silver"],
)
def tfr_period_silver(bronze: TableFramesSpec, head: TableFrameSpec) -> TableFrameSpec:
    # `head` gives the columns for a run with no new version: the table then
    # gets no rows instead of None, which would hand its @NEW readers the last
    # batch again.
    return build_periodic_snapshot_silver(bronze, head=head)
