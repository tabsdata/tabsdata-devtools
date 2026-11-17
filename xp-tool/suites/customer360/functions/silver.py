#
# Copyright 2026 Tabsdata Inc.
#

"""customer360 · silver -- current state and history, cleansed of the bronze
bookkeeping.

SCD2 (the entities whose history the gold dimensions keep): finance customers
and subscriptions, revops accounts. Change-detect folds the bronze rows into
``<t>_valid_raw`` (every open version, replaced each fire) and
``<t>_expired_raw`` (the versions this fire closed, a delta); the cleanse drops
the bronze metadata into ``<t>_valid_silver`` and ``<t>_expired_silver``.

SCD1 (current state only): finance plans, prices, payment methods and
subscription events, revops opportunities -- ``<t>_scd1_raw``, then
``<t>_current``.

Append-only: usage, deduplicated on (account, day) -- each version holds the
rows that fire added.

The cleanse reads the raw state at @HEAD and the expired deltas at @NEW: a
state read at @NEW would hand over every version since the last fire, several
full states at once.
"""

from __future__ import annotations

from tabsdatak._medallion.silver.append_only import build_append_only_silver
from tabsdatak._medallion.silver.scd import (
    build_scd1_silver_cleanse,
    build_scd2_silver_cleanse,
)
from tabsdatak.api import TableFrameSpec, TableFramesSpec, TablesTrigger, transformer

try:
    from ._logic import present, scd1, scd2
except ImportError:
    from _logic import present, scd1, scd2

FIN_SCD1 = ["plans", "prices", "payment_methods", "events"]
FIN_SCD2 = ["customers", "subscriptions"]


def _cleanse_scd1(raw: TableFrameSpec) -> TableFrameSpec:
    return None if raw is None else build_scd1_silver_cleanse(scd1_raw=[raw])


def _cleanse_scd2(
    valid: TableFrameSpec, expired: TableFramesSpec
) -> tuple[TableFrameSpec, TableFrameSpec]:
    if valid is None:
        return None, None
    # No version closed since the last fire: the expired side gets no new
    # version (the helper takes a list it can concat, so it gets the valid one).
    deltas = present(expired)
    valid_out, expired_out = build_scd2_silver_cleanse(
        valid_raw=[valid], expired_raw=deltas or [valid]
    )
    return valid_out, expired_out if deltas else None


# --- finance, SCD1 -----------------------------------------------------------


@transformer(
    input_tables=[f"bronze/{t}_bronze@NEW" for t in FIN_SCD1]
    + [f"{t}_scd1_raw@HEAD" for t in FIN_SCD1],
    output_tables=[f"{t}_scd1_raw" for t in FIN_SCD1],
    trigger_by=TablesTrigger(tables=[f"bronze/{t}_bronze" for t in FIN_SCD1]),
)
def tfr_fin_scd1(
    plans: TableFramesSpec,
    prices: TableFramesSpec,
    payment_methods: TableFramesSpec,
    events: TableFramesSpec,
    plans_head: TableFrameSpec,
    prices_head: TableFrameSpec,
    payment_methods_head: TableFrameSpec,
    events_head: TableFrameSpec,
) -> tuple[TableFrameSpec, TableFrameSpec, TableFrameSpec, TableFrameSpec]:
    return (
        scd1(plans, plans_head),
        scd1(prices, prices_head),
        scd1(payment_methods, payment_methods_head),
        scd1(events, events_head),
    )


@transformer(
    input_tables=[f"{t}_scd1_raw@HEAD" for t in FIN_SCD1],
    output_tables=[f"{t}_current" for t in FIN_SCD1],
    trigger_by=TablesTrigger(tables=[f"{t}_scd1_raw" for t in FIN_SCD1]),
)
def tfr_fin_scd1_cleanse(
    plans: TableFrameSpec,
    prices: TableFrameSpec,
    payment_methods: TableFrameSpec,
    events: TableFrameSpec,
) -> tuple[TableFrameSpec, TableFrameSpec, TableFrameSpec, TableFrameSpec]:
    return tuple(_cleanse_scd1(raw) for raw in (plans, prices, payment_methods, events))


# --- finance, SCD2 -----------------------------------------------------------


