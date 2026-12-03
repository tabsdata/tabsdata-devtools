#
# Copyright 2026 Tabsdata Inc.
#
"""Check that the subscriber's ``booking_fare.parquet`` holds every row the generated files hold.

    verify_booking_file.py --domain DOMAIN --manifest FILE

After the local volume suite's monitor: ``functions/booking_volume_local.py``
loaded the files ``gen_booking_files.py`` wrote and listed in ``--manifest``,
added ``fare_class`` and wrote ``booking_fare.parquet`` into ``DOMAIN``'s
folder (a folder of parquet parts is read the same way). Only the footers are
read -- the row count, the columns, and ``booking_id``'s range from the row
groups' statistics -- since at billions of rows the metadata is what can be
read back: the rows are the manifest's, the columns the booking's and
``fare_class``, and the ids span exactly what the generator wrote (``1`` to the
last file's ``<file> * 10^10 + rows``). A writer that kept no statistics leaves
the range unchecked, and the note says so.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from tdd import TddError, note, tdd  # on the path: xp runs a python step with it

OUTPUT = "booking_fare.parquet"
COLUMNS = ["booking_id", "flight_id", "seat", "passenger_id", "price", "fare_class"]
#: gen_booking_files.py's ID_STRIDE: each file's booking_id range.
ID_STRIDE = 10**10


def domain_meta(domain: str) -> dict[str, str]:
    """The domain descriptor's meta, from the `ok` event of tdd's JSON stream."""
    out = tdd("domain", "info", "--domain", domain, "--format", "json")
    for line in out.splitlines():
        event = json.loads(line) if line.startswith("{") else {}
        if event.get("event") == "ok" and event.get("descriptors"):
            return event["descriptors"][0]["meta"]
    raise TddError(("domain", "info", "--domain", domain), 0, f"no descriptor in:\n{out}")


def id_range(manifest: dict) -> tuple[int, int]:
    """The booking_id range the generated files hold together."""
    files = manifest["files"]
    first = min(item["index"] for item in files) * ID_STRIDE + 1
    last = max(item["index"] * ID_STRIDE + item["rows"] for item in files)
    return first, last


def check(parts: list[Path], manifest: dict) -> tuple[list[str], str]:
    """What is wrong with the output, one line each, and what was read."""
    import pyarrow.parquet as pq

    rows, low, high, unstated = 0, None, None, 0
    for part in parts:
        meta = pq.ParquetFile(part).metadata
        columns = meta.schema.to_arrow_schema().names
        if columns != COLUMNS:
            return [f"{part.name} has the columns {columns}, expected {COLUMNS}"], ""
        rows += meta.num_rows
        index = columns.index("booking_id")
        for group in range(meta.num_row_groups):
            stats = meta.row_group(group).column(index).statistics
            if stats is None or not stats.has_min_max:
                unstated += 1
                continue
            low = stats.min if low is None else min(low, stats.min)
            high = stats.max if high is None else max(high, stats.max)

    problems = []
    if rows != manifest["rows"]:
        problems.append(f"{OUTPUT} holds {rows} row(s), the files {manifest['rows']}")
    read = f"{rows} rows in {len(parts)} part(s)"
    if unstated:
        return problems, f"{read}; booking_id range unchecked: {unstated} row group(s) without statistics"
    first, last = id_range(manifest)
    if (low, high) != (first, last):
        problems.append(f"{OUTPUT}'s booking_id spans {low}..{high}, the files {first}..{last}")
    return problems, f"{read}, booking_id {low}..{high}"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--domain", required=True, help="the fs domain the subscriber wrote to")
    parser.add_argument("--manifest", required=True, type=Path, help="gen_booking_files.py's --manifest")
    args = parser.parse_args(argv)

    try:
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
        meta = domain_meta(args.domain)
    except (OSError, ValueError, TddError) as e:
        print(e, file=sys.stderr)
        return 1
    output = Path(meta["BASE_PATH"]) / OUTPUT
    if output.is_dir():
        parts = sorted(output.rglob("*.parquet"))
    else:
        parts = [output] if output.is_file() else []
    if not parts:
        print(f"{output}: nothing written", file=sys.stderr)
        return 1
    problems, read = check(parts, manifest)
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    note(f"{OUTPUT}: {read}, as the files")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
