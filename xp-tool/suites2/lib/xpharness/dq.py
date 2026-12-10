#
# Copyright 2026 Tabsdata Inc.
#
"""Data quality: an action the server applies, and the tables it must yield.

A data-quality check is declared on a function, ``on_tables=[DataQuality(...)]``:
classifiers label each row of a target output table, operators act on the
labels -- enrich it, summarise it, filter or select rows into another table,
fail the run. The server applies the action to the function's output and
registers the derived tables in its collection. A `DQCase` is one action over
inputs of known composition, and the tables it must yield, written out: there
is no other implementation to re-run, so the stated frames are the oracle.
`DQCase.selfcheck` holds them to the engine itself offline (the processor the
worker runs), so a stated frame is right when it is written.

A `DQArea` is a lane of cases: its publisher emits every case's input, its
transformers (`MAX_CASES` cases each) pass the inputs through as the cases'
target tables carrying their actions, and its verifier reads every table the
actions yield and writes the verdict, a row per table (``name`` the table).

NAMES. A case writes its table names bare (``raw``, ``checked``,
``checked_dq_summary``) and is namespaced by its module's stem,
``<stem>__<table>``, so the cases of a lane share ``src``/``ops``. A summary is
``<target>_dq_summary`` unless named; ``Enrich``/``Filter``/``Select`` with
``to_table`` yield that table, without it they rewrite the target in place.

VERDICT COLUMNS. A classifier names its column ``<prefix><column>_<classifier>``
(``value_is_positive``), under the engine's default prefix; a case spells the
bare name and passes it through `verdict`, so the next rename fails at import.
An enrich column is a UInt8: 1 true, 0 false, and `Sentinel` 252..255.
"""

from __future__ import annotations

import inspect
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from enum import IntEnum
from typing import Union

import polars as pl
from polars.testing import assert_frame_equal
from tabsdatak.conn.dev import Data
from tabsdatak.dataquality import DataQuality
from tabsdatak.dataquality._typing import DEFAULT_VERDICT_COLUMN_PREFIX
from tabsdatak.tableframe import TableFrame

from . import verdict as _verdict
from .area import OPS, SRC, _cut
from .cases import IGNORE, Verifier, materialize, ordered_equal, unordered_equal

__all__ = [
    "IGNORE",
    "DQArea",
    "DQCase",
    "Expect",
    "Sentinel",
    "ordered_equal",
    "subset_equal",
    "unordered_equal",
    "verdict",
]

#: The most cases one transformer carries the actions of.
MAX_CASES = 10
# ``<stem>__<table>`` within the 64 characters a table name may have.
_NAME_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,40}$")


class Sentinel(IntEnum):
    """The UInt8 values an enrich column holds (the engine's ``ByteSentinel``)."""

    FALSE = 0
    TRUE = 1
    UNDERFLOW = 252
    OVERFLOW = 253
    NAN = 254
    NULL = 255


def verdict(name: str) -> str:
    """The real column for the bare verdict name ``<column>_<classifier>``."""
    return f"{DEFAULT_VERDICT_COLUMN_PREFIX}{name}"


def subset_equal(*columns: str) -> Verifier:
    """Compare only `columns`, ignoring row order and dtypes: for the wide
    summary table, whose counts' integer width is an engine detail."""
    cols = list(columns)

    def _verify(received: pl.DataFrame, expected: pl.DataFrame) -> None:
        assert_frame_equal(
            received.select(cols),
            expected.select(cols),
            check_row_order=False,
            check_dtypes=False,
        )

    return _verify


@dataclass(frozen=True)
class Expect:
    """A table the action yields: its bare name, its frame, and how it is
    compared (`unordered_equal`, `ordered_equal`, `subset_equal`, a verifier
    of its own, or `IGNORE`: read, not compared)."""

    table: str
    frame: pl.DataFrame
    verify: Union[Verifier, object] = unordered_equal


