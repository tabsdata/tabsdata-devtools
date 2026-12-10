#
# Copyright 2026 Tabsdata Inc.
#

"""EXAMPLE — local-file destination: RETURNING None, which writes NOTHING.

Not an empty file — no file. `None` for a slot leaves its destination as it
is, so any previous file at that path stays exactly as it was.

An EMPTY FRAME is the other answer, and a different one: it writes a file
WITHOUT ROWS. A subscriber that passes its input through gets that on a run
with nothing new, because a table whose run had no rows holds an empty frame.

The subscriber itself still runs: a publisher that returns `None` writes a
version too — one that stands for the previous rows — and that starts the
functions reading its table.
"""
from __future__ import annotations

from tabsdatak.api import TableFrameSpec, subscriber
from tabsdatak.conn.common.file.typing_ import DestFileFormat
from tabsdatak.conn.localfile import LocalFileDest


@subscriber(
    destination=LocalFileDest(paths=["customers_skipped.csv"], format=DestFileFormat.CSV),
    input_tables=["gen/customers"],
)
def write_nothing(customers: TableFrameSpec) -> TableFrameSpec:
    return None
