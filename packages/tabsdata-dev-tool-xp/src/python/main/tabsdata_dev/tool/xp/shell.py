#
# Copyright 2026 Tabsdata Inc.
#
"""Shelling out: ``tdk`` and ``domain`` through the dispatcher (``tdd tdk`` /
``tdd domain``), with --dry-run echoing instead of running.

tdk lives in the user's venv and is reached through the `tdk` launcher
(``proc.tool_argv("tdk", …)`` -> ``tdd-exe … tdk``), so xp needs neither tdk
on its PATH nor tabsdata in its own toolset -- it needs a venv with tabsdata
installed, the last activated, which the launcher picks and checks. `domain` is the
sibling tool in this toolset, reached the same way.
"""

from __future__ import annotations

import json
import os
import pathlib
import re
import shlex
import subprocess
import sys
import time

from tabsdata_dev.common.core import proc

from . import state

# Boilerplate that carries no diagnosis: pydantic closes every validation error
# with a docs URL, so it would otherwise always win as the "last" stderr line.
_ERR_NOISE_RE = re.compile(r"For further information visit https?://")

# urllib3's words for a connection that was never made -- refused, unreachable:
# the request never left, so sending it again is safe whatever it does. A reset
# mid-request is not this: a create may have landed.
_NOT_CONNECTED_RE = re.compile(r"Failed\s+to\s+establish\s+a\s+new\s+connection")

#: How long a tdk call that could not connect is tried again, and the pause
#: between tries. A cluster run reaches the apiserver through a port-forward
#: that drops and is relaunched in seconds; this outlasts that, and keeps a
#: server that is simply down from hanging a run for long.
NOT_CONNECTED_GRACE = 30.0
NOT_CONNECTED_PAUSE = 2.0


def display(argv: list[str]) -> list[str]:
    """`tdd-exe --dir X tdk …` shown as `tdd tdk …`: what a person would type."""
    if argv and argv[0].endswith("tdd-exe"):
        rest = argv[1:]
        if rest[:1] == ["--dir"]:
            rest = rest[2:]
        return ["tdd", *rest]
    return argv


def shell_line(argv: list[str]) -> str:
    return " ".join(shlex.quote(a) for a in display(argv))


def dry_echo(argv: list[str]) -> None:
    """Under --dry-run print exactly one bare, shell-quoted command that WOULD run
    -- on stdout, so the view output is a paste-ready command list; an info event
    carrying the argv in json."""
    line = shell_line(argv)
    if state.run.out.fmt == "json":
        state.run.out.info(line, xp="dry-run", argv=display(argv))
    else:
        print(line, flush=True)


def dry_text(line: str) -> None:
    """A --dry-run line that is shell syntax rather than one command -- a
    subshell's parentheses, a `wait` -- printed as written, never quoted."""
    if state.run.out.fmt == "json":
        state.run.out.info(line, xp="dry-run", argv=[line])
    else:
        print(line, flush=True)


def dry_flag() -> list[str]:
    return ["--dry-run"] if state.run.dry_run else []


def profile_flag() -> list[str]:
    """--profile for a fan-out child, so every lane talks to the same connection."""
    return ["--profile", state.run.profile] if state.run.profile else []


def post_conn_flag() -> list[str]:
    """--post-conn, and the --scripts-dir it is looked up in, for a fan-out
    child that creates collections. The dir absolute: a child may not share
    this cwd."""
    script = state.run.post_conn
    if not script:
        return []
    words = ["--post-conn", script]
    if state.run.scripts_dir:
        folder = pathlib.Path(state.run.scripts_dir).expanduser().resolve()
        words += ["--scripts-dir", str(folder)]
    return words


def tdk_argv(*args: str) -> list[str]:
    """`tdd tdk ARGS [--profile P]`: every tdk call goes through here, so none
    of them can miss the profile. tdk gives `--profile` to each command, not to
    the root group, so it goes after the command -- last, where it is always
    past the verb."""
    return proc.tool_argv("tdk", *args, *profile_flag())


def run_cmd(
    argv: list[str],
    check: bool,
    stdin_text: str | None = None,
    env: dict | None = None,
    timeout: float | None = None,
) -> subprocess.CompletedProcess:
    """Run one child with its output captured and logged to run.log. UTF-8 is
    pinned so tdk's box drawing decodes the same on every OS. A `timeout` that
    passes kills the child and raises `subprocess.TimeoutExpired`."""
    r = subprocess.run(
        argv,
        check=False,
        input=stdin_text,
        stdin=subprocess.DEVNULL if stdin_text is None else None,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=timeout,
    )
    # Only into an open run: a check made before the reporter opens (the login
    # probe) must not conjure a bare, unlabelled one that the real run would
    # then inherit -- every line would read `xp -` instead of the suite.
    if state.run.reporter is not None:
        state.run.reporter.log(
            f"$ {shell_line(argv)} -> exit {r.returncode}",
            (r.stdout or "") + (r.stderr or ""),
        )
    if check and r.returncode != 0:
        die_failed(argv, r)
    return r


