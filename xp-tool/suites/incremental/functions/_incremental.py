#
# Copyright 2026 Tabsdata Inc.
#

"""What a file publisher of the `incremental` suites does with what it is handed.

Shared by every connector's functions file: localfile now; s3, azure and gcs take
the same eight publishers over their own source.

A file source hands a path's files as a list. `incremental` says what that list
is on a run that takes no file:

* `True` (the default): one empty frame with the columns of the last run that
  had data, or nothing when no run has had data yet;
* `False`: nothing, ever.

Each publisher writes two tables, so both sides can be read from Tabsdata:

* `<name>_data`, the documented idiom -- the frames concatenated, `None` when
  there is none: what the setting means for the table a user keeps;
* `<name>_seen`, one row a run saying what the function was handed: how many
  frames, and the columns of each. It is written on every run, so its versions
  are the runs.
"""
from __future__ import annotations

import json

from tabsdatak.tableframe import TableFrame
from tabsdatak.tableframe.functions import concat

#: The employeescdc entity every publisher reads, and where a file domain stages it.
ENTITY = "accounts"
PATH = f"parquet/{ENTITY}_*.parquet"


def handed(frames):
    """`(data, seen)` for the frames a run was handed."""
    frames = [frame for frame in (frames or []) if frame is not None]
    columns = [
        [
            [name, str(dtype)]
            for name, dtype in zip(
                frame.get_columns(with_meta_columns=True),
                frame.get_dtypes(with_meta_columns=True),
            )
        ]
        for frame in frames
    ]
    seen = TableFrame.from_dict(
        {"frames": [len(frames)], "columns": [json.dumps(columns)]}
    )
    return concat(frames), seen
