#
# Copyright 2026 Tabsdata Inc.
#

"""booking_volume -- one run over ~100 GB: S3 parquet -> a transformer -> Redshift.

``scripts/gen_booking_files.py`` writes airportdb ``booking`` rows as 16
parquet files, ``booking/booking_<nn>.parquet`` in the s3 domain; then:

- ``load_booking`` (``@publisher``, collection ``booking_in``): every file in
  ONE run -- the glob hands the function a frame per file, concatenated into
  one version of ``booking``. Not incremental across runs: the point is one
  plan that carries the whole volume.
- ``fare_booking`` (``@transformer``, ``booking_ops``): reads that version and
  keeps every row, adding ``fare_class`` (``_booking.with_fare_class``, shared
  with ``booking_volume_local.py``).
- ``booking_to_redshift`` (``@subscriber``, ``booking_out``): replaces
  ``booking_fare`` in the redshiftserverless domain -- a workgroup, whose storage
  is managed, rather than a provisioned cluster, whose disks a load this size
  can fill.
"""

from __future__ import annotations

from tabsdatak.api import TableFrameSpec, TableFramesSpec, publisher, subscriber, transformer
from tabsdatak.conn.common.file.typing_ import SrcFileFormat
from tabsdatak.conn.redshift import RedshiftDest
from tabsdatak.conn.s3 import S3Src
from tabsdatak.tableframe.functions import concat

try:
    from ._booking import with_fare_class
except ImportError:
    from _booking import with_fare_class


@publisher(
    source=S3Src(paths=["booking/booking_*.parquet"], format=SrcFileFormat.PARQUET),
    output_tables=["booking"],
)
def load_booking(files: TableFramesSpec) -> TableFrameSpec:
    return concat(files) if files else None


@transformer(input_tables=["booking_in/booking"], output_tables=["booking_fare"])
def fare_booking(booking: TableFrameSpec) -> TableFrameSpec:
    return with_fare_class(booking)


@subscriber(
    destination=RedshiftDest(tables=["booking_fare"], if_table_exists="replace"),
    input_tables=["booking_ops/booking_fare"],
)
def booking_to_redshift(booking_fare: TableFrameSpec) -> TableFrameSpec:
    return booking_fare
