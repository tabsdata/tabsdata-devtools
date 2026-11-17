#
# Copyright 2026 Tabsdata Inc.
#

"""customer360 · bronze -- every change as it arrived, with its op and time.

finance   build_cdc_bronze per table: the stream's rows with their op (i/u/d, and
          the l of the initial load) and commit time as @td.medallion.op /
          source_ts, the new image as plain columns.
accounts, opportunities
          build_snapshot_diff_cdc_bronze: each new snapshot file diffed against
          the one before it (@HEAD^) as synthetic i/u/d rows; the first one is
          a reset and the whole file as inserts.
usage     build_append_only_cdc_bronze: every new row an insert at its day.

A snapshot table with no new version this fire is left alone: the helper reads
an empty @NEW as a refresh and would reload the whole table.
"""

from __future__ import annotations

import tabsdatak.tableframe.datatypes as td
from tabsdatak._medallion.bronze.append_only_cdc import build_append_only_cdc_bronze
from tabsdatak._medallion.bronze.snapshot_diff_cdc import build_snapshot_diff_cdc_bronze
from tabsdatak.api import TableFrameSpec, TableFramesSpec, transformer
from tabsdatak.tableframe.functions import col

try:
    from ._logic import cdc_bronze, present
except ImportError:
    from _logic import cdc_bronze, present

FINANCE_PK = {
    "plans": [{"plan_id": td.Int64}],
    "prices": [{"price_id": td.Int64}],
    "customers": [{"customer_id": td.Int64}],
    "payment_methods": [{"payment_method_id": td.Int64}],
    "subscriptions": [{"subscription_id": td.Int64}],
    "events": [{"event_id": td.Int64}],
}
# Each entity's table in the billing source collection.
BILLING_TABLE = {
    "plans": "billing_plans",
    "prices": "billing_prices",
    "customers": "billing_customers",
    "payment_methods": "billing_payment_methods",
    "subscriptions": "billing_subscriptions",
    "events": "billing_subscription_events",
}


@transformer(
    input_tables=[f"billing/{BILLING_TABLE[t]}@NEW" for t in FINANCE_PK],
    output_tables=[f"{t}_bronze" for t in FINANCE_PK],
)
def tfr_fin_bronze(
    plans: TableFramesSpec,
    prices: TableFramesSpec,
    customers: TableFramesSpec,
    payment_methods: TableFramesSpec,
    subscriptions: TableFramesSpec,
    events: TableFramesSpec,
) -> tuple[
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
]:
    slots = (plans, prices, customers, payment_methods, subscriptions, events)
    return tuple(cdc_bronze(s, pk) for s, pk in zip(slots, FINANCE_PK.values()))


def _snapshot_bronze(
    head: TableFrameSpec, prev: TableFrameSpec, new: TableFramesSpec, pk: list[dict]
) -> TableFrameSpec:
    if head is None or not present(new):
        return None
    return build_snapshot_diff_cdc_bronze(prev=prev, head=head, new=present(new), pk=pk)


@transformer(
    input_tables=[
        "crm_and_usage/crm_accounts@HEAD",
        "crm_and_usage/crm_accounts@HEAD^",
        "crm_and_usage/crm_accounts@NEW",
    ],
    output_tables=["accounts_bronze"],
)
def tfr_accounts_bronze(
    head: TableFrameSpec, prev: TableFrameSpec, new: TableFramesSpec
) -> TableFrameSpec:
    return _snapshot_bronze(head, prev, new, [{"Id": td.String}])


@transformer(
    input_tables=[
        "crm_and_usage/crm_opportunities@HEAD",
        "crm_and_usage/crm_opportunities@HEAD^",
        "crm_and_usage/crm_opportunities@NEW",
    ],
    output_tables=["opportunities_bronze"],
)
def tfr_opportunities_bronze(
    head: TableFrameSpec, prev: TableFrameSpec, new: TableFramesSpec
) -> TableFrameSpec:
    return _snapshot_bronze(head, prev, new, [{"Id": td.String}])


@transformer(
    input_tables=["crm_and_usage/product_usage_daily@NEW"],
    output_tables=["usage_bronze"],
)
def tfr_usage_bronze(new: TableFramesSpec) -> TableFrameSpec:
    frames = present(new)
    if not frames:
        return None
    # The helper stamps an event time from a datetime column; a usage row's
    # time is its day.
    frames = [f.with_columns(col("UsageDate").cast(td.Datetime).alias("UsageTs")) for f in frames]
    return build_append_only_cdc_bronze(
        new=frames,
        pk=[{"AccountId": td.String}, {"UsageDate": td.Date}],
        event_ts_col="UsageTs",
    )
