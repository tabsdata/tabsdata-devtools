#
# Copyright 2026 Tabsdata Inc.
#

"""``CloudAdmin`` -- the nature of a cloud account's administrator credentials
(adminaws, adminazure, admingcp, adminsnowflake, admindatabricks): who the admin
is, in which account, and the secret that signs in as them. `tdd admin
aws|az|gcloud|snow|databricks` runs the cloud's CLI with the system's descriptor.

Credentials alone, like every credential account: create reads the
``<ENV_PREFIX>__<KEY>`` values -- what `tdd env set --secrets --vault
1p:dev_admin_cloud` exports from the vault's items -- bakes them into the
descriptor, and provisions nothing. No domains (there is nothing to carve out
of an account's administrator) and no port slot (nothing listens).
``EXPIRES_ON`` is the secret's expiry, kept apart from 1Password's own
``expires`` field (which every credential item carries, and which is never read
back as a variable); a secret that does not expire leaves it blank.
"""

from __future__ import annotations

from tabsdata_dev.common.systems.systems._common.nature.credential._base import (
    CredentialAccount,
)

EXPIRES_ON = "EXPIRES_ON"


class CloudAdmin(CredentialAccount):
    nature: str = "cloud_admin"
    # Root of a cloud account: kept out of `create --type ALL` / `destroy --sys
    # ALL` unless `--admin` (see ``protocols.Backend.is_admin``).
    is_admin: bool = True
    optional_creds = frozenset({EXPIRES_ON})
    supports_domains: bool = False
