#
# Copyright 2026 Tabsdata Inc.
#

"""customer360 · sources -- the two ingests of the customer360 medallion.

billing         (@stream_publisher)  MySQL binlog of the finance model's six
                                     tables, start_from="full": an ``l`` row and
                                     each table's snapshot as inserts, then every
                                     change from the snapshot's log position.
                                     Registering it starts it; it has no
                                     trigger. One slot per table; a flush
                                     hands a table without changes one empty
                                     frame with its columns.
crm_and_usage   (@publisher)         the revops model's files in S3: the newest
                                     snapshot of the accounts and of the
                                     opportunities, and every new day of product
                                     usage. ``initial_last_modified`` makes each
                                     run read only the files written since the
                                     last one; ``incremental`` stays at its
                                     default, so a path that takes no file hands
                                     one empty frame with its last columns. A
                                     snapshot table is then returned as
                                     ``None`` (the previous snapshot is still
                                     the state) and usage, a batch table, as
                                     that empty frame (no new day).
"""

from __future__ import annotations

from datetime import datetime, timezone

from tabsdatak.api import TableFrameSpec, TableFramesSpec, publisher, stream_publisher
from tabsdatak.conn.common.file.typing_ import SrcFileFormat
from tabsdatak.conn.mysql import MySQLCdcStreamSrc
from tabsdatak.conn.s3 import S3Src
from tabsdatak.tableframe.functions import concat

try:
    from ._logic import all_files, newest_file
except ImportError:
    from _logic import all_files, newest_file

FINANCE_TABLES = [
    "subscription_plans",
    "subscription_plan_prices",
    "customers",
    "payment_methods",
    "customer_subscriptions",
    "customer_subscription_events",
]


@stream_publisher(
    source=MySQLCdcStreamSrc(tables=FINANCE_TABLES, start_from="full"),
    # A flush every two minutes at most: each one cascades through every layer
    # to Snowflake, and the churn changes the database every minute.
    batch_max_secs=120,
    output_tables=[
        "billing_plans",
        "billing_prices",
        "billing_customers",
        "billing_payment_methods",
        "billing_subscriptions",
        "billing_subscription_events",
    ],
)
def stream_billing_changes(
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
    # A slot is the list of frames this flush carried for its table, one empty
    # frame with its columns when it had no changes: a version with no rows, so
    # bronze reads no batch. `concat` is None only before the table's first change.
    return tuple(
        concat(slot)
        for slot in (plans, prices, customers, payment_methods, subscriptions, events)
    )


@publisher(
    source=S3Src(
        paths=[
            "parquet/sf_accounts_*.parquet",
            "parquet/sf_opportunities_*.parquet",
            "parquet/product_usage_daily_*.parquet",
        ],
        format=SrcFileFormat.PARQUET,
        initial_last_modified=datetime(2000, 1, 1, tzinfo=timezone.utc),
        # The file path is not part of a row: the tables hold the model's
        # columns only, as every layer below them does.
        src_cfg={"tabsdata.src_metadata.drop": True},
    ),
    output_tables=["crm_accounts", "crm_opportunities", "product_usage_daily"],
)
def load_crm_and_usage_files(
    accounts: TableFramesSpec,
    opportunities: TableFramesSpec,
    usage: TableFramesSpec,
) -> tuple[TableFrameSpec, TableFrameSpec, TableFrameSpec]:
    return newest_file(accounts), newest_file(opportunities), all_files(usage)
