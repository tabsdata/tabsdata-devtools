#
# Copyright 2026 Tabsdata Inc.
#

"""bigquery: a dataset takes a model and its data through the client -- the DDL
as query jobs in the domain's dataset, each table by one load job typed by the
table. The client is a fake: no test reaches Google."""

import types
from datetime import date, datetime, time
from decimal import Decimal

import pytest
from tabsdata_dev.common.systems import emit, systems
from tabsdata_dev.common.systems.errors import TdxError
from tabsdata_dev.common.systems.systems.bigquery.backend import json_value

META = {"PROJECT": "proj", "DATASET": "d_dom"}

try:
    from google.cloud import bigquery as _client_library  # type: ignore[import-untyped]
except ImportError:
    _client_library = None

#: The backend builds its jobs with the client library, which only the systems
#: toolset installs; common-systems is tested in the salesforce toolset too, where
#: no BigQuery backend runs.
needs_client_library = pytest.mark.skipif(
    _client_library is None,
    reason="google-cloud-bigquery is installed in the systems toolset only",
)


class _Job:
    def result(self):
        return None


class _Client:
    def __init__(self, tables=(), refuse=""):
        self.tables = list(tables)
        self.refuse = refuse
        self.queries = []
        self.loads = []
        self.deleted = []

    def list_tables(self, dataset):
        return [types.SimpleNamespace(reference=f"{dataset}.{t}") for t in self.tables]

    def delete_table(self, reference, not_found_ok=False):
        self.deleted.append(reference)

    def query(self, statement, job_config=None):
        if self.refuse and self.refuse in statement:
            raise RuntimeError("refused")
        self.queries.append((statement, str(job_config.default_dataset)))
        return _Job()

    def get_table(self, target):
        from google.cloud import bigquery

        return types.SimpleNamespace(schema=[bigquery.SchemaField(target, "STRING")])

    def load_table_from_json(self, rows, target, job_config=None):
        self.loads.append((target, rows, job_config))
        return _Job()


def _backend(client):
    backend = systems.get_class("bigquery")()
    backend.configure(META)
    backend.__dict__["_bq"] = client
    return backend


def test_a_dataset_takes_employees_and_its_data_and_no_changes():
    cls = systems.get_class("bigquery")
    assert cls.supports_models and cls.supports_data
    assert not cls.supports_changes
    assert systems.get("bigquery").available_models() == ["employees"]


@needs_client_library
def test_the_ddl_runs_a_job_per_statement_in_the_domains_dataset(capsys):
    client = _Client(tables=["old"])
    backend = _backend(client)
    backend.install_schema(META, "employees", force=False)
    assert client.deleted == []
    statements = [statement for statement, _ in client.queries]
    assert "CREATE TABLE departments (" in statements[0]
    assert "CREATE TABLE xp_sentinel (" in statements[-1]
    assert [s.count("CREATE TABLE ") for s in statements] == [1] * 7
    assert {dataset for _, dataset in client.queries} == {"proj.d_dom"}

    backend.install_schema(META, "employees", force=True)
    assert client.deleted == ["proj.d_dom.old"]
    capsys.readouterr()


@needs_client_library
def test_a_refused_statement_is_named(capsys):
    backend = _backend(_Client(refuse="CREATE TABLE titles"))
    with pytest.raises(
        TdxError, match="employees.*d_dom.*refused.*CREATE TABLE titles"
    ):
        backend.install_schema(META, "employees")
    capsys.readouterr()


def test_removing_a_model_drops_every_table_of_the_dataset(capsys):
    client = _Client(tables=["a", "b"])
    _backend(client).uninstall_schema(META, "employees")
    assert client.deleted == ["proj.d_dom.a", "proj.d_dom.b"]
    capsys.readouterr()


@needs_client_library
def test_a_table_is_one_load_job_typed_by_the_table(capsys):
    from google.cloud import bigquery

    client = _Client()
    backend = _backend(client)
    filled = emit.Table(
        "t",
        [
            emit.Column("id", "int", auto=True),
            emit.Column("name", "varchar(8)"),
            emit.Column("born", "date"),
        ],
        [{"id": 1, "name": "", "born": date(1970, 1, 2)}, {"name": "x"}],
    )
    empty = emit.Table("e", [emit.Column("name", "varchar(8)")], [])
    with backend.data_plane_uri(META) as uri:
        counts = backend.load_tables(uri, [filled, empty])
    assert counts == {"t": 2, "e": 0}
    [(target, rows, config)] = client.loads
    assert target == "proj.d_dom.t"
    assert rows == [{"name": None, "born": "1970-01-02"}, {"name": "x", "born": None}]
    assert config.write_disposition == bigquery.WriteDisposition.WRITE_APPEND
    assert [field.name for field in config.schema] == ["proj.d_dom.t"]
    assert not config.autodetect
    capsys.readouterr()


def test_json_values_are_what_a_load_job_reads():
    assert json_value(None) is None and json_value("") is None
    assert json_value(datetime(2020, 1, 2, 3, 4, 5)) == "2020-01-02 03:04:05"
    assert json_value(date(9999, 1, 1)) == "9999-01-01"
    assert json_value(time(3, 4, 5)) == "03:04:05"
    assert json_value(Decimal("1.50")) == "1.50"
    assert json_value(0) == 0 and json_value(False) is False
    assert json_value("a") == "a"
