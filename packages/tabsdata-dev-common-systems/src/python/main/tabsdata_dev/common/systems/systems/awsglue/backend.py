#
# Copyright 2026 Tabsdata Inc.
#

"""AWS Glue backend (boto3) -- an S3 bucket and the Glue Data Catalog of its
region: where a subscriber uploads parquet files and registers them as tables.

Config from the ``AWSGLUE__`` environment: ``BUCKET``, ``REGION`` (required: a
Glue catalog is regional), ``ACCESS_KEY`` / ``SECRET_KEY`` (blank falls back to
boto3's default credential chain, as on ``s3``), ``SYS_PATH`` (the prefix every
domain sits under) and ``CATALOG_ID`` (the account whose catalog to use; blank
is the caller's own).

A domain is two things with one name: the prefix ``<SYS_PATH>/<domain>/`` in the
bucket and a Glue database (the domain's name, lower-cased, anything but
``[a-z0-9_]`` made ``_`` -- what Athena accepts) whose ``LocationUri`` is that
prefix, so a table created without a location lands under it. Destroy drops the
database's tables, the database and the prefix.

Every descriptor also records ``CATALOG_DEFINITION`` (JSON): the
``pyiceberg.catalog.load_catalog(**definition)`` keywords tabsdata's 1.x
``AWSGlue`` catalog took -- ``type: glue`` with ``client.*`` (Glue) and ``s3.*``
(storage) credentials and region -- so a test reaches the catalog the way the
connector does. A domain's adds nothing to it: the database is a table
identifier's namespace (``<GLUE_DATABASE>.<table>``), not a catalog setting.

It holds no models: it is a destination, filled by the product, never by tdd.
Purge is confined to the databases whose location is under this system's
``LOCATION``, never every database in the region's catalog.
"""

from __future__ import annotations

import json
import re
from functools import cached_property

from tabsdata_dev.common.systems import options
from tabsdata_dev.common.systems.errors import TdxError
from tabsdata_dev.common.systems.systems._common.hosting.attached.remote import (
    RemoteHosting,
)
from tabsdata_dev.common.systems.systems._common.nature.file.object.s3 import S3Store

# BatchDeleteTable takes at most 100 names per call.
_DELETE_BATCH = 100


def glue_database(entity: str) -> str:
    """The Glue database a domain entity maps to: Glue lower-cases names, and
    Athena reads only ``[a-z0-9_]``."""
    return re.sub(r"[^a-z0-9_]", "_", entity.lower())


