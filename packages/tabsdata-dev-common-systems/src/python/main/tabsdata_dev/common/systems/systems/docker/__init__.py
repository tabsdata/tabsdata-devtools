#
# Copyright 2026 Tabsdata Inc.
#

# docker system. Only the backend is system-specific; every verb runs the shared
# command in _common/commands.

from tabsdata_dev.common.systems.systems.docker.backend import Docker

__all__ = ["Docker"]
