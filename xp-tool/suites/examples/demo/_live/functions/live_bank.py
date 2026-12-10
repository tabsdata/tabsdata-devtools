#
# Copyright 2026 Tabsdata Inc.
#

"""live_local's Postgres CDC stream (see live_local.py). A file of its own:
xp fills ``${D0__...}`` for each collection a file's functions are registered
in, from that collection's domain, so a file names one domain's keys."""

from __future__ import annotations

# noinspection PyProtectedMember
from tabsdatak._api import unsafe_seconds
from tabsdatak.api import TableFrameSpec, TableFramesSpec, stream_publisher
from tabsdatak.conn.postgres import PostgresCdcStreamSrc
from tabsdatak.tableframe.functions import concat

# The domain's own replication slot's name, a stem for this stream's.
_SLOT = "${D0__REPLICATION_SLOT}"


@stream_publisher(
    source=PostgresCdcStreamSrc(
        tables=["accounts", "ledger"],
        replication_slot=f"{_SLOT}_live",
        replication_slot_behavior="create",
        start_from="tail",
        src_cfg={
            "tabsdata.cdc.buffer.max_rows": 100,
            "tabsdata.cdc.buffer.max_secs": 5,
            "tabsdata.cdc.poll.idle_secs": 1,
            "tabsdata.cdc.poll.max_secs": 5,
        },
    ),
    batch_min_secs=unsafe_seconds(20),
    batch_max_secs=unsafe_seconds(20),
    batch_max_rows=50,
    output_tables=["account_changes", "ledger_changes"],
)
def stream_bank(
    accounts: TableFramesSpec, ledger: TableFramesSpec
) -> tuple[TableFrameSpec, TableFrameSpec]:
    return concat(accounts), concat(ledger)
