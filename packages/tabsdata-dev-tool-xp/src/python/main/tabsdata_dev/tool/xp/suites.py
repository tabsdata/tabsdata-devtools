#
# Copyright 2026 Tabsdata Inc.
#
"""Where suites come from: ``--suite SELECTOR`` under a suites directory.

The suites are carried BY this package -- ``xp-tool/suites/`` and
``xp-tool/connections/`` are tabsdata-xp's trees, copied verbatim -- and are the
default; ``--suites-dir DIR`` looks a selector up there instead
(``export-suites --dir`` writes a copy to edit). They live at the repo root and
a wheel build copies them in beside this module; see `builtin_root()`. A
selector is ``<type>/<name>`` (``.json`` optional) for one definition, or
``<type>`` for a suite DIRECTORY, which fans out to every definition JSON
beneath it, at any depth but a ``_`` dir's -- one instance/project per file (a
"swim lane"). An explicit
path to a file or dir still works when no selector matches. The
``connections/`` templates are found by walking up from the suite dir to the
first ancestor holding one (the XP root), else the built-in ones are used.
"""

from __future__ import annotations

import json
import pathlib
import re
import shutil
from importlib.resources import files

from tabsdata_dev.common.core import proc

from . import state

SECTIONS = {
    "domain-manifest",
    "domains",
    "collections",
    "functions",
    "triggers",
    "monitor",
    "actions",
    "sentinel",
    # retired, still recognised so a suite holding one fails loudly when read
    "live",
    "execute",
}


def is_suite_def(path: pathlib.Path) -> bool:
    """True if ``path`` is a suite-definition JSON -- a list of stages carrying
    at least one suite section -- rather than some other JSON living in the dir.
    The older single object is recognised too, so reading it fails loudly with
    what to convert it to instead of a suite dir silently skipping it."""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return False
    if isinstance(doc, dict):
        return bool(SECTIONS & doc.keys())
    return isinstance(doc, list) and any(
        isinstance(e, dict) and SECTIONS & e.keys() for e in doc
    )


#: Dirs beside the suites that hold their code, never suites of their own.
NOT_SUITES = {"functions", "scripts", "lib", "connections", "__pycache__"}


def is_manual(directory: pathlib.Path) -> bool:
    """A ``_``-prefixed dir is run only when a selector names it (or a dir
    under it): its parent's fan-out and ``ALL`` pass it by. For what must not
    run with its neighbours -- a 100 GB volume run, a lane needing a system the
    smoke clusters lack."""
    return directory.name.startswith("_")


def lane_files(directory: pathlib.Path) -> list[pathlib.Path]:
    """Every definition at or under `directory`, the lanes a selector of it
    fans out to: its own files, then each sub-dir's, in path order. A
    ``_``-prefixed sub-dir is left out (`is_manual`), and so are the dirs that
    hold code (`NOT_SUITES`)."""
    found = [p for p in sorted(directory.glob("*.json")) if is_suite_def(p)]
    for sub in sorted(p for p in directory.iterdir() if p.is_dir()):
        if sub.name in NOT_SUITES or is_manual(sub):
            continue
        found += lane_files(sub)
    return found


def lane_key(directory: pathlib.Path, definition: pathlib.Path) -> str:
    """A lane's name within its suite dir: its path under the dir, ``_``-joined
    (``postgres_source`` for ``postgres/source.json``). The stem alone was
    enough while a dir's lanes were its own files; nested, every connector has
    its ``source.json``."""
    if directory.name.startswith("@"):  # a group's: its lanes are under its dir
        directory = directory.parent
    rel = definition.relative_to(directory).with_suffix("")
    return _ident("_".join(rel.parts))


#: A suite's groups: ``{"suite_groups": ["incrementals", "formats"]}``, an
#: entry beside its stages. A group selects one concern across the tree --
#: ``@incrementals`` -- where a dir selects one place in it.
SUITE_GROUPS = "suite_groups"
_GROUP_RE = re.compile(r"[a-z][a-z0-9_-]{0,39}")


