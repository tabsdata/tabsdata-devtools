#
# Copyright 2026 Tabsdata Inc.
#

"""caps_redshiftprovisioned — Redshift bulk dest on a PROVISIONED cluster: the
writes in one transaction, and the merges as Redshift's own MERGE
(``schema_evolution`` is the schema-evolution suites'). The serverless lane,
``caps_redshiftserverless.py``, takes the other half of the connector's
settings, so between the two every one runs once. Input from the dev datagen
``caps_input`` publishers; ``scripts/verify_redshift.py`` and
``scripts/verify_merge.py`` read the tables back from Redshift.

- ``redshift_out_append``    : ``if_table_exists="append"`` -- create, then accumulate.
- ``redshift_out_replace``   : ``if_table_exists="replace"`` -- in a transaction, a
  DELETE then the load (a TRUNCATE would commit it).
- ``redshift_out_none``      : the return-None contract -- ``cap_none`` is never created.
- ``redshift_out_watermark`` : ``watermark_column`` -- every row stamped with the id
  of the transaction that wrote it, a column the write adds to the table.
- ``redshift_merge_<batch>`` : ``if_table_exists="merge"`` of the CDC batches in
  ``_merge_plan.py`` onto each batch's target, ``redshift.merge_mode`` left at its
  default, ``"redshift"``: one MERGE, which does not tell an insert from an
  update. The plan never inserts a key that is there nor updates one that is not,
  so it leaves the rows ``"sql"`` does, which the serverless lane runs.
"""
from __future__ import annotations

from tabsdatak.api import TableFrameSpec, subscriber
from tabsdatak.conn.redshift import MergeCfg, RedshiftDest


@subscriber(
    destination=RedshiftDest(tables=["cap_append"], if_table_exists="append"),
    input_tables=["caps_input/cap_rows"],
)
def redshift_out_append(rows: TableFrameSpec) -> TableFrameSpec:
    return rows


@subscriber(
    destination=RedshiftDest(tables=["cap_replace"], if_table_exists="replace"),
    input_tables=["caps_input/cap_rows"],
)
def redshift_out_replace(rows: TableFrameSpec) -> TableFrameSpec:
    return rows


@subscriber(
    destination=RedshiftDest(tables=["cap_none"], if_table_exists="append"),
    input_tables=["caps_input/cap_rows"],
)
def redshift_out_none(rows: TableFrameSpec) -> TableFrameSpec:
    return None


@subscriber(
    destination=RedshiftDest(
        tables=["cap_watermark"],
        if_table_exists="append",
        watermark_column="td_trx",
    ),
    input_tables=["caps_input/cap_rows"],
)
def redshift_out_watermark(rows: TableFrameSpec) -> TableFrameSpec:
    return rows


# --- MERGE (`if_table_exists="merge"`) -------------------------------------
# One subscriber per batch of _merge_plan.py onto the batch's target, keyed on
# `cap_id` with the CDC marker in `op`; the suite triggers the batches in order
# and checks the target after each (scripts/verify_merge.py).
def _merge_dest(table: str) -> RedshiftDest:
    return RedshiftDest(
        tables=[table],
        if_table_exists="merge",
        merge_cfg=[MergeCfg(on=["cap_id"], op_column="op")],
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
