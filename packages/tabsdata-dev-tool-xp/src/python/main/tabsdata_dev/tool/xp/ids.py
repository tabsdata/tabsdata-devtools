#
# Copyright 2026 Tabsdata Inc.
#
"""A suite run's identity: ``XP_ID`` and the ``XP_SHORT_ID`` derived with it.

``XP_ID`` is ``xp_<USER>_<BUILD>_s<SS>_<YYYYMMDD>T<hhmmss>`` (UTC):
tabsdata-os's build identity -- ``$TD_BUILD_USER``, else the OS login, and
``$TD_BUILD_NUMBER``, else ``0`` -- the process's slot and the second the run
began. It names the run's domains (``${xp:name(x)}`` is ``<XP_ID>_x``) and, by
default, the suite run and its project.

``XP_SHORT_ID`` is the same identity in 14 characters,
``<UUU><BB><SS>_<TTTTTT>``, for the names a run leaves inside external
systems, where identifiers are short (Postgres stops at 63 bytes): the user's
first 3 characters, the build's last 2 digits, the slot and the seconds since
2026-01-01T00:00:00Z in base 36, 6 wide -- until 2094, and sorting as the runs
did. Lower case only: Postgres folds an unquoted name to lower case and DB2,
Oracle and Snowflake to upper, so a mixed-case alphabet would make two seconds
one name. Rejected: one base-62 character per field (``a`` and ``A`` fold
together), and ``(YYYY-2026)MMDDhhmmss`` as one number in base 36 (7
characters from 2027).

Two runs one process starts are a second apart at least (`new`): a suite dir's
lanes each get an ID of their own as they are created. Processes started
together keep apart by their slot, two base-36 characters (`SLOTS`): a
one-shot over many suites gives each suite's process its own (`--id-slot`),
so their IDs differ whatever second each one draws. A process given none is
slot ``00``.

Slots are handed out within one invocation only, so two invocations started
in the same second would number theirs alike, and the run that tore down first
removed the other's pointer. So `new` also reserves every ID it makes: an
empty file ``<xp store>/ids/<XP_ID>``, created exclusively, which is atomic
between processes on every OS. An ID another process already holds is passed
over for the next second. A reservation is kept for a day, longer than any
second could come round again.
"""

from __future__ import annotations

import getpass
import os
import pathlib
import re
import threading
import time
from collections.abc import Collection
from datetime import UTC, datetime, timedelta

from tabsdata_dev.common.core import datadir

from . import state

EPOCH = datetime(2026, 1, 1, tzinfo=UTC)
DIGITS = "0123456789abcdefghijklmnopqrstuvwxyz"
SHORT_TIME_WIDTH = 6
SLOT_WIDTH = 2
SLOTS = len(DIGITS) ** SLOT_WIDTH
#: What a suite reads as when no run is behind it (list-suites, list-systems):
#: the shape of a real ID, so the names it makes are the shape of real ones.
PLACEHOLDER = ("xp_user_0_s00_20260101T000000", "use0000_000000")

# Looked up at call time, so a test can run the clock.
clock = time.time
sleep = time.sleep

_lock = threading.Lock()
_last = -1
_slot = 0


def _token(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]+", "_", value).strip("_") or "x"


def build_user() -> str:
    """``$TD_BUILD_USER``, else the OS login, as an identifier token."""
    try:
        login = getpass.getuser()
    except Exception:  # noqa: BLE001 -- no controlling user (odd CI)
        login = os.environ.get("USER") or os.environ.get("USERNAME") or "user"
    return _token(os.environ.get("TD_BUILD_USER") or login)


def build_number() -> str:
    """``$TD_BUILD_NUMBER``, else ``0``, as an identifier token."""
    return _token(os.environ.get("TD_BUILD_NUMBER") or "0")


def base36(n: int, width: int) -> str:
    out = ""
    while n:
        n, d = divmod(n, 36)
        out = DIGITS[d] + out
    return out.rjust(width, "0")


def slot_token(slot: int) -> str:
    if not 0 <= slot < SLOTS:
        raise ValueError(f"slot {slot} is outside 0..{SLOTS - 1}")
    return base36(slot, SLOT_WIDTH)


