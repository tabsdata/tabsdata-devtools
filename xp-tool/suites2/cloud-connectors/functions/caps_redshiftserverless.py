#
# Copyright 2026 Tabsdata Inc.
#

"""caps_redshiftserverless — Redshift bulk dest on a SERVERLESS workgroup: the
writes outside a transaction, two tables in one, and the merges as plain SQL
(``schema_evolution`` is the schema-evolution suites'). The provisioned lane,
``caps_redshiftprovisioned.py``, takes the other half of the connector's
settings, so between the two every one runs once. Input from the dev datagen
``caps_input`` publishers; ``scripts/verify_redshift.py`` and
``scripts/verify_merge.py`` read the tables back from Redshift.

- ``redshift_out_append``  : ``if_table_exists="append"``, ``transactional=False`` --
  each statement commits as it runs.
- ``redshift_out_replace`` : ``if_table_exists="replace"``, ``transactional=False`` --
  the table emptied with a TRUNCATE, then loaded.
- ``redshift_out_multi``   : two tables from one function, one slot each, in one
  transaction (``transactional`` at its default); the second named
  ``schema.table``.
- ``redshift_merge_<batch>`` : ``if_table_exists="merge"`` of the CDC batches in
  ``_merge_plan.py`` onto each batch's target, with ``redshift.merge_mode="sql"``:
  an UPDATE and an INSERT instead of one MERGE, as a merge runs on the other
  warehouses. The provisioned lane runs the same batches as one MERGE.
"""
from __future__ import annotations

from tabsdatak.api import TableFrameSpec, subscriber
from tabsdatak.conn.redshift import MergeCfg, RedshiftDest


@subscriber(
    destination=RedshiftDest(
        tables=["cap_append"],
        if_table_exists="append",
        transactional=False,
    ),
    input_tables=["caps_input/cap_rows"],
)
def redshift_out_append(rows: TableFrameSpec) -> TableFrameSpec:
    return rows


@subscriber(
    destination=RedshiftDest(
        tables=["cap_replace"],
        if_table_exists="replace",
        transactional=False,
    ),
    input_tables=["caps_input/cap_rows"],
)
def redshift_out_replace(rows: TableFrameSpec) -> TableFrameSpec:
    return rows


@subscriber(
    destination=RedshiftDest(
        tables=["cap_multi_rows", "public.cap_multi_names"],
        if_table_exists="append",
    ),
    input_tables=["caps_input/cap_rows"],
)
def redshift_out_multi(rows: TableFrameSpec) -> tuple[TableFrameSpec, TableFrameSpec]:
    return rows, rows.select("code", "name")


# --- MERGE (`if_table_exists="merge"`) -------------------------------------
# One subscriber per batch of _merge_plan.py onto the batch's target, keyed on
# `cap_id` with the CDC marker in `op`; the suite triggers the batches in order
# and checks the target after each (scripts/verify_merge.py).
def _merge_dest(table: str) -> RedshiftDest:
    return RedshiftDest(
        tables=[table],
        if_table_exists="merge",
        merge_cfg=[MergeCfg(on=["cap_id"], op_column="op")],
        dest_cfg={"redshift.merge_mode": "sql"},
    )


@subscriber(
    destination=_merge_dest("cap_merge"),
    input_tables=["caps_input/cap_merge_b1"],
)
def redshift_merge_b1(rows: TableFrameSpec) -> TableFrameSpec:
    return rows


@subscriber(
    destination=_merge_dest("cap_merge"),
    input_tables=["caps_input/cap_merge_b2"],
)
def redshift_merge_b2(rows: TableFrameSpec) -> TableFrameSpec:
    return rows


@subscriber(
    destination=_merge_dest("cap_merge"),
    input_tables=["caps_input/cap_merge_b3"],
)
def redshift_merge_b3(rows: TableFrameSpec) -> TableFrameSpec:
    return rows


@subscriber(
    destination=_merge_dest("cap_merge"),
    input_tables=["caps_input/cap_merge_b4"],
)
def redshift_merge_b4(rows: TableFrameSpec) -> TableFrameSpec:
    return rows


@subscriber(
    destination=_merge_dest("cap_merge"),
    input_tables=["caps_input/cap_merge_b5"],
)
def redshift_merge_b5(rows: TableFrameSpec) -> TableFrameSpec:
    return rows


@subscriber(
    destination=_merge_dest("cap_merge"),
    input_tables=["caps_input/cap_merge_b6"],
)
def redshift_merge_b6(rows: TableFrameSpec) -> TableFrameSpec:
    return rows


@subscriber(
    destination=_merge_dest("cap_merge"),
    input_tables=["caps_input/cap_merge_b7"],
)
def redshift_merge_b7(rows: TableFrameSpec) -> TableFrameSpec:
    return rows


@subscriber(
    destination=_merge_dest("cap_merge"),
    input_tables=["caps_input/cap_merge_b8"],
)
def redshift_merge_b8(rows: TableFrameSpec) -> TableFrameSpec:
    return rows


@subscriber(
    destination=_merge_dest("cap_merge_from_load"),
    input_tables=["caps_input/cap_merge_load1"],
)
def redshift_merge_load1(rows: TableFrameSpec) -> TableFrameSpec:
    return rows


@subscriber(
    destination=_merge_dest("cap_merge_from_load"),
    input_tables=["caps_input/cap_merge_load2"],
)
def redshift_merge_load2(rows: TableFrameSpec) -> TableFrameSpec:
    return rows


@subscriber(
    destination=_merge_dest("cap_merge_from_truncate"),
    input_tables=["caps_input/cap_merge_trunc1"],
)
def redshift_merge_trunc1(rows: TableFrameSpec) -> TableFrameSpec:
    return rows


@subscriber(
    destination=_merge_dest("cap_merge_from_truncate"),
    input_tables=["caps_input/cap_merge_trunc2"],
)
def redshift_merge_trunc2(rows: TableFrameSpec) -> TableFrameSpec:
    return rows
