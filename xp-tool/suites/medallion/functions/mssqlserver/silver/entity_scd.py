#
# Copyright 2026 Tabsdata Inc.
#

"""mssqlserver · silver · entity_scd — SCD2 + SCD1 silver (build_scd2_silver / build_scd1_silver).

Part of the mssqlserver medallion pipeline (source Microsoft SQL Server, domain mssqlserver_bronze_xs). Collection mssqlserver_in_silver; tables are referenced cross-collection between layers and bare within a layer."""


from __future__ import annotations

from tabsdatak._medallion.silver.scd import (
    build_scd1_silver,
    build_scd1_silver_cleanse,
    build_scd2_silver,
    build_scd2_silver_cleanse,
)
from tabsdatak.api import TableFrameSpec, TableFramesSpec, TablesTrigger, transformer


@transformer(
    input_tables=[
        "mssqlserver_in_bronze/entity_bronze@NEW",
        "entity_scd2_valid_raw@HEAD",
        "entity_scd2_expired_raw@HEAD",
    ],
    output_tables=["entity_scd2_valid_raw", "entity_scd2_expired_raw"],
)
def tfr_entity_scd2_change_detect(
    bronze: TableFramesSpec,
    valid_head: TableFrameSpec,
    expired_head: TableFrameSpec,
) -> tuple[TableFrameSpec, TableFrameSpec]:
    return build_scd2_silver(
        bronze=bronze, valid_head=valid_head, expired_head=expired_head
    )


@transformer(
    input_tables=["entity_scd2_valid_raw@HEAD", "entity_scd2_expired_raw@HEAD"],
    output_tables=["entity_valid_silver", "entity_expired_silver"],
    trigger_by=TablesTrigger(tables=["entity_scd2_valid_raw"]),
)
def tfr_entity_scd2_cleanse(
    valid_raw: TableFrameSpec,
    expired_raw: TableFrameSpec,
) -> tuple[TableFrameSpec, TableFrameSpec]:
    # Both raw tables hold their whole state in every version, so only the
    # latest is cleansed; they have no data until bronze has had rows.
    if valid_raw is None or expired_raw is None:
        return None, None
    return build_scd2_silver_cleanse(valid_raw=[valid_raw], expired_raw=[expired_raw])


@transformer(
    input_tables=["mssqlserver_in_bronze/entity_bronze@NEW", "entity_scd1_raw@HEAD"],
    output_tables=["entity_scd1_raw"],
)
def tfr_entity_scd1_change_detect(
    bronze: TableFramesSpec,
    scd1_head: TableFrameSpec,
) -> TableFrameSpec:
    return build_scd1_silver(bronze=bronze, scd1_head=scd1_head)


@transformer(
    input_tables=["entity_scd1_raw@HEAD"],
    output_tables=["entity_current_silver"],
)
def tfr_entity_scd1_cleanse(scd1_raw: TableFrameSpec) -> TableFrameSpec:
    # The raw table holds its whole state in every version, so only the latest
    # is cleansed; it has no data until bronze has had rows.
    if scd1_raw is None:
        return None
    return build_scd1_silver_cleanse(scd1_raw=[scd1_raw])
