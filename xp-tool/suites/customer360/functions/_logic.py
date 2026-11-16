#
# Copyright 2026 Tabsdata Inc.
#

"""_logic -- the customer360 medallion's TableFrame helpers, shared by its layers.

The medallion helpers (``tabsdatak._medallion``) fold one table each and refuse
an empty fire with no prior state. The functions here put several tables in one
transformer -- fewer workers per cascade -- so every call goes through a guard
for a table with no new rows this fire:

* a STATE table (an SCD raw, a current or valid silver, every gold table)
  returns its prior state. A function that returns ``None`` hands ``None`` --
  not its table's last version -- to every function after it in the same plan,
  so a ``None`` here would starve each layer below of a table it reads whole.
* a DELTA table (bronze, an SCD2 expired, usage silver) returns ``None``: its
  readers take it at ``@NEW``, a list that is then empty. Written again, the
  delta would arrive twice -- the same versions closed, the same days added.
"""

from __future__ import annotations

from tabsdatak._medallion.bronze.cdc import build_cdc_bronze
from tabsdatak._medallion.silver.scd import build_scd1_silver, build_scd2_silver
from tabsdatak.tableframe import TableFrame
from tabsdatak.tableframe.functions import concat

LIVE_STATUSES = ["TRIALING", "ACTIVE", "PAST_DUE", "PAUSED"]


def present(frames: list[TableFrame] | None) -> list[TableFrame]:
    """The frames of an ``@NEW`` / ``TableFramesSpec`` slot that exist."""
    return [f for f in (frames or []) if f is not None]


def is_empty(tf: TableFrame | None) -> bool:
    return tf is None or tf.limit(1)._to_polars_df().height == 0


def cdc_bronze(commits: list[TableFrame] | None, pk: list[dict]) -> TableFrame | None:
    """One table's CDC commits as its bronze stream; ``None`` when the fire
    brought none (another table of the stream flushed)."""
    frames = present(commits)
    if not frames:
        return None
    return build_cdc_bronze(full_commits=[], cdc_commits=frames, pk=pk)


def scd1(bronze: list[TableFrame] | None, head: TableFrame | None) -> TableFrame | None:
    """SCD1 change-detect, or the prior state when no bronze row arrived."""
    frames = [f for f in present(bronze) if not is_empty(f)]
    if not frames:
        return head
    return build_scd1_silver(bronze=frames, scd1_head=head)


def scd2(
    bronze: list[TableFrame] | None,
    valid_head: TableFrame | None,
    expired_head: TableFrame | None,
) -> tuple[TableFrame | None, TableFrame | None]:
    """SCD2 change-detect; when no bronze row arrived, the prior open versions
    and no expired delta (the helper would hand back the prior one, to be
    appended again)."""
    frames = [f for f in present(bronze) if not is_empty(f)]
    if not frames:
        return valid_head, None
    return build_scd2_silver(bronze=frames, valid_head=valid_head, expired_head=expired_head)


def newest_file(frames: list[TableFrame] | None) -> TableFrame | None:
    """The newest of the snapshot files a read matched: a snapshot file is the
    whole state, so an older one in the same read is superseded. The staged
    names end in a sortable stamp and an object store lists keys in order, so
    the last frame is the newest file."""
    found = present(frames)
    return found[-1] if found else None


def all_files(frames: list[TableFrame] | None) -> TableFrame | None:
    """Every file a read matched, as one frame (an append-only table)."""
    found = present(frames)
    return concat(found, how="diagonal_relaxed") if found else None
