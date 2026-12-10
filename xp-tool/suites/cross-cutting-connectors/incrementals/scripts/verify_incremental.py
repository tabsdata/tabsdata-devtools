#
# Copyright 2026 Tabsdata Inc.
#
"""Check what two runs of a file publisher left in Tabsdata against its `incremental`.

    verify_incremental.py --proj P --coll C --ops FILE [--entity NAME] [--key COLUMN]
                          [--profile NAME]

A file source's `incremental` says what a run that takes no file hands the
function for a path:

- `True` (the default): one empty frame with the columns of the last run that
  had data for it, or nothing when no run has had data yet;
- `False`: nothing, ever -- the data of the earlier runs is still valid.

The suite's publishers are `<scenario>_<mode>` (SCENARIOS, MODES), each triggered
exactly twice, and each writes two tables: `<name>_seen`, one row a run saying
how many frames it was handed and their columns, and `<name>_data`, the frames
concatenated, `None` when there was none. Both are read back, version by version
(a version is a run), and held to the setting:

  the run took a file        handed one frame with the entity's columns and the
                             file column; the version holds exactly the rows
                             staged in that file (`--ops`, the domain's trail)
  no file, True, data before handed one frame with the columns of that earlier
                             run; the version is new data: no rows, the schema
                             of the earlier version
  no file, False, data       handed nothing; the version changed no data and
  before                     still reads as the earlier one: its schema, its rows
  no file, no data before    handed nothing, whatever the setting; the version
                             holds no data at all -- no columns, no rows

The staged files are the trail's runs, in order: every `--entity` insert of one
`tdd domain` call is one file.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from tdd import listing, note, tdd  # on the path: xp runs a python step with it

#: Scenario -> the staged file (its index in the trail) each of its two runs
#: takes, None for a run that finds no new file. What the suite's timeline does.
SCENARIOS = {
    "nn": (None, None),
    "nf": (None, 0),
    "fn": (0, None),
    "ff": (0, 1),
}

#: Publisher name suffix -> its `incremental`.
MODES = {"inc": True, "rep": False}

#: The column a file source adds to every frame, unless told to drop it.
FILE_COLUMN = "@td.file.path"

#: The most rows `tdk table data` returns at once.
MAX_ROWS = 1000

#: `--profile NAME` for every tdk call, or nothing.
PROFILE: list[str] = []


def tdk(*args: str, fmt: str = "json") -> object:
    return json.loads(tdd("tdk", *args, "--format", fmt, *PROFILE))


def table_data(*args: str) -> dict:
    """`tdk table data` as its jsonb document -- columns, rows, truncated --
    whoever runs it. Its `json` is the bare rows of tdk 2.2 for a person and
    that document only for an agent, so a run from a terminal broke here."""
    return tdk("table", "data", *args, fmt="jsonb")


def versions(target: list[str]) -> list[dict]:
    """The table's committed versions, oldest first: one per run."""
    return list(reversed(listing("table", "versions", *target, *PROFILE)))


def schema(target: list[str], version: dict) -> list[tuple[str, str]] | None:
    """The version's columns as Tabsdata tells them, the source's metadata ones
    included -- or None for a version that holds no data: one a run that
    returned nothing wrote before any data, which lists no column count and
    whose schema tdk refuses to read."""
    if version.get("column_count") is None:
        return None
    columns = tdk("table", "schema", *target, "--version", version["id"], "--extra-cols", "meta")
    return [(column["name"], column["type"]) for column in columns]


def keys(target: list[str], table: str, version: str, key: str) -> list:
    """Every value of `key` in the version, sorted."""
    data = table_data(
        *target, "--version", version, "--len", str(MAX_ROWS),
        "--sql", f'SELECT "{key}" FROM "{table}"',
    )
    if data.get("truncated"):
        raise SystemExit(f"{table}@{version} holds more than {MAX_ROWS} rows: stage smaller files")
    return sorted(row[key] if isinstance(row, dict) else row[0] for row in data["rows"])


def seen(target: list[str], version: str) -> tuple[int, list[list[tuple[str, str]]]]:
    """What the run was handed: how many frames, and each one's columns."""
    [row] = table_data(*target, "--version", version)["rows"]
    frames = [[(name, dtype) for name, dtype in frame] for frame in json.loads(row["columns"])]
    return row["frames"], frames


def staged(ops: Path, entity: str) -> list[list[dict]]:
    """The rows of each staged file of `entity`, in the order staged."""
    files: dict[str, list[dict]] = {}
    for line in ops.read_text(encoding="utf-8").splitlines():
        op = json.loads(line) if line.strip() else {}
        if op.get("entity") == entity and op.get("op") == "insert":
            files.setdefault(op["run"], []).append(op["row"])
    return list(files.values())


