#
# Copyright 2026 Tabsdata Inc.
#

"""BigQuery backend — a GCP-project + GCS-bucket hybrid.

A domain is a BigQuery **dataset** plus a GCS staging **prefix** (both named from
the domain): what a connector-under-test loads into, and stages in. Config comes
from the ``BIGQUERY__`` environment (``PROJECT`` / ``SERVICE_ACCOUNT_KEY`` [inline
JSON or a path] / ``BUCKET`` / ``SYS_PATH``); the same service account drives both
BigQuery and GCS.

The dataset also takes a model and its data, for a source-under-test to read,
through the client rather than SQLAlchemy, which the toolset has no BigQuery
dialect for: the DDL runs as query jobs and each table is filled by one load job,
which costs nothing and has no DML quota to meet. No ``modify-data``
(``supports_changes=False``): nothing here turns the generator's changes into
jobs.
"""

from __future__ import annotations

import json
from contextlib import contextmanager
from datetime import date, datetime, time
from decimal import Decimal
from functools import cached_property
from typing import Any

from tabsdata_dev.common.systems import constants, emit, options
from tabsdata_dev.common.systems.errors import TdxError
from tabsdata_dev.common.systems.sql_runner import split_sql_statements
from tabsdata_dev.common.systems.systems._common.hosting.attached.remote import (
    RemoteHosting,
)
from tabsdata_dev.common.systems.systems._common.nature.database.warehouse import (
    SqlWarehouse,
)


