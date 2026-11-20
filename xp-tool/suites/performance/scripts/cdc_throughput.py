#
# Copyright 2026 Tabsdata Inc.
#
"""How fast a stream ingests: rows read from its source, and rows written to
its files, per second.

    cdc_throughput.py COLLECTION --expect ROWS [--time-out 10m] [--poll 5s] [--fail-short]

A stream publisher reads its source into a buffer and spills it to parquet
files, one a table a spill; a trigger later hands a batch of them over as a
manifest, which a transaction commits as table versions. Two figures are
measured, both before the trigger (the trigger and the commit after it are
latency the thresholds choose, not the stream's speed):

- READ: the rows the source yielded over the seconds the plugin spent waiting
  on the source for them, from asking for a poll's first record to receiving
  its last -- the source's own speed, decoding included, with the buffering,
  the Arrow encoding and the parquet writes left out, and the wait after a
  poll's last record until the poll reaches its deadline left out too (a poll
  that finds one record and then idles to its deadline counts the record, not
  the idling).
- END TO END: the rows written to the files over the time from the plugin's
  ``run()`` to the last file -- everything the stream does to land a row. Its
  STEADY rate leaves out both ends: the rows of the files between the first
  and the last, over the time between those two files -- not the stream's
  start (connecting, joining a consumer group) nor a last partial buffer
  waiting out its age limit. It needs three files; a run of two says none.

Both come off the stream worker's log (``tdk worker list --proj $XP_PROJECT``
for COLLECTION's streaming worker, then ``tdk worker logs --file``: the whole
log as text; printed, tdk under an agent gives a JSON tail of it), where the
stream pipeline logs every poll that found records (an initial load logs one
for each table it scans) and every file it stages -- always, their loggers
pinned to DEBUG:

    <ts> DEBUG tabsdatak.conn.common._stream._poll: Polled <rows> record(s)
         from the source in <secs> s
    <ts> DEBUG tabsdatak.server._tdrunner.function._handlers.batch: Staged
         <rows> row(s) of table <position> as <file>
    <ts> DEBUG tabsdatak.conn.common._stream._ledger: Staged <rows> row(s) and
         <bytes> byte(s) of <table> as <file>

The batch line is there for every file; the ledger line, for the same file,
only from a plugin that stages through the ledger, and it adds the bytes and
the table's name. A file staged with no rows -- a table without data in a
batch, which every batch now stages -- is left out, or it would stretch the
rates. The wordings of older tabsdata are read too (``_ledger: Wrote <rows>
row(s) and <bytes> byte(s) of <table> to <file>``, and before it ``Buffer
flush: writen <table> → <file> (<rows> rows & <bytes> bytes)``, which logged no
poll line: its read figure is reported as missing).

The end-to-end clock starts when the worker runs the source plugin -- the line
it logs before it connects (``Running <plugin> for <function> on``; earlier,
``Invoking <plugin>.run()``) -- and stops at the last file written. Both times are the worker's own, so another machine's clock
does not enter. The rows are every file's, so an initial load's count carries
its LOAD control row, one a table. The read figure sums the poll lines: polls
that found nothing are not logged, so idle waiting does not dilute it.

It polls the log until the files hold ROWS or the time-out passes, counted from
when it starts, so a suite fills the source before it registers the stream: the
stream then reads a backlog, as fast as it can, rather than keeping pace with an
insert. It is tolerant: a stream short of ROWS at the time-out is reported, not
failed -- ``PARTIAL`` in the note, what was written and at what rate.
``--fail-short`` makes that exit 1. Both figures are the step's note
(``tdd.note``), the per-table detail is in the output (run.log), and the whole
result is written as JSON to ``$XP_WORK_DIR/throughput-COLLECTION.json``.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

from tdd import TddError, note, tdd  # on the path: xp runs a python step with it

_STREAMING = "ST"  # tdk's worker_type of a stream publisher's worker
_TS = r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?)Z?"
_STARTED = re.compile(
    _TS + r" \w+ \S+(?:run_streamer\S*: Invoking \S+\.run\(\)"
    r"|stream_source_plugin\.runner: Running \S+ for \S+ on )"
)
# Every staged file, by its position; the ledger's line for the same file adds
# its bytes and table name. File names start again in every batch.
_BATCH = re.compile(r"\S+_handlers\.batch: Opened batch (?P<batch>\S+)")
_STAGED = re.compile(
    _TS + r" \w+ \S+_handlers\.batch: Staged (?P<rows>\d+) row\(s\) of table "
    r"(?P<table>\S+) as (?P<file>\S+)"
)
_STAGED_LEDGER = re.compile(
    _TS + r" \w+ \S+_ledger: Staged (?P<rows>\d+) row\(s\) and (?P<bytes>\d+) "
    r"byte\(s\) of (?P<table>\S+) as (?P<file>\S+)"
)
# The ledger's line for a file it wrote, as older tabsdata worded it: a script
# reading one wording alone counts nothing and says PARTIAL.
_WRITTEN = re.compile(
    _TS + r" \w+ \S+_ledger: Wrote (?P<rows>\d+) row\(s\) and (?P<bytes>\d+) "
    r"byte\(s\) of (?P<table>\S+) to (?P<file>\S+)"
)
_WRITTEN_OLD = re.compile(
    _TS + r" \w+ \S+_ledger: Buffer flush: writen (?P<table>\S+) \S+ (?P<file>\S+) "
    r"\((?P<rows>\d+) rows & (?P<bytes>\d+) bytes\)"
)
_POLLED = re.compile(
    _TS + r" \w+ \S+_poll: Polled (?P<rows>\d+) record\(s\) from the source in "
    r"(?P<secs>\d+(?:\.\d+)?) s"
)


def duration(text: str) -> float:
    """``<VALUE><UNIT>``, unit s, m or h -- as xp's suites spell a duration."""
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([smh])", text.strip())
    if not m:
        raise argparse.ArgumentTypeError(f"{text!r}: a duration is <VALUE>s|m|h")
    return float(m.group(1)) * {"s": 1, "m": 60, "h": 3600}[m.group(2)]


