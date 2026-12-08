#
# Copyright 2026 Tabsdata Inc.
#

"""``tdd _1p`` -- what tdd fetches from and pushes to 1Password.

    tdd _1p fetch [--crypto [1p:VAULT] [--item ITEM] [--field FIELD]]
                  [--secrets [1p:VAULT]] [--pypi-uv-publish [1p:VAULT]]
                  [--format export|github|json|view] [--device console|file]
    tdd _1p push --vault 1p:VAULT --entry PATH|-

``--crypto`` reads the one field that is the descriptor key
(``_TDD_CRYPTO_KEY``) out of a personal vault; ``--secrets`` sweeps a shared
vault, every item's fields becoming ``<ITEM>__<FIELD>`` variables, plus
``_TDD_SYSTEMS``, the list of the prefixes it set; ``--pypi-uv-publish`` reads the
package-upload credentials next to the key and names them as uv publish reads them,
``UV_PUBLISH_USERNAME``/``UV_PUBLISH_PASSWORD``. Any mix, one call: the result is
``export`` lines, printed as the outcome for the caller to apply -- or, as
``github``, the same variables as a GitHub Actions step appends them to
``$GITHUB_ENV``, every value first masked out of the job log.

This is plumbing for ``tdd env set --crypto/--secrets/--pypi-uv-publish`` and for
the CI step that loads the secrets of a run. A Python process cannot change
the shell that runs it, so ``env`` -- a shell command -- runs this and applies
the lines, and nothing is written to disk unless ``--device file`` asks for a
file to carry. The providers live in ``common.core.secrets``; this tool only
chooses what to read and checks it.

``push`` files one item in a vault, replacing what is filed under its title
(delete, then create: a create alone duplicates) -- the other end of
``tdd system 1p-template`` and ``tdd system info --format 1p``, which write the
item. It was ``tdd system 1p-set``; filing an item touches no system.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys
import tempfile

from tabsdata_dev.common.core import cli, render, secrets, secrets_1p
from tabsdata_dev.common.core.errors import ToolError

NAME = "_1p"
DESCRIPTION = (
    "fetches the crypto key and secrets from 1Password (for tdd env) and pushes "
    "items to it"
)

FETCH = "fetch"
PUSH = "push"
ACTIONS = (FETCH, PUSH)
#: `fetch`'s own renderings: the lines a shell applies (the default), and the
#: lines a GitHub Actions step appends to $GITHUB_ENV.
FMT_EXPORT = "export"
FMT_GITHUB = "github"
FMT_JSON = "json"
FMT_VIEW = "view"
#: Where `fetch`'s outcome goes: printed, or written to a new file in the
#: system temp folder whose path is printed instead.
DEVICE_CONSOLE = "console"
DEVICE_FILE = "file"
DEVICES = (DEVICE_CONSOLE, DEVICE_FILE)
DEFAULT_DEVICE = DEVICE_CONSOLE
FILE_PREFIX = "tdd-1p-"
#: The variables the github rendering leaves unmasked: not secrets, and the
#: words they hold (`PG S3`) would be hidden everywhere in the log.
UNMASKED = (secrets.SYSTEMS_ENV,)
# Where fetch reads from when --crypto / --secrets are given alone: the
# Employee vault every user has (item DevSecrets, the field that item has
# always had) and the team's shared vault. Literals: no variable of the
# environment chooses a vault. `tdd env` passes the vaults it keeps in env.toml,
# the same two unless changed there.
DEFAULT_CRYPTO_VAULT = "1p:Employee"
DEFAULT_SECRETS_VAULT = "1p:dev_xp"
DEFAULT_CRYPTO_ITEM = "DevSecrets"
# Short names for the shared vaults, taken wherever a vault is (`--crypto`,
# `--secrets`, `--pypi-uv-publish`, `push --vault`, and `tdd env set --vault`, which
# hands them on as they are): the team's, and the one holding the cloud admin
# systems' items. An alias, never a default: --secrets alone still reads
# DEFAULT_SECRETS_VAULT.
VAULT_ALIASES = {"@dev": "1p:dev_xp", "@admin": "1p:dev_admin_cloud"}
DEFAULT_CRYPTO_FIELD = "TD_BACKENDS_CRYPTO_KEY"
# The PyPI upload credentials live in the crypto key's item, under names of
# their own; exported under the names uv publish reads (`--username`/`--password`), so
# `uv publish` needs nothing else.
UV_PUBLISH_ITEM = DEFAULT_CRYPTO_ITEM
UV_PUBLISH_FIELDS = (
    ("PYPI_USERNAME", "UV_PUBLISH_USERNAME"),
    ("PYPI_PASSWORD", "UV_PUBLISH_PASSWORD"),
)


def resolve_vault(option: str, value: str | None) -> str | None:
    """`value` with a vault alias (`@dev`, `@admin`) replaced by the ref it
    stands for; a ref, or nothing, as it is. An unknown alias is refused,
    naming the known ones, rather than read as a vault called `@x`."""
    if not value or not value.startswith("@"):
        return value
    if value not in VAULT_ALIASES:
        known = ", ".join(f"{k} ({v})" for k, v in VAULT_ALIASES.items())
        raise ToolError(f"{option}: unknown vault alias {value!r} (known: {known})")
    return VAULT_ALIASES[value]


def _ref(option: str, value: str) -> tuple[str, str]:
    """(provider, vault) of a provider ref such as ``1p:Employee``."""
    scheme, sep, vault = value.partition(":")
    if not sep or not scheme.strip() or not vault.strip():
        raise ToolError(
            f"{option} takes a provider ref, 1p:VAULT (e.g. 1p:dev_xp), got {value!r}"
        )
    return scheme.strip(), vault.strip()


def crypto_key(ref: str, item: str, field: str) -> str:
    """The descriptor key at `item`/`field` of the vault `ref` names, refused
    when it is shorter than the crypto module accepts -- better here, with
    where it came from, than at the first descriptor it fails to open."""
    scheme, vault = _ref("--crypto", ref)
    value = secrets.read_field(scheme, vault, item, field)
    if len(value) < secrets.CRYPTO_KEY_MIN_LEN:
        raise ToolError(
            f"{secrets.CRYPTO_KEY_ENV} from {scheme}:{vault}/{item}/{field} is "
            f"{len(value)} characters; it must be at least "
            f"{secrets.CRYPTO_KEY_MIN_LEN}"
        )
    return value


def read_entry(entry: str) -> dict:
    """The item JSON `--entry` names: a file, or ``-`` for stdin, reduced to
    what a create may carry (`secrets_1p.for_upload`), so a whole `op item get
    --format=json` can be handed straight back.

    Refuses anything that is not an item, by the three keys `op item create`
    needs -- a title to file it under, a category to shape it, and the fields
    themselves. Better here than as op's own error after the delete has already
    happened."""
    if entry == "-":
        # Decode the pipe ourselves: sys.stdin's encoding follows the locale, so
        # an item read under LANG=C would not survive a non-ASCII value.
        text = sys.stdin.buffer.read().decode("utf-8")
        where = "stdin"
    else:
        try:
            text = pathlib.Path(entry).expanduser().read_text(encoding="utf-8")
        except OSError as exc:
            raise ToolError(f"cannot read --entry {entry}: {exc}")
        where = entry
    try:
        item = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ToolError(f"{where} is not valid JSON: {exc}")
    if not isinstance(item, dict):
        raise ToolError(f"{where} must be one 1Password item (a JSON object)")
    missing = [k for k in secrets_1p.UPLOAD_KEYS if not item.get(k)]
    if missing:
        raise ToolError(
            f"{where} is not a 1Password item: no {', '.join(missing)} "
            f"(`tdd system 1p-template --type TYPE` writes one)"
        )
    return secrets_1p.for_upload(item)


def _vault(option: str, value: str) -> str:
    """The vault a `1p:VAULT` ref names; filing speaks 1Password only."""
    scheme, vault = _ref(option, value)
    if scheme != "1p":
        raise ToolError(f"{option}: only 1p:VAULT files an item, got {value!r}")
    return vault


def _push(args: argparse.Namespace, out: render.Renderer) -> int:
    args.vault = resolve_vault("--vault", args.vault)
    vault = _vault("--vault", args.vault)  # refused before the entry is read
    item = read_entry(args.entry)
    title = str(item["title"])
    out.info(f"pushing '{title}' to {args.vault}")
    replaced, item_id = secrets_1p.set_item(vault, item)
    return out.ok(
        f"{'replaced' if replaced else 'created'} '{title}' in {args.vault}"
        + (f" ({item_id})" if item_id else "")
        + (" -- the item it replaced is in Recently Deleted" if replaced else ""),
        vault=vault,
        title=title,
        replaced=replaced,
        id=item_id,
    )


def _fetch(args: argparse.Namespace, out: render.Renderer) -> int:
    args.crypto = resolve_vault("--crypto", args.crypto)
    args.secrets = resolve_vault("--secrets", args.secrets)
    args.pypi_uv_publish = resolve_vault("--pypi-uv-publish", args.pypi_uv_publish)
    if not args.crypto and not args.secrets and not args.pypi_uv_publish:
        raise ToolError(
            "nothing to fetch: pass --crypto [1p:VAULT], --secrets [1p:VAULT] "
            "and/or --pypi-uv-publish [1p:VAULT]"
        )
    if (args.item or args.field) and not args.crypto:
        raise ToolError("--item and --field say where the crypto key is; pass --crypto")
    if args.secrets:
        _ref("--secrets", args.secrets)  # refused before anything is read
    if args.pypi_uv_publish:
        _ref("--pypi-uv-publish", args.pypi_uv_publish)
    found: dict[str, str] = {}
    if args.crypto:
        item = args.item or DEFAULT_CRYPTO_ITEM
        field = args.field or DEFAULT_CRYPTO_FIELD
        out.debug(f"reading {args.crypto}/{item}/{field}")
        found[secrets.CRYPTO_KEY_ENV] = crypto_key(args.crypto, item, field)
    if args.pypi_uv_publish:
        scheme, vault = _ref("--pypi-uv-publish", args.pypi_uv_publish)
        for field, name in UV_PUBLISH_FIELDS:
            out.debug(f"reading {args.pypi_uv_publish}/{UV_PUBLISH_ITEM}/{field}")
            found[name] = secrets.read_field(scheme, vault, UV_PUBLISH_ITEM, field)
    if args.secrets:
        out.debug(f"reading every item of {args.secrets}")
        found.update(secrets.with_systems_var(secrets.fetch(args.secrets)))
    return _render(args, out, found)


def _render(
    args: argparse.Namespace, out: render.Renderer, found: dict[str, str]
) -> int:
    """The outcome of a fetch, by format and then by device: each format
    renders `found` its own way, and the device says whether that rendering is
    printed or filed (`_filed`) with its path printed instead."""
    names = list(found)
    summary = f"fetched {len(names)} variable(s): {' '.join(names)}"
    match args.format:
        case "export":
            # The lines to apply: `tdd env` evaluates them on macOS and Linux;
            # for Windows they are a file to carry and dot-source there.
            lines = secrets.render(found, FMT_EXPORT, args.platform)
            suffix = ".ps1" if args.platform == "windows" else ".sh"
            match args.device:
                case "console":
                    return out.ok(lines, names=names)
                case "file":
                    return _filed(out, lines, suffix, names)
        case "github":
            # The masks go out first, as events -- stderr, where the runner
            # reads workflow commands as it does on stdout -- so the job log
            # hides every value before anything could show it; the outcome is
            # the $GITHUB_ENV lines alone, for the step to append.
            for line in secrets.github_mask_lines(found, UNMASKED):
                out.info(line)
            out.info(summary)
            lines = secrets.github_env_lines(found)
            match args.device:
                case "console":
                    return out.ok(lines, names=names)
                case "file":
                    return _filed(out, lines, ".env", names)
        case "json":
            # Asked for by name, by a program: the values travel, in the event
            # or in the file.
            match args.device:
                case "console":
                    return out.ok(summary, names=names, values=found)
                case "file":
                    return _filed(out, secrets.render(found, FMT_JSON), ".json", names)
        case "view":
            # For a person at a terminal: what was read, never the values.
            match args.device:
                case "console":
                    return out.ok(summary, names=names)
                case "file":
                    return _filed(out, summary, ".txt", names)
    raise ToolError(f"cannot render --format {args.format} on --device {args.device}")


def _filed(out: render.Renderer, content: str, suffix: str, names: list[str]) -> int:
    """`content` in a new file of the system temp folder, created readable by
    the user alone (mkstemp's 0600), under a name of its own: the file holds
    the values in clear, and nothing else must reuse or guess it. The path is
    the outcome."""
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", prefix=FILE_PREFIX, suffix=suffix, delete=False
    ) as handle:
        handle.write(content + "\n")
    path = pathlib.Path(handle.name)
    return out.ok(str(path), names=names, path=str(path))


def body(args: argparse.Namespace, out: render.Renderer) -> int:
    if args.action not in ACTIONS:
        raise ToolError(f"a subcommand is required: {', '.join(ACTIONS)} (see --help)")
    if args.action == PUSH:
        return _push(args, out)
    return _fetch(args, out)


def _common(
    sub: argparse.ArgumentParser, formats: dict[str, str], default: str
) -> None:
    """--format/--verbose after the subcommand word too, with the formats that
    subcommand renders. SUPPRESS so an unused copy does not overwrite what was
    given before the word; the top-level default (export) is what `fetch`
    takes, and `push`, which has nothing to export, reads it as view."""
    sub.add_argument(
        "--format",
        choices=tuple(formats),
        default=argparse.SUPPRESS,
        help="; ".join(f"{k}: {v}" for k, v in formats.items())
        + f" (default: {default})",
    )
    sub.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        default=argparse.SUPPRESS,
        help="show debug events too",
    )


def configure(p: argparse.ArgumentParser) -> None:
    p.epilog = (
        f"examples: tdd {NAME} {FETCH} --crypto --secrets\n"
        f"          tdd system 1p-template --type s3 | tdd {NAME} {PUSH} "
        "--vault 1p:dev_xp --entry -"
    )
    sub = p.add_subparsers(dest="action", metavar="SUBCOMMAND")
    fetch = sub.add_parser(
        FETCH,
        help="fetches the crypto key, a vault's secrets and/or the PyPI upload "
        "credentials, as export lines",
        description=(
            "Fetches the descriptor crypto key (--crypto), every secret of a "
            "shared vault (--secrets) and/or the PyPI upload credentials "
            "(--pypi-uv-publish) from 1Password. By default (--format export) "
            "they are printed as export lines, the outcome of the command, for a "
            "shell to apply -- `tdd env set --crypto --secrets` does; github "
            "prints them as a GitHub Actions step appends them to $GITHUB_ENV, "
            "after masking every value out of the job log (`... --format github "
            '>> "$GITHUB_ENV"`); view names what was fetched without the values, '
            "json carries them. --device file writes the outcome to a new file "
            "in the system temp folder and prints its path instead."
        ),
    )
    fetch.add_argument(
        "--crypto",
        nargs="?",
        const=DEFAULT_CRYPTO_VAULT,
        default=None,
        metavar="1p:VAULT",
        help=f"fetch {secrets.CRYPTO_KEY_ENV} from this vault (alone: "
        f"{DEFAULT_CRYPTO_VAULT}); at least {secrets.CRYPTO_KEY_MIN_LEN} characters",
    )
    fetch.add_argument(
        "--item",
        default=None,
        metavar="ITEM",
        help=f"--crypto: the item holding the key (default: {DEFAULT_CRYPTO_ITEM})",
    )
    fetch.add_argument(
        "--field",
        default=None,
        metavar="FIELD",
        help=f"--crypto: the field of that item (default: {DEFAULT_CRYPTO_FIELD})",
    )
    fetch.add_argument(
        "--secrets",
        nargs="?",
        const=DEFAULT_SECRETS_VAULT,
        default=None,
        metavar="1p:VAULT",
        help=f"fetch every item of this vault (alone: {DEFAULT_SECRETS_VAULT}) as "
        f"<ITEM>__<FIELD> variables, plus {secrets.SYSTEMS_ENV}, the prefixes "
        "set; an item titled _* is skipped",
    )
    fetch.add_argument(
        "--pypi-uv-publish",
        nargs="?",
        const=DEFAULT_CRYPTO_VAULT,
        default=None,
        metavar="1p:VAULT",
        help=f"fetch {' and '.join(f for f, _ in UV_PUBLISH_FIELDS)} from item "
        f"{UV_PUBLISH_ITEM} of this vault (alone: {DEFAULT_CRYPTO_VAULT}) as "
        f"{' and '.join(n for _, n in UV_PUBLISH_FIELDS)}, the names uv publish reads",
    )
    fetch.add_argument(
        "--platform",
        choices=secrets.PLATFORMS,
        default=secrets.DEFAULT_PLATFORM,
        help="the machine the export is for: macos and linux get export lines "
        "for a shell to eval; windows, which has no 1Password, a PowerShell "
        "file to save and dot-source there (`> secrets.ps1`, then "
        "`. .\\secrets.ps1`) (default: %(default)s)",
    )
    fetch.add_argument(
        "--device",
        choices=DEVICES,
        default=DEFAULT_DEVICE,
        help="where the outcome goes: console prints it; file writes it to a "
        "new file in the system temp folder, readable by you alone, and prints "
        "that file's path -- the file holds the values in clear, delete it once "
        "applied (default: %(default)s)",
    )
    _common(
        fetch,
        {
            FMT_EXPORT: "the variables to apply, written for --platform",
            FMT_GITHUB: "the variables as $GITHUB_ENV reads them, every value "
            "masked out of the job log first (the masks go to stderr)",
            FMT_VIEW: "the names fetched, never the values",
            FMT_JSON: "JSON Lines, the values included",
        },
        FMT_EXPORT,
    )
    push = sub.add_parser(
        PUSH,
        help="pushes a 1Password item to a vault, replacing what is filed under its title",
        description=(
            "Pushes one 1Password item to a vault, replacing what is filed under "
            "its title: delete, then create, since 1Password keys an item on the id "
            "it assigns and a create alone would make a second one. The item goes "
            "to `op` on stdin, never in argv or a file. `tdd system 1p-template` "
            "and `tdd system info --format 1p` write one; so does `op item get "
            "--format=json`, whose identity (id, vault, timestamps, field "
            "references) is dropped on the way."
        ),
    )
    push.add_argument(
        "--vault",
        required=True,
        metavar="1p:VAULT",
        help="the vault to push the item to, as a provider ref or an alias: "
        + ", ".join(f"{k} ({v})" for k, v in VAULT_ALIASES.items()),
    )
    push.add_argument(
        "--entry",
        required=True,
        metavar="PATH",
        help="the item JSON (`-` reads it from stdin)",
    )
    _common(push, {FMT_VIEW: "one line", FMT_JSON: "JSON Lines"}, FMT_VIEW)


def main() -> int:
    return cli.run(
        NAME,
        DESCRIPTION,
        body,
        configure=configure,
        formats={
            FMT_EXPORT: "fetch's export, for a shell to apply",
            FMT_GITHUB: "fetch's $GITHUB_ENV lines, for a GitHub Actions step to append",
        },
        default_format=FMT_EXPORT,
    )


if __name__ == "__main__":
    raise SystemExit(main())
