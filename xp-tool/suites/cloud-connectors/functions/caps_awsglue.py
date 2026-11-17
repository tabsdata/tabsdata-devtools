#
# Copyright 2026 Tabsdata Inc.
#

"""caps_awsglue — AWS Glue dest full matrix: create/append/replace, several tables
from one function, and SCHEMA EVOLUTION (``update``). Input from dev datagen
``caps_input``.

Every target is an Apache Iceberg table on S3 registered in the Glue Data Catalog.
A bare name is completed from the connection's ``database``, the domain's Glue
database; the connector creates a missing table, never a missing database.

- ``awsglue_out_append`` / ``awsglue_out_replace`` : ``cap_append`` / ``cap_replace``.
  The suite triggers ``caps_rows`` twice: the first grows, the second stays.
- ``awsglue_out_none`` : returns None onto ``cap_none``, which is never created.
- ``awsglue_out_multi`` : two tables, one output slot each, the second named
  ``database.table`` -- xp puts the domain's Glue database in for
  ``${D0__GLUE_DATABASE}`` when it registers the function.
- ``awsglue_evolve_v1`` : narrow ``cap_evo_v1`` -> creates ``cap_evolve``.
- ``awsglue_evolve_v2`` : wide ``cap_evo_v2`` appended with ``schema_evolution="update"``
  -> the connector adds the ``population`` column to ``cap_evolve``. Run v1 then v2
  (v2 is not auto-triggered, so they don't race).

The connector only writes: ``scripts/verify_awsglue.py`` reads every table back from
the catalog. What ``strict`` refuses is the schema-evolution suites' business -- a
refused write fails its transaction, and this suite's monitor fails a run holding one.
"""
from __future__ import annotations

from tabsdatak.api import TableFrameSpec, subscriber
from tabsdatak.conn.awsglue import AwsGlueDest
from tabsdatak.tableframe.functions import col


@subscriber(
    destination=AwsGlueDest(tables=["cap_append"], if_table_exists="append"),
    input_tables=["caps_input/cap_rows"],
)
def awsglue_out_append(rows: TableFrameSpec) -> TableFrameSpec:
    return rows


@subscriber(
    destination=AwsGlueDest(tables=["cap_replace"], if_table_exists="replace"),
    input_tables=["caps_input/cap_rows"],
)
def awsglue_out_replace(rows: TableFrameSpec) -> TableFrameSpec:
    return rows


@subscriber(
    destination=AwsGlueDest(tables=["cap_none"], if_table_exists="append"),
    input_tables=["caps_input/cap_rows"],
)
def awsglue_out_none(rows: TableFrameSpec) -> TableFrameSpec:
    return None


@subscriber(
    destination=AwsGlueDest(
        tables=["cap_multi_rows", "${D0__GLUE_DATABASE}.cap_multi_names"],
    ),
    input_tables=["caps_input/cap_rows"],
)
def awsglue_out_multi(rows: TableFrameSpec) -> tuple[TableFrameSpec, TableFrameSpec]:
    # if_table_exists left out: its default, append.
    return rows, rows.select(col("code"), col("name"))


@subscriber(
    destination=AwsGlueDest(tables=["cap_evolve"], if_table_exists="replace"),
    input_tables=["caps_input/cap_evo_v1"],
)
def awsglue_evolve_v1(v1: TableFrameSpec) -> TableFrameSpec:
    return v1


@subscriber(
    destination=AwsGlueDest(
        tables=["cap_evolve"],
        if_table_exists="append",
        schema_evolution="update",
    ),
    input_tables=["caps_input/cap_evo_v2"],
)
def awsglue_evolve_v2(v2: TableFrameSpec) -> TableFrameSpec:
    return v2
