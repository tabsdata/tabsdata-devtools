#
# Copyright 2026 Tabsdata Inc.
#

# Amazon Redshift, a provisioned cluster: a domain is a database, its owner and a
# staging prefix.

from tabsdata_dev.common.systems.systems.redshiftprovisioned.backend import (
    RedshiftProvisioned,
)

__all__ = ["RedshiftProvisioned"]
