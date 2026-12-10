#
# Copyright 2026 Tabsdata Inc.
#
"""An area: the cases one lane runs, and the verdict it writes.

The cases' input frames become the publisher's tables (each name once in the
area) -- or, when the cases read files (``TFCase(reads=...)``), the publisher
reads them from the lane's source domain as LOG lines; their checks are split into groups of at most `MAX_GROUP`, one
transformer each, so a lane is a few function runs however many checks it has,
and no transformer gets an unwieldy signature. The verifier reads every result
and every group's errors and writes the verdict: a row per check, never an
exception -- a failed check is a row, not a failed transaction that hides the
checks after it.

An op that raises while its transformer builds the result is caught there: its
slot is None and the error is a row of ``<area>_errors_<g>``, which the verifier
turns into an ``error`` (or ``known``) row. An op whose error surfaces only when
the server evaluates the frame fails the transaction; the monitor stage reports
it and saves the worker's log.
"""

from __future__ import annotations

from collections.abc import Sequence

import polars as pl
from tabsdatak.tableframe import TableFrame

from . import cases as _cases
from . import verdict as _verdict

#: The most checks one transformer carries.
MAX_GROUP = 30
SRC = "src"
OPS = "ops"
_ERROR_SCHEMA = {"name": pl.String, "error": pl.String}


def _cut(text: str) -> str:
    text = " ".join(str(text).split())
    return (
        text
        if len(text) <= _verdict.DETAIL_MAX
        else text[: _verdict.DETAIL_MAX - 3] + "..."
    )


