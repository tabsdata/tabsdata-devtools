#
# Copyright 2026 Tabsdata Inc.
#

"""``Redshift`` -- what a provisioned cluster and a serverless workgroup share.

Both are an Amazon Redshift endpoint (``HOST``:``PORT``, 5439) that tdd attaches
to and never runs, administered as a superuser (``ADMIN_USER``, the user the
cluster or namespace was created with: on Redshift only a superuser creates
users), plus an S3 staging area and one IAM access key. A domain is:

- a DATABASE owned by a user of the same name, with a generated password, whose
  ``public`` schema it owns too -- the schema a test creates and drops tables in;
- ``<SYS_PATH>/<domain>`` in the staging bucket, a test's to write and delete;
- the system's access key and COPY role, carried over, so the domain descriptor
  is all a test needs.

What differs is how the access key becomes a database user, so each subclass
supplies :meth:`_iam_credentials`. On a provisioned cluster
``GetClusterCredentials`` names the user, and it is the domain's own; on
serverless ``GetCredentials`` maps the key's IAM user to the database user
``IAM:<name>``, one for every domain of the system, which the domain therefore
grants its database and schema to. Either way a domain create ends by signing in
with the key and creating, filling and dropping a table, so a policy or a grant
that does not work fails the create rather than the first test.

Redshift folds identifiers to lower case and ``GetClusterCredentials`` takes
lower case only, so names are lower-cased (``lowercase_names``). The admin
connection is psycopg2 directly, not SQLAlchemy: Redshift speaks the PostgreSQL
8.0 protocol, but the postgresql dialect asks a new connection things Redshift
does not answer, and nothing here needs more than a cursor.

A domain is what the product fills, and also what it reads: it takes a model
and its data, as the owner, over that same cursor -- the DDL as one query, the
rows as multi-row INSERTs sent a megabyte at a time, in one transaction. No
``modify-data``: a source-under-test reads what was loaded.

Round trips are what a create spends its time on -- from a laptop an ocean
away, 1.6 s to open a connection (TLS and Redshift's sign-in), 0.3 s a
statement -- so a backend keeps every connection it opens until the command
ends (:meth:`close_connections`, at exit): the listing ``domain create`` makes
to pick a name and the create share the maintenance database's, and a purge
uses one for every domain. That listing is reused by the create's existence
check too, the access key's checks go in one round trip, and no statement
grants an owner what it owns.
"""

from __future__ import annotations

import atexit
import json
import re
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
from dataclasses import replace

from tabsdata_dev.common.systems import emit, options
from tabsdata_dev.common.systems.diagnostics import db_failure
from tabsdata_dev.common.systems.errors import TdxError
from tabsdata_dev.common.systems.shell import validate_name
from tabsdata_dev.common.systems.sql_runner import split_sql_statements
from tabsdata_dev.common.systems.systems._common.hosting.attached.managed import (
    ManagedHosting,
)
from tabsdata_dev.common.systems.systems._common.hosting.endpoint import Admin
from tabsdata_dev.common.systems.systems._common.nature.database.sql import (
    SqlDatabase,
)
from tabsdata_dev.common.systems.systems._common.nature.file._base import (
    squash_slashes,
)
from tabsdata_dev.common.systems.systems._common.nature.file.object.s3 import S3Store

DEFAULT_PORT = "5439"
#: The database every cluster and namespace is created with unless told otherwise.
DEFAULT_DATABASE = "dev"
#: COPY's ``IAM_ROLE default``: the role set as the cluster's or namespace's default.
DEFAULT_COPY_ROLE = "default"
#: The schema a domain's owner owns and a test writes in.
SCHEMA = "public"
#: Seconds the temporary credentials of the create-time check live (the minimum).
CREDENTIALS_SECONDS = 900
#: The table the create-time check makes and drops as the access key's user.
PROBE_TABLE = "tdd_iam_probe"
#: The most SQL text a load sends in one round trip (a statement may take 16 MB).
LOAD_QUERY_BYTES = 1024 * 1024

_VERSION = re.compile(r"Redshift\s+([\d.]+)")


def _close(conn) -> None:
    """Close `conn`, which the server may have ended already."""
    with suppress(Exception):
        conn.close()


