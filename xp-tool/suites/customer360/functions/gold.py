#
# Copyright 2026 Tabsdata Inc.
#

"""customer360 · gold -- dimensions, facts and marts, the two models joined on the
Salesforce account id.

Dimensions
  dim_customer           Type 1: a finance customer and its Salesforce account
                         (industry, type, owner, rating, size), one row each.
  dim_customer_history   Type 2: every version of a finance customer.
  dim_account_history    Type 2: every version of a Salesforce account.
  dim_plan               Type 1: a plan, its current list price and how many
                         months a billing period is.
  dim_payment_method     Type 1.
Facts
  fct_subscription_mrr   a subscription's current state: status, seats, MRR and
                         ARR (live subscriptions only count).
  fct_subscription_events
                         a billing event, with the customer, account and plan.
  fct_usage_daily        an account's usage on a day against the seats finance
                         bills it for -- cumulative, each run adding its days.
  fct_pipeline           an opportunity, its weighted amount and the account's
                         current ARR.
Marts
  mart_account_360       per account: ARR, open and weighted pipeline, last
                         week's utilisation, a churn risk and an expansion
                         signal.
  mart_revenue_by_industry
                         ARR and live subscriptions by industry and plan.

Every table here but fct_usage_daily is rebuilt whole each run from the silver
state, so a CDC delete, a reset or a closed version is reflected as it is.
fct_usage_daily adds the new days to its prior state, one row per account and
day, and returns that state when no day arrived: a ``None`` would reach the Snowflake subscriber as no table.
A function returns ``None`` only before both sources have loaded, and the suite
registers this layer after they have.
"""

from __future__ import annotations

from datetime import timedelta

import tabsdatak.tableframe.datatypes as td
from tabsdatak._medallion.gold.dim import build_type1_dim, build_type2_dim
from tabsdatak.api import TableFrameSpec, TableFramesSpec, TablesTrigger, transformer
from tabsdatak.tableframe import TableFrame
from tabsdatak.tableframe.functions import col, concat, lit

try:
    from ._logic import LIVE_STATUSES, is_empty, present
except ImportError:
    from _logic import LIVE_STATUSES, is_empty, present

ACCOUNT_ATTRS = {
    "Id": "salesforce_account_id",
    "Name": "account_name",
    "Industry": "account_industry",
    "Type": "account_type",
    "AnnualRevenue": "account_annual_revenue",
    "NumberOfEmployees": "account_employees",
    "BillingState": "account_billing_state",
    "BillingCountry": "account_billing_country",
    "OwnerName": "account_owner",
    "Rating": "account_rating",
}
# How many months one billing interval is: MRR is a period's total over it.
_MONTHS = {"DAY": 1 / 30, "WEEK": 7 / 30, "MONTH": 1.0, "YEAR": 12.0}


def _date_sk(column: str) -> object:
    """YYYYMMDD as an integer, the date key build_fact derives the same way."""
    c = col(column)
    return (
        c.dt.year().cast(td.Int32) * 10000
        + c.dt.month().cast(td.Int32) * 100
        + c.dt.day().cast(td.Int32)
    )


def _accounts(accounts: TableFrame) -> TableFrame:
    return accounts.select(list(ACCOUNT_ATTRS)).rename(ACCOUNT_ATTRS)


def _scalar(tf: TableFrame) -> object:
    return tf._to_polars_df().item()


# --- dimensions --------------------------------------------------------------


@transformer(
    input_tables=["silver/customers_valid_silver", "silver/accounts_valid_silver"],
    output_tables=["dim_customer"],
)
def tfr_dim_customer(customers: TableFrameSpec, accounts: TableFrameSpec) -> TableFrameSpec:
    if customers is None or accounts is None:
        return None
    return build_type1_dim(customers).join(
        _accounts(accounts), on="salesforce_account_id", how="left"
    )


