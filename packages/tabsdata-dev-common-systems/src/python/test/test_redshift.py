#
# Copyright 2026 Tabsdata Inc.
#

"""redshiftprovisioned and redshiftserverless: a domain is a database owned by a
user of its name, its schema owned by that user, a staging prefix, and the
system's access key -- signed in with at the end of a create, so a policy or a
grant that does not work fails there. The warehouse, S3 and the Redshift APIs
are fakes: no test reaches AWS."""

import json
import re

import pytest
from tabsdata_dev.common.systems import emit, systems
from tabsdata_dev.common.systems.errors import TdxError
from tabsdata_dev.common.systems.systems._common.hosting.container.ports import (
    system_port_range,
)

TYPES = ("redshiftprovisioned", "redshiftserverless")
IAM_USER = "IAM:tabsdata-dev-redshift"

CONFIG = {
    "HOST": "wh.example.eu-west-1.redshift.amazonaws.com",
    "PORT": "",
    "DATABASE": "",
    "ADMIN_USER": "admin",
    "ADMIN_PASSWORD": "Adm1n-pw",
    "REGION": "eu-west-1",
    "ACCESS_KEY": "ak",
    "SECRET_KEY": "sk",
    "BUCKET": "bkt",
    "SYS_PATH": "/tdd//rs/",
    "COPY_ROLE_ARN": "",
    "CLUSTER_ID": "tdd-rs",
    "WORKGROUP": "tdd-wg",
}


class Warehouse:
    """Databases and users, and every statement run, as (database, user, sql)."""

    def __init__(self, dbs=("dev",), users=("admin",)):
        self.dbs = set(dbs)
        self.users = set(users)
        self.ran = []
        self.connects = []
        self.closed = 0
        self.trips = 0
        self.tables = []

    def connect(self, host, port, db, user, password):
        self.connects.append((db, user))
        return _Conn(self, db, user)


class _Conn:
    def __init__(self, wh, db, user):
        if db not in wh.dbs:
            raise RuntimeError(f'database "{db}" does not exist')
        self.wh, self.db, self.user = wh, db, user
        if user.startswith("IAM:") and user != IAM_USER:
            self.user = user[4:]  # GetClusterCredentials' IAM:<user> is <user>
        elif user == IAM_USER:
            wh.users.add(user)  # created at its first sign-in
        self.autocommit = True
        self.closed = 0

    def cursor(self):
        return _Cursor(self)

    def rollback(self):
        self.wh.ran.append((self.db, self.user, "ROLLBACK"))

    def commit(self):
        self.wh.ran.append((self.db, self.user, "COMMIT"))

    def close(self):
        self.closed = 1
        self.wh.closed += 1


class _Cursor:
    def __init__(self, conn):
        self.conn, self.rows = conn, []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql):
        # A multi-statement query is one round trip, run statement by statement.
        wh = self.conn.wh
        wh.trips += 1
        for part in sql.split(";\n"):
            self._one(part)

    def _one(self, sql):
        wh = self.conn.wh
        if not self.conn.autocommit and not any(
            u == self.conn.user and s == "BEGIN" for _, u, s in wh.ran[-20:]
        ):
            wh.ran.append((self.conn.db, self.conn.user, "BEGIN"))
        wh.ran.append((self.conn.db, self.conn.user, sql))
        if m := re.match(r'CREATE USER "([^"]+)"', sql):
            wh.users.add(m[1])
        elif m := re.match(r'CREATE DATABASE "([^"]+)"', sql):
            wh.dbs.add(m[1])
        elif m := re.match(r'DROP DATABASE "([^"]+)" FORCE', sql):
            wh.dbs.remove(m[1])
        elif m := re.match(r'DROP USER IF EXISTS "([^"]+)"', sql):
            wh.users.discard(m[1])
        elif sql.startswith("SELECT datname"):
            self.rows = [(d,) for d in sorted(wh.dbs)]
        elif sql == "SELECT version()":
            self.rows = [
                ("PostgreSQL 8.0.2 on i686-pc-linux-gnu, Redshift 1.0.123456",)
            ]
        elif sql == "SELECT current_user":
            self.rows = [(self.conn.user,)]
        elif sql.startswith("SELECT tablename"):
            self.rows = [(t,) for t in wh.tables]
        elif "refused" in sql:
            raise RuntimeError("the warehouse refused it")
        else:
            self.rows = [(1,)]

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0]


class Staging:
    def __init__(self, prefixes=()):
        self.prefixes = set(prefixes)
        self.cleared = []

    def store_status(self, root):
        pass

    def store_exists(self, dest):
        return dest in self.prefixes

    def store_clear(self, dest):
        self.cleared.append(dest)
        self.prefixes.discard(dest)

    def store_children(self, root):
        return sorted(p.split("/")[-1] for p in self.prefixes)


