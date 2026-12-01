#
# Copyright 2026 Tabsdata Inc.
#

"""EXAMPLE — Redshift destination: TWO TABLES from one subscriber.

Two names, two input tables, two returned frames — positional. Each is staged and
loaded in turn, all in ONE transaction: readers see both tables as they were
until both are written, and a failed load leaves both as they were.
`transactional=False` trades that for a commit per statement.
"""
from __future__ import annotations

from tabsdatak.api import TableFrameSpec, subscriber
from tabsdatak.conn.redshift import RedshiftDest


@subscriber(
    destination=RedshiftDest(
        tables=["customers_both", "orders_both"],
        if_table_exists="replace",
    ),
    input_tables=["gen/customers", "gen/orders"],
)
def write_two_tables(
    customers: TableFrameSpec,
    orders: TableFrameSpec,
) -> tuple[TableFrameSpec, TableFrameSpec]:
    return (customers, orders)
