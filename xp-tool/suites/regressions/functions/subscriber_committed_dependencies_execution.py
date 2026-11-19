#
# Copyright 2026 Tabsdata Inc.
#

"""subscriber_committed_dependencies_execution -- OS-5796: a subscriber starts only on committed data.

A publisher feeds two transformers of one collection, so both run in one
transaction: ``commit_fast`` ends at once, ``commit_slow`` sleeps ``SLOW_SECS``
first. A subscriber, in a collection of its own, reads only the fast one's
table. Its input is Done minutes before the transaction it belongs to can
commit, which is the window the bug was in: the subscriber ran -- and wrote
outside Tabsdata -- on a table whose transaction could still fail.

    commit_src   commit_pub  -> commit_rows
    commit_ops   commit_fast -> commit_fast_rows   (ends at once)
                 commit_slow -> commit_slow_rows   (sleeps SLOW_SECS)
    commit_sink  commit_sub  <- commit_ops/commit_fast_rows

``scripts/verify_subscriber_committed_dependencies_execution.py`` reads the workers' times afterwards and
fails unless the subscriber started after the slow transformer ended.

No system at all: DataGenSrc in, TrashDest out.
"""
from __future__ import annotations

import time

import polars as pl
from tabsdatak.api import TableFrameSpec, publisher, subscriber, transformer
from tabsdatak.conn.dev import Data, DataGenSrc, TrashDest
from tabsdatak.tableframe import TableFrame

#: How long the slow transformer holds its transaction open. Long against what a
#: worker takes to start, so a subscriber that did not wait is unmistakable; the
#: check asks for half of it between the two transformers' ends.
SLOW_SECS = 120

_ROWS = pl.DataFrame(
    {
        "id": [1, 2, 3],
        "name": ["one", "two", "three"],
    }
)


@publisher(source=DataGenSrc(data=[Data(_ROWS)]), output_tables=["commit_rows"])
def commit_pub(rows: TableFrameSpec) -> TableFrameSpec:
    return rows


@transformer(
    input_tables=["commit_src/commit_rows"],
    output_tables=["commit_fast_rows"],
)
def commit_fast(rows: TableFrameSpec) -> TableFrameSpec:
    # Done within seconds: the table the subscriber reads.
    return rows


@transformer(
    input_tables=["commit_src/commit_rows"],
    output_tables=["commit_slow_rows"],
)
def commit_slow(rows: TableFrameSpec) -> TableFrameSpec:
    # Nothing reads this table: it only keeps the transaction it shares with
    # commit_fast uncommitted.
    time.sleep(SLOW_SECS)
    return rows


@subscriber(
    destination=TrashDest(),
    input_tables=["commit_ops/commit_fast_rows"],
)
def commit_sub(rows: TableFrameSpec) -> TableFrameSpec:
    return TableFrame.empty() if rows is None else rows
