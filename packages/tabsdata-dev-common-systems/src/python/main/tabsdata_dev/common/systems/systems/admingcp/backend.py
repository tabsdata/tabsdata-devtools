#
# Copyright 2026 Tabsdata Inc.
#

"""admingcp -- a GCP organization's administrator credentials: the project the
service account lives in, its name, the organization, the admin user (the
service account's email) and its JSON key. `tdd admin gcloud` runs gcloud with
them.

The key is checked at create, offline: a JSON document of a service account
whose ``client_email`` is ``ADMIN_USER``. A key pasted into the wrong item, or
cut short on the way, fails here rather than at the first gcloud call."""

from __future__ import annotations

import json

from tabsdata_dev.common.systems.systems._common.hosting.attached.remote import (
    RemoteHosting,
)
from tabsdata_dev.common.systems.systems._common.nature.credential.cloud_admin import (
    EXPIRES_ON,
    CloudAdmin,
)


class AdminGcp(RemoteHosting, CloudAdmin):
    slug = "admingcp"
    label = "GCP admin"
    env_prefix = "ADMINGCP"
    cred_keys = (
        "PROJECT_ID",
        "SERVICE_ACCOUNT_NAME",
        "ORGANIZATION_ID",
        "ADMIN_USER",
        "SECRET_JSON",
        EXPIRES_ON,
    )
    public_creds = frozenset(
        {
            "PROJECT_ID",
            "SERVICE_ACCOUNT_NAME",
            "ORGANIZATION_ID",
            "ADMIN_USER",
            EXPIRES_ON,
        }
    )

    def probe_system(self, meta: dict[str, str]) -> tuple[bool, str]:
        ok, detail = super().probe_system(meta)
        if not ok:
            return ok, detail
        try:
            key = json.loads(meta["SECRET_JSON"])
        except json.JSONDecodeError as exc:
            return False, f"{self.label}: SECRET_JSON is not JSON ({exc})"
        if not isinstance(key, dict) or key.get("type") != "service_account":
            return False, f"{self.label}: SECRET_JSON is not a service account's key"
        if key.get("client_email") != meta["ADMIN_USER"]:
            return False, (
                f"{self.label}: SECRET_JSON is {key.get('client_email')!r}'s key, "
                f"not ADMIN_USER {meta['ADMIN_USER']!r}'s"
            )
        return True, f"{detail}, key of {meta['ADMIN_USER']}"
