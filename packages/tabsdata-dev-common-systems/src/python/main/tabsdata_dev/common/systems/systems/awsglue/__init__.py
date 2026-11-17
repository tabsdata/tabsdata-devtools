#
# Copyright 2026 Tabsdata Inc.
#

# AWS Glue system: an S3 bucket plus the region's Glue Data Catalog, the target
# a subscriber writes parquet files to and registers them in. A domain is a Glue
# database whose location is the domain's prefix in the bucket.

from tabsdata_dev.common.systems.systems.awsglue.backend import AwsGlue

__all__ = ["AwsGlue"]