def make(user: str, build: str, seconds: int, slot: int = 0) -> tuple[str, str]:
    """``(XP_ID, XP_SHORT_ID)`` of a run begun at `seconds` (since the epoch) in
    `slot`."""
    when = datetime.fromtimestamp(seconds, tz=UTC)
    ss = slot_token(slot)
    xp_id = f"xp_{user}_{build}_s{ss}_{when:%Y%m%dT%H%M%S}"
    uuu = re.sub(r"[^a-z0-9]", "", user.lower())[:3].ljust(3, "x")
    bb = (re.sub(r"[^0-9]", "", build)[-2:] or "0").rjust(2, "0")
    since = int((when - EPOCH).total_seconds())
    if since < 0:
        raise ValueError(f"{when:%Y-%m-%d} is before {EPOCH:%Y-%m-%d}")
    return xp_id, f"{uuu}{bb}{ss}_{base36(since, SHORT_TIME_WIDTH)}"


def use_slot(slot: int) -> None:
    """Make every later ID of this process in `slot`."""
    global _slot
    slot_token(slot)
    _slot = slot


#: How long a reservation is kept: a second never comes round again.
RESERVATION_DAYS = 1
_STAMP = re.compile(r"_(\d{8}T\d{6})$")


def reservations() -> pathlib.Path:
    """Where `new` reserves the IDs it makes, in the xp store."""
    return datadir.data_dir(state.TOOL) / "ids"


