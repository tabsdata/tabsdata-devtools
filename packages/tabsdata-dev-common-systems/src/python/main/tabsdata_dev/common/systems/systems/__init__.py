#
# Copyright 2026 Tabsdata Inc.
#

"""System registry.

A system is a ``systems/<slug>/`` package whose ``__init__`` exposes the backend
class. The backend's capability flags (``supports_models`` / ``supports_data`` /
``supports_changes`` / ``supports_restart`` / ``supports_purge``) decide which verbs
the tool exposes for it (``supports_trx_modes``, which options of one: the
interleaved and nested modes of modify-data); each verb runs the shared implementation in
``_common/commands`` unless the system ships its own ``<verb>.py`` override. A new
system is a new directory here plus one line in ``_SLUGS`` (and, for a SQL
database, per-model ``domain/models/<model>/<slug>.ddl`` files).
"""

from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING

from tabsdata_dev.common.systems.errors import TdxError

if TYPE_CHECKING:
    from tabsdata_dev.common.systems.protocols import Backend

# slug -> (package under systems/, backend class name)
_SLUGS: dict[str, tuple[str, str]] = {
    "mysql": ("mysql", "Mysql"),
    "postgres": ("postgres", "Postgres"),
    "mssqlserver": ("mssqlserver", "Mssqlserver"),
    "oracle": ("oracle", "Oracle"),
    "starrocks": ("starrocks", "Starrocks"),
    "db2": ("db2", "Db2"),
    "mysqlcdc": ("mysqlcdc", "Mysqlcdc"),
    "postgrescdc": ("postgrescdc", "Postgrescdc"),
    "awspostgres": ("awspostgres", "AwsPostgres"),
    "fs": ("fs", "Fs"),
    "s3": ("s3", "S3"),
    "gcs": ("gcs", "GCS"),
    "azureblob": ("azureblob", "Azureblob"),
    "anthropic": ("anthropic", "Anthropic"),
    "openai": ("openai", "Openai"),
    "dev": ("dev", "Dev"),
    "snowflake": ("snowflake", "Snowflake"),
    "databricks": ("databricks", "Databricks"),
    "bigquery": ("bigquery", "BigQuery"),
    "mongodb": ("mongodb", "MongoDB"),
    "redpanda": ("redpanda", "Redpanda"),
    "druid": ("druid", "Druid"),
    "clickhouse": ("clickhouse", "Clickhouse"),
    "db2cdc": ("db2cdc", "Db2Cdc"),
    "salesforce": ("salesforce", "Salesforce"),
    "gcppostgres": ("gcppostgres", "GcpPostgres"),
    "azpostgres": ("azpostgres", "AzPostgres"),
    "redpandasasl": ("redpandasasl", "Redpandasasl"),
    "typesafe": ("typesafe", "TypeSafe"),
    "s3local": ("s3local", "S3Local"),
    "azurebloblocal": ("azurebloblocal", "AzureBlobLocal"),
    "gcslocal": ("gcslocal", "GcsLocal"),
    "postgresnative": ("postgresnative", "PostgresNative"),
    "postgrespgvector": ("postgrespgvector", "Postgrespgvector"),
    "postgresnativepgvector": ("postgresnativepgvector", "PostgresNativePgvector"),
    "adminaws": ("adminaws", "AdminAws"),
    "adminazure": ("adminazure", "AdminAzure"),
    "admingcp": ("admingcp", "AdminGcp"),
    "adminsnowflake": ("adminsnowflake", "AdminSnowflake"),
    "admindatabricks": ("admindatabricks", "AdminDatabricks"),
    "awsglue": ("awsglue", "AwsGlue"),
    "llamacpp": ("llamacpp", "Llamacpp"),
    "redshiftprovisioned": ("redshiftprovisioned", "RedshiftProvisioned"),
    "redshiftserverless": ("redshiftserverless", "RedshiftServerless"),
    "docker": ("docker", "Docker"),
}


def all_slugs() -> list[str]:
    return sorted(_SLUGS)


# Types that take no host-port slot: nothing of theirs listens, and they hold
# no domains. Named here rather than read from the classes, so assigning slots
# imports no backend.
NO_SLOT = frozenset(
    {"adminaws", "adminazure", "admingcp", "adminsnowflake", "admindatabricks"}
)


# Types made only when named: llamacpp pulls a model of several gigabytes.
NOT_IN_ALL = frozenset({"llamacpp"})


def slugs_for_all() -> list[str]:
    """The slugs ``--type ALL`` stands for: every type but ``NOT_IN_ALL``."""
    return [slug for slug in all_slugs() if slug not in NOT_IN_ALL]


def slot_order() -> list[str]:
    """The slugs in declaration order -- the order that assigns each system type
    its host-port slot (docs/ports.md) -- but those that take none. Append new
    systems at the END of ``_SLUGS``: inserting one shifts every slot after it
    (a slotless type at the end shifts nothing)."""
    return [slug for slug in _SLUGS if slug not in NO_SLOT]


def get_class(slug: str) -> type[Backend]:
    """The backend class for `slug` (no instance — used to read capability flags
    when the dispatcher decides which verbs a system exposes)."""
    if slug not in _SLUGS:
        raise TdxError(f"unknown system: {slug} (known: {', '.join(all_slugs())})")
    pkg, cls = _SLUGS[slug]
    module = import_module(f"{__package__}.{pkg}")
    return getattr(module, cls)


def get(slug: str) -> Backend:
    """Instantiate the backend for `slug`."""
    return get_class(slug)()
