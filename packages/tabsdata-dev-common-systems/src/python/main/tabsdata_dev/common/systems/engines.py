#
# Copyright 2026 Tabsdata Inc.
#

"""``create_engine``, after the database client a URL needs on this machine is checked.

Most drivers are Python packages of the systems toolset and need nothing else. ``pyodbc``
(Microsoft SQL Server) is the exception: it loads a driver *registered on the machine* --
unixODBC plus Microsoft's ODBC Driver 18 on macOS and Linux, the driver alone on Windows --
and on macOS that driver loads OpenSSL from a Homebrew path of its own. None of it is a
program on PATH, so ``bin-reqs.txt`` cannot declare it and ``tdd --reqs`` cannot see it;
missing, it surfaced as an ODBC error in the middle of ``domain create``. Here it fails
before the first connection, saying what is missing and the command that fixes it.

Every ``create_engine`` of this package goes through this one (a test holds it), so a new
call site cannot skip the check.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from tabsdata_dev.common.systems.errors import TdxError

#: Microsoft's install pages, per platform, for the message of a missing driver.
_ODBC_DOCS = "https://learn.microsoft.com/sql/connect/odbc"
#: Where Homebrew lives on Apple silicon and on Intel Macs.
HOMEBREW_PREFIXES = (Path("/opt/homebrew"), Path("/usr/local"))
#: The OpenSSL libraries msodbcsql18 can load: it refuses anything past 3.x, and
#: finds them only under <prefix>/opt/openssl/lib, a path built into the driver.
_MSODBC_LIBSSL = ("libssl.3.dylib", "libssl.1.1.dylib", "libssl.1.0.0.dylib")

#: Driver names already found usable in this process; a failure is never cached.
_checked: set[str] = set()


def create_engine(url: Any, **kwargs: Any) -> Any:
    """``sqlalchemy.create_engine(url, **kwargs)``, once :func:`require_client` passes."""
    require_client(str(url))
    from sqlalchemy import create_engine as _create_engine

    return _create_engine(url, **kwargs)


def require_client(url: str) -> None:
    """Fail, naming the fix, when this machine lacks the client `url`'s driver loads."""
    parts = urlsplit(url)
    if not parts.scheme.endswith("+pyodbc"):
        return
    names = parse_qs(parts.query).get("driver") or parse_qs(parts.query).get("DRIVER")
    if names:
        require_odbc_driver(names[0])


def require_odbc_driver(name: str) -> None:
    """pyodbc loads, `name` is a registered ODBC driver, and on macOS the OpenSSL
    Microsoft's driver loads is one it accepts."""
    if name in _checked:
        return
    try:
        import pyodbc
    except ImportError as exc:
        # pyodbc's extension links libodbc: what is missing is unixODBC, not pyodbc.
        raise TdxError(
            f"pyodbc cannot load the ODBC driver manager (unixODBC): {exc} -- fix: "
            f"{_unixodbc_fix()}"
        ) from exc
    if name not in pyodbc.drivers():
        raise TdxError(
            f"the ODBC driver '{name}' is not installed on this machine "
            f"(installed: {', '.join(pyodbc.drivers()) or 'none'}) -- fix: "
            f"{_driver_fix(name)}"
        )
    if sys.platform == "darwin" and "SQL Server" in name:
        require_msodbc_openssl()
    _checked.add(name)


def require_msodbc_openssl(prefixes: tuple[Path, ...] = HOMEBREW_PREFIXES) -> None:
    """msodbcsql18 on macOS loads OpenSSL from ``<prefix>/opt/openssl/lib``, and only
    1.0, 1.1 or 3.x. Homebrew points that link at its newest OpenSSL, so the day it
    ships OpenSSL 4 every connection fails ("OpenSSL library could not be loaded")
    with OpenSSL 3 still installed beside it. Leaves a machine whose driver did not
    come from Homebrew alone: there is no link of Homebrew's to judge."""
    for prefix in prefixes:
        if not (prefix / "opt" / "msodbcsql18").exists():
            continue
        lib = prefix / "opt" / "openssl" / "lib"
        if any((lib / name).exists() for name in _MSODBC_LIBSSL):
            return
        target = (prefix / "opt" / "openssl").resolve()
        openssl3 = prefix / "opt" / "openssl@3"
        fix = (
            f"ln -sfn {openssl3} {prefix / 'opt' / 'openssl'}"
            if openssl3.exists()
            else f"brew install openssl@3 && ln -sfn {openssl3} {prefix / 'opt' / 'openssl'}"
        )
        raise TdxError(
            f"ODBC Driver 18 for SQL Server loads OpenSSL from {lib}, and finds no "
            f"OpenSSL 1.x or 3.x there ({prefix / 'opt' / 'openssl'} -> {target}) -- "
            f"fix: {fix} (Homebrew may point it back on its next openssl upgrade)"
        )


def _unixodbc_fix() -> str:
    if sys.platform == "darwin":
        return "brew install unixodbc"
    if sys.platform == "win32":
        return "reinstall the systems toolset (tdd-install); Windows ships the driver manager"
    return "install unixODBC (apt install unixodbc / dnf install unixODBC)"


def _driver_fix(name: str) -> str:
    if "SQL Server" not in name:
        return f"install the '{name}' ODBC driver"
    if sys.platform == "darwin":
        return (
            "brew tap microsoft/mssql-release https://github.com/Microsoft/homebrew-mssql-release"
            " && HOMEBREW_ACCEPT_EULA=Y brew install msodbcsql18"
        )
    if sys.platform == "win32":
        return f"install {name} from {_ODBC_DOCS}/download-odbc-driver-for-sql-server"
    return (
        f"install msodbcsql18 from Microsoft's package repository, "
        f"{_ODBC_DOCS}/linux-mac/installing-the-microsoft-odbc-driver-for-sql-server"
    )
