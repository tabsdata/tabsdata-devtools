#
# Copyright 2026 Tabsdata Inc.
#

"""`tdd admin` against stand-in aws, az and gcloud, and a stand-in tdd-exe
serving the systems' descriptors: what each CLI is handed, what it is not, and
that nothing it needed on disk outlives the run -- a SIGTERM or a Ctrl-C
included."""

import json
import os
import pathlib
import shutil
import signal
import subprocess
import sys
import tempfile
import time

import pytest
from tabsdata_dev.tool import admin
from tabsdata_dev.tool.admin import scratch

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="tdd admin is not supported on Windows"
)

KEY = {
    "type": "service_account",
    "client_email": "admin@p1.iam.gserviceaccount.com",
    "private_key": "-----X-----\n",
}
META = {
    "adminaws": {
        "ACCOUNT_ID": "123456789012",
        "ADMIN_USER": "admin1",
        "ACCESS_KEY_NAME": "tdd-admin",
        "ACCESS_KEY": "AKIAEXAMPLE",
        "SECRET_KEY": "s3cr'et",
        "EXPIRES_ON": "",
    },
    "adminazure": {
        "ADMIN_USER": "tabsdata-dev-admin",
        "APP_REGISTRATION_NAME": "tabsdata-dev-admin",
        "SECRET_NAME": "tdd-admin",
        "TENANT_ID": "t-1",
        "CLIENT_ID": "c-1",
        "SECRET_VALUE": "sv",
        "EXPIRES_ON": "2027-11-15",
    },
    "admingcp": {
        "PROJECT_ID": "p1",
        "SERVICE_ACCOUNT_NAME": "admin",
        "ORGANIZATION_ID": "42",
        "ADMIN_USER": KEY["client_email"],
        "SECRET_JSON": json.dumps(KEY),
        "EXPIRES_ON": "",
    },
}


def _descriptor(fake, name, system, meta):
    """System `name` of type `system` in the stand-in store."""
    (fake.store / f"{name}.json").write_text(
        json.dumps({"system": system, "name": name, "meta": meta})
    )