def check_publisher(args, name: str, takes: tuple, incremental: bool,
                    files: list[list[dict]]) -> list[str]:
    problems: list[str] = []
    fail = lambda run, text: problems.append(f"{name} run {run}: {text}")  # noqa: E731
    where = ["--proj", args.proj, "--coll", args.coll]
    seen_at, data_at = [*where, "--name", f"{name}_seen"], [*where, "--name", f"{name}_data"]
    seen_versions, data_versions = versions(seen_at), versions(data_at)
    if len(seen_versions) != len(takes) or len(data_versions) != len(takes):
        return [
            f"{name}: expected {len(takes)} runs, found {len(seen_versions)} version(s) of "
            f"{name}_seen and {len(data_versions)} of {name}_data"
        ]

    #: The last run that had data: what it was handed, and the version it wrote.
    last_columns: list[tuple[str, str]] | None = None
    last_version: dict | None = None
    last_keys: list | None = None
    for run, (take, seen_version, version) in enumerate(
        zip(takes, seen_versions, data_versions), start=1
    ):
        frames, columns = seen(seen_at, seen_version["id"])
        stored = schema(data_at, version)
        rows, changed = version.get("row_count"), version.get("data_changed")

        if take is not None:
            file = files[take]
            wanted = [*file[0], FILE_COLUMN]
            if frames != 1:
                fail(run, f"a file was there, yet the function was handed {frames} frame(s)")
            elif [column for column, _ in columns[0]] != wanted:
                fail(run, f"handed columns {[c for c, _ in columns[0]]}, expected {wanted}")
            if not changed:
                fail(run, "its version does not say the data changed")
            if stored is None:
                fail(run, "its version holds no data")
            else:
                if [column for column, _ in stored] != wanted:
                    fail(run, f"table columns {[c for c, _ in stored]}, expected {wanted}")
                if last_version is not None and stored != last_version["schema"]:
                    fail(run, f"table schema {stored} differs from the earlier {last_version['schema']}")
                found = keys(data_at, f"{name}_data", version["id"], args.key)
                expected = sorted(row[args.key] for row in file)
                if rows != len(file) or found != expected:
                    fail(run, f"holds {rows} row(s) with {len(found)} key(s), not the "
                              f"{len(file)} staged in file {take + 1}")
                last_keys = found
            last_columns = columns[0] if columns else None
            last_version = {**version, "schema": stored}
            continue

        # No new file for this run.
        if last_version is None:
            # No data yet: nothing to hand, whatever the setting.
            if frames != 0:
                fail(run, f"no file and no earlier data, yet handed {frames} frame(s)")
            if stored is not None or changed or rows is not None:
                fail(run, f"no file and no earlier data, yet its version holds data "
                          f"(columns {stored}, {rows} row(s), data_changed {changed})")
        elif incremental:
            if frames != 1:
                fail(run, f"incremental: no new file, expected one empty frame, handed {frames}")
            elif columns[0] != last_columns:
                fail(run, f"incremental: the empty frame's columns {columns[0]} are not the "
                          f"last data run's {last_columns}")
            if stored != last_version["schema"]:
                fail(run, f"incremental: table schema {stored} is not the earlier "
                          f"{last_version['schema']}")
            if rows != 0 or not changed:
                fail(run, f"incremental: expected a new version with no rows, found "
                          f"{rows} row(s), data_changed {changed}")
        else:
            if frames != 0:
                fail(run, f"not incremental: no new file, yet handed {frames} frame(s)")
            if changed:
                fail(run, "not incremental: its version says the data changed")
            if stored != last_version["schema"]:
                fail(run, f"not incremental: table schema {stored} is not the earlier "
                          f"{last_version['schema']}")
            elif keys(data_at, f"{name}_data", version["id"], args.key) != last_keys:
                fail(run, "not incremental: the table no longer reads as the earlier data")
    return problems


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--proj", required=True, help="the run's project")
    parser.add_argument("--coll", required=True, help="the publishers' collection")
    parser.add_argument("--ops", required=True, type=Path,
                        help="the domain's --emit-ops trail: what each staged file holds")
    parser.add_argument("--entity", default="accounts", help="the entity the publishers read")
    parser.add_argument("--key", default="account_id", help="a column unique in the entity")
    parser.add_argument("--profile", default="", help="tdk's --profile; empty: its default connection")
    args = parser.parse_args(argv)
    if args.profile:
        PROFILE[:] = ["--profile", args.profile]

    files = staged(args.ops, args.entity)
    needed = 1 + max(take for takes in SCENARIOS.values() for take in takes if take is not None)
    if len(files) != needed:
        print(f"{args.ops}: {len(files)} staged file(s) of {args.entity}, expected {needed}",
              file=sys.stderr)
        return 1

    problems: list[str] = []
    checked = 0
    for scenario, takes in SCENARIOS.items():
        for mode, incremental in MODES.items():
            problems += check_publisher(args, f"{scenario}_{mode}", takes, incremental, files)
            checked += len(takes)
    if problems:
        print("incremental check failed:", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        note(f"{len(problems)} problem(s) in {checked} runs")
        return 1
    summary = f"{checked} runs of {len(SCENARIOS) * len(MODES)} publishers as documented"
    print(summary)
    note(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