class Aws:
    """Both Redshift APIs; records what was asked."""

    def __init__(self, address=CONFIG["HOST"]):
        self.address = address
        self.calls = []

    def get_cluster_credentials(self, **kw):
        self.calls.append(("get_cluster_credentials", kw))
        return {"DbUser": f"IAM:{kw['DbUser']}", "DbPassword": "tmp"}

    def describe_clusters(self, **kw):
        self.calls.append(("describe_clusters", kw))
        return {"Clusters": [{"Endpoint": {"Address": self.address}}]}

    def get_credentials(self, **kw):
        self.calls.append(("get_credentials", kw))
        return {"dbUser": IAM_USER, "dbPassword": "tmp"}


def _backend(slug, wh=None, staging=None, aws=None, **config):
    backend = systems.get(slug)
    wh = wh or Warehouse()
    staging = staging or Staging()
    aws = aws or Aws()
    backend._connect = wh.connect
    backend._staging = lambda meta: staging
    backend._aws = lambda service, meta: aws
    meta = backend.plan_system("rs", {**CONFIG, **config})
    return backend, meta, wh, staging, aws


@pytest.mark.parametrize("slug", TYPES)
def test_a_managed_sql_database_that_holds_employees_and_takes_no_changes(slug):
    cls = systems.get_class(slug)
    assert (cls.hosting, cls.nature, cls.domain_word) == (
        "managed",
        "sql_database",
        "database",
    )
    assert cls.supports_models and cls.supports_data
    assert not (cls.supports_changes or cls.supports_trx_modes)
    assert cls.supports_purge and cls.lowercase_names
    assert systems.get(slug).available_models() == ["employees"]


def test_each_type_owns_a_port_slot_at_the_end():
    assert system_port_range("redshiftprovisioned") == (23700, 23799)
    assert system_port_range("redshiftserverless") == (23800, 23899)


@pytest.mark.parametrize(
    ("slug", "own", "other"),
    [
        ("redshiftprovisioned", "CLUSTER_ID", "WORKGROUP"),
        ("redshiftserverless", "WORKGROUP", "CLUSTER_ID"),
    ],
)
def test_the_system_plan_fills_the_defaults_and_names_its_deployment(slug, own, other):
    _, meta, _, _, _ = _backend(slug)
    assert meta["PORT"] == "5439" and meta["DATABASE"] == "dev"
    assert meta["COPY_ROLE_ARN"] == "default"
    assert meta["SYS_PATH"] == "tdd/rs"
    assert meta["STAGING_URI"] == "s3://bkt/tdd/rs"
    assert meta["DEPLOYMENT"] == slug.removeprefix("redshift")
    assert own in meta and other not in meta
    assert json.loads(meta["STORAGE_OPTIONS"]) == {
        "aws_access_key_id": "ak",
        "aws_secret_access_key": "sk",
        "aws_region": "eu-west-1",
    }


def test_a_provisioned_create_checks_the_cluster_is_the_host():
    backend, meta, _, _, aws = _backend("redshiftprovisioned")
    assert backend.provision_system(meta) == {"VERSION": "1.0.123456"}
    assert aws.calls == [("describe_clusters", {"ClusterIdentifier": "tdd-rs"})]
    backend, meta, _, _, _ = _backend("redshiftprovisioned", aws=Aws("elsewhere"))
    with pytest.raises(TdxError, match="endpoint is elsewhere"):
        backend.provision_system(meta)


def test_a_serverless_create_records_the_access_keys_database_user():
    backend, meta, _, _, aws = _backend("redshiftserverless")
    assert backend.provision_system(meta) == {
        "VERSION": "1.0.123456",
        "IAM_DB_USER": IAM_USER,
    }
    assert aws.calls == [
        ("get_credentials", {"workgroupName": "tdd-wg", "durationSeconds": 900})
    ]


def _domain(slug, name="d_me_0_rs1", **kw):
    backend, meta, wh, staging, aws = _backend(slug, **kw)
    meta.update(backend.provision_system(meta))
    dmeta = backend.domain_meta(meta, name, "Pw-1234abcd")
    return backend, meta, dmeta, wh, staging, aws


