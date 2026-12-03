#
# Copyright 2026 Tabsdata Inc.
#

"""Run a delegated verb against many targets in parallel.

The multi-target selector is ``--type`` for a system ``create`` (one system per
type, named after it), ``--sys`` for a domain ``create`` (one domain per system,
named after it), and ``--sys`` / ``--domain`` for every other verb (each stored
system / domain). Each accepts a single name, a comma-separated list, or ``ALL``,
and on ``destroy`` a name ending in ``*`` selects every stored target with that prefix;
``--sys-prefix P`` / ``--domain-prefix P`` prepends ``P_`` to the created names.
A system ``create`` / ``destroy`` leaves the admin systems (``is_admin``: a cloud
account's root credentials) out of ``ALL`` and ``P*``; ``--admin`` selects them
and nothing else. Any list / ALL (or a lone ``--report`` / ``--fail-fast`` /
``--admin``) puts the verb in batch mode: each target runs as its own child process through ``tdd-exe`` -- full
isolation, safe with the fork-/thread-unsafe native DB clients, and each child
lands in the toolset *it* needs -- with bounded concurrency, heaviest ``weight``
first (see :mod:`tabsdata_dev.common.core.batch`). A system ``create`` batch also
hands each child a *disjoint* pool of pre-found free ports (``--ports``) so two
parallel creates never pick the same port.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable

from tabsdata_dev.common.core import batch as core_batch
from tabsdata_dev.common.core import proc
from tabsdata_dev.common.systems import (
    cli,
    console,
    constants,
    descriptor,
    store,
)
from tabsdata_dev.common.systems import (
    systems as _systems,
)
from tabsdata_dev.common.systems.errors import TdxError

Task = core_batch.Task


def _selector(tool: str) -> str:
    return constants.OPT_DOMAIN if tool == constants.DOM_TOOL else constants.OPT_SYS


def _create_selector(tool: str) -> str:
    """The flag that drives a batch ``create``: ``--type`` (system -- one system
    per type) or ``--sys`` (domain -- one domain per system)."""
    return constants.OPT_SYS if tool == constants.DOM_TOOL else constants.OPT_TYPE


def _batch_selector(tool: str, verb: str) -> str:
    return _create_selector(tool) if verb == constants.V_CREATE else _selector(tool)


def spawn_for(tool: str) -> core_batch.Spawn:
    """How a child runs: through the dispatcher when we are under one (so a
    salesforce domain lands in its own toolset), else the tool module directly."""

    # stderr folded into stdout so the child's lines keep their order: its
    # progress goes to stderr and its ok to stdout, and two captures would
    # show the ok first.
    capture = {
        "stdout": subprocess.PIPE,
        "stderr": subprocess.STDOUT,
        "encoding": "utf-8",
    }

    def spawn(argv: list[str]) -> subprocess.CompletedProcess:
        if os.environ.get("TDD_DIR"):
            return proc.run_tool(tool, *argv, **capture)
        module = f"tabsdata_dev.tool.{tool.replace('-', '_')}"
        return subprocess.run(
            [sys.executable, "-m", module, *argv], check=False, **capture
        )

    return spawn


def weight_for(slug: str) -> int:
    try:
        return int(getattr(_systems.get_class(slug), "weight", 1))
    except TdxError:
        return 1


def _names(sel: str) -> list[str]:
    return [n.strip() for n in sel.split(",") if n.strip()]


def _is_all(sel: str) -> bool:
    names = _names(sel)
    return len(names) == 1 and names[0].upper() == constants.TARGET_ALL


def _has_pattern(sel: str) -> bool:
    return any(PATTERN in n for n in _names(sel))


#: The verbs whose broad selectors (ALL, P*) leave the admin systems out.
_ADMIN_VERBS = frozenset({constants.V_CREATE, constants.V_DESTROY})


def _takes_admin(tool: str, verb: str) -> bool:
    return tool == constants.SYS_TOOL and verb in _ADMIN_VERBS


def is_admin_type(slug: str) -> bool:
    """Whether `slug` is an admin system type; an unknown one is not (its
    child reports it)."""
    try:
        return bool(getattr(_systems.get_class(slug), "is_admin", False))
    except TdxError:
        return False


def _admin_select(
    picked: list[tuple[str, str | None, bool]], admin: bool, selector: str
) -> list[str]:
    """The names to run from `picked` -- (name, its type or None when unknown,
    whether a broad selector chose it) -- for a system create / destroy.

    Admin systems hold the root credentials of a cloud account, so ``ALL`` and
    ``P*`` must not create or destroy them by the way: without `admin` a broad
    pick of one is left out (and said); with it, only admin systems run, a
    broad pick of anything else is left out and a named one is refused before
    anything starts. A name picked without `admin` runs whatever it is -- it
    was asked for. `picked` names a type for each create target, and for each
    stored destroy target."""
    out: list[str] = []
    skipped: list[str] = []
    for name, typ, broad in picked:
        is_admin = typ is not None and is_admin_type(typ)
        # A name the store lacks has no type to judge: its child reports it.
        if admin and not is_admin and not broad and typ is not None:
            raise TdxError(
                f"{constants.OPT_ADMIN}: {selector} {name} is not an admin system; "
                f"{constants.OPT_ADMIN} touches admin systems only"
            )
        if broad and is_admin != admin:
            if is_admin:
                skipped.append(name)
            continue
        out.append(name)
    if skipped:
        console.out(
            f"left out the admin system(s) {', '.join(skipped)}: "
            f"{constants.OPT_ADMIN} selects them"
        )
    return list(dict.fromkeys(out))


#: A selector name ending in it matches every stored target with that prefix.
PATTERN = "*"


def _matching(
    sel: str, stored: list[str], verb: str, selector: str
) -> list[tuple[str, bool]]:
    """The names `sel` selects, each with whether a prefix chose it: each
    plain name as given, each ``P*`` every stored name starting with ``P``, in
    store order, each name once (a name both named and matched is named).

    Only ``destroy`` takes a pattern: it is how a run's leftovers (``sm_aks*``)
    go in one command, and every other verb has ALL or a list for many targets.
    A ``*`` anywhere but at the end is refused rather than read as a name no
    target can have."""
    out: dict[str, bool] = {}
    for name in _names(sel):
        if PATTERN in name:
            if verb != constants.V_DESTROY:
                raise TdxError(
                    f"{selector} {name}: a trailing '*' selects by prefix on "
                    f"{constants.V_DESTROY} only"
                )
            prefix = name[: -len(PATTERN)]
            if not name.endswith(PATTERN) or PATTERN in prefix:
                raise TdxError(
                    f"{selector} {name}: '*' is allowed only once, at the end (PREFIX*)"
                )
            for s in stored:
                if s.startswith(prefix):
                    out.setdefault(s, True)
        else:
            out[name] = False
    return list(out.items())


def is_batch(tool: str, verb: str, rest: list[str]) -> bool:
    """Whether the verb targets many systems/domains (comma list, ALL or a
    ``P*`` prefix) or a report/fail-fast/brief was requested (so even one
    target runs through here)."""
    sel = cli.peek(rest, _batch_selector(tool, verb))
    if sel is None:
        return False
    if len(_names(sel)) > 1 or _is_all(sel) or _has_pattern(sel):
        return True
    # --admin goes through here even for one name, which must then be an
    # admin system: the check lives in one place, and no child sees the flag.
    if _takes_admin(tool, verb) and constants.OPT_ADMIN in rest:
        return True
    return cli.peek(rest, constants.OPT_REPORT) is not None or any(
        flag in rest for flag in (constants.OPT_FAIL_FAST, constants.OPT_BRIEF)
    )


def _stored(role: str) -> list[descriptor.SystemInfo | descriptor.DomainInfo]:
    store_dir = (
        store.domain_dir() if role == constants.ROLE_DOMAIN else store.system_dir()
    )
    out: list[descriptor.SystemInfo | descriptor.DomainInfo] = []
    if not store_dir.is_dir():
        return out
    for path in sorted(p for p in store_dir.iterdir() if p.is_file()):
        if not descriptor.is_descriptor(path):
            continue
        try:
            info = descriptor.load(path)
        except TdxError:
            continue
        if info.role == role:
            out.append(info)
    return out


def weight_of_stored(role: str, name: str) -> int:
    for info in _stored(role):
        if info.name == name:
            return weight_for(info.system)
    return 1


def _strip(argv: list[str], value_flags: set[str], bool_flags: set[str]) -> list[str]:
    """`argv` with the given value flags (``--flag V`` / ``--flag=V``) and bare
    bool flags removed."""
    out: list[str] = []
    i = 0
    while i < len(argv):
        tok = argv[i]
        if tok in value_flags:
            i += 2
            continue
        if any(tok.startswith(f"{vf}=") for vf in value_flags):
            i += 1
            continue
        if tok in bool_flags:
            i += 1
            continue
        out.append(tok)
        i += 1
    return out


# Children run in view mode with their output captured; the parent renders.
_BATCH_ONLY = {
    constants.OPT_FAIL_FAST,
    constants.OPT_BRIEF,
    constants.OPT_VERBOSE,
    "-v",
}
_BATCH_VALUE = {constants.OPT_REPORT, constants.OPT_FORMAT}


def _expand(tool: str, verb: str, rest: list[str]) -> list[Task]:
    """The per-target Tasks for a batch verb (each carries the child's argv)."""
    tasks: list[Task] = []
    admin = constants.OPT_ADMIN in rest
    if verb == constants.V_CREATE and tool == constants.SYS_TOOL:
        prefix = cli.peek(rest, constants.OPT_SYS_PREFIX)
        sel = cli.peek(rest, constants.OPT_TYPE) or ""
        picked = (
            [(t, t, True) for t in _systems.slugs_for_all()]
            if _is_all(sel)
            else [(t, t, False) for t in _names(sel)]
        )
        types = _admin_select(picked, admin, constants.OPT_TYPE)
        passthrough = _strip(
            rest,
            {constants.OPT_TYPE, constants.OPT_SYS, constants.OPT_PORTS, *_BATCH_VALUE},
            {*_BATCH_ONLY, constants.OPT_ADMIN},
        )
        # No ports are handed down: every system type owns a fixed port slot
        # (systems._common.hosting.container.ports), so parallel creates cannot compete.
        for typ in types:
            argv = [
                constants.V_CREATE,
                constants.OPT_TYPE,
                typ,
                constants.OPT_SYS,
                typ,
                *passthrough,
            ]
            tasks.append(Task(cli.apply_prefix(typ, prefix), weight_for(typ), [argv]))
        return tasks
    if verb == constants.V_CREATE and tool == constants.DOM_TOOL:
        prefix = cli.peek(rest, constants.OPT_DOMAIN_PREFIX)
        sel = cli.peek(rest, constants.OPT_SYS) or ""
        sysnames = (
            [s.name for s in _stored(constants.ROLE_SYSTEM)]
            if _is_all(sel)
            else _names(sel)
        )
        passthrough = _strip(
            rest, {constants.OPT_SYS, constants.OPT_DOMAIN, *_BATCH_VALUE}, _BATCH_ONLY
        )
        for sysn in sysnames:
            argv = [
                constants.V_CREATE,
                constants.OPT_SYS,
                sysn,
                constants.OPT_DOMAIN,
                sysn,
                *passthrough,
            ]
            tasks.append(
                Task(
                    cli.apply_prefix(sysn, prefix),
                    weight_of_stored(constants.ROLE_SYSTEM, sysn),
                    [argv],
                )
            )
        return tasks
    # non-create verbs: ALL = every stored target, P* those with the prefix
    # (destroy only), else the named ones
    selector = _selector(tool)
    sel = cli.peek(rest, selector) or ""
    role = (
        constants.ROLE_DOMAIN if tool == constants.DOM_TOOL else constants.ROLE_SYSTEM
    )
    infos = _stored(role)
    stored = [i.name for i in infos]
    if tool == constants.DOM_TOOL:
        # The dispatcher has already prefixed the names and patterns --domain
        # gives; what is left for here is ALL, which is the prefix's domains.
        prefix = cli.peek(rest, constants.OPT_DOMAIN_PREFIX)
        stored = [name for name in stored if cli.has_prefix(name, prefix)]
    picked = (
        [(name, True) for name in stored]
        if _is_all(sel)
        else _matching(sel, stored, verb, selector)
    )
    if _takes_admin(tool, verb):
        types = {i.name: i.system for i in infos}
        target_names = _admin_select(
            [(name, types.get(name), broad) for name, broad in picked], admin, selector
        )
        bool_flags = {*_BATCH_ONLY, constants.OPT_ADMIN}
    else:
        target_names = [name for name, _ in picked]
        bool_flags = _BATCH_ONLY
    passthrough = _strip(rest, {selector, *_BATCH_VALUE}, bool_flags)
    for name in target_names:
        tasks.append(
            Task(
                name,
                weight_of_stored(role, name),
                [[verb, selector, name, *passthrough]],
            )
        )
    return tasks


def run(
    tool: str,
    verb: str,
    rest: list[str],
    *,
    final: bool = True,
    check: Callable[[list[str]], None] | None = None,
) -> int:
    """Run `verb` over the targets `rest` selects. `check`, when given, is run
    on every child's argv before any child starts and raises to refuse the
    batch (dispatch passes the parse each child would do)."""
    tasks = _expand(tool, verb, rest)
    role = "domain" if tool == constants.DOM_TOOL else "system"
    if not tasks:
        console.out(f"no {role}s matched -- nothing to do")
        return 0
    if check is not None:
        for task in tasks:
            for step in task.steps:
                check(step)
    return execute(
        tool,
        verb,
        tasks,
        report_path=cli.peek(rest, constants.OPT_REPORT),
        fail_fast=constants.OPT_FAIL_FAST in rest,
        brief=constants.OPT_BRIEF in rest,
        final=final,
    )


def execute(
    tool: str,
    label: str,
    tasks: list[Task],
    *,
    report_path: str | None = None,
    fail_fast: bool = False,
    brief: bool = False,
    final: bool = True,
) -> int:
    """Run `tasks` through the generic runner; when it emits the summary
    (`final`) the run's ok/error is done and the caller must not add one."""
    role = "domain" if tool == constants.DOM_TOOL else "system"
    rc = core_batch.execute(
        label,
        tasks,
        spawn_for(tool),
        console.renderer(),
        role=role,
        fail_fast=fail_fast,
        report_path=report_path,
        final=final,
        brief=brief,
    )
    if final:
        console.mark_final()
    return rc
