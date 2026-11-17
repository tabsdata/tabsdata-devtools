#
# Copyright 2026 Tabsdata Inc.
#

"""revops · bronze_split -- revops/medallion_per_table's finance bronze, one transformer per
table.

The same build_cdc_bronze per table as ``bronze.tfr_fin_bronze``, but a table
is folded by a function of its own: the six tables never meet in that function,
so nothing makes them share one. A flush that carries one table's commits runs
that table's function with them; the others get an empty ``@NEW`` and return
``None`` (a delta table: no new version).

The revops bronze (accounts, opportunities, usage) is already one function per
table; revops/medallion_per_table registers it from ``bronze.py``.
"""

from __future__ import annotations

from tabsdatak.api import TableFrameSpec, TableFramesSpec, transformer

try:
    from ._logic import cdc_bronze
    from .bronze import FINANCE_PK
except ImportError:
    from _logic import cdc_bronze
    from bronze import FINANCE_PK


@transformer(input_tables=["fin_cdc/plans_cdc@NEW"], output_tables=["plans_bronze"])
def tfr_plans_bronze(commits: TableFramesSpec) -> TableFrameSpec:
    return cdc_bronze(commits, FINANCE_PK["plans"])


@transformer(input_tables=["fin_cdc/prices_cdc@NEW"], output_tables=["prices_bronze"])
def tfr_prices_bronze(commits: TableFramesSpec) -> TableFrameSpec:
    return cdc_bronze(commits, FINANCE_PK["prices"])


@transformer(
    input_tables=["fin_cdc/customers_cdc@NEW"], output_tables=["customers_bronze"]
)
def tfr_customers_bronze(commits: TableFramesSpec) -> TableFrameSpec:
    return cdc_bronze(commits, FINANCE_PK["customers"])


@transformer(
    input_tables=["fin_cdc/payment_methods_cdc@NEW"],
    output_tables=["payment_methods_bronze"],
)
def tfr_payment_methods_bronze(commits: TableFramesSpec) -> TableFrameSpec:
    return cdc_bronze(commits, FINANCE_PK["payment_methods"])


@transformer(
    input_tables=["fin_cdc/subscriptions_cdc@NEW"],
    output_tables=["subscriptions_bronze"],
)
def tfr_subscriptions_bronze(commits: TableFramesSpec) -> TableFrameSpec:
    return cdc_bronze(commits, FINANCE_PK["subscriptions"])


@transformer(input_tables=["fin_cdc/events_cdc@NEW"], output_tables=["events_bronze"])
def tfr_events_bronze(commits: TableFramesSpec) -> TableFrameSpec:
    return cdc_bronze(commits, FINANCE_PK["events"])
