#
# Copyright 2026 Tabsdata Inc.
#

"""orders_lifecycle -- twelve runs of an orders feed that change schema, publish
empty and unchanged versions, carry data quality with its trend, and fail.

    orders_src    orders_feed   -> orders (+ orders_dq_summary, orders_dq_summary_trends)
    orders_ops    orders_daily  <- orders_src/orders
                                -> orders_clean (+ orders_clean_dq_summary), status_totals
    orders_audit  orders_audit  <- orders_src/orders
                                -> orders_audit_log; raises on a discount past 100%

``_orders_plan`` says what each run does: its rows, its schema, its defects and
whether the audit refuses it. A ``DataGenSrc`` hands each trigger the next run's
rows, every one carrying ``run``, and the publisher shapes them as that run's
schema. The audit has a collection of its own, so its failure stalls its own
transaction and not the publisher's or the daily one: a failed run still leaves
orders and its summaries committed.

No system: DataGenSrc in, nothing out.
"""

from __future__ import annotations

import polars as pl
import tabsdatak.tableframe.datatypes as td_types
from tabsdatak.api import TableFrameSpec, publisher, transformer
from tabsdatak.conn.dev import Data, DataGenSrc
from tabsdatak.dataquality import (
    DataQuality,
    IsBetween,
    IsIn,
    IsNotNull,
    IsPositive,
    LinearScale,
    Matches,
    ScaleCategorizer,
    Summary,
    Trends,
)
from tabsdatak.tableframe.functions import col, lit, when

try:
    from . import _orders_plan as plan
except ImportError:
    import _orders_plan as plan

_SCHEMA = {
    "run": pl.Int64,
    "order_id": pl.Int64,
    "customer": pl.String,
    "amount": pl.Int64,
    "status": pl.String,
    "discount_pct": pl.Int64,
    "created": pl.Date,
    "channel": pl.String,
}


def source() -> pl.DataFrame:
    """Every run's rows, oldest first, amounts in cents."""
    return pl.DataFrame(
        plan.all_rows(), schema=[(c, _SCHEMA[c]) for c in plan.COLUMNS], orient="row"
    )


def run_of(frame: TableFrameSpec) -> int | None:
    """The run a frame of orders belongs to; None for a frame with no rows."""
    top = frame.max_for("run") if frame is not None else None
    return int(top["run"]) if top and top.get("run") is not None else None


@publisher(
    source=DataGenSrc(data=[Data(source(), chunk_size=plan.ROWS)]),
    output_tables=["orders"],
    on_tables=[
        DataQuality(
            table="orders",
            classifiers=[
                IsNotNull([("customer", plan.CUSTOMER_PRESENT)]),
                Matches(
                    [("customer", plan.CUSTOMER_EMAIL_VALID)], pattern=plan.EMAIL_REGEX
                ),
                IsIn([("status", plan.STATUS_VALID)], values=set(plan.STATUSES)),
                IsPositive([("amount", plan.AMOUNT_POSITIVE)]),
                IsBetween(
                    [("discount_pct", plan.DISCOUNT_IN_RANGE)],
                    min_val=0,
                    max_val=plan.MAX_DISCOUNT,
                ),
            ],
            operators=[Summary(trends=Trends())],
        )
    ],
)
def orders_feed(orders: TableFrameSpec) -> TableFrameSpec:
    run = run_of(orders)
    if run is None:
        # Past the twelfth run the source is spent: an empty frame, as it came.
        return orders
    if run in plan.NONE_RUNS:
        return None
    if run < plan.CHANNEL_FROM:
        orders = orders.drop("channel")
    if run >= plan.DOLLARS_FROM:
        orders = orders.with_columns(
            (col("amount").cast(td_types.Float64) / 100.0).alias("amount")
        )
    if run >= plan.NO_CREATED_FROM:
        orders = orders.drop("created")
    if run in plan.EMPTY_RUNS:
        orders = orders.clear()
    return orders


@transformer(
    input_tables=["orders_src/orders"],
    output_tables=["orders_clean", "status_totals"],
    on_tables=[
        DataQuality(
            table="orders_clean",
            classifiers=[
                # what clean orders are worth: $0-$250 in $25 buckets
                ScaleCategorizer(
                    [("amount_usd", plan.CATEGORIZERS[0])],
                    scale=LinearScale(0, 250, bins=10),
                ),
                # how deep the discounts go: 0-100% in 10% buckets
                ScaleCategorizer(
                    [("discount_pct", plan.CATEGORIZERS[1])],
                    scale=LinearScale(0, 100, bins=10),
                ),
            ],
            operators=[Summary()],
        )
    ],
)
def orders_daily(orders: TableFrameSpec) -> tuple[TableFrameSpec, TableFrameSpec]:
    if orders is None:
        return None, None
    # Dollars whatever the run's schema: cents until DOLLARS_FROM. A frame keeps
    # the columns it came with, so the schema changes flow into orders_clean.
    amount = col("amount").cast(td_types.Float64)
    clean = orders.filter(
        col("customer").is_not_null()
        & col("status").is_in(list(plan.STATUSES))
        & (col("amount") > 0)
        & col("discount_pct").is_between(0, plan.MAX_DISCOUNT)
    ).with_columns(
        when(col("run") < lit(plan.DOLLARS_FROM))
        .then(amount / 100.0)
        .otherwise(amount)
        .alias("amount_usd")
    )
    totals = clean.group_by("run", "status").agg(
        col("order_id").count().alias("orders"),
        col("amount_usd").sum().alias("amount_usd"),
    )
    return clean, totals


@transformer(
    input_tables=["orders_src/orders"],
    output_tables=["orders_audit_log"],
)
def orders_audit(orders: TableFrameSpec) -> TableFrameSpec:
    if orders is None:
        return None
    top = orders.max_for("discount_pct")
    if (
        top
        and top.get("discount_pct") is not None
        and int(top["discount_pct"]) > plan.MAX_DISCOUNT
    ):
        raise ValueError(
            f"run {run_of(orders)}: discount_pct {top['discount_pct']} is past {plan.MAX_DISCOUNT}%; "
            "refusing to audit the run"
        )
    return orders.group_by("run").agg(
        col("order_id").count().alias("orders"),
        col("discount_pct").max().alias("max_discount_pct"),
    )
