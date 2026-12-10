#
# Copyright 2026 Tabsdata Inc.
#
"""Assertions over a result: a check judged by what must hold, not by a frame.

Where no frame can be written out or re-run -- polars has no ``grok``, and a
lane that reads a real file does not know every row it will get -- a check
states what must hold of its result: these columns, these dtypes, this row,
nulls here. ``Check(name, op, holds(...))`` passes when every assertion does.

An assertion must hold on the case's offline inputs (`TFCase.selfcheck`) and
on the live ones, so it names rows by a predicate both share and counts only
what both determine.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import polars as pl


@dataclass(frozen=True)
class Expect:
    """One assertion: ``what`` names it in a failure, ``check`` raises
    AssertionError when it does not hold."""

    what: str
    check: Callable[[pl.DataFrame], None]


class Holds:
    """A check's verifier made of assertions: every one must hold of the
    result. Called as a verifier, it ignores the expected frame."""

    def __init__(self, expects: tuple[Expect, ...]) -> None:
        assert expects, "holds() needs at least one assertion"
        self.expects = expects

    def __call__(self, received: pl.DataFrame, _expected=None) -> None:
        for e in self.expects:
            try:
                e.check(received)
            except AssertionError as exc:
                raise AssertionError(f"[{e.what}] {exc}") from None


def holds(*expects: Expect) -> Holds:
    return Holds(expects)


def has_columns(*names: str) -> Expect:
    """Every named column is present."""

    def check(df: pl.DataFrame) -> None:
        missing = [n for n in names if n not in df.columns]
        assert not missing, f"missing column(s) {missing}; have {df.columns}"

    return Expect(f"has columns {list(names)}", check)


def no_columns(*names: str) -> Expect:
    """No named column is present."""

    def check(df: pl.DataFrame) -> None:
        present = [n for n in names if n in df.columns]
        assert not present, f"unexpected column(s) {present}"

    return Expect(f"no columns {list(names)}", check)


def order(*names: str) -> Expect:
    """The named columns appear in this relative order."""

    def check(df: pl.DataFrame) -> None:
        got = [c for c in df.columns if c in set(names)]
        assert got == list(names), f"column order {got} != {list(names)}"

    return Expect(f"order {list(names)}", check)


def dtypes(**by_column: object) -> Expect:
    """Each named column has exactly this dtype."""

    def check(df: pl.DataFrame) -> None:
        for name, want in by_column.items():
            assert name in df.columns, f"missing column {name!r}; have {df.columns}"
            got = df.schema[name]
            assert got == want, f"{name}: dtype {got} != {want}"

    return Expect(f"dtypes {sorted(by_column)}", check)


def row(where: pl.Expr, **values: object) -> Expect:
    """Exactly one row matches ``where``, and it holds ``values``."""

    def check(df: pl.DataFrame) -> None:
        hit = df.filter(where)
        assert hit.height == 1, f"{hit.height} row(s) match the probe, expected 1"
        for name, want in values.items():
            got = hit[name][0]
            assert got == want, f"{name}: {got!r} != {want!r}"

    return Expect(f"row {sorted(values)}", check)


def nulls(where: pl.Expr, *columns: str) -> Expect:
    """Some row matches ``where``, and every one is null in each named column."""

    def check(df: pl.DataFrame) -> None:
        hit = df.filter(where)
        assert hit.height > 0, "no row matches the predicate, so nothing was asserted"
        for name in columns:
            bad = hit.filter(pl.col(name).is_not_null())
            assert bad.height == 0, (
                f"{name}: {bad.height} of {hit.height} matching row(s) not null "
                f"(first: {bad[name][0]!r})"
            )

    return Expect(f"nulls in {list(columns)}", check)


def filled(*columns: str, where: pl.Expr | None = None) -> Expect:
    """No null in the named columns, over the rows matching ``where`` (every
    row by default), of which there is at least one."""

    def check(df: pl.DataFrame) -> None:
        hit = df if where is None else df.filter(where)
        assert hit.height > 0, "no row to assert on"
        for name in columns:
            n = hit.filter(pl.col(name).is_null()).height
            assert n == 0, f"{name}: {n} of {hit.height} row(s) null"

    return Expect(f"filled {list(columns)}", check)


def count(where: pl.Expr, n: int) -> Expect:
    """Exactly ``n`` rows match ``where``."""

    def check(df: pl.DataFrame) -> None:
        got = df.filter(where).height
        assert got == n, f"{got} row(s) match, expected {n}"

    return Expect(f"count == {n}", check)