@transformer(
    input_tables=[
        "dim_customer_history@HEAD",
        "silver/customers_expired_silver@NEW",
        "silver/customers_valid_silver@HEAD",
    ],
    output_tables=["dim_customer_history"],
    trigger_by=TablesTrigger(tables=["silver/customers_valid_silver"]),
)
def tfr_dim_customer_history(
    history: TableFrameSpec, expired: TableFramesSpec, valid: TableFrameSpec
) -> TableFrameSpec:
    return None if valid is None else build_type2_dim(history, present(expired), valid)


@transformer(
    input_tables=[
        "dim_account_history@HEAD",
        "silver/accounts_expired_silver@NEW",
        "silver/accounts_valid_silver@HEAD",
    ],
    output_tables=["dim_account_history"],
    trigger_by=TablesTrigger(tables=["silver/accounts_valid_silver"]),
)
def tfr_dim_account_history(
    history: TableFrameSpec, expired: TableFramesSpec, valid: TableFrameSpec
) -> TableFrameSpec:
    return None if valid is None else build_type2_dim(history, present(expired), valid)


@transformer(
    input_tables=["silver/plans_current", "silver/prices_current"],
    output_tables=["dim_plan"],
)
def tfr_dim_plan(plans: TableFrameSpec, prices: TableFrameSpec) -> TableFrameSpec:
    if plans is None or prices is None:
        return None
    months = TableFrame.from_dict(
        {"billing_interval": list(_MONTHS), "months_per_interval": list(_MONTHS.values())}
    )
    price = prices.filter(col("effective_to").is_null()).select(
        "plan_id", "price_id", "currency", col("amount").cast(td.Float64).alias("list_amount")
    )
    return (
        build_type1_dim(plans)
        .join(price, on="plan_id", how="left")
        .join(months, on="billing_interval", how="left")
        .with_columns(
            (col("months_per_interval") * col("billing_interval_count").cast(td.Float64)).alias(
                "months_per_period"
            )
        )
        .drop(["months_per_interval"])
    )


@transformer(
    input_tables=["silver/payment_methods_current"],
    output_tables=["dim_payment_method"],
)
def tfr_dim_payment_method(payment_methods: TableFrameSpec) -> TableFrameSpec:
    return build_type1_dim(payment_methods)


# --- facts -------------------------------------------------------------------


@transformer(
    input_tables=["silver/subscriptions_valid_silver", "silver/customers_valid_silver", "dim_plan"],
    output_tables=["fct_subscription_mrr"],
)
def tfr_fct_subscription_mrr(
    subscriptions: TableFrameSpec, customers: TableFrameSpec, plans: TableFrameSpec
) -> TableFrameSpec:
    if subscriptions is None or customers is None or plans is None:
        return None
    is_live = col("status").is_in(LIVE_STATUSES)
    mrr = col("total_amount").cast(td.Float64) / col("months_per_period")
    return (
        subscriptions.select(
            "subscription_id",
            "customer_id",
            "plan_id",
            "status",
            "quantity",
            "currency",
            "total_amount",
            "started_at",
            "current_period_end",
            "canceled_at",
            "ended_at",
            col("@td.medallion.valid_from").alias("state_since"),
        )
        .join(customers.select("customer_id", "salesforce_account_id"), on="customer_id", how="left")
        .join(plans.select("plan_id", "plan_code", "months_per_period"), on="plan_id", how="left")
        .with_columns(
            is_live.alias("is_live"),
            (mrr * is_live.cast(td.Float64)).alias("mrr"),
            (mrr * is_live.cast(td.Float64) * 12.0).alias("arr"),
        )
        .drop(["months_per_period"])
    )


