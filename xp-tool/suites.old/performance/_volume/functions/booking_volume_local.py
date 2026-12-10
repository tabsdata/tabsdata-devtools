#
# Copyright 2026 Tabsdata Inc.
#

"""booking_volume_local -- one run over ~100 GB: local parquet -> a transformer -> local parquet.

``booking_volume.py``'s pipeline with both ends on this machine's disk, so a
run measures tabsdata alone, with no upload and no warehouse in it.
``scripts/gen_booking_files.py`` writes the 16 files into the ``booking_src``
fs domain; then:

- ``load_booking`` (``@publisher``, collection ``booking_in``): every file in
  ONE run, concatenated into one version of ``booking``.
- ``fare_booking`` (``@transformer``, ``booking_ops``): every row, plus
  ``fare_class`` (``_booking.with_fare_class``).
- ``booking_to_file`` (``@subscriber``, ``booking_out``): writes
  ``booking_fare.parquet`` into the ``booking_dst`` fs domain, a folder of its
  own, so the check reads only what the subscriber wrote.

A local file is the server's: the instance must run on the machine that holds
the domains' folders, not in a cluster, whose pods see disks of their own.
"""

from __future__ import annotations

from tabsdatak.api import TableFrameSpec, TableFramesSpec, publisher, subscriber, transformer
from tabsdatak.conn.common.file.typing_ import DestFileFormat, SrcFileFormat
from tabsdatak.conn.localfile import LocalFileDest, LocalFileSrc
from tabsdatak.tableframe.functions import concat

try:
    from ._booking import with_fare_class
except ImportError:
    from _booking import with_fare_class


@publisher(
    source=LocalFileSrc(paths=["booking/booking_*.parquet"], format=SrcFileFormat.PARQUET),
    output_tables=["booking"],
)
def load_booking(files: TableFramesSpec) -> TableFrameSpec:
    return concat(files) if files else None


@transformer(input_tables=["booking_in/booking"], output_tables=["booking_fare"])
def fare_booking(booking: TableFrameSpec) -> TableFrameSpec:
    return with_fare_class(booking)


@subscriber(
    destination=LocalFileDest(paths=["booking_fare.parquet"], format=DestFileFormat.PARQUET),
    input_tables=["booking_ops/booking_fare"],
)
def booking_to_file(booking_fare: TableFrameSpec) -> TableFrameSpec:
    return booking_fare
