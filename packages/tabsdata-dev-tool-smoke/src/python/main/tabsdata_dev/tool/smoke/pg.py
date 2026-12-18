#
# Copyright 2026 Tabsdata Inc.
#

"""The Postgres side of the Snowflake smoke: the roles and database a tabsdata
instance needs in the Snowflake Postgres instance the run created (`tdd _smoke
pg-roles`), as the install guide has `snowflake_admin` make them in psql.

pg8000 rather than psql: pure Python, so the run needs no Postgres client on
any OS, and the guide's interactive `\\password` becomes a SCRAM verifier
computed here. The connection verifies the server against the instance's CA
and its host name (psql's `sslmode=verify-full`).
"""

from __future__ import annotations

import pathlib
import re
import secrets
import ssl
import time
from collections.abc import Callable

from tabsdata_dev.common.core import resources

from . import snow

PACKAGE = "tabsdata_dev.tool.smoke"
ROLES_SQL = "pg-roles.sql"
ADMIN_USER = "snowflake_admin"
ADMIN_DATABASE = "postgres"
#: The instance's user and database, as tabsdata's configs name them.
TABSDATA_USER = "tabsdata"
TABSDATA_DATABASE = "tabsdata"

#: A password Snowflake has just reset is refused for a while (28000,
#: "Snowflake authentication failed", seen ~3s after RESET ACCESS; the same
#: password logged in minutes later): the login is retried this long.
LOGIN_ATTEMPTS = 18
LOGIN_PAUSE = 10.0
#: The SQLSTATEs of a refused login.
AUTH_FAILED = frozenset({"28000", "28P01"})

#: What a verifier is made of: nothing that could close the quoted literal.
_VERIFIER = re.compile(
    r"^SCRAM-SHA-256\$\d+:[A-Za-z0-9+/=]+\$[A-Za-z0-9+/=]+:[A-Za-z0-9+/=]+$"
)


def missing() -> str | None:
    """Why pg-roles could not run here, None when it could: an env built
    before pg8000 joined the toolset lacks it."""
    import importlib.util

    if importlib.util.find_spec("pg8000") is None:
        return "no module named pg8000"
    return None


def roles_statements(verifier: str) -> list[str]:
    """The statements of pg-roles.sql, the verifier in place."""
    if not _VERIFIER.match(verifier):
        raise ValueError("not a SCRAM-SHA-256 verifier")
    text = resources.path(PACKAGE, ROLES_SQL).read_text(encoding="utf-8")
    return [
        line.strip().rstrip(";").replace("{verifier}", verifier)
        for line in text.splitlines()
        if line.strip() and not line.lstrip().startswith("--")
    ]


def write_secret(path: pathlib.Path, value: str) -> None:
    """VALUE into a new file only its owner may read."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        path.chmod(0o600)
        handle.write(value)


def _refused(error: Exception) -> bool:
    found = error.args[0] if error.args else None
    return isinstance(found, dict) and found.get("C") in AUTH_FAILED


def connect(
    user: str,
    password: str,
    host: str,
    port: int,
    database: str,
    ca: pathlib.Path,
    say: Callable[[str], None],
    attempts: int = LOGIN_ATTEMPTS,
    pause: float = LOGIN_PAUSE,
    sleep: Callable[[float], None] = time.sleep,
):
    """A connection verified against CA (verify-full), the login retried while
    the server refuses it: a password Snowflake just set is not taken at once.
    Any other error, or the last refusal, is raised."""
    import pg8000.native  # third party: imported where it is used

    for attempt in range(1, attempts + 1):
        try:
            return pg8000.native.Connection(
                user,
                host=host,
                port=port,
                database=database,
                password=password,
                ssl_context=ssl.create_default_context(cafile=str(ca)),
            )
        except pg8000.native.DatabaseError as e:
            if not _refused(e) or attempt == attempts:
                raise
            say(
                f"{user}: login refused (attempt {attempt}/{attempts}); a password "
                f"just reset takes a while, retrying in {pause:g}s"
            )
            sleep(pause)
    raise AssertionError("unreachable")


def create_roles(
    host: str,
    port: int,
    ca: pathlib.Path,
    admin_password: str,
    password_file: pathlib.Path,
    say: Callable[[str], None],
) -> None:
    """Make the roles and the database, and write the tabsdata user's new
    password into PASSWORD_FILE."""
    password = secrets.token_urlsafe(32)
    statements = roles_statements(snow.scram_verifier(password))
    connection = connect(
        ADMIN_USER, admin_password, host, port, ADMIN_DATABASE, ca, say
    )
    try:
        for statement in statements:
            shown = statement.split(" PASSWORD ", 1)[0]
            say(f"{shown}{' PASSWORD ***' if ' PASSWORD ' in statement else ''}")
            connection.run(statement)
    finally:
        connection.close()
    write_secret(password_file, password)
    check = connect(TABSDATA_USER, password, host, port, TABSDATA_DATABASE, ca, say)
    try:
        user, database = check.run("SELECT current_user, current_database()")[0]
        say(f"logged in as {user} to {database}")
    finally:
        check.close()
