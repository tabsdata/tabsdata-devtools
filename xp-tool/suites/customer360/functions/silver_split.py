#
# Copyright 2026 Tabsdata Inc.
#

"""customer360 · silver_split -- customer360/02_medallion_per_table's silver, one transformer per entity.

The same change-detect and cleanse as ``silver.py``, the same tables, but a
function never holds two entities that do not meet in it: each SCD1 entity gets
a change-detect and a cleanse of its own, and so does each SCD2 entity, whose
valid and expired sides stay together (one fold writes both). The guards are
``silver.py``'s: a state table with no new rows returns its prior state, a
delta returns ``None``.

Usage silver is already one function; customer360/02_medallion_per_table registers it from
``silver.py``.
"""

from __future__ import annotations

from tabsdatak.api import TableFrameSpec, TableFramesSpec, TablesTrigger, transformer

try:
    from ._logic import scd1, scd2
    from .silver import _cleanse_scd1, _cleanse_scd2
except ImportError:
    from _logic import scd1, scd2
    from silver import _cleanse_scd1, _cleanse_scd2


# --- SCD1 change-detect ------------------------------------------------------


@transformer(
    input_tables=["bronze/plans_bronze@NEW", "plans_scd1_raw@HEAD"],
    output_tables=["plans_scd1_raw"],
    trigger_by=TablesTrigger(tables=["bronze/plans_bronze"]),
)
def tfr_plans_scd1(bronze: TableFramesSpec, head: TableFrameSpec) -> TableFrameSpec:
    return scd1(bronze, head)


@transformer(
    input_tables=["bronze/prices_bronze@NEW", "prices_scd1_raw@HEAD"],
    output_tables=["prices_scd1_raw"],
    trigger_by=TablesTrigger(tables=["bronze/prices_bronze"]),
)
def tfr_prices_scd1(bronze: TableFramesSpec, head: TableFrameSpec) -> TableFrameSpec:
    return scd1(bronze, head)


@transformer(
    input_tables=["bronze/payment_methods_bronze@NEW", "payment_methods_scd1_raw@HEAD"],
    output_tables=["payment_methods_scd1_raw"],
    trigger_by=TablesTrigger(tables=["bronze/payment_methods_bronze"]),
)
def tfr_payment_methods_scd1(
    bronze: TableFramesSpec, head: TableFrameSpec
) -> TableFrameSpec:
    return scd1(bronze, head)


@transformer(
    input_tables=["bronze/events_bronze@NEW", "events_scd1_raw@HEAD"],
    output_tables=["events_scd1_raw"],
    trigger_by=TablesTrigger(tables=["bronze/events_bronze"]),
)
def tfr_events_scd1(bronze: TableFramesSpec, head: TableFrameSpec) -> TableFrameSpec:
    return scd1(bronze, head)


@transformer(
    input_tables=["bronze/opportunities_bronze@NEW", "opportunities_scd1_raw@HEAD"],
    output_tables=["opportunities_scd1_raw"],
    trigger_by=TablesTrigger(tables=["bronze/opportunities_bronze"]),
)
def tfr_opportunities_scd1(
    bronze: TableFramesSpec, head: TableFrameSpec
) -> TableFrameSpec:
    return scd1(bronze, head)


# --- SCD1 cleanse ------------------------------------------------------------


@transformer(input_tables=["plans_scd1_raw@HEAD"], output_tables=["plans_current"])
def tfr_plans_current(raw: TableFrameSpec) -> TableFrameSpec:
    return _cleanse_scd1(raw)


@transformer(input_tables=["prices_scd1_raw@HEAD"], output_tables=["prices_current"])
def tfr_prices_current(raw: TableFrameSpec) -> TableFrameSpec:
    return _cleanse_scd1(raw)


@transformer(
    input_tables=["payment_methods_scd1_raw@HEAD"],
    output_tables=["payment_methods_current"],
)
def tfr_payment_methods_current(raw: TableFrameSpec) -> TableFrameSpec:
    return _cleanse_scd1(raw)


@transformer(input_tables=["events_scd1_raw@HEAD"], output_tables=["events_current"])
def tfr_events_current(raw: TableFrameSpec) -> TableFrameSpec:
    return _cleanse_scd1(raw)


@transformer(
    input_tables=["opportunities_scd1_raw@HEAD"],
    output_tables=["opportunities_current"],
)
def tfr_opportunities_current(raw: TableFrameSpec) -> TableFrameSpec:
    return _cleanse_scd1(raw)


# --- SCD2 change-detect ------------------------------------------------------


@transformer(
    input_tables=[
        "bronze/customers_bronze@NEW",
        "customers_valid_raw@HEAD",
        "customers_expired_raw@HEAD",
    ],
    output_tables=["customers_valid_raw", "customers_expired_raw"],
    trigger_by=TablesTrigger(tables=["bronze/customers_bronze"]),
)
def tfr_customers_scd2(
    bronze: TableFramesSpec, valid: TableFrameSpec, expired: TableFrameSpec
) -> tuple[TableFrameSpec, TableFrameSpec]:
    return scd2(bronze, valid, expired)


@transformer(
    input_tables=[
        "bronze/subscriptions_bronze@NEW",
        "subscriptions_valid_raw@HEAD",
        "subscriptions_expired_raw@HEAD",
    ],
    output_tables=["subscriptions_valid_raw", "subscriptions_expired_raw"],
    trigger_by=TablesTrigger(tables=["bronze/subscriptions_bronze"]),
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
)
def tfr_accounts_scd2(
    bronze: TableFramesSpec, valid: TableFrameSpec, expired: TableFrameSpec
) -> tuple[TableFrameSpec, TableFrameSpec]:
    return scd2(bronze, valid, expired)


# --- SCD2 cleanse ------------------------------------------------------------


@transformer(
    input_tables=["customers_valid_raw@HEAD", "customers_expired_raw@NEW"],
    output_tables=["customers_valid_silver", "customers_expired_silver"],
    trigger_by=TablesTrigger(tables=["customers_valid_raw"]),
)
def tfr_customers_cleanse(
    valid: TableFrameSpec, expired: TableFramesSpec
) -> tuple[TableFrameSpec, TableFrameSpec]:
    return _cleanse_scd2(valid, expired)


@transformer(
    input_tables=["subscriptions_valid_raw@HEAD", "subscriptions_expired_raw@NEW"],
    output_tables=["subscriptions_valid_silver", "subscriptions_expired_silver"],
    trigger_by=TablesTrigger(tables=["subscriptions_valid_raw"]),
)
def tfr_subscriptions_cleanse(
    valid: TableFrameSpec, expired: TableFramesSpec
) -> tuple[TableFrameSpec, TableFrameSpec]:
    return _cleanse_scd2(valid, expired)


@transformer(
    input_tables=["accounts_valid_raw@HEAD", "accounts_expired_raw@NEW"],
    output_tables=["accounts_valid_silver", "accounts_expired_silver"],
    trigger_by=TablesTrigger(tables=["accounts_valid_raw"]),
)
def tfr_accounts_cleanse(
    valid: TableFrameSpec, expired: TableFramesSpec
) -> tuple[TableFrameSpec, TableFrameSpec]:
    return _cleanse_scd2(valid, expired)