class Redshift(ManagedHosting, SqlDatabase):
    slug = ""
    #: Open connections by (host, port, database, user), until the command ends.
    _pool: dict | None = None
    #: The last database listing per endpoint, until a statement changes it.
    _listed: dict | None = None
    #: Whether a domain grants the access key's database user its database and
    #: schema: it is not the owner (serverless).
    grants_to_iam_user = False
    domain_word = "database"
    domain_db_key = "DATABASE"
    domain_host_key = "HOST"
    # Identifiers are at most 127 bytes, but GetClusterCredentials takes a user
    # and a database of 64 at most.
    max_entity_name_length = 63
    login_maxlen = 63
    lowercase_names = True
    # Redshift's own databases, never a domain.
    system_schemas = frozenset(
        {"dev", "padb_harvest", "template0", "template1", "sys:internal"}
    )
    admin_autocommit = True
    driver = "postgresql+psycopg2"
    # One DDL for both deployments, beside this base.
    ddl_from_slug = "redshift"

    # A source's tests read a model and its data; nothing changes them after.
    supports_models = True
    supports_data = True
    supports_changes = False
    supports_trx_modes = False

    #: provisioned | serverless, recorded as DEPLOYMENT.
    deployment = ""

    # ---- options --------------------------------------------------------

    def _env(self, name: str, doc: str, **kw) -> options.Option:
        return options.Option(
            name,
            name.lower().replace("_", "-"),
            options.ENV,
            f"env ${self.env_prefix}__{name}{f' ({doc})' if doc else ''}",
            **kw,
        )

    def deployment_options(self) -> tuple[options.Option, ...]:
        """What names the cluster or the workgroup to the Redshift API."""
        return ()

    def options(self) -> tuple[options.Option, ...]:
        return (
            self._env("HOST", "the endpoint's host name"),
            self._env("PORT", f"else {DEFAULT_PORT}", required=False),
            self._env(
                "DATABASE",
                f"the database tdd connects to, else {DEFAULT_DATABASE}",
                required=False,
            ),
            self._env("ADMIN_USER", "a superuser: the cluster's or namespace's admin"),
            self._env("ADMIN_PASSWORD", "", secret=True),
            *self.deployment_options(),
            self._env("REGION", "the warehouse's, and the bucket's"),
            self._env("ACCESS_KEY", "the IAM key every domain hands out", secret=True),
            self._env("SECRET_KEY", "", secret=True),
            self._env("BUCKET", "the staging bucket"),
            self._env("SYS_PATH", "the staging prefix every domain sits under"),
            self._env(
                "COPY_ROLE_ARN",
                f"the role COPY reads the bucket as, else {DEFAULT_COPY_ROLE}",
                required=False,
            ),
        )

    # ---- connections ------------------------------------------------------

    def _connect(self, host: str, port: str, db: str, user: str, password: str):
        import psycopg2

        conn = psycopg2.connect(
            host=host,
            port=int(port or DEFAULT_PORT),
            dbname=db,
            user=user,
            password=password,
            sslmode="require",
            connect_timeout=30,
        )
        conn.autocommit = True
        return conn

    def close_connections(self) -> None:
        """Close every connection this backend opened (registered at exit)."""
        pool, self._pool = self._pool or {}, None
        for conn in pool.values():
            _close(conn)

    @contextmanager
    def _conn(self, host: str, port: str, db: str, user: str, password: str):
        """The open connection for this target, opened the first time."""
        if self._pool is None:
            self._pool = {}
            atexit.register(self.close_connections)
        key = (host, str(port), db, user)
        conn = self._pool.get(key)
        if conn is None or getattr(conn, "closed", 0):
            conn = self._connect(host, port, db, user, password)
            self._pool[key] = conn
        yield conn

    def _forget(self, db: str = "") -> None:
        """Drop the listing (it changed), and a pooled connection to `db`
        (being dropped: DROP DATABASE ... FORCE ends it)."""
        self._listed = None
        if db and self._pool is not None:
            for key in [k for k in self._pool if k[2] == db]:
                _close(self._pool.pop(key))

    def _target(self, admin: Admin) -> str:
        return f"redshift://{admin.user}@{admin.host}:{admin.port}/{admin.db}"

    def _run_admin(self, admin: Admin, statements: list[str]) -> None:
        self._forget()
        running = ""
        try:
            with (
                self._conn(
                    admin.host, admin.port, admin.db, admin.user, admin.password
                ) as conn,
                conn.cursor() as cur,
            ):
                for st in statements:
                    running = st
                    cur.execute(st)
        except Exception as exc:
            raise TdxError(
                f"{self.label} admin SQL failed: {exc}",
                db_failure(
                    exc, statement=running, url=self._target(admin), label="admin SQL"
                ),
            ) from exc

    def _query_admin(self, admin: Admin, query: str) -> list[str]:
        try:
            with (
                self._conn(
                    admin.host, admin.port, admin.db, admin.user, admin.password
                ) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(query)
                rows = cur.fetchall()
        except Exception as exc:
            raise TdxError(
                f"{self.label} admin query failed: {exc}",
                db_failure(
                    exc, statement=query, url=self._target(admin), label="admin query"
                ),
            ) from exc
        return [str(r[0]).strip() for r in rows if r and r[0] is not None]

    def _admin(self, sys_meta: dict[str, str]) -> Admin:
        return Admin(
            host=sys_meta.get("HOST", ""),
            port=sys_meta.get("PORT", "") or DEFAULT_PORT,
            user=sys_meta.get("ADMIN_USER", ""),
            password=sys_meta.get("ADMIN_PASSWORD", ""),
            db=sys_meta.get("DATABASE", "") or DEFAULT_DATABASE,
        )

    def _sys_admin(self, domain_meta: dict[str, str]) -> Admin:
        """The system's admin connection, rebuilt from a domain descriptor, on
        the maintenance database: a database cannot be dropped from a session
        connected to it."""
        return Admin(
            host=domain_meta.get("HOST", ""),
            port=domain_meta.get("PORT", "") or DEFAULT_PORT,
            user=domain_meta.get("SYS_ADMIN_USER", ""),
            password=domain_meta.get("SYS_ADMIN_PASSWORD", ""),
            db=domain_meta.get("SYS_DATABASE", "") or DEFAULT_DATABASE,
        )

    # ---- data plane (the owner's cursor, in the domain's database) --------

    def _owner(self, meta: dict[str, str]) -> Admin:
        return Admin(
            host=meta.get("HOST", ""),
            port=meta.get("PORT", "") or DEFAULT_PORT,
            user=meta.get("USER", ""),
            password=meta.get("PASSWORD", ""),
            db=meta.get("DATABASE", ""),
        )

    def _run_queries(self, owner: Admin, queries: list[str], label: str) -> None:
        """Run `queries`, each one round trip, in one transaction."""
        running = ""
        try:
            with self._conn(
                owner.host, owner.port, owner.db, owner.user, owner.password
            ) as conn:
                conn.autocommit = False
                try:
                    with conn.cursor() as cur:
                        for query in queries:
                            running = query
                            cur.execute(query)
                    conn.commit()
                except BaseException:
                    conn.rollback()
                    raise
                finally:
                    conn.autocommit = True
        except Exception as exc:
            raise TdxError(
                f"SQL error while running {label}: {exc}",
                db_failure(
                    exc, statement=running, url=self._target(owner), label=label
                ),
            ) from exc

    def _drop_tables_sql(self, owner: Admin) -> list[str]:
        tables = self._query_admin(
            owner,
            f"SELECT tablename FROM pg_tables WHERE schemaname = '{SCHEMA}' "
            f"ORDER BY tablename",
        )
        if tables:
            print(f">>> dropping {len(tables)} existing table(s) …")
        return [f'DROP TABLE IF EXISTS {SCHEMA}."{name}" CASCADE' for name in tables]

    def install_schema(
        self, meta: dict[str, str], model: str, *, force: bool = False
    ) -> None:
        owner = self._owner(meta)
        statements = self._drop_tables_sql(owner) if force else []
        print(f">>> creating schema for model '{model}' …")
        statements += split_sql_statements(self.ddl_text(model))
        if self.grants_to_iam_user:
            # A test reads as the access key's user, which owns none of them.
            statements.append(
                f'GRANT SELECT ON ALL TABLES IN SCHEMA {SCHEMA} TO "{meta["DB_USER"]}"'
            )
        self._run_queries(owner, [";\n".join(statements)], "schema")
        print(">>> schema ready")

    def uninstall_schema(self, meta: dict[str, str], model: str) -> None:
        owner = self._owner(meta)
        statements = self._drop_tables_sql(owner)
        if statements:
            self._run_queries(owner, [";\n".join(statements)], "schema")
        print(f">>> model '{model}' removed")

    def load_tables(self, uri: str, tables: list[emit.Table]) -> dict[str, int]:
        from sqlalchemy.engine import make_url

        url = make_url(uri)
        owner = Admin(
            host=url.host or "",
            port=str(url.port or DEFAULT_PORT),
            user=url.username or "",
            password=url.password or "",
            db=url.database or "",
        )
        counts: dict[str, int] = {}
        queries: list[str] = []
        pending: list[str] = []
        size = 0
        for tbl in tables:
            counts[tbl.name] = len(tbl.rows)
            for statement in emit.iter_insert_statements(
                tbl.name,
                tbl.columns,
                tbl.rows,
                batch=self.insert_batch,
                quote=self.sql_quote,
                reserved=self.sql_reserved,
            ):
                if pending and size + len(statement) > LOAD_QUERY_BYTES:
                    queries.append(";\n".join(pending))
                    pending, size = [], 0
                pending.append(statement)
                size += len(statement)
        if pending:
            queries.append(";\n".join(pending))
        if queries:
            print(
                f">>> loading {sum(counts.values())} rows into {len(tables)} tables …"
            )
            self._run_queries(owner, queries, "load")
        return counts

    def _aws(self, service: str, meta: dict[str, str]):
        import boto3

        return boto3.client(
            service,
            region_name=meta.get("REGION") or None,
            aws_access_key_id=meta.get("ACCESS_KEY") or None,
            aws_secret_access_key=meta.get("SECRET_KEY") or None,
        )

    def _staging(self, meta: dict[str, str]) -> S3Store:
        """The staging bucket, reached with the system's access key: one client
        per configuration, so its connection serves every call of the command."""
        config = {k: meta.get(k, "") for k in self._staging_keys()}
        key = tuple(config.values())
        stores = self.__dict__.setdefault("_stores", {})
        if key not in stores:
            store = S3Store()
            store.configure(config)
            stores[key] = store
        return stores[key]

    @staticmethod
    def _staging_keys() -> tuple[str, ...]:
        return ("BUCKET", "REGION", "ACCESS_KEY", "SECRET_KEY")

    # ---- what each deployment says --------------------------------------

    def _iam_credentials(
        self, meta: dict[str, str], db: str, user: str = ""
    ) -> tuple[str, str]:
        """Temporary ``(user, password)`` for database `db`, requested with the
        access key the way a test requests them."""
        raise NotImplementedError

    def _iam_system_meta(self, meta: dict[str, str]) -> dict[str, str]:
        """What a system create learns from the Redshift API with the access
        key, written to the descriptor (and checks the key reaches it)."""
        return {}

    def _deployment_meta(self, sys_meta: dict[str, str]) -> dict[str, str]:
        return {o.name: sys_meta.get(o.name, "") for o in self.deployment_options()}

    def _iam_db_user(self, sys_meta: dict[str, str], login: str) -> str:
        """The database user a domain's IAM sign-in is."""
        raise NotImplementedError

    # ---- system lifecycle (the endpoint is externally owned) ------------

    def complete_plan(self, name: str, meta: dict[str, str]) -> dict[str, str]:
        planned = {opt.name: meta.get(opt.name, "") for opt in self.options()}
        planned["PORT"] = planned["PORT"] or DEFAULT_PORT
        planned["DATABASE"] = (planned["DATABASE"] or DEFAULT_DATABASE).lower()
        planned["COPY_ROLE_ARN"] = planned["COPY_ROLE_ARN"] or DEFAULT_COPY_ROLE
        planned["SYS_PATH"] = squash_slashes(planned["SYS_PATH"]).strip("/")
        planned["DEPLOYMENT"] = self.deployment
        planned["STAGING_URI"] = self._s3_uri(planned, planned["SYS_PATH"])
        planned["STORAGE_OPTIONS"] = json.dumps(
            S3Store().storage_options(planned), sort_keys=True
        )
        planned["LOCATION"] = (
            f"redshift://{planned['HOST']}:{planned['PORT']}/{planned['DATABASE']}"
        )
        # Filled in by the create, once there is a warehouse to ask.
        planned["VERSION"] = ""
        planned["IAM_DB_USER"] = ""
        return planned

    @staticmethod
    def _s3_uri(meta: dict[str, str], path: str) -> str:
        return f"s3://{meta.get('BUCKET', '')}/{path}".rstrip("/")

    def _probe_version(self, meta: dict[str, str]) -> str:
        rows = self._query_admin(self._admin(meta), "SELECT version()")
        said = rows[0] if rows else ""
        found = _VERSION.search(said)
        return found.group(1) if found else said

    def _probe(self, meta: dict[str, str]) -> None:
        self._query_admin(self._admin(meta), "SELECT 1")
        try:
            self._staging(meta).store_status(meta.get("SYS_PATH", ""))
        except Exception as exc:
            raise TdxError(
                f"the access key cannot reach bucket {meta.get('BUCKET', '')}: {exc}"
            ) from exc

    def provision_system(
        self, meta: dict[str, str], *, force: bool = False
    ) -> dict[str, str]:
        self._probe(meta)
        version = self._probe_version(meta)
        return {"VERSION": version, **self._iam_system_meta(meta)}

    def probe_system(self, meta: dict[str, str]) -> tuple[bool, str]:
        try:
            self._probe(meta)
        except TdxError as exc:
            return False, f"cannot reach {self.label}: {exc}"
        return True, (
            f"{self.label} at {meta.get('HOST', '')}:{meta.get('PORT', '')}, "
            f"staging {meta.get('STAGING_URI', '')}"
        )

    # ---- domain lifecycle -------------------------------------------------

    def domain_meta(
        self, sys_meta: dict[str, str], entity_name: str, password: str
    ) -> dict[str, str]:
        db = entity_name.lower()
        login = self._login(db)
        admin = self._admin(sys_meta)
        staging_path = squash_slashes(f"{sys_meta.get('SYS_PATH', '')}/{db}").strip("/")
        meta = {
            "DEPLOYMENT": self.deployment,
            "HOST": admin.host,
            "PORT": admin.port,
            "DATABASE": db,
            "SCHEMA": SCHEMA,
            "USER": login,
            "PASSWORD": password,
            "DB_USER": self._iam_db_user(sys_meta, login),
            **self._deployment_meta(sys_meta),
            "REGION": sys_meta.get("REGION", ""),
            "ACCESS_KEY": sys_meta.get("ACCESS_KEY", ""),
            "SECRET_KEY": sys_meta.get("SECRET_KEY", ""),
            "BUCKET": sys_meta.get("BUCKET", ""),
            "SYS_PATH": sys_meta.get("SYS_PATH", ""),
            "STAGING_PATH": staging_path,
            "STAGING_URI": self._s3_uri(sys_meta, staging_path),
            "STORAGE_OPTIONS": sys_meta.get("STORAGE_OPTIONS", ""),
            "COPY_ROLE_ARN": sys_meta.get("COPY_ROLE_ARN", "") or DEFAULT_COPY_ROLE,
            "VERSION": sys_meta.get("VERSION", ""),
            "SQLALCHEMY_URI": self.sqlalchemy_url(
                admin.host, admin.port, db=db, user=login, password=password
            ),
            "URI": self.sqlalchemy_url(admin.host, admin.port, db=db),
            "SYS_ADMIN_USER": admin.user,
            "SYS_ADMIN_PASSWORD": admin.password,
            "SYS_DATABASE": admin.db,
        }
        return meta

    def sqlalchemy_url(
        self, host: str, port: str, db: str = "", user: str = "", password: str = ""
    ) -> str:
        from urllib.parse import quote

        creds = f"{quote(user, safe='')}:{quote(password, safe='')}@" if user else ""
        return f"{self.driver}://{creds}{host}:{port}/{db}?sslmode=require"

    def create_domain_sql(self, db: str, user: str, password: str) -> list[str]:
        return [
            f"CREATE USER \"{user}\" PASSWORD '{password}'",
            f'CREATE DATABASE "{db}" WITH OWNER "{user}"',
        ]

    def own_schema_sql(self, user: str) -> list[str]:
        """Run inside the new database: its owner owns the schema too, so it
        creates, alters and drops there whatever the database's defaults are."""
        return [f'ALTER SCHEMA {SCHEMA} OWNER TO "{user}"']

    def iam_grant_sql(self, db: str, iam_user: str) -> tuple[list[str], list[str]]:
        """``(on the maintenance database, inside the domain's)``: what the
        access key's database user is granted when it is not the owner."""
        return [], []

    def _databases(self, admin: Admin) -> list[str]:
        key = (admin.host, str(admin.port))
        if self._listed is not None and key in self._listed:
            return self._listed[key]
        names = self._query_admin(
            admin, "SELECT datname FROM pg_database ORDER BY datname"
        )
        self._listed = {key: names}
        return names

    def _do_list(self, admin: Admin) -> list[str]:
        own = (admin.db or DEFAULT_DATABASE).lower()
        return [
            n
            for n in self._databases(admin)
            if n.lower() not in self.system_schemas and n.lower() != own
        ]

    def _do_delete(self, admin: Admin, name: str) -> None:
        # Redshift's DROP DATABASE has no IF EXISTS; FORCE ends the sessions a
        # test left open on it first.
        db = name.lower()
        statements = []
        if db in {d.lower() for d in self._databases(admin)}:
            statements.append(f'DROP DATABASE "{db}" FORCE')
        statements.append(f'DROP USER IF EXISTS "{self._login(db)}"')
        self._forget(db)
        self._run_admin(admin, statements)

    def provision_domain(
        self,
        sys_meta: dict[str, str],
        entity_name: str,
        domain_meta: dict[str, str],
        *,
        force: bool = False,
    ) -> None:
        try:
            self._provision_domain(sys_meta, entity_name, domain_meta, force=force)
        finally:
            # The listing served the name `domain create` picked and this
            # check, and nothing after them.
            self._listed = None

    def _provision_domain(
        self,
        sys_meta: dict[str, str],
        entity_name: str,
        domain_meta: dict[str, str],
        *,
        force: bool,
    ) -> None:
        db = entity_name.lower()
        validate_name(db, label=self.domain_word)
        admin = self._admin(sys_meta)
        if db == admin.db or db in self.system_schemas:
            raise TdxError(f"'{db}' is {self.label}'s own database, never a domain")
        exists = db in {d.lower() for d in self._databases(admin)}
        if exists and not force:
            raise TdxError(f"database '{db}' already exists (use --force)")
        staging = self._staging(sys_meta)
        path = domain_meta["STAGING_PATH"]
        if staging.store_exists(path):
            if not force:
                raise TdxError(
                    f"staging path has objects: s3://{sys_meta.get('BUCKET', '')}/"
                    f"{path} (use --force to clear)"
                )
            staging.store_clear(path)
        if force:
            self._do_delete(admin, db)
        user = domain_meta["USER"]
        self._run_admin(
            admin, self.create_domain_sql(db, user, domain_meta["PASSWORD"])
        )
        in_db = replace(admin, db=db)
        # Neither needs the other, and each is mostly a wait for a connection:
        # the admin inside the new database, and the access key's credentials
        # and its own sign-in there.
        with ThreadPoolExecutor(max_workers=2) as both:
            schema = both.submit(self._run_admin, in_db, self.own_schema_sql(user))
            signed_in = both.submit(self._iam_connect, domain_meta)
            schema.result()
            conn, iam_user = signed_in.result()
        self._grant_and_check_iam(domain_meta, admin, in_db, conn, iam_user)

    def _iam_connect(self, domain_meta: dict[str, str]) -> tuple[object, str]:
        """Sign in to the domain's database with the access key, as a test
        would: ``(connection, the user the credentials name)``."""
        db = domain_meta["DATABASE"]
        try:
            user, password = self._iam_credentials(domain_meta, db, domain_meta["USER"])
        except Exception as exc:
            raise TdxError(
                f"{self.label}: the access key cannot get database credentials "
                f"for {db}: {exc}"
            ) from exc
        try:
            with self._conn(
                domain_meta.get("HOST", ""),
                domain_meta.get("PORT", ""),
                db,
                user,
                password,
            ) as conn:
                return conn, user
        except Exception as exc:
            raise TdxError(
                f"{self.label}: the access key's database user {user} cannot sign "
                f"in to {db}: {exc}",
                db_failure(exc, url=self._iam_target(domain_meta, user), label="IAM"),
            ) from exc

    @staticmethod
    def _iam_target(domain_meta: dict[str, str], user: str) -> str:
        host, db = domain_meta.get("HOST", ""), domain_meta["DATABASE"]
        return f"redshift://{user}@{host}/{db}"

    def _grant_and_check_iam(
        self,
        domain_meta: dict[str, str],
        admin: Admin,
        in_db: Admin,
        conn,
        user: str,
    ) -> None:
        """Grant the access key's user what the owner has when it is another
        user, and prove it can work: a table created, filled, altered and
        dropped, and a temporary one -- in one transaction, rolled back, so
        nothing is left and nothing waits on a commit."""
        db = domain_meta["DATABASE"]
        running = ""
        try:
            if self.grants_to_iam_user:
                # Signing in is what creates a serverless IAM user, so the
                # grants that name it follow; they hold for this session too.
                with conn.cursor() as cur:
                    running = "SELECT current_user"
                    cur.execute(running)
                    current = str(cur.fetchone()[0]).strip()
                outside, inside = self.iam_grant_sql(db, current)
                if outside:
                    self._run_admin(admin, outside)
                if inside:
                    self._run_admin(in_db, inside)
            conn.autocommit = False
            try:
                with conn.cursor() as cur:
                    # One round trip: the statements go as one query, and the
                    # server names the one it refused.
                    running = ";\n".join(self.iam_probe_sql())
                    cur.execute(running)
            finally:
                conn.rollback()
                conn.autocommit = True
        except TdxError:
            raise
        except Exception as exc:
            raise TdxError(
                f"{self.label}: the access key's database user {user} cannot work "
                f"in {db}.{SCHEMA}: {exc}",
                db_failure(
                    exc,
                    statement=running,
                    url=self._iam_target(domain_meta, user),
                    label="IAM check",
                ),
            ) from exc

    def iam_probe_sql(self) -> list[str]:
        """What a test does in the schema, as the access key's database user."""
        return [
            f"CREATE TABLE {SCHEMA}.{PROBE_TABLE} (id INT)",
            f"INSERT INTO {SCHEMA}.{PROBE_TABLE} VALUES (1)",
            f"UPDATE {SCHEMA}.{PROBE_TABLE} SET id = 2",
            f"DELETE FROM {SCHEMA}.{PROBE_TABLE}",
            f"ALTER TABLE {SCHEMA}.{PROBE_TABLE} ADD COLUMN v VARCHAR(8)",
            f"DROP TABLE {SCHEMA}.{PROBE_TABLE}",
            f"CREATE TEMP TABLE {PROBE_TABLE} (id INT)",
        ]

    def destroy_domain(self, domain_meta: dict[str, str]) -> None:
        self._do_delete(self._sys_admin(domain_meta), domain_meta["DATABASE"])
        self._staging(domain_meta).store_clear(domain_meta["STAGING_PATH"])

    def domain_status(self, domain_meta: dict[str, str]) -> tuple[bool, str]:
        owner = Admin(
            host=domain_meta.get("HOST", ""),
            port=domain_meta.get("PORT", ""),
            user=domain_meta.get("USER", ""),
            password=domain_meta.get("PASSWORD", ""),
            db=domain_meta.get("DATABASE", ""),
        )
        try:
            self._query_admin(owner, "SELECT 1")
        except TdxError as exc:
            return False, f"cannot reach {self.label}: {exc}"
        return True, (
            f"{self.label} database {owner.db} at {owner.host}:{owner.port}, "
            f"staging {domain_meta.get('STAGING_URI', '')}"
        )

    def list_domain_entities(self, sys_meta: dict[str, str]) -> list[str]:
        """The databases but the system's own, and the prefixes under the
        staging root (one a failed create left without a database too)."""
        with ThreadPoolExecutor(max_workers=2) as both:
            databases = both.submit(self._do_list, self._admin(sys_meta))
            prefixes = both.submit(
                self._staging(sys_meta).store_children, sys_meta["SYS_PATH"]
            )
            return sorted({*databases.result(), *prefixes.result()})

    def purge_domain_entity(self, sys_meta: dict[str, str], name: str) -> None:
        admin = self._admin(sys_meta)
        db = name.lower()
        if db == admin.db or db in self.system_schemas:
            raise TdxError(f"refusing to purge {self.label}'s own database '{name}'")
        self._do_delete(admin, db)
        root = sys_meta.get("SYS_PATH", "")
        self._staging(sys_meta).store_clear(squash_slashes(f"{root}/{name}").strip("/"))