@transformer(
    input_tables=[f"bronze/{t}_bronze@NEW" for t in FIN_SCD2]
    + [f"{t}_{kind}_raw@HEAD" for t in FIN_SCD2 for kind in ("valid", "expired")],
    output_tables=[f"{t}_{kind}_raw" for t in FIN_SCD2 for kind in ("valid", "expired")],
    trigger_by=TablesTrigger(tables=[f"bronze/{t}_bronze" for t in FIN_SCD2]),
)
def tfr_fin_scd2(
    customers: TableFramesSpec,
    subscriptions: TableFramesSpec,
    customers_valid: TableFrameSpec,
    customers_expired: TableFrameSpec,
    subscriptions_valid: TableFrameSpec,
    subscriptions_expired: TableFrameSpec,
) -> tuple[TableFrameSpec, TableFrameSpec, TableFrameSpec, TableFrameSpec]:
    return (
        *scd2(customers, customers_valid, customers_expired),
        *scd2(subscriptions, subscriptions_valid, subscriptions_expired),
    )


@transformer(
    input_tables=[
        "customers_valid_raw@HEAD",
        "customers_expired_raw@NEW",
        "subscriptions_valid_raw@HEAD",
        "subscriptions_expired_raw@NEW",
    ],
    output_tables=[
        "customers_valid_silver",
        "customers_expired_silver",
        "subscriptions_valid_silver",
        "subscriptions_expired_silver",
    ],
    trigger_by=TablesTrigger(tables=["customers_valid_raw", "subscriptions_valid_raw"]),
)
def tfr_fin_scd2_cleanse(
    customers_valid: TableFrameSpec,
    customers_expired: TableFramesSpec,
    subscriptions_valid: TableFrameSpec,
    subscriptions_expired: TableFramesSpec,
) -> tuple[TableFrameSpec, TableFrameSpec, TableFrameSpec, TableFrameSpec]:
    return (
        *_cleanse_scd2(customers_valid, customers_expired),
        *_cleanse_scd2(subscriptions_valid, subscriptions_expired),
    )


# --- revops ------------------------------------------------------------------


@transformer(
    input_tables=[
        "bronze/accounts_bronze@NEW",
        "bronze/opportunities_bronze@NEW",
        "accounts_valid_raw@HEAD",
        "accounts_expired_raw@HEAD",
        "opportunities_scd1_raw@HEAD",
    ],
    output_tables=["accounts_valid_raw", "accounts_expired_raw", "opportunities_scd1_raw"],
    trigger_by=TablesTrigger(tables=["bronze/accounts_bronze", "bronze/opportunities_bronze"]),
)
def tfr_revops_scd(
    accounts: TableFramesSpec,
    opportunities: TableFramesSpec,
    accounts_valid: TableFrameSpec,
    accounts_expired: TableFrameSpec,
    opportunities_head: TableFrameSpec,
) -> tuple[TableFrameSpec, TableFrameSpec, TableFrameSpec]:
    return (
        *scd2(accounts, accounts_valid, accounts_expired),
        scd1(opportunities, opportunities_head),
    )


@transformer(
    input_tables=[
        "accounts_valid_raw@HEAD",
        "accounts_expired_raw@NEW",
        "opportunities_scd1_raw@HEAD",
    ],
    output_tables=["accounts_valid_silver", "accounts_expired_silver", "opportunities_current"],
    trigger_by=TablesTrigger(tables=["accounts_valid_raw", "opportunities_scd1_raw"]),
)
def tfr_revops_cleanse(
    accounts_valid: TableFrameSpec,
    accounts_expired: TableFramesSpec,
    opportunities: TableFrameSpec,
) -> tuple[TableFrameSpec, TableFrameSpec, TableFrameSpec]:
    return (*_cleanse_scd2(accounts_valid, accounts_expired), _cleanse_scd1(opportunities))


@transformer(
    input_tables=["bronze/usage_bronze@NEW", "usage_silver@HEAD"],
    output_tables=["usage_silver"],
    trigger_by=TablesTrigger(tables=["bronze/usage_bronze"]),
)
def tfr_usage_silver(bronze: TableFramesSpec, head: TableFrameSpec) -> TableFrameSpec:
    frames = present(bronze)
    if not frames:
        return None
    return build_append_only_silver(bronze_new=frames, silver_head=head)
