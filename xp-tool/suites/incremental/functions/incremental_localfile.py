#
# Copyright 2026 Tabsdata Inc.
#

"""incremental_localfile -- `LocalFileSrc(incremental=...)` over two runs.

Eight publishers over the same wildcard, one per scenario and setting:

    <scenario>_<mode>     scenario  nn  no file, then no file
                                    nf  no file, then a file
                                    fn  a file, then no new file
                                    ff  a file, then a new file
                          mode      inc  incremental=True (the default)
                                    rep  incremental=False

All start from the same `initial_last_modified`, so a run takes only the files
newer than the ones its publisher already read: "no file" is an empty folder on
a first run and nothing new on a second. The suite stages the files and triggers
each publisher twice; `_incremental.handed` writes what each run was handed and
`scripts/verify_incremental.py` holds it to the documented behaviour.
"""
from __future__ import annotations

from datetime import datetime, timezone

from tabsdatak.api import TableFrameSpec, TableFramesSpec, publisher
from tabsdatak.conn.localfile import LocalFileSrc

try:
    from ._incremental import PATH, handed
except ImportError:
    from _incremental import PATH, handed

#: Before anything a domain stages: the first run takes every file there is.
_SINCE = datetime(2000, 1, 1, tzinfo=timezone.utc)


def _src(incremental: bool) -> LocalFileSrc:
    return LocalFileSrc(
        paths=[PATH], initial_last_modified=_SINCE, incremental=incremental
    )


@publisher(source=_src(True), output_tables=["nn_inc_data", "nn_inc_seen"])
def nn_inc(files: TableFramesSpec) -> tuple[TableFrameSpec, TableFrameSpec]:
    return handed(files)


@publisher(source=_src(False), output_tables=["nn_rep_data", "nn_rep_seen"])
def nn_rep(files: TableFramesSpec) -> tuple[TableFrameSpec, TableFrameSpec]:
    return handed(files)


@publisher(source=_src(True), output_tables=["nf_inc_data", "nf_inc_seen"])
def nf_inc(files: TableFramesSpec) -> tuple[TableFrameSpec, TableFrameSpec]:
    return handed(files)


@publisher(source=_src(False), output_tables=["nf_rep_data", "nf_rep_seen"])
def nf_rep(files: TableFramesSpec) -> tuple[TableFrameSpec, TableFrameSpec]:
    return handed(files)


@publisher(source=_src(True), output_tables=["fn_inc_data", "fn_inc_seen"])
def fn_inc(files: TableFramesSpec) -> tuple[TableFrameSpec, TableFrameSpec]:
    return handed(files)


@publisher(source=_src(False), output_tables=["fn_rep_data", "fn_rep_seen"])
def fn_rep(files: TableFramesSpec) -> tuple[TableFrameSpec, TableFrameSpec]:
    return handed(files)


@publisher(source=_src(True), output_tables=["ff_inc_data", "ff_inc_seen"])
def ff_inc(files: TableFramesSpec) -> tuple[TableFrameSpec, TableFrameSpec]:
    return handed(files)


@publisher(source=_src(False), output_tables=["ff_rep_data", "ff_rep_seen"])
def ff_rep(files: TableFramesSpec) -> tuple[TableFrameSpec, TableFrameSpec]:
    return handed(files)
