#
# Copyright 2026 Tabsdata Inc.
#

"""_evo_plan — the schema-evolution policy every table destination is held to, as
cases: the frames written, in which order, and what each leaves in its table.

Standard library only: ``evo_frames.py`` builds its publishers' frames from it,
``gen_suites.py`` the subscribers and the suites, and ``scripts/verify_evo.py``
holds the database to it, so none of them can drift. The cases are tabsdata-os'
shared schema policy itests (``testi_tabsdatak.conn.common.sql.schema.policy``)
run end to end through a server:

- ``schema_evolution="strict"`` (every destination's default) refuses a batch with
  a column the table lacks or a wider type; ``"update"`` adds the column and
  widens the type.
- A column the batch lacks is written NULL either way, and a merge keeps the
  stored value in the rows it updates.
- A refused write leaves the table as it was, and says why: ``SQL_COMMON_10``.

Every case owns its table and is written in two PHASES, each phase a set of
publishers triggered one at a time (a non-detached ``tdk fn trigger``, which
waits for the subscribers): phase 1 makes every table -- a ``replace`` of the
seed frame, or a merge's first batch -- and phase 2 writes the frame under test.
A publisher feeds one subscriber per case that writes it, so the cases of a
phase run side by side on tables of their own. A write that is refused
has a publisher of its own and is triggered after the others: its transaction
fails, and nothing that should succeed shares it.

A non-detached ``tdk fn trigger`` exits non-zero when a run of its plan failed, so
a publisher whose writes may fail is triggered by ``verify_evo.py --trigger``,
which reads the subscribers' workers instead (``tdk worker list``): each must have
run to the end, and only one whose write may fail may have failed. After each
phase every table must hold exactly its state, read from the
database itself; and a refused write's subscriber must have failed with the
refusal, read from its worker's log -- a table left alone because its subscriber
never ran is not a refusal.
"""

from __future__ import annotations

from typing import NamedTuple

ID, NAME, SCORE, EXTRA, OP = "id", "name", "score", "extra", "op"
STRICT, UPDATE = "strict", "update"
APPEND, REPLACE, MERGE = "append", "replace", "merge"
BEYOND_INT32 = 2**40

#: What a refused write's worker log says (tabsdatak.conn.common.sql.error).
REFUSAL_CODE = "SQL_COMMON_10"
REFUSAL_TEXT = "does not allow the change"


class Frame(NamedTuple):
    """A publisher's frame: columns as (name, polars type name), rows in order."""

    columns: tuple[tuple[str, str], ...]
    rows: tuple[tuple, ...]


_BASE = ((ID, "Int64"), (NAME, "String"), (SCORE, "Int64"))
_ADDED = (*_BASE, (EXTRA, "String"))
_LACKING = ((ID, "Int64"), (NAME, "String"))
_NARROW = ((ID, "Int64"), (NAME, "String"), (SCORE, "Int32"))

#: publisher (and its output table) -> the frame it publishes.
FRAMES: dict[str, Frame] = {
    "evo_base": Frame(_BASE, ((1, "one", 10),)),
    "evo_narrow": Frame(_NARROW, ((1, "one", 10),)),
    "evo_merge_first": Frame((*_BASE, (OP, "String")), ((1, "one", 10, "i"),)),
    "evo_added": Frame(_ADDED, ((2, "two", 20, "x"),)),
    "evo_added_refused": Frame(_ADDED, ((2, "two", 20, "x"),)),
    "evo_lacking": Frame(_LACKING, ((2, "two"),)),
    "evo_wide": Frame(_BASE, ((2, "two", BEYOND_INT32),)),
    "evo_wide_strict": Frame(_BASE, ((2, "two", BEYOND_INT32),)),
    "evo_fitting": Frame(_BASE, ((2, "two", 20),)),
    "evo_merge_lacking": Frame(
        (*_LACKING, (OP, "String")), ((1, "uno", "u"), (2, "two", "i"))
    ),
    "evo_merge_added": Frame((*_ADDED, (OP, "String")), ((2, "two", 20, "x", "i"),)),
    "evo_merge_added_refused": Frame(
        (*_ADDED, (OP, "String")), ((2, "two", 20, "x", "i"),)
    ),
}


