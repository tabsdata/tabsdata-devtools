#
# Copyright 2026 Tabsdata Inc.
#

"""A scratch folder that does not outlive the run, and a child that is stopped
with it.

A cloud CLI that needs state on disk -- az's login, gcloud's key file -- gets a
folder of its own in the system temp folder, readable by the user alone
(mkdtemp's 0700). It is removed when the run ends however it ends: the command
finishing or failing, Ctrl-C, or SIGTERM/SIGHUP, which raise :class:`Terminated`
so the removal runs on the way out. Nothing catches SIGKILL, so every folder
holds a lock its run keeps for its whole life; the next run removes any folder
whose lock it can take, which means its owner is gone -- safe against a reused
process ID, unlike a pid check. Unix only: `tdd admin` refuses Windows.
"""

from __future__ import annotations

import contextlib
import os
import pathlib
import shutil
import signal
import subprocess
import tempfile
from collections.abc import Iterator

from tabsdata_dev.common.core import proc

PREFIX = "tdd-admin-run-"  # not tdd-admin-: the failure log is named so
LOCK = ".lock"
#: How long a child gets to stop by itself before it is stopped harder.
GRACE = 5.0


class Terminated(Exception):
    """SIGTERM or SIGHUP arrived: unwind, so the scratch folder goes."""

    def __init__(self, signum: int) -> None:
        super().__init__(f"terminated by signal {signum}")
        self.signum = signum


def _raise(signum: int, _frame) -> None:
    raise Terminated(signum)


@contextlib.contextmanager
def terminable() -> Iterator[None]:
    """SIGTERM and SIGHUP raise :class:`Terminated` while inside, instead of
    ending the process where it stands."""
    previous = {s: signal.signal(s, _raise) for s in (signal.SIGTERM, signal.SIGHUP)}
    try:
        yield
    finally:
        for s, handler in previous.items():
            signal.signal(s, handler)


def sweep(root: pathlib.Path | None = None) -> list[pathlib.Path]:
    """Remove the scratch folders whose run is gone -- those whose lock can be
    taken -- and return them. A folder still locked belongs to a live run."""
    import fcntl  # Unix only, and only here

    removed = []
    for folder in sorted(
        (root or pathlib.Path(tempfile.gettempdir())).glob(f"{PREFIX}*")
    ):
        try:
            if not folder.is_dir() or folder.stat().st_uid != os.getuid():
                continue
            with (folder / LOCK).open("a") as handle:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            continue  # locked: a live run's; or not ours to touch
        shutil.rmtree(folder, ignore_errors=True)
        removed.append(folder)
    return removed


@contextlib.contextmanager
def folder(root: pathlib.Path | None = None) -> Iterator[pathlib.Path]:
    """A new scratch folder, locked for as long as it lives, removed on exit."""
    import fcntl

    path = pathlib.Path(tempfile.mkdtemp(prefix=PREFIX, dir=root))
    handle = (path / LOCK).open("w")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield path
    finally:
        handle.close()
        shutil.rmtree(path, ignore_errors=True)


def write_secret(path: pathlib.Path, text: str) -> pathlib.Path:
    """`text` in a new file readable by the user alone."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


def run(argv: list[str], env: dict[str, str], **kwargs) -> subprocess.CompletedProcess:
    """`argv` as a child, waited for; on Ctrl-C or :class:`Terminated` the child
    is stopped -- given the signal and a moment, then killed -- before the
    exception goes on, so nothing is left using the scratch folder."""
    capture = kwargs.pop("capture_output", False)
    pipe = subprocess.PIPE if capture else None
    child = proc.popen(
        argv, env=env, stdout=pipe, stderr=pipe, encoding="utf-8", **kwargs
    )
    try:
        out, err = child.communicate()
    except (KeyboardInterrupt, Terminated) as exc:
        _stop(child, exc)
        raise
    return subprocess.CompletedProcess(argv, child.returncode, out, err)


def _stop(child: subprocess.Popen, exc: BaseException) -> None:
    """Ctrl-C reached the child too (one process group on a terminal), so it
    is given a moment first; a signal sent to this process alone is passed on."""
    if isinstance(exc, Terminated):
        with contextlib.suppress(ProcessLookupError):
            child.send_signal(exc.signum)
    try:
        child.wait(GRACE)
        return
    except subprocess.TimeoutExpired:
        child.terminate()
    try:
        child.wait(GRACE)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait()
