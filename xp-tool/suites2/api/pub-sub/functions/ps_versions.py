#
# Copyright 2026 Tabsdata Inc.
#
"""What a function is handed for each way of naming a table version, over two
of its runs; and what a None output and an empty one are to a reader.

``ps_pub`` writes one row a run, its ``id`` the run's number (a DataGenSrc of
one-row chunks). The suite runs it three times, then ``ps_read`` (run A), then
the publisher twice more, then ``ps_read`` again (run B). ``ps_read`` never
runs on its own (``TablesTrigger(tables=[])``): had a publish started it, its
``@NEW`` would be another set. For each spec it reads it writes the ids it was
handed, a table per spec; and two more, one returned as None (a version with no
data) and one empty (a version with the columns and no rows).

``ps_verify`` runs after each ``ps_read`` and reads every one of those tables
at ``@HEAD`` (run B) and ``@HEAD^`` (run A), and writes ``ps_verdict``, a row
per spec and run against the ids stated in `EXPECTED`; after run A its run-B
rows fail, and the verdict step reads the one written after run B.
"""

from __future__ import annotations

import polars as pl
from tabsdatak.api import (
    TableFrameSpec,
    TableFramesSpec,
    TablesTrigger,
    publisher,
    transformer,
)
from tabsdatak.conn.dev import Data, DataGenSrc
from tabsdatak.tableframe import TableFrame
from tabsdatak.tableframe.functions import concat
from xpharness import verdict as _verdict
from xpharness.cases import materialize

#: One row per publisher run; spares so a rerun writes a fresh id.
_IDS = pl.DataFrame({"id": list(range(1, 21))})

#: The specs ps_read reads, by the table it writes their ids to.
SPECS = {
    "head": "src/seq@HEAD",
    "head_prev": "src/seq@HEAD^",
    "head_2": "src/seq@HEAD~2",
    "last_3": "src/seq@HEAD~2..HEAD",
    "new": "src/seq@NEW",
    "initial": "src/seq@INITIAL",
    "batch_2": "src/seq@INITIAL~1..NEW:2",
}

#: The ids each spec hands run A (after publishes 1-3) and run B (after 4-5).
#: HEAD~n counts back from the latest; a range is every version in it; NEW is
#: every version since the function last ran; INITIAL~1..NEW:2 leaves the
#: first out and takes the oldest two this function has not read.
EXPECTED = {
    "head": ([3], [5]),
    "head_prev": ([2], [4]),
    "head_2": ([1], [3]),
    "last_3": ([1, 2, 3], [3, 4, 5]),
    "new": ([1, 2, 3], [4, 5]),
    "initial": ([1], [1]),
    "batch_2": ([2, 3], [4, 5]),
}

#: A table returned as None, and one returned empty.
NONE = "none_out"
EMPTY = "empty_out"
OUTPUTS = [*SPECS, NONE, EMPTY]
VERDICT = "ps_verdict"
#: The rows the verdict holds: a spec a run, and the None and the empty one.
CHECKS = 2 * len(SPECS) + 2


@publisher(source=DataGenSrc(data=[Data(_IDS, chunk_size=1)]), output_tables=["seq"])
def ps_pub(rows: TableFrameSpec) -> TableFrameSpec:
    return rows


def _ids(got) -> TableFrame:
    frames = got if isinstance(got, list) else [got]
    frames = [f for f in frames if f is not None]
    if not frames:
        return TableFrame.from_polars(pl.DataFrame({"id": []}, schema={"id": pl.Int64}))
    return concat(frames).select("id")


@transformer(
    input_tables=list(SPECS.values()),
    output_tables=OUTPUTS,
    trigger_by=TablesTrigger(tables=[]),
)
def ps_read(
    head: TableFrameSpec,
    head_prev: TableFrameSpec,
    head_2: TableFrameSpec,
    last_3: TableFramesSpec,
    new: TableFramesSpec,
    initial: TableFrameSpec,
    batch_2: TableFramesSpec,
) -> tuple[
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
]:
    got = (head, head_prev, head_2, last_3, new, initial, batch_2)
    return (*(_ids(g) for g in got), None, head.clear())


def judge(runs: dict[str, tuple]) -> pl.DataFrame:
    """The verdict over each output's (run A, run B) frames."""
    rows: dict[str, list[str]] = {c: [] for c in _verdict.COLUMNS}

    def add(name: str, status: str, detail: str = "") -> None:
        rows["name"].append(name)
        rows["source"].append("ps_versions")
        rows["status"].append(status)
        rows["detail"].append(detail[: _verdict.DETAIL_MAX])

    for spec, wants in EXPECTED.items():
        for run, got, want in zip("ab", runs[spec], wants):
            df = materialize(got)
            ids = None if df is None else sorted(df["id"].to_list())
            ok = ids == want
            add(
                f"{spec}_run_{run}",
                _verdict.OK if ok else _verdict.FAILED,
                "" if ok else f"{SPECS[spec]} handed ids {ids}, expected {want}",
            )
    none = materialize(runs[NONE][1])
    add(
        NONE,
        _verdict.OK if none is None else _verdict.FAILED,
        "" if none is None else f"a reader got {none.height} row(s), expected None",
    )
    empty = materialize(runs[EMPTY][1])
    ok = empty is not None and empty.height == 0 and empty.columns == ["id"]
    add(
        EMPTY,
        _verdict.OK if ok else _verdict.FAILED,
        ""
        if ok
        else "expected a frame of column id and no rows, got "
        + ("None" if empty is None else f"{empty.columns}, {empty.height} row(s)"),
    )
    return pl.DataFrame(rows, schema={c: pl.String for c in _verdict.COLUMNS})


@transformer(
    input_tables=[f"ops/{t}@HEAD{s}" for t in OUTPUTS for s in ("^", "")],
    output_tables=[VERDICT],
)
def ps_verify(
    r0: TableFrameSpec,
    r1: TableFrameSpec,
    r2: TableFrameSpec,
    r3: TableFrameSpec,
    r4: TableFrameSpec,
    r5: TableFrameSpec,
    r6: TableFrameSpec,
    r7: TableFrameSpec,
    r8: TableFrameSpec,
    r9: TableFrameSpec,
    r10: TableFrameSpec,
    r11: TableFrameSpec,
    r12: TableFrameSpec,
    r13: TableFrameSpec,
    r14: TableFrameSpec,
    r15: TableFrameSpec,
    r16: TableFrameSpec,
    r17: TableFrameSpec,
) -> TableFrameSpec:
    frames = (
        r0,
        r1,
        r2,
        r3,
        r4,
        r5,
        r6,
        r7,
        r8,
        r9,
        r10,
        r11,
        r12,
        r13,
        r14,
        r15,
        r16,
        r17,
    )
    pairs = [frames[i : i + 2] for i in range(0, len(frames), 2)]
    return TableFrame.from_polars(judge(dict(zip(OUTPUTS, pairs))))