class AwsGlue(RemoteHosting, S3Store):
    slug = "awsglue"
    label = "AWS Glue"
    env_prefix = "AWSGLUE"
    domain_word = "database"

    # A destination: the product writes the tables, tdd only makes room for them.
    supports_models = False
    supports_data = False
    supports_changes = False
    restages_snapshots = False

    def options(self) -> tuple[options.Option, ...]:
        p = self.env_prefix
        return (
            options.Option("BUCKET", "bucket", options.ENV, f"env ${p}__BUCKET"),
            options.Option("REGION", "region", options.ENV, f"env ${p}__REGION"),
            options.Option(
                "ACCESS_KEY",
                "access-key",
                options.ENV,
                f"env ${p}__ACCESS_KEY (else boto3 default chain)",
                secret=True,
                required=False,
            ),
            options.Option(
                "SECRET_KEY",
                "secret-key",
                options.ENV,
                f"env ${p}__SECRET_KEY (else boto3 default chain)",
                secret=True,
                required=False,
            ),
            options.Option("SYS_PATH", "sys-path", options.ENV, f"env ${p}__SYS_PATH"),
            options.Option(
                "CATALOG_ID",
                "catalog-id",
                options.ENV,
                f"env ${p}__CATALOG_ID (else the caller's own account)",
                required=False,
            ),
        )

    # ---- config ----------------------------------------------------------

    def catalog_definition(self, meta: dict[str, str]) -> dict[str, str]:
        """The pyiceberg ``load_catalog`` keywords that reach this catalog;
        blank credentials are left out so pyiceberg takes boto3's chain."""
        region = meta.get("REGION", "")
        ak, sk = meta.get("ACCESS_KEY", ""), meta.get("SECRET_KEY", "")
        definition = {
            "name": "default",
            "type": "glue",
            "glue.id": meta.get("CATALOG_ID", ""),
            "client.region": region,
            "client.access-key-id": ak,
            "client.secret-access-key": sk,
            "s3.region": region,
            "s3.access-key-id": ak,
            "s3.secret-access-key": sk,
        }
        return {key: value for key, value in definition.items() if value}

    def complete_plan(self, name: str, meta: dict[str, str]) -> dict[str, str]:
        planned = super().complete_plan(name, meta)
        planned["CATALOG_DEFINITION"] = json.dumps(self.catalog_definition(planned))
        return planned

    def store_keys(self) -> tuple[str, ...]:
        return (*super().store_keys(), "CATALOG_DEFINITION")

    @cached_property
    def _glue(self):
        import boto3

        return boto3.client(
            "glue",
            region_name=self._cfg("REGION") or None,
            aws_access_key_id=self._cfg("ACCESS_KEY") or None,
            aws_secret_access_key=self._cfg("SECRET_KEY") or None,
        )

    def _catalog(self) -> dict[str, str]:
        """``CatalogId`` for every Glue call, when one is configured."""
        catalog_id = self._cfg("CATALOG_ID")
        return {"CatalogId": catalog_id} if catalog_id else {}

    # ---- glue primitives -------------------------------------------------

    def _get_database(self, name: str) -> dict | None:
        try:
            return self._glue.get_database(Name=name, **self._catalog())["Database"]
        except self._glue.exceptions.EntityNotFoundException:
            return None

    def _owned_databases(self) -> list[dict]:
        """The catalog's databases located under this system's root: the only
        ones it may list or drop."""
        root = self._location(self._cfg("SYS_PATH")).rstrip("/") + "/"
        found = []
        for page in self._glue.get_paginator("get_databases").paginate(
            **self._catalog()
        ):
            for db in page.get("DatabaseList", []):
                if (db.get("LocationUri") or "").rstrip("/").startswith(root):
                    found.append(db)
        return found

    def _drop_database(self, name: str) -> None:
        """Drop `name` and its tables; a database already gone is fine. Glue's
        DeleteDatabase drops tables asynchronously, so they go first."""
        if self._get_database(name) is None:
            return
        tables = [
            t["Name"]
            for page in self._glue.get_paginator("get_tables").paginate(
                DatabaseName=name, **self._catalog()
            )
            for t in page.get("TableList", [])
        ]
        for i in range(0, len(tables), _DELETE_BATCH):
            resp = self._glue.batch_delete_table(
                DatabaseName=name,
                TablesToDelete=tables[i : i + _DELETE_BATCH],
                **self._catalog(),
            )
            errors = [
                e
                for e in resp.get("Errors", [])
                if e.get("ErrorDetail", {}).get("ErrorCode")
                != "EntityNotFoundException"
            ]
            if errors:
                raise TdxError(f"cannot drop tables of glue database {name}: {errors}")
        try:
            self._glue.delete_database(Name=name, **self._catalog())
        except self._glue.exceptions.EntityNotFoundException:
            pass

    # ---- system hooks ----------------------------------------------------

    def probe_system(self, meta: dict[str, str]) -> tuple[bool, str]:
        ok, detail = super().probe_system(meta)
        if not ok:
            return ok, detail
        try:
            self._glue.get_databases(MaxResults=1, **self._catalog())
        except Exception as exc:  # noqa: BLE001
            return False, f"cannot reach the glue catalog: {exc}"
        return True, f"{detail}; glue catalog in {meta.get('REGION', '')} reachable"

    # ---- domain lifecycle ------------------------------------------------

    def domain_meta(
        self, sys_meta: dict[str, str], entity_name: str, password: str
    ) -> dict[str, str]:
        meta = super().domain_meta(sys_meta, entity_name, password)
        meta["GLUE_DATABASE"] = glue_database(entity_name)
        meta["TABLE_LOCATION"] = meta["URI"]
        return meta

    def provision_domain(
        self,
        sys_meta: dict[str, str],
        entity_name: str,
        domain_meta: dict[str, str],
        *,
        force: bool = False,
    ) -> None:
        name = domain_meta["GLUE_DATABASE"]
        if self._get_database(name) is not None:
            if not force:
                raise TdxError(
                    f"glue database already exists: {name} (use --force to drop it)"
                )
            self._drop_database(name)
        super().provision_domain(sys_meta, entity_name, domain_meta, force=force)
        self._glue.create_database(
            DatabaseInput={
                "Name": name,
                "Description": f"tdd domain {entity_name}",
                "LocationUri": domain_meta["TABLE_LOCATION"],
            },
            **self._catalog(),
        )

    def destroy_domain(self, domain_meta: dict[str, str]) -> None:
        self._drop_database(domain_meta["GLUE_DATABASE"])
        super().destroy_domain(domain_meta)

    def domain_status(self, domain_meta: dict[str, str]) -> tuple[bool, str]:
        ok, detail = super().domain_status(domain_meta)
        if not ok:
            return ok, detail
        name = domain_meta.get("GLUE_DATABASE", "")
        try:
            found = self._get_database(name)
        except Exception as exc:  # noqa: BLE001
            return False, f"cannot reach the glue catalog: {exc}"
        if found is None:
            return False, f"glue database {name} does not exist"
        return True, f"{detail}, glue database {name}"

    def list_domain_entities(self, sys_meta: dict[str, str]) -> list[str]:
        """The prefixes under the root and the owned databases (a database
        whose prefix holds no object yet is still a domain's)."""
        names = set(super().list_domain_entities(sys_meta))
        names.update(db["Name"] for db in self._owned_databases())
        return sorted(names)

    def purge_domain_entity(self, sys_meta: dict[str, str], name: str) -> None:
        owned = {db["Name"] for db in self._owned_databases()}
        if glue_database(name) in owned:
            self._drop_database(glue_database(name))
        super().purge_domain_entity(sys_meta, name)
