#
# Copyright 2026 Tabsdata Inc.
#
"""The localfile lanes' check step: the files themselves, on disk.

    check.py dest --domain D
    check.py source --domain D --proj P [--profile NAME]

``dest`` reads what the destination lane wrote under the file domain's
``BASE_PATH``: the CSV and JSON files hold `conncheck.ROWS` with a header, the
CSV written with options uses ``;``, the Avro and Parquet files are there, and
the subscriber that returned None wrote no file. ``source`` counts the world
seed's parquet rows on disk and compares the source lane's tables with them:
the wildcard read with the ``city`` files, the last-modified read with the
``country`` files, the read of every file with all of them.

Standard library at import -- the lanes' functions import the file names from
here; ``pyarrow`` comes with the source check's ``reqs``.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from pathlib import Path

from . import conncheck

#: What the destination lane writes, by format, under the domain's root.
OUT = {
    "csv": "lf_out.csv",
    "json": "lf_out.json",
    "avro": "lf_out.avro",
    "parquet": "lf_out.parquet",
    "csv_opts": "lf_out_opts.csv",
    "none": "lf_out_none.parquet",
}
OPTS_SEPARATOR = ";"

#: The source lane's tables and the seed files each reads.
SOURCES = {
    "glob": "parquet/city*.parquet",
    "since": "parquet/country_2*.parquet",
    "multi": "parquet/*.parquet",
}


def _want() -> list[list[str]]:
    return sorted([str(v) for v in row] for row in conncheck.ROWS)


def _csv(path: Path, sep: str) -> list[str]:
    text = path.read_text(encoding="utf-8")
    rows = list(csv.reader(io.StringIO(text), delimiter=sep))
    if not rows or rows[0] != list(conncheck.ROW_COLUMNS):
        return [f"{path.name}: header {rows[:1]}, expected {list(conncheck.ROW_COLUMNS)}"]
    got = sorted(rows[1:])
    return [] if got == _want() else [f"{path.name}: rows {got}, expected {_want()}"]


def _json(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8").strip()
    try:
        docs = json.loads(text)
        docs = docs if isinstance(docs, list) else [docs]
    except json.JSONDecodeError:  # JSON lines
        docs = [json.loads(line) for line in text.splitlines() if line.strip()]
    got = sorted([str(d.get(c)) for c in conncheck.ROW_COLUMNS] for d in docs)
    return [] if got == _want() else [f"{path.name}: rows {got}, expected {_want()}"]


def check_dest(root: Path) -> list[str]:
    problems: list[str] = []
    for fmt, name in OUT.items():
        path = root / name
        if fmt == "none":
            if path.exists():
                problems.append(f"{name}: written, but its subscriber returned None")
            continue
        if not path.is_file() or not path.stat().st_size:
            problems.append(f"{name}: not written under {root}")
            continue
        if fmt == "csv":
            problems += _csv(path, ",")
        elif fmt == "csv_opts":
            problems += _csv(path, OPTS_SEPARATOR)
        elif fmt == "json":
            problems += _json(path)
    return problems


def check_source(root: Path, proj: str, profile: list[str]) -> list[str]:
    import pyarrow.parquet as pq

    from tdd import tdd  # on a python step's path: xp's scriptlib

    problems: list[str] = []
    for table, pattern in SOURCES.items():
        files = sorted(root.glob(pattern))
        if not files:
            problems.append(f"{table}: no seed file matches {pattern} under {root}")
            continue
        want = sum(pq.ParquetFile(f).metadata.num_rows for f in files)
        out = tdd(
            "tdk", "table", "data", "--proj", proj, "--coll", "src", "--name", table,
            "--sql", f"SELECT count(*) AS n FROM {table}", "--format", "jsonb", *profile,
        )  # fmt: skip
        got = [int(r["n"]) for r in json.loads(out).get("rows", [])]
        if got != [want]:
            problems.append(f"{table}: {got} row(s), the {len(files)} file(s) of {pattern} {want}")
    return problems


def main(argv: list[str] | None = None) -> int:
    from tdd import note  # on a python step's path: xp's scriptlib

    from .systems import domain_meta

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=("dest", "source"))
    parser.add_argument("--domain", required=True)
    parser.add_argument("--proj", default="")
    parser.add_argument("--profile", default="")
    args = parser.parse_args(argv)
    profile = ["--profile", args.profile] if args.profile else []
    root = Path(domain_meta(args.domain)["BASE_PATH"])
    if args.action == "dest":
        problems = check_dest(root)
    else:
        problems = check_source(root, args.proj, profile)
    for p in problems:
        note(p)
    if problems:
        return 1
    note(f"{args.action}: the files under {root} hold what the lane wrote and read")
    return 0


if __name__ == "__main__":
    sys.exit(main())
