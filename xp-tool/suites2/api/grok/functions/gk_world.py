#
# Copyright 2026 Tabsdata Inc.
#
"""The world model's CSV read as a log, and grok calls as checks over it.

``TableFrame.grok`` turns one text column into typed columns. Its input here is
real: the ``world`` model's staged CSV, read with ``SrcFileFormat.LOG``, which
throws the CSV's structure away -- a row per LINE, two columns, ``file`` (the
file's name) and ``message`` (the whole line) -- so grok is what puts it back::

    csv/city_<stamp>.csv          LocalFileSrc(format=LOG)      .grok(...)
    1,Kabul,AFG,Kabol,1780000  ->  message: "1,Kabul,AFG,..." ->  city_id  1
                                                                 city_name Kabul ...

THE ORACLE. polars has no grok, so every check states what must hold of its
result (`xpharness.asserts`): columns, dtypes, a probe row, nulls. The probes
are rows of the canonical MySQL ``world`` sample data, whose first rows never
change, and each one is among the `SAMPLE` lines, the offline stand-in for the
file: an assertion holds on both, so it names rows by a predicate and never
counts the whole file.

What the CSV-as-log gives for free: a HEADER line no typed pattern matches (the
null contract, on a real non-match), QUOTED fields with commas inside
(``country``: a comma-counting pattern cannot parse them), and values with
spaces (``North America``: ``%{DATA}`` versus ``%{WORD}``).

A case module builds ``CASE = lines_case(entity, [Check(name, grok(...),
holds(...)), ...])``; the cases of one entity share its lines table.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

import polars as pl
from xpharness.cases import Check, TFCase

#: The columns ``SrcFileFormat.LOG`` gives: the file's name, and the line.
FILE = "file"
MESSAGE = "message"

# The first lines of each entity's staged CSV, verbatim, header included: the
# offline stand-in for the file the publisher reads.
SAMPLE: Mapping[str, tuple[str, ...]] = {
    "city": (
        "id,name,country_code,district,population",
        "1,Kabul,AFG,Kabol,1780000",
        "2,Qandahar,AFG,Qandahar,237500",
        "3,Herat,AFG,Herat,186800",
        "4,Mazar-e-Sharif,AFG,Balkh,127800",
        "5,Amsterdam,NLD,Noord-Holland,731200",
        "6,Rotterdam,NLD,Zuid-Holland,593321",
    ),
    "country_language": (
        "country_code,language,is_official,percentage",
        "ABW,Dutch,T,5.3",
        "ABW,English,F,9.5",
        "ABW,Papiamento,F,76.7",
        "ABW,Spanish,F,7.4",
        "AFG,Balochi,F,0.9",
        "AFG,Dari,T,32.1",
    ),
    "country": (
        "code,name,continent,region,surface_area,indep_year,population,life_expectancy,"
        "gnp,gnp_old,local_name,government_form,head_of_state,capital,code2",
        "ABW,Aruba,North America,Caribbean,193.0,,103000,78.4,828.0,793.0,Aruba,"
        "Nonmetropolitan Territory of The Netherlands,Beatrix,,AW",
        "AFG,Afghanistan,Asia,Southern and Central Asia,652090.0,1919,22720000,45.9,"
        "5976.0,,Afganistan/Afqanestan,Islamic Emirate,Mohammad Omar,1,AF",
        # A quoted EMPTY head_of_state: polars quotes an empty string on write.
        "AND,Andorra,Europe,Southern Europe,468.0,1278,78000,83.5,1630.0,,Andorra,"
        'Parliamentary Coprincipality,"",55,AD',
        # A quoted government_form with a comma in it: more commas than fields.
        "AUS,Australia,Oceania,Australia and New Zealand,7741220.0,1901,18886000,79.8,"
        '351182.0,392911.0,Australia,"Constitutional Monarchy, Federation",'
        "Elisabeth II,,AU",
    ),
}


def header(entity: str) -> str:
    return SAMPLE[entity][0]


def is_header(entity: str) -> pl.Expr:
    return pl.col(MESSAGE) == header(entity)


def is_data(entity: str) -> pl.Expr:
    return pl.col(MESSAGE) != header(entity)


def log_glob(entity: str) -> str:
    """The entity's staged CSV in the file domain. The data plane writes
    ``csv/<entity>_<YYYYMMDD>T<hhmmss_mmm>.csv``: the stamp is globbed from its
    leading ``2`` (the year), because ``country_*`` would also match
    ``country_language_*`` and the source's matcher has no character classes."""
    return f"csv/{entity}_2*.csv"


def lines(entity: str) -> pl.DataFrame:
    """The sample lines shaped as ``SrcFileFormat.LOG`` gives them."""
    rows = SAMPLE[entity]
    return pl.DataFrame(
        {
            FILE: [f"{entity}_20260101T000000_000.csv"] * len(rows),
            MESSAGE: list(rows),
        }
    )


def grok(
    pattern: str,
    schema: Mapping,
    expr: Callable | None = None,
    then: Callable | None = None,
) -> Callable:
    """A check's op: ``log.grok`` of `pattern` with `schema` (capture name ->
    ``ColumnDefinition``) over ``message``, or over ``expr(f)``; then
    ``then(f, result)``, a row-preserving follow-up, when given."""

    def op(f, log):
        out = log.grok(MESSAGE if expr is None else expr(f), pattern, dict(schema))
        return out if then is None else then(f, out)

    return op


def lines_case(entity: str, checks: Sequence[Check]) -> TFCase:
    """The checks over one entity's lines, read from its staged CSV."""
    table = f"{entity}_lines"
    return TFCase({table: lines(entity)}, checks, reads={table: log_glob(entity)})
