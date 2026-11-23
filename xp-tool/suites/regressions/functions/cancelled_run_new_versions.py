#
# Copyright 2026 Tabsdata Inc.
#

"""cancelled_run_new_versions -- OS-6010: a cancelled run's @NEW versions go to the next run.

A publisher writes one row per run, its ``id`` the run's number (``Data``
with ``chunk_size=1`` walks the frame a row at a time), so each version of
``new_rows`` says which run wrote it. A reader takes ``new_rows@NEW`` and
writes every row it was handed to ``new_seen``: the ids of the versions that
run received. It never runs on its own (``TablesTrigger(tables=[])``), so the
suite decides when it runs, and sleeps ``SLOW_SECS`` first, so a run of it is
still in flight when the suite cancels it.

    new_src   new_pub    -> new_rows   (v1 = [1], v2 = [2], v3 = [3])
    new_ops   new_reader <- new_rows@NEW
                         -> new_seen   (the ids its run was handed)

The suite: v1, reader R1, v2, reader R2 cancelled, v3, reader R3. R3 must be
handed v2 and v3. Before the fix the @NEW cutoff was R2, whatever its status,
so R3 got v3 alone and v2 was never read by anyone.

No system at all: DataGenSrc in, nothing out.
"""

from __future__ import annotations

import time

import polars as pl
from tabsdatak.api import (
    TableFrameSpec,
    TableFramesSpec,
    TablesTrigger,
    publisher,
    transformer,
)
from tabsdatak.conn.dev import Data, DataGenSrc
from tabsdatak.tableframe.functions import concat

#: How long every run of the reader takes. Long against the seconds the suite
#: needs to see the run and cancel it, so the cancel lands on a run in flight.
SLOW_SECS = 60

#: One row per publisher run; the suite runs it three times. The spare rows
#: keep a rerun of the publisher writing a fresh id instead of an empty frame.
_IDS = pl.DataFrame({"id": list(range(1, 11))})


@publisher(
    source=DataGenSrc(data=[Data(_IDS, chunk_size=1)]),
    output_tables=["new_rows"],
)
def new_pub(rows: TableFrameSpec) -> TableFrameSpec:
    return rows


@transformer(
    input_tables=["new_src/new_rows@NEW"],
    output_tables=["new_seen"],
    trigger_by=TablesTrigger(tables=[]),
)
def new_reader(rows: TableFramesSpec) -> TableFrameSpec:
    time.sleep(SLOW_SECS)
    # Every version this run was handed, one row each: the check reads the ids.
    return concat(rows)
