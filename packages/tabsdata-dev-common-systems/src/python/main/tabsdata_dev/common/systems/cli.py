#
# Copyright 2026 Tabsdata Inc.
#

"""Shared CLI plumbing for command modules: the ``Context`` handed to every
``run(ctx)``, an argv peeker the dispatcher uses to pick a target before full
parsing, and ``add_*`` helpers so every command declares its options with the
same (constant) flag names. Option help names the env var it overrides.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path

from tabsdata_dev.common.core import secrets
from tabsdata_dev.common.systems import constants, descriptor, protocols
from tabsdata_dev.common.systems.errors import TdxError


class UsageError(TdxError):
    """A bad command line, rendered like any other error (exit 1, not 2)."""


class ArgumentParser(argparse.ArgumentParser):
    """argparse that raises instead of printing usage and exiting 2, so the
    runner renders the problem as an ``error`` event; ``--help`` still prints
    and exits 0 the normal way."""

    def error(self, message: str):
        raise UsageError(f"{self.prog}: {message} (see --help)")


def add_format_verbose(
    parser: argparse.ArgumentParser, renders: tuple[str, ...] = ()
) -> None:
    """The options every command takes (docs/command-cli-guidelines.md). The
    runner reads them from raw argv before parsing; they are declared here so
    ``-h`` lists them and argparse accepts them.

    `renders` are the shapes a command can render its payload as -- shell lines,
    a 1Password item -- which ride on this same ``--format``. The runner consumes
    only ``json``/``view`` itself, so one of these reaches the command's own
    parser and leaves the event envelope on ``view``."""
    extra = f"; {', '.join(renders)} render the result itself" if renders else ""
    parser.add_argument(
        constants.OPT_FORMAT,
        default=constants.FMT_VIEW,
        choices=(*constants.BASE_FORMATS, *renders),
        help=f"json is one event per line (default: view){extra}",
    )
    add_verbose(parser)


def add_verbose(parser: argparse.ArgumentParser) -> None:
    """``-v`` alone, for a command that renders one shape and so has no
    ``--format`` to offer (the runner still reads both from raw argv)."""
    parser.add_argument(
        constants.OPT_VERBOSE, "-v", action="store_true", help="show debug events too"
    )


@dataclass
class Context:
    """What a command's ``run(ctx)`` receives.

    ``info`` is the descriptor the command operates on — the :class:`SystemInfo`
    for system verbs, the :class:`DomainInfo` for domain verbs (except
    ``create``, which receives the *system* info because the domain does not
    exist yet, and system ``create`` / ``fetch-bin``, which have no descriptor
    yet and get ``None``). ``path`` is that descriptor's file (``None`` when
    absent). ``system`` is the backend instance; ``store_dir`` is this tool's
    store directory."""

    tool: str
    verb: str
    slug: str
    system: protocols.Backend
    args: argparse.Namespace
    name: str | None
    info: descriptor.SystemInfo | descriptor.DomainInfo | None
    path: Path | None
    store_dir: Path


def peek(argv: list[str], flag: str) -> str | None:
    """The value of `flag` in raw `argv` (``--flag value`` or ``--flag=value``),
    or None. Used before argparse runs to choose which system / descriptor a verb
    targets."""
    for i, tok in enumerate(argv):
        if tok == flag:
            return argv[i + 1] if i + 1 < len(argv) else None
        if tok.startswith(flag + "="):
            return tok[len(flag) + 1 :]
    return None


def add_type(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        constants.OPT_TYPE,
        metavar="TYPE",
        help="system type (e.g. mysql); a comma list or ALL (every type made without naming it) selects several",
    )


def add_sys(
    parser: argparse.ArgumentParser, required: bool = True, multi: bool = True
) -> None:
    parser.add_argument(
        constants.OPT_SYS,
        required=required,
        metavar="NAME",
        help="system name; a comma list or ALL selects several, and on "
        "destroy a quoted PREFIX* every stored system with that prefix"
        if multi
        else "system name",
    )


def add_domain(
    parser: argparse.ArgumentParser, required: bool = True, multi: bool = True
) -> None:
    parser.add_argument(
        constants.OPT_DOMAIN,
        required=required,
        metavar="NAME",
        help="domain name; a comma list or ALL selects several, and on "
        "destroy a quoted PREFIX* every stored domain with that prefix"
        if multi
        else "domain name",
    )


def add_data_dir(parser: argparse.ArgumentParser) -> None:
    """``--data-dir DIR``, on every verb of both tools. The dispatcher applies it
    from raw argv before any parser runs (see ``store.use``); it is declared so
    ``-h`` lists it and argparse accepts it."""
    parser.add_argument(
        constants.OPT_DATA_DIR,
        default=None,
        metavar="DIR",
        help=f"the store: systems in DIR/system, domains in DIR/domain "
        f"(default: ${constants.ENV_DATA_DIR}, else <tdd_dir>/data)",
    )


def add_manifest(parser: argparse.ArgumentParser, action: str) -> None:
    """Declare ``--manifest FILE`` as an alternative to naming targets.

    The dispatcher peels this off raw argv and fans the verb out over the
    manifest's entries, so the value never reaches this parser — but the option
    is real, and without declaring it here ``-h`` would deny it exists."""
    parser.add_argument(
        constants.OPT_MANIFEST,
        default=None,
        metavar="FILE",
        help=f"{action} every entry the YAML manifest names, in parallel, "
        f"instead of naming targets (- = stdin)",
    )


def add_sync(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        constants.OPT_SYNC,
        action="store_true",
        help=f"with {constants.OPT_MANIFEST}: reconcile — also destroy store "
        f"entries the manifest omits",
    )


def add_report(parser: argparse.ArgumentParser) -> None:
    """Declare ``--report FILE`` — the batch runner's JSON run record.

    Batch verbs (a list / ``ALL`` selector) never reach an argparse parser: the
    dispatcher peeks this off raw argv. A ``--manifest`` run does parse its
    options, so it declares the flag here to accept (and document) it."""
    parser.add_argument(
        constants.OPT_REPORT,
        default=None,
        metavar="FILE",
        help="write a JSON record of the run (per-target status, seconds and "
        "output) to FILE",
    )


def add_fail_fast(parser: argparse.ArgumentParser) -> None:
    """Declare ``--fail-fast`` — see :func:`add_report` on why it is needed."""
    parser.add_argument(
        constants.OPT_FAIL_FAST,
        action="store_true",
        help="stop launching further targets once one fails (default: attempt "
        "every target)",
    )


def add_brief(parser: argparse.ArgumentParser) -> None:
    """Declare ``--brief`` — see :func:`add_report` on why it is needed."""
    parser.add_argument(
        constants.OPT_BRIEF,
        action="store_true",
        help="one line per target: its result, and a failure's output (default: "
        "every target's output as it finishes; --verbose shows it under --brief)",
    )


def add_admin(parser: argparse.ArgumentParser, selects: str) -> None:
    """Declare ``--admin`` -- see :func:`add_report` on why it is needed: like
    the other batch flags it is peeked off raw argv and never reaches a child."""
    parser.add_argument(
        constants.OPT_ADMIN,
        action="store_true",
        help=f"admin systems only: {selects} selects them and nothing else, and "
        f"a named target must be one (default: {selects} leaves them out)",
    )


def add_force(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        constants.OPT_FORCE,
        "-f",
        action="store_true",
        help="overwrite / drop-first if present",
    )


# The dests are the flags' own names: a `<command>.toml` default is keyed by
# dest and passed back as `--<dest>`, so `name_prefix` became a `--name-prefix`
# no verb takes.
def add_sys_prefix(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        constants.OPT_SYS_PREFIX,
        dest="sys_prefix",
        default=None,
        metavar="PREFIX",
        help="prepend PREFIX_ to the created system name(s)",
    )


def add_domain_prefix(parser: argparse.ArgumentParser) -> None:
    """``--domain-prefix PREFIX``, on every domain verb. The dispatcher applies
    it from raw argv to what ``--domain`` names (see ``dispatch._prefix_domains``)
    and the store listings filter by it; a create prefixes the name it makes."""
    parser.add_argument(
        constants.OPT_DOMAIN_PREFIX,
        dest="domain_prefix",
        default=None,
        metavar="PREFIX",
        help="the domains are PREFIX_<name>: a created or named domain gets "
        "PREFIX_ prepended, and ALL, list and manifest take only the PREFIX_ ones",
    )


def apply_prefix(name: str, prefix: str | None) -> str:
    """``PREFIX_name`` when `prefix` is set, else `name` unchanged.

    A name that already starts with ``PREFIX_`` is left alone, so applying a
    prefix twice is applying it once: a batch child is handed the full name and
    may be handed the prefix again -- by its passthrough, or by a configured
    default the dispatcher merges into every run."""
    if not prefix or name.startswith(f"{prefix}_"):
        return name
    return f"{prefix}_{name}"


def has_prefix(name: str, prefix: str | None) -> bool:
    """Whether `name` is in the ``PREFIX_`` namespace (any name, without one)."""
    return not prefix or name.startswith(f"{prefix}_")


def add_ports(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        constants.OPT_PORTS,
        dest="ports",
        default=None,
        metavar="PORT,PORT,...",
        help="pin the host ports to use if the system needs any (default: the "
        "first free ports of this system type's own slot, see system ports)",
    )


def add_sys_hostname(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        constants.OPT_SYS_HOSTNAME,
        dest="sys_hostname",
        default=None,
        metavar="HOST",
        help="hostname the system advertises in its descriptor instead of "
        "127.0.0.1, so the domains created from it are reachable from other "
        "machines (container systems only)",
    )


def parse_hostname(raw: str) -> str:
    """Validate the ``--sys-hostname`` value: a bare hostname or IPv4 address.

    Every endpoint the descriptor records is built as ``<host>:<port>``, so a
    value carrying a scheme, a port or an IPv6 literal would be spliced into a
    URL that no client — nor tdx's own URL parsing — can read back."""
    host = raw.strip()
    if not host:
        raise TdxError(f"{constants.OPT_SYS_HOSTNAME}: hostname is empty")
    for char, what in ((":", "a port or an IPv6 literal"), ("/", "a scheme or path")):
        if char in host:
            raise TdxError(
                f"{constants.OPT_SYS_HOSTNAME}: {host!r} contains {what} — pass a "
                f"bare hostname or IPv4 address"
            )
    if any(c.isspace() or c in "@?#[]" for c in host):
        raise TdxError(
            f"{constants.OPT_SYS_HOSTNAME}: not a hostname or IPv4 address: {host!r}"
        )
    return host


