#
# Copyright 2026 Tabsdata Inc.
#

"""The client check before every engine: pyodbc's driver manager, the registered
ODBC driver and, on macOS, the OpenSSL Microsoft's driver loads -- each failure
naming the fix."""

import re
import sys
import types
from pathlib import Path

import pytest
from tabsdata_dev.common.systems import engines
from tabsdata_dev.common.systems.errors import TdxError

DRIVER = "ODBC Driver 18 for SQL Server"


@pytest.fixture(autouse=True)
def _fresh_cache(monkeypatch):
    monkeypatch.setattr(engines, "_checked", set())


def _pyodbc(monkeypatch, drivers):
    """A stand-in pyodbc whose registered drivers are `drivers`."""
    module = types.ModuleType("pyodbc")
    module.drivers = lambda: list(drivers)
    monkeypatch.setitem(sys.modules, "pyodbc", module)


def _mssql_url():
    from tabsdata_dev.common.systems.systems.mssqlserver.backend import Mssqlserver

    return Mssqlserver().sqlalchemy_url("127.0.0.1", "1433", "master", "sa", "pw")


def test_a_url_without_pyodbc_needs_no_client(monkeypatch):
    monkeypatch.setitem(sys.modules, "pyodbc", None)  # any import would raise
    engines.require_client("postgresql+psycopg2://u:p@127.0.0.1:5432/db")


def test_the_mssql_url_is_checked_for_the_driver_it_names(monkeypatch):
    _pyodbc(monkeypatch, ["Some Other Driver"])
    with pytest.raises(
        TdxError, match=re.escape(f"the ODBC driver '{DRIVER}' is not installed")
    ):
        engines.require_client(_mssql_url())


def test_a_missing_driver_manager_names_unixodbc(monkeypatch):
    monkeypatch.setitem(sys.modules, "pyodbc", None)
    monkeypatch.setattr(sys, "platform", "darwin")
    with pytest.raises(TdxError, match="unixODBC.*fix: brew install unixodbc"):
        engines.require_odbc_driver(DRIVER)


@pytest.mark.parametrize(
    ("platform", "fix"),
    [
        ("darwin", "HOMEBREW_ACCEPT_EULA=Y brew install msodbcsql18"),
        ("linux", "installing-the-microsoft-odbc-driver-for-sql-server"),
        ("win32", "download-odbc-driver-for-sql-server"),
    ],
)
def test_a_missing_driver_names_the_install_for_each_platform(
    monkeypatch, platform, fix
):
    _pyodbc(monkeypatch, [])
    monkeypatch.setattr(sys, "platform", platform)
    with pytest.raises(TdxError, match=re.escape(fix)):
        engines.require_odbc_driver(DRIVER)


def test_an_installed_driver_passes_and_is_checked_once(monkeypatch):
    calls = []
    module = types.ModuleType("pyodbc")
    module.drivers = lambda: calls.append(1) or [DRIVER]
    monkeypatch.setitem(sys.modules, "pyodbc", module)
    monkeypatch.setattr(sys, "platform", "linux")
    engines.require_odbc_driver(DRIVER)
    engines.require_odbc_driver(DRIVER)
    assert len(calls) == 1


def _homebrew(tmp_path: Path, *, libssl: str | None, openssl3: bool = True) -> Path:
    """A Homebrew prefix with msodbcsql18, whose opt/openssl lib holds `libssl`.
    Directories rather than Homebrew's links: a symlink needs a privilege on
    Windows, and the check reads only what the link leads to."""
    prefix = tmp_path / "brew"
    (prefix / "opt" / "msodbcsql18").mkdir(parents=True)
    lib = prefix / "opt" / "openssl" / "lib"
    lib.mkdir(parents=True)
    if libssl:
        (lib / libssl).write_bytes(b"")
    if openssl3:
        (prefix / "opt" / "openssl@3").mkdir()
    return prefix


def test_openssl_3_where_the_driver_looks_passes(tmp_path):
    engines.require_msodbc_openssl((_homebrew(tmp_path, libssl="libssl.3.dylib"),))


def test_openssl_4_where_the_driver_looks_fails_with_the_link_that_fixes_it(tmp_path):
    prefix = _homebrew(tmp_path, libssl="libssl.4.dylib")
    with pytest.raises(TdxError) as err:
        engines.require_msodbc_openssl((prefix,))
    fix = f"fix: ln -sfn {prefix / 'opt' / 'openssl@3'} {prefix / 'opt' / 'openssl'}"
    assert fix in str(err.value)
    assert "finds no OpenSSL 1.x or 3.x" in str(err.value)


def test_no_openssl_3_at_all_installs_it_first(tmp_path):
    prefix = _homebrew(tmp_path, libssl="libssl.4.dylib", openssl3=False)
    with pytest.raises(TdxError, match="fix: brew install openssl@3 && ln -sfn"):
        engines.require_msodbc_openssl((prefix,))


def test_a_driver_not_from_homebrew_is_left_alone(tmp_path):
    (tmp_path / "opt").mkdir()
    engines.require_msodbc_openssl((tmp_path,))


def test_every_engine_of_the_package_goes_through_the_check():
    """A create_engine straight from sqlalchemy would skip the client check."""
    root = Path(engines.__file__).parent
    direct = re.compile(
        r"from sqlalchemy import [^\n]*\bcreate_engine\b|sqlalchemy\.create_engine\("
    )
    offenders = [
        str(p.relative_to(root))
        for p in sorted(root.rglob("*.py"))
        if p.name != "engines.py" and direct.search(p.read_text(encoding="utf-8"))
    ]
    assert offenders == []
