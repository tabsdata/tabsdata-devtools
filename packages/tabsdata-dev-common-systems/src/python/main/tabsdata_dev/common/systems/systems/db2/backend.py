#
# Copyright 2026 Tabsdata Inc.
#

"""IBM Db2 Community backend — a docker-run container, schema-per-domain.

Db2 database names are capped at 8 chars, far too short for the prefixed domain
names, so (as v1 does, matching the other warehouses) there is ONE shared
database ``XP`` and each domain is a SCHEMA inside it. Admin connects to ``XP``
as the instance owner ``db2inst1``; a domain's connection pins ``currentSchema``
so unqualified DDL/DML lands in the right schema. The image needs ``--privileged``
and ``LICENSE=accept``, and the ``XP`` database is created after start with a CLP
command (not SQL).
"""

from __future__ import annotations

import os
import re
import sys
import time
from typing import ClassVar

from tabsdata_dev.common.core import datadir, resources
from tabsdata_dev.common.systems.errors import TdxError
from tabsdata_dev.common.systems.shell import docker_exec, docker_exec_check
from tabsdata_dev.common.systems.systems._common.hosting.container import images
from tabsdata_dev.common.systems.systems._common.hosting.container.single import (
    SingleContainerHosting,
)
from tabsdata_dev.common.systems.systems._common.hosting.endpoint import Admin
from tabsdata_dev.common.systems.systems._common.nature.database.sql import (
    LOCK_WAIT_SECONDS,
    SqlDatabase,
)

_XP_DB = "XP"  # the one shared database (<= 8 chars, Db2's DB-name limit)


def _use_server_authentication() -> None:
    """On Windows the IBM CLI driver's default authentication encrypts the
    password with GSKit crypto, which it cannot load inside python.exe (the
    connection fails with SQL1042C). The local test container accepts plain
    SERVER authentication, so the driver is pointed at a db2cli.ini that asks
    for it -- the same file the product's Db2 connector sets up. A
    DB2CLIINIPATH someone already set is left alone."""
    if sys.platform != "win32" or os.environ.get("DB2CLIINIPATH"):
        return
    folder = datadir.data_dir("db2") / "cli"
    folder.mkdir(parents=True, exist_ok=True)
    ini = folder / "db2cli.ini"
    if not ini.exists():
        ini.write_text(
            "[COMMON]\nAuthentication=SERVER\n", encoding="ascii", newline="\n"
        )
    os.environ["DB2CLIINIPATH"] = str(folder)


_use_server_authentication()

# Every domain is a schema of the one database, so domains created at once
# change its catalog at once, and Db2 may pick one of their transactions to
# roll back whole as a deadlock or lock timeout. Being whole, it runs again.
_ROLLED_BACK = "SQL0911N"
_ADMIN_ATTEMPTS = 5


#: This package, whose resources hold the scripts it sends to its systems.
PACKAGE = "tabsdata_dev.common.systems"


