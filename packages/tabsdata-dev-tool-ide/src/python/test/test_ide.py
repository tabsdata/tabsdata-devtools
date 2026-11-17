#
# Copyright 2026 Tabsdata Inc.
#

import json
import pathlib
import xml.etree.ElementTree as ET

import pytest
from tabsdata_dev.tool import ide

M = "file://$MODULE_DIR$"


def _dirs(base: pathlib.Path, *paths: str) -> None:
    for path in paths:
        (base / path).mkdir(parents=True, exist_ok=True)


@pytest.fixture
def project(tmp_path, monkeypatch) -> pathlib.Path:
    """A checkout with two packages, a non-package, and a RustRover module that
    already has roots of its own and a stale one under connectors/python."""
    root = tmp_path / "proj ect"
    pkgs = "connectors/python"
    _dirs(
        root,
        f"{pkgs}/b-pkg/src/main/python",
        f"{pkgs}/b-pkg/src/main/resources",
        f"{pkgs}/b-pkg/src/main/scripts",
        f"{pkgs}/b-pkg/src/utest/python",
        f"{pkgs}/b-pkg/src/utest/resources",
        f"{pkgs}/b-pkg/src/itest/python",
        f"{pkgs}/b-pkg/target",
        f"{pkgs}/a-pkg/src/main/python",
        f"{pkgs}/not-a-pkg/docs",
        ".idea",
    )
    (root / ".idea" / "modules.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<project version="4">\n'
        '  <component name="ProjectModuleManager">\n    <modules>\n'
        '      <module fileurl="file://$PROJECT_DIR$/.idea/old-name.iml" '
        'filepath="$PROJECT_DIR$/.idea/old-name.iml" />\n'
        "    </modules>\n  </component>\n</project>\n",
        encoding="utf-8",
    )
    (root / ".idea" / "old-name.iml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<module type="PYTHON_MODULE" version="4">\n'
        '  <component name="FacetManager">\n'
        '    <facet type="Python" name="Python facet">\n'
        '      <configuration sdkName="old" />\n    </facet>\n  </component>\n'
        '  <component name="NewModuleRootManager">\n'
        f'    <content url="{M}">\n'
        f'      <sourceFolder url="{M}/client/src/main/python" isTestSource="false" />\n'
        f'      <sourceFolder url="{M}/connectors/python/gone/src" isTestSource="false" />\n'
        f'      <excludeFolder url="{M}/target" />\n'
        "    </content>\n"
        '    <orderEntry type="inheritedJdk" />\n'
        '    <orderEntry type="sourceFolder" forTests="false" />\n'
        '    <orderEntry type="library" name="old interpreter library" '
        'level="application" />\n'
        "  </component>\n</module>\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(root)
    return root


@pytest.fixture
def venv(tmp_path, monkeypatch) -> pathlib.Path:
    path = tmp_path / "home" / "venvs" / "myenv"
    (path / "bin").mkdir(parents=True)
    (path / "bin" / "python").write_text("", encoding="utf-8")
    (path / "pyvenv.cfg").write_text(
        "home = /x\nversion_info = 3.12.13\n", encoding="utf-8"
    )
    for var in ("_TDD_VENV", "_TDD_VENV_ACTIVATED", "CONDA_PREFIX", "_TDD_TOOL"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("VIRTUAL_ENV", str(path))
    monkeypatch.setenv("TDD_DIR", str(tmp_path / "tdd"))
    # $USER_HOME$ in the IDE's table is this home
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    # the fake python cannot run: its sys.path is the venv's site-packages
    site = path / "lib" / "site-packages"
    site.mkdir(parents=True)
    monkeypatch.setattr(ide, "venv_paths", lambda python: [site])
    return path


SITE = "file://$USER_HOME$/venvs/myenv/lib/site-packages"
RR_TYPESHED = "file://$APPLICATION_PLUGINS_DIR$/python-ce/helpers/typeshed/stdlib"


OTHER_SDKS = (
    '<application>\n  <component name="ProjectJdkTable">\n'
    '    <jdk version="2">\n      <name value="other" />\n'
    '      <type value="Python SDK" />\n'
    '      <homePath value="$USER_HOME$/elsewhere/bin/python" />\n'
    '      <additional FLAVOR_DATA="{&quot;a&quot;:1}" />\n'
    "    </jdk>\n  </component>\n</application>\n"
)


@pytest.fixture
def config(tmp_path) -> pathlib.Path:
    path = tmp_path / "RustRover2026.3"
    (path / "options").mkdir(parents=True)
    (path / "options" / "jdk.table.xml").write_text(OTHER_SDKS, encoding="utf-8")
    return path


def _run(monkeypatch, *argv: str) -> int:
    monkeypatch.setattr("sys.argv", ["ide", *argv])
    return ide.main()


def _iml(project: pathlib.Path) -> ET.Element:
    return ET.fromstring(
        (project / ".idea" / "old-name.iml").read_text(encoding="utf-8")
    )


def test_scan_finds_every_kind_and_leaf(project):
    roots, excluded = ide.scan(project)
    got = {(r.path, r.test, r.resource) for r in roots}
    base = "connectors/python"
    assert got == {
        (f"{base}/a-pkg/src/main/python", False, False),
        (f"{base}/b-pkg/src/itest/python", True, False),
        (f"{base}/b-pkg/src/main/python", False, False),
        (f"{base}/b-pkg/src/main/resources", False, True),
        (f"{base}/b-pkg/src/utest/python", True, False),
        (f"{base}/b-pkg/src/utest/resources", True, True),
    }
    assert excluded == [f"{base}/b-pkg/target"]


def test_scan_refuses_a_directory_without_packages(tmp_path):
    with pytest.raises(ide.ToolError, match="connectors/python"):
        ide.scan(tmp_path)


def test_rustrover_registers_a_new_interpreter_and_sets_the_roots(
    project, venv, config, monkeypatch, capsys
):
    rc = _run(
        monkeypatch,
        "config-python",
        "--rustrover",
        "--yes",
        "--ide-config-dir",
        str(config),
        "--format",
        "json",
    )
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert rc == 0, lines
    assert lines[-1]["event"] == "ok"
    assert lines[-1]["interpreter"] == "Python 3.12 (myenv)"
    assert lines[-1]["registered"] is True

    table = (config / "options" / "jdk.table.xml").read_text(encoding="utf-8")
    # the existing entries are untouched, byte for byte
    assert table.startswith(OTHER_SDKS.split("  </component>")[0])
    jdks = ET.fromstring(table).findall(".//jdk")
    assert [j.find("name").get("value") for j in jdks] == [
        "other",
        "Python 3.12 (myenv)",
    ]
    assert jdks[1].find("homePath").get("value") == (
        "$USER_HOME$/venvs/myenv/bin/python"
    )
    # the class path written out: an entry left empty is never scanned
    assert [r.get("url") for r in jdks[1].iterfind("roots/classPath/root/root")] == [
        SITE,
        RR_TYPESHED,
    ]
    settings = {
        s.get("name"): s.get("value") for s in jdks[1].iterfind("additional/setting")
    }
    assert settings["FLAVOR_ID"] == "VirtualEnvSdkFlavor"

    # and RustRover's facet library, which it fills only when it scans
    libraries = ET.fromstring(
        (config / "options" / "applicationLibraries.xml").read_text(encoding="utf-8")
    )
    library = libraries.find(
        ".//library[@name='Python 3.12 (myenv) interpreter library']"
    )
    assert [r.get("url") for r in library.iterfind("CLASSES/root")] == [
        SITE,
        RR_TYPESHED,
    ]

    module = _iml(project)
    content = module.find(".//content")
    urls = [(c.tag, c.get("url")) for c in content]
    base = f"{M}/connectors/python"
    assert urls == [
        ("sourceFolder", f"{M}/client/src/main/python"),
        ("sourceFolder", f"{base}/a-pkg/src/main/python"),
        ("sourceFolder", f"{base}/b-pkg/src/itest/python"),
        ("sourceFolder", f"{base}/b-pkg/src/main/python"),
        ("sourceFolder", f"{base}/b-pkg/src/main/resources"),
        ("sourceFolder", f"{base}/b-pkg/src/utest/python"),
        ("sourceFolder", f"{base}/b-pkg/src/utest/resources"),
        ("excludeFolder", f"{base}/b-pkg/target"),
        ("excludeFolder", f"{M}/target"),
    ]
    by_url = {c.get("url"): c.attrib for c in content}
    assert by_url[f"{base}/b-pkg/src/main/resources"]["type"] == "java-resource"
    assert by_url[f"{base}/b-pkg/src/utest/resources"]["type"] == "java-test-resource"
    assert by_url[f"{base}/b-pkg/src/utest/python"]["isTestSource"] == "true"
    assert by_url[f"{base}/b-pkg/src/main/python"]["isTestSource"] == "false"

    facet = module.find(".//facet[@type='Python']/configuration")
    assert facet.get("sdkName") == "Python 3.12 (myenv)"
    entries = [e.attrib for e in module.iter("orderEntry")]
    assert entries == [
        {"type": "jdk", "jdkName": "Python 3.12 (myenv)", "jdkType": "Python SDK"},
        {"type": "sourceFolder", "forTests": "false"},
        {
            "type": "library",
            "name": "Python 3.12 (myenv) interpreter library",
            "level": "application",
        },
    ]
    assert not (project / ".idea" / "misc.xml").exists()


def test_an_interpreter_the_ide_knows_is_reused(project, venv, config, monkeypatch):
    """Known with its paths, and its facet library filled: neither IDE file
    is touched."""
    table = config / "options" / "jdk.table.xml"
    table.write_text(
        OTHER_SDKS.replace("$USER_HOME$/elsewhere", "$USER_HOME$/venvs/myenv").replace(
            "      <additional",
            "      <roots>\n        <classPath>\n"
            '          <root type="composite">\n'
            '            <root url="file:///x" type="simple" />\n'
            "          </root>\n        </classPath>\n      </roots>\n"
            "      <additional",
        ),
        encoding="utf-8",
    )
    libraries = config / "options" / "applicationLibraries.xml"
    libraries.write_text(
        '<application>\n  <component name="libraryTable">\n'
        '    <library name="other interpreter library">\n'
        '      <CLASSES>\n        <root url="file:///x" />\n      </CLASSES>\n'
        "    </library>\n  </component>\n</application>\n",
        encoding="utf-8",
    )
    before = table.read_bytes()
    libraries_before = libraries.read_bytes()
    rc = _run(
        monkeypatch,
        "config-python",
        "--rustrover",
        "-y",
        "--ide-config-dir",
        str(config),
    )
    assert rc == 0
    assert table.read_bytes() == before
    assert libraries.read_bytes() == libraries_before
    facet = _iml(project).find(".//facet[@type='Python']/configuration")
    assert facet.get("sdkName") == "other"


def test_a_taken_name_is_numbered(project, venv, config, monkeypatch):
    table = config / "options" / "jdk.table.xml"
    table.write_text(
        OTHER_SDKS.replace('"other"', '"Python 3.12 (myenv)"'), encoding="utf-8"
    )
    assert (
        _run(
            monkeypatch,
            "config-python",
            "--rustrover",
            "-y",
            "--ide-config-dir",
            str(config),
        )
        == 0
    )
    names = [
        j.find("name").get("value")
        for j in ET.fromstring(table.read_text(encoding="utf-8")).iter("jdk")
    ]
    assert names == ["Python 3.12 (myenv)", "Python 3.12 (myenv) (2)"]


def test_pycharm_sets_the_project_interpreter_and_no_facet(
    project, venv, tmp_path, monkeypatch
):
    config = tmp_path / "PyCharm2026.1"  # no table yet: one is made
    config.mkdir()
    rc = _run(
        monkeypatch, "config-python", "--pycharm", "-y", "--ide-config-dir", str(config)
    )
    assert rc == 0
    table = ET.fromstring(
        (config / "options" / "jdk.table.xml").read_text(encoding="utf-8")
    )
    assert [j.find("name").get("value") for j in table.iter("jdk")] == [
        "Python 3.12 (myenv)"
    ]
    misc = ET.fromstring((project / ".idea" / "misc.xml").read_text(encoding="utf-8"))
    manager = misc.find("component[@name='ProjectRootManager']")
    assert manager.get("project-jdk-name") == "Python 3.12 (myenv)"
    # PyCharm leaves the facet alone: it is RustRover's
    facet = _iml(project).find(".//facet[@type='Python']/configuration")
    assert facet.get("sdkName") == "old"


def test_without_yes_and_no_terminal_it_asks_for_yes(
    project, venv, config, monkeypatch, capsys
):
    before = (project / ".idea" / "old-name.iml").read_bytes()
    rc = _run(
        monkeypatch, "config-python", "--rustrover", "--ide-config-dir", str(config)
    )
    assert rc == 1
    err = capsys.readouterr().err
    assert "Quit RustRover" in err and "--yes" in err
    assert (project / ".idea" / "old-name.iml").read_bytes() == before


def test_no_active_venv_is_an_error(project, venv, config, monkeypatch, capsys):
    monkeypatch.delenv("VIRTUAL_ENV")
    rc = _run(
        monkeypatch,
        "config-python",
        "--rustrover",
        "-y",
        "--ide-config-dir",
        str(config),
    )
    assert rc == 1
    assert "no venv is active" in capsys.readouterr().err


def test_one_ide_must_be_named(project, venv, monkeypatch, capsys):
    assert _run(monkeypatch, "config-python", "-y") == 1
    assert "--rustrover" in capsys.readouterr().err


def test_the_newest_configuration_of_the_ide_wins(tmp_path, monkeypatch):
    for name in (
        "RustRover2025.2",
        "RustRover2026.10",
        "RustRover2026.3",
        "PyCharm2027.1",
    ):
        (tmp_path / name).mkdir()
    monkeypatch.setattr(ide, "jetbrains_root", lambda: tmp_path)
    assert ide.config_dir(ide.IDES["rustrover"], None).name == "RustRover2026.10"
    assert ide.config_dir(ide.IDES["pycharm"], None).name == "PyCharm2027.1"


def test_no_configuration_names_the_option(tmp_path, monkeypatch):
    monkeypatch.setattr(ide, "jetbrains_root", lambda: tmp_path)
    with pytest.raises(ide.ToolError, match="--ide-config-dir"):
        ide.config_dir(ide.IDES["pycharm"], None)


def test_an_empty_table_component_takes_the_entry(tmp_path):
    table = tmp_path / "jdk.table.xml"
    table.write_text(
        '<application>\n  <component name="ProjectJdkTable" />\n</application>\n',
        encoding="utf-8",
    )
    ide.upsert(
        table, ide.JDK_TABLE, ET.fromstring('<jdk version="2"><name value="x" /></jdk>')
    )
    names = [
        j.find("name").get("value")
        for j in ET.fromstring(table.read_text(encoding="utf-8")).iter("jdk")
    ]
    assert names == ["x"]


def test_an_interpreter_without_paths_gets_them(project, venv, config, monkeypatch):
    """The entry an earlier version wrote: known to the IDE, its UUID added,
    its class path empty -- every import unresolved. Re-running fills it in
    place and keeps the UUID; the other entries stay byte for byte."""
    table = config / "options" / "jdk.table.xml"
    empty = (
        '    <jdk version="2">\n      <name value="Python 3.12 (myenv)" />\n'
        '      <type value="Python SDK" />\n'
        '      <homePath value="$USER_HOME$/venvs/myenv/bin/python" />\n'
        "      <roots>\n        <classPath>\n"
        '          <root type="composite" />\n        </classPath>\n'
        "      </roots>\n"
        '      <additional SDK_UUID="u-1">\n'
        '        <setting name="FLAVOR_ID" value="UnknownFlavor" />\n'
        "      </additional>\n    </jdk>\n"
    )
    head, tail = OTHER_SDKS.split("  </component>")
    table.write_text(head + empty + "  </component>" + tail, encoding="utf-8")
    libraries = config / "options" / "applicationLibraries.xml"
    libraries.write_text(
        '<application>\n  <component name="libraryTable">\n'
        '    <library name="Python 3.12 (myenv) interpreter library">\n'
        "      <CLASSES />\n      <JAVADOC />\n      <SOURCES />\n"
        "    </library>\n"
        '    <library name="kept">\n      <CLASSES />\n    </library>\n'
        "  </component>\n</application>\n",
        encoding="utf-8",
    )
    rc = _run(
        monkeypatch,
        "config-python",
        "--rustrover",
        "-y",
        "--ide-config-dir",
        str(config),
    )
    assert rc == 0
    text = table.read_text(encoding="utf-8")
    assert text.startswith(head)
    jdks = ET.fromstring(text).findall(".//jdk")
    assert len(jdks) == 2
    assert jdks[1].find("additional").get("SDK_UUID") == "u-1"
    assert [r.get("url") for r in jdks[1].iterfind("roots/classPath/root/root")] == [
        SITE,
        RR_TYPESHED,
    ]
    settings = [s.get("value") for s in jdks[1].iterfind("additional/setting")]
    assert "UnknownFlavor" not in settings
    found = ET.fromstring(libraries.read_text(encoding="utf-8"))
    names = [x.get("name") for x in found.iter("library")]
    assert names == ["Python 3.12 (myenv) interpreter library", "kept"]
    assert len(found.find("component/library").findall("CLASSES/root")) == 2


def test_venv_paths_asks_the_interpreter(tmp_path):
    import os
    import sys

    found = ide.venv_paths(pathlib.Path(sys.executable))
    assert found and all(p.is_dir() for p in found)
    # the standard library is on it, and the script's own folder is not
    assert any((p / "os.py").is_file() for p in found)
    script = ide.resources.path(ide.PACKAGE, ide.SYS_PATH_SCRIPT)
    assert all(
        os.path.normcase(str(p.resolve()))
        != os.path.normcase(str(script.parent.resolve()))
        for p in found
    )
