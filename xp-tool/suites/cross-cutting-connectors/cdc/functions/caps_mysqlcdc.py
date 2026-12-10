#
# Copyright 2026 Tabsdata Inc.
#

"""caps_mysqlcdc — exercise the MySQL CDC stream source (``@stream_publisher``).

Unlike every other source in this dir these are STREAM publishers, not batch ones:
each is a long-lived binlog consumer that stays running and closes a batch whenever
the decorator's batch thresholds fire. One input slot per tracked table
(``cardinality = len(tables)``), each
slot an ARRAY of the frames that flush carried, and NO ``ctx`` parameter (a stream
publisher runs in the runtime's stream loop, not per transaction).

The suite tracks every table of the ``employeescdc`` model -- one table per way a row is
identified: ``accounts`` (a primary key every update CHANGES), ``ledger`` (a composite
primary key), ``devices`` (no primary key, a unique index), ``readings`` (no primary
key and no index) -- and its xp_sentinel, so ``tdd domain modify-data`` on the backing
domain produces inserts, updates and deletes by each for the stream to capture. The model's
``audit`` table is changed too and tracked by none of them (suite ``mysqlcdc_keys``,
checked ``--untracked audit``).

NO TRIGGER IS INVOLVED: registering a stream publisher STARTS it. The worker comes up
seconds after ``create-project`` and runs until the function is disabled or deleted, so
every variant below is live the moment the suite is created (``tdk worker list`` shows
them; they carry no execution plan or transaction).

Variants (see the suite's _comment for how to drive them):
- ``mysqlcdc_in``        : base — ``start_from="tail"`` (only changes made after the
                           consumer attaches), ``columns_format="columns"`` +
                           ``flatten_columns=True`` -> ordinary tabular change rows.
- ``mysqlcdc_in_head``   : ``start_from="head"`` — replays the retained binlog, so the
                           seed load done by ``create-data`` shows up as inserts
                           (the container keeps 3 days of binlog). The binlog is
                           server-wide, so this scans other domains' traffic too and
                           filters it out — expect a slower first pass.
- ``mysqlcdc_in_struct`` : ``columns_format="struct"`` + ``flatten_columns=False`` —
                           new and old column payloads arrive as nested structs.
- ``mysqlcdc_in_map``    : ``columns_format="map"`` with the new columns still inlined,
                           so only the old-values payload becomes a map.

ONE CONNECTION EACH: ``server_id`` lives on the CONNECTION, and MySQL admits a single
replica per server id — a second stream attaching with the same id disconnects the
first with ``(1236, "A replica with the same server_uuid/server_id ...")``. Since all
four run concurrently, each variant sits in its OWN collection with its own template
(mysql_cdc.yaml=512, _513, _514, _515). Ids are per MySQL SERVER, not per database, so
any other mysql-cdc collection on the same container needs an id outside that range.
"""
from __future__ import annotations

from tabsdatak.api import TableFrameSpec, TableFramesSpec, stream_publisher

# noinspection PyProtectedMember
from tabsdatak._api import unsafe_seconds
from tabsdatak.conn.mysql import MySQLCdcStreamSrc
from tabsdatak.tableframe.functions import concat

# Unqualified names: MySQL resolves them against the connection's default database,
# so the same function works whatever DB the domain was given.
_TABLES = ["accounts", "ledger", "devices", "readings", "xp_sentinel"]
_OUTPUT = [
    "accounts_changes",
    "ledger_changes",
    "devices_changes",
    "readings_changes",
    "xp_sentinel_changes",
]

# Small thresholds so a handful of `modify-data` changes flush promptly instead of
# sitting in the buffer; poll every second so the loop reacts quickly.
_CFG = {
    "tabsdata.cdc.buffer.max_rows": 100,
    "tabsdata.cdc.buffer.max_secs": 5,
    "tabsdata.cdc.poll.idle_secs": 1,
    "tabsdata.cdc.poll.max_secs": 5,
}


_Out = tuple[TableFrameSpec, TableFrameSpec, TableFrameSpec, TableFrameSpec, TableFrameSpec]


# A slot the flush carried nothing for arrives as one empty frame with the columns of
# its last batch, and `concat` publishes it as a version with no rows; before the slot's
# first data it is `[]` and `concat` gives None. Vertical (strict) on purpose: a
# mid-stream schema change should surface here rather than be absorbed silently.
@stream_publisher(
    source=MySQLCdcStreamSrc(tables=_TABLES, start_from="tail", src_cfg=_CFG),
    batch_min_secs=unsafe_seconds(10),
    batch_max_secs=unsafe_seconds(10),
    batch_max_rows=10,
    output_tables=_OUTPUT,
)
def mysqlcdc_in(
    accounts: TableFramesSpec,
    ledger: TableFramesSpec,
    devices: TableFramesSpec,
    readings: TableFramesSpec,
    xp_sentinel: TableFramesSpec,
) -> _Out:
    return (concat(accounts), concat(ledger), concat(devices), concat(readings), concat(xp_sentinel))


@stream_publisher(
    source=MySQLCdcStreamSrc(tables=_TABLES, start_from="head", src_cfg=_CFG),
    batch_min_secs=unsafe_seconds(10),
    batch_max_secs=unsafe_seconds(10),
    batch_max_rows=10,
    output_tables=_OUTPUT,
)
def mysqlcdc_in_head(
    accounts: TableFramesSpec,
    ledger: TableFramesSpec,
    devices: TableFramesSpec,
    readings: TableFramesSpec,
    xp_sentinel: TableFramesSpec,
) -> _Out:
    # Replays the binlog from the oldest retained position -> the create-data seed
    # arrives as inserts before any live change.
    return (concat(accounts), concat(ledger), concat(devices), concat(readings), concat(xp_sentinel))


@stream_publisher(
    source=MySQLCdcStreamSrc(
        tables=_TABLES,
        start_from="tail",
        columns_format="struct",
        flatten_columns=False,
        src_cfg=_CFG,
    ),
    batch_min_secs=unsafe_seconds(10),
    batch_max_secs=unsafe_seconds(10),
    batch_max_rows=10,
    output_tables=_OUTPUT,
)
def mysqlcdc_in_struct(
    accounts: TableFramesSpec,
    ledger: TableFramesSpec,
    devices: TableFramesSpec,
    readings: TableFramesSpec,
    xp_sentinel: TableFramesSpec,
) -> _Out:
    # Not flattened: the row's new/old values stay nested under struct columns.
    return (concat(accounts), concat(ledger), concat(devices), concat(readings), concat(xp_sentinel))


@stream_publisher(
    source=MySQLCdcStreamSrc(
        tables=_TABLES,
        start_from="tail",
        columns_format="map",
        src_cfg=_CFG,
    ),
    batch_min_secs=unsafe_seconds(10),
    batch_max_secs=unsafe_seconds(10),
    batch_max_rows=10,
    output_tables=_OUTPUT,
)
def mysqlcdc_in_map(
    accounts: TableFramesSpec,
    ledger: TableFramesSpec,
    devices: TableFramesSpec,
    readings: TableFramesSpec,
    xp_sentinel: TableFramesSpec,
) -> _Out:
    # flatten_columns defaults to True, so the format only shapes the OLD values.
    return (concat(accounts), concat(ledger), concat(devices), concat(readings), concat(xp_sentinel))