def groups_of(doc, definition: pathlib.Path) -> list[str]:
    """The suite groups `doc` declares, in order, each once. A malformed entry
    dies naming it -- `build_instance` reads every suite through here."""
    groups: list[str] = []
    for i, element in enumerate(doc if isinstance(doc, list) else [], 1):
        if not isinstance(element, dict) or SUITE_GROUPS not in element:
            continue
        value = element[SUITE_GROUPS]
        names = [value] if isinstance(value, str) else value
        if not (
            isinstance(names, list)
            and names
            and all(isinstance(n, str) and _GROUP_RE.fullmatch(n) for n in names)
        ):
            state.die(
                f"suite {definition}: stage {i}: suite_groups takes a name or a list "
                "of names, each a lower-case letter, then up to 39 lower-case letters, "
                'digits, underscores or dashes (e.g. {"suite_groups": ["incrementals"]})'
            )
        groups += [n for n in names if n not in groups]
    return groups


def declared_groups(definition: pathlib.Path) -> list[str]:
    """`groups_of` a suite file as it is now; none for one that does not read
    (selecting it fails later, where the reason is said)."""
    try:
        doc = json.loads(pathlib.Path(definition).read_text(encoding="utf-8"))
        return groups_of(doc, definition)
    except (OSError, json.JSONDecodeError, state.XpError):
        return []


def _meant_suite(root: pathlib.Path, directory: pathlib.Path, group: str) -> str | None:
    """The suite dir or file a group selector's name is, under its dir --
    ``@examples/grok``, ``examples@grok`` -- as its selector, for an error to
    offer: a dir and a group are listed together by `list-suites`, so an ``@``
    on a dir is the likely slip. None when the name is no suite there."""
    target = directory / group
    try:
        target.resolve().relative_to(root.resolve())
    except ValueError:
        return None
    if target.is_dir() and lane_files(target):
        pass
    elif not target.with_name(target.name + ".json").is_file():
        return None
    return target.relative_to(root).as_posix()


def _die_not_a_group(spec: str, meant: str) -> None:
    state.die(
        f"suite selector {spec!r}: {meant!r} is a suite, not a suite group; "
        f"select it without the '@': --suite {meant}"
    )


def _group_lanes(
    root: pathlib.Path, spec: str
) -> tuple[pathlib.Path, list[pathlib.Path]] | None:
    """``<dir>@<group>`` or ``@<group>``: the lanes under the dir (the whole
    tree without one) declaring the group, as ``(<dir>/@<group>, lanes)`` --
    a path that names the selection, so a label (``cloud-connectors@formats``)
    and a project name (``cloud_connectors_formats``) come from it as from a
    dir. None when `spec` is no group selector."""
    if "@" not in spec:
        return None
    where, group = spec.rsplit("@", 1)
    directory = root / where.strip("/") if where.strip("/") else root
    meant = _meant_suite(root, directory, group)
    if not _GROUP_RE.fullmatch(group):
        if meant:
            _die_not_a_group(spec, meant)
        state.die(
            f"suite selector {spec!r}: {group!r} is no suite group name (a lower-case "
            "letter, then lower-case letters, digits, underscores or dashes); "
            "`tdd xp list-suites` lists the groups, each with its '@'"
        )
    if not directory.is_dir():
        state.die(f"suite selector {spec!r}: no suite dir {where!r} under {root}")
    every = lane_files(directory)
    lanes = [f for f in every if group in declared_groups(f)]
    if not lanes:
        if meant:
            _die_not_a_group(spec, meant)
        known = sorted({g for f in every for g in declared_groups(f)})
        state.die(
            f"no suite under {directory} is in suite group {group!r}"
            + (f"; the groups there: {', '.join(known)}" if known else "")
        )
    return directory.resolve() / f"@{group}", lanes


def suite_dirs(root: pathlib.Path) -> list[str]:
    """What `--suite ALL` stands for: every dir directly under `root` with a
    lane at or under it, by name. `list-suites` reports it too, so a caller
    that needs one stage per dir (the smoke scripts) expands ALL as xp does."""
    return sorted(
        p.name
        for p in root.iterdir()
        if p.is_dir()
        and p.name not in NOT_SUITES
        and not is_manual(p)
        and lane_files(p)
    )


