#
# Copyright 2026 Tabsdata Inc.
#

"""customer360 · bronze -- every change as it arrived, with its op and time.

finance   build_cdc_bronze per table: the stream's rows with their op (i/u/d, and
          the l of the initial load) and commit time as @td.medallion.op /
          source_ts, the new image as plain columns.
accounts, opportunities
          build_snapshot_diff_cdc_bronze: the snapshot at @HEAD diffed against
          the one this function diffed before, kept in <t>_snapshot, as
          synthetic i/u/d rows; the first one is a reset and the whole file as
          inserts.
usage     build_append_only_cdc_bronze: every new row an insert at its day.

Every bronze table is a batch, read at @NEW by silver, so a run with nothing
new writes an empty one, never None (its readers would take the last batch
again). A snapshot is diffed against the last one diffed, not against @HEAD^:
a publisher run that took no snapshot file keeps the table as it is (None),
which still starts this function, and the diff is then empty. @HEAD^ would be
the same pair as the run before, and diffing it again would repeat its rows.
"""

from __future__ import annotations

import tabsdatak.tableframe.datatypes as td
from tabsdatak._medallion.bronze.append_only_cdc import build_append_only_cdc_bronze
from tabsdatak._medallion.bronze.snapshot_diff_cdc import build_snapshot_diff_cdc_bronze
from tabsdatak.api import TableFrameSpec, TableFramesSpec, TablesTrigger, transformer
from tabsdatak.tableframe import TableFrame
from tabsdatak.tableframe.functions import col

try:
    from ._logic import cdc_bronze, is_empty, present
except ImportError:
    from _logic import cdc_bronze, is_empty, present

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
    head: TableFrameSpec, last: TableFrameSpec, pk: list[dict]
) -> tuple[TableFrameSpec, TableFrameSpec]:
    """The snapshot at ``head`` diffed against ``last``, the one this function
    diffed before, and the snapshot to keep as ``last``. A run whose snapshot
    did not change writes an empty batch and keeps ``last``."""
    if head is None:
        return None, None
    diff = build_snapshot_diff_cdc_bronze(prev=last, head=head, new=[head], pk=pk)
    return diff, None if last is not None and is_empty(diff) else head


@transformer(
    input_tables=["crm_and_usage/crm_accounts@HEAD", "accounts_snapshot@HEAD"],
    output_tables=["accounts_bronze", "accounts_snapshot"],
    trigger_by=TablesTrigger(tables=["crm_and_usage/crm_accounts"]),
)
def tfr_accounts_bronze(
    head: TableFrameSpec, last: TableFrameSpec
) -> tuple[TableFrameSpec, TableFrameSpec]:
    return _snapshot_bronze(head, last, [{"Id": td.String}])


@transformer(
    input_tables=["crm_and_usage/crm_opportunities@HEAD", "opportunities_snapshot@HEAD"],
    output_tables=["opportunities_bronze", "opportunities_snapshot"],
    trigger_by=TablesTrigger(tables=["crm_and_usage/crm_opportunities"]),
)
def tfr_opportunities_bronze(
    head: TableFrameSpec, last: TableFrameSpec
) -> tuple[TableFrameSpec, TableFrameSpec]:
    return _snapshot_bronze(head, last, [{"Id": td.String}])


def _stamped(usage: TableFrame) -> TableFrame:
    # The helper stamps an event time from a datetime column; a usage row's
    # time is its day.
    return usage.with_columns(col("UsageDate").cast(td.Datetime).alias("UsageTs"))


@transformer(
    input_tables=[
        "crm_and_usage/product_usage_daily@NEW",
        "crm_and_usage/product_usage_daily@HEAD",
    ],
    output_tables=["usage_bronze"],
)
def tfr_usage_bronze(new: TableFramesSpec, head: TableFrameSpec) -> TableFrameSpec:
    # A run that took no usage file hands an empty frame: an empty batch, with
    # the bronze columns, and so does a run with no new version (from head).
    return build_append_only_cdc_bronze(
        new=[_stamped(f) for f in present(new)],
        pk=[{"AccountId": td.String}, {"UsageDate": td.Date}],
        event_ts_col="UsageTs",
        head=None if head is None else _stamped(head),
    )
