#
# Copyright 2026 Tabsdata Inc.
#

"""databricks: a domain is a schema, with the system's volume in it and, when the
system names an external location, an external volume over the schema's folder
there."""

import pytest
from tabsdata_dev.common.systems import systems
from tabsdata_dev.common.systems.errors import TdxError

CONFIG = {
    "HOST": "https://dbc-1.cloud.databricks.com",
    "TOKEN": "tok",
    "WAREHOUSE_ID": "wh",
    "CATALOG": "cat",
    "VOLUME": "",
    "EXTERNAL_VOLUME": "",
    "EXTERNAL_LOCATION": "",
    "EXTERNAL_ROLE": "",
}


def backend():
    return systems.get("databricks")


def test_a_domain_gets_no_volume_by_default():
    assert backend()._extra_domain_sql(dict(CONFIG), "d1") == []


def test_a_domain_gets_the_systems_volume():
    meta = {**CONFIG, "VOLUME": "stage"}
    assert backend()._extra_domain_sql(meta, "d1") == [
        "CREATE VOLUME IF NOT EXISTS `cat`.`d1`.`stage`"
    ]


def test_a_domain_gets_an_external_volume_over_its_own_folder():
    meta = {
        **CONFIG,
        "VOLUME": "stage",
        "EXTERNAL_VOLUME": "ext",
        "EXTERNAL_LOCATION": "s3://bkt/tdd/dbx/",
    }
    assert backend()._extra_domain_sql(meta, "d1") == [
        "CREATE VOLUME IF NOT EXISTS `cat`.`d1`.`stage`",
        (
            "CREATE EXTERNAL VOLUME IF NOT EXISTS `cat`.`d1`.`ext`"
            " LOCATION 's3://bkt/tdd/dbx/d1'"
        ),
    ]


def test_a_domains_descriptor_gives_its_external_volume_url_and_path():
    meta = {**CONFIG, "EXTERNAL_VOLUME": "ext", "EXTERNAL_LOCATION": "gs://bkt/x"}
    domain = backend().domain_meta(meta, "d1", "")
    assert domain["EXTERNAL_VOLUME"] == "ext"
    assert domain["EXTERNAL_VOLUME_URL"] == "gs://bkt/x/d1"
    assert domain["EXTERNAL_VOLUME_PATH"] == "/x/d1"
    assert "EXTERNAL_VOLUME_URL" not in backend().domain_meta(dict(CONFIG), "d1", "")


def test_the_role_behind_the_external_location_is_only_recorded():
    role = "arn:aws:iam::123456789012:role/staging"
    plain = {**CONFIG, "EXTERNAL_VOLUME": "ext", "EXTERNAL_LOCATION": "s3://bkt/x"}
    meta = {**plain, "EXTERNAL_ROLE": role}
    assert backend().complete_plan("databricks", dict(meta))["EXTERNAL_ROLE"] == role
    assert backend().domain_meta(meta, "d1", "")["EXTERNAL_ROLE"] == role
    assert backend()._extra_domain_sql(meta, "d1") == backend()._extra_domain_sql(
        plain, "d1"
    )


@pytest.mark.parametrize(
    "volume, location, message",
    [
        ("ext", "", "go together"),
        ("", "s3://bkt/x", "go together"),
        ("ext", "/Volumes/x", "not a cloud URL"),
    ],
)
def test_an_external_volume_needs_its_name_and_a_cloud_url(volume, location, message):
    meta = {**CONFIG, "EXTERNAL_VOLUME": volume, "EXTERNAL_LOCATION": location}
    with pytest.raises(TdxError, match=message):
        backend().complete_plan("databricks", meta)


def test_a_system_without_an_external_volume_is_planned_as_before():
    planned = backend().complete_plan("databricks", dict(CONFIG))
    assert planned["LOCATION"] == "databricks://dbc-1.cloud.databricks.com/cat"


def test_an_azure_volumes_path_is_the_one_in_its_container():
    meta = {
        **CONFIG,
        "EXTERNAL_VOLUME": "ext",
        "EXTERNAL_LOCATION": "abfss://box@acct.dfs.core.windows.net/tdd",
    }
    assert backend().domain_meta(meta, "d1", "")["EXTERNAL_VOLUME_PATH"] == "/tdd/d1"
