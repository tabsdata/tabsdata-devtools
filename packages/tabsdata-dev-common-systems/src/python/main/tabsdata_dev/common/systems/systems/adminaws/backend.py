#
# Copyright 2026 Tabsdata Inc.
#

"""adminaws -- an AWS account's administrator credentials: the account, the IAM
user, and the name, ID and secret of the user's access key. `tdd admin aws`
runs the AWS CLI with them."""

from __future__ import annotations

from tabsdata_dev.common.systems.systems._common.hosting.attached.remote import (
    RemoteHosting,
)
from tabsdata_dev.common.systems.systems._common.nature.credential.cloud_admin import (
    EXPIRES_ON,
    CloudAdmin,
)


class AdminAws(RemoteHosting, CloudAdmin):
    slug = "adminaws"
    label = "AWS admin"
    env_prefix = "ADMINAWS"
    cred_keys = (
        "ACCOUNT_ID",
        "ADMIN_USER",
        "ACCESS_KEY_NAME",
        "ACCESS_KEY",
        "SECRET_KEY",
        EXPIRES_ON,
    )
    public_creds = frozenset(
        {"ACCOUNT_ID", "ADMIN_USER", "ACCESS_KEY_NAME", EXPIRES_ON}
    )
