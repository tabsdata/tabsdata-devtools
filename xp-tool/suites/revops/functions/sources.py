#
# Copyright 2026 Tabsdata Inc.
#

"""revops · sources -- the two ingests of the revops medallion.

fin_cdc     (@stream_publisher)  MySQL binlog of the finance model's six tables,
                                 start_from="full": an ``l`` row and each table's
                                 snapshot as inserts, then every change from the
                                 snapshot's log position. Registering it starts
                                 it; it has no trigger. One slot per table.
revops_s3   (@publisher)         the revops files in S3: the newest snapshot of
                                 the accounts and of the opportunities, and every
                                 new day of product usage. ``initial_last_modified``
                                 makes each run read only the files written since
                                 the last one, so a run with nothing new for a
                                 table leaves it without a new version.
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
        "plans_cdc",
        "prices_cdc",
        "customers_cdc",
        "payment_methods_cdc",
        "subscriptions_cdc",
        "events_cdc",
    ],
)
def fin_stream(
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
    # A slot is the list of frames this flush carried for its table; `concat`
    # of an empty list is None, which leaves that table without a new version.
    return tuple(
        concat(slot) if slot else None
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
        # The file path is not part of a row: in a snapshot it would differ
        # from file to file, and the snapshot diff would see every row change.
        src_cfg={"tabsdata.src_metadata.drop": True},
    ),
    output_tables=["accounts_raw", "opportunities_raw", "usage_raw"],
)
def pub_revops(
    accounts: TableFramesSpec,
    opportunities: TableFramesSpec,
    usage: TableFramesSpec,
) -> tuple[TableFrameSpec, TableFrameSpec, TableFrameSpec]:
    return newest_file(accounts), newest_file(opportunities), all_files(usage)