def json_value(value: Any) -> Any:
    """`value` as a load job reads it from JSON. An empty string is NULL, as it
    is in the INSERTs of every SQL system (``emit.sql_literal``)."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, (date, time)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    return value


class BigQuery(RemoteHosting, SqlWarehouse):
    supports_purge: bool = True
    supports_models: bool = True
    supports_data: bool = True
    supports_changes: bool = False
    supports_trx_modes: bool = False
    supports_table_capture: bool = False

    # Both planes go through google-cloud-bigquery / -storage.
    dom_toolset = constants.TOOLSET_SYSTEMS

    slug = "bigquery"
    label = "BigQuery"
    kind = "file"
    domain_word = "dataset"
    max_entity_name_length = 1024
    env_prefix = "BIGQUERY"
    _config_keys = ("PROJECT", "BUCKET", "SERVICE_ACCOUNT_KEY")

    _bound: dict[str, str] | None = None

    def options(self) -> tuple[options.Option, ...]:
        return (
            options.Option("PROJECT", "project", options.ENV, "env $BIGQUERY__PROJECT"),
            options.Option("BUCKET", "bucket", options.ENV, "env $BIGQUERY__BUCKET"),
            options.Option(
                "SERVICE_ACCOUNT_KEY",
                "service-account-key",
                options.ENV,
                "env $BIGQUERY__SERVICE_ACCOUNT_KEY",
                secret=True,
            ),
            options.Option(
                "SYS_PATH", "sys-path", options.ENV, "env $BIGQUERY__SYS_PATH"
            ),
        )

    # ---- config / clients ----------------------------------------------

    def configure(self, meta: dict[str, str]) -> None:
        self._bound = dict(meta)

    def _cfg(self, key: str) -> str:
        """A config value from the bound descriptor (create binds it before
        provisioning; every later op binds it from the loaded descriptor)."""
        return (self._bound or {}).get(key, "")

    @cached_property
    def _sa_info(self) -> dict | None:
        sa = self._cfg("SERVICE_ACCOUNT_KEY")
        return json.loads(sa) if sa.lstrip().startswith("{") else None

    @cached_property
    def _bq(self):
        from google.cloud import bigquery  # type: ignore[import-untyped]

        project = self._cfg("PROJECT")
        if self._sa_info is not None:
            return bigquery.Client.from_service_account_info(
                self._sa_info, project=project
            )
        return bigquery.Client.from_service_account_json(
            self._cfg("SERVICE_ACCOUNT_KEY"), project=project
        )

    @cached_property
    def _gcs(self):
        from google.cloud import storage  # type: ignore[import-untyped]

        if self._sa_info is not None:
            return storage.Client.from_service_account_info(self._sa_info)
        return storage.Client.from_service_account_json(
            self._cfg("SERVICE_ACCOUNT_KEY")
        )

    # ---- dataset + GCS-prefix primitives -------------------------------

    def _dataset_id(self, name: str) -> str:
        return f"{self._cfg('PROJECT')}.{name}"

    def _list_datasets(self) -> list[str]:
        return [ds.dataset_id for ds in self._bq.list_datasets()]

    def _create_dataset(self, name: str, *, drop_first: bool) -> None:
        from google.cloud import bigquery  # type: ignore[import-untyped]

        if drop_first:
            self._bq.delete_dataset(
                self._dataset_id(name), delete_contents=True, not_found_ok=True
            )
        self._bq.create_dataset(bigquery.Dataset(self._dataset_id(name)))

    def _delete_dataset(self, name: str) -> None:
        self._bq.delete_dataset(
            self._dataset_id(name), delete_contents=True, not_found_ok=True
        )

    @staticmethod
    def _prefix(base: str) -> str:
        p = base.strip("/")
        return f"{p}/" if p else ""

    def _gcs_status(self) -> None:
        next(iter(self._gcs.list_blobs(self._cfg("BUCKET"), max_results=1)), None)

    def _gcs_exists(self, base: str) -> bool:
        return any(
            self._gcs.list_blobs(
                self._cfg("BUCKET"), prefix=self._prefix(base), max_results=1
            )
        )

    def _gcs_clear(self, base: str) -> None:
        for blob in list(
            self._gcs.list_blobs(self._cfg("BUCKET"), prefix=self._prefix(base))
        ):
            blob.delete()

    # ---- data plane (query jobs for the DDL, a load job per table) ------

    def _drop_tables(self, dataset: str) -> None:
        tables = list(self._bq.list_tables(self._dataset_id(dataset)))
        if tables:
            print(f">>> dropping {len(tables)} existing table(s) …")
        for table in tables:
            self._bq.delete_table(table.reference, not_found_ok=True)

    def install_schema(
        self, meta: dict[str, str], model: str, *, force: bool = False
    ) -> None:
        from google.cloud import bigquery  # type: ignore[import-untyped]

        dataset = meta["DATASET"]
        # The DDL names its tables bare, as every system's does.
        config = bigquery.QueryJobConfig(default_dataset=self._dataset_id(dataset))
        running = ""
        try:
            if force:
                self._drop_tables(dataset)
            print(f">>> creating schema for model '{model}' …")
            for statement in split_sql_statements(self.ddl_text(model)):
                running = statement
                self._bq.query(statement, job_config=config).result()
        except TdxError:
            raise
        except Exception as exc:
            raise TdxError(
                f"BigQuery could not install model '{model}' in {dataset}: {exc}"
                + (f" -- running: {running}" if running else "")
            ) from exc
        print(">>> schema ready")

    def uninstall_schema(self, meta: dict[str, str], model: str) -> None:
        try:
            self._drop_tables(meta["DATASET"])
        except Exception as exc:
            raise TdxError(
                f"BigQuery could not drop the tables of {meta['DATASET']}: {exc}"
            ) from exc
        print(f">>> model '{model}' removed")

    @contextmanager
    def data_plane_uri(self, meta: dict[str, str]):
        """No URI to connect on: the loader is handed the dataset's id."""
        yield self._dataset_id(meta["DATASET"])

    def load_tables(self, uri: str, tables: list[emit.Table]) -> dict[str, int]:
        from google.cloud import bigquery  # type: ignore[import-untyped]

        counts = {tbl.name: len(tbl.rows) for tbl in tables}
        print(f">>> loading {sum(counts.values())} rows into {len(tables)} tables …")
        for tbl in tables:
            if not tbl.rows:
                continue
            names = [c.name for c in tbl.columns if not c.auto]
            rows = [{n: json_value(row.get(n)) for n in names} for row in tbl.rows]
            target = f"{uri}.{tbl.name}"
            try:
                # The table's own schema: left to detect one, a load job reads
                # a column of digits as numbers whatever the table says.
                config = bigquery.LoadJobConfig(
                    schema=self._bq.get_table(target).schema,
                    write_disposition=bigquery.WriteDisposition.WRITE_APPEND,
                )
                self._bq.load_table_from_json(rows, target, job_config=config).result()
            except Exception as exc:
                raise TdxError(f"BigQuery could not load {target}: {exc}") from exc
        return counts

    # ---- system lifecycle ----------------------------------------------

    def complete_plan(self, name: str, meta: dict[str, str]) -> dict[str, str]:
        root = (meta.get("SYS_PATH") or "").strip("/")
        planned = {key: meta.get(key, "") for key in self._config_keys}
        planned["SYS_PATH"] = root
        planned["LOCATION"] = (
            f"bigquery://{planned['PROJECT']} (staging gs://{planned['BUCKET']}/{root})"
        )
        self.configure(planned)
        return planned

    def probe_system(self, meta: dict[str, str]) -> tuple[bool, str]:
        try:
            list(self._bq.list_datasets(max_results=1))
            self._gcs_status()
        except Exception as exc:  # noqa: BLE001
            return False, f"cannot reach BigQuery: {exc}"
        return True, f"BigQuery project {meta.get('PROJECT', '')}"

    # ---- domain lifecycle (a dataset + a GCS prefix) -------------------

    def new_domain_password(self) -> str:
        return ""

    def _base_path(self, root: str, entity: str) -> str:
        return f"{root}/{entity}" if root else entity

    def domain_meta(
        self, sys_meta: dict[str, str], entity_name: str, password: str
    ) -> dict[str, str]:
        base = self._base_path(sys_meta["SYS_PATH"], entity_name)
        meta = {key: sys_meta.get(key, "") for key in self._config_keys}
        meta.update(
            {
                "SYS_PATH": sys_meta["SYS_PATH"],
                "DATASET": entity_name,
                "BASE_PATH": base,
                "URI": (
                    f"bigquery://{sys_meta['PROJECT']}/{entity_name}"
                    f" + gs://{sys_meta['BUCKET']}/{base}"
                ),
            }
        )
        return meta

    def provision_domain(
        self,
        sys_meta: dict[str, str],
        entity_name: str,
        domain_meta: dict[str, str],
        *,
        force: bool = False,
    ) -> None:
        base = domain_meta["BASE_PATH"]
        occupied = entity_name in self._list_datasets() or self._gcs_exists(base)
        if occupied and not force:
            raise TdxError(
                f"bigquery domain '{entity_name}' exists (dataset or staging prefix) "
                f"— use --force"
            )
        self._create_dataset(entity_name, drop_first=occupied)
        if force:
            self._gcs_clear(base)

    def destroy_domain(self, domain_meta: dict[str, str]) -> None:
        self._delete_dataset(domain_meta["DATASET"])
        self._gcs_clear(domain_meta["BASE_PATH"])

    def domain_status(self, domain_meta: dict[str, str]) -> tuple[bool, str]:
        try:
            self._bq.get_dataset(self._dataset_id(domain_meta["DATASET"]))
        except Exception as exc:  # noqa: BLE001
            return False, f"BigQuery dataset unavailable: {exc}"
        return True, f"BigQuery dataset {domain_meta.get('DATASET', '')}"

    def list_domain_entities(self, sys_meta: dict[str, str]) -> list[str]:
        return self._list_datasets()

    def purge_domain_entity(self, sys_meta: dict[str, str], name: str) -> None:
        self._delete_dataset(name)
        self._gcs_clear(self._base_path(sys_meta["SYS_PATH"], name))
