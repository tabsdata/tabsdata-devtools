#
# Copyright 2026 Tabsdata Inc.
#

# Amazon Redshift Serverless, a workgroup: a domain is a database, its owner and a
# staging prefix.

from tabsdata_dev.common.systems.systems.redshiftserverless.backend import (
    RedshiftServerless,
)

__all__ = ["RedshiftServerless"]