class DQCase:
    """One action over `inputs` (bare name -> eager frame): its transformer
    passes them through as `main_tables`, the action's target among them, and
    `expects` are the tables it must yield, the target included."""

    def __init__(
        self,
        inputs: Mapping[str, pl.DataFrame],
        action: DataQuality,
        main_tables: Sequence[str],
        expects: Sequence[Expect],
        *,
        name: str | None = None,
    ) -> None:
        if name is None:
            # The caller's module stem: the same under the worker's top-level
            # import and the registration's synthetic package.
            caller = inspect.currentframe().f_back
            name = caller.f_globals.get("__name__", "dq").rsplit(".", 1)[-1]
        assert _NAME_RE.fullmatch(name), f"DQCase name {name!r} is not table-safe"
        assert len(main_tables) == len(inputs), "an input per main table"
        self.name = name
        self.inputs = dict(inputs)
        self.main_tables = [self._pfx(t) for t in main_tables]
        self.action = replace(
            action,
            table=self._pfx(action.table),
            operators=[self._pfx_operator(op) for op in action.operators],
        )
        self.expects = tuple(
            Expect(self._pfx(e.table), e.frame, e.verify) for e in expects
        )
        assert self.expects, "a DQCase needs at least one Expect"

    def _pfx(self, table: str) -> str:
        return f"{self.name}__{table}"

    def _pfx_operator(self, op):
        # Enrich/Filter/Select name a table in `to_table`, Summary in `table`;
        # an in-place one follows the prefixed target by itself.
        if getattr(op, "to_table", None) is not None:
            return replace(op, to_table=self._pfx(op.to_table))
        if getattr(op, "table", None) is not None:
            return replace(op, table=self._pfx(op.table))
        return op

    @property
    def input_names(self) -> list[str]:
        return [self._pfx(k) for k in self.inputs]

    @property
    def output_names(self) -> list[str]:
        return [e.table for e in self.expects]

    def produce(self) -> dict[str, pl.DataFrame]:
        """Every table the engine yields offline, by name: the processor the
        worker runs, over the inputs."""
        from tabsdatak.common._actions.dataquality.processor import (
            DataQualityProcessor,
        )

        frames = [TableFrame.from_polars(df) for df in self.inputs.values()]
        processor = DataQualityProcessor.from_actions(
            collection=OPS, output_tables=self.main_tables, actions=[self.action]
        )
        _, derived_infos = processor.table_names()
        derived: list = []
        processor.tables_data([], frames, derived)
        produced = {n: materialize(f) for n, f in zip(self.main_tables, frames)}
        for info, record in zip(derived_infos, derived):
            produced[info.table] = materialize(record.derived_tf)
        return produced

    def selfcheck(self) -> list[str]:
        """The tables the engine yields offline against the stated ones: the
        failures, one line each."""
        produced = self.produce()
        failures: list[str] = []
        if set(produced) != set(self.output_names):
            failures.append(
                f"tables: the case states {sorted(self.output_names)}, "
                f"the engine yields {sorted(produced)}"
            )
        for expect in self.expects:
            status, detail = judge_one(expect, produced.get(expect.table))
            if status in _verdict.FAILING:
                failures.append(f"{expect.table}: {detail}")
        return failures


def judge_one(expect: Expect, got) -> tuple[str, str]:
    if expect.verify is IGNORE:
        return _verdict.UNCHECKED, ""
    got = materialize(got)
    if got is None:
        return _verdict.FAILED, "the table holds no data"
    try:
        expect.verify(got, expect.frame)
    except Exception as e:  # noqa: BLE001 -- a mismatch is a row
        return _verdict.FAILED, f"{type(e).__name__}: {e}"
    return _verdict.OK, ""


class DQArea:
    """The lane `name`: `cases` (``DQCase``s) named by `sources`, their
    actions on transformers of at most `max_cases` cases each."""

    reads: dict = {}

    def __init__(
        self,
        name: str,
        cases: Sequence[DQCase],
        sources: Sequence[str],
        max_cases: int = MAX_CASES,
    ) -> None:
        assert len(cases) == len(sources), "a source per case"
        self.name = name
        self.cases = list(cases)
        self.sources = list(sources)
        tables = [n for c in self.cases for n in {*c.input_names, *c.output_names}]
        dup = sorted({n for n in tables if tables.count(n) > 1})
        if dup:
            raise ValueError(f"area {name}: tables named twice: {', '.join(dup)}")
        self.groups = [
            list(range(i, min(i + max_cases, len(self.cases))))
            for i in range(0, len(self.cases), max_cases)
        ]

    # ------------------------------------------------------------- names --
    @property
    def verdict_table(self) -> str:
        return f"{self.name}_verdict"

    @property
    def checks(self) -> list[tuple[str, Expect]]:
        return [(s, e) for c, s in zip(self.cases, self.sources) for e in c.expects]

    @property
    def data(self) -> list:
        return [Data(df) for c in self.cases for df in c.inputs.values()]

    @property
    def input_names(self) -> list[str]:
        return [n for c in self.cases for n in c.input_names]

    def group_inputs(self, g: int) -> list[str]:
        return [f"{SRC}/{n}" for i in self.groups[g] for n in self.cases[i].input_names]

    def group_outputs(self, g: int) -> list[str]:
        return [t for i in self.groups[g] for t in self.cases[i].main_tables]

    def group_actions(self, g: int) -> list[DataQuality]:
        return [self.cases[i].action for i in self.groups[g]]

    @property
    def verify_inputs(self) -> list[str]:
        return [f"{OPS}/{n}" for c in self.cases for n in c.output_names]

    # ------------------------------------------------------------ worker --
    def publish(self, *slots) -> tuple:
        return slots

    def transform(self, g: int, *frames: TableFrame) -> tuple:
        """The inputs, as the group's target tables: the actions are what is
        under test."""
        return tuple(frames)

    def verdict(self, *frames) -> TableFrame:
        return TableFrame.from_polars(self.judge(*frames))

    def judge(self, *frames) -> pl.DataFrame:
        rows: dict[str, list[str]] = {c: [] for c in _verdict.COLUMNS}
        for (source, expect), got in zip(self.checks, frames, strict=True):
            status, detail = judge_one(expect, got)
            rows["name"].append(expect.table)
            rows["source"].append(source)
            rows["status"].append(status)
            rows["detail"].append(_cut(detail))
        return pl.DataFrame(rows, schema={c: pl.String for c in _verdict.COLUMNS})

    # ----------------------------------------------------------- offline --
    def selfcheck(self) -> pl.DataFrame:
        """The verdict the lane would write, over the engine's tables offline."""
        produced: dict[str, pl.DataFrame] = {}
        for case in self.cases:
            produced.update(case.produce())
        return self.judge(*(produced.get(e.table) for _, e in self.checks))