def selectable_dirs(root: pathlib.Path) -> list[dict]:
    """Every dir under `root` that a selector runs, at every level --
    ``container-connectors``, ``container-connectors/postgres`` -- with the
    number of lanes it fans out to; ``manual`` for a ``_`` dir, or one under
    it, which runs only when named. In path order, ``/``-separated on every OS."""
    rows = []
    for directory in sorted(p for p in root.rglob("*") if p.is_dir()):
        parts = directory.relative_to(root).parts
        if set(parts) & NOT_SUITES:
            continue
        lanes = lane_files(directory)
        if lanes:
            rows.append(
                {
                    "suite": "/".join(parts),
                    "lanes": len(lanes),
                    "manual": any(part.startswith("_") for part in parts),
                }
            )
    return rows


#: The checkout keeps the XP tree here, at the repo root, where it is read and
#: edited; a wheel build copies it in beside this module (force-include). One
#: name in both layouts, so nothing has to say which is which.
TREE_DIR = "xp-tool"


def builtin_root() -> pathlib.Path:
    """The XP tree this package carries: ``suites/``, ``connections/`` and
    ``scripts/``.

    A wheel install has it beside this module. An editable install copies
    nothing -- a link has no build step to hook -- so there it is still at the
    repo root, which is where the suites are meant to be read and edited anyway.
    Both layouts are normal; probe for ``suites/`` to tell them apart.
    """
    here = pathlib.Path(str(files("tabsdata_dev.tool.xp")))
    beside = here / TREE_DIR
    if (beside / "suites").is_dir():
        return beside
    # .../packages/<pkg>/src/python/main/tabsdata_dev/tool/xp -> the repo
    repo = here.parents[7] / TREE_DIR
    if (repo / "suites").is_dir():
        return repo
    raise FileNotFoundError(f"xp suites not found beside {beside} nor at {repo}")


def suites_dir(override: str | None) -> pathlib.Path:
    """The directory selectors are looked up in: --suites-dir, else built-in."""
    if not override:
        return builtin_root() / "suites"
    path = pathlib.Path(override).expanduser()
    if not path.is_dir():
        state.die(f"--suites-dir is not a directory: {path}")
    return path.resolve()


def scripts_dir(override: str | None) -> pathlib.Path:
    """The directory --post-conn's script is looked up in: --scripts-dir, else
    the built-in ``scripts/``, beside the built-in ``suites/``."""
    if not override:
        return builtin_root() / "scripts"
    path = pathlib.Path(override).expanduser()
    if not path.is_dir():
        state.die(f"--scripts-dir is not a directory: {path}")
    return path.resolve()


# The shell each kind of script runs under, by its extension. Never
# `powershell`, which is 5.1.
SCRIPT_SHELLS = {
    ".ps1": ["pwsh", "-NoLogo", "-NoProfile", "-NonInteractive", "-File"],
    ".sh": ["sh"],
}


def script_suffix() -> str:
    """The extension of the scripts the user's shell family runs: `.ps1`
    under PowerShell, `.sh` under a POSIX shell. The family, not the OS, as
    for every shell file of tdd; it defaults to the platform's own."""
    return ".ps1" if proc.shell_family() == "powershell" else ".sh"


def script(name: str, override: str | None) -> pathlib.Path:
    """The script `name` names, without its extension: `<name>.ps1` of the
    scripts dir under PowerShell, `<name>.sh` under a POSIX shell, so one
    name serves every platform. A name that leaves the dir is refused: the
    option names one of its scripts, not a program anywhere; so is one whose
    shell is not installed."""
    if pathlib.PurePath(name).suffix in SCRIPT_SHELLS:
        state.die(
            "--post-conn names a script without its extension: "
            f"{pathlib.PurePath(name).stem!r}, not {name!r}"
        )
    suffix = script_suffix()
    root = scripts_dir(override)
    found = (root / f"{name}{suffix}").resolve()
    if not found.is_file():
        have = ", ".join(
            sorted(p.stem for p in root.iterdir() if p.is_file() and p.suffix == suffix)
        )
        state.die(
            f"--post-conn: no script {name!r} ({name}{suffix}) in {root} "
            f"(it has: {have or 'none'})"
        )
    if not found.is_relative_to(root.resolve()):
        state.die(f"--post-conn {name} is not a script of {root}")
    shell = SCRIPT_SHELLS[suffix][0]
    if shutil.which(shell) is None:
        state.die(f"--post-conn script {found.name} needs {shell}, not on PATH")
    return found


