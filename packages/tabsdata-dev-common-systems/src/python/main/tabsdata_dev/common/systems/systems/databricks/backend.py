#
# Copyright 2026 Tabsdata Inc.
#

"""Databricks backend — a remote (non-container) SQL warehouse.

A domain is a SCHEMA inside the Unity ``CATALOG``. Connection comes from the
``DATABRICKS__`` environment (HOST/TOKEN/WAREHOUSE_ID/CATALOG, plus an optional
VOLUME); the data plane is inherited from :class:`SqlWarehouse` over the
``databricks`` SQLAlchemy dialect (which drives the SQL warehouse and resumes it
on connect). Databricks FK constraints are informational, so the employees
model's parent deletes apply cleanly.

With ``EXTERNAL_VOLUME`` and ``EXTERNAL_LOCATION`` a domain also gets an external
volume of that name, over the folder of its schema under the location's URL
(``s3://``, ``abfss://`` or ``gs://``), which its descriptor gives as
``EXTERNAL_VOLUME_URL``, with the folder's path in the bucket or container as
``EXTERNAL_VOLUME_PATH``. The URL must be inside a Unity Catalog external location
the system's user has ``CREATE EXTERNAL VOLUME`` on: the storage credential and
the external location are the account's, made once by its administrator
(``tabsdata-dev-tool-admin``'s ``STAGING.md``), never by a domain. Dropping the
schema drops the volume and leaves its files in the bucket.

``EXTERNAL_ROLE`` records the cloud identity behind that storage credential, for
reference: nothing connects with it, as Databricks finds it by the volume's URL.
"""

from __future__ import annotations

from urllib.parse import quote_plus, urlsplit

from tabsdata_dev.common.systems import options
from tabsdata_dev.common.systems.errors import TdxError
from tabsdata_dev.common.systems.systems._common.hosting.attached.remote import (
    RemoteHosting,
)
from tabsdata_dev.common.systems.systems._common.nature.database.warehouse import (
    SqlWarehouse,
)


class Databricks(RemoteHosting, SqlWarehouse):
    slug = "databricks"
    label = "Databricks"
    domain_word = "schema"
    max_entity_name_length = 255
    driver = "databricks"
    env_prefix = "DATABRICKS"
    sql_quote = "`"
    namespace_meta = "CATALOG"
    system_schemas = frozenset({"information_schema", "default"})

    def options(self) -> tuple[options.Option, ...]:
        return (
            options.Option("HOST", "host", options.ENV, "env $DATABRICKS__HOST"),
            options.Option(
                "TOKEN", "token", options.ENV, "env $DATABRICKS__TOKEN", secret=True
            ),
            options.Option(
                "WAREHOUSE_ID",
                "warehouse-id",
                options.ENV,
                "env $DATABRICKS__WAREHOUSE_ID",
            ),
            options.Option(
                "CATALOG", "catalog", options.ENV, "env $DATABRICKS__CATALOG"
            ),
            options.Option(
                "VOLUME",
                "volume",
                options.ENV,
                "env $DATABRICKS__VOLUME (optional per-domain volume)",
                required=False,
            ),
            options.Option(
                "EXTERNAL_VOLUME",
                "external-volume",
                options.ENV,
                "env $DATABRICKS__EXTERNAL_VOLUME (optional per-domain external"
                " volume; needs --external-location)",
                required=False,
            ),
            options.Option(
                "EXTERNAL_LOCATION",
                "external-location",
                options.ENV,
                "env $DATABRICKS__EXTERNAL_LOCATION (the cloud URL the external"
                " volumes go under, inside a Unity Catalog external location)",
                required=False,
            ),
            options.Option(
                "EXTERNAL_ROLE",
                "external-role",
                options.ENV,
                "env $DATABRICKS__EXTERNAL_ROLE (for reference: the cloud identity"
                " Databricks reaches the external location with, such as an IAM"
                " role's ARN)",
                required=False,
            ),
        )

    def complete_plan(self, name: str, meta: dict[str, str]) -> dict[str, str]:
        volume = meta.get("EXTERNAL_VOLUME", "")
        location = meta.get("EXTERNAL_LOCATION", "")
        if bool(volume) != bool(location):
            raise TdxError(
                "--external-volume and --external-location go together: the"
                " volume's name, and the cloud URL it is created under"
            )
        if location and not location.startswith(_EXTERNAL_SCHEMES):
            raise TdxError(
                f"--external-location '{location}' is not a cloud URL"
                f" ({', '.join(_EXTERNAL_SCHEMES)})"
            )
        return super().complete_plan(name, meta)

    def domain_meta(
        self, sys_meta: dict[str, str], entity_name: str, password: str
    ) -> dict[str, str]:
        meta = super().domain_meta(sys_meta, entity_name, password)
        if sys_meta.get("EXTERNAL_VOLUME", ""):
            url = _external_url(sys_meta, meta["DB"])
            meta["EXTERNAL_VOLUME_URL"] = url
            meta["EXTERNAL_VOLUME_PATH"] = urlsplit(url).path.rstrip("/") or "/"
        return meta

    @staticmethod
    def _host(meta: dict[str, str]) -> str:
        return meta["HOST"].replace("https://", "").replace("http://", "").rstrip("/")

    def _location(self, meta: dict[str, str]) -> str:
        return f"databricks://{self._host(meta)}/{meta.get('CATALOG', '')}"

    def _url(self, meta: dict[str, str], schema: str = "") -> str:
        http_path = quote_plus(f"/sql/1.0/warehouses/{meta['WAREHOUSE_ID']}")
        params = f"http_path={http_path}&catalog={quote_plus(meta['CATALOG'])}"
        if schema:
            params += f"&schema={quote_plus(schema)}"
        return f"databricks://token:{quote_plus(meta['TOKEN'])}@{self._host(meta)}?{params}"

    def _extra_domain_sql(self, sys_meta: dict[str, str], schema: str) -> list[str]:
        cat = sys_meta["CATALOG"]
        statements = []
        vol = sys_meta.get("VOLUME", "")
        if vol:
            statements.append(f"CREATE VOLUME IF NOT EXISTS `{cat}`.`{schema}`.`{vol}`")
        external = sys_meta.get("EXTERNAL_VOLUME", "")
        if external:
            url = _external_url(sys_meta, schema).replace("'", "\\'")
            statements.append(
                f"CREATE EXTERNAL VOLUME IF NOT EXISTS `{cat}`.`{schema}`.`{external}`"
                f" LOCATION '{url}'"
            )
        return statements


_EXTERNAL_SCHEMES = ("s3://", "abfss://", "gs://")


def _external_url(sys_meta: dict[str, str], schema: str) -> str:
    """The folder of ``schema`` under the system's external location."""
    return f"{sys_meta['EXTERNAL_LOCATION'].rstrip('/')}/{schema}"
