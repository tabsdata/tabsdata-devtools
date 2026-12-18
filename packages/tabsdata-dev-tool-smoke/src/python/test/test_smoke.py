#
# Copyright 2026 Tabsdata Inc.
#

"""The smoke scripts this package carries, and the tool that exports them.

They are shell, so most of what can be checked without a cluster is checked by
reading them -- which is enough for the contracts that have actually broken: a
required option quietly gaining a default, a value substituted into YAML in a
shape tdkserver refuses, a run writing to the developer's kubeconfig.
"""

import pathlib

import pytest
from tabsdata_dev.common.core import render
from tabsdata_dev.tool import smoke


def _engine(resource_folder, function: str, *args, **kwargs):
    """Run one function of the smoke engine, _common.sh, with these arguments
    passed through untouched (engine.sh)."""
    import os
    import subprocess

    return subprocess.run(
        [
            "bash",
            resource_folder / "engine.sh",
            smoke.scripts_dir() / "_common.sh",
            function,
            *args,
        ],
        check=kwargs.pop("check", False),
        capture_output=True,
        text=True,
        env={**os.environ, "SMOKE_ENGINE": _smoke_engine()},
        **kwargs,
    )


def _smoke_engine() -> str:
    """The toolset's `_smoke` program, beside the python running the tests."""
    import shutil
    import sys

    found = shutil.which("_smoke", path=str(pathlib.Path(sys.executable).parent))
    assert found, "no _smoke beside this python: reinstall the tdd dir"
    return found


def test_the_package_carries_every_script_and_the_engine_they_share():
    names = {p.name for p in smoke.scripts()}
    assert names == {
        "_common.sh",
        "smoke-km.sh",
        "smoke-eks.sh",
        "smoke-gke.sh",
        "smoke-aks.sh",
        "smoke-snow.sh",
    }, names
    # _common.sh is not a test but the stage engine every one of them sources:
    # exported without it, the other four cannot run, so it is listed first
    assert smoke.scripts()[0].name == smoke.SHARED


def test_export_writes_runnable_copies_and_will_not_silently_replace_them(tmp_path):
    """The reason to export is to edit, so overwriting is the one behaviour that
    loses work -- and a wheel carries no file mode, so an export that did not set
    one would hand over four scripts nobody can run."""
    out = render.Renderer("smoke", fmt="json")
    target = tmp_path / "somewhere" / "deeper"
    assert smoke.export(target, force=False, out=out) == 0
    written = sorted(p.name for p in target.glob("*.sh"))
    assert written == sorted(p.name for p in smoke.scripts())
    for script in target.glob("*.sh"):
        assert script.stat().st_mode & 0o111, script.name

    (target / "smoke-eks.sh").write_text("# mine now\n")
    assert smoke.export(target, force=False, out=out) == 1  # refused
    assert (target / "smoke-eks.sh").read_text() == "# mine now\n"
    assert smoke.export(target, force=True, out=out) == 0
    assert (target / "smoke-eks.sh").read_text() != "# mine now\n"


def test_every_smoke_script_leaves_a_foreign_venv_before_creating_one():
    """A developer runs these from the shell they work in, which is usually
    standing in a venv -- and `tdd venv create` refuses under one tdd did not
    activate. Each script leaves it first, with --force, which is the only form
    that leaves a venv tdd did not enter. km had this already but without
    --force, so the very case it guarded against still got through."""
    scripts = smoke.scripts_dir()
    found = sorted(scripts.glob("smoke-*.sh"))
    assert found, "no smoke scripts found"
    for path in found:
        text = path.read_text()
        assert "tdd venv deactivate --force" in text, path.name
        # and not the silent unforced form it replaced: with no --force it cannot
        # leave a venv tdd did not enter, which is the only case worth guarding
        assert "tdd venv deactivate >/dev/null" not in text, path.name
        # before the create, not after it
        assert text.index("tdd venv deactivate --force") < text.index(
            "tdd venv create --name"
        ), path.name


def test_every_cluster_smoke_runs_on_its_own_copy_of_the_kubeconfig():
    """`--kube-config` picks the FILE, `--kube-context` picks the cluster, and
    the run must leave both alone: a developer's current context belongs to
    whatever else they have open. But tdkserver reads the cluster and namespace
    from the kubeconfig's CURRENT context, and `venv update`, `config` and
    `delete` take no --context to say otherwise -- so the run copies the file,
    makes the copy current on its own context and namespace, and points
    tdkserver at that. Nothing is borrowed, so nothing has to be given back."""
    root = smoke.scripts_dir()
    for path in sorted(root.glob("smoke-*.sh")):
        text = path.read_text()
        if "KUBECTL=(" not in text:
            continue
        assert 'cp "$KUBECONFIG_OPT" "$RUN_KUBECONFIG"' in text, path.name
        assert (
            'KUBECTL=(kubectl --kubeconfig "$RUN_KUBECONFIG" --context "$CONTEXT")'
            in text
        ), path.name
        # what the developer passed in is only ever read
        for line in text.splitlines():
            if line.lstrip().startswith("#"):
                continue
            if "config use-context" in line or "config set-context" in line:
                assert "$KUBECONFIG_OPT" not in line, (path.name, line.strip())
        # and with nothing borrowed there is nothing to restore
        assert "PREV_CONTEXT" not in text and "PREV_NAMESPACE" not in text, path.name


def test_every_cluster_smoke_requires_the_options_it_cannot_guess():
    """A cluster run reaches a named cluster, and there is no sane default for
    which one -- so the four that name it are required and common_help paints
    them red. The namespace and the index are not among them: the run's own
    --name makes a namespace, and no index means whatever uv already uses."""
    root = smoke.scripts_dir()
    needed = {"--name", "--kube-config", "--kube-context", "--td-version"}
    for path in sorted(root.glob("smoke-*.sh")):
        text = path.read_text()
        if "KUBECTL=(" not in text:
            continue
        declared = text.split('REQUIRED_OPTIONS="', 1)[1].split('"', 1)[0].split()
        assert set(declared) == needed, (path.name, declared)
        # the page is painted by the same engine every tdd command uses
        assert 'common_help "$REQUIRED_OPTIONS"' in text, path.name


def test_every_cluster_smoke_fills_its_storage_as_its_own_cloud():
    """One fill for the three clouds (`tdd _smoke fill-storage`, its scalars
    pinned in test_configs), each script naming its own: the map is what knows
    a cloud's option keys. Every cluster script, found the way the context test
    finds them, so a new cloud's script is held to it the day it is written."""
    clouds = {"eks": "aws", "gke": "gcp", "aks": "azure"}
    cluster = [
        p
        for p in sorted(smoke.scripts_dir().glob("smoke-*.sh"))
        if "KUBECTL=(" in p.read_text()
    ]
    assert cluster, "no kubectl-using smoke scripts found"
    for path in cluster:
        cloud = clouds[path.stem.split("-")[1]]
        call = (
            'common_run tdd _smoke fill-storage --file "$CONFIGS/apiserver.storage.yaml"'
            f" --cloud {cloud}"
        )
        assert call in path.read_text(), path.name


def test_every_cluster_smoke_collects_the_cluster_s_account_of_a_failure():
    """`Init job 'ins-dbmanager' failed` names the job and stops; the reason is in
    the pod, and the next run's clean-previous deletes the namespace it is in. So
    the failure hook pulls pods, jobs, events and the failed pods' logs into the
    log while they still exist -- init containers included, since a tabsdata pod
    does its real work in them and plain `kubectl logs` shows none of it."""
    root = smoke.scripts_dir()
    common = (root / "_common.sh").read_text()
    assert "common_k8s_report()" in common
    # the three things that make it usable inside a failure report
    assert "--all-containers=true" in common and "--prefix" in common
    assert "--previous" in common
    assert "--request-timeout=" in common, "a dead cluster must not hang the report"
    for path in sorted(root.glob("smoke-*.sh")):
        text = path.read_text()
        if "KUBECTL=(" not in text:
            continue
        hook = text.split("common_on_stage_failed() {", 1)[1].split("\n}", 1)[0]
        assert "common_k8s_report" in hook, path.name


def test_the_cloud_smokes_check_placeholders_against_the_init_configs():
    """A named value supplied in one file is supplied for all (tdkserver's
    rule), so each cloud script copies the configs as init wrote them before
    the first fill, and placeholders-left compares against that copy."""
    copy = 'common_run cp -R "$CONFIGS" "$WORK/configs.init"'
    check = (
        'common_run tdd _smoke placeholders-left --dir "$CONFIGS"'
        ' --init-dir "$WORK/configs.init"'
    )
    for name in ("smoke-eks.sh", "smoke-aks.sh", "smoke-gke.sh"):
        text = (smoke.scripts_dir() / name).read_text()
        assert text.index("common_stage configure") < text.index(copy), name
        assert text.index(copy) < text.index("common_fill_placeholder"), name
        assert text.index(copy) < text.index(check), name


