#
# Copyright 2026 Tabsdata Inc.
#
"""Checks and cases: an operation, the frames it runs on, what it must give.

An operation is written ONCE and run twice -- on TableFrames by the lane's
transformer, on the polars inputs when the expectation is polars' -- so it takes
the functions namespace first: ``op(f, *frames)``, using ``f.col`` / ``f.lit`` /
``f.concat`` / ``f.when`` (``tabsdatak.tableframe.functions`` on one path,
``polars`` on the other) and ``pl.<Type>`` for dtypes, which both share.

THE ORACLE. By default a check's expectation is the op re-run in polars: the
TableFrame API is a thin pass-through over polars, so "matches polars" is most
of its specification. That cannot catch a change of polars' own behaviour --
an upgrade would move both sides -- so the checks that pin semantics (windows,
conditionals, aggregations) state their result: ``expected=frame(...)``, a frame
written out. `TFCase.selfcheck` holds those to polars too, offline, so a stated
expectation is right when it is written and an upgrade that moves polars shows
up there as well as live.

ASSERTIONS. Where neither works -- polars has no ``grok``, and a lane that
reads a real file does not know every row it gets -- a check states what must
hold of its result instead: ``Check(name, op, holds(...))`` (`asserts`).

ORDER. Neither storage nor most operations keep row order, so the default
comparison ignores it (`unordered_equal`). An op whose result is ordered sorts
by a unique key itself and is compared with `ordered_equal`.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import TypeAlias, Union

import polars as pl
import tabsdatak.tableframe.functions as TDK_FN
from polars.testing import assert_frame_equal
from tabsdatak.conn.dev import Data
from tabsdatak.tableframe import TableFrame

from .asserts import Holds

Frame: TypeAlias = Union[TableFrame, pl.DataFrame]
CheckOp: TypeAlias = Callable[..., Frame]
Verifier: TypeAlias = Callable[[pl.DataFrame, pl.DataFrame], None]
ExpectedFn: TypeAlias = Callable[..., Union[Frame, None]]


class _Ignore:
    __slots__ = ()

    def __repr__(self) -> str:
        return "IGNORE"


IGNORE = _Ignore()
"""A check that runs through the flow but is not compared (status
``unchecked``): its op must not raise, its result is not judged."""

unordered_equal: Verifier = lambda received, expected: assert_frame_equal(
    received, expected, check_row_order=False
)
ordered_equal: Verifier = lambda received, expected: assert_frame_equal(
    received, expected, check_row_order=True
)


def frame(data: Mapping[str, Sequence], schema: Mapping | None = None) -> ExpectedFn:
    """A stated expectation: the frame `data` makes, whatever the inputs. Held
    to polars too, offline (`TFCase.selfcheck`); an ``expected`` function of
    the inputs is not, being for what polars cannot reproduce."""
    expected = pl.DataFrame(dict(data), schema=schema)

    def stated(*_):
        return expected

    stated.stated = True
    return stated


@dataclass(frozen=True)
class Check:
    """One operation under test, and how its result is judged.

    ``name``     the result table: a letter, then letters, digits or ``_``;
                 unique in its lane.
    ``op``       ``op(f, *frames) -> frame``.
    ``verify``   `unordered_equal` (default), `ordered_equal`, a verifier of
                 its own, `holds(...)` (assertions over the result, no
                 expected frame), or `IGNORE`.
    ``expected`` the expectation, if not the op re-run in polars: a function of
                 the polars inputs returning a frame or ``None`` (`frame`
                 writes one out).
    ``known``    why the result is known to differ: the check then passes
                 while it differs (``known``) and fails once it matches
                 (``fixed``), so the catalog of divergences stays true.
    """

    name: str
    op: CheckOp
    verify: Union[Verifier, _Ignore] = unordered_equal
    expected: Union[ExpectedFn, None] = None
    known: Union[str, None] = None


def materialize(got) -> Union[pl.DataFrame, None]:
    """A result as an eager polars frame without the system columns, or None
    when the table holds no data."""
    if got is None:
        return None
    if isinstance(got, pl.LazyFrame):
        return got.collect()
    if isinstance(got, pl.DataFrame):
        return got
    return got._to_polars_lf().collect()


def expected_of(check: Check, pl_inputs: tuple) -> Union[pl.DataFrame, None]:
    if isinstance(check.verify, Holds):
        return None  # judged by its assertions alone
    raw = (
        check.expected(*pl_inputs)
        if check.expected is not None
        else check.op(pl, *pl_inputs)
    )
    return materialize(raw)


def compare(check: Check, got: Union[pl.DataFrame, None], want) -> None:
    """Raise AssertionError unless `got` is `want`; None is a result like any
    other, both None passing and one None failing. A `holds` check needs a
    result and its assertions."""
    if isinstance(check.verify, Holds):
        assert got is not None, "expected a frame, received None"
        check.verify(got)
        return
    if got is None or want is None:
        assert got is None and want is None, (
            f"expected {'None' if want is None else 'a frame'}, "
            f"received {'None' if got is None else 'a frame'}"
        )
        return
    check.verify(got, want)


class TFCase:
    """The checks of one module over the input frames they share.

    ``inputs`` maps a published table's name to its eager polars frame, in the
    order the frames are handed to each op.

    ``reads`` maps every input to the path its publisher reads it from, a file
    of the lane's source domain read as a LOG (a row per line: ``file``,
    ``message``), instead of publishing the frame. The frame is then the
    offline stand-in for the file, and every check is judged by `holds`: the
    live rows are not the frame's.
    """

    def __init__(
        self,
        inputs: Mapping[str, pl.DataFrame],
        checks: Sequence[Check],
        reads: Union[Mapping[str, str], None] = None,
    ) -> None:
        self.inputs = dict(inputs)
        self.checks = tuple(checks)
        self.reads = dict(reads) if reads else {}
        assert self.checks, "a TFCase needs at least one Check"
        if self.reads:
            assert set(self.reads) == set(self.inputs), "a path per input, or none"
            loose = [c.name for c in self.checks if not isinstance(c.verify, Holds)]
            assert not loose, f"a case that reads files checks with holds(): {loose}"

    @property
    def data(self) -> list[Data]:
        return [Data(df) for df in self.inputs.values()]

    @property
    def output_names(self) -> list[str]:
        return [c.name for c in self.checks]

    def selfcheck(self) -> list[str]:
        """Every check offline, on ``TableFrame.from_polars`` frames (no storage
        round trip: that is the live run's), and every stated expectation also
        against polars. The failures, one line each; none is a pass."""
        frames = tuple(TableFrame.from_polars(df) for df in self.inputs.values())
        pl_inputs = tuple(self.inputs.values())
        failures: list[str] = []
        for check in self.checks:
            if check.verify is IGNORE:
                continue
            try:
                got = materialize(check.op(TDK_FN, *frames))
                compare(check, got, expected_of(check, pl_inputs))
                if check.known:
                    failures.append(f"{check.name}: fixed (known: {check.known})")
            except Exception as e:  # noqa: BLE001 -- every check is reported
                if not check.known:
                    failures.append(f"{check.name}: {type(e).__name__}: {_first(e)}")
            if getattr(check.expected, "stated", False) and not check.known:
                try:
                    polars_got = materialize(check.op(pl, *pl_inputs))
                    compare(check, polars_got, expected_of(check, pl_inputs))
                except Exception as e:  # noqa: BLE001
                    failures.append(
                        f"{check.name}: polars disagrees with the stated result: "
                        f"{type(e).__name__}: {_first(e)}"
                    )
        return failures


def _first(e: BaseException) -> str:
    text = str(e).strip()
    return " ".join(text.split())[:300] if text else ""