def script_argv(path: pathlib.Path) -> list[str]:
    """The command that runs a script `script` found: its shell, resolved on
    PATH (an `.exe` on Windows), then the file; no executable bit needed."""
    shell, *flags = SCRIPT_SHELLS[path.suffix]
    return [shutil.which(shell) or shell, *flags, str(path)]


def resolve(
    spec: str, suites_root: pathlib.Path | None = None
) -> tuple[pathlib.Path, list[pathlib.Path] | None]:
    """``(path, lanes)``: a definition file and ``None``, or a suite dir and its
    lane files. `spec` is looked up under `suites_root` (built-in by default) --
    ``container-connectors/db2``, ``container-connectors/db2.json`` or
    ``container-connectors`` -- and, when
    nothing there matches, taken as a path of its own."""
    root = suites_root if suites_root is not None else builtin_root() / "suites"
    sel = spec.strip().strip("/")
    grouped = _group_lanes(root, sel)
    if grouped is not None:
        return grouped
    candidates = [root / sel, root / f"{sel}.json"]
    own = pathlib.Path(spec).expanduser()
    candidates += (
        [own, own.with_name(own.name + ".json")] if own.suffix != ".json" else [own]
    )
    for path in candidates:
        if path.is_dir():
            path = path.resolve()
            lanes = lane_files(path)
            if not lanes:
                state.die(f"no suite definitions (*.json) under {path}")
            return path, lanes
        if path.suffix == ".json" and path.is_file():
            return path.resolve(), None
    state.die(
        f"suite {spec!r} not found under {root} (as <type>/<name>, "
        f"<type>/<name>.json or <type>) nor as a path" + _did_you_mean(root, spec)
    )


def _did_you_mean(root: pathlib.Path, spec: str) -> str:
    """The suites a mistyped selector was probably reaching for.

    A selector is `<type>/<name>` and the name alone is what a reader remembers
    -- `--suite s3` for `cloud-connectors/s3`, which is exactly the shape that
    stopped working when the connectors were split in two. Naming the candidate
    turns a second round trip into a correction, and it is offered rather than
    accepted: a bare name is unique today and need not stay so, so resolving it
    silently would one day pick a suite nobody asked for.
    """
    try:
        every = [row["suite"] for row in list_suites(root)]
    except OSError:
        return "; `list-suites` shows what is there"
    wanted = spec.strip("/").lower()
    leaf = [s for s in every if pathlib.PurePath(s).name.lower() == wanted]
    near = leaf or [s for s in every if wanted and wanted in s.lower()]
    if not near:
        return "; `list-suites` shows what is there"
    if len(near) == 1:
        return f"; did you mean {near[0]}?"
    shown = ", ".join(near[:6]) + (" ..." if len(near) > 6 else "")
    return f"; did you mean one of {shown}?"
    raise AssertionError  # unreachable


