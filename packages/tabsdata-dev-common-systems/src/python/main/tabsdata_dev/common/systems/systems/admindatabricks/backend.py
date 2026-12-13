#
# Copyright 2026 Tabsdata Inc.
#

"""admindatabricks -- a Databricks workspace's administrator credentials: the
workspace's URL, the service principal that administers it (its name, and its
application ID, the OAuth client ID) and one of its OAuth secrets. `tdd admin
databricks` runs the Databricks CLI with them (OAuth machine-to-machine).

A service principal rather than a user's personal access token: it is nobody's
own account, and the CLI exchanges its secret for a short-lived token on every
run, so nothing long-lived but the secret exists."""

from __future__ import annotations

from tabsdata_dev.common.systems.systems._common.hosting.attached.remote import (
    RemoteHosting,
)
from tabsdata_dev.common.systems.systems._common.nature.credential.cloud_admin import (
    EXPIRES_ON,
    CloudAdmin,
)


class AdminDatabricks(RemoteHosting, CloudAdmin):
    slug = "admindatabricks"
    label = "Databricks admin"
    env_prefix = "ADMINDATABRICKS"
    cred_keys = (
        "HOST",
        "ADMIN_USER",
        "CLIENT_ID",
        "CLIENT_SECRET",
        EXPIRES_ON,
    )
    public_creds = frozenset({"HOST", "ADMIN_USER", "CLIENT_ID", EXPIRES_ON})