def parse_ports(raw: str | None) -> list[int]:
    """Parse the ``--ports`` comma list into port numbers (``[]`` if unset)."""
    ports: list[int] = []
    for tok in (raw or "").split(","):
        tok = tok.strip()
        if not tok:
            continue
        try:
            ports.append(int(tok))
        except ValueError:
            raise TdxError(f"--ports: not a port number: {tok!r}")
    return ports


def add_dry_run(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        constants.OPT_DRY_RUN,
        dest="dry_run",
        action="store_true",
        help="print what would be created/destroyed without doing it",
    )


def add_descriptor_only(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        constants.OPT_DESCRIPTOR_ONLY,
        dest="descriptor_only",
        action="store_true",
        help="write the descriptor without provisioning anything (no containers, "
        "cloud or SQL calls)",
    )


def add_defects(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        constants.OPT_DEFECTS,
        dest="defects",
        action="store_true",
        help="make data that fails data-quality checks on purpose, in a share "
        "that changes with every modify-data run, for a model that has defects "
        "(finance, revops); kept with the domain until the next load",
    )


def add_data_dry_run(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        constants.OPT_DRY_RUN,
        dest="dry_run",
        action="store_true",
        help="plan the operations without applying them; the system and the "
        "descriptor are not touched (with --emit-ops, the plan is written there)",
    )


