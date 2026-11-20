#
# Copyright 2026 Tabsdata Inc.
#

"""mssqlserver · gold · update_stream — Type1 + Type2 update-stream dimensions.

Part of the mssqlserver medallion pipeline (source Microsoft SQL Server, domain mssqlserver_bronze_xs). Collection mssqlserver_in_gold; tables are referenced cross-collection between layers and bare within a layer."""


from __future__ import annotations

from tabsdatak._medallion.gold.dim import build_type1_dim, build_type2_dim
from tabsdatak.api import TableFrameSpec, TablesTrigger, transformer


@transformer(
    input_tables=["mssqlserver_in_silver/upd_valid_silver@HEAD"],
    output_tables=["dim_upd_entity"],
)
def tfr_dim_upd_entity_type1(current: TableFrameSpec) -> TableFrameSpec:
    return build_type1_dim(current)


@transformer(
    input_tables=[
        "mssqlserver_in_silver/upd_expired_silver@HEAD",
        "mssqlserver_in_silver/upd_valid_silver@HEAD",
    ],
    output_tables=["dim_upd_entity_history"],
    trigger_by=TablesTrigger(tables=["mssqlserver_in_silver/upd_valid_silver"]),
)
def tfr_dim_upd_entity_history_type2(
    expired: TableFrameSpec,
    valid: TableFrameSpec,
) -> TableFrameSpec:
    if valid is None:
        return None
    # The expired silver holds the whole closed history in every version, so
    # the dim is rebuilt from it alone; adding its own @HEAD would repeat it.
    return build_type2_dim(None, [expired], valid)


@transformer(
    input_tables=["mssqlserver_in_silver/upd_current_silver@HEAD"],
    output_tables=["dim_upd_entity_ref"],
)
def tfr_dim_upd_entity_ref_type1(current: TableFrameSpec) -> TableFrameSpec:
    return build_type1_dim(current)
