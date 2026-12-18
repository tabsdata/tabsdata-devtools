#
# Copyright 2026 Tabsdata Inc.
#

"""What the Snowflake smoke reads of the Snowflake CLI's answers, the
Postgres statements it sends, and how its worker logs are judged."""

import json
import re
import shutil

import pytest
from tabsdata_dev.tool.smoke import configs, pg, snow, workers


def _read(resource_folder, name: str) -> str:
    return (resource_folder / name).read_text(encoding="utf-8")


def test_a_field_is_found_whatever_its_case_and_however_many_statements(
    resource_folder,
):
    """A SHOW answers in lowercase columns, a SELECT in uppercase; a file of
    several statements answers a list per statement."""
    services = _read(resource_folder, "show-services.json")
    assert snow.value(services, "STATUS", {"NAME": "trf_wkr20261218_5"}) == "RUNNING"
    assert snow.value(services, "status", {"name": "absent"}) is None
    reset = _read(resource_folder, "reset-access.json")
    assert len(snow.statements(reset)) == 2
    assert snow.password(reset) == "not-a-real-password"
    assert snow.statements("") == [[]]


def test_a_describe_s_property_and_the_latest_patch(resource_folder):
    described = _read(resource_folder, "describe-pg.json")
    assert snow.prop(described, "host").endswith(".postgres.snowflake.app")
    assert snow.prop(described, "certificate").startswith("-----BEGIN CERTIFICATE-----")
    assert snow.prop(described, "absent") is None
    versions = _read(resource_folder, "versions.json")
    assert snow.largest(versions, "patch", {"version": "V2_6_0"}) == "2"
    assert snow.largest(versions, "patch", {"version": "V9_9_9"}) is None


def test_the_egress_ranges_are_read_from_the_json_inside_a_column(resource_folder):
    assert snow.cidrs(_read(resource_folder, "egress.json")) == [
        "153.45.17.0/24",
        "153.45.93.0/24",
    ]


def test_only_a_grant_with_no_grantor_counts_as_the_install_s(resource_folder):
    """The manifest's five privileges granted at install have an empty
    granted_by; one the installer granted again (the guide's step) has its
    role there, and does not say the install granted it."""
    auto, missing = snow.auto_granted(_read(resource_folder, "grants-auto.json"))
    assert auto == list(snow.MANIFEST_PRIVILEGES) and missing == []
    auto, missing = snow.auto_granted(
        _read(resource_folder, "grants-by-installer.json")
    )
    assert auto == ["BIND SERVICE ENDPOINT", "EXECUTE TASK"]
    assert missing == [
        "CREATE COMPUTE POOL",
        "CREATE EXTERNAL ACCESS INTEGRATION",
        "EXECUTE MANAGED TASK",
    ]


def test_a_specification_s_latest_sequence(resource_folder):
    specs = _read(resource_folder, "specifications.json")
    assert snow.latest(specs, "TD_DATABASE") == ("1", "APPROVED")
    assert snow.latest(specs, "TD_STORAGE") == ("2", "PENDING")
    # a number written as text, and a name in another case, still compare
    assert snow.latest(specs, "TD_LLM_AGENTS") == ("10", "PENDING")
    assert snow.latest(specs, "CON_X") is None


def test_job_services_read_as_pods_feed_the_worker_log_helpers(resource_folder):
    """A settled job service is an ended pod, a running one is not, and one
    with no labels is nobody's worker."""
    listing = json.dumps(snow.pods(_read(resource_folder, "show-services.json")))
    ids = ["wkr20261218-4", "wkr20261218-5", "wkr20261218-6", "wkr20261218-7"]
    assert workers.terminal(listing, ids) == ["wkr20261218-4", "wkr20261218-6"]
    assert workers.pods_left(listing, ids) == [
        "PUB_WKR20261218_4",
        "TRF_WKR20261218_5",
        "SUB_WKR20261218_6",
    ]


def test_the_scram_verifier_is_postgres_s():
    """RFC 7677's test vector, through PostgreSQL's spelling of a verifier."""
    import base64

    salt = base64.b64decode("W22ZaJ0SNY7soEsUEjb6gQ==")
    found = snow.scram_verifier("pencil", salt)
    assert found == (
        "SCRAM-SHA-256$4096:W22ZaJ0SNY7soEsUEjb6gQ=="
        "$WG5d8oPm3OtcPnkdi4Uo7BkeZkBFzpcXkuLmtbsT4qY="
        ":wfPLwcE6nTWhTAmQ7tl2KeoiWGPlZqQxSrmfPwDl2dU="
    )
    assert re.match(r"^SCRAM-SHA-256\$4096:", snow.scram_verifier("x"))


def test_the_postgres_statements_carry_the_verifier_and_nothing_else():
    """One statement a line, the guide's, `\\password` replaced by the
    verifier; a value that could close the quote is refused."""
    verifier = snow.scram_verifier("secret")
    statements = pg.roles_statements(verifier)
    assert statements[0] == "CREATE ROLE tabsdata LOGIN CREATEROLE CREATEDB"
    assert f"ALTER ROLE tabsdata PASSWORD '{verifier}'" in statements
    assert statements[-1] == "CREATE DATABASE tabsdata OWNER tabsdata"
    assert not [s for s in statements if s.startswith("--") or s.endswith(";")]
    with pytest.raises(ValueError):
        pg.roles_statements("x'; DROP ROLE tabsdata; --")


def test_a_secret_file_is_new_and_its_owner_s(tmp_path):
    import os
    import stat
    import sys

    target = tmp_path / "deeper" / "secret"
    target.parent.mkdir()
    target.write_text("old")
    pg.write_secret(target, "new")
    assert target.read_text() == "new"
    if sys.platform != "win32":  # chmod only toggles read-only there
        assert stat.S_IMODE(os.stat(target).st_mode) == 0o600


