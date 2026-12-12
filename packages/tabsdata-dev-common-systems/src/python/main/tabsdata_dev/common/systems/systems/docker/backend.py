#
# Copyright 2026 Tabsdata Inc.
#

"""Docker — a credential-only registry account (a username and its personal access
token), the account Docker Scout signs in with."""

from __future__ import annotations

from tabsdata_dev.common.systems.systems._common.hosting.attached.remote import (
    RemoteHosting,
)
from tabsdata_dev.common.systems.systems._common.nature.credential.registry import (
    Registry,
)


class Docker(RemoteHosting, Registry):
    slug = "docker"
    label = "Docker"
    env_prefix = "DOCKER"
    cred_keys = ("USERNAME", "TOKEN")
    public_creds = frozenset({"USERNAME"})
