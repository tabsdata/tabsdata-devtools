#
# Copyright 2026 Tabsdata Inc.
#

"""EXAMPLE — PostgreSQL destination: RETURNING None.

`None` for a slot leaves its table as it is: nothing is inserted — and,
importantly, nothing is TRUNCATED either, even under `replace`.

An EMPTY FRAME is not the same thing. It writes no rows, and under `replace`
that EMPTIES the table. So decide which one a quiet run should mean: `None`
when the target's rows are still right, an empty frame when the table should
hold what this run produced — nothing.
"""
from __future__ import annotations

from tabsdatak.api import TableFrameSpec, subscriber
from tabsdatak.conn.postgres import PostgresDest


@subscriber(
    destination=PostgresDest(tables=["customers_append"], if_table_exists="append"),
    input_tables=["gen/customers"],
)
def write_nothing(customers: TableFrameSpec) -> TableFrameSpec:
    return None