def die_failed(argv: list[str], r: subprocess.CompletedProcess) -> None:
    state.die(f"command failed: {shell_line(argv)}\n       {err_detail(r)}")


def not_connected(r: subprocess.CompletedProcess) -> bool:
    """tdk failed without reaching the server. Matched over the joined lines,
    since tdk's box may wrap the message anywhere."""
    return r.returncode != 0 and bool(_NOT_CONNECTED_RE.search(" ".join(err_lines(r))))


def run_tdk(
    argv: list[str], check: bool, stdin_text: str | None = None
) -> subprocess.CompletedProcess:
    """`run_cmd` for tdk, sent again while it cannot connect, for up to
    ``NOT_CONNECTED_GRACE`` seconds. A port-forward drop used to fail every
    call made in the seconds before its relaunch -- three collection creates
    once, and with them the suite."""
    deadline = time.monotonic() + NOT_CONNECTED_GRACE
    while True:
        r = run_cmd(argv, check=False, stdin_text=stdin_text)
        if not not_connected(r) or time.monotonic() >= deadline:
            break
        if state.run.reporter is not None:
            state.run.reporter.note(
                f"tdk could not connect ({last_err(r)}); sending "
                f"`{shell_line(argv)}` again in {NOT_CONNECTED_PAUSE:g}s"
            )
        time.sleep(NOT_CONNECTED_PAUSE)
    if check and r.returncode != 0:
        die_failed(argv, r)
    return r


def err_lines(r: subprocess.CompletedProcess) -> list[str]:
    """The informative stderr lines of a failed command: tdk's box chrome
    stripped, blank and boilerplate lines dropped."""
    out = []
    for raw in (r.stderr or "").splitlines():
        s = raw.strip().strip("│╭╮╰╯─").strip()
        if s and re.search(r"[A-Za-z0-9]", s) and not _ERR_NOISE_RE.search(s):
            out.append(s)
    return out


def last_err(r: subprocess.CompletedProcess) -> str:
    lines = err_lines(r)
    if lines:
        return lines[-1]
    return (r.stdout or "").strip()[:200] or "(no error output)"


def err_detail(r: subprocess.CompletedProcess, max_lines: int = 12) -> str:
    lines = err_lines(r)
    if not lines:
        return last_err(r)
    tail = lines[-max_lines:]
    if len(lines) > max_lines:
        tail.insert(0, f"[{len(lines) - max_lines} earlier line(s) omitted]")
    return "\n       ".join(tail)


def tdk(
    args: list[str],
    want_json: bool = True,
    check: bool = True,
    stdin_text: str | None = None,
):
    """The single tdk shell-out, through `tdd tdk`. Read commands run with
    --format json and return the parsed object; mutating commands pass
    want_json=False and return the CompletedProcess."""
    argv = tdk_argv(*args, *(["--format", "json"] if want_json else []))
    if state.run.dry_run:
        # A read is skipped silently -- callers get an empty result and plan a
        # fresh setup; a mutating call is printed but never run.
        if not want_json:
            dry_echo(argv)
        return None if want_json else subprocess.CompletedProcess(argv, 0, "", "")
    r = run_tdk(argv, check=check, stdin_text=stdin_text)
    if want_json:
        if r.returncode != 0:
            return None
        try:
            data = json.loads(r.stdout)
        except json.JSONDecodeError:
            return None
        rows, _ = _every_page(args, data)
        return rows
    return r


def _every_page(args: list[str], data: object) -> tuple[object | None, str]:
    """A listing's rows, every page of them. tdk 2.4 answers a list command
    with a page -- ``{"items": [...], "truncated", "next", "order"}``, 100
    rows unless ``--max-result`` says otherwise -- where earlier tdks answered
    the rows themselves. Each caller wants the rows and all of them (a failed
    transaction past the first hundred is still a failure), so the next pages
    are read with ``--cursor`` until there is none. Anything else is returned
    as it came. ``(None, why)`` when a later page cannot be read: a listing
    cut short would read as complete."""
    if not (isinstance(data, dict) and isinstance(data.get("items"), list)):
        return data, ""
    rows = list(data["items"])
    cursor = data.get("next")
    while cursor:
        r = run_tdk(
            tdk_argv(*args, "--format", "json", "--cursor", str(cursor)), check=False
        )
        if r.returncode != 0:
            return None, last_err(r)
        try:
            page = json.loads(r.stdout)
        except json.JSONDecodeError as exc:
            return None, f"not JSON: {exc}"
        rows.extend(page.get("items") or [])
        cursor = page.get("next")
    return rows, ""


