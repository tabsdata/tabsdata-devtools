#
# Copyright 2026 Tabsdata Inc.
#

"""``Registry`` -- the nature of container registries reached with an account's
username and access token (docker)."""

from __future__ import annotations

from tabsdata_dev.common.systems.systems._common.nature.credential._base import (
    CredentialAccount,
)


class Registry(CredentialAccount):
    nature: str = "registry"
