#
# Copyright 2026 Tabsdata Inc.
#

"""customer360 · silver_dq -- customer360/04_medallion_data_quality's first silver step for
subscriptions and accounts, with data quality and its trends.

The same SCD2 change-detect as ``silver_split.tfr_subscriptions_scd2`` and
``tfr_accounts_scd2`` -- same names, inputs, outputs and guards -- with a
``DataQuality`` on the open versions each writes (``<t>_valid_raw``): every
current subscription and account as the change-detect left it, before the
cleanse. ``Summary(trends=Trends())`` writes ``<t>_valid_raw_dq_summary`` (a
version per run, each classifier's passed / failed / null counts) and
``<t>_valid_raw_dq_summary_trends`` (those counts folded run by run), so the
live part shows the share of live subscriptions, missing payment methods or
unrated accounts move as the sources change -- and stand still on the versions
where a table got no data.

Both domains are loaded with ``create-data --defects``: the models break and
repair rows on every run that changes subscriptions or accounts, in a share
that moves from run to run, so every check here fails on some rows and its
trend goes up and down.

The checks hold to columns whose values the classifiers read as they are:
strings, integers, timestamps and presence. The amounts are decimals and are
checked for presence only.
"""

from __future__ import annotations

from tabsdatak.api import TableFrameSpec, TableFramesSpec, TablesTrigger, transformer
from tabsdatak.dataquality import (
    DataQuality,
    IsBetween,
    IsIn,
    IsNotNull,
    IsNull,
    IsPositive,
    LinearScale,
    ScaleCategorizer,
    Summary,
    Trends,
)

try:
    from ._logic import LIVE_STATUSES, scd2
except ImportError:
    from _logic import LIVE_STATUSES, scd2

SUBSCRIPTION_STATUSES = {*LIVE_STATUSES, "CANCELED", "EXPIRED", "INCOMPLETE"}
ACCOUNT_TYPES = {"Customer - Direct", "Customer - Channel", "Partner", "Prospect"}


@transformer(
    input_tables=[
        "bronze/subscriptions_bronze@NEW",
        "subscriptions_valid_raw@HEAD",
        "subscriptions_expired_raw@HEAD",
    ],
    output_tables=["subscriptions_valid_raw", "subscriptions_expired_raw"],
    trigger_by=TablesTrigger(tables=["bronze/subscriptions_bronze"]),
    on_tables=[
        DataQuality(
            table="subscriptions_valid_raw",
            classifiers=[
                IsIn([("status", "status_valid")], values=SUBSCRIPTION_STATUSES),
                # the share of subscriptions that bill: the trend churn moves
                IsIn([("status", "status_live")], values=set(LIVE_STATUSES)),
                IsNull([("canceled_at", "not_canceled")]),
                IsPositive([("quantity", "seats_positive")]),
                IsNotNull([("payment_method_id", "payment_method_on_file")]),
                IsNotNull([("total_amount", "total_present")]),
                IsIn([("currency", "currency_known")], values={"USD", "EUR", "GBP"}),
                # seats per subscription, ten buckets of ten
                ScaleCategorizer(
                    [("quantity", "seats_bucket")], scale=LinearScale(0, 100, bins=10)
                ),
            ],
            operators=[Summary(trends=Trends())],
        )
    ],
)
def tfr_subscriptions_scd2(
    bronze: TableFramesSpec, valid: TableFrameSpec, expired: TableFrameSpec
) -> tuple[TableFrameSpec, TableFrameSpec]:
    return scd2(bronze, valid, expired)


@transformer(
    input_tables=[
        "bronze/accounts_bronze@NEW",
        "accounts_valid_raw@HEAD",
        "accounts_expired_raw@HEAD",
    ],
    output_tables=["accounts_valid_raw", "accounts_expired_raw"],
    trigger_by=TablesTrigger(tables=["bronze/accounts_bronze"]),
    on_tables=[
        DataQuality(
            table="accounts_valid_raw",
            classifiers=[
                IsNotNull([("Industry", "industry_present")]),
                IsIn([("Rating", "rating_valid")], values={"Hot", "Warm", "Cold"}),
                IsIn([("Type", "type_valid")], values=ACCOUNT_TYPES),
                IsNotNull([("AnnualRevenue", "revenue_present")]),
                IsBetween([("NumberOfEmployees", "employees_in_range")], min_val=1, max_val=100_000),
                IsNotNull([("BillingCountry", "country_present")]),
            ],
            operators=[Summary(trends=Trends())],
        )
    ],
)
def tfr_accounts_scd2(
    bronze: TableFramesSpec, valid: TableFrameSpec, expired: TableFrameSpec
) -> tuple[TableFrameSpec, TableFrameSpec]:
    return scd2(bronze, valid, expired)