def test_the_gke_smoke_fills_the_database_ca_before_checking_placeholders():
    """Cloud SQL signs with a per-instance CA, so gke's dbmanager template is the
    only one asking for the certificate inline as a `secret:` -- eks, aks and
    fargate name a path tdkserver fills from a bundle baked into the image. The
    domain carries the PEM; the run has to put it in before it declares the
    config complete."""
    gke = smoke.scripts_dir() / "smoke-gke.sh"
    lines = gke.read_text().splitlines()

    def called(name: str) -> int:
        # the call, not a comment that discusses it
        return next(
            i
            for i, line in enumerate(lines)
            if name in line and not line.lstrip().startswith("#")
        )

    assert "tdk_database_ssl_root_cert_pem" in "\n".join(lines)
    assert called("common_fill_pem") < called("tdd _smoke placeholders-left")


def test_the_help_reads_long_form_first():
    """An option with both forms reads long then short, as everywhere else in
    tdd -- a hand-aligned page gets that wrong on its own. How a page is painted
    is test_screen's."""
    for path in smoke.scripts_dir().glob("smoke-*.sh"):
        text = path.read_text()
        assert "  -f, --force" not in text, path.name
        assert "  -h, --help" not in text, path.name
        assert "  --force, -f" in text and "  --help, -h" in text, path.name


def test_the_powershell_family_runs_its_own_scripts(monkeypatch):
    """A family is the shell the user is in: under PowerShell the tool lists,
    resolves and runs the .ps1 scripts -- those written so far -- through
    pwsh -File, and names its own choices for one it does not have."""
    import argparse

    import pytest
    from tabsdata_dev.common.core.errors import ToolError

    monkeypatch.setenv("_TDD_SHELL_FAMILY", "powershell")
    names = [p.name for p in smoke.scripts()]
    assert names[0] == "_common.ps1" and "smoke-km.ps1" in names, names
    assert all(n.endswith(".ps1") for n in names), names
    for spelling in ("km", "smoke-km", "smoke-km.ps1", "smoke-km.sh"):
        assert smoke.resolve_script(spelling).name == "smoke-km.ps1", spelling
    absent = sorted(
        set(smoke.script_names(smoke.FAMILIES["unix"])) - set(smoke.script_names())
    )
    for name in absent:
        with pytest.raises(ToolError, match="one of: "):
            smoke.resolve_script(name)

    calls = []

    class Done:
        returncode = 0

    monkeypatch.setattr(
        smoke.proc, "run", lambda argv, **_: calls.append(argv) or Done()
    )
    out = render.Renderer("smoke", fmt="json")
    args = argparse.Namespace(action="run", script="km", script_options=[])
    assert smoke.body(args, out, script_args=["--name", "x"]) == 0
    assert calls[0][:3] == ["pwsh", "-NoProfile", "-File"]
    assert calls[0][3].endswith("smoke-km.ps1") and calls[0][4:] == ["--name", "x"]


def _help_options(text: str) -> list[str]:
    """The options a script's help page lists, in order."""
    import re

    page = text.split("options:", 1)[1].split("\n\n", 1)[0]
    return re.findall(r"^  (--[a-z-]+)", page, flags=re.MULTILINE)


def _stages(text: str) -> list[str]:
    import re

    return re.findall(
        r"^\s*common_stage (?:--continue )?([a-z0-9-]+)", text, flags=re.MULTILINE
    )


def test_every_powershell_script_is_its_bash_twin():
    """The same command in both families: a .ps1 script has its .sh, takes the
    same options and runs the same stages, in order."""
    unix, powershell = smoke.FAMILIES["unix"], smoke.FAMILIES["powershell"]
    for ps1 in smoke.scripts(powershell):
        sh = ps1.with_suffix(unix.suffix)
        assert sh.is_file(), ps1.name
        if ps1.name == powershell.shared:
            continue
        ps1_text, sh_text = ps1.read_text(), sh.read_text()
        assert _help_options(ps1_text) == _help_options(sh_text), ps1.name
        assert _stages(ps1_text) == _stages(sh_text), ps1.name


def test_a_stage_whose_setup_failed_is_skipped_not_failed_again(
    tmp_path, resource_folder
):
    """A --continue stage that sets something up fails once, counted; the
    stage that would check it is skipped, saying why, rather than failing a
    second time over the same cause -- and the run still completes."""
    import os
    import subprocess

    done = subprocess.run(
        [
            "bash",
            resource_folder / "stage_skip.sh",
            smoke.scripts_dir() / "_common.sh",
            tmp_path / "run.log",
        ],
        check=False,
        capture_output=True,
        text=True,
        env={**os.environ, "SMOKE_ENGINE": _smoke_engine(), "NO_COLOR": "1"},
    )
    assert done.returncode == 0, done.stdout + done.stderr
    out = done.stdout
    assert "skipped -- setup did not complete" in out, out
    assert "· check (skipped)" in out, out
    assert "✗ setup (failed after" in out, out
    assert "✓ cleanup" in out, out
    assert "COMPLETED, 1 stage(s) failed and were continued" in out, out