class State(NamedTuple):
    """A table's columns (as a set: order and case are the database's) and its
    rows over those columns, in that order."""

    columns: tuple[str, ...]
    rows: tuple[tuple, ...]


class Write(NamedTuple):
    publisher: str
    mode: str
    evolution: str


class Case(NamedTuple):
    name: str
    #: What it proves, for the check's messages.
    what: str
    merge: bool
    seed: Write
    #: None: the case is its seed alone.
    write: Write | None
    #: The table after phase 1.
    seeded: State
    #: The table after phase 2; more than one when the database decides.
    final: tuple[State, ...]
    #: Whether the phase-2 write must be refused (with REFUSAL_CODE).
    refused: bool = False
    #: Whether ``final`` needs a column widened to a wider type: on a database
    #: that widens none (``Destination.widens``) the write is refused instead.
    widening: bool = False


_SEEDED = State((ID, NAME, SCORE), ((1, "one", 10),))
_WITH_EXTRA = State((ID, NAME, SCORE, EXTRA), ((1, "one", 10, None), (2, "two", 20, "x")))
_MISSING = State((ID, NAME, SCORE), ((1, "one", 10), (2, "two", None)))
_WIDENED = State((ID, NAME, SCORE), ((1, "one", 10), (2, "two", BEYOND_INT32)))

CASES: tuple[Case, ...] = (
    Case(
        "created_exact",
        "a created table has only the batch's columns",
        False,
        Write("evo_base", REPLACE, STRICT),
        None,
        _SEEDED,
        (_SEEDED,),
    ),
    Case(
        "strict_new_column",
        "strict refuses a new column",
        False,
        Write("evo_base", REPLACE, STRICT),
        Write("evo_added_refused", APPEND, STRICT),
        _SEEDED,
        (_SEEDED,),
        refused=True,
    ),
    Case(
        "update_new_column",
        "update adds a new column, NULL in the rows before it",
        False,
        Write("evo_base", REPLACE, STRICT),
        Write("evo_added", APPEND, UPDATE),
        _SEEDED,
        (_WITH_EXTRA,),
    ),
    Case(
        "strict_missing_column",
        "strict writes a column the batch lacks NULL",
        False,
        Write("evo_base", REPLACE, STRICT),
        Write("evo_lacking", APPEND, STRICT),
        _SEEDED,
        (_MISSING,),
    ),
    Case(
        "update_missing_column",
        "update writes a column the batch lacks NULL",
        False,
        Write("evo_base", REPLACE, STRICT),
        Write("evo_lacking", APPEND, UPDATE),
        _SEEDED,
        (_MISSING,),
    ),
    # A wider type of the same kind is the database's to take or refuse under
    # strict: a 32-bit column can hold 2**40 nowhere, but some databases have
    # one integer type only, so the batch is not wider there.
    Case(
        "strict_wider_type",
        "strict leaves a wider integer to the database, which refuses it or holds it",
        False,
        Write("evo_narrow", REPLACE, STRICT),
        Write("evo_wide_strict", APPEND, STRICT),
        _SEEDED,
        (_SEEDED, _WIDENED),
    ),
    # The usual shape of the case above: polars integers are 64-bit, and a table
    # made elsewhere has 32-bit columns. Values that fit are taken.
    Case(
        "strict_fitting_type",
        "strict takes a wider integer into a 32-bit column when its values fit",
        False,
        Write("evo_narrow", REPLACE, STRICT),
        Write("evo_fitting", APPEND, STRICT),
        _SEEDED,
        (State((ID, NAME, SCORE), ((1, "one", 10), (2, "two", 20))),),
    ),
    Case(
        "update_wider_type",
        "update widens a 32-bit integer column to hold 2**40",
        False,
        Write("evo_narrow", REPLACE, STRICT),
        Write("evo_wide", APPEND, UPDATE),
        _SEEDED,
        (_WIDENED,),
        widening=True,
    ),
    Case(
        "merge_strict_missing_column",
        "a strict merge keeps the stored value of a column the batch lacks",
        True,
        Write("evo_merge_first", MERGE, STRICT),
        Write("evo_merge_lacking", MERGE, STRICT),
        _SEEDED,
        (State((ID, NAME, SCORE), ((1, "uno", 10), (2, "two", None))),),
    ),
    Case(
        "merge_update_missing_column",
        "an update merge keeps the stored value of a column the batch lacks",
        True,
        Write("evo_merge_first", MERGE, UPDATE),
        Write("evo_merge_lacking", MERGE, UPDATE),
        _SEEDED,
        (State((ID, NAME, SCORE), ((1, "uno", 10), (2, "two", None))),),
    ),
    Case(
        "merge_strict_new_column",
        "a strict merge refuses a new column",
        True,
        Write("evo_merge_first", MERGE, STRICT),
        Write("evo_merge_added_refused", MERGE, STRICT),
        _SEEDED,
        (_SEEDED,),
        refused=True,
    ),
    Case(
        "merge_update_new_column",
        "an update merge adds a new column",
        True,
        Write("evo_merge_first", MERGE, UPDATE),
        Write("evo_merge_added", MERGE, UPDATE),
        _SEEDED,
        (_WITH_EXTRA,),
    ),
)

