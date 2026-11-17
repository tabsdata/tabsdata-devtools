#
# Copyright 2026 Tabsdata Inc.
#

"""customer360 · to_snowflake_model -- customer360/05_medallion_model_publish's Snowflake
delivery: the whole gold model, dimensions, facts and marts, in one subscriber.

The tables are one model: a fact's keys point into the dimensions and the marts
add up the facts, so a reader wants them all from the same version. One function
writes them all, on one connection, every time any of them changes.
``to_snowflake.py`` has one subscriber per table, so a reader can see a new fact
next to an old dimension.

All or nothing. The destination takes a frame for every table it writes or
none at all: a subscriber that returns ``None`` for every slot writes nothing,
and one that returns ``None`` for some fails its transaction. So until every
gold table exists (gold's finance side builds before its revops side), and
whenever a plan hands one over as ``None``, this returns ``None`` for all of
them, and the warehouse keeps the last complete model.

Not atomic in Snowflake: the connector truncates and copies one table after
another, with no transaction around them, so a reader can still catch the
model halfway through a write. A destination that wrapped the write in one
transaction would make it atomic. Every table is still replaced at every
version and tidied as in ``to_snowflake.py``.
"""

from __future__ import annotations

from tabsdatak.api import TableFrameSpec, subscriber
from tabsdatak.conn.snowflake import SnowflakeDest

try:
    from .to_snowflake import GOLD_TABLES, _tidy
except ImportError:
    from to_snowflake import GOLD_TABLES, _tidy


@subscriber(
    # Upper case: Snowflake folds an unquoted name to upper case (to_snowflake.py).
    destination=SnowflakeDest(tables=[t.upper() for t in GOLD_TABLES], if_table_exists="replace"),
    input_tables=[f"gold/{t}" for t in GOLD_TABLES],
)
def publish_customer360_model(
    dim_customer: TableFrameSpec,
    dim_customer_history: TableFrameSpec,
    dim_account_history: TableFrameSpec,
    dim_plan: TableFrameSpec,
    dim_payment_method: TableFrameSpec,
    fct_subscription_mrr: TableFrameSpec,
    fct_subscription_events: TableFrameSpec,
    fct_usage_daily: TableFrameSpec,
    fct_pipeline: TableFrameSpec,
    mart_account_360: TableFrameSpec,
    mart_revenue_by_industry: TableFrameSpec,
) -> tuple[
    # One per slot: the decorator refuses a variable-length tuple[..., ...].
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
]:
    model = (
        dim_customer,
        dim_customer_history,
        dim_account_history,
        dim_plan,
        dim_payment_method,
        fct_subscription_mrr,
        fct_subscription_events,
        fct_usage_daily,
        fct_pipeline,
        mart_account_360,
        mart_revenue_by_industry,
    )
    if any(t is None for t in model):
        return (None,) * len(model)
    return tuple(_tidy(t) for t in model)