def add_emit_ops(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        constants.OPT_EMIT_OPS,
        dest="emit_ops",
        default=None,
        metavar="FILE",
        help="append the operations to FILE, one JSON line each, once they are "
        "applied (or planned, with --dry-run)",
    )


def add_trx_mode(parser: argparse.ArgumentParser) -> None:
    from tabsdata_dev.common.systems import trx

    parser.add_argument(
        constants.OPT_TRX_MODE,
        dest="trx_mode",
        default=trx.TrxMode.SERIAL.value,
        metavar="MODE",
        help="how the transactions are applied, on a SQL system: serial (one "
        "at a time), interleaved (open at once, a statement from each in turn, "
        "each committing after its last), nested (each begun inside the one "
        "before it, committed inside it too) or mix (groups of --trx-concurrency "
        "transactions, each group the next of serial, interleaved, nested) "
        "(default serial)",
    )


def add_trx_concurrency(parser: argparse.ArgumentParser) -> None:
    from tabsdata_dev.common.systems import trx

    parser.add_argument(
        constants.OPT_TRX_CONCURRENCY,
        dest="trx_concurrency",
        type=int,
        default=trx.DEFAULT_CONCURRENCY,
        metavar="N",
        help="transactions open at once under interleaved, nested and mix "
        f"(default {trx.DEFAULT_CONCURRENCY}); serial opens one",
    )