#: The merge key and marker every merge case writes with.
MERGE_KEY, MERGE_OP = ID, OP


class Destination(NamedTuple):
    #: Whether it takes ``if_table_exists="merge"`` (and runs the merge cases).
    merge: bool = False
    #: The ``<system>.schema_evolution_engine`` an update merge has to name: a
    #: warehouse's native evolution does not apply to MERGE, so ``update`` alone
    #: is refused there (``SQL_COMMON_11``). Every other write leaves the engine
    #: out -- it is the destination's to choose, and naming it is refused too.
    merge_update_engine: str | None = None
    #: Whether a write creates its table; one that cannot (StarRocks) has the
    #: check's setup create each seeded table first, with the seed's types.
    creates: bool = True
    #: Whether a write makes a 32-bit column 64-bit when it creates the table --
    #: the SQL databases do (PostgreSQL makes it bigint) -- so the setup creates
    #: the narrow tables with DDL and their seeds append into them, as the
    #: tabsdata-os widening itests do; otherwise "wider" would compare equals.
    narrow_ddl: bool = False
    #: Whether ``update`` widens a column's type. Redshift alters only a
    #: VARCHAR's length, so it refuses a wider integer that does not fit
    #: (``SQL_COMMON_10``) under either setting.
    widens: bool = True
    #: The cases the lane runs, by name; None: every case it can (``merge``).
    #: Two systems of one connector split the cases between them, so each runs
    #: once.
    only: tuple[str, ...] | None = None


