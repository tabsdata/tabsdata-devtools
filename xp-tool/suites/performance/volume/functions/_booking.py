#
# Copyright 2026 Tabsdata Inc.
#

"""What the volume suites' functions share: the booking columns and the transform.

Both suites run the same pipeline between different ends (S3 -> Redshift,
local files -> local files), so the transformer's work is here, once, and the
two measure the same thing in the middle.
"""

from __future__ import annotations

from tabsdatak.api import TableFrameSpec
from tabsdatak.tableframe.functions import col, lit, when

#: The booking's own columns. Naming them leaves out the file source's
#: ``@td.file.path``, which no destination is to get.
BOOKING_COLUMNS = ["booking_id", "flight_id", "seat", "passenger_id", "price"]


def with_fare_class(booking: TableFrameSpec) -> TableFrameSpec:
    """Every row, plus ``fare_class`` from ``price``: a row-preserving step, so
    the full volume reaches the subscriber."""
    return booking.select(*BOOKING_COLUMNS).with_columns(
        when(col("price") >= 1000)
        .then(lit("first"))
        .when(col("price") >= 400)
        .then(lit("business"))
        .otherwise(lit("economy"))
        .alias("fare_class")
    )
