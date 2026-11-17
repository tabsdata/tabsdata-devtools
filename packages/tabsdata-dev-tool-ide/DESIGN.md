<!--
Copyright 2026 Tabsdata Inc.
-->

# ide

`tdd ide config-python --rustrover|--pycharm [--ide-config-dir DIR] [--yes]`: run in a project
directory (tabsdata-os, -ee, ...), it gives every package under `connectors/python/` its roots in
the project's module file and makes the venv active in the shell the module's interpreter. It
replaces tabsdata-ee's `tdidea` (`idea.py`), which knew only `src/main` and `src/utest`, marked
resources as sources, replaced every root the project had, and left the interpreter alone.

## Shape

- Toolset `launchers`: standard library only (`xml.etree`). Depends on `deps-launchers`,
  `common-core`. Entry point `ide = ...:main`. No `bin-reqs`. State: `<tdd_dir>/ide.toml`, the
  `config` action's.
- Writes the project's `.idea/<module>.iml` (and `misc.xml` for PyCharm) and, when the
  interpreter is new to the IDE or has no paths, its `options/jdk.table.xml` (and, for RustRover,
  `options/applicationLibraries.xml`). Runs the venv's python once, on
  `resources/sys_path.py`, for its `sys.path`.

## How it works

- A package is a directory under `connectors/python/` with a `src/`. `src/main/python` is a
  source root, `src/main/resources` a resource root (`java-resource`); under any other
  `src/<kind>/` (`utest`, `itest`) the same are test roots (`isTestSource="true"`,
  `java-test-resource`). `scripts/` and the like are not roots. A package's `target/` is excluded.
- Only roots under `connectors/python/` are rewritten; every other root and exclusion the
  project has stays, sorted with the new ones the way the IDE sorts them.
- The module file is the one `.idea/modules.xml` names, not `<dir>.iml`: a renamed checkout keeps
  the old name (tabsdata-dt's is `tabsdata-devtools.iml`).
- The venv is `managedvenv.select()`'s: the one active in the shell, managed or not (a `_TDD_VENV`
  set by hand wins, as everywhere in tdd).
- The interpreter: an entry of the IDE's table whose python is the venv's is reused by name;
  otherwise one is added as `Python X.Y (<venv>)`, numbered when taken. Its class path is the
  venv's `sys.path` (directories only) plus the typeshed stubs the IDE ships, and a venv is marked
  `VirtualEnvSdkFlavor`. A known entry with an empty class path is rewritten in place, keeping its
  `SDK_UUID`. RustRover takes the interpreter through the Python facet (`sdkName`), the module's
  jdk entry and the facet's `<sdk> interpreter library` (an application library, written with the
  same paths when missing or empty); PyCharm through the jdk entry and misc.xml's
  `ProjectRootManager`. A stale `<other> interpreter library` entry is dropped.
- The configuration directory is the newest `RustRover<version>` (`PyCharm`/`PyCharmCE`) under
  the JetBrains directory: `~/Library/Application Support` on macOS, `%APPDATA%` on Windows,
  `$XDG_CONFIG_HOME` or `~/.config` on Linux.

## Decisions

- **It asks before it writes** (`cli.confirm`, `--yes` to skip; json or no terminal needs
  `--yes`). An open project holds the module file in memory and writes it back on close, and the
  interpreter table is read only when the IDE starts: so the prompt asks to close the project,
  and to quit the IDE when it must write the IDE's own files. Both files are read *after* the answer,
  because closing is what rewrites them.
- **The paths are written, not left to the IDE.** The first version wrote an entry with empty
  roots expecting the IDE to scan it; RustRover 2026.3 did not: it took the entry, added its UUID,
  called it `UnknownFlavor`, left the class path and the facet library empty, and every import --
  the standard library's included -- was unresolved. So the tool asks the venv's python for its
  `sys.path` and writes what the IDE writes for an interpreter it scanned itself. The typeshed
  location is `$APPLICATION_PLUGINS_DIR$/python-ce/...` in RustRover (seen in its own entries);
  PyCharm's `$APPLICATION_HOME_DIR$/plugins/python-ce/...` (Python is bundled there) is unverified.
- **The IDE's application files are edited as text**, one entry replaced or inserted before the
  component's closing tag: they hold every interpreter and library across every project, and a
  parse-and-rewrite would reformat all of it to change one entry. The module file and misc.xml
  are the project's and are rewritten through ElementTree, which the IDE does too on its next
  save.
- **A python is matched by its directory resolved, not the file**: a venv's python is a link to
  its base interpreter, and resolving it would make every venv of that base the same one.
