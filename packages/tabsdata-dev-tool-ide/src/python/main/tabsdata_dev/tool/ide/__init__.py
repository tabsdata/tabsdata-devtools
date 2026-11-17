#
# Copyright 2026 Tabsdata Inc.
#

"""``tdd ide`` -- configure a JetBrains IDE project from the checkout it sits in.

    tdd ide config-python --rustrover|--pycharm [--ide-config-dir DIR] [--yes]

Run from a project directory (tabsdata-os, -ee, ...). Every package under
``connectors/python/`` gets its source roots in the project's module file
(``.idea/<module>.iml``): ``src/main/python`` a source root, ``src/main/resources``
a resource root, and the same under every other ``src/<kind>/`` (``utest``,
``itest``) as test roots; each package's ``target/`` is excluded. The venv active
in the shell becomes the module's interpreter, registered in the IDE's
interpreter table when the IDE does not know it yet.

The successor of tabsdata-ee's ``tdidea`` (``idea.py``), which wrote the
``<content>`` section from ``src/main`` and ``src/utest`` only, marked resources
as sources, replaced every root the project had, and left the interpreter alone.
"""

from __future__ import annotations

import argparse
import contextlib
import dataclasses
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

from tabsdata_dev.common.core import cli, managedvenv, render, resources
from tabsdata_dev.common.core.errors import ToolError

NAME = "ide"
PACKAGE = "tabsdata_dev.tool.ide"
SYS_PATH_SCRIPT = "sys_path.py"
DESCRIPTION = (
    "configure a JetBrains IDE project: the python packages' source roots and the "
    "active venv as its interpreter"
)
CONFIG_PYTHON = "config-python"

#: Where the packages live, relative to the project directory.
PACKAGES = ("connectors", "python")
#: The `src/<kind>/` holding the shipped code; every other kind is a test kind.
MAIN = "main"
#: The `src/<kind>/<leaf>/` directories that are roots: (leaf, is a resource).
LEAVES = (("python", False), ("resources", True))
EXCLUDED = "target"

MODULE_DIR = "file://$MODULE_DIR$"
PROJECT_DIR_MACRO = "$PROJECT_DIR$"
USER_HOME_MACRO = "$USER_HOME$"
SDK_TYPE = "Python SDK"
NEW_ROOTS = "NewModuleRootManager"
JDK_TABLE = "ProjectJdkTable"
INTERPRETER_LIBRARY = " interpreter library"
LIBRARY_TABLE = "libraryTable"
TYPESHED = "python-ce/helpers/typeshed/stdlib"
XML_DECLARATION = '<?xml version="1.0" encoding="UTF-8"?>\n'


@dataclasses.dataclass(frozen=True)
class Ide:
    """What differs between the IDEs: whose configuration holds the
    interpreter table, and where the module says which interpreter it runs.

    RustRover is not a Python IDE: Python reaches a module through the Python
    facet, so the facet names the interpreter (and the module's jdk entry
    follows it). PyCharm takes it from the module's jdk entry and, for the
    project, from misc.xml's ProjectRootManager.
    """

    key: str
    title: str
    products: tuple[str, ...]
    facet: bool
    #: The typeshed stubs the IDE ships, as its own interpreters list them.
    typeshed: str


IDES = {
    # Python is a plugin RustRover installs into its configuration directory.
    "rustrover": Ide(
        "rustrover",
        "RustRover",
        ("RustRover",),
        facet=True,
        typeshed=f"file://$APPLICATION_PLUGINS_DIR$/{TYPESHED}",
    ),
    # PyCharmCE until 2025.1, one PyCharm since.
    # Python is bundled with PyCharm, so it sits in the installation.
    "pycharm": Ide(
        "pycharm",
        "PyCharm",
        ("PyCharm", "PyCharmCE"),
        facet=False,
        typeshed=f"file://$APPLICATION_HOME_DIR$/plugins/{TYPESHED}",
    ),
}


# ------------------------------------------------------------------- the roots
@dataclasses.dataclass(frozen=True)
class Root:
    """A source root, its path relative to the project directory (posix)."""

    path: str
    test: bool
    resource: bool

    def element(self) -> ET.Element:
        url = f"{MODULE_DIR}/{self.path}"
        if self.resource:
            kind = "java-test-resource" if self.test else "java-resource"
            return ET.Element("sourceFolder", {"url": url, "type": kind})
        return ET.Element(
            "sourceFolder", {"url": url, "isTestSource": str(self.test).lower()}
        )