def export(dest: pathlib.Path, force: bool) -> dict:
    """Copy the built-in ``suites/`` and ``connections/`` under `dest`."""
    root = builtin_root()
    dest = dest.expanduser().resolve()
    out: dict = {"dir": str(dest)}
    for name in ("suites", "connections"):
        target = dest / name
        if target.exists() and not force:
            state.die(f"{target} exists; --force overwrites it")
        shutil.copytree(
            root / name,
            target,
            dirs_exist_ok=force,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        out[name] = sum(1 for p in target.rglob("*") if p.is_file())
    return out


def _rel_parts(path: pathlib.Path) -> tuple[str, ...]:
    """`path` under its suites dir, as parts: the dir between the XP root (the
    ancestor holding ``connections/``) and `path` is the suites dir, whatever
    its name (``suites``, ``suites.old``, an export's). A path under no XP root
    keeps the last two parts, all a label had before suites nested."""
    path = pathlib.Path(path)
    stem = path.with_suffix("") if path.suffix == ".json" else path
    base = base_dir(path.parent)
    try:
        parts = stem.relative_to(base).parts[1:]
    except ValueError:
        parts = ()
    return parts or (
        (stem.name,) if path.is_dir() or path.suffix != ".json" else stem.parts[-2:]
    )


def label(path: pathlib.Path) -> str:
    """What names the suite on every progress line: its path under the suites
    dir, ``<type>/<name>`` for a top-level file and ``api/tableframe/window``
    for a nested one, a dir's the same way."""
    return "/".join(_rel_parts(path)).replace("/@", "@")


def token(path: pathlib.Path) -> str:
    """The short label for oneshot/bench names: the label ``_``-joined
    (a trailing ``suite`` file name is dropped: ``medallion/suite`` ->
    ``medallion``)."""
    parts = _rel_parts(path)
    if pathlib.Path(path).suffix == ".json" and len(parts) > 1 and parts[-1] == "suite":
        parts = parts[:-1]
    return _ident("_".join(p.lstrip("@") for p in parts))


def ident(text: str) -> str:
    """`text` as an identifier token: letters, digits and underscores."""
    return _ident(text)


def _ident(text: str) -> str:
    import re

    return re.sub(r"[^A-Za-z0-9_]+", "_", text).strip("_") or "suite"


def base_dir(source_dir: pathlib.Path) -> pathlib.Path:
    """The XP root ``connection-file:`` refs resolve against: the nearest
    ancestor (the suite dir included) holding ``connections/``, else the
    built-in root -- so a --suites-dir with definitions only still finds the
    shipped templates."""
    for ancestor in (source_dir, *source_dir.parents):
        if (ancestor / "connections").is_dir():
            return ancestor
    return builtin_root()


def find_up(source_dir: pathlib.Path, rel: str) -> pathlib.Path | None:
    """The dir `rel` names, looked for from the suite's dir up to its XP root:
    the first ancestor holding it, as ``connections/`` is found. Bounded by the
    XP root, so a suite tree never reaches into what happens to sit above it."""
    top = base_dir(source_dir)
    for ancestor in (source_dir, *source_dir.parents):
        if (ancestor / rel).is_dir():
            return (ancestor / rel).resolve()
        if ancestor == top:
            break
    return None


def list_suites(root: pathlib.Path) -> list[dict]:
    """Every definition under `root`, recursively, with its section counts."""
    rows = []
    for path in sorted(root.rglob("*.json")):
        parts = path.relative_to(root).parts
        if set(parts) & NOT_SUITES or not is_suite_def(path):
            continue
        doc = json.loads(path.read_text(encoding="utf-8"))
        rows.append(
            {
                "suite": str(path.relative_to(root).with_suffix("")),
                "path": str(path),
                "old_form": isinstance(doc, dict),
                "groups": declared_groups(path),
                **{
                    k: _count(doc, k)
                    for k in ("domains", "collections", "functions", "triggers")
                },
            }
        )
    return rows


def _count(doc, kind: str) -> int:
    """Entries of `kind` in a suite, across its stages (0 for the older single
    object, which list-suites marks)."""
    if not isinstance(doc, list):
        return 0
    stages = [e for e in doc if isinstance(e, dict)]
    if kind == "domains":
        # Domains, not calls: a domain-manifest's entries, and a domains
        # stage's creates.
        manifests = [e.get("domain-manifest") for e in stages]
        calls = [
            c
            for e in stages
            if isinstance(e.get("domains"), list)
            for c in e["domains"]
        ]
        return sum(
            len(m.get("domains") or []) for m in manifests if isinstance(m, dict)
        ) + sum(
            1 for c in calls if isinstance(c, dict) and c.get("command") == "create"
        )
    return sum(len(e.get(kind) or []) for e in stages if isinstance(e.get(kind), list))
