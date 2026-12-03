#
# Copyright 2026 Tabsdata Inc.
#
"""Write airportdb ``booking`` rows into a file domain as parquet files of a given total size.

    gen_booking_files.py --domain DOMAIN --files 16 --total-gb 100 --manifest FILE

The domain is an s3 one or an fs one, told apart by its descriptor: an s3
domain has a ``BUCKET``. The files are ``booking/booking_<nn>.parquet`` under
the domain's ``BASE_PATH`` -- a key prefix in the bucket, or a local folder --
which is the file connectors' ``base_path`` (xp maps it), so a publisher reads
them as ``booking/booking_*.parquet``. Destroying the domain removes them.

The schema is the one the file data plane stages ``airportdb.booking`` with
(``tdd domain create-data`` on a file domain): ``booking_id``, ``flight_id`` and
``passenger_id`` Int64, ``seat`` String, ``price`` Float64. ``create-data`` builds
every row in memory before it writes, so a load this size is written here
instead: each file by a process of its own, one row group at a time, streamed
to its place -- to S3 as a multipart upload -- so memory never holds a file,
nor, for S3, does local disk.

A file is done when its bytes reach ``total / files``: the size is the target,
not the row count, since how well a row group compresses decides how many rows
a gigabyte holds (~10 bytes a row with zstd: 100 GB is ~10 billion rows). ``GB``
is 10^9 bytes. Every file gets a range of ``booking_id`` of its own
(``<file> * 10^10 + n``), so the ids are unique across files written side by
side; ``flight_id`` changes every 150 bookings, as ``gen_bookings`` fills a
flight; ``passenger_id``, ``seat`` and ``price`` are drawn from a generator
seeded per file and row group, so a run with the same ``--seed`` writes the
same rows.

``--manifest`` gets the files written, their index, rows and bytes, as JSON:
what the suite's check holds the far end to. The step's note says the total and
the rate; to S3 the rate is the upload's, as a laptop's uplink, not the
generation, is what bounds it.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from tdd import TddError, note, tdd  # on the path: xp runs a python step with it

GB = 10**9
#: Each file's ``booking_id`` range; far above the rows a file of any sane size holds.
ID_STRIDE = 10**10
BOOKINGS_PER_FLIGHT = 150
PASSENGERS = 50_000_000
SEATS = [f"{row:02d}{letter}" for row in range(1, 51) for letter in "ABCDEF"]
PRICE_MIN, PRICE_MAX = 45.0, 1500.0


def domain_meta(domain: str) -> dict[str, str]:
    """The domain descriptor's meta. `--format json` is tdd's event stream, one
    JSON object a line; the descriptors are fields of the run's `ok` event."""
    out = tdd("domain", "info", "--domain", domain, "--format", "json")
    for line in out.splitlines():
        event = json.loads(line) if line.startswith("{") else {}
        if event.get("event") == "ok" and event.get("descriptors"):
            return event["descriptors"][0]["meta"]
    raise TddError(("domain", "info", "--domain", domain), 0, f"no descriptor in:\n{out}")


def _schema():
    import pyarrow as pa

    return pa.schema(
        [
            ("booking_id", pa.int64()),
            ("flight_id", pa.int64()),
            ("seat", pa.string()),
            ("passenger_id", pa.int64()),
            ("price", pa.float64()),
        ]
    )


def _row_group(file_index: int, start: int, rows: int, seed: int):
    """Rows ``start`` .. ``start + rows`` of file ``file_index``."""
    import numpy as np
    import pyarrow as pa

    rng = np.random.default_rng([seed, file_index, start])
    local = np.arange(start, start + rows, dtype=np.int64)
    booking_id = file_index * ID_STRIDE + local + 1
    return pa.table(
        {
            "booking_id": booking_id,
            "flight_id": (booking_id - 1) // BOOKINGS_PER_FLIGHT + 1,
            "seat": pa.array(SEATS).take(rng.integers(0, len(SEATS), rows)),
            "passenger_id": rng.integers(1, PASSENGERS + 1, rows, dtype=np.int64),
            "price": np.round(rng.uniform(PRICE_MIN, PRICE_MAX, rows), 2),
        },
        schema=_schema(),
    )


def location(meta: dict[str, str], rel: str = "") -> str:
    """Where ``rel`` (a ``/``-separated path under the domain) lives, as pyarrow
    names it: ``<bucket>/<key>`` in S3, an absolute path with ``/`` locally (what
    pyarrow's local filesystem takes on every OS, a drive letter included)."""
    if meta.get("BUCKET"):
        key = "/".join(part for part in (meta["BASE_PATH"].strip("/"), rel) if part)
        return f"{meta['BUCKET']}/{key}"
    return Path(meta["BASE_PATH"], *rel.split("/")).as_posix()


