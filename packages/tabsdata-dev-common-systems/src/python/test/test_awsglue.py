#
# Copyright 2026 Tabsdata Inc.
#

"""awsglue: an S3 bucket plus its region's Glue catalog. The descriptors carry
the pyiceberg catalog definition, a domain is a Glue database located at its
prefix, and nothing outside the system's root is ever listed or dropped. Glue and
S3 are fakes: no test reaches AWS."""

import json
import types

import pytest
from tabsdata_dev.common.systems import systems
from tabsdata_dev.common.systems.errors import TdxError
from tabsdata_dev.common.systems.systems._common.hosting.container.ports import (
    system_port_range,
)
from tabsdata_dev.common.systems.systems.awsglue.backend import glue_database

CONFIG = {
    "BUCKET": "bkt",
    "REGION": "eu-west-1",
    "ACCESS_KEY": "ak",
    "SECRET_KEY": "sk",
    "SYS_PATH": "/root//glue/",
    "CATALOG_ID": "",
}


class _NotFound(Exception):
    pass


class _Pages:
    def __init__(self, pages):
        self._pages = pages

    def paginate(self, **kwargs):
        return self._pages(**kwargs)


class FakeGlue:
    """Databases {name: (location, [tables])}; records the calls that change it."""

    exceptions = types.SimpleNamespace(EntityNotFoundException=_NotFound)

    def __init__(self, dbs=None):
        self.dbs = {k: (loc, list(t)) for k, (loc, t) in (dbs or {}).items()}
        self.calls = []

    def get_database(self, Name, **kw):
        if Name not in self.dbs:
            raise _NotFound(Name)
        return {"Database": {"Name": Name, "LocationUri": self.dbs[Name][0]}}

    def get_databases(self, **kw):
        return {"DatabaseList": [{"Name": n} for n in self.dbs]}

    def get_paginator(self, op):
        if op == "get_databases":
            return _Pages(
                lambda **kw: [
                    {
                        "DatabaseList": [
                            {"Name": n, "LocationUri": loc}
                            for n, (loc, _) in self.dbs.items()
                        ]
                    }
                ]
            )
        return _Pages(
            lambda DatabaseName, **kw: [
                {"TableList": [{"Name": t} for t in self.dbs[DatabaseName][1]]}
            ]
        )

    def batch_delete_table(self, DatabaseName, TablesToDelete, **kw):
        self.calls.append(("drop_tables", DatabaseName, tuple(TablesToDelete)))
        tables = self.dbs[DatabaseName][1]
        for t in TablesToDelete:
            tables.remove(t)
        return {"Errors": []}

    def delete_database(self, Name, **kw):
        self.calls.append(("drop_db", Name))
        del self.dbs[Name]

    def create_database(self, DatabaseInput, **kw):
        self.calls.append(("create_db", DatabaseInput["Name"], kw))
        self.dbs[DatabaseInput["Name"]] = (DatabaseInput["LocationUri"], [])


def _backend(glue=None, **config):
    backend = systems.get("awsglue")
    meta = backend.plan_system("glue", {**CONFIG, **config})
    backend.__dict__["_glue"] = glue or FakeGlue()
    cleared = []
    backend.store_exists = lambda dest: False
    backend.store_status = lambda root: None
    backend.store_clear = cleared.append
    backend.store_children = lambda root: []
    return backend, meta, cleared


def test_awsglue_is_a_remote_object_store_that_holds_no_models():
    cls = systems.get_class("awsglue")
    assert (cls.hosting, cls.nature, cls.domain_word) == (
        "remote",
        "object_store",
        "database",
    )
    assert not (cls.supports_models or cls.supports_data or cls.supports_changes)
    assert cls.supports_purge
    assert system_port_range("awsglue") == (23500, 23599)


def test_the_system_descriptor_carries_the_1x_catalog_definition():
    _, meta, _ = _backend()
    assert meta["LOCATION"] == "s3://bkt/root/glue"
    assert json.loads(meta["CATALOG_DEFINITION"]) == {
        "name": "default",
        "type": "glue",
        "client.region": "eu-west-1",
        "client.access-key-id": "ak",
        "client.secret-access-key": "sk",
        "s3.region": "eu-west-1",
        "s3.access-key-id": "ak",
        "s3.secret-access-key": "sk",
    }
    assert json.loads(meta["STORAGE_OPTIONS"])["aws_region"] == "eu-west-1"


def test_blank_keys_leave_the_credential_chain_and_a_catalog_id_is_kept():
    _, meta, _ = _backend(ACCESS_KEY="", SECRET_KEY="", CATALOG_ID="123456789012")
    definition = json.loads(meta["CATALOG_DEFINITION"])
    assert "client.access-key-id" not in definition
    assert "s3.secret-access-key" not in definition
    assert definition["glue.id"] == "123456789012"


def test_a_domain_is_a_glue_database_located_at_its_prefix():
    glue = FakeGlue()
    backend, meta, _ = _backend(glue)
    domain = backend.domain_meta(meta, "d_Me-1_b2_dom", "")
    assert domain["GLUE_DATABASE"] == "d_me_1_b2_dom"
    assert (
        domain["TABLE_LOCATION"] == domain["URI"] == "s3://bkt/root/glue/d_Me-1_b2_dom"
    )
    assert domain["CATALOG_DEFINITION"] == meta["CATALOG_DEFINITION"]
    backend.provision_domain(meta, "d_Me-1_b2_dom", domain)
    assert glue.dbs == {"d_me_1_b2_dom": ("s3://bkt/root/glue/d_Me-1_b2_dom", [])}
    assert backend.domain_status(domain)[0]


def test_an_existing_database_is_refused_unless_forced_then_replaced():
    loc = "s3://bkt/root/glue/dom"
    glue = FakeGlue({"dom": (loc, ["t1", "t2"])})
    backend, meta, _ = _backend(glue)
    domain = backend.domain_meta(meta, "dom", "")
    with pytest.raises(TdxError, match="already exists"):
        backend.provision_domain(meta, "dom", domain)
    backend.provision_domain(meta, "dom", domain, force=True)
    assert ("drop_tables", "dom", ("t1", "t2")) in glue.calls
    assert glue.dbs == {"dom": (loc, [])}


def test_destroy_drops_the_tables_the_database_and_the_prefix():
    glue = FakeGlue({"dom": ("s3://bkt/root/glue/dom", ["t1"])})
    backend, meta, cleared = _backend(glue)
    backend.destroy_domain(backend.domain_meta(meta, "dom", ""))
    assert glue.calls == [("drop_tables", "dom", ("t1",)), ("drop_db", "dom")]
    assert cleared == ["root/glue/dom"]
    backend.destroy_domain(backend.domain_meta(meta, "dom", ""))  # gone is fine


def test_purge_sees_and_drops_only_databases_under_the_system_root():
    glue = FakeGlue(
        {
            "mine": ("s3://bkt/root/glue/mine", []),
            "near": ("s3://bkt/root/glue2/near", []),
            "other": ("s3://elsewhere/x", []),
            "noloc": ("", []),
        }
    )
    backend, meta, cleared = _backend(glue)
    assert backend.list_domain_entities(meta) == ["mine"]
    backend.purge_domain_entity(meta, "other")
    assert "other" in glue.dbs
    backend.purge_domain_entity(meta, "mine")
    assert "mine" not in glue.dbs
    assert cleared == ["root/glue/other", "root/glue/mine"]


def test_glue_database_names_are_what_athena_reads():
    assert glue_database("D_a.b-c") == "d_a_b_c"