class Db2(SingleContainerHosting, SqlDatabase):
    slug = "db2"
    label = "IBM Db2 Community"
    weight = 3  # slow to boot (archive log + backup for CDC) — schedule first
    domain_word = "schema"
    max_entity_name_length = 128  # Db2 schema-name limit

    image = images.DB2.ref
    image_platform = images.DB2.platform
    internal_port = 50000
    root_user = "db2inst1"
    driver = "db2+ibm_db"
    admin_db = _XP_DB
    ready_timeout = 600
    extra_run_flags: ClassVar[list[str]] = ["--privileged"]
    scan_locks = True  # a searched DELETE locks the rows it scans
    system_schemas = frozenset({"nullid", "sqlj", "db2inst1", "db2gse", "db2qp"})

    @staticmethod
    def _schema(name: str) -> str:
        # Db2 folds unquoted identifiers to upper case.
        return name.upper()

    def reflect_schema(self, uri: str) -> str | None:
        # Reflection's default is the login's schema (db2inst1); the domain's
        # tables are where the connection's currentSchema puts them.
        m = re.search(r"currentSchema=([^&]+)", uri)
        return m.group(1) if m else None

    def concurrent_session_setup(self) -> list[str]:
        # The special register, for this connection; the database default is
        # -1, wait forever.
        return [f"SET CURRENT LOCK TIMEOUT {LOCK_WAIT_SECONDS}"]

    def env_vars(self, password: str) -> dict[str, str]:
        return {"LICENSE": "accept", "DB2INST1_PASSWORD": password}

    def check_ready(self, container: str, password: str) -> bool:
        # Instance-level probe: db2gcf -s exits 0 once the engine is listening.
        return docker_exec_check(
            container, "su", "-", self.root_user, "-c", "db2gcf -s"
        )

    def post_provision(self, container: str, password: str) -> None:
        if _XP_DB not in self._list_databases(container):
            print(f">>> creating the shared Db2 database '{_XP_DB}' …")
            cp = docker_exec(
                container,
                "bash",
                "-lc",
                resources.render(PACKAGE, "db2/create_database.sh", db=_XP_DB),
                user=self.root_user,
            )
            if cp.returncode != 0:
                raise TdxError(
                    f"db2 create database {_XP_DB} failed: "
                    f"{cp.stderr.strip() or cp.stdout.strip()}"
                )

    def _list_databases(self, container: str) -> list[str]:
        cp = docker_exec(
            container,
            "bash",
            "-lc",
            "db2 list database directory | awk '/Database name/ {print $NF}'",
            user=self.root_user,
        )
        if cp.returncode != 0:
            return []
        return [ln.strip() for ln in cp.stdout.splitlines() if ln.strip()]

    def domain_meta(
        self, sys_meta: dict[str, str], entity_name: str, password: str
    ) -> dict[str, str]:
        # A domain reuses the instance (admin) credentials; the domain is a
        # schema, so the generated `password` is unused. currentSchema pins DDL/DML.
        admin = self._admin(sys_meta)
        schema = self._schema(entity_name)
        base = f"{admin.host}:{admin.port}/{_XP_DB}?currentSchema={schema}"
        return {
            "HOST": admin.host,
            "PORT": admin.port,
            "USER": admin.user,
            "PASSWORD": admin.password,
            "DB": schema,
            "SQLALCHEMY_URI": f"{self.driver}://{admin.user}:{admin.password}@{base}",
            "URI": f"{self.driver}://{base}",
            "IMAGE": sys_meta.get("IMAGE", ""),
            "SYS_DOCKER_CONTAINER_NAME": sys_meta.get("DOCKER_CONTAINER_NAME", ""),
            "SYS_DOCKER_CONTAINER_ID": sys_meta.get("DOCKER_CONTAINER_ID", ""),
            "SYS_ADMIN_USER": admin.user,
            "SYS_ADMIN_PASSWORD": admin.password,
        }

    def create_domain_sql(self, db: str, user: str, password: str) -> list[str]:
        return [f"CREATE SCHEMA {db}"]

    def _run_admin(self, admin: Admin, statements: list[str]) -> None:
        for attempt in range(1, _ADMIN_ATTEMPTS + 1):
            try:
                super()._run_admin(admin, statements)
                return
            except TdxError as error:
                if attempt == _ADMIN_ATTEMPTS or _ROLLED_BACK not in str(error):
                    raise
                time.sleep(attempt)

    def _do_delete(self, admin: Admin, name: str) -> None:
        # Drop the schema's views + tables (FK order), then the empty schema.
        schema = self._schema(name)
        if schema not in self._do_list(admin):
            return  # already gone — idempotent (avoids SQL0204N)
        views = self._query_admin(
            admin, f"SELECT viewname FROM syscat.views WHERE viewschema = '{schema}'"
        )
        if views:
            self._run_admin(admin, [f"DROP VIEW {schema}.{v}" for v in views])
        remaining = self._query_admin(
            admin,
            f"SELECT tabname FROM syscat.tables "
            f"WHERE tabschema = '{schema}' AND type = 'T'",
        )
        while remaining:
            blocked: list[str] = []
            for tbl in remaining:
                try:
                    self._run_admin(admin, [f"DROP TABLE {schema}.{tbl}"])
                except TdxError:
                    blocked.append(tbl)  # referenced by an FK — retry next pass
            if len(blocked) == len(remaining):
                break
            remaining = blocked
        self._run_admin(admin, [f"DROP SCHEMA {schema} RESTRICT"])

    def list_schemas_sql(self) -> str:
        return (
            "SELECT TRIM(schemaname) FROM syscat.schemata "
            "WHERE schemaname NOT LIKE 'SYS%' "
            "AND schemaname NOT IN ('NULLID','SQLJ','DB2INST1','DB2GSE','DB2QP') "
            "ORDER BY schemaname"
        )

    def drop_all_tables(self, uri: str) -> None:
        # Base reflection targets the wrong schema for a currentSchema domain;
        # drop this schema's views + tables (FK order) explicitly, keeping the
        # schema itself (create-data reloads into it). ibm_db_sa has no AUTOCOMMIT
        # isolation, so each drop commits on its own (rollback + retry on FK block).
        from tabsdata_dev.common.systems.engines import create_engine

        m = re.search(r"currentSchema=([^&]+)", uri)
        if not m:
            return
        schema = m.group(1)

        def names(conn, query: str) -> list[str]:
            rows = [r[0] for r in conn.exec_driver_sql(query).fetchall()]
            conn.rollback()
            return rows

        def drop(conn, stmt: str) -> bool:
            try:
                conn.exec_driver_sql(stmt)
                conn.commit()
                return True
            except Exception:  # noqa: BLE001 - FK-blocked / absent; caller retries
                conn.rollback()
                return False

        engine = create_engine(uri)
        try:
            with engine.connect() as conn:
                for view in names(
                    conn,
                    f"SELECT viewname FROM syscat.views WHERE viewschema = '{schema}'",
                ):
                    drop(conn, f'DROP VIEW "{schema}"."{view}"')
                remaining = names(
                    conn,
                    f"SELECT tabname FROM syscat.tables "
                    f"WHERE tabschema = '{schema}' AND type = 'T'",
                )
                if remaining:
                    print(f">>> dropping {len(remaining)} existing table(s) …")
                while remaining:
                    blocked = [
                        t
                        for t in remaining
                        if not drop(conn, f'DROP TABLE "{schema}"."{t}"')
                    ]
                    if len(blocked) == len(remaining):
                        break
                    remaining = blocked
        finally:
            engine.dispose()