@pytest.mark.parametrize("slug", TYPES)
def test_the_domain_descriptor_is_everything_a_test_needs(slug):
    _, _, dmeta, _, _, _ = _domain(slug)
    assert dmeta["HOST"] == CONFIG["HOST"] and dmeta["PORT"] == "5439"
    assert dmeta["DATABASE"] == "d_me_0_rs1" and dmeta["SCHEMA"] == "public"
    assert dmeta["USER"] == "d_me_0_rs1" and dmeta["PASSWORD"] == "Pw-1234abcd"
    assert (dmeta["ACCESS_KEY"], dmeta["SECRET_KEY"]) == ("ak", "sk")
    assert (dmeta["BUCKET"], dmeta["REGION"]) == ("bkt", "eu-west-1")
    assert dmeta["STAGING_PATH"] == "tdd/rs/d_me_0_rs1"
    assert dmeta["STAGING_URI"] == "s3://bkt/tdd/rs/d_me_0_rs1"
    assert dmeta["COPY_ROLE_ARN"] == "default"
    assert dmeta["SQLALCHEMY_URI"].endswith(":5439/d_me_0_rs1?sslmode=require")
    assert "Pw-1234abcd" not in dmeta["URI"]
    if slug == "redshiftprovisioned":
        assert dmeta["CLUSTER_ID"] == "tdd-rs" and dmeta["DB_USER"] == "d_me_0_rs1"
    else:
        assert dmeta["WORKGROUP"] == "tdd-wg" and dmeta["DB_USER"] == IAM_USER


def test_names_are_lower_case_as_redshift_folds_them():
    _, _, dmeta, _, _, _ = _domain("redshiftprovisioned", name="D_Me_0_RS1")
    assert dmeta["DATABASE"] == dmeta["USER"] == "d_me_0_rs1"


def test_a_provisioned_domain_is_a_database_and_schema_its_owner_owns():
    backend, meta, dmeta, wh, _, aws = _domain("redshiftprovisioned")
    backend.provision_domain(meta, "d_me_0_rs1", dmeta)
    db = "d_me_0_rs1"
    assert {db} <= wh.dbs and {db} <= wh.users
    admin = [sql for d, u, sql in wh.ran if u == "admin" and d == "dev"]
    assert "CREATE USER \"d_me_0_rs1\" PASSWORD 'Pw-1234abcd'" in admin
    assert f'CREATE DATABASE "{db}" WITH OWNER "{db}"' in admin
    # an owner is granted nothing: it has it all
    assert not any(sql.startswith("GRANT") for _, _, sql in wh.ran)
    inside = [sql for d, u, sql in wh.ran if u == "admin" and d == db]
    assert inside == [f'ALTER SCHEMA public OWNER TO "{db}"']
    # the key asks for the domain's own user, and that user does the work
    assert (
        "get_cluster_credentials",
        {
            "DbUser": db,
            "DbName": db,
            "ClusterIdentifier": "tdd-rs",
            "DurationSeconds": 900,
            "AutoCreate": False,
        },
    ) in aws.calls
    probed = [sql for d, u, sql in wh.ran if u == db]
    # one transaction, rolled back: nothing is left and nothing waits on a commit
    assert probed[0] == "BEGIN" and probed[-1] == "ROLLBACK"
    assert "CREATE TABLE public.tdd_iam_probe (id INT)" in probed
    assert "DROP TABLE public.tdd_iam_probe" in probed
    assert "SELECT current_user" not in probed  # the owner needs no grant
    assert not any("GRANT" in sql and "IAM:" in sql for _, _, sql in wh.ran)


def test_a_serverless_domain_grants_the_access_keys_user_after_its_first_sign_in():
    backend, meta, dmeta, wh, _, aws = _domain("redshiftserverless")
    backend.provision_domain(meta, "d_me_0_rs1", dmeta)
    db = "d_me_0_rs1"
    assert (
        "get_credentials",
        {"workgroupName": "tdd-wg", "durationSeconds": 900, "dbName": db},
    ) in aws.calls
    iam = [i for i, (_, u, _) in enumerate(wh.ran) if u == IAM_USER]
    grant_db = wh.ran.index(
        ("dev", "admin", f'GRANT ALL ON DATABASE "{db}" TO "{IAM_USER}"')
    )
    grant_schema = wh.ran.index(
        (db, "admin", f'GRANT ALL ON SCHEMA public TO "{IAM_USER}"')
    )
    assert iam[0] < grant_db < grant_schema < iam[-1]
    assert any(u == IAM_USER and sql.startswith("CREATE TABLE") for _, u, sql in wh.ran)