def _filesystem(meta: dict[str, str]):
    from pyarrow import fs

    if meta.get("BUCKET"):
        return fs.S3FileSystem(
            access_key=meta.get("ACCESS_KEY") or None,
            secret_key=meta.get("SECRET_KEY") or None,
            region=meta.get("REGION") or None,
        )
    return fs.LocalFileSystem()


def write_file(
    meta: dict[str, str], rel: str, file_index: int, target: int, group_rows: int, seed: int
) -> dict:
    """Stream one file to ``rel`` under the domain until it holds ``target`` bytes."""
    import pyarrow.parquet as pq

    filesystem = _filesystem(meta)
    path = location(meta, rel)
    if not meta.get("BUCKET"):
        Path(path).parent.mkdir(parents=True, exist_ok=True)  # S3 has no folders to make
    began = time.monotonic()
    rows = 0
    with filesystem.open_output_stream(path) as out:
        writer = pq.ParquetWriter(out, _schema(), compression="zstd")
        try:
            while out.tell() < target:
                writer.write_table(_row_group(file_index, rows, group_rows, seed))
                rows += group_rows
        finally:
            writer.close()
        size = out.tell()
    return {
        "path": rel,
        "index": file_index,
        "rows": rows,
        "bytes": size,
        "seconds": round(time.monotonic() - began, 1),
    }


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--domain", required=True, help="the s3 or fs domain the files go to")
    parser.add_argument("--files", type=int, default=16, help="how many files (default: 16)")
    parser.add_argument(
        "--total-gb", type=float, default=100.0, help="their size together, in 10^9 bytes (default: 100)"
    )
    parser.add_argument("--folder", default="booking", help="the folder under the domain (default: booking)")
    parser.add_argument(
        "--row-group-rows", type=int, default=4_000_000, help="rows a row group (default: 4000000)"
    )
    parser.add_argument(
        "--workers", type=int, default=0, help="files written at once (default: one a CPU, at most --files)"
    )
    parser.add_argument("--seed", type=int, default=1, help="the data's seed (default: 1)")
    parser.add_argument("--manifest", required=True, type=Path, help="where to write what was written, as JSON")
    args = parser.parse_args(argv)
    if args.files < 1 or args.total_gb <= 0 or args.row_group_rows < 1:
        print("--files, --total-gb and --row-group-rows must be positive", file=sys.stderr)
        return 1

    try:
        meta = domain_meta(args.domain)
    except TddError as e:
        print(e, file=sys.stderr)
        return 1
    if not meta.get("BASE_PATH", "").strip("/"):
        print(f"{args.domain}: no BASE_PATH in its descriptor -- not a file domain?", file=sys.stderr)
        return 1
    where = f"s3://{location(meta, args.folder)}" if meta.get("BUCKET") else location(meta, args.folder)

    target = int(args.total_gb * GB / args.files)
    workers = args.workers or min(args.files, os.cpu_count() or 4)
    print(
        f"writing {args.files} file(s) of {target / GB:.2f} GB to {where}/, "
        f"{workers} at a time",
        flush=True,
    )
    began = time.monotonic()
    written: list[dict] = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = [
            pool.submit(
                write_file,
                meta,
                f"{args.folder}/booking_{index:02d}.parquet",
                index,
                target,
                args.row_group_rows,
                args.seed,
            )
            for index in range(args.files)
        ]
        failed = 0
        for future in as_completed(futures):
            try:
                done = future.result()
            except Exception as e:  # the worker's own: S3, the disk, pyarrow
                print(f"a file failed: {e}", file=sys.stderr, flush=True)
                failed += 1
                continue
            written.append(done)
            print(
                f"{done['path']}: {done['rows']} rows, {done['bytes'] / GB:.2f} GB in {done['seconds']}s",
                flush=True,
            )
    if failed:
        print(f"{failed} of {args.files} file(s) failed", file=sys.stderr)
        return 1

    written.sort(key=lambda item: item["index"])
    seconds = time.monotonic() - began
    rows = sum(item["rows"] for item in written)
    size = sum(item["bytes"] for item in written)
    args.manifest.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.manifest.with_name(args.manifest.name + ".tmp")
    tmp.write_text(
        json.dumps({"files": written, "rows": rows, "bytes": size}, indent=2) + "\n", encoding="utf-8"
    )
    os.replace(tmp, args.manifest)
    note(
        f"{len(written)} files, {size / GB:.1f} GB, {rows} rows in {seconds:.0f}s "
        f"({size / GB / max(seconds, 1e-9) * 1000:.0f} MB/s)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
