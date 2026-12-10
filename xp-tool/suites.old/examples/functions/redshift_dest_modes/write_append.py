#
# Copyright 2026 Tabsdata Inc.
#

"""EXAMPLE — Redshift destination: `if_table_exists="append"`.

INSERT the rows; the table grows across runs, and is CREATED if missing. Not an
upsert — no key matching, no merge. Re-running publishes the same rows again.

A BULK DESTINATION ADDS A STAGING HOP. These connectors do not INSERT row by
row: they write the frame to a staging area and have the warehouse ingest it,
which is why they load fast and why they have a prerequisite a plain database
does not.

    Redshift ingests from an S3 BUCKET named on the connection, in the
    warehouse's own region: the frame is written there as parquet beside a
    manifest listing the files, and `COPY` loads the manifest under the IAM
    role in `copy_role`. The connection's one access key logs in and stages the
    files.

REDSHIFT SPECIFICS
    Redshift lower-cases every name, quoted or not, so `Customers_Append` and
    `customers_append` are one table. The connection works the same on a
    provisioned cluster and a serverless workgroup -- this suite runs on a
    workgroup -- and only a cluster needs `cluster_identifier` and `db_user`.
    Every table of a subscriber is written in ONE transaction
    (`transactional=False` commits each statement instead), so the two-table
    sink below lands both tables or neither.
"""
from __future__ import annotations

from tabsdatak.api import TableFrameSpec, subscriber
from tabsdatak.conn.redshift import RedshiftDest


@subscriber(
    destination=RedshiftDest(tables=["customers_append"], if_table_exists="append"),
    input_tables=["gen/customers"],
)
def write_append(customers: TableFrameSpec) -> TableFrameSpec:
    return customers