def _at(stamp: str) -> float:
    return datetime.fromisoformat(stamp).timestamp()


def worker_logs(proj: str, coll: str) -> list[str]:
    """The logs of COLLECTION's streaming workers, oldest first -- one, unless
    the worker was started again."""
    workers = json.loads(tdd("tdk", "worker", "list", "--proj", proj, "--format", "json"))
    # tdk 2.5 wraps a listing in {"items": [...]}; earlier ones print the list.
    if isinstance(workers, dict):
        workers = workers.get("items") or []
    ours = sorted(
        (w for w in workers or [] if w.get("collection") == coll and w.get("worker_type") == _STREAMING),
        key=lambda w: w.get("started_on") or 0,
    )
    work = Path(os.environ.get("XP_WORK_DIR", "."))
    logs = []
    for w in ours:
        # --file writes the whole log as text; printed, tdk under an agent
        # gives a JSON tail of it.
        path = work / f"worker-{w['id']}.log"
        tdd("tdk", "worker", "logs", "--worker", str(w["id"]), "--file", str(path))
        logs.append(path.read_text(encoding="utf-8", errors="replace"))
    return logs


def parse(logs: list[str]) -> tuple[float | None, list[dict], list[dict]]:
    """When ``run()`` was first invoked, every file written and every poll that
    found records, in order."""
    started, polls = None, []
    staged: dict[tuple[str | None, str], dict] = {}
    for log in logs:
        batch = None
        for line in log.splitlines():
            if m := _STARTED.search(line):
                started = _at(m.group(1)) if started is None else started
            elif m := _BATCH.search(line):
                batch = m["batch"]
            elif m := _STAGED.search(line):
                staged.setdefault((batch, m["file"]), {"bytes": 0, "table": m["table"]}).update(
                    at=_at(m.group(1)), file=m["file"], rows=int(m["rows"])
                )
            elif m := (
                _STAGED_LEDGER.search(line)
                or _WRITTEN.search(line)
                or _WRITTEN_OLD.search(line)
            ):
                entry = staged.setdefault(
                    (batch, m["file"]), {"at": _at(m.group(1)), "file": m["file"]}
                )
                entry.update(table=m["table"], rows=int(m["rows"]), bytes=int(m["bytes"]))
            elif m := _POLLED.search(line):
                polls.append({"rows": int(m["rows"]), "secs": float(m["secs"])})
    files = sorted((f for f in staged.values() if f["rows"]), key=lambda f: f["at"])
    return started, files, polls


