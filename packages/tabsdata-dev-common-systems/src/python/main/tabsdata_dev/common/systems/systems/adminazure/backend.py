#
# Copyright 2026 Tabsdata Inc.
#

"""adminazure -- an Azure tenant's administrator credentials: the admin user (the
service principal), its app registration, the tenant, the client ID, and the
name and value of its client secret. `tdd admin az` runs the Azure CLI with
them."""

from __future__ import annotations

from tabsdata_dev.common.systems.systems._common.hosting.attached.remote import (
    RemoteHosting,
)
from tabsdata_dev.common.systems.systems._common.nature.credential.cloud_admin import (
    EXPIRES_ON,
    CloudAdmin,
)


class AdminAzure(RemoteHosting, CloudAdmin):
    slug = "adminazure"
    label = "Azure admin"
    env_prefix = "ADMINAZURE"
    cred_keys = (
        "ADMIN_USER",
        "APP_REGISTRATION_NAME",
        "SECRET_NAME",
        "TENANT_ID",
        "CLIENT_ID",
        "SECRET_VALUE",
        EXPIRES_ON,
    )
    public_creds = frozenset(
        {
            "ADMIN_USER",
            "APP_REGISTRATION_NAME",
            "SECRET_NAME",
            "TENANT_ID",
            "CLIENT_ID",
            EXPIRES_ON,
        }
    )
