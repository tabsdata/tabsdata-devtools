#
# Copyright 2026 Tabsdata Inc.
#

"""mssqlserver · gold · append_only — append-events fact (build_fact_table).

Part of the mssqlserver medallion pipeline (source Microsoft SQL Server, domain mssqlserver_bronze_xs). Collection mssqlserver_in_gold; tables are referenced cross-collection between layers and bare within a layer."""


from __future__ import annotations

from tabsdatak._medallion.gold.fact import build_fact_table
from tabsdatak.api import TableFrameSpec, TableFramesSpec, TablesTrigger, transformer


@transformer(
    input_tables=[
        "mssqlserver_in_silver/append_silver@NEW",
        "dim_entity_history@HEAD",
        "fct_append@HEAD",
    ],
    output_tables=["fct_append"],
    trigger_by=TablesTrigger(tables=["mssqlserver_in_silver/append_silver"]),
)
def tfr_fct_append(
    rows: TableFramesSpec,
    entity_history: TableFrameSpec,
    fct_head: TableFrameSpec,
) -> TableFrameSpec:
    if entity_history is None:
        return None
    # The subscribers replace their destination with this table, so it holds
    # every fact: the new ones are added to its own @HEAD.
    return build_fact_table(
        rows,
        dim_versions=[
            (entity_history, ["tenant_id", "entity_id"], "entity_version_sk")
        ],
        fact_head=fct_head,
    )
