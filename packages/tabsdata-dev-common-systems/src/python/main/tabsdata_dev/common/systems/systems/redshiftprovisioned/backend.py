#
# Copyright 2026 Tabsdata Inc.
#

"""Amazon Redshift, a provisioned cluster (:class:`Redshift` holds the shape).

Config from the ``REDSHIFTPROVISIONED__`` environment; ``CLUSTER_ID`` is what
``GetClusterCredentials`` names. The access key requests credentials for the
domain's own user (``DbUser``, ``AutoCreate`` off), so ``DB_USER`` is ``USER``
and nothing is granted to anyone else. A system create checks the key can see
the cluster and that the cluster's endpoint is ``HOST``.
"""

from __future__ import annotations

from tabsdata_dev.common.systems.errors import TdxError
from tabsdata_dev.common.systems.systems.redshift.backend import (
    CREDENTIALS_SECONDS,
    Redshift,
)


class RedshiftProvisioned(Redshift):
    slug = "redshiftprovisioned"
    label = "Amazon Redshift (provisioned)"
    env_prefix = "REDSHIFTPROVISIONED"
    deployment = "provisioned"

    def deployment_options(self):
        return (self._env("CLUSTER_ID", "the cluster identifier"),)

    def _iam_db_user(self, sys_meta: dict[str, str], login: str) -> str:
        return login

    def _iam_credentials(
        self, meta: dict[str, str], db: str, user: str = ""
    ) -> tuple[str, str]:
        got = self._aws("redshift", meta).get_cluster_credentials(
            DbUser=user,
            DbName=db,
            ClusterIdentifier=meta["CLUSTER_ID"],
            DurationSeconds=CREDENTIALS_SECONDS,
            AutoCreate=False,
        )
        return got["DbUser"], got["DbPassword"]

    def _iam_system_meta(self, meta: dict[str, str]) -> dict[str, str]:
        cluster = meta.get("CLUSTER_ID", "")
        try:
            found = self._aws("redshift", meta).describe_clusters(
                ClusterIdentifier=cluster
            )["Clusters"]
        except Exception as exc:
            raise TdxError(
                f"the access key cannot describe cluster {cluster}: {exc}"
            ) from exc
        address = ((found[0] if found else {}).get("Endpoint") or {}).get("Address")
        if address and address.lower() != meta.get("HOST", "").lower():
            raise TdxError(
                f"cluster {cluster}'s endpoint is {address}, not HOST "
                f"{meta.get('HOST', '')}"
            )
        return {}