def _children(path: pathlib.Path) -> list[pathlib.Path]:
    # sorted: listing order differs per platform and filesystem
    return sorted((p for p in path.iterdir() if p.is_dir()), key=lambda p: p.name)


def scan(project: pathlib.Path) -> tuple[list[Root], list[str]]:
    """The packages' source roots and their excluded `target/` directories.

    A package is a directory under ``connectors/python/`` with a ``src/``.
    `scripts/` and the like are not roots: only `python/` and `resources/`.
    """
    base = project.joinpath(*PACKAGES)
    if not base.is_dir():
        raise ToolError(
            f"no {'/'.join(PACKAGES)} in {project}: run it from the project's directory"
        )
    roots: list[Root] = []
    excluded: list[str] = []
    for package in _children(base):
        src = package / "src"
        if not src.is_dir():
            continue
        for kind in _children(src):
            for leaf, resource in LEAVES:
                if (kind / leaf).is_dir():
                    roots.append(
                        Root(
                            (kind / leaf).relative_to(project).as_posix(),
                            test=kind.name != MAIN,
                            resource=resource,
                        )
                    )
        if (package / EXCLUDED).is_dir():
            excluded.append((package / EXCLUDED).relative_to(project).as_posix())
    if not roots:
        raise ToolError(f"no package under {base} has a src/<kind>/python|resources")
    return roots, excluded


# ------------------------------------------------------------------ the files
def _read_xml(path: pathlib.Path) -> ET.Element:
    try:
        # utf-8-sig: a file a Windows tool touched may carry a BOM
        return ET.fromstring(path.read_text(encoding="utf-8-sig"))
    except (OSError, ET.ParseError) as error:
        raise ToolError(f"cannot read {path}: {error}") from error


def _xml_text(root: ET.Element) -> str:
    ET.indent(root, space="  ")
    return XML_DECLARATION + ET.tostring(root, encoding="unicode") + "\n"