@pytest.fixture
def fake(tmp_path, monkeypatch, resource_folder):
    """aws, az, gcloud and tdd-exe stand-ins first on PATH, a store holding the
    three default systems, a temp folder of the test's own; returns where the
    stand-ins write."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name in ("aws", "az", "gcloud"):
        shutil.copy(resource_folder / "fake_cli.sh", bin_dir / name)
        (bin_dir / name).chmod(0o755)
    shutil.copy(resource_folder / "fake_tdd_exe.sh", bin_dir / "tdd-exe")
    (bin_dir / "tdd-exe").chmod(0o755)
    out, temp, store = (tmp_path / d for d in ("out", "temp", "store"))
    for d in (out, temp, store):
        d.mkdir()
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_DIR", str(out))
    monkeypatch.setenv("FAKE_DESCRIPTORS", str(store))
    monkeypatch.setenv("FAKE_ACCOUNT", "123456789012")
    monkeypatch.setenv("FAKE_ARN", "arn:aws:iam::123456789012:user/admin1")
    monkeypatch.setenv("TMPDIR", str(temp))
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    monkeypatch.delenv("TDD_DIR", raising=False)  # tdd-exe from PATH: the stand-in
    monkeypatch.delenv("_TDD_TOOL", raising=False)
    for k in (
        "AWS_REGION",
        "AWS_DEFAULT_REGION",
        "AZURE_CONFIG_DIR",
        "CLOUDSDK_CONFIG",
    ):
        monkeypatch.delenv(k, raising=False)
    made = type("Fake", (), {"out": out, "temp": temp, "store": store})
    for system, meta in META.items():
        _descriptor(made, system, system, meta)
    return made


def _run(argv, monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["admin", "--format", "json", *argv])
    code = admin.main()
    out, err = capsys.readouterr()
    events = [json.loads(x) for x in out.splitlines() if x.startswith("{")]
    return code, events, err


def _env(fake, name) -> dict[str, str]:
    lines = (fake.out / f"{name}.env").read_text().splitlines()
    return dict(line.split("=", 1) for line in lines if "=" in line)


def _calls(fake, name) -> list[str]:
    return (fake.out / f"{name}.calls").read_text().splitlines()


def test_aws_runs_with_the_descriptors_key_and_nothing_of_the_users(
    fake, monkeypatch, capsys
):
    monkeypatch.setenv("AWS_PROFILE", "personal")
    monkeypatch.setenv("AWS_SESSION_TOKEN", "sso-token")
    monkeypatch.setenv("_TDD_CRYPTO_KEY", "a-key-for-the-test-only")
    monkeypatch.setenv("ADMINAWS__ACCESS_KEY", "left-from-a-create")
    code, _, _ = _run(["aws", "s3", "ls", "--recursive"], monkeypatch, capsys)
    assert code == 0
    assert _calls(fake, "aws") == ["s3 ls --recursive"]
    env = _env(fake, "aws")
    assert (
        env["AWS_ACCESS_KEY_ID"] == "AKIAEXAMPLE"
    )  # the descriptor's, not the variable's
    assert env["AWS_SECRET_ACCESS_KEY"] == "s3cr'et"
    assert env["AWS_ACCOUNT_ID"] == "123456789012"
    assert env["AWS_CONFIG_FILE"] == env["AWS_SHARED_CREDENTIALS_FILE"] == os.devnull
    assert env["AWS_DEFAULT_REGION"] == "us-east-1"
    assert "AWS_PROFILE" not in env and "AWS_SESSION_TOKEN" not in env
    assert not [k for k in env if k.startswith("ADMINAWS__")]
    assert "_TDD_CRYPTO_KEY" not in env


def test_a_failing_command_is_one_error_carrying_its_status(fake, monkeypatch, capsys):
    code, events, _ = _run(["aws", "fail"], monkeypatch, capsys)
    assert code == 1
    assert events[-1]["event"] == "error" and events[-1]["status"] == 3


def test_aws_status_names_the_account_and_user(fake, monkeypatch, capsys):
    code, events, _ = _run(["aws", "--status"], monkeypatch, capsys)
    assert code == 0, events
    assert events[-1]["account"] == "123456789012"
    assert events[-1]["arn"] == "arn:aws:iam::123456789012:user/admin1"
    assert _calls(fake, "aws") == [
        "sts get-caller-identity --output json --no-cli-pager"
    ]


def test_status_fails_when_the_key_is_someone_elses(fake, monkeypatch, capsys):
    monkeypatch.setenv("FAKE_ARN", "arn:aws:iam::123456789012:user/intern")
    code, events, _ = _run(["aws", "--status"], monkeypatch, capsys)
    assert code == 1 and "not ADMIN_USER 'admin1'" in events[-1]["message"]


def test_a_blank_credential_fails_naming_it_before_any_call(fake, monkeypatch, capsys):
    _descriptor(fake, "adminaws", "adminaws", META["adminaws"] | {"SECRET_KEY": ""})
    code, events, _ = _run(["aws", "s3", "ls"], monkeypatch, capsys)
    assert code == 1
    assert events[-1]["message"].startswith("system 'adminaws' has no SECRET_KEY")
    assert not (fake.out / "aws.calls").exists()


def test_a_system_the_store_lacks_is_the_error(fake, monkeypatch, capsys):
    code, events, _ = _run(["aws", "--sys", "nosuch", "s3", "ls"], monkeypatch, capsys)
    assert code == 1
    assert events[-1]["message"] == (
        "cannot read system 'nosuch': no system named nosuch in the store"
    )


def test_a_system_of_another_type_is_refused(fake, monkeypatch, capsys):
    code, events, _ = _run(
        ["aws", "--sys", "admingcp", "s3", "ls"], monkeypatch, capsys
    )
    assert code == 1 and "takes a 'adminaws' one" in events[-1]["message"]
    assert not (fake.out / "aws.calls").exists()


def test_sys_picks_another_system(fake, monkeypatch, capsys):
    prod = META["adminaws"] | {"ACCESS_KEY": "AKIAPROD", "SECRET_KEY": "prod"}
    _descriptor(fake, "adminaws_prod", "adminaws", prod)
    code, _, _ = _run(
        ["aws", "--sys", "adminaws_prod", "s3", "ls"], monkeypatch, capsys
    )
    assert code == 0
    assert _env(fake, "aws")["AWS_ACCESS_KEY_ID"] == "AKIAPROD"
    assert _calls(fake, "aws") == ["s3 ls"]


def test_az_signs_in_to_a_scratch_folder_it_removes(fake, monkeypatch, capsys):
    code, events, _ = _run(["az", "--status"], monkeypatch, capsys)
    assert code == 0, events
    login, show = _calls(fake, "az")
    assert login.split() == [
        "login",
        "--service-principal",
        "--tenant",
        "t-1",
        "--username",
        "c-1",
        "--password",
        "sv",
        "--allow-no-subscriptions",
        "--output",
        "none",
    ]
    assert show == "account show --output json"
    assert events[-1]["tenant"] == "t-1" and events[-1]["client_id"] == "c-1"
    config = pathlib.Path(_env(fake, "az")["AZURE_CONFIG_DIR"])
    assert config.parent.name.startswith(scratch.PREFIX)
    assert config.parent.parent == fake.temp
    assert list(fake.temp.iterdir()) == []  # the scratch folder is gone


def test_a_failed_az_login_is_the_error_and_runs_nothing(fake, monkeypatch, capsys):
    monkeypatch.setenv("FAKE_LOGIN_STATUS", "1")
    code, events, _ = _run(["az", "group", "list"], monkeypatch, capsys)
    assert code == 1 and "az login failed" in events[-1]["message"]
    assert len(_calls(fake, "az")) == 1
    assert list(fake.temp.iterdir()) == []


def test_gcp_hands_gcloud_the_key_in_a_file_removed_after(fake, monkeypatch, capsys):
    code, events, _ = _run(["gcloud", "--status"], monkeypatch, capsys)
    assert code == 0, events
    env = _env(fake, "gcloud")
    key = env["CLOUDSDK_AUTH_CREDENTIAL_FILE_OVERRIDE"]
    assert env["GOOGLE_APPLICATION_CREDENTIALS"] == key
    assert env["CLOUDSDK_CORE_PROJECT"] == "p1"
    assert json.loads((fake.out / "gcloud.key").read_text()) == KEY
    assert not pathlib.Path(key).exists()
    assert list(fake.temp.iterdir()) == []
    assert _calls(fake, "gcloud") == [
        "organizations describe 42 --format json",
        "projects describe p1 --format json",
    ]
    assert events[-1]["organization"] == "42"
    assert events[-1]["service_account"] == KEY["client_email"]


def test_gcp_status_refuses_a_key_of_another_account(fake, monkeypatch, capsys):
    other = META["admingcp"] | {"ADMIN_USER": "other@p1.iam.gserviceaccount.com"}
    _descriptor(fake, "admingcp", "admingcp", other)
    code, events, _ = _run(["gcloud", "--status"], monkeypatch, capsys)
    assert code == 1 and "service account" in events[-1]["message"]
    assert not (fake.out / "gcloud.calls").exists()


def test_status_takes_no_command(fake, monkeypatch, capsys):
    code, events, _ = _run(["aws", "--status", "s3", "ls"], monkeypatch, capsys)
    assert code == 1 and "--status runs no command" in events[-1]["message"]


def test_the_leading_options_and_the_cli_s_own():
    assert admin.split_leading(["--sys", "x", "--status"]) == ("x", True, [])
    assert admin.split_leading(["--sys=x", "--", "--status"]) == (
        "x",
        False,
        ["--status"],
    )
    assert admin.split_leading(["s3", "--sys", "x"]) == (
        None,
        False,
        ["s3", "--sys", "x"],
    )


def test_refused_on_windows(fake, monkeypatch, capsys):
    monkeypatch.setattr(admin.sys, "platform", "win32")
    code, events, _ = _run(["aws", "s3", "ls"], monkeypatch, capsys)
    assert (
        code == 1 and events[-1]["message"] == "tdd admin is not supported on Windows"
    )


def test_sweep_removes_the_folders_of_runs_that_are_gone(tmp_path):
    import fcntl

    dead = tmp_path / f"{scratch.PREFIX}dead"
    dead.mkdir()
    (dead / scratch.LOCK).touch()
    live = tmp_path / f"{scratch.PREFIX}live"
    live.mkdir()
    with (live / scratch.LOCK).open("w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        assert scratch.sweep(tmp_path) == [dead]
    assert not dead.exists() and live.exists()


@pytest.mark.parametrize("how", ["sigterm", "ctrl-c"])
@pytest.mark.parametrize("cloud", ["az", "gcloud"])
def test_the_scratch_folder_goes_when_the_run_is_stopped(fake, how, cloud):
    """A SIGTERM to `tdd admin` alone, or a Ctrl-C to its process group (what
    a terminal sends): the CLI is stopped and the scratch folder removed."""
    run = "from tabsdata_dev.tool.admin import main; raise SystemExit(main())"
    child = subprocess.Popen(
        [sys.executable, "-c", run, cloud, "sleep"],
        env=os.environ.copy(),
        start_new_session=True,
    )
    program = admin.CLOUDS[cloud].program
    marker = fake.out / f"{program}.scratch"
    deadline = time.monotonic() + 20
    while not marker.exists() and time.monotonic() < deadline:
        time.sleep(0.1)
    assert marker.exists(), "the CLI never started"
    folder = pathlib.Path(marker.read_text().strip()).parent
    assert folder.is_dir()
    if how == "sigterm":
        child.send_signal(signal.SIGTERM)
    else:
        os.killpg(child.pid, signal.SIGINT)
    assert child.wait(20) == 1
    assert not folder.exists()
    assert list(fake.temp.iterdir()) == []