class Area:
    """The lane `name`: `cases` (``TFCase``s) named by `sources` (each one's
    module, for the verdict's ``source``)."""

    def __init__(
        self,
        name: str,
        cases: Sequence[_cases.TFCase],
        sources: Sequence[str],
        max_group: int = MAX_GROUP,
    ) -> None:
        assert len(cases) == len(sources), "a source per case"
        self.name = name
        self.cases = list(cases)
        self.sources = list(sources)
        self.inputs: dict[str, pl.DataFrame] = {}
        self.reads: dict[str, str] = {}
        if len({bool(case.reads) for case in self.cases}) > 1:
            raise ValueError(f"area {name}: some cases read files and some do not")
        for case, source in zip(self.cases, self.sources):
            for table, df in case.inputs.items():
                if table in self.inputs and not self.inputs[table].equals(df):
                    raise ValueError(
                        f"{source}: input {table!r} differs from another case's"
                    )
                path = case.reads.get(table)
                if table in self.reads and self.reads[table] != path:
                    raise ValueError(
                        f"{source}: input {table!r} is read from another path"
                    )
                self.inputs[table] = df
                if path is not None:
                    self.reads[table] = path
        names = [c.name for case in self.cases for c in case.checks]
        dup = sorted({n for n in names if names.count(n) > 1})
        if dup:
            raise ValueError(f"area {name}: checks named twice: {', '.join(dup)}")
        clash = sorted(
            n
            for n in names
            if n in self.inputs
            or n == self.verdict_table
            or n.startswith(f"{name}_errors_")
        )
        if clash:
            raise ValueError(
                f"area {name}: checks named as a table: {', '.join(clash)}"
            )
        self.groups: list[list[int]] = []
        for i, case in enumerate(self.cases):
            last = self.groups[-1] if self.groups else None
            size = sum(len(self.cases[j].checks) for j in last) if last else 0
            if last is not None and size + len(case.checks) <= max_group:
                last.append(i)
            else:
                self.groups.append([i])

    # ------------------------------------------------------------- names --
    @property
    def verdict_table(self) -> str:
        return f"{self.name}_verdict"

    def errors_table(self, g: int) -> str:
        return f"{self.name}_errors_{g}"

    @property
    def checks(self) -> list[tuple[str, _cases.Check]]:
        return [
            (s, c) for case, s in zip(self.cases, self.sources) for c in case.checks
        ]

    @property
    def data(self) -> list:
        return [_cases.Data(df) for df in self.inputs.values()]

    @property
    def input_names(self) -> list[str]:
        return list(self.inputs)

    @property
    def paths(self) -> list[str]:
        """What the publisher reads, a path per input, when the cases read."""
        return [self.reads[n] for n in self.input_names]

    def _group_input_names(self, g: int) -> list[str]:
        names: list[str] = []
        for i in self.groups[g]:
            names += [n for n in self.cases[i].inputs if n not in names]
        return names

    def group_inputs(self, g: int) -> list[str]:
        return [f"{SRC}/{n}" for n in self._group_input_names(g)]

    def group_checks(self, g: int) -> list[str]:
        return [c.name for i in self.groups[g] for c in self.cases[i].checks]

    def group_outputs(self, g: int) -> list[str]:
        return self.group_checks(g) + [self.errors_table(g)]

    @property
    def verify_inputs(self) -> list[str]:
        return [
            f"{OPS}/{n}" for g in range(len(self.groups)) for n in self.group_outputs(g)
        ]

    # ------------------------------------------------------------ worker --
    def publish(self, *slots) -> tuple:
        """The publisher's tables from its source's slots: a glob reads every
        file it matches, a frame each, and they are one table."""
        return tuple(
            _cases.TDK_FN.concat(slot) if isinstance(slot, list) else slot
            for slot in slots
        )

    def transform(self, g: int, *frames: TableFrame) -> tuple:
        """Group `g`'s results, one per check, then its errors table."""
        by_name = dict(zip(self._group_input_names(g), frames))
        out: list = []
        errors: dict[str, list[str]] = {"name": [], "error": []}
        for i in self.groups[g]:
            case = self.cases[i]
            mine = tuple(by_name[n] for n in case.inputs)
            for check in case.checks:
                try:
                    out.append(check.op(_cases.TDK_FN, *mine))
                except Exception as e:  # noqa: BLE001 -- a row, not a failed run
                    out.append(None)
                    errors["name"].append(check.name)
                    errors["error"].append(_cut(f"{type(e).__name__}: {e}"))
        out.append(TableFrame.from_polars(pl.DataFrame(errors, schema=_ERROR_SCHEMA)))
        return tuple(out)

    def verdict(self, *frames) -> TableFrame:
        """The verdict over the verifier's inputs, in `verify_inputs` order."""
        return TableFrame.from_polars(self.judge(*frames))

    def judge(self, *frames) -> pl.DataFrame:
        results: dict[str, object] = {}
        errors: dict[str, str] = {}
        at = 0
        for g in range(len(self.groups)):
            for name in self.group_checks(g):
                results[name] = frames[at]
                at += 1
            raised = _cases.materialize(frames[at])
            at += 1
            if raised is not None:
                errors.update(zip(raised["name"].to_list(), raised["error"].to_list()))
        pl_inputs = {n: df for n, df in self.inputs.items()}
        rows: dict[str, list[str]] = {c: [] for c in _verdict.COLUMNS}
        for case, source in zip(self.cases, self.sources):
            mine = tuple(pl_inputs[n] for n in case.inputs)
            for check in case.checks:
                status, detail = self._judge_one(
                    check, results[check.name], errors, mine
                )
                rows["name"].append(check.name)
                rows["source"].append(source)
                rows["status"].append(status)
                rows["detail"].append(_cut(detail))
        return pl.DataFrame(rows, schema={c: pl.String for c in _verdict.COLUMNS})

    @staticmethod
    def _judge_one(
        check, got, errors: dict[str, str], pl_inputs: tuple
    ) -> tuple[str, str]:
        known = check.known
        if check.name in errors:
            return (_verdict.KNOWN if known else _verdict.ERROR), errors[check.name]
        if check.verify is _cases.IGNORE:
            return _verdict.UNCHECKED, ""
        try:
            _cases.compare(
                check, _cases.materialize(got), _cases.expected_of(check, pl_inputs)
            )
        except Exception as e:  # noqa: BLE001 -- a mismatch is a row
            return (
                _verdict.KNOWN if known else _verdict.FAILED
            ), f"{type(e).__name__}: {e}"
        if known:
            return _verdict.FIXED, f"matches now; was known: {known}"
        return _verdict.OK, ""

    # ----------------------------------------------------------- offline --
    def selfcheck(self) -> pl.DataFrame:
        """The verdict the lane would write, computed offline over
        ``TableFrame.from_polars`` inputs (no storage round trip)."""
        frames: list = []
        tf_inputs = {n: TableFrame.from_polars(df) for n, df in self.inputs.items()}
        for g in range(len(self.groups)):
            frames += list(
                self.transform(g, *(tf_inputs[n] for n in self._group_input_names(g)))
            )
        return self.judge(*frames)
