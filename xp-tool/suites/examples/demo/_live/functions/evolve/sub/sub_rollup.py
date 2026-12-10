#
# Copyright 2026 Tabsdata Inc.
#

"""The live script's evolving graph: out/sub_rollup, the rollup to a file,
registered with lab in step 1 and deleted before it in step 5."""

from __future__ import annotations

from tabsdatak.api import TableFrameSpec, subscriber
from tabsdatak.conn.common.file.typing_ import DestFileFormat
from tabsdatak.conn.localfile import LocalFileDest


@subscriber(
    destination=LocalFileDest(
        paths=["marts/subscription_rollup.parquet"], format=DestFileFormat.PARQUET
    ),
    input_tables=["lab/subscription_rollup"],
)
def sub_rollup(rollup: TableFrameSpec) -> TableFrameSpec:
    return rollup