def test_an_existing_database_or_staged_prefix_is_refused_unless_forced():
    db = "d_me_0_rs1"
    backend, meta, dmeta, wh, staging, _ = _domain(
        "redshiftprovisioned", wh=Warehouse(dbs=("dev", db), users=("admin", db))
    )
    with pytest.raises(TdxError, match="already exists"):
        backend.provision_domain(meta, db, dmeta)
    staging.prefixes.add(dmeta["STAGING_PATH"])
    wh.dbs.remove(db)
    with pytest.raises(TdxError, match="staging path has objects"):
        backend.provision_domain(meta, db, dmeta)
    wh.dbs.add(db)
    backend.provision_domain(meta, db, dmeta, force=True)
    assert staging.cleared == [dmeta["STAGING_PATH"]]
    assert ("dev", "admin", f'DROP DATABASE "{db}" FORCE') in wh.ran
    assert db in wh.dbs


def test_the_systems_own_database_is_never_a_domain():
    backend, meta, _, _, _, _ = _domain(
        "redshiftprovisioned", wh=Warehouse(dbs=("dev", "padb_harvest", "mine"))
    )
    assert backend.list_domain_entities(meta) == ["mine"]
    with pytest.raises(TdxError, match="own database"):
        backend.purge_domain_entity(meta, "dev")
    with pytest.raises(TdxError, match="own database"):
        backend.provision_domain(meta, "dev", backend.domain_meta(meta, "dev", "p"))


def test_a_failing_iam_sign_in_fails_the_create():
    class NoKey(Aws):
        def get_cluster_credentials(self, **kw):
            raise RuntimeError("AccessDenied")

    backend, meta, dmeta, _, _, _ = _domain("redshiftprovisioned", aws=NoKey())
    with pytest.raises(TdxError, match="cannot get database credentials.*AccessDenied"):
        backend.provision_domain(meta, "d_me_0_rs1", dmeta)


@pytest.mark.parametrize("slug", TYPES)
def test_destroy_drops_the_database_its_owner_and_the_staged_prefix(slug):
    backend, meta, dmeta, wh, staging, _ = _domain(slug)
    db = "d_me_0_rs1"
    backend.provision_domain(meta, db, dmeta)
    backend.destroy_domain(dmeta)
    assert db not in wh.dbs and db not in wh.users
    assert staging.cleared == [dmeta["STAGING_PATH"]]
    backend.destroy_domain(dmeta)  # gone is fine
    assert ("dev", "admin", f'DROP DATABASE "{db}" FORCE') in wh.ran
    if slug == "redshiftserverless":
        assert IAM_USER in wh.users  # the system's, not the domain's


def test_purge_drops_a_database_and_a_prefix_left_alone():
    backend, meta, _, wh, staging, _ = _domain(
        "redshiftserverless",
        wh=Warehouse(dbs=("dev", "d_a"), users=("admin", "d_a")),
        staging=Staging({"tdd/rs/d_b"}),
    )
    assert backend.list_domain_entities(meta) == ["d_a", "d_b"]
    backend.purge_domain_entity(meta, "d_a")
    backend.purge_domain_entity(meta, "d_b")
    assert wh.dbs == {"dev"} and "d_a" not in wh.users
    assert staging.cleared == ["tdd/rs/d_a", "tdd/rs/d_b"]


@pytest.mark.parametrize("slug", TYPES)
def test_a_create_reuses_the_listings_connection_and_keeps_round_trips_few(slug):
    """Round trips are what a create spends its time on: the listing `domain
    create` made shares the maintenance database's connection and serves the
    existence check, one connection more inside the database, one as the
    access key, whose seven checks go as one query. All closed at the end."""
    backend, meta, dmeta, wh, _, _ = _domain(slug)
    backend.close_connections()
    wh.connects.clear()
    backend.list_domain_entities(meta)  # what domain create does first
    trips = wh.trips
    backend.provision_domain(meta, "d_me_0_rs1", dmeta)
    iam = "IAM:d_me_0_rs1" if slug == "redshiftprovisioned" else IAM_USER
    # the last two side by side, in either order
    assert wh.connects[0] == ("dev", "admin")
    assert sorted(wh.connects[1:]) == sorted(
        [("d_me_0_rs1", "admin"), ("d_me_0_rs1", iam)]
    )
    # CREATE USER, CREATE DATABASE, the schema, the probe; serverless adds
    # current_user and its two grants
    assert wh.trips - trips == (4 if slug == "redshiftprovisioned" else 7)
    closed = wh.closed
    backend.close_connections()
    assert wh.closed - closed == 3


def test_destroy_drops_the_pooled_connection_to_the_database_it_drops():
    backend, meta, dmeta, wh, _, _ = _domain("redshiftprovisioned")
    backend.provision_domain(meta, "d_me_0_rs1", dmeta)
    closed = wh.closed
    wh.connects.clear()
    backend.destroy_domain(dmeta)
    assert wh.connects == []  # the maintenance database's connection, still open
    assert wh.closed - closed == 2  # the admin's and the key's inside the database
    assert "d_me_0_rs1" not in wh.dbs