def reserve(xp_id: str) -> bool:
    """Hold `xp_id` for this process: False when another holds it already."""
    folder = reservations()
    folder.mkdir(parents=True, exist_ok=True)
    try:
        os.close(os.open(folder / xp_id, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
    except FileExistsError:
        return False
    return True


def prune(now: int) -> None:
    """Drop the reservations older than `RESERVATION_DAYS`, by the second in
    their name (a file's times differ by filesystem); one that will not go
    (held open, a scanner) is left for the next run."""
    cutoff = datetime.fromtimestamp(now, tz=UTC) - timedelta(days=RESERVATION_DAYS)
    try:
        entries = list(reservations().iterdir())
    except FileNotFoundError:
        return
    for entry in entries:
        m = _STAMP.search(entry.name)
        if m and datetime.strptime(m[1], "%Y%m%dT%H%M%S").replace(tzinfo=UTC) < cutoff:
            try:
                entry.unlink()
            except OSError:
                pass


def new() -> tuple[str, str]:
    """A fresh ``(XP_ID, XP_SHORT_ID)``, a second after the last this process
    made and one no other process has reserved: no two runs share one."""
    global _last
    user, build = build_user(), build_number()
    with _lock:
        now = int(clock())
        prune(now)
        while True:
            while now <= _last:
                # The clock may pass _last + 1 between the test and here.
                sleep(max(0.0, _last + 1 - clock()))
                now = int(clock())
            _last = now
            made = make(user, build, now, _slot)
            if reserve(made[0]):
                return made


# ------------------------------------------------------------- projects ----
#: A run's project head without --name: its XP_ID without the slot and seconds.
_HEAD = re.compile(rf"^(xp_.+)_s[0-9a-z]{{{SLOT_WIDTH}}}_(\d{{8}}T\d{{4}})\d{{2}}$")
#: The minute in a reserved project name, which lets a reservation go once
#: that minute can no longer come round.
_MINUTE = re.compile(r"_(\d{8}T\d{4})_")


def project_head(xp_id: str) -> str:
    """``xp_<USER>_<BUILD>_<YYYYMMDD>T<HHMM>``: the head of the projects a run
    makes when no --name gives one -- its XP_ID to the minute, without the
    slot. A counter after the leaf keeps the runs of one minute apart."""
    m = _HEAD.match(xp_id)
    if not m:
        raise ValueError(f"{xp_id!r} is not an XP_ID")
    return f"{m[1]}_{m[2]}"


def launched(xp_id: str) -> str:
    """``<YYYYMMDD>T<HHMM>``: when the run `xp_id` names was launched (UTC)."""
    return project_head(xp_id).rsplit("_", 1)[1]


def projects_reserved() -> pathlib.Path:
    """Where `reserve_project` holds the project names it hands out."""
    return datadir.data_dir(state.TOOL) / "projects"


def reserve_project(base: str, taken: Collection[str] = ()) -> str:
    """``<base>_<n>``, the lowest n from 1 that no run holds and no project in
    `taken` (the server's) has, held now: an empty file created exclusively,
    atomic between processes on every OS, so two runs of one minute, or of one
    --name, never draw the same. A --name's reservations last until
    `release_project`, as a name comes back days later; the others, a day past
    their minute."""
    folder = projects_reserved()
    folder.mkdir(parents=True, exist_ok=True)
    _prune_projects(folder, int(clock()))
    n = 1
    while True:
        name = f"{base}_{n}"
        if name in taken:
            n += 1
            continue
        try:
            os.close(os.open(folder / name, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        except FileExistsError:
            n += 1
            continue
        return name


def release_project(name: str) -> None:
    """Free `name` for a later run: its project is gone."""
    try:
        (projects_reserved() / name).unlink(missing_ok=True)
    except OSError:
        pass  # held open by a scanner: the counter only skips it


def _prune_projects(folder: pathlib.Path, now: int) -> None:
    cutoff = datetime.fromtimestamp(now, tz=UTC) - timedelta(days=RESERVATION_DAYS)
    for entry in folder.iterdir():
        m = _MINUTE.search(entry.name)
        if m and datetime.strptime(m[1], "%Y%m%dT%H%M").replace(tzinfo=UTC) < cutoff:
            try:
                entry.unlink()
            except OSError:
                pass


# ------------------------------------------------------------ resolving ----
#: A suite's tokens: ``${xp:NAME}`` or ``${xp:NAME(ARG)}``.
TOKEN_RE = re.compile(r"\$\{xp:([A-Za-z][A-Za-z0-9_-]*)(?:\(([^)]*)\))?\}")
_NAME_ARG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
#: The spellings an older xp read, and what they are now.
RETIRED = {
    "${xp_name(": "${xp:name(NAME)}",
    "${XP_ID}": "${xp:id}",
    "${XP_SHORT_ID}": "${xp:short_id}",
    "${XP_WORK_DIR}": "${xp:dir}",
    "${XP_PROJECT}": "${xp:project}",
}


def resolve(value, xp_id: str, short_id: str, where: str = "suite"):
    """`value` -- a suite, as parsed JSON -- with every ``${xp:name(x)}``,
    ``${xp:id}`` and ``${xp:short_id}`` in its strings replaced. The tokens a
    run fills in as it goes (``${xp:dir}``, ``${xp:project}``) are left for it,
    and so is any other, which the stage that holds it refuses. A malformed
    ``${xp:name(...)}`` is refused, not left to name a domain nobody meant, and
    so is a spelling an older xp read, naming the one it is now."""
    if isinstance(value, list):
        return [resolve(v, xp_id, short_id, where) for v in value]
    if isinstance(value, dict):
        return {k: resolve(v, xp_id, short_id, where) for k, v in value.items()}
    if not isinstance(value, str):
        return value
    for old, new in RETIRED.items():
        if old in value:
            raise ValueError(f"{where}: {old.rstrip('(')} is {new} now (in {value!r})")
    if "${XP_" in value:
        raise ValueError(
            f"{where}: {value!r}: a token is ${{xp:...}} now "
            "(${xp:name(NAME)}, ${xp:id}, ${xp:short_id}, ${xp:dir}, ${xp:project})"
        )

    def one(m: re.Match) -> str:
        token, arg = m.group(1), m.group(2)
        if token == "name":
            if arg is None or not _NAME_ARG.match(arg.strip()):
                raise ValueError(
                    f"{where}: {m.group(0)}: a name is a letter or digit, "
                    "then letters, digits, '_' or '-'"
                )
            return f"{xp_id}_{arg.strip()}"
        if token == "id" and arg is None:
            return xp_id
        if token == "short_id" and arg is None:
            return short_id
        return m.group(0)

    out = TOKEN_RE.sub(one, value)
    if "${xp:name" in out:
        raise ValueError(
            f"{where}: {value!r} has a ${{xp:name(...)}} that does not close"
        )
    return out
