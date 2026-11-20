#
# Copyright 2026 Tabsdata Inc.
#

"""EXAMPLE — local-file source: WHEN NOTHING MATCHES, which is not an error.

A cutoff in the future matches nothing, on any run — the empty-slot path, pinned
here so it is deterministic and testable.

WHAT HAPPENS: no run of this publisher ever has data, so the source has no
columns to hand: the slot arrives as an EMPTY LIST and `concat` returns `None`.
A table returned as `None` keeps the data it has, which here is none.

That is the case only UNTIL A RUN HAS HAD DATA. From then on a run that takes no
new file hands one empty frame with the last columns (`incremental=True`, the
default), or nothing again with `incremental=False` — see read_since_cutoff.py.
Either way the function must handle the empty list; `concat` does.
"""
from __future__ import annotations

from datetime import datetime, timezone

from tabsdatak.api import TableFrameSpec, TableFramesSpec, publisher
from tabsdatak.conn.localfile import LocalFileSrc
from tabsdatak.tableframe.functions import concat


@publisher(
    source=LocalFileSrc(
        paths=["parquet/city_*.parquet"],
        initial_last_modified=datetime(2999, 1, 1, tzinfo=timezone.utc),
    ),
    output_tables=["city_none"],
)
def read_future_cutoff(city: TableFramesSpec) -> TableFrameSpec:
    return concat(city)
