#
# Copyright 2026 Tabsdata Inc.
#

"""adminsnowflake -- a Snowflake account's administrator credentials: the account
(its identifier, ``ORG-ACCOUNT``, to connect with, and its locator, for
reference), the user the programmatic access token belongs to, the token's name
and secret, the role it is restricted to, and an optional warehouse. `tdd admin
snow` runs the Snowflake CLI with them.

``EXPIRES_ON`` is required here, unlike the other admin types: a PAT always
expires (365 days at most, by default), and `tdd admin snow --status` warns as
the day nears."""

from __future__ import annotations

from tabsdata_dev.common.systems.systems._common.hosting.attached.remote import (
    RemoteHosting,
)
from tabsdata_dev.common.systems.systems._common.nature.credential.cloud_admin import (
    EXPIRES_ON,
    CloudAdmin,
)


class AdminSnowflake(RemoteHosting, CloudAdmin):
    slug = "adminsnowflake"
    label = "Snowflake admin"
    env_prefix = "ADMINSNOWFLAKE"
    cred_keys = (
        "ACCOUNT",
        "ACCOUNT_LOCATOR",
        "ADMIN_USER",
        "PAT_NAME",
        "PAT",
        "ROLE",
        "WAREHOUSE",
        EXPIRES_ON,
    )
    public_creds = frozenset(
        {
            "ACCOUNT",
            "ACCOUNT_LOCATOR",
            "ADMIN_USER",
            "PAT_NAME",
            "ROLE",
            "WAREHOUSE",
            EXPIRES_ON,
        }
    )
    # A PAT always expires, so its date is not optional here; a warehouse is
    # (an admin's SHOW and CREATE need none).
    optional_creds = frozenset({"WAREHOUSE"})
