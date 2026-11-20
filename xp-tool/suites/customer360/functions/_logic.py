#
# Copyright 2026 Tabsdata Inc.
#

"""_logic -- the customer360 medallion's TableFrame helpers, shared by its layers.

Every run writes a version of each output table. A frame, empty or not, is a
version holding exactly those rows; ``None`` is a version that stands for the
previous one, which a reader at ``@HEAD`` sees and a reader at ``@NEW``
receives again. So the layers split their tables in two:

* a STATE table (an SCD raw or silver table, every gold table) holds the whole
  state at every version and is read at ``@HEAD``. With nothing new it gets its
  prior state back (the SCD builders return it) or ``None``, which keeps it.
* a BATCH table (bronze, usage silver) holds one run's rows and is read at
  ``@NEW``. With nothing new it gets an empty frame with its columns, never
  ``None``, or its readers would take its last batch again.

The medallion builders (``tabsdatak._medallion``) already behave so; the helpers
here only fold several tables into one transformer -- fewer workers per
cascade -- and keep each call to one line.
"""

from __future__ import annotations

from tabsdatak._medallion.bronze.cdc import build_cdc_bronze
from tabsdatak._medallion.silver.scd import build_scd1_silver, build_scd2_silver
from tabsdatak.tableframe import TableFrame
from tabsdatak.tableframe.functions import concat

LIVE_STATUSES = ["TRIALING", "ACTIVE", "PAST_DUE", "PAUSED"]


def present(frames: list[TableFrame | None] | None) -> list[TableFrame]:
    """The frames of an ``@NEW`` / ``TableFramesSpec`` slot that exist: an
    element is ``None`` for a version from before its table had data."""
    return [f for f in (frames or []) if f is not None]


def is_empty(tf: TableFrame | None) -> bool:
    return tf is None or tf.limit(1)._to_polars_df().height == 0


def with_rows(frames: list[TableFrame | None] | None) -> list[TableFrame]:
    """The frames of a slot that hold rows: a run with nothing new hands one
    empty frame with the last columns."""
    return [f for f in present(frames) if not is_empty(f)]


def cdc_bronze(commits: list[TableFrame | None] | None, pk: list[dict]) -> TableFrame | None:
    """One table's CDC commits as its bronze batch. A flush hands every table
    of the stream a version, an empty frame for a table without changes, so
    the batch is then empty too; ``None`` only before the table had data."""
    frames = present(commits)
    if not frames:
        return None
    return build_cdc_bronze(full_commits=[], cdc_commits=frames, pk=pk)


def scd1(bronze: list[TableFrame | None] | None, head: TableFrame | None) -> TableFrame | None:
    """SCD1 change-detect: the new state, or ``head`` when no bronze row came."""
    return build_scd1_silver(bronze=present(bronze), scd1_head=head)


def scd2(
    bronze: list[TableFrame | None] | None,
    valid_head: TableFrame | None,
    expired_head: TableFrame | None,
) -> tuple[TableFrame | None, TableFrame | None]:
    """SCD2 change-detect: the open versions and the whole closed history, both
    replaced each run; both heads unchanged when no bronze row came."""
    return build_scd2_silver(
        bronze=present(bronze), valid_head=valid_head, expired_head=expired_head
    )


def newest_file(frames: list[TableFrame | None] | None) -> TableFrame | None:
    """The newest of the snapshot files a read matched: a snapshot file is the
    whole state, so an older one in the same read is superseded. The staged
    names end in a sortable stamp and an object store lists keys in order, so
    the last frame is the newest file. ``None`` when the run took no file: the
    previous snapshot is still the state."""
    found = with_rows(frames)
    return found[-1] if found else None


def all_files(frames: list[TableFrame | None] | None) -> TableFrame | None:
    """Every file a read matched, as one frame (a batch table): an empty frame
    with the last columns when the run took no file, ``None`` before the
    first."""
    return concat(present(frames), how="diagonal_relaxed")
