#
# Copyright 2026 Tabsdata Inc.
#

"""adminaws, adminazure, admingcp: a cloud account's administrator credentials
as credential-only systems -- their fields, their 1Password items, the GCP key
check, no domains and no port slot -- and `tdd admin`, which defaults to them."""

import json
import pathlib

import pytest
from tabsdata_dev.common.systems import onepassword, systems

ROOT = pathlib.Path(__file__).resolve().parents[5]
FIELDS = {
    "adminaws": [
        "account_id",
        "admin_user",
        "access_key_name",
        "access_key",
        "secret_key",
        "expires_on",
    ],
    "adminazure": [
        "admin_user",
        "app_registration_name",
        "secret_name",
        "tenant_id",
        "client_id",
        "secret_value",
        "expires_on",
    ],
    "adminsnowflake": [
        "account",
        "account_locator",
        "admin_user",
        "pat_name",
        "pat",
        "role",
        "warehouse",
        "expires_on",
    ],
    "admingcp": [
        "project_id",
        "service_account_name",
        "organization_id",
        "admin_user",
        "secret_json",
        "expires_on",
    ],
}
SECRETS = {"access_key", "secret_key", "secret_value", "secret_json", "pat"}
# What a create may leave blank: a secret's expiry, but for Snowflake, whose
# PAT always expires -- there the warehouse.
OPTIONAL = {"adminsnowflake": ["WAREHOUSE"]}
KEY = {"type": "service_account", "client_email": "admin@p1.iam.gserviceaccount.com"}


@pytest.mark.parametrize("slug", sorted(FIELDS))
def test_an_admin_system_holds_credentials_and_nothing_else(slug):
    cls = systems.get_class(slug)
    assert (cls.hosting, cls.nature) == ("remote", "cloud_admin")
    assert not (cls.supports_models or cls.supports_data or cls.supports_purge)
    opts = {o.name: o for o in systems.get(slug).options()}
    assert [n.lower() for n in opts] == FIELDS[slug]
    assert {n.lower() for n, o in opts.items() if o.secret} == SECRETS & set(
        FIELDS[slug]
    )
    assert [n for n, o in opts.items() if not o.required] == OPTIONAL.get(
        slug, ["EXPIRES_ON"]
    )


@pytest.mark.parametrize("slug", sorted(FIELDS))
def test_its_1password_item_keeps_expires_on_apart_from_expires(slug):
    item = onepassword.item(systems.get(slug))
    assert item["title"] == slug.upper()
    assert item["category"] == "API_CREDENTIAL"
    ids = [f["id"] for f in item["fields"]]
    assert ids == [*FIELDS[slug], "expires"]
    types = {f["id"]: f["type"] for f in item["fields"]}
    assert types["expires_on"] == "STRING" and types["expires"] == "DATE"


def _gcp_meta(**over):
    meta = {k.upper(): "v" for k in FIELDS["admingcp"]}
    meta.update(
        ADMIN_USER=KEY["client_email"], SECRET_JSON=json.dumps(KEY), EXPIRES_ON=""
    )
    meta.update(over)
    return meta


def test_the_gcp_key_is_checked_against_the_admin_user():
    gcp = systems.get("admingcp")
    assert gcp.probe_system(_gcp_meta())[0]
    ok, why = gcp.probe_system(_gcp_meta(ADMIN_USER="other@p1.iam.gserviceaccount.com"))
    assert not ok and "not ADMIN_USER" in why
    ok, why = gcp.probe_system(_gcp_meta(SECRET_JSON="{not json"))
    assert not ok and "not JSON" in why
    ok, why = gcp.probe_system(_gcp_meta(SECRET_JSON=json.dumps({"type": "user"})))
    assert not ok and "service account" in why


def test_a_missing_required_field_fails_and_expires_on_may_be_blank():
    aws = systems.get("adminaws")
    meta = {k.upper(): "v" for k in FIELDS["adminaws"]} | {"EXPIRES_ON": ""}
    assert aws.probe_system(meta)[0]
    ok, why = aws.probe_system(meta | {"SECRET_KEY": ""})
    assert not ok and "SECRET_KEY" in why


def test_create_reads_what_a_vault_sweep_exports(monkeypatch):
    """`tdd env set --secrets --vault @admin` names item ADMINAWS's
    fields ADMINAWS__<FIELD>, which is what `tdd system create --type adminaws`
    reads; another account's item (ADMINAWS_PROD) is read with --env-prefix."""
    import argparse

    from tabsdata_dev.common.systems import options

    aws = systems.get("adminaws")
    for key in FIELDS["adminaws"]:
        monkeypatch.setenv(f"ADMINAWS__{key.upper()}", f"main-{key}")
        monkeypatch.setenv(f"ADMINAWS_PROD__{key.upper()}", f"prod-{key}")
    values, refs, _ = options.resolve(aws, argparse.Namespace(), "adminaws")
    assert values["SECRET_KEY"] == "main-secret_key"
    assert refs["SECRET_KEY"] == "ADMINAWS__SECRET_KEY"
    ns = argparse.Namespace(env_prefix="ADMINAWS_PROD")
    values, _, _ = options.resolve(aws, ns, "adminaws_prod")
    assert values["SECRET_KEY"] == "prod-secret_key"


def test_they_take_no_port_slot_and_hold_no_domains():
    assert not set(FIELDS) & set(systems.slot_order())
    assert set(FIELDS) == systems.NO_SLOT
    assert set(FIELDS) <= set(systems.all_slugs())
    for slug in FIELDS:
        assert systems.get_class(slug).supports_domains is False


def test_a_domain_create_is_refused(tmp_path, monkeypatch, capsys):
    from tabsdata_dev.common.systems import constants
    from test_systems import _run_json

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TDD_DIR", str(tmp_path / "tdd"))
    monkeypatch.setenv("_TDD_CRYPTO_KEY", "a-key-for-the-test-only")
    monkeypatch.delenv("_TDD_TOOL", raising=False)
    for key in FIELDS["adminaws"]:
        monkeypatch.setenv(f"ADMINAWS__{key.upper()}", "v")
    rc, events = _run_json(
        capsys, constants.SYS_TOOL, constants.V_CREATE, "--type", "adminaws"
    )
    assert rc == 0, events
    rc, events = _run_json(
        capsys,
        constants.DOM_TOOL,
        constants.V_CREATE,
        "--sys",
        "adminaws",
        "--domain",
        "d1",
    )
    assert rc == 1
    assert "holds no domains" in events[-1]["message"]


def test_tdd_admin_defaults_to_these_systems():
    admin = (
        ROOT
        / "packages/tabsdata-dev-tool-admin/src/python/main/tabsdata_dev/tool/admin/__init__.py"
    ).read_text(encoding="utf-8")
    for slug in FIELDS:
        assert f'"{slug}"' in admin, slug
