#
# Copyright 2026 Tabsdata Inc.
#

"""Amazon Redshift Serverless, a workgroup (:class:`Redshift` holds the shape).

Config from the ``REDSHIFTSERVERLESS__`` environment; ``WORKGROUP`` is what
``GetCredentials`` names. That call takes no user: the access key's IAM user is
the database user ``IAM:<name>``, which a system create asks the API for and
records as ``IAM_DB_USER``. Every domain of the system shares it, so a domain
grants it its database (CREATE, TEMP) and its schema (CREATE, USAGE) beside the
owner; the database's drop takes those grants with it, and the user stays, the
system's rather than a domain's. Redshift creates that user at its first sign-in,
which is why the grants follow one.
"""

from __future__ import annotations

from tabsdata_dev.common.systems.errors import TdxError
from tabsdata_dev.common.systems.systems.redshift.backend import (
    CREDENTIALS_SECONDS,
    SCHEMA,
    Redshift,
)


class RedshiftServerless(Redshift):
    slug = "redshiftserverless"
    label = "Amazon Redshift Serverless"
    env_prefix = "REDSHIFTSERVERLESS"
    deployment = "serverless"
    grants_to_iam_user = True

    def deployment_options(self):
        return (self._env("WORKGROUP", "the workgroup name"),)

    def _iam_db_user(self, sys_meta: dict[str, str], login: str) -> str:
        return sys_meta.get("IAM_DB_USER", "")

    def _get_credentials(self, meta: dict[str, str], db: str = "") -> dict:
        kwargs = {
            "workgroupName": meta["WORKGROUP"],
            "durationSeconds": CREDENTIALS_SECONDS,
        }
        if db:
            kwargs["dbName"] = db
        return self._aws("redshift-serverless", meta).get_credentials(**kwargs)

    def _iam_credentials(
        self, meta: dict[str, str], db: str, user: str = ""
    ) -> tuple[str, str]:
        got = self._get_credentials(meta, db)
        return got["dbUser"], got["dbPassword"]

    def _iam_system_meta(self, meta: dict[str, str]) -> dict[str, str]:
        workgroup = meta.get("WORKGROUP", "")
        try:
            got = self._get_credentials(meta)
        except Exception as exc:
            raise TdxError(
                f"the access key cannot get credentials for workgroup "
                f"{workgroup}: {exc}"
            ) from exc
        return {"IAM_DB_USER": got["dbUser"]}

    def iam_grant_sql(self, db: str, iam_user: str) -> tuple[list[str], list[str]]:
        return (
            [f'GRANT ALL ON DATABASE "{db}" TO "{iam_user}"'],
            [f'GRANT ALL ON SCHEMA {SCHEMA} TO "{iam_user}"'],
        )
