#
# Copyright 2026 Tabsdata Inc.
#

"""customer360 · to_snowflake -- the gold layer served to Snowflake, one subscriber
and one table each.

Not ``snowflake.py``: the function's folder is on its path, and a module of that
name shadows the connector's own ``snowflake`` package (the write fails with
"'snowflake' is not a package").

One subscriber per table: a destination needs a frame for every table it writes,
or ``None`` for all of them, so each table here goes out as soon as it exists.
customer360/05_medallion_model_publish writes the whole model in one subscriber
instead (``to_snowflake_model.py``), all or nothing.

Every table is written with ``if_table_exists="replace"``: each gold table is
its whole state at every version (fct_usage_daily too, which accumulates), so
the warehouse always matches the latest one, deletes and closed versions
included. The ``@td.medallion.*`` bookkeeping is renamed to plain columns
(``entity_sk``, ``version_sk``, ``valid_from``, ``valid_to``) and the rest of
it dropped: a warehouse user queries it without quoting.
"""

from __future__ import annotations

from tabsdatak.api import TableFrameSpec, subscriber
from tabsdatak.conn.snowflake import SnowflakeDest

_RENAMES = {
    "@td.medallion.entity_sk": "entity_sk",
    "@td.medallion.version_sk": "version_sk",
    "@td.medallion.valid_from": "valid_from",
    "@td.medallion.valid_to": "valid_to",
}


def _tidy(tf: TableFrameSpec) -> TableFrameSpec:
    if tf is None:
        return None
    present = set(tf.columns)
    tf = tf.rename({k: v for k, v in _RENAMES.items() if k in present})
    return tf.drop([c for c in tf.columns if c.startswith("@td.")])


GOLD_TABLES = [
    "dim_customer",
    "dim_customer_history",
    "dim_account_history",
    "dim_plan",
    "dim_payment_method",
    "fct_subscription_mrr",
    "fct_subscription_events",
    "fct_usage_daily",
    "fct_pipeline",
    "mart_account_360",
    "mart_revenue_by_industry",
]


def _dest(table: str) -> SnowflakeDest:
    # Upper case: Snowflake folds an unquoted name to upper case, and the
    # connector quotes the name as given, so a lower-case table could only be
    # queried quoted. The columns it already writes unquoted.
    return SnowflakeDest(tables=[table.upper()], if_table_exists="replace")


@subscriber(destination=_dest("dim_customer"), input_tables=["gold/dim_customer"])
def publish_dim_customer(table: TableFrameSpec) -> TableFrameSpec:
    return _tidy(table)


@subscriber(destination=_dest("dim_customer_history"), input_tables=["gold/dim_customer_history"])
def publish_dim_customer_history(table: TableFrameSpec) -> TableFrameSpec:
    return _tidy(table)


@subscriber(destination=_dest("dim_account_history"), input_tables=["gold/dim_account_history"])
def publish_dim_account_history(table: TableFrameSpec) -> TableFrameSpec:
    return _tidy(table)


@subscriber(destination=_dest("dim_plan"), input_tables=["gold/dim_plan"])
def publish_dim_plan(table: TableFrameSpec) -> TableFrameSpec:
    return _tidy(table)


@subscriber(destination=_dest("dim_payment_method"), input_tables=["gold/dim_payment_method"])
def publish_dim_payment_method(table: TableFrameSpec) -> TableFrameSpec:
    return _tidy(table)


@subscriber(destination=_dest("fct_subscription_mrr"), input_tables=["gold/fct_subscription_mrr"])
def publish_fct_subscription_mrr(table: TableFrameSpec) -> TableFrameSpec:
    return _tidy(table)


@subscriber(destination=_dest("fct_subscription_events"), input_tables=["gold/fct_subscription_events"])
def publish_fct_subscription_events(table: TableFrameSpec) -> TableFrameSpec:
    return _tidy(table)


@subscriber(destination=_dest("fct_usage_daily"), input_tables=["gold/fct_usage_daily"])
def publish_fct_usage_daily(table: TableFrameSpec) -> TableFrameSpec:
    return _tidy(table)


@subscriber(destination=_dest("fct_pipeline"), input_tables=["gold/fct_pipeline"])
def publish_fct_pipeline(table: TableFrameSpec) -> TableFrameSpec:
    return _tidy(table)


@subscriber(destination=_dest("mart_account_360"), input_tables=["gold/mart_account_360"])
def publish_mart_account_360(table: TableFrameSpec) -> TableFrameSpec:
    return _tidy(table)


@subscriber(destination=_dest("mart_revenue_by_industry"), input_tables=["gold/mart_revenue_by_industry"])
def publish_mart_revenue_by_industry(table: TableFrameSpec) -> TableFrameSpec:
    return _tidy(table)