def test_a_probe_that_waiting_cannot_change_ends_its_retries(tmp_path, resource_folder):
    """A probe exiting $COMMON_FINAL is not retried again: the stage fails at
    that attempt instead of spending the rest of its wait."""
    import os
    import subprocess

    counter = tmp_path / "attempts"
    done = subprocess.run(
        [
            "bash",
            resource_folder / "retry_final.sh",
            smoke.scripts_dir() / "_common.sh",
            tmp_path / "run.log",
            counter,
        ],
        check=False,
        capture_output=True,
        text=True,
        env={**os.environ, "SMOKE_ENGINE": _smoke_engine(), "NO_COLOR": "1"},
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert counter.read_text().count("x") == 2
    assert "failed on attempt 2/30, and waiting cannot change it" in done.stdout
    ps1 = (smoke.scripts_dir() / "_common.ps1").read_text()
    assert "$script:COMMON_FINAL = 97" in ps1
    assert "if ($rc -eq $script:COMMON_FINAL) {" in ps1


def test_the_eks_smoke_sets_up_worker_logs_and_skips_their_check_without_them():
    """The apiserver's IAM role is made (or reused) before init, which only then
    annotates the service account with it; a run that could not make it says
    so and skips the check, and only a role this run created is deleted."""
    text = (smoke.scripts_dir() / "smoke-eks.sh").read_text()
    stages = _stages(text)
    assert stages.index("namespace") + 1 == stages.index("worker-logs-setup")
    assert stages.index("worker-logs-setup") + 1 == stages.index("init")
    # cleanup twice: the --keep branch and the other
    assert stages[-3:] == ["worker-logs", "cleanup", "cleanup"], stages
    names = text.split("STAGE_NAMES=(", 1)[1].split("\n. ", 1)[0]
    assert "namespace worker-logs-setup init" in names
    assert 'STAGE_NAMES[${#STAGE_NAMES[@]}]="worker-logs"' in names

    assert "common_stage --continue worker-logs-setup " in text
    assert "common_stage --continue worker-logs " in text
    assert "    WORKER_LOGS=1\n" in text

    init = text.split("common_stage init ", 1)[1].split("common_stage ", 1)[0]
    assert '[ -z "$WORKER_LOGS" ] || INIT_CONFIG=(--config ' in init
    assert 'annotations.\\"eks.amazonaws.com/role-arn\\"=$EKS_ROLE_ARN' in init
    assert '"${INIT_CONFIG[@]}"' in init

    check = text.split("common_stage --continue worker-logs ", 1)[1]
    check = check.split("\nfi\n", 1)[0]
    assert 'if [ -z "$WORKER_LOGS" ]; then\n    common_stage_skip ' in check
    # the archive is read only once the pods are gone: CloudWatch's log looks
    # the same as the live one
    assert check.index("common_worker_pods_gone") < check.index(
        "common_worker_logs_archived"
    )
    assert "cloudwatch" in check.split("common_worker_logs_archived", 1)[1]

    cleanup = text.split('common_stage cleanup "destroy', 1)[1]
    guard = cleanup.index('if [ -n "$EKS_ROLE_CREATED" ]; then')
    assert guard < cleanup.index("aws iam delete-role-policy")
    assert guard < cleanup.index("aws iam delete-role ")
    assert cleanup.index("delete namespace") < guard


def test_the_gke_smoke_sets_up_worker_logs_and_skips_their_check_without_them():
    """The service account, view and grants are made or found before init,
    which only then annotates the service account; a binding is read first and
    written only when missing, so a setup an admin made is reused read-only;
    and the cleanup undoes only what the run made."""
    text = (smoke.scripts_dir() / "smoke-gke.sh").read_text()
    stages = _stages(text)
    assert stages.index("namespace") + 1 == stages.index("worker-logs-setup")
    assert stages.index("worker-logs-setup") + 1 == stages.index("init")
    assert stages[-3:] == ["worker-logs", "cleanup", "cleanup"], stages
    names = text.split("STAGE_NAMES=(", 1)[1].split("\n. ", 1)[0]
    assert "namespace worker-logs-setup init" in names
    assert 'STAGE_NAMES[${#STAGE_NAMES[@]}]="worker-logs"' in names
    assert "common_stage --continue worker-logs-setup " in text
    assert "    WORKER_LOGS=1\n" in text

    init = text.split("common_stage init ", 1)[1].split("common_stage ", 1)[0]
    guarded = init.split('if [ -n "$WORKER_LOGS" ]; then', 1)[1].split("\nfi\n", 1)[0]
    assert 'annotations.\\"iam.gke.io/gcp-service-account\\"=$GKE_GSA_EMAIL' in guarded
    assert '[ "$GKE_BUCKET" = _Default ] || ' in guarded
    assert '[ "$GKE_BUCKET_LOCATION" = global ] || ' in guarded
    assert '"${INIT_CONFIG[@]}"' in init

    for function in ("gke_view_grant", "gke_workload_binding"):
        body = text.split(f"{function}() {{", 1)[1].split("\n}\n", 1)[0]
        assert body.index("get-iam-policy") < body.index("add-iam-policy-binding")
        assert 'if [ "$state" = present ]; then' in body

    check = text.split("common_stage --continue worker-logs ", 1)[1]
    check = check.split("\nfi\n", 1)[0]
    assert 'if [ -z "$WORKER_LOGS" ]; then\n    common_stage_skip ' in check
    assert check.index("common_worker_pods_gone") < check.index(
        "common_worker_logs_archived"
    )
    assert "cloud-logging" in check.split("common_worker_logs_archived", 1)[1]

    cleanup = text.split('common_stage cleanup "destroy', 1)[1]
    for flag, command in [
        ("GKE_GRANT_ADDED", "gcloud projects remove-iam-policy-binding"),
        ("GKE_GSA_CREATED", "gcloud iam service-accounts delete"),
        ("GKE_WI_ADDED", "gcloud iam service-accounts remove-iam-policy-binding"),
        ("GKE_VIEW_CREATED", "gcloud logging views delete"),
    ]:
        guard = cleanup.index(f'[ -n "${flag}" ]')
        assert cleanup.index("delete namespace") < guard < cleanup.index(command)


def test_the_aks_smoke_sets_up_worker_logs_and_skips_their_check_without_them():
    """The identity, its federated credential and its namespace-limited
    assignment are made or found before init; each is read first and written
    only when missing; az works in the cluster's subscription without moving
    the account's default or installing an extension; and the cleanup undoes
    only what the run made, the assignment first."""
    text = (smoke.scripts_dir() / "smoke-aks.sh").read_text()
    code = "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))
    stages = _stages(text)
    assert stages.index("namespace") + 1 == stages.index("worker-logs-setup")
    assert stages.index("worker-logs-setup") + 1 == stages.index("init")
    assert stages[-3:] == ["worker-logs", "cleanup", "cleanup"], stages
    names = text.split("STAGE_NAMES=(", 1)[1].split("\n. ", 1)[0]
    assert "namespace worker-logs-setup init" in names
    assert 'STAGE_NAMES[${#STAGE_NAMES[@]}]="worker-logs"' in names
    assert "common_stage --continue worker-logs-setup " in text
    assert "    WORKER_LOGS=1\n" in text

    assert "\nexport AZURE_EXTENSION_USE_DYNAMIC_INSTALL=no\n" in text
    assert "az account set" not in code

    init = text.split("common_stage init ", 1)[1].split("common_stage ", 1)[0]
    guarded = init.split('if [ -n "$WORKER_LOGS" ]; then', 1)[1].split("\nfi\n", 1)[0]
    assert (
        'annotations.\\"azure.workload.identity/client-id\\"=$AKS_CLIENT_ID' in guarded
    )
    assert "worker_logs.workspace=$AKS_WORKSPACE" in guarded
    assert '"${INIT_CONFIG[@]}"' in init

    for function, read, write in [
        ("aks_managed_identity", "az identity show", "az identity create"),
        (
            "aks_federated_credential",
            "az identity federated-credential show",
            "az identity federated-credential create",
        ),
        ("aks_role_assignment", "az role assignment list", "az role assignment create"),
    ]:
        body = text.split(f"{function}() {{", 1)[1].split("\n}\n", 1)[0]
        assert body.index(read) < body.index(write), function

    check = text.split("common_stage --continue worker-logs ", 1)[1]
    check = check.split("\nfi\n", 1)[0]
    assert 'if [ -z "$WORKER_LOGS" ]; then\n    common_stage_skip ' in check
    assert check.index("common_worker_pods_gone") < check.index(
        "common_worker_logs_archived"
    )
    assert "log-analytics" in check.split("common_worker_logs_archived", 1)[1]

    cleanup = text.split('common_stage cleanup "destroy', 1)[1]
    assignment = cleanup.index('[ -n "$AKS_RA_ADDED" ]')
    identity = cleanup.index('[ -n "$AKS_ID_CREATED" ]')
    assert cleanup.index("delete namespace") < assignment < identity
    assert assignment < cleanup.index("az role assignment delete") < identity
    assert identity < cleanup.index("az identity delete")
    assert cleanup.index('elif [ -n "$AKS_FC_ADDED" ]') < cleanup.index(
        "az identity federated-credential delete"
    )


@pytest.mark.parametrize(
    "script, archive",
    [("eks", "cloudwatch"), ("gke", "cloud-logging"), ("aks", "log-analytics")],
)
def test_a_cloud_smoke_compares_the_archived_logs_with_the_live_ones(script, archive):
    """The live log is read while the pods are there, the archive's once they
    are gone, and the two are compared; nothing re-runs the function when the
    live read missed its window."""
    text = (smoke.scripts_dir() / f"smoke-{script}.sh").read_text()
    check = text.split("common_stage --continue worker-logs ", 1)[1]
    check = check.split("\nfi\n", 1)[0]
    live = check.index("common_worker_logs_live ")
    gone = check.index("common_worker_pods_gone ")
    kept = check.index("common_worker_logs_archived ")
    assert check.index("tdd xp one-shot --suite test/smoke") < live < gone < kept
    assert (
        f'common_worker_logs_archived "$PROFILE" "$LOGS_PROJECT" {archive} "$LOGS_DIR"'
        in check
    )
    assert '"$LOGS_DIR" &&' in check[live:gone]
    assert "run-triggers" not in check
    assert 'LOGS_DIR="${LOG%.log}-worker-logs"' in text


def test_no_conditional_word_holds_an_apostrophe():
    """In bash 3.2 a `'` inside `"${X:+...}"` opens a quote: the script then
    parses -- or not -- up to the next `'`, wherever that is."""
    import re

    for path in sorted(smoke.scripts_dir().glob("*.sh")):
        for number, line in enumerate(path.read_text().splitlines(), 1):
            for word in re.findall(r"\$\{\w+:?[-+=?]([^}$]*)\}", line):
                assert "'" not in word, (path.name, number, line)


def test_the_scripts_carry_no_inline_interpreter():
    """An algorithm is `tdd _smoke`'s, written once for both shell families: a
    python heredoc or a perl one-liner in a script is a copy the PowerShell
    twin would have to make again. perl was also a second interpreter for a
    script whose whole job is checking an install."""
    for path in [
        *smoke.scripts(smoke.FAMILIES["unix"]),
        *smoke.scripts(smoke.FAMILIES["powershell"]),
    ]:
        code = [
            ln
            for ln in path.read_text().splitlines()
            if not ln.lstrip().startswith("#")
        ]
        for word in ("perl", "python3", "PYEOF"):
            assert not [ln for ln in code if word in ln], (path.name, word)


def test_the_failure_report_names_only_what_the_run_actually_built(
    tmp_path,
    resource_folder,
):
    """The report under `left for you to look at` is read at the one moment the
    reader is chasing a failure, so everything in it has to be there. A run that
    dies in an early stage has built no instance and no venv: naming them, with
    cleanup commands for paths that were never written, sends the reader after
    ghosts. The instance and venv are on disk and get asked; the domains are the
    script's own record, appended as each one is created."""
    import os
    import subprocess

    common = smoke.scripts_dir() / "_common.sh"
    # A name no real run would take: the report asks the machine's own
    # process table whether the instance is running (`tdd _smoke
    # instance-pids`, by "instances/<name>/"), so a fixture sharing a name with a live smoke
    # run is told its instance is up, and the test fails on whatever the
    # developer happens to have open.
    home = tmp_path / "home"
    tdd = tmp_path / "tdd"
    venv = tdd / "managed-venvs" / "pyenv" / "sm_fixture_notarealrun"
    instance = home / ".tabsdata" / "instances" / "sm_fixture_notarealrun"

    def report(domains: str = "") -> list[str]:
        done = subprocess.run(
            [
                "bash",
                resource_folder / "setup_info.sh",
                common,
                tdd,
                tmp_path / "log",
                domains,
            ],
            check=False,
            capture_output=True,
            text=True,
            env={
                **os.environ,
                "HOME": str(home),
                "NO_COLOR": "1",
                "SMOKE_ENGINE": _smoke_engine(),
            },
        )
        assert done.returncode == 0, done.stderr
        assert not done.stderr, done.stderr
        return [ln.strip() for ln in done.stdout.splitlines() if ln.strip()]

    # nothing built yet: no instance, no venv, and no teardown for either
    lines = report()
    assert [ln for ln in lines if ln.startswith("nothing")], lines
    assert not [
        ln for ln in lines if ln.split()[0] in ("instance", "venv", "remove")
    ], lines

    # the venv alone: its own delete, and nothing about an instance
    venv.mkdir(parents=True)
    lines = report()
    assert "remove     tdd venv delete --name sm_fixture_notarealrun" in lines
    assert not [ln for ln in lines if ln.startswith(("instance", "nothing"))], lines

    # both, plus a domain the script says it created
    instance.mkdir(parents=True)
    lines = report(domains="sm_fixture_notarealrun__gcppostgres")
    assert [
        ln
        for ln in lines
        if ln.startswith("instance   sm_fixture_notarealrun -- not running")
    ], lines
    assert [
        ln for ln in lines if ln.startswith("venv       sm_fixture_notarealrun (pyenv)")
    ], lines
    assert [
        ln
        for ln in lines
        if ln.startswith("domain     sm_fixture_notarealrun__gcppostgres --")
    ], lines
    assert [
        ln for ln in lines if "tdkserver delete" in ln and "tdd venv delete" in ln
    ], lines

    # the cluster scripts' own lines are held to the same rule: a namespace that
    # was never created gets no delete command and no port-forward
    for path in sorted(smoke.scripts_dir().glob("smoke-*.sh")):
        text = path.read_text()
        if "common_k8s_report" not in text:
            continue  # km brings its own cluster
        block = text.split("common_on_stage_failed() {", 1)[1].split("\n}\n", 1)[0]
        guard = block.index("common_k8s_namespace_exists")
        assert guard < block.index('"namespace  $NAMESPACE'), path.name
        assert guard < block.index('"reach it   kubectl'), path.name

    # and every script records a domain as it creates it, never up front
    for path in sorted(smoke.scripts_dir().glob("smoke-*.sh")):
        text = path.read_text()
        assert 'SMOKE_DOMAINS=""' in text, path.name
        creates = [
            ln.strip()
            for ln in text.splitlines()
            if "tdd domain create --domain" in ln or "tdd domain create --sys" in ln
        ]
        appends = [
            ln for ln in text.splitlines() if 'SMOKE_DOMAINS="$SMOKE_DOMAINS' in ln
        ]
        assert len(appends) == len(creates), (path.name, creates, appends)


def test_the_port_forward_listens_locally_where_it_is_told_and_points_at_the_apiserver(
    tmp_path,
    resource_folder,
):
    """`--kube-port-forward` moves the LOCAL end of the forward only. That end is
    the one another run, a forward a --keep run left, or a local tdkserver can
    already hold; the apiserver's port in its own namespace clashes with nothing,
    and moving it along would smoke a port nobody deploys with. So the helper
    takes LOCAL and REMOTE, kubectl is told `LOCAL:REMOTE`, readiness is probed
    on LOCAL, and a LOCAL something else already answers on is refused by name
    before kubectl runs -- otherwise the probe would have called it up and the
    run logged in to whatever was there. A fake kubectl stands in for the
    cluster: it records its arguments and listens where the real one would."""
    import socket
    import subprocess

    env, record, local = _fake_kubectl(tmp_path, resource_folder)
    common = smoke.scripts_dir() / "_common.sh"

    def start(port: int, log) -> subprocess.CompletedProcess:
        return subprocess.run(
            [
                "bash",
                resource_folder / "forward_once.sh",
                common,
                log,
                str(port),
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=90,
            env=env,
        )

    log = tmp_path / "log"
    done = start(local, log)
    assert done.returncode == 0, (done.stdout, done.stderr, log.read_text())
    # kubectl was told LOCAL:REMOTE, the two apart -- not the mirror
    assert record.read_text().split() == [
        "port-forward",
        "--kubeconfig",
        "/tmp/cfg",
        "--namespace",
        "sm-x",
        "service/net-apiserver",
        f"{local}:2457",
    ]
    text = log.read_text()
    # readiness was judged on LOCAL, and the line says which end is which
    assert (
        f"port-forward up: 127.0.0.1:{local} -> service/net-apiserver:2457 in sm-x"
        in text
    )
    assert "port-forward stopped" in text

    # something else on LOCAL: refused by name, and kubectl never ran
    record.unlink()
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        busy = taken.getsockname()[1]
        log2 = tmp_path / "log2"
        done = start(busy, log2)
    assert done.returncode != 0
    assert (
        f"127.0.0.1:{busy} is already taken; pick another with --kube-port-forward"
        in log2.read_text()
    )
    assert not record.exists(), record.read_text()


def test_every_cluster_smoke_keeps_the_forward_s_two_ends_apart():
    """The option is `--kube-port-forward`, not `--port`: it is the forward's local
    end, and the scripts keep the two ends apart. `tdkserver create --port` and the
    far side of every forward get PORT, the apiserver's; the near side, and so the
    server URL tdk logs in to, get FORWARD_PORT. A script feeding one to both
    would either smoke a port nobody deploys with or log in to a port nothing
    listens on. km is not held to this: its --port is the instance's, one thing."""
    root = smoke.scripts_dir()
    for path in sorted(root.glob("smoke-*.sh")):
        text = path.read_text()
        if "KUBECTL=(" not in text:
            continue
        assert '--kube-port-forward) FORWARD_PORT="$2"; shift 2 ;;' in text, path.name
        # One local port per script, so two runs on a laptop do not fight over
        # it: km 10000, eks 11000, aks 12000, gke 13000. The apiserver's own
        # port in the cluster stays 2457 in all of them.
        want = {"eks": "11000", "aks": "12000", "gke": "13000"}[path.stem.split("-")[1]]
        assert f'FORWARD_PORT="{want}"' in text, path.name
        assert 'PORT="2457"' in text, path.name
        assert 'SERVER="http://127.0.0.1:$FORWARD_PORT"' in text, path.name
        assert 'tdkserver create --instance "$INSTANCE" --port "$PORT"' in text, (
            path.name
        )
        starts = [
            ln.strip()
            for ln in text.splitlines()
            if ln.lstrip().startswith("common_kubeportforward_start ")
        ]
        assert starts and all(
            ln.endswith('net-apiserver "$FORWARD_PORT" "$PORT"') for ln in starts
        ), (path.name, starts)
        # what the reader is handed to re-establish it by hand says the same
        assert "$PORT:$PORT" not in text, path.name
        assert "service/net-apiserver $FORWARD_PORT:$PORT" in text, path.name
        # and a value that is not a port is refused before anything is built
        assert "--kube-port-forward must be a port number" in text, path.name


def test_every_cluster_smoke_sizes_its_function_pods_before_the_shape_check():
    """The two options, their halved defaults, and the rewrite as a stage command
    ahead of the placeholder and config checks -- so a sizing that missed fails
    at `configure`, in the stage that owns the config, with the other fills."""
    root = smoke.scripts_dir()
    for path in sorted(root.glob("smoke-*.sh")):
        text = path.read_text()
        if "KUBECTL=(" not in text:
            continue
        assert 'FN_MEMORY="8Gi"' in text and 'FN_DISK="32Gi"' in text, path.name
        assert '--td-fn-memory) FN_MEMORY="$2"; shift 2 ;;' in text, path.name
        assert '--td-fn-disk) FN_DISK="$2"; shift 2 ;;' in text, path.name
        # a typo fails at the option, not at the first pod that never schedules
        assert "--td-fn-memory must be a Kubernetes quantity" in text, path.name
        assert "--td-fn-disk must be a Kubernetes quantity" in text, path.name
        call = (
            'common_run tdd _smoke set-fn-resources --file "$CONFIGS/tabsdata.yaml"'
            ' --memory "$FN_MEMORY" --disk "$FN_DISK"'
        )
        assert call in text, path.name
        assert text.index("common_stage configure") < text.index(call), path.name
        assert text.index(call) < text.index(
            'common_run tdd _smoke placeholders-left --dir "$CONFIGS"'
        ), path.name
        assert text.index(call) < text.index("tdkserver config check --instance"), (
            path.name
        )


def _fake_kubectl(tmp_path, resource_folder):
    """A kubectl whose port-forward listens on the local port and records each
    launch and its own pid, so a test can kill it the way the tunnel would; its
    listener runs on this python. Returns (env, record, a free local port)."""
    import os
    import shutil
    import socket
    import sys

    fakebin = tmp_path / "bin"
    fakebin.mkdir()
    record = tmp_path / "record"
    pidfile = tmp_path / "kubectl.pid"
    kubectl = fakebin / "kubectl"
    shutil.copy(resource_folder / "fake_kubectl.sh", kubectl)
    shutil.copy(resource_folder / "listen.py", fakebin / "listen.py")
    kubectl.chmod(0o755)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        local = probe.getsockname()[1]
    env = {
        **os.environ,
        "PATH": f"{fakebin}:{os.environ['PATH']}",
        "RECORD": str(record),
        "PIDFILE": str(pidfile),
        "FAKE_PYTHON": sys.executable,
        "NO_COLOR": "1",
        "SMOKE_ENGINE": _smoke_engine(),
    }
    return env, record, local


def test_the_forward_is_relaunched_when_kubectl_exits_and_checked_before_a_suite(
    tmp_path,
    resource_folder,
):
    """A port-forward is one stream through the cluster's tunnel, and the tunnel
    drops on its own (AKS replacing the node that carries its konnectivity agents
    did it on two consecutive days). kubectl does not reconnect, so the start runs
    it under a supervisor that relaunches it whenever it exits, and every xp stage
    opens with an ensure: the port answers, or the supervisor gets a moment, or
    the forward is started afresh. A kubectl that dies this young is paused for."""
    import subprocess

    env, record, local = _fake_kubectl(tmp_path, resource_folder)
    common = smoke.scripts_dir() / "_common.sh"
    log = tmp_path / "log"
    done = subprocess.run(
        [
            "bash",
            resource_folder / "forward_relaunch.sh",
            common,
            log,
            str(local),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
    )
    text = log.read_text()
    assert done.returncode == 0, (done.returncode, done.stdout, done.stderr, text)
    # three kubectl launches: the start, the supervisor's relaunch, the fresh start
    launches = record.read_text().splitlines()
    assert len(launches) == 3, launches
    assert all(ln.endswith(f"service/net-apiserver {local}:2457") for ln in launches)
    # and the log says which was which
    assert "kubectl exited" in text and "relaunching in 2s" in text
    assert "the supervisor relaunched kubectl" in text
    assert "port-forward supervisor is gone; starting the forward afresh" in text
    assert text.count("port-forward up:") == 3, text


def test_a_forward_that_had_been_up_is_relaunched_without_a_pause(
    tmp_path,
    resource_folder,
):
    """The eks smoke of 2026-10-04 lost a suite to the pause alone: three
    collection creates were refused in the 2s before the relaunch. A kubectl
    that had been up PORTFORWARD_STEADY seconds dropped a working tunnel, so it
    is relaunched at once (0 here, so the test need not wait)."""
    import subprocess

    env, record, local = _fake_kubectl(tmp_path, resource_folder)
    common = smoke.scripts_dir() / "_common.sh"
    log = tmp_path / "log"
    done = subprocess.run(
        [
            "bash",
            resource_folder / "forward_steady.sh",
            common,
            log,
            str(local),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
        env={**env, "PORTFORWARD_STEADY": "0"},
    )
    text = log.read_text()
    assert done.returncode == 0, (done.returncode, done.stdout, done.stderr, text)
    assert len(record.read_text().splitlines()) == 2
    assert "(the tunnel dropped?); relaunching now" in text
    assert "relaunching in 2s" not in text


def test_the_forward_ends_with_the_script_that_started_it(
    tmp_path,
    resource_folder,
    monkeypatch,
):
    """A run killed outright never reaches its EXIT trap: the supervisor sees
    the script gone and ends, kubectl with it, so no forward holds the port."""
    import subprocess
    import sys
    import time

    from tabsdata_dev.tool.smoke import forward

    env, _, local = _fake_kubectl(tmp_path, resource_folder)
    for name in ("PATH", "RECORD", "PIDFILE", "FAKE_PYTHON"):
        monkeypatch.setenv(name, env[name])
    script = subprocess.Popen(
        [sys.executable, str(resource_folder / "listen.py"), "0:0"]
    )
    target = forward.Forward("/tmp/cfg", "sm-x", "net-apiserver", local, 2457)
    run = forward.Run(
        tmp_path / "state",
        tmp_path / "stop",
        tmp_path / "log",
        script.pid,
        10,
    )
    try:
        assert forward.start(target, run, [].append)
        script.kill()
        script.wait()
        for _ in range(50):
            if not forward.answers(local):
                break
            time.sleep(0.2)
        assert not forward.answers(local), (tmp_path / "log").read_text()
    finally:
        forward.stop(target, run, [].append)


def test_every_cluster_smoke_checks_the_forward_before_each_suite_and_skips_it_otherwise():
    """Every xp stage opens with the ensure, and a forward that cannot be started
    afresh skips the suite instead of letting it fail lane by lane as "not logged
    in" -- the stage is --continue, so `|| continue` is what carries the skip."""
    root = smoke.scripts_dir()
    for path in sorted(root.glob("smoke-*.sh")):
        text = path.read_text()
        if "KUBECTL=(" not in text:
            continue
        loop = text.split('common_stage --continue "xp-', 1)[1].split("\ndone\n", 1)[0]
        assert "common_kubeportforward_ensure || continue" in loop, path.name
        assert loop.index("common_kubeportforward_ensure") < loop.index(
            "common_run tdd xp one-shot"
        ), path.name


def test_run_owns_script_and_hands_the_script_everything_else():
    """`run` is the launchers' arrangement: one option of its own, everything
    else the script's, in order. `--script` is taken from anywhere after the
    word because `tdd` appends a config preset at the END of the line. Help is
    the tool's until the script is named and the script's after -- the person
    asking has named what they want to read about."""
    split = smoke.split_run
    assert split(["run", "--script", "eks", "--name", "x", "--verbose"]) == (
        ["run", "--script", "eks"],
        ["--name", "x", "--verbose"],
    )
    assert split(["run", "--name", "x", "--script", "eks"]) == (
        ["run", "--script", "eks"],
        ["--name", "x"],
    )
    assert split(["run", "--script=gke", "--keep"]) == (
        ["run", "--script=gke"],
        ["--keep"],
    )
    assert split(["run", "--help"]) == (["run", "--help"], [])
    assert split(["run", "-h", "--script", "eks"]) == (
        ["run", "-h", "--script", "eks"],
        [],
    )
    assert split(["run", "--script", "eks", "--help"]) == (
        ["run", "--script", "eks"],
        ["--help"],
    )
    assert split(["run", "--script", "eks", "--", "--name", "x"]) == (
        ["run", "--script", "eks"],
        ["--name", "x"],
    )
    # the tool's own leading options stay with it, --format's value included
    assert split(["--format", "json", "run", "--script", "km", "--port", "1"]) == (
        ["--format", "json", "run", "--script", "km"],
        ["--port", "1"],
    )
    assert split(["--verbose", "run", "--script", "km"]) == (
        ["--verbose", "run", "--script", "km"],
        [],
    )
    # every other line passes through untouched
    for argv in (
        ["list"],
        ["export-scripts", "--dir", "d"],
        ["config", "--show"],
        [],
        ["--help"],
    ):
        assert split(argv) == (argv, [])


def test_a_script_is_named_in_any_spelling_and_the_choices_are_named_otherwise():
    import pytest
    from tabsdata_dev.common.core.errors import ToolError

    root = smoke.scripts_dir()
    for spelling in ("eks", "smoke-eks", "smoke-eks.sh"):
        assert smoke.resolve_script(spelling) == root / "smoke-eks.sh"
    assert smoke.script_names() == ["aks", "eks", "gke", "km", "snow"]
    for bad in ("nope", "_common", "_common.sh", "", "../smoke-eks"):
        with pytest.raises(ToolError) as caught:
            smoke.resolve_script(bad)
        assert "aks, eks, gke, km" in str(caught.value), bad
    # what `list` says each one is: the script's own first line, not a table here
    assert smoke.summary(root / "smoke-eks.sh") == "Tabsdata EKS smoke test"
    assert (
        smoke.summary(root / smoke.SHARED) == "the plumbing every smoke script shares"
    )
    for path in smoke.scripts():
        if path.name != smoke.SHARED:
            assert smoke.summary(path).startswith("Tabsdata "), path.name


def test_run_executes_the_carried_copy_through_bash_without_tdds_private_variable(
    monkeypatch,
):
    """Through bash because the wheel keeps no exec bit. TDD_DIR travels on so
    the script's --tdd-dir defaults to the dir the tool runs from; _TDD_TOOL does
    not, since the sourced `tdd` function warns about a shell carrying one. A
    non-zero exit is one error event and 1, the launchers' way; an unknown script
    never reaches bash."""
    import argparse

    import pytest
    from tabsdata_dev.common.core.errors import ToolError

    calls: list[tuple[list[str], dict]] = []
    statuses = [0, 3]

    class Done:
        def __init__(self, rc: int):
            self.returncode = rc

    def fake_run(argv, **kwargs):
        calls.append((argv, kwargs.get("env") or {}))
        return Done(statuses.pop(0))

    monkeypatch.setattr(smoke.proc, "run", fake_run)
    monkeypatch.setenv("_TDD_TOOL", "smoke")
    monkeypatch.setenv("TDD_DIR", "/somewhere/tdd")
    out = render.Renderer("smoke", fmt="json")
    args = argparse.Namespace(action="run", script="eks", script_options=[])
    assert (
        smoke.body(args, out, script_args=["--name", "x", "--td-version", "2.1.0"]) == 0
    )
    argv, env = calls[0]
    assert argv == [
        "bash",
        str(smoke.scripts_dir() / "smoke-eks.sh"),
        "--name",
        "x",
        "--td-version",
        "2.1.0",
    ]
    assert "_TDD_TOOL" not in env and env["TDD_DIR"] == "/somewhere/tdd"
    assert smoke.body(args, out, script_args=[]) == 1
    with pytest.raises(ToolError):
        smoke.body(
            argparse.Namespace(action="run", script="nope", script_options=[]),
            out,
            script_args=[],
        )
    assert len(calls) == 2
    # and what run needs is what the tool declares: its family's shell,
    # required; a previous run's tdkserver, which instance-stop may find
    package = smoke.scripts_dir().parent / "packages" / "tabsdata-dev-tool-smoke"
    expected = {
        "bin-reqs.txt": ["[optional]", "kubectl", "tdkserver"],
        "bin-reqs.unix.txt": ["[required]", "bash"],
        "bin-reqs.powershell.txt": ["[required]", "pwsh"],
    }
    if package.is_dir():  # the checkout layout; a wheel carries the catalog instead
        for name, lines in expected.items():
            declared = [
                ln.split("#", 1)[0].strip()
                for ln in (package / name).read_text().splitlines()
                if ln.split("#", 1)[0].strip()
            ]
            assert declared == lines, (name, declared)


def test_list_names_the_scripts_with_how_to_run_each_and_not_the_engine():
    """`list` is what a person can run. `_common.sh` is carried and exported --
    four scripts without it do not run -- but it is not a script to run, so it
    is not on the list (the user: "it should not list script starting with _")."""
    import argparse
    import io
    import json

    buf = io.StringIO()
    out = render.Renderer("smoke", fmt="json", out=buf, err=buf)
    assert smoke.body(argparse.Namespace(action="list"), out) == 0
    events = [
        json.loads(ln) for ln in buf.getvalue().splitlines() if ln.startswith("{")
    ]
    infos = [e["message"] for e in events if e["event"] == "info"]
    assert [m.split()[0] for m in infos] == [
        "smoke-aks.sh",
        "smoke-eks.sh",
        "smoke-gke.sh",
        "smoke-km.sh",
        "smoke-snow.sh",
    ], infos
    assert not [m for m in infos if m.startswith("_")]
    for m in infos:
        assert "Tabsdata " in m and "(tdd smoke run --script " in m, m
    done = next(e for e in events if e["event"] == "ok")
    assert (
        done["scripts"] == ["aks", "eks", "gke", "km", "snow"]
        and done["engine"] == "_common.sh"
    )


def test_uv_index_markers_resolve_and_an_unknown_one_is_refused(resource_folder):
    """`--uv-index` takes @dev and @prod as well as a URL, so a run can say
    which index it means instead of carrying a CloudFront hostname nobody can
    check by eye. An unknown marker is refused at parse time: passed on, uv
    would take it for a URL and fail several stages later, in a message about a
    failed install that says nothing about the option that caused it."""
    cases = {
        "@dev": "https://d3mm0r95u5i3hf.cloudfront.net/simple/",
        "@prod": "https://pypi.tabsdata.com/simple/",
        "https://mine.example/simple/": "https://mine.example/simple/",
        "": "",
        # namespace NAME on the dev index, what tdd pypi push --at NAME publishes
        "@dev:tucu": "https://d3mm0r95u5i3hf.cloudfront.net/tucu/",
        # tdd pypi serve on this machine: PORT 8000 and NAME simple by default
        "@local": "http://localhost:8000/simple/",
        "@local:tucu": "http://localhost:8000/tucu/",
        "@local::9000": "http://localhost:9000/simple/",
        "@local::9000:tucu": "http://localhost:9000/tucu/",
    }
    for given, want in cases.items():
        done = _engine(resource_folder, "common_resolve_uv_index", given)
        assert done.returncode == 0, (given, done.stderr)
        assert done.stdout == want, (given, done.stdout)

    done = _engine(resource_folder, "common_resolve_uv_index", "@staging")
    assert done.returncode == 1
    assert "unknown --uv-index marker: @staging" in done.stderr
    assert "@dev, @dev:NAME, @local[::PORT][:NAME], @prod, or a URL" in done.stderr
    for bad in (
        "@dev:",
        "@local:",
        "@local::",
        "@local::9000:",
        "@dev:files",
        "@dev:Tucu",
        "@dev:a/b",
        "@prod:tucu",
        "@localx",
        "@local::0",
        "@local::65536",
        "@local:a:b",
    ):
        assert _engine(resource_folder, "common_resolve_uv_index", bad).returncode == 1


def test_a_cluster_run_refuses_local_indexes(resource_folder):
    """A cluster script's index goes to its pods, for which localhost is
    themselves: --no-local refuses every @local, good or bad, and nothing else."""
    for local in ("@local", "@local::9000:tucu", "@local:Bad"):
        done = _engine(resource_folder, "common_resolve_uv_index", local, "--no-local")
        assert done.returncode == 1, local
        assert "@local is not for a cluster run" in done.stderr, local
    done = _engine(
        resource_folder, "common_resolve_uv_index", "@dev:tucu", "--no-local"
    )
    assert done.stdout == "https://d3mm0r95u5i3hf.cloudfront.net/tucu/"
    done = _engine(resource_folder, "common_resolve_uv_index", "@x", "--no-local")
    assert "(@dev, @dev:NAME, @prod, or a URL)" in done.stderr


def test_every_script_resolves_the_uv_index_before_it_uses_it():
    """The marker must never reach uv, the tabsdata.yaml or tdkserver: each
    script resolves once, right after parsing, so everything downstream -- the
    banner included -- sees the URL. Each also says in its help what the two
    markers stand for."""
    for script in smoke.scripts_dir().glob("smoke-*.sh"):
        text = script.read_text()
        if "--uv-index" not in text:
            continue
        lines = text.splitlines()
        resolved = next(
            i for i, line in enumerate(lines) if "common_resolve_uv_index" in line
        )
        uses = [
            i
            for i, line in enumerate(lines)
            if "$UV_INDEX_URI" in line and "common_resolve_uv_index" not in line
        ]
        assert uses, script.name
        assert resolved < min(uses), (script.name, resolved, min(uses))
        assert "@dev for the development index" in text, script.name
        assert "@dev:NAME" in text, script.name
        # kminus runs here; the others' index goes to a cluster's pods
        if script.name == "smoke-km.sh":
            assert "@local[::PORT][:NAME]" in text, script.name
        else:
            assert 'common_resolve_uv_index "$UV_INDEX_URI" --no-local' in text
            assert "not @local" in text, script.name
        assert "https://d3mm0r95u5i3hf.cloudfront.net/simple/" in text, script.name
        assert "@prod" in text and "https://pypi.tabsdata.com/simple/" in text, (
            script.name
        )


def test_each_script_holds_its_own_local_ports():
    """The ports a run holds on the machine it is launched from are the one
    thing two runs can collide on, and they do run side by side. One block per
    script: km 10000, eks 11000, aks 12000, gke 13000. The apiserver's port
    inside the cluster is not per script -- it clashes with nothing there, and
    moving it would smoke a port nobody deploys with."""
    import re

    want = {"km": "10000", "eks": "11000", "aks": "12000", "gke": "13000"}
    seen = {}
    for path in sorted(smoke.scripts_dir().glob("smoke-*.sh")):
        which = path.stem.split("-", 1)[1]
        text = path.read_text()
        if which == "snow":
            # no local server: tdk signs in to the app's public endpoint
            assert "FORWARD_PORT" not in text and "port-forward" not in text
            continue
        # km names its base port `PORT`; the cluster scripts keep `PORT` for the
        # apiserver's in-cluster port and forward from `FORWARD_PORT`.
        var = "PORT" if which == "km" else "FORWARD_PORT"
        found = re.search(rf'^{var}="(\d+)"', text, re.MULTILINE)
        assert found, (path.name, var)
        seen[which] = found.group(1)
        # the page names its own default and the whole scheme, so the
        # answer to "which port will this take" is on the page in front
        # of whoever is reading it
        assert "km 10000, eks 11000, aks 12000, gke 13000" in text, path.name
        assert "never fight over it" in text, path.name
    assert seen == want
    assert len(set(seen.values())) == len(seen), seen


def test_km_puts_the_index_back_for_the_pods_to_inherit():
    """`tdkserver quickstart --uv-index URL` takes the URL, writes it into the
    instance's tabsdata.yaml and then hands the pods nothing: the pymanager pod
    reports `UV_INDEX = <unset>` and resolves against PyPI alone, so a version
    only on that index cannot be installed and quickstart dies in
    `ins-pymanager` (2.0.0, 2.0.1, 2.1.0). kminus runs its pods as local
    processes, so they inherit the script's environment -- setting the pair
    there is what reaches them, and it has to come after the unset that just
    cleared them.

    Only km: the cluster scripts' pods run in a real cluster and inherit
    nothing from the machine the script was launched on."""
    text = (smoke.scripts_dir() / "smoke-km.sh").read_text()
    lines = text.splitlines()

    unset = next(i for i, ln in enumerate(lines) if "tdd env unset --py-idx" in ln)
    crypto = next(i for i, ln in enumerate(lines) if "tdd env set --crypto" in ln)
    put_back = next(
        i for i, ln in enumerate(lines) if 'tdd env set --py-idx "$UV_INDEX_URI"' in ln
    )
    # after the unset that cleared them, and after set-crypto, so the stage
    # sits where the run's own environment has settled
    assert unset < crypto < put_back, (unset, crypto, put_back)

    # only when there is an index to put back, in the stage list and in the body
    assert (
        '[ -n "$UV_INDEX_URI" ] && STAGE_NAMES[${#STAGE_NAMES[@]}]="set-pypi"' in text
    )
    guard = next(
        i
        for i, ln in enumerate(lines)
        if ln.strip() == 'if [ -n "$UV_INDEX_URI" ]; then'
    )
    assert guard < put_back
    assert "common_stage set-pypi" in text

    # --py-idx is the pair tdkserver meant to set: UV_INDEX and the strategy
    env_sh = smoke.scripts_dir().parent / "unix" / "env.sh"
    if env_sh.is_file():  # same wheel only in a checkout
        assert "UV_INDEX_STRATEGY" in env_sh.read_text()

    # and it says so on screen, the way the psycopg2 workaround does: the stage
    # passes and a yellow remark says what was done and why
    remark = next(ln for ln in lines if "common_remark" in ln and "tdkserver" in ln)
    assert "workaround:" in remark and "does not reach the pods" in remark
    # and the reason is written down where the next reader will be
    assert "UV_INDEX = <unset>" in text and "ins-pymanager" in text
    for version in ("2.0.0", "2.0.1", "2.1.0"):
        assert version in text, version


def test_every_tdk_and_xp_call_runs_on_the_run_s_own_profile():
    """A tdk login is per account unless a profile names it, so a smoke run in
    one shell used to log another shell's work out. Every `tdd tdk` and every
    `tdd xp` that reaches tdk carries --profile, which defaults to the run's
    own sm_NAME -- like every other name the run makes -- and can be given."""
    import re

    for path in sorted(smoke.scripts_dir().glob("smoke-*.sh")):
        text = path.read_text()
        code = [ln for ln in text.splitlines() if not ln.lstrip().startswith("#")]
        assert '--profile) PROFILE="$2"; shift 2 ;;' in text, path.name
        assert 'PROFILE="${PROFILE:-$BASE}"' in text, path.name
        assert "--profile NAME" in text.split("\nHELP\n", 1)[0], path.name
        tdk = [ln for ln in code if re.search(r"\btdd tdk\b(?!server)", ln)]
        assert tdk, path.name
        for ln in tdk:
            # after the verb: tdk has no --profile on its root group, only on
            # each command, and `tdk --profile P login` is refused
            # (`tdk snow login` is a command of the snow group)
            assert re.search(
                r'tdd tdk (?:snow )?[a-z]+ --profile "?\$PROFILE"? ', ln
            ), (
                path.name,
                ln,
            )
        xp = [ln for ln in code if "tdd xp one-shot" in ln and "common_run" in ln]
        assert xp, path.name
        for ln in xp:
            assert '--profile "$PROFILE"' in ln, (path.name, ln)


def test_each_script_runs_its_own_suite_group_by_default():
    """A script's default suites are the xp suite group named for it
    (``@smoke_<x>``: the lanes declaring it), one stage, in both families --
    no list to keep in step with the suites tree, nor one per tabsdata
    version: a 2.4 or older tabsdata is smoked from the dt branch of its
    release."""
    import re

    root = smoke.scripts_dir()
    for script, default in (
        ("smoke-km.sh", 'SUITES="@smoke_km"'),
        ("smoke-eks.sh", 'SUITES="@smoke_eks"'),
        ("smoke-gke.sh", 'SUITES="@smoke_gke"'),
        ("smoke-aks.sh", 'SUITES="@smoke_aks"'),
        ("smoke-snow.sh", 'SUITES="@smoke_snow"'),
        ("smoke-km.ps1", "$SUITES = '@smoke_km'"),
    ):
        text = (root / script).read_text(encoding="utf-8")
        assert default in text, script
        assert "common_cloud_connectors" not in text, script
        # --name, not --project: a group's lanes are named <name>_<lane>_<n>,
        # where <project>_<lane path> runs past the server's 94 characters
        one_shot = [
            ln
            for ln in text.splitlines()
            if re.search(r"tdd xp one-shot --suite \"?\$suite\b", ln)
        ]
        assert one_shot and all(
            "--name" in ln and "--project" not in ln for ln in one_shot
        ), (
            script,
            one_shot,
        )


def _snow_script() -> str:
    return (smoke.scripts_dir() / "smoke-snow.sh").read_text()


def test_the_snow_smoke_requires_what_it_cannot_guess_and_never_reads_the_user_s_snow_config():
    """The release, the Snowflake user and that user's key are the run's to be
    told. The run's connections live in its own SNOWFLAKE_HOME, exported
    before any `snow` call, so tdkserver's `snow -c` finds them too and the
    user's config.toml is never read or written."""
    text = _snow_script()
    declared = text.split('REQUIRED_OPTIONS="', 1)[1].split('"', 1)[0].split()
    assert set(declared) == {"--name", "--td-version", "--sf-user", "--sf-private-key"}
    assert 'common_help "$REQUIRED_OPTIONS"' in text
    home = text.index('export SNOWFLAKE_HOME="$SF_HOME"')
    code = [ln for ln in text.splitlines() if not ln.lstrip().startswith("#")]
    first_snow = next(
        i
        for i, ln in enumerate(code)
        if "snow connection add" in ln or "snow sql" in ln
    )
    assert home < text.index(code[first_snow])
    assert 'SF_HOME="$WORK/snowflake"' in text
    assert "config.toml" not in "\n".join(code)


def test_the_snow_smoke_follows_the_install_guide_in_order():
    """The stages are the guide's steps, in its order -- the run is the guide's
    test -- and every stage opened is a declared one."""
    import re

    text = _snow_script()
    opened = re.findall(r"common_stage (?:--continue )?([a-z0-9-]+) ", text)
    order = [
        "roles",
        "owner-warehouse",
        "connections",
        "pg-network",
        "pg-instance",
        "pg-access",
        "pg-roles",
        "pg-network-trim",
        "package-access",
        "install-app",
        "instance-warehouse",
        "event-table",
        "app-roles",
        "callers",
        "request-access",
        "approve-access",
        "init",
        "configure",
        "assess",
        "create",
        "start-1",
        "services-1",
        "endpoint",
        "login-1",
        "stop-1",
        "start-2",
        "services-2",
        "login-2",
        "worker-logs",
        "cleanup",
    ]
    assert [s for s in opened if s in order] == order + ["cleanup"], opened
    for stage in order:
        assert re.search(rf"\b{stage}\b", text.split("STAGE_NAMES=(", 1)[1]), stage
    # no venv-update: the snowapp instance builds its environments itself
    assert "venv-update" not in text and "venv update" not in text


def test_the_snow_smoke_leaves_the_app_privileges_to_the_install():
    """Snowflake grants the manifest's five privileges at install
    (manifest_version 2, even when the installer holds none of them): the
    installer gets none, nobody grants them to the app, and install-app fails
    when the install did not."""
    text = _snow_script()
    assert "--sf-privileges" not in text and "SF_PRIVILEGES" not in text
    assert "app-privileges" not in text
    assert "WITH GRANT OPTION" not in text
    assert "ON ACCOUNT TO APPLICATION" not in text
    install = text.split("common_stage install-app ", 1)[1].split(
        "common_stage instance-warehouse", 1
    )[0]
    assert install.index("CREATE APPLICATION") < install.index("sf_auto_grants")
    assert install.index("sf_auto_grants") < install.index("common_stage_failed")


def test_the_snow_smoke_keeps_postgres_passwords_out_of_the_log():
    """CREATE POSTGRES INSTANCE and RESET ACCESS answer with passwords: their
    answers go to owner-only files, never to the log, and the password only
    reaches the configs through the environment."""
    text = _snow_script()
    for answer in ("pg-create.json", "pg-access.json"):
        line = next(
            ln
            for ln in text.splitlines()
            if f'"$SECRETS/{answer}"' in ln and "sf_secret_out" in ln
        )
        assert "--format JSON" in line or line.rstrip().endswith("\\"), line
    assert '(umask 077 && "$@" >"$file")' in text
    assert "tdd _smoke snow-password" in text
    assert "--admin-password-file" in text and "--password-file" in text


def test_the_snow_smoke_approves_each_connection_and_compares_the_event_table_s_logs():
    """Every suite runs with --post-conn snow on this run's app; the worker-log
    check reads the job services where the cluster smokes read pods, and judges
    the event table's copy as a snowflake archive."""
    text = _snow_script()
    assert (
        'export TDD_SNOW_APP="$APP"' in text
        and 'export TDD_SNOW_SYS="$ADMIN_SYS"' in text
    )
    for ln in text.splitlines():
        if "tdd xp one-shot" in ln and "common_run" in ln:
            assert "--post-conn snow" in ln, ln
    check = text.split("common_stage --continue worker-logs ", 1)[1].split(
        '\nif [ -n "$KEEP" ]', 1
    )[0]
    live = check.index("common_worker_logs_live_from ")
    gone = check.index("common_worker_pods_gone_from ")
    kept = check.index("common_worker_logs_archived ")
    assert check.index("tdd xp one-shot --suite test/smoke") < live < gone < kept
    assert "-- snow_worker_pods &&" in check[live:gone]
    assert (
        'common_worker_logs_archived "$PROFILE" "$LOGS_PROJECT" snowflake "$LOGS_DIR"'
        in check
    )
    assert "tdd _smoke snow-pods" in text


def test_the_snow_smoke_writes_its_teardown_before_it_makes_anything():
    """A failed run leaves everything standing, and a Postgres instance bills
    until it is dropped: the teardown SQL is written in the first Snowflake
    stage, the failure report names it, and the cleanup runs the same files."""
    text = _snow_script()
    assert text.index("common_run sf_teardown_files") < text.index(
        "common_stage roles "
    )
    hook = text.split("common_on_stage_failed() {", 1)[1].split("\n}", 1)[0]
    assert "sf_teardown_hint" in hook
    cleanup = text.split('common_stage cleanup "destroy', 1)[1]
    assert cleanup.index("tdkserver delete") < cleanup.index("teardown-1-installer.sql")
    assert cleanup.index("teardown-1-installer.sql") < cleanup.index(
        "teardown-2-admin.sql"
    )


def test_no_script_uses_process_substitution():
    """macOS /bin/bash is 3.2, which parses the body of a `<( ... )` only when
    it runs it, and refuses an apostrophe in a comment there: `bash -n` passes
    and the stage fails halfway (smoke-snow's roles did). A function does what
    one would, parsed with the rest of the script."""
    for path in sorted(smoke.scripts_dir().glob("*.sh")):
        for n, ln in enumerate(path.read_text().splitlines(), 1):
            if ln.lstrip().startswith("#"):
                continue
            assert "<(" not in ln, f"{path.name}:{n}: {ln}"


def test_the_snow_smoke_checks_the_key_and_the_administrator_before_anything():
    """No 1Password fetch halfway through and no existence check run without
    the means to ask: the crypto key must be set and the admin system must
    answer before common_init, or the run stops saying which."""
    text = _snow_script()
    key = text.index('if [ -z "${_TDD_CRYPTO_KEY:-}" ]; then')
    admin = text.index('ADMIN_STATUS="$("${SF_ADMIN[@]}" --status 2>&1)"')
    pg = text.index('PG_CHECK="$(tdd _smoke pg-check 2>&1)"')
    exists = text.index('sf_exists roles "$ROLE_INS" && EXISTING=')
    assert key < admin < pg < exists < text.index('common_init "$LOG" "$VERBOSE"')
    assert "tdd env set --crypto" not in [
        ln.strip() for ln in text.splitlines() if not ln.lstrip().startswith("#")
    ]
    assert "set-crypto" not in text.split("STAGE_NAMES=(", 1)[1].split(")", 1)[0]


def test_the_snow_smoke_never_sends_a_file_it_did_not_just_write():
    """A writer that failed once left SF_FILE naming the previous file, the
    teardown, which the stage then ran: SF_FILE is cleared first, set last, and
    a file not written fails the stage."""
    body = _snow_script().split("sf_file() {", 1)[1].split("\n}", 1)[0]
    lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
    assert lines[1] == 'SF_FILE=""' and lines[-1] == 'SF_FILE="$file"'
    assert "common_stage_failed" in body


def test_a_run_resumed_at_a_stage_runs_from_it_with_what_came_before_restored(
    tmp_path, resource_folder
):
    """--from-stage: the stages before it are reported as an earlier run's,
    their bodies do not run, their restore branch does; a name is as good as
    the number the stage lines show; one out of range is refused before
    anything runs."""
    import os
    import subprocess

    def run(start: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [
                "bash",
                resource_folder / "from_stage.sh",
                smoke.scripts_dir() / "_common.sh",
                tmp_path / f"run-{start}.log",
                start,
            ],
            check=False,
            capture_output=True,
            text=True,
            env={**os.environ, "SMOKE_ENGINE": _smoke_engine(), "NO_COLOR": "1"},
        )

    for start in ("2", "use"):
        done = run(start)
        assert done.returncode == 0, done.stdout + done.stderr
        log = (tmp_path / f"run-{start}.log").read_text()
        assert "made-it" not in log and "used-restored" in log, log
        assert "cleaned-restored" in log, log
        assert "--- [1] make: done by an earlier run" in done.stdout, done.stdout
        assert "· make (done by an earlier run)" in done.stdout, done.stdout
        assert "✓ use" in done.stdout and "✓ cleanup" in done.stdout, done.stdout
    done = run("1")
    assert done.returncode == 0 and "used-made" in (tmp_path / "run-1.log").read_text()
    for bad in ("0", "5", "nope"):
        done = run(bad)
        assert done.returncode == 1 and "--from-stage" in done.stderr, done.stderr


def test_the_snow_smoke_resumes_from_a_stage_with_what_the_earlier_run_kept():
    """--from-stage: every stage's body is conditional on the engine, the work
    folder is the same for both runs, what later stages read is kept as it is
    learned, the existence check gives way, and an earlier run with other
    setup options is refused."""
    import re

    text = _snow_script()
    stages = re.findall(
        r"^\s*(?:if )?common_stage (?:--continue )?(\"?[a-z0-9$-]+)", text, re.MULTILINE
    )
    conditional = re.findall(
        r"^\s*if common_stage (?:--continue )?(\"?[a-z0-9$-]+)", text, re.MULTILINE
    )
    assert set(stages) - set(conditional) == {"cleanup"}, set(stages) - set(conditional)
    assert 'WORK="$COMMON_TMP/smoke-$INSTANCE.run"' in text and "mktemp" not in text
    for var in (
        "SFA__ACCOUNT",
        "SF_EGRESS SF_CLIENT_IP",
        "PG_HOST",
        "SF_PACKAGE_PATCH",
        "SERVER",
    ):
        assert f"sf_keep {var}\n" in text, var
    assert 'if [ -z "$FORCE" ] && [ -z "$FROM_STAGE" ]; then' in text
    assert 'if [ "$RUN_OPTIONS_WAS" != "$RUN_OPTIONS" ]; then' in text
    assert 'common_from_stage "$FROM_STAGE" || exit 1' in text
    # a skipped stage's shell state comes back: the venv, the domain values
    venv = text.split("if common_stage create-venv ", 1)[1].split("\nfi\n", 1)[0]
    assert (
        'else\n    common_run tdd venv deactivate --force\n    common_run tdd venv activate --name "$VENV"'
        in venv
    )
    domains = text.split("if common_stage domains ", 1)[1].split("\nfi\n", 1)[0]
    assert "else\n    sf_domain_values" in domains
    # a domain value is never kept: it holds credentials
    assert not re.search(r"sf_keep .*\b(STORD|STORS|LLM)__", text)
    # the numbering does not depend on --py-cache-clean
    assert "STAGE_NAMES=(unset-td unset-pypi snowflake systems pycache)" in text