def write_text(path: pathlib.Path, text: str) -> None:
    """Whole, atomically: a temporary file beside it and one `os.replace`, so
    an interrupted write never leaves the IDE half a file. Bytes, so the line
    endings are the `\\n` the IDE writes on every platform."""
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            "wb", dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False
        ) as handle:
            temporary = pathlib.Path(handle.name)
            handle.write(text.encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except OSError as error:
        if temporary is not None:
            with contextlib.suppress(OSError):
                temporary.unlink()
        raise ToolError(f"cannot write {path}: {error}") from error


def module_file(project: pathlib.Path) -> pathlib.Path:
    """The project's module file, as `.idea/modules.xml` names it -- not always
    `<dir>.iml`: a checkout renamed after the project was made keeps the old
    name (tabsdata-dt's is tabsdata-devtools.iml)."""
    idea = project / ".idea"
    modules = idea / "modules.xml"
    if not modules.is_file():
        raise ToolError(
            f"no {modules}: open {project} in the IDE once, so it makes the project"
        )
    found = []
    for module in _read_xml(modules).iter("module"):
        filepath = module.get("filepath", "")
        if filepath:
            found.append(
                pathlib.Path(filepath.replace(PROJECT_DIR_MACRO, str(project)))
            )
    if len(found) > 1:
        named = [p for p in found if p.stem == project.name]
        found = named or found
    if len(found) != 1:
        raise ToolError(
            f"{modules} names {len(found)} modules, expected one: "
            + ", ".join(str(p) for p in found)
        )
    if not found[0].is_file():
        raise ToolError(f"{modules} names {found[0]}, which does not exist")
    return found[0]


# ------------------------------------------------------------------ the module
def _managed(url: str) -> bool:
    """Whether a root is ours to rewrite: anything under the packages directory.
    Every other root the project has (client/libraries/..., target) stays."""
    return url.startswith(f"{MODULE_DIR}/{'/'.join(PACKAGES)}/")


def _component(parent: ET.Element, name: str, first: bool = False) -> ET.Element:
    found = parent.find(f"component[@name='{name}']")
    if found is None:
        found = ET.Element("component", {"name": name})
        if first:
            parent.insert(0, found)
        else:
            parent.append(found)
    return found


def set_roots(module: ET.Element, roots: list[Root], excluded: list[str]) -> None:
    """Replace the packages' roots in the module's project-wide `<content>`,
    keeping every other root, sources first then exclusions, each by URL, the
    way the IDE writes them."""
    manager = _component(module, NEW_ROOTS)
    content = manager.find(f"content[@url='{MODULE_DIR}']")
    if content is None:
        content = ET.Element("content", {"url": MODULE_DIR})
        manager.insert(0, content)
    sources = [root.element() for root in roots]
    excludes = [
        ET.Element("excludeFolder", {"url": f"{MODULE_DIR}/{path}"})
        for path in excluded
    ]
    others = []
    for child in list(content):
        content.remove(child)
        if child.tag in ("sourceFolder", "excludeFolder"):
            if not _managed(child.get("url", "")):
                (sources if child.tag == "sourceFolder" else excludes).append(child)
        else:
            others.append(child)
    by_url = lambda e: e.get("url", "")
    content.extend(sorted(sources, key=by_url) + sorted(excludes, key=by_url) + others)


def set_interpreter(module: ET.Element, sdk: str, ide: Ide) -> None:
    """The module runs `sdk`: its jdk entry, and for RustRover the Python facet.

    The jdk entry replaces an inherited or other one in place. A facet's
    `<sdk> interpreter library` is the IDE's own application library for the
    facet's interpreter (`library_element`): one naming another interpreter is
    dropped, and RustRover's module gets this one's.
    """
    manager = _component(module, NEW_ROOTS)
    entry = ET.Element(
        "orderEntry", {"type": "jdk", "jdkName": sdk, "jdkType": SDK_TYPE}
    )
    entries = list(manager.iter("orderEntry"))
    current = [e for e in entries if e.get("type") in ("jdk", "inheritedJdk")]
    children = list(manager)
    if current:
        at = children.index(current[0])
        for stale in current:
            manager.remove(stale)
        manager.insert(at, entry)
    elif entries:
        manager.insert(children.index(entries[0]), entry)
    else:
        manager.append(entry)
    for library in list(manager.iter("orderEntry")):
        name = library.get("name", "")
        if (
            library.get("type") == "library"
            and library.get("level") == "application"
            and name.endswith(INTERPRETER_LIBRARY)
            and name != f"{sdk}{INTERPRETER_LIBRARY}"
        ):
            manager.remove(library)
    if ide.facet:
        library = f"{sdk}{INTERPRETER_LIBRARY}"
        if manager.find(f"orderEntry[@type='library'][@name='{library}']") is None:
            ET.SubElement(
                manager,
                "orderEntry",
                {"type": "library", "name": library, "level": "application"},
            )
        facets = _component(module, "FacetManager", first=True)
        facet = facets.find("facet[@type='Python']")
        if facet is None:
            facet = ET.SubElement(
                facets, "facet", {"type": "Python", "name": "Python facet"}
            )
        configuration = facet.find("configuration")
        if configuration is None:
            configuration = ET.SubElement(facet, "configuration")
        configuration.set("sdkName", sdk)


def set_project_interpreter(misc: pathlib.Path, sdk: str) -> None:
    """PyCharm's project interpreter: misc.xml's ProjectRootManager."""
    root = (
        _read_xml(misc) if misc.is_file() else ET.Element("project", {"version": "4"})
    )
    manager = _component(root, "ProjectRootManager")
    manager.set("version", "2")
    manager.set("project-jdk-name", sdk)
    manager.set("project-jdk-type", SDK_TYPE)
    write_text(misc, _xml_text(root))


# -------------------------------------------------------------- the interpreter
def jetbrains_root() -> pathlib.Path:
    """Where JetBrains IDEs keep their per-version configuration directories."""
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        base = (
            pathlib.Path(appdata)
            if appdata
            else pathlib.Path.home() / "AppData" / "Roaming"
        )
    elif sys.platform == "darwin":
        base = pathlib.Path.home() / "Library" / "Application Support"
    else:
        xdg = os.environ.get("XDG_CONFIG_HOME")
        base = pathlib.Path(xdg) if xdg else pathlib.Path.home() / ".config"
    return base / "JetBrains"


CONFIG_NAME = re.compile(r"^(?P<product>[A-Za-z]+)(?P<version>\d+(?:\.\d+)*)$")


def config_dir(ide: Ide, given: str | None) -> pathlib.Path:
    """The IDE's configuration directory: the one given, or the newest version
    of the IDE that has run on this machine (`RustRover2026.3`)."""
    if given:
        path = pathlib.Path(given).expanduser()
        if not path.is_dir():
            raise ToolError(f"--ide-config-dir {path} is not a directory")
        return path
    root = jetbrains_root()
    found = []
    if root.is_dir():
        for path in root.iterdir():
            match = CONFIG_NAME.match(path.name)
            if match and match["product"] in ide.products and path.is_dir():
                version = tuple(int(n) for n in match["version"].split("."))
                found.append((version, path))
    if not found:
        raise ToolError(
            f"no {ide.title} configuration under {root}: run {ide.title} once, or "
            "name it with --ide-config-dir"
        )
    return max(found)[1]


def jdk_table(config: pathlib.Path) -> pathlib.Path:
    return config / "options" / "jdk.table.xml"


def interpreter(venv: managedvenv.Venv) -> pathlib.Path:
    """The venv's python: `bin/python`, `Scripts\\python.exe`, or a Windows
    conda env's `python.exe` at its root."""
    found = managedvenv.program(venv.path, "python")
    if found is None and (venv.path / "python.exe").is_file():
        found = venv.path / "python.exe"
    if found is None:
        raise ToolError(f"no python in the active {venv.describe()}")
    return found


def _key(path: pathlib.Path) -> str:
    """What makes two interpreter paths the same: the directory resolved, the
    file not -- a venv's python is a link to its base interpreter, and every
    venv of that base would otherwise be one interpreter."""
    return os.path.normcase(str(path.parent.resolve() / path.name))


def _expand(home_path: str) -> pathlib.Path:
    return pathlib.Path(
        home_path.replace(USER_HOME_MACRO, pathlib.Path.home().as_posix())
    )


@dataclasses.dataclass(frozen=True)
class Known:
    """An interpreter the IDE has: its python's key, whether its class path is
    empty, and the attributes of its `<additional>` (the IDE's SDK_UUID)."""

    key: str
    empty: bool
    additional: dict[str, str]


def python_sdks(table: pathlib.Path) -> dict[str, Known]:
    """The Python interpreters the IDE knows, by name."""
    if not table.is_file():
        return {}
    found = {}
    for jdk in _read_xml(table).iter("jdk"):
        name, kind, home = (jdk.find(tag) for tag in ("name", "type", "homePath"))
        if name is None or kind is None or home is None:
            continue
        if kind.get("value") == SDK_TYPE and name.get("value"):
            additional = jdk.find("additional")
            found[name.get("value")] = Known(
                _key(_expand(home.get("value", ""))),
                empty=not jdk.findall("roots/classPath//root[@url]"),
                additional=dict(additional.attrib) if additional is not None else {},
            )
    return found


def python_version(venv: pathlib.Path) -> str | None:
    """The venv's Python version, from its pyvenv.cfg (a conda env has none)."""
    try:
        text = (venv / "pyvenv.cfg").read_text(encoding="utf-8-sig")
    except OSError:
        return None
    for key in ("version_info", "version"):
        match = re.search(rf"^\s*{key}\s*=\s*(\d+\.\d+[^\s]*)", text, re.MULTILINE)
        if match:
            return match[1]
    return None


@dataclasses.dataclass(frozen=True)
class Sdk:
    """The interpreter the module gets. `new`: not in the IDE's table yet;
    `repair`: in it with an empty class path -- one this tool wrote before it
    wrote paths, which the IDE never fills (RustRover marks it UnknownFlavor and
    every import, the standard library's included, stays unresolved)."""

    name: str
    new: bool
    repair: bool = False
    additional: dict[str, str] = dataclasses.field(default_factory=dict)

    @property
    def write(self) -> bool:
        return self.new or self.repair


def choose_sdk(
    venv: managedvenv.Venv, python: pathlib.Path, known: dict[str, Known]
) -> Sdk:
    """The interpreter the IDE already has for this python, else a new name in
    the IDE's own style, `Python 3.12 (<venv>)`, numbered when taken."""
    key = _key(python)
    for name, found in sorted(known.items()):
        if found.key == key:
            return Sdk(name, new=False, repair=found.empty, additional=found.additional)
    version = python_version(venv.path)
    short = ".".join(version.split(".")[:2]) if version else ""
    label = venv.name or venv.path.name
    base = f"Python {short} ({label})" if short else f"Python ({label})"
    name, n = base, 1
    while name in known:
        n += 1
        name = f"{base} ({n})"
    return Sdk(name, new=True)


def _macro(path: pathlib.Path) -> str:
    """A path as the IDE writes it: forward slashes, `$USER_HOME$` for the
    home directory."""
    text = path.absolute().as_posix()
    home = pathlib.Path.home().as_posix().rstrip("/")
    if text.startswith(home + "/"):
        return USER_HOME_MACRO + text[len(home) :]
    return text


def venv_paths(python: pathlib.Path) -> list[pathlib.Path]:
    """The directories on the venv's sys.path, asked of its own python.

    Not through `proc.run`: the binary is the user's venv's python, found by
    path, not a program on PATH that `bin-reqs.txt` could declare. `-I` keeps
    the user's PYTHON* variables and the cwd out of the answer; the script's
    own directory is dropped by hand for a python before 3.11, where `-I` does
    not imply `-P`. Zip entries are not directories and go too.
    """
    script = resources.path(PACKAGE, SYS_PATH_SCRIPT)
    try:
        done = subprocess.run(
            [str(python), "-I", str(script)],
            check=False,
            capture_output=True,
            encoding="utf-8",
        )
    except OSError as error:
        raise ToolError(f"cannot run {python}: {error}") from error
    if done.returncode != 0:
        raise ToolError(
            f"{python} could not say what its sys.path is", done.stderr or done.stdout
        )
    try:
        entries = json.loads(done.stdout)
    except ValueError as error:
        raise ToolError(f"{python} printed no sys.path", done.stdout) from error
    found: list[pathlib.Path] = []
    own = _key(script)
    for entry in entries:
        path = pathlib.Path(entry) if entry else None
        if path is None or not path.is_dir() or path in found:
            continue
        if _key(path / script.name) == own:
            continue
        found.append(path)
    return found


def class_path(ide: Ide, paths: list[pathlib.Path]) -> list[str]:
    """The interpreter's class path as the IDE writes it: the venv's sys.path,
    then the typeshed stubs the IDE ships, which give the builtins and the
    C modules their types."""
    return [f"file://{_macro(p)}" for p in paths] + [ide.typeshed]


def _flavor(venv: managedvenv.Venv) -> str | None:
    """The IDE's name for the kind of interpreter. Unset, RustRover takes a
    venv outside the places it searches (`~/.uv/envs`) for UnknownFlavor."""
    if (venv.path / "pyvenv.cfg").is_file():
        return "VirtualEnvSdkFlavor"
    return None


def jdk_element(
    sdk: Sdk,
    python: pathlib.Path,
    venv: managedvenv.Venv,
    urls: list[str],
) -> ET.Element:
    """A Python interpreter entry, its class path written out: an entry left
    with empty roots is never scanned. A repaired entry keeps the attributes of
    its `<additional>`, the IDE's SDK_UUID among them."""
    jdk = ET.Element("jdk", {"version": "2"})
    ET.SubElement(jdk, "name", {"value": sdk.name})
    ET.SubElement(jdk, "type", {"value": SDK_TYPE})
    version = python_version(venv.path)
    if version:
        ET.SubElement(jdk, "version", {"value": f"Python {version}"})
    ET.SubElement(jdk, "homePath", {"value": _macro(python)})
    roots = ET.SubElement(jdk, "roots")
    composite = ET.SubElement(ET.SubElement(roots, "classPath"), "root")
    composite.set("type", "composite")
    for url in urls:
        ET.SubElement(composite, "root", {"url": url, "type": "simple"})
    sources = ET.SubElement(ET.SubElement(roots, "sourcePath"), "root")
    sources.set("type", "composite")
    additional = ET.SubElement(jdk, "additional", sdk.additional)
    flavor = _flavor(venv)
    if flavor:
        ET.SubElement(additional, "setting", {"name": "FLAVOR_ID", "value": flavor})
        ET.SubElement(additional, "setting", {"name": "FLAVOR_DATA", "value": "{}"})
    return jdk


def library_element(sdk: str, urls: list[str]) -> ET.Element:
    """The facet's `<sdk> interpreter library`, what RustRover resolves a
    facet module's imports against. It makes one empty and fills it from the
    interpreter's paths only when it scans them, which a written entry never
    gets: so it is written with the same paths."""
    library = ET.Element("library", {"name": f"{sdk}{INTERPRETER_LIBRARY}"})
    for part in ("CLASSES", "JAVADOC", "SOURCES"):
        element = ET.SubElement(library, part)
        if part != "JAVADOC":
            for url in urls:
                ET.SubElement(element, "root", {"url": url})
    return library


def libraries(config: pathlib.Path) -> pathlib.Path:
    return config / "options" / "applicationLibraries.xml"


def library_empty(table: pathlib.Path, sdk: str) -> bool:
    """Whether the facet library of `sdk` is missing or has no class path."""
    if not table.is_file():
        return True
    for library in _read_xml(table).iter("library"):
        if library.get("name") == f"{sdk}{INTERPRETER_LIBRARY}":
            return not library.findall("CLASSES/root")
    return True


def _entry_name(element: ET.Element) -> str | None:
    """What names a jdk (its `<name value>`) or a library (its `name`)."""
    if element.tag == "jdk":
        name = element.find("name")
        return name.get("value") if name is not None else None
    return element.get("name")


def upsert(path: pathlib.Path, component: str, element: ET.Element) -> None:
    """Put `element` into the IDE's application file `path`, replacing the
    entry of the same name or adding it before the component's closing tag.

    As text, not a parse-and-rewrite: the file is the user's across every
    project (every interpreter, every library), and rewriting it would
    reformat all of it to change one entry.
    """
    if not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        application = ET.Element("application")
        ET.SubElement(application, "component", {"name": component}).append(element)
        write_text(path, _xml_text(application))
        return
    name = _entry_name(element)
    ET.indent(element, space="  ", level=2)
    block = "    " + ET.tostring(element, encoding="unicode") + "\n"
    text = path.read_text(encoding="utf-8-sig")
    tag = element.tag
    entries = re.compile(
        rf"^[ \t]*<{tag}\b(?:[^>]*/>|.*?</{tag}>)[ \t]*\r?\n?", re.DOTALL | re.MULTILINE
    )
    for match in entries.finditer(text):
        try:
            old = ET.fromstring(match.group().strip())
        except ET.ParseError:
            continue
        if _entry_name(old) == name:
            write_text(path, text[: match.start()] + block + text[match.end() :])
            return
    opening = re.search(rf'<component\s+name="{component}"\s*>', text)
    if opening is not None:
        close = text.find("</component>", opening.end())
        if close < 0:
            raise ToolError(f"cannot read {path}: {component} is not closed")
        line = text.rfind("\n", 0, close) + 1
        if text[line:close].strip():  # the closing tag shares its line
            line = close
        text = text[:line] + block + text[line:]
    else:
        empty = re.compile(rf'<component\s+name="{component}"\s*/>')
        if empty.search(text) is None:
            raise ToolError(f"cannot read {path}: it has no {component}")
        text = empty.sub(
            lambda m: f'<component name="{component}">\n{block}  </component>',
            text,
            count=1,
        )
    write_text(path, text)


# ------------------------------------------------------------------- the body
def _prompt(
    ide: Ide, project: pathlib.Path, sdk: Sdk, config: pathlib.Path, app: bool
) -> str:
    if app:
        what = (
            f"the interpreter {sdk.name} is new to it"
            if sdk.new
            else f"the interpreter {sdk.name} gets its paths"
        )
        return (
            f"Quit {ide.title} (at least close the project {project} in it): {what}, "
            f"in {config / 'options'}, which {ide.title} reads only when it starts. "
            "Proceed?"
        )
    return (
        f"Close the project {project} in {ide.title}: it writes the module file "
        "back when it closes the project. Proceed?"
    )


def _plan(ide: Ide, venv, python, config) -> tuple[Sdk, bool]:
    """The interpreter, and whether the IDE's own files must be written: an
    interpreter new or without paths, or RustRover's facet library empty."""
    sdk = choose_sdk(venv, python, python_sdks(jdk_table(config)))
    library = ide.facet and (sdk.write or library_empty(libraries(config), sdk.name))
    return sdk, library


def config_python(args: argparse.Namespace, out: render.Renderer) -> int:
    ide = IDES["rustrover" if args.rustrover else "pycharm"]
    project = pathlib.Path.cwd()
    venv = managedvenv.select(required=True)
    python = interpreter(venv)
    urls = class_path(ide, venv_paths(python))
    roots, excluded = scan(project)
    iml = module_file(project)
    config = config_dir(ide, args.ide_config_dir)
    sdk, library = _plan(ide, venv, python, config)
    out.info(f"project {project}, module {iml.name}")
    out.info(
        f"{len(roots)} roots in {'/'.join(PACKAGES)}; interpreter {python} ({venv.why})"
    )
    out.debug(f"{ide.title} configuration: {config}")
    out.debug("interpreter paths: " + " ".join(urls))

    cli.confirm(
        out,
        _prompt(ide, project, sdk, config, sdk.write or library),
        assume_yes=args.yes,
    )

    # Read again: closing the project or quitting the IDE rewrote these files.
    sdk, library = _plan(ide, venv, python, config)
    if sdk.write:
        upsert(jdk_table(config), JDK_TABLE, jdk_element(sdk, python, venv, urls))
        verb = "registered" if sdk.new else "wrote the paths of"
        out.info(f"{verb} the interpreter {sdk.name} ({len(urls)} paths)")
    else:
        out.debug(f"{ide.title} already knows {python} as {sdk.name}")
    if library:
        upsert(libraries(config), LIBRARY_TABLE, library_element(sdk.name, urls))
        out.info(f"wrote the library {sdk.name}{INTERPRETER_LIBRARY}")
    module = _read_xml(iml)
    set_roots(module, roots, excluded)
    set_interpreter(module, sdk.name, ide)
    write_text(iml, _xml_text(module))
    out.debug(f"wrote {iml}")
    if not ide.facet:
        misc = iml.parent / "misc.xml"
        set_project_interpreter(misc, sdk.name)
        out.debug(f"wrote {misc}")
    return out.ok(
        f"{iml.name}: {len(roots)} roots of {'/'.join(PACKAGES)}, interpreter "
        f"{sdk.name}"
        + (" (new)" if sdk.new else " (paths written)" if sdk.repair else ""),
        ide=ide.key,
        module=str(iml),
        roots=[r.path for r in roots],
        excluded=excluded,
        interpreter=sdk.name,
        python=str(python),
        registered=sdk.new,
        repaired=sdk.repair,
        library=library,
    )


def body(args: argparse.Namespace, out: render.Renderer) -> int:
    if args.action != CONFIG_PYTHON:
        raise ToolError(f"a subcommand is required: {CONFIG_PYTHON} (see --help)")
    return config_python(args, out)


def _common(sub: argparse.ArgumentParser) -> None:
    """The options every command has, repeated on the subcommand: argparse
    takes a top-level option only before the subcommand word. SUPPRESS so an
    unused copy here does not overwrite what was given before the word."""
    sub.add_argument(
        "--format",
        choices=("json", "view"),
        default=argparse.SUPPRESS,
        help="json is JSON Lines, one event per line (default: view)",
    )
    sub.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        default=argparse.SUPPRESS,
        help="show debug events too",
    )