#: lane -> what the destination does. The lane name is the system's family name
#: in tabsdatak.conn (``mssql`` runs on an ``mssqlserver`` system).
DESTINATIONS: dict[str, Destination] = {
    "postgres": Destination(narrow_ddl=True),
    "mysql": Destination(narrow_ddl=True),
    "mssql": Destination(narrow_ddl=True),
    "oracle": Destination(narrow_ddl=True),
    "db2": Destination(narrow_ddl=True),
    "clickhouse": Destination(),
    "starrocks": Destination(creates=False),
    "databricks": Destination(merge=True),
    "snowflake": Destination(merge=True, merge_update_engine="iceberg"),
    "bigquery": Destination(merge=True, merge_update_engine="iceberg"),
    # Iceberg tables: a created one keeps a 32-bit column 32-bit, and there is no
    # merge.
    "awsglue": Destination(),
    # One connector on two systems, the cases split between them: strict on the
    # provisioned cluster, update on the serverless workgroup. A created table
    # keeps a 32-bit column INTEGER, and no engine is named: the connector always
    # evolves the table itself and refuses one.
    "redshiftprovisioned": Destination(merge=True, widens=False, only=(
        "created_exact", "strict_new_column", "strict_missing_column",
        "strict_wider_type", "strict_fitting_type",
        "merge_strict_missing_column", "merge_strict_new_column",
    )),
    "redshiftserverless": Destination(merge=True, widens=False, only=(
        "update_new_column", "update_missing_column", "update_wider_type",
        "merge_update_missing_column", "merge_update_new_column",
    )),
}


def engine(lane: str, w: Write) -> str | None:
    """The engine a write names in its ``dest_cfg``, None when it names none."""
    if w.mode == MERGE and w.evolution == UPDATE:
        return DESTINATIONS[lane].merge_update_engine
    return None


def tables(lane: str) -> list[tuple[Case, str]]:
    """Every (case, table) of a lane."""
    return [(c, table(c)) for c in cases(lane)]


def case(name: str) -> Case:
    for c in CASES:
        if c.name == name:
            return c
    raise KeyError(name)


def cases(lane: str) -> tuple[Case, ...]:
    """The cases a lane runs: every append case, and the merge cases when its
    destination merges -- or the ones it names."""
    d = DESTINATIONS[lane]
    return tuple(
        c for c in CASES
        if (d.merge or not c.merge) and (d.only is None or c.name in d.only)
    )


def refused(lane: str, c: Case) -> bool:
    """Whether the case's phase-2 write must be refused on the lane."""
    return c.refused or (c.widening and not DESTINATIONS[lane].widens)


def final(lane: str, c: Case) -> tuple[State, ...]:
    """The case's table after phase 2 on the lane: as seeded where a refused
    widening leaves it."""
    return (c.seeded,) if c.widening and not DESTINATIONS[lane].widens else c.final


def table(c: Case) -> str:
    """The case's table: ``evo_<case>``."""
    return f"evo_{c.name}"


def subscriber(c: Case, phase: int) -> str:
    """The subscriber writing the case's phase (1: seed, 2: write)."""
    return f"{table(c)}_{'seed' if phase == 1 else 'write'}"


def may_fail(lane: str, c: Case) -> bool:
    """Whether the case's phase-2 write may fail on the lane: it must, or the
    database decides."""
    return refused(lane, c) or len(final(lane, c)) > 1


def publishers(phase: int, lane: str) -> list[str]:
    """The phase's publishers, in trigger order: the ones whose writes succeed,
    then the ones whose writes may fail -- a failed transaction is never ahead
    of one that has to succeed."""
    writes = [
        (c.seed if phase == 1 else c.write, phase == 2 and may_fail(lane, c))
        for c in cases(lane)
    ]
    out: list[str] = []
    for failing in (False, True):
        for w, fails in writes:
            if w is not None and fails == failing and w.publisher not in out:
                out.append(w.publisher)
    return out


def made_by_setup(lane: str, c: Case) -> bool:
    """Whether the check's setup creates the case's table (with the seed frame's
    types) rather than its seed write."""
    d = DESTINATIONS[lane]
    if c.seed.mode != REPLACE:
        return False
    return not d.creates or (d.narrow_ddl and c.seed.publisher == "evo_narrow")


def seed(lane: str, c: Case) -> Write:
    """The case's phase-1 write on a lane: an append into a table the setup made
    and the write could otherwise create (a replace would drop it and create its
    own); StarRocks' replace only truncates, so it keeps its replace."""
    d = DESTINATIONS[lane]
    if made_by_setup(lane, c) and d.creates:
        return c.seed._replace(mode=APPEND)
    return c.seed