def measure(args) -> int:
    proj = os.environ["XP_PROJECT"]
    deadline = time.monotonic() + args.time_out
    started, files, polls, why = None, [], [], ""
    while True:
        try:
            started, files, polls = parse(worker_logs(proj, args.collection))
            why = ""
        except (TddError, ValueError) as exc:
            lines = str(exc).strip().splitlines()
            why = lines[-1] if lines else type(exc).__name__
        written = sum(f["rows"] for f in files)
        if written >= args.expect or time.monotonic() >= deadline:
            break
        time.sleep(min(args.poll, max(0.0, deadline - time.monotonic())))
    return report(args, started, files, polls, why)


def _steady(files: list[dict]) -> float | None:
    if len(files) < 3:
        return None
    secs = files[-2]["at"] - files[0]["at"]
    return sum(f["rows"] for f in files[1:-1]) / secs if secs > 0 else None


def report(args, started, files, polls, why) -> int:
    rows = sum(f["rows"] for f in files)
    size = sum(f["bytes"] for f in files)
    done = rows >= args.expect
    secs = files[-1]["at"] - started if files and started is not None else None
    rate = rows / secs if secs else 0.0
    steady = _steady(files)
    read_rows = sum(p["rows"] for p in polls)
    read_secs = sum(p["secs"] for p in polls)
    read_rate = read_rows / read_secs if read_secs else 0.0
    tables: dict[str, dict] = {}
    for f in files:
        t = tables.setdefault(f["table"], {"rows": 0, "files": 0, "bytes": 0})
        t["rows"] += f["rows"]
        t["files"] += 1
        t["bytes"] += f["bytes"]
    for name, t in tables.items():
        print(f"{name}: {t['rows']} rows in {t['files']} file(s), {t['bytes']} bytes")
    if why:
        print(f"last read of the worker log failed: {why}")
    result = {
        "collection": args.collection,
        "complete": done,
        "rows": rows,
        "expected": args.expect,
        "files": len(files),
        "bytes": size,
        "seconds": round(secs, 3) if secs is not None else None,
        "rows_per_second": round(rate, 1),
        "steady_rows_per_second": round(steady, 1) if steady is not None else None,
        "first_file_seconds": round(files[0]["at"] - started, 3) if files and started is not None else None,
        "read_rows": read_rows,
        "read_seconds": round(read_secs, 3),
        "read_rows_per_second": round(read_rate, 1),
        "polls": len(polls),
        "tables": tables,
        "error": why or None,
    }
    work = Path(os.environ.get("XP_WORK_DIR", "."))
    (work / f"throughput-{args.collection}.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    if started is None:
        said = f"no stream worker log for {args.collection}" + (f": {why}" if why else "")
    else:
        head = "" if done else f"PARTIAL {rows}/{args.expect} rows, "
        body = f"{rows} rows" if done else ""
        took = f"{secs:.2f}s" if secs is not None else "no file"
        end_to_end = f"{head}{body}{', ' if body else ''}{len(files)} files {size / 1e6:.1f}MB in {took}, {rate:.0f} rows/s"
        read = (
            f"read {read_rows} rows in {read_secs:.2f}s, {read_rate:.0f} rows/s"
            if polls
            else "no read figure (the worker logged no poll line)"
        )
        if steady is not None:
            end_to_end += f" ({steady:.0f} steady)"
        said = f"{end_to_end} end to end; {read}"
    note(said)
    print(said)
    return 1 if args.fail_short and not done else 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="cdc_throughput.py")
    ap.add_argument("collection")
    ap.add_argument("--expect", type=int, required=True, help="rows the files must hold")
    ap.add_argument("--time-out", type=duration, default=duration("10m"))
    ap.add_argument("--poll", type=duration, default=duration("5s"))
    ap.add_argument("--fail-short", action="store_true")
    return measure(ap.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