def configure(p: argparse.ArgumentParser) -> None:
    p.epilog = f"example: tdd {NAME} {CONFIG_PYTHON} --rustrover"
    sub = p.add_subparsers(dest="action", metavar="SUBCOMMAND")
    python = sub.add_parser(
        CONFIG_PYTHON,
        help="the python packages' roots and the active venv, in the project here",
        description=(
            "Configure the project in the current directory for its Python packages: "
            "every package under connectors/python/ gets src/main/python as a source "
            "root and src/main/resources as a resource root, the same under every "
            "other src/<kind>/ (utest, itest) as test roots, and its target/ "
            "excluded. Other roots the project has are kept. The venv active in the "
            "shell becomes the module's interpreter, registered in the IDE's "
            "configuration when the IDE does not know it yet. It asks first: the IDE "
            "must not have the project open (nor be running, when the interpreter is "
            "new), or it overwrites what this writes."
        ),
    )
    which = python.add_mutually_exclusive_group(required=True)
    which.add_argument(
        "--rustrover", action="store_true", help="the project is a RustRover one"
    )
    which.add_argument(
        "--pycharm", action="store_true", help="the project is a PyCharm one"
    )
    python.add_argument(
        "--ide-config-dir",
        metavar="DIR",
        help=(
            "the IDE's configuration directory (default: the newest version's, "
            "e.g. RustRover2026.3 under the JetBrains configuration directory)"
        ),
    )
    python.add_argument(
        "--yes", "-y", action="store_true", help="do not ask; the project is closed"
    )
    _common(python)


def main() -> int:
    return cli.run(NAME, DESCRIPTION, body, configure=configure)