def tdk_read(args: list[str]) -> tuple[object | None, str]:
    """A tdk read that may fail and whose failure matters: ``(parsed JSON,
    "")``, or ``(None, tdk's last error line)``. `tdk(check=False)` answers
    None alone, and a caller that retries needs to say why at the end rather
    than report nothing read."""
    argv = tdk_argv(*args, "--format", "json")
    if state.run.dry_run:
        return None, ""
    r = run_tdk(argv, check=False)
    if r.returncode != 0:
        return None, last_err(r)
    try:
        data = json.loads(r.stdout)
    except json.JSONDecodeError as exc:
        return None, f"not JSON: {exc}"
    return _every_page(args, data)


def domain_env() -> dict:
    """Environment for a `domain` child: the crypto key from the var named by
    --secret-env mapped into the fixed _TDD_CRYPTO_KEY (a no-op when
    that var is the default)."""
    env = dict(os.environ)
    key = os.environ.get(state.run.secret_env)
    if key is not None:
        env[state.DEFAULT_SECRET_ENV] = key
    return env


def domain(args: list[str], check: bool = True) -> subprocess.CompletedProcess:
    argv = proc.tool_argv("domain", *args)
    if state.run.dry_run:
        # `info`/`list` are reads (skipped silently); the provisioning verbs are
        # printed but never run.
        if args and args[0] not in ("info", "list"):
            dry_echo(argv)
        return subprocess.CompletedProcess(argv, 0, "", "")
    return run_cmd(argv, check=check, env=domain_env())


def last_event(stdout: str) -> dict | None:
    """The final event of a `--format json` child: its ok or error."""
    for line in reversed((stdout or "").splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                doc = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(doc, dict) and doc.get("event"):
                return doc
    return None


def require_login() -> None:
    """Abort unless there is a live tdk session (`tdk status` exits 0 only when
    logged in; stdin is closed so it cannot hang on its 'Server URL:' prompt)."""
    if state.run.dry_run:
        return
    r = run_cmd(tdk_argv("status"), check=False)
    if r.returncode != 0:
        state.die(
            f"not logged in to Tabsdata -- run `{shell_line(tdk_argv('login'))}` first ({last_err(r)})"
        )


def domain_descriptor(full_name: str, prefix: str = "") -> dict | None:
    """The domain's connection settings (its descriptor ``meta`` bag), or None
    if the domain does not exist. With ``prefix`` every key is ``<prefix>__<KEY>``."""
    r = domain(["info", "--domain", full_name, "--format", "json"], check=False)
    if r.returncode != 0:
        return None
    event = last_event(r.stdout)
    if not event or event.get("event") != "ok":
        return None
    descriptors = event.get("descriptors") or []
    meta = (
        descriptors[0].get("meta", {})
        if descriptors and isinstance(descriptors[0], dict)
        else {}
    )
    if prefix:
        return {f"{prefix}__{k}": v for k, v in meta.items()}
    return dict(meta)


def collection_descriptor(inst, c) -> dict:
    """Every backing domain's (prefixed) descriptor merged into one values dict."""
    merged: dict = {}
    for prefix, dname in c.domains.items():
        info = domain_descriptor(dname, prefix)
        if info is None:
            state.die(
                f"domain {dname} not found -- run `create-domains --suite-run {inst.name}`"
            )
        merged.update(info)
    return merged


def stored_domains() -> set[str]:
    """Every domain name in the store, from ONE `tdd domain list --format json`."""
    if state.run.dry_run:
        return set()
    r = domain(["list", "--format", "json"], check=False)
    if r.returncode != 0:
        return set()
    event = last_event(r.stdout)
    rows = (event or {}).get("domains") or []
    return {
        str(row.get("name"))
        for row in rows
        if isinstance(row, dict) and row.get("name")
    }


def project_names() -> set[str]:
    """Every project on the server, in one call."""
    return {str(p.get("name")) for p in tdk(["project", "list"]) or []}


def project_exists(project: str) -> bool:
    return project in project_names()


def collection_names(project: str) -> set[str]:
    data = tdk(["collection", "list", "--proj", project], check=False) or []
    return {c.get("name") for c in data}


def flush_stdout() -> None:
    sys.stdout.flush()