def _loaded_domain(slug):
    backend, _, dmeta, wh, _, _ = _domain(slug)
    wh.dbs.add("d_me_0_rs1")
    wh.ran.clear()
    wh.connects.clear()
    wh.trips = 0
    return backend, dmeta, wh


@pytest.mark.parametrize("slug", TYPES)
def test_a_model_is_installed_as_the_owner_in_one_query_and_one_transaction(
    slug, capsys
):
    backend, dmeta, wh = _loaded_domain(slug)
    backend.install_schema(dmeta, "employees")
    assert wh.connects == [("d_me_0_rs1", "d_me_0_rs1")] and wh.trips == 1
    ran = [sql for _, _, sql in wh.ran]
    assert ran[0] == "BEGIN" and ran[-1] == "COMMIT"
    created = [s for s in ran if "CREATE TABLE " in s]
    assert len(created) == 7 and "CREATE TABLE xp_sentinel (" in created[-1]
    grants = [s for s in ran if s.startswith("GRANT ")]
    # Serverless reads as the access key's user, which owns no table.
    assert grants == (
        [f'GRANT SELECT ON ALL TABLES IN SCHEMA public TO "{IAM_USER}"']
        if slug == "redshiftserverless"
        else []
    )
    capsys.readouterr()


def test_a_forced_install_and_an_uninstall_drop_the_tables_there(capsys):
    backend, dmeta, wh = _loaded_domain("redshiftprovisioned")
    wh.tables = ["old", "Odd"]
    backend.install_schema(dmeta, "employees", force=True)
    ran = [sql for _, _, sql in wh.ran]
    drops = [s for s in ran if s.startswith("DROP TABLE")]
    assert drops == [
        'DROP TABLE IF EXISTS public."old" CASCADE',
        'DROP TABLE IF EXISTS public."Odd" CASCADE',
    ]
    assert ran.index(drops[-1]) < ran.index(next(s for s in ran if "CREATE" in s))

    wh.ran.clear()
    backend.uninstall_schema(dmeta, "employees")
    assert [s for _, _, s in wh.ran if s.startswith("DROP TABLE")] == drops
    wh.ran.clear()
    wh.tables = []
    backend.uninstall_schema(dmeta, "employees")
    assert not [s for _, _, s in wh.ran if s not in ("BEGIN",) and "SELECT" not in s]
    capsys.readouterr()


def test_a_load_is_one_transaction_of_few_round_trips(monkeypatch, capsys):
    from tabsdata_dev.common.systems.systems.redshift import backend as module

    backend, dmeta, wh = _loaded_domain("redshiftprovisioned")
    backend.insert_batch = 2
    table = emit.Table(
        "t",
        [emit.Column("id", "int"), emit.Column("name", "varchar(8)")],
        [{"id": n, "name": f"n{n}"} for n in range(6)],
    )
    empty = emit.Table("e", [emit.Column("id", "int")], [])
    with backend.data_plane_uri(dmeta) as uri:
        assert backend.load_tables(uri, [table, empty]) == {"t": 6, "e": 0}
    assert wh.connects == [("d_me_0_rs1", "d_me_0_rs1")] and wh.trips == 1
    inserts = [s for _, _, s in wh.ran if s.startswith("INSERT")]
    assert inserts[0] == "INSERT INTO t (id,name) VALUES (0,'n0'),(1,'n1')"
    assert len(inserts) == 3
    assert [s for _, _, s in wh.ran][-1] == "COMMIT"

    # Past the size of one query, the statements go in more of them.
    wh.trips = 0
    monkeypatch.setattr(module, "LOAD_QUERY_BYTES", 60)
    with backend.data_plane_uri(dmeta) as uri:
        backend.load_tables(uri, [table])
    assert wh.trips == 3
    capsys.readouterr()


def test_a_refused_load_is_rolled_back_and_names_the_statement(capsys):
    backend, dmeta, wh = _loaded_domain("redshiftprovisioned")
    table = emit.Table("t", [emit.Column("name", "varchar(8)")], [{"name": "refused"}])
    with (
        backend.data_plane_uri(dmeta) as uri,
        pytest.raises(TdxError, match="load: the warehouse refused it") as caught,
    ):
        backend.load_tables(uri, [table])
    assert [s for _, _, s in wh.ran][-1] == "ROLLBACK"
    assert "INSERT INTO t" in caught.value.details
    capsys.readouterr()