def test_empty_options_get_the_cloud_s_credentials(tmp_path, resource_folder):
    """snowapp's storage template asks for no credential (`options: {}`), yet
    the mounts need them: --add-options writes AWS's keys in, as scalars."""
    cfg = tmp_path / "apiserver.storage.yaml"
    shutil.copy(resource_folder / "storage-snowapp.yaml", cfg)
    env = {
        "STORD__URI": "s3://bucket/base/",
        "STORS__REGION": "eu-west-1",
        "STORS__ACCESS_KEY": "AKIA",
        "STORS__SECRET_KEY": 'se"cret',
    }
    found = configs.fill_storage(cfg, "aws", env, add_options=True)
    assert found["filled"] == sorted(
        ["ROOT.uri", "BUNDLES.uri", "IMAGES.uri", *configs.OPTION_KEYS["aws"]]
    )
    text = cfg.read_text()
    assert "options: {}" not in text and "${{secret}}" not in text
    assert text.count('        aws_secret_access_key: "se\\"cret"\n') == 3
    assert (
        '      uri: "s3://bucket/base/bundles/"\n      options:\n        aws_region:'
        in text
    )
    # without the flag the template is left as it asks
    shutil.copy(resource_folder / "storage-snowapp.yaml", cfg)
    configs.fill_storage(cfg, "aws", env)
    assert cfg.read_text().count("options: {}") == 3


def _section(name: str, lines: list[str]) -> str:
    rule = "=" * 50
    return f"{rule}\ncontainer: {name}\n{rule}\n" + "".join(f"{ln}\n" for ln in lines)


def test_a_snowapp_log_names_the_pod_s_containers_in_its_tags():
    """A job service has one container, the relay, which tags each line with
    the pod container that wrote it: the pod's last container is found there."""
    lines = [
        "[pod/p/0000-cabundle] ok",
        "[pod/p/0040-begin-execution] begin",
        "[pod/p/0070-function] TDLOG 1",
        "[pod/p/1000-end-execution] end",
    ]
    live = _section("c-function-publisher", lines)
    assert workers.live_problems(live) == []
    assert workers.live_problems(_section("c-function-publisher", lines[:3])) == [
        "no 1000-* container: the pod had not finished"
    ]
    # the event table holds every line: the archive is the live log, whole
    verdict = workers.judge(live, workers.SNOWFLAKE, live)
    assert verdict.problems == []
    cut = _section("c-function-publisher", lines[1:])
    assert workers.judge(cut, workers.SNOWFLAKE, live).problems == []
    lost = _section("c-function-publisher", lines[2:])
    assert workers.judge(lost, workers.SNOWFLAKE, live).problems
    refused = "Archived lines are unavailable: no grant\n"
    verdict = workers.judge(refused, workers.SNOWFLAKE, live)
    assert verdict.problems and not verdict.lasting


def test_pg_check_names_a_missing_pg8000(monkeypatch):
    """The env a run uses was built from the toolset: pg8000 is there. One built
    before it joined lacks it, which the check names instead of the run failing
    with Postgres already billing."""
    import importlib.util

    assert pg.missing() is None
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: None)
    assert pg.missing() == "no module named pg8000"


def test_every_snow_and_pg_subcommand_is_dispatched(monkeypatch):
    """A subcommand the parser knows but the body does not route answers
    `no action given`: pg-check once did."""
    import io

    from tabsdata_dev.tool.smoke import engine

    monkeypatch.setattr("sys.stdin", io.StringIO("[]"))
    monkeypatch.setattr("sys.argv", ["_smoke", "pg-check"])
    assert engine.main() == 0
    monkeypatch.setattr("sys.stdin", io.StringIO("[]"))
    monkeypatch.setattr("sys.argv", ["_smoke", "snow-cidrs"])
    assert engine.main() == 0


def test_a_refused_login_is_retried_and_any_other_error_is_not(monkeypatch, tmp_path):
    """A password Snowflake has just reset is refused for a while (SQLSTATE
    28000): the login waits it out. Anything else fails at once, and so does
    the last refusal."""
    import pg8000.native

    ca = tmp_path / "ca.pem"
    ca.write_text("")
    monkeypatch.setattr(pg.ssl, "create_default_context", lambda cafile: None)
    refused = pg8000.native.DatabaseError({"C": "28000", "M": "authentication failed"})
    other = pg8000.native.DatabaseError({"C": "3D000", "M": "no such database"})

    def connecting(answers):
        calls = []

        def connection(*args, **kwargs):
            calls.append(args)
            answer = answers[len(calls) - 1]
            if isinstance(answer, Exception):
                raise answer
            return answer

        monkeypatch.setattr(pg8000.native, "Connection", connection)
        return calls

    said, slept = [], []
    calls = connecting([refused, refused, "connected"])
    got = pg.connect("u", "p", "h", 5432, "d", ca, said.append, sleep=slept.append)
    assert got == "connected" and len(calls) == 3 and len(slept) == 2
    assert "login refused (attempt 1/" in said[0]

    calls = connecting([other])
    with pytest.raises(pg8000.native.DatabaseError):
        pg.connect("u", "p", "h", 5432, "d", ca, said.append, sleep=slept.append)
    assert len(calls) == 1

    calls = connecting([refused, refused])
    with pytest.raises(pg8000.native.DatabaseError):
        pg.connect(
            "u", "p", "h", 5432, "d", ca, said.append, attempts=2, sleep=slept.append
        )
    assert len(calls) == 2