def add_latch(parser: argparse.ArgumentParser) -> None:
    # Parsed here so the flag is accepted; the dispatcher reads it from raw argv.
    parser.add_argument(
        constants.OPT_LATCH,
        default=None,
        metavar="FILE",
        help="write FILE.ok/FILE.err then touch FILE on completion (background wait)",
    )


def add_model(parser: argparse.ArgumentParser, required: bool = True) -> None:
    parser.add_argument(
        constants.OPT_MODEL, required=required, metavar="MODEL", help="model name"
    )


def add_size(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        constants.OPT_SIZE,
        type=int,
        default=1,
        metavar="N",
        help="size multiplier: 1 = base (~100 rows of each sizeable entity), "
        "N = N x base (default 1)",
    )


def add_platform(parser: argparse.ArgumentParser) -> None:
    """``--platform``: the shell an ``export`` is written for, as ``tdd _1p
    fetch`` takes it."""
    parser.add_argument(
        "--platform",
        choices=secrets.PLATFORMS,
        default=secrets.DEFAULT_PLATFORM,
        help="the machine --format export is for: macos and linux get sh export "
        "lines to eval; windows, PowerShell $env: lines to pipe to "
        "Invoke-Expression (default: %(default)s)",
    )


def add_prefix(parser: argparse.ArgumentParser) -> None:
    """``--prefix``: how the rendered keys are named -- the ``<PREFIX>__<KEY>``
    of the shell forms, and for ``1p`` the item's title, which is the very thing
    that becomes that prefix when the item is read back."""
    parser.add_argument(
        constants.OPT_PREFIX,
        default=None,
        metavar="PREFIX",
        help="emit keys as <PREFIX>__<KEY>, or title a 1p item (one backend; a "
        "batch render uses each backend's own name)",
    )


def add_key(parser: argparse.ArgumentParser) -> None:
    """``--key``: the meta keys a ``json``/``export``/``unset`` render is
    limited to -- how ``tdd env set --anthropic`` takes one value out of a
    descriptor rather than every variable it holds."""
    parser.add_argument(
        constants.OPT_KEY,
        action="append",
        default=None,
        metavar="KEY",
        dest="keys",
        help="render only this key of the descriptor (repeatable; --format "
        "json|export|unset; a key the descriptor lacks is an error)",
    )