@transformer(
    input_tables=[
        "silver/events_current",
        "silver/subscriptions_valid_silver",
        "silver/customers_valid_silver",
        "dim_plan",
    ],
    output_tables=["fct_subscription_events"],
)
def tfr_fct_subscription_events(
    events: TableFrameSpec,
    subscriptions: TableFrameSpec,
    customers: TableFrameSpec,
    plans: TableFrameSpec,
) -> TableFrameSpec:
    if events is None or subscriptions is None or customers is None or plans is None:
        return None
    return (
        events.select(
            "event_id",
            "subscription_id",
            "event_type",
            "from_status",
            "to_status",
            "occurred_at",
            "actor",
        )
        .join(subscriptions.select("subscription_id", "customer_id", "plan_id"), on="subscription_id", how="left")
        .join(customers.select("customer_id", "salesforce_account_id"), on="customer_id", how="left")
        .join(plans.select("plan_id", "plan_code"), on="plan_id", how="left")
        .with_columns(_date_sk("occurred_at").alias("date_sk"))
    )


@transformer(
    input_tables=[
        "silver/usage_silver@NEW",
        "fct_usage_daily@HEAD",
        "silver/customers_valid_silver",
        "silver/subscriptions_valid_silver",
    ],
    output_tables=["fct_usage_daily"],
    trigger_by=TablesTrigger(tables=["silver/usage_silver"]),
)
def tfr_fct_usage_daily(
    usage: TableFramesSpec,
    head: TableFrameSpec,
    customers: TableFrameSpec,
    subscriptions: TableFrameSpec,
) -> TableFrameSpec:
    frames = [f for f in present(usage) if not is_empty(f)]
    if not frames or customers is None or subscriptions is None:
        return head
    # The seats finance bills each customer for now: its one live subscription.
    paid = subscriptions.filter(col("status").is_in(LIVE_STATUSES)).select(
        "customer_id", col("quantity").alias("paid_seats")
    )
    added = (
        concat(frames, how="diagonal_relaxed")
        .select(
            col("AccountId").alias("salesforce_account_id"),
            col("UsageDate").alias("usage_date"),
            col("PlanCode").alias("plan_code"),
            col("LicensedSeats").alias("licensed_seats"),
            col("ActiveUsers").alias("active_users"),
            col("ApiCalls").alias("api_calls"),
            col("StorageGb").cast(td.Float64).alias("storage_gb"),
        )
        .join(customers.select("customer_id", "salesforce_account_id"), on="salesforce_account_id", how="left")
        .join(paid, on="customer_id", how="left")
        .with_columns(
            (col("active_users").cast(td.Float64) / col("licensed_seats").cast(td.Float64)).alias(
                "utilisation"
            ),
            (col("active_users") - col("paid_seats")).alias("seats_over_paid"),
            _date_sk("usage_date").alias("date_sk"),
        )
    )
    # Keyed on (account, day), the last arrival winning: a fire may be handed a
    # usage version an earlier one already added (a run that published no new
    # file was seen to hand the last one over again), and a day counted twice
    # would double its account's usage.
    rows = added if head is None else concat([head, added], how="diagonal_relaxed")
    return rows.unique(subset=["salesforce_account_id", "usage_date"], keep="last")


def _arr_by_account(mrr: TableFrame) -> TableFrame:
    return (
        mrr.filter(col("is_live"))
        .group_by("salesforce_account_id")
        .agg(
            col("arr").sum().alias("arr"),
            col("plan_code").first().alias("plan_code"),
            col("status").first().alias("subscription_status"),
        )
    )


@transformer(
    input_tables=["silver/opportunities_current", "dim_customer", "fct_subscription_mrr"],
    output_tables=["fct_pipeline"],
)
def tfr_fct_pipeline(
    opportunities: TableFrameSpec, customers: TableFrameSpec, mrr: TableFrameSpec
) -> TableFrameSpec:
    if opportunities is None or customers is None or mrr is None:
        return None
    return (
        opportunities.select(
            col("Id").alias("opportunity_id"),
            col("AccountId").alias("salesforce_account_id"),
            col("Name").alias("opportunity_name"),
            col("Type").alias("opportunity_type"),
            col("StageName").alias("stage"),
            col("Probability").alias("probability"),
            col("PlanCode").alias("plan_code"),
            col("Quantity").alias("quantity"),
            col("Amount").cast(td.Float64).alias("amount"),
            col("CloseDate").alias("close_date"),
            col("IsClosed").alias("is_closed"),
            col("IsWon").alias("is_won"),
            col("OwnerName").alias("owner"),
        )
        .with_columns(
            (col("amount") * col("probability").cast(td.Float64) / 100.0).alias("weighted_amount"),
            _date_sk("close_date").alias("close_date_sk"),
        )
        .join(
            customers.select("salesforce_account_id", "customer_id", "account_industry"),
            on="salesforce_account_id",
            how="left",
        )
        .join(
            _arr_by_account(mrr).select("salesforce_account_id", col("arr").alias("account_arr")),
            on="salesforce_account_id",
            how="left",
        )
    )


# --- marts -------------------------------------------------------------------


@transformer(
    input_tables=["dim_customer", "fct_subscription_mrr", "fct_pipeline", "fct_usage_daily"],
    output_tables=["mart_account_360"],
)
def tfr_mart_account_360(
    customers: TableFrameSpec,
    mrr: TableFrameSpec,
    pipeline: TableFrameSpec,
    usage: TableFrameSpec,
) -> TableFrameSpec:
    if customers is None or mrr is None or pipeline is None or usage is None:
        return None
    open_pipe = (
        pipeline.filter(~col("is_closed"))
        .group_by("salesforce_account_id")
        .agg(
            col("amount").sum().alias("open_pipeline"),
            col("weighted_amount").sum().alias("weighted_pipeline"),
            col("opportunity_id").count().alias("open_opportunities"),
        )
    )
    last_day = _scalar(usage.select(col("usage_date").max()))
    week = (
        usage.filter(col("usage_date") > lit(last_day - timedelta(days=7)))
        .group_by("salesforce_account_id")
        .agg(
            col("utilisation").mean().alias("utilisation_7d"),
            col("seats_over_paid").max().alias("max_seats_over_paid_7d"),
        )
    )
    out = (
        customers.select(
            "salesforce_account_id",
            "customer_id",
            "account_name",
            "account_industry",
            "account_type",
            "account_owner",
            "account_rating",
        )
        .join(_arr_by_account(mrr), on="salesforce_account_id", how="left")
        .join(open_pipe, on="salesforce_account_id", how="left")
        .join(week, on="salesforce_account_id", how="left")
        .with_columns(
            col("arr").fill_null(0.0),
            col("open_pipeline").fill_null(0.0),
            col("weighted_pipeline").fill_null(0.0),
            col("open_opportunities").fill_null(0),
        )
    )
    # An account with no live subscription or no usage has nulls here: no
    # signal, rather than an unknown one.
    past_due = (col("subscription_status") == "PAST_DUE").fill_null(False)
    idle = (col("utilisation_7d") < 0.4).fill_null(False)
    over = (col("max_seats_over_paid_7d") > 0).fill_null(False)
    return out.with_columns(
        (past_due | idle).alias("churn_risk"),
        (over | (col("open_pipeline") > 0.0)).alias("expansion_signal"),
    )


@transformer(
    input_tables=["fct_subscription_mrr", "dim_customer"],
    output_tables=["mart_revenue_by_industry"],
)
def tfr_mart_revenue_by_industry(mrr: TableFrameSpec, customers: TableFrameSpec) -> TableFrameSpec:
    if mrr is None or customers is None:
        return None
    return (
        mrr.filter(col("is_live"))
        .join(customers.select("customer_id", "account_industry"), on="customer_id", how="left")
        .group_by("account_industry", "plan_code")
        .agg(
            col("arr").sum().alias("arr"),
            col("mrr").sum().alias("mrr"),
            col("subscription_id").count().alias("live_subscriptions"),
        )
        .sort("account_industry", "plan_code")
    )
