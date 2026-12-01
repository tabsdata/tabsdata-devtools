#
# Copyright 2026 Tabsdata Inc.
#

"""llamacpp: the build it picks for a machine, the archive it unpacks, the
descriptor it plans and the command line it runs, and a whole lifecycle
against a stand-in server -- nothing that downloads or loads a model."""

import io
import socket
import sys
import tarfile
import zipfile
from pathlib import Path

import psutil
import pytest
from tabsdata_dev.common.core.ports import PORT_RANGE, find_free_port
from tabsdata_dev.common.systems import systems
from tabsdata_dev.common.systems.errors import TdxError
from tabsdata_dev.common.systems.systems.llamacpp import backend as llama
from tabsdata_dev.common.systems.systems.llamacpp import binaries, fit

SLUG = "llamacpp"
WEIGHTS = 12_100_000_000


@pytest.fixture
def tdd_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("TDD_DIR", str(tmp_path / "tdd"))
    monkeypatch.setattr(binaries, "cache_directory", lambda: tmp_path / "cache")
    return tmp_path / "tdd"


# ---- which build -------------------------------------------------------------


@pytest.mark.parametrize(
    ("system", "machine", "accel", "asset"),
    [
        ("Darwin", "arm64", "cpu", "llama-b1-bin-macos-arm64.tar.gz"),
        ("Darwin", "x86_64", "cpu", "llama-b1-bin-macos-x64.tar.gz"),
        ("Linux", "x86_64", "cpu", "llama-b1-bin-ubuntu-x64.tar.gz"),
        ("Linux", "aarch64", "cpu", "llama-b1-bin-ubuntu-arm64.tar.gz"),
        ("Linux", "x86_64", "vulkan", "llama-b1-bin-ubuntu-vulkan-x64.tar.gz"),
        ("Windows", "AMD64", "cpu", "llama-b1-bin-win-cpu-x64.zip"),
        ("Windows", "ARM64", "vulkan", "llama-b1-bin-win-vulkan-arm64.zip"),
    ],
)
def test_each_platform_gets_its_own_archive(system, machine, accel, asset):
    assert binaries.asset_name("b1", accel, system, machine) == asset


def test_an_accelerator_macos_has_no_build_for_is_refused():
    with pytest.raises(TdxError, match="Metal"):
        binaries.asset_name("b1", "vulkan", "Darwin", "arm64")
    with pytest.raises(TdxError, match="unknown accelerator"):
        binaries.asset_name("b1", "cuda", "Linux", "x86_64")
    with pytest.raises(TdxError, match="no llama.cpp build"):
        binaries.asset_name("b1", "cpu", "Linux", "riscv64")


def test_the_checksum_is_the_digest_the_release_records():
    release = {
        "tag_name": "b1",
        "assets": [
            {"name": "a.zip", "digest": "sha256:abc"},
            {"name": "b.zip", "digest": None},
        ],
    }
    assert binaries.asset_digest(release, "a.zip") == "abc"
    with pytest.raises(TdxError, match="without a sha256"):
        binaries.asset_digest(release, "b.zip")
    with pytest.raises(TdxError, match="has no asset c.zip"):
        binaries.asset_digest(release, "c.zip")


# ---- into a system's own tree ----------------------------------------------


def test_a_tarball_is_unpacked_from_its_top_directory_symlinks_included(tmp_path):
    archive = tmp_path / "llama.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        for name, content in {
            "llama-b1/llama-server": b"server",
            "llama-b1/libllama.0.9.dylib": b"lib",
        }.items():
            info = tarfile.TarInfo(name)
            info.size = len(content)
            info.mode = 0o755
            tar.addfile(info, io.BytesIO(content))
        link = tarfile.TarInfo("llama-b1/libllama.dylib")
        link.type = tarfile.SYMTYPE
        link.linkname = "libllama.0.9.dylib"
        tar.addfile(link)
    tree = tmp_path / "sys" / "llama.cpp"
    binaries.expand(archive, tree)
    assert (tree / "llama-server").read_bytes() == b"server"
    assert (tree / "libllama.dylib").resolve().name == "libllama.0.9.dylib"
    assert [p.name for p in tree.parent.iterdir()] == ["llama.cpp"]


@pytest.mark.parametrize("top", ["", "llama-b1/"])
def test_a_zip_is_unpacked_flat_or_from_its_top_directory(tmp_path, top):
    archive = tmp_path / "llama.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr(f"{top}llama-server.exe", b"server")
        zf.writestr(f"{top}ggml.dll", b"lib")
    tree = tmp_path / "sys" / "llama.cpp"
    binaries.expand(archive, tree)
    assert sorted(p.name for p in tree.iterdir()) == ["ggml.dll", "llama-server.exe"]


@pytest.mark.parametrize(
    "name", ["../escape", "/escape", "C:/escape", "a\\..\\..\\escape"]
)
def test_a_zip_reaching_outside_its_directory_is_refused(tmp_path, name):
    unsafe = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(unsafe, "w") as zf:
        zf.writestr(name, b"x")
        zf.writestr("llama-server.exe", b"server")
    with pytest.raises(TdxError, match="unsafe path"):
        binaries.expand(unsafe, tmp_path / "other")


def test_an_archive_without_the_server_leaves_no_tree(tmp_path):
    archive = tmp_path / "llama.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("llama-cli.exe", b"cli")
    with pytest.raises(TdxError, match="no llama-server"):
        binaries.expand(archive, tmp_path / "sys" / "llama.cpp")
    assert not (tmp_path / "sys" / "llama.cpp").exists()


# ---- the descriptor and the command line ------------------------------------


def test_the_type_is_registered_out_of_all_and_owns_its_slot():
    # appended after awsglue; the types after it keep every slot before theirs
    order = systems.slot_order()
    assert order[order.index("awsglue") + 1] == SLUG
    assert SLUG in systems.all_slugs() and SLUG not in systems.slugs_for_all()
    backend = systems.get(SLUG)
    assert (backend.hosting, backend.nature) == ("native", "ai_provider")


def test_a_plan_records_the_endpoint_a_client_needs(tdd_dir):
    backend = systems.get(SLUG)
    meta = backend.plan_system("local1", {"PORT": "23555", "API_KEY": "k"})
    assert meta["API_BASE"] == "http://127.0.0.1:23555/v1"
    assert (meta["API_KEY"], meta["MODEL"]) == ("k", "gpt-oss-20b")
    assert (meta["LLM"], meta["CTX"], meta["PARALLEL"]) == (
        llama.DEFAULT_LLM,
        llama.DEFAULT_CTX,
        llama.DEFAULT_PARALLEL,
    )
    assert meta["BUILD"] == binaries.PINNED_BUILD
    assert meta["NATIVE_DIR"] == str(tdd_dir / "data" / "system-native" / "local1")

    backend.use_hostname("::1")
    assert backend.plan_system("x", {"PORT": "1"})["API_BASE"] == "http://[::1]:1/v1"
    with pytest.raises(TdxError, match="--ctx takes a positive number"):
        backend.plan_system("x", {"PORT": "1", "CTX": "0"})


@pytest.mark.parametrize(
    "llm, name",
    [
        ("ggml-org/gpt-oss-120b-GGUF", "gpt-oss-120b"),
        ("unsloth/Qwen3-Coder-Next-GGUF:Q8_0", "Qwen3-Coder-Next:Q8_0"),
        ("someone/plain-model", "plain-model"),
        ("someone/tiny.gguf", "tiny"),
    ],
)
def test_the_server_answers_to_the_models_own_name(llm, name):
    assert llama.served_name(llm) == name


def test_the_key_comes_from_a_file_and_each_slot_gets_the_whole_context(tdd_dir):
    backend = systems.get(SLUG)
    meta = backend.plan_system("s", {"PORT": "23555", "CTX": "32768", "PARALLEL": "4"})
    root = tdd_dir / "s"
    args = backend.server_args(root, meta)
    assert meta["API_KEY"] not in args
    assert args[args.index("--api-key-file") + 1] == str(root / llama.KEY_FILE)
    assert args[args.index("--host") + 1] == "127.0.0.1"
    assert args[args.index("--alias") + 1] == meta["MODEL"]
    assert args[args.index("--parallel") + 1] == "4"
    assert "--kv-unified" in args
    assert args[args.index("--kv-unified-per-slot") + 1] == "32768"
    assert "-c" not in args and "--ctx-size" not in args

    backend.use_hostname("buildbox")
    meta = backend.plan_system("s", {"PORT": "23555"})
    assert backend.server_args(root, meta)[2] == "0.0.0.0"


def test_another_servers_settings_never_reach_this_one():
    env = llama.Llamacpp.server_env(
        {
            "LLAMA_ARG_CTX_SIZE": "4096",
            "LLAMA_API_KEY": "other",
            "LLAMA_CACHE": "/models",
            "HF_TOKEN": "t",
            "PATH": "p",
        }
    )
    assert env == {"LLAMA_CACHE": "/models", "HF_TOKEN": "t", "PATH": "p"}


# ---- a whole lifecycle, against a stand-in -----------------------------------


def _free_port() -> str:
    return str(find_free_port(PORT_RANGE))


@pytest.fixture
def fake(tdd_dir, monkeypatch, resource_folder):
    """A llamacpp backend whose build is an empty tree and whose server is the
    stand-in, run by this interpreter."""
    script = resource_folder / "fake_llama_server.py"

    def build(meta):
        def expand(_archive, tree):
            tree.mkdir(parents=True)
            (tree / f"llama-server{llama.EXE_SUFFIX}").write_bytes(b"")

        return expand

    monkeypatch.setattr(binaries, "archive", lambda build, accel: None)
    monkeypatch.setattr(binaries, "expand", build(None))
    monkeypatch.setattr(
        llama.Llamacpp,
        "server_args",
        lambda self, root, meta: [sys.executable, str(script), "--port", meta["PORT"]],
    )
    monkeypatch.setattr(llama, "_POLL_SECONDS", 0.1)
    monkeypatch.setattr(fit, "check", lambda llm, **_: fit.Fit(WEIGHTS, ()))
    backend = systems.get(SLUG)
    backend.ready_timeout = 30
    return backend


def test_create_restart_status_and_destroy_drive_one_server(fake):
    meta = fake.plan_system("fake1", {"PORT": _free_port()})
    root = fake._root(meta)
    try:
        assert fake.provision_system(meta) == {llama.WEIGHTS: str(WEIGHTS)}
        assert (root / llama.KEY_FILE).read_text(encoding="utf-8").strip() == meta[
            "API_KEY"
        ]
        first = fake._process(root)
        assert first is not None
        ok, why = fake.system_status(meta)
        assert ok and llama.DEFAULT_LLM in why
        domain_ok, _ = fake.domain_status(dict(meta))
        assert domain_ok

        assert fake.restart_system(meta) == "restarted"
        second = fake._process(root)
        assert second is not None and second.pid != first.pid
        assert (
            not psutil.pid_exists(first.pid) or first.status() == psutil.STATUS_ZOMBIE
        )

        with pytest.raises(TdxError, match="already exists"):
            fake.provision_system(meta)
    finally:
        fake.destroy_system(meta)
    assert not root.exists()
    ok, why = fake.system_status(meta)
    assert not ok and "holds no" in why


def test_stop_keeps_the_server_reported_as_stopped_and_restart_starts_it(fake):
    meta = fake.plan_system("fake2", {"PORT": _free_port()})
    try:
        fake.provision_system(meta)
        assert fake.stop_system(meta) == "stopped"
        assert fake.stop_system(meta) == "already stopped"
        ok, why = fake.system_status(meta)
        assert not ok and "stopped" in why
        assert fake.restart_system(meta) == "started"
        assert fake.system_status(meta)[0]
    finally:
        fake.destroy_system(meta)


def test_a_server_that_exits_fails_the_create_with_its_log(fake, monkeypatch):
    monkeypatch.setattr(
        llama.Llamacpp,
        "server_args",
        lambda self, root, meta: [
            sys.executable,
            "-c",
            "print('no model'); raise SystemExit(3)",
        ],
    )
    meta = fake.plan_system("fake3", {"PORT": _free_port()})
    try:
        with pytest.raises(TdxError, match="exited") as raised:
            fake.provision_system(meta)
        assert "no model" in raised.value.details
    finally:
        fake.destroy_system(meta)


def test_a_record_left_by_another_process_is_not_this_server(fake, tmp_path):
    root = tmp_path / "stale"
    root.mkdir()
    (root / llama.PID_FILE).write_text(
        f'{{"pid": {psutil.Process().pid}, "started": 1.0}}', encoding="utf-8"
    )
    assert fake._process(root) is None


def test_a_server_it_may_not_inspect_is_unknown_not_stopped(tmp_path, monkeypatch):
    root = tmp_path / "denied"
    root.mkdir()
    (root / llama.PID_FILE).write_text(
        '{"pid": 4242, "started": 1.0}', encoding="utf-8"
    )

    def denied(pid):
        raise psutil.AccessDenied(pid)

    monkeypatch.setattr(llama.psutil, "Process", denied)
    with pytest.raises(TdxError, match="may not be inspected") as raised:
        llama.Llamacpp._process(root)
    assert str(root / llama.PID_FILE) in raised.value.details


def test_a_restart_the_fit_refuses_leaves_the_server_running(fake, monkeypatch):
    meta = fake.plan_system("fake7", {"PORT": _free_port()})
    try:
        meta.update(fake.provision_system(meta))
        running = fake._process(fake._root(meta))
        asked = []

        def refused(llm, **kwargs):
            asked.append(kwargs)
            raise TdxError(f"{llm} does not fit")

        monkeypatch.setattr(fit, "check", refused)
        with pytest.raises(TdxError, match="does not fit"):
            fake.restart_system(meta)
        assert fake._process(fake._root(meta)).pid == running.pid
        assert asked == [{"ctx": 65536, "parallel": 2, "weights": WEIGHTS}]
    finally:
        fake.destroy_system(meta)


def test_health_reports_nothing_answering_as_zero():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    assert llama.Llamacpp.health(str(port), timeout=1)[0] == 0


def test_create_takes_the_models_options_and_info_exports_what_a_client_needs(
    tmp_path, monkeypatch, capsys
):
    from tabsdata_dev.common.systems import constants, descriptor, store
    from test_systems import _run_json

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TDD_DIR", str(tmp_path / "tdd"))
    monkeypatch.setenv("_TDD_CRYPTO_KEY", "a-key-for-the-test-only")
    monkeypatch.delenv("_TDD_TOOL", raising=False)
    rc, events = _run_json(
        capsys,
        constants.SYS_TOOL,
        constants.V_CREATE,
        "--type",
        SLUG,
        "--sys",
        "llama120",
        "--llm",
        "ggml-org/gpt-oss-120b-GGUF",
        "--ctx",
        "32768",
        "--port",
        "23599",
        constants.OPT_DESCRIPTOR_ONLY,
    )
    assert rc == 0, events
    meta = descriptor.load(store.system_path("llama120")).meta
    assert (meta["LLM"], meta["CTX"], meta["PARALLEL"]) == (
        "ggml-org/gpt-oss-120b-GGUF",
        "32768",
        llama.DEFAULT_PARALLEL,
    )
    assert meta["API_BASE"] == "http://127.0.0.1:23599/v1" and meta["API_KEY"]
    info = descriptor.load(store.system_path("llama120"))
    lines = descriptor.info_render(info, "export", "LOCAL_LLM", "linux").splitlines()
    for key in ("API_BASE", "API_KEY", "MODEL", "CTX", "LLM"):
        assert any(line.startswith(f"export LOCAL_LLM__{key}=") for line in lines), key


# ---- whether a model fits the machine -----------------------------------------

GPT_OSS_20B = [
    fit.ModelFile("eagle3-gpt-oss-20b-BF16.gguf", 1_700_000_000),
    fit.ModelFile("eagle3-gpt-oss-20b-Q8_0.gguf", 900_000_000),
    fit.ModelFile("gpt-oss-20b-MXFP4.gguf", 12_100_000_000),
    fit.ModelFile("README.md", 1_000),
]
QWEN = [
    fit.ModelFile("BF16/Qwen3-Coder-Next-BF16-00001-of-00002.gguf", 49_000_000_000),
    fit.ModelFile("BF16/Qwen3-Coder-Next-BF16-00002-of-00002.gguf", 49_400_000_000),
    fit.ModelFile("Q5_K_M/Qwen3-Coder-Next-Q5_K_M-00001-of-00003.gguf", 10_000_000),
    fit.ModelFile("Q5_K_M/Qwen3-Coder-Next-Q5_K_M-00002-of-00003.gguf", 49_600_000_000),
    fit.ModelFile("Q5_K_M/Qwen3-Coder-Next-Q5_K_M-00003-of-00003.gguf", 7_200_000_000),
    fit.ModelFile("Qwen3-Coder-Next-F16.gguf", 160_000_000_000),
    fit.ModelFile("Qwen3-Coder-Next-Q4_K_M.gguf", 48_500_000_000),
    fit.ModelFile("Qwen3-Coder-Next-Q4_K_M.imatrix.gguf", 1_000_000),
    fit.ModelFile("mmproj-Qwen3-Coder-Next-F16.gguf", 900_000_000),
]


TWO_64K = {"ctx": 65536, "parallel": 2}


def _names(files):
    return [f.path for f in files]


def test_the_files_are_the_ones_hf_would_download():
    assert _names(fit.model_files(GPT_OSS_20B, "")) == ["gpt-oss-20b-MXFP4.gguf"]
    assert _names(fit.model_files(QWEN, "")) == ["Qwen3-Coder-Next-Q4_K_M.gguf"]
    assert _names(fit.model_files(QWEN, "q5_k_m")) == [
        f"Q5_K_M/Qwen3-Coder-Next-Q5_K_M-0000{i}-of-00003.gguf" for i in (1, 2, 3)
    ]
    assert _names(fit.model_files(QWEN, "F16")) == ["Qwen3-Coder-Next-F16.gguf"]
    assert fit.model_files(QWEN, "Q3_K_S") == []
    assert fit.split_repo("ggml-org/gpt-oss-20b-GGUF:MXFP4") == (
        "ggml-org/gpt-oss-20b-GGUF",
        "MXFP4",
    )


def test_the_cache_is_where_llama_cpp_puts_it(tmp_path):
    home = tmp_path / "home"
    assert fit.cache_dir({}, home) == home / ".cache" / "huggingface" / "hub"
    assert fit.cache_dir({"XDG_CACHE_HOME": "x"}, home) == Path(
        "x", "huggingface", "hub"
    )
    assert fit.cache_dir({"HF_HOME": "h", "XDG_CACHE_HOME": "x"}, home) == Path(
        "h", "hub"
    )
    assert fit.cache_dir({"HUGGINGFACE_HUB_CACHE": "u", "HF_HOME": "h"}, home) == Path(
        "u"
    )
    assert fit.cache_dir({"HF_HUB_CACHE": "c", "HUGGINGFACE_HUB_CACHE": "u"}, home) == (
        Path("c")
    )
    assert fit.cache_dir({"LLAMA_CACHE": "l", "HF_HUB_CACHE": "c"}, home) == Path("l")

    snapshot = (
        tmp_path / "hub" / "models--ggml-org--gpt-oss-20b-GGUF" / "snapshots" / "abc"
    )
    snapshot.mkdir(parents=True)
    (snapshot / "gpt-oss-20b-MXFP4.gguf").write_bytes(b"")
    hub = tmp_path / "hub"
    assert fit.cached(hub, "ggml-org/gpt-oss-20b-GGUF", "gpt-oss-20b-MXFP4.gguf")
    assert not fit.cached(hub, "ggml-org/gpt-oss-120b-GGUF", "gpt-oss-120b-MXFP4.gguf")


class _Memory:
    def __init__(self, total_gb, available_gb):
        self.total = total_gb * fit.GB
        self.available = available_gb * fit.GB


class _Disk:
    def __init__(self, free_gb):
        self.free = free_gb * fit.GB


@pytest.fixture
def machine(tmp_path, monkeypatch):
    """A machine of the test's size, with an empty cache."""
    monkeypatch.setenv("LLAMA_CACHE", str(tmp_path / "cache"))

    def size(memory_gb, free_gb, available_gb=None):
        monkeypatch.setattr(
            fit.psutil,
            "virtual_memory",
            lambda: _Memory(
                memory_gb, memory_gb if available_gb is None else available_gb
            ),
        )
        monkeypatch.setattr(fit.shutil, "disk_usage", lambda path: _Disk(free_gb))

    return size


def test_a_model_the_memory_cannot_hold_is_refused(machine):
    machine(memory_gb=16, free_gb=500)
    with pytest.raises(
        TdxError, match="needs about 16.5 GB of memory.*--fit-check off"
    ):
        fit.check("ggml-org/gpt-oss-20b-GGUF", **TWO_64K, files=GPT_OSS_20B)
    machine(memory_gb=32, free_gb=500)
    assert (
        fit.check("ggml-org/gpt-oss-20b-GGUF", **TWO_64K, files=GPT_OSS_20B).warnings
        == ()
    )


def test_a_download_the_disk_cannot_take_is_refused_unless_it_is_cached(
    machine, tmp_path
):
    machine(memory_gb=128, free_gb=15)
    with pytest.raises(TdxError, match="downloads 12.1 GB.*15.0 GB free"):
        fit.check("ggml-org/gpt-oss-20b-GGUF", **TWO_64K, files=GPT_OSS_20B)
    snapshot = (
        tmp_path / "cache" / "models--ggml-org--gpt-oss-20b-GGUF" / "snapshots" / "abc"
    )
    snapshot.mkdir(parents=True)
    (snapshot / "gpt-oss-20b-MXFP4.gguf").write_bytes(b"")
    assert (
        fit.check("ggml-org/gpt-oss-20b-GGUF", **TWO_64K, files=GPT_OSS_20B).warnings
        == ()
    )


def test_the_memory_grows_with_the_slots_and_their_context(machine):
    machine(memory_gb=24, free_gb=500)
    two = fit.check("ggml-org/gpt-oss-20b-GGUF", **TWO_64K, files=GPT_OSS_20B)
    assert two.warnings == ()
    with pytest.raises(TdxError, match="needs about 23.8 GB.*8 slots of 65536"):
        fit.check("ggml-org/gpt-oss-20b-GGUF", ctx=65536, parallel=8, files=GPT_OSS_20B)
    assert fit.memory_needed(WEIGHTS, 8192, 1) < fit.memory_needed(WEIGHTS, 65536, 2)


def test_a_known_size_checks_the_memory_without_asking_hugging_face(
    machine, monkeypatch
):
    machine(memory_gb=128, free_gb=0)

    def offline(repo):
        raise TdxError("offline")

    monkeypatch.setattr(fit, "repo_files", offline)
    found = fit.check("ggml-org/gpt-oss-20b-GGUF", **TWO_64K, weights=WEIGHTS)
    assert found == fit.Fit(WEIGHTS, ())
    machine(memory_gb=16, free_gb=0)
    with pytest.raises(TdxError, match="needs about 16.5 GB"):
        fit.check("ggml-org/gpt-oss-20b-GGUF", **TWO_64K, weights=WEIGHTS)


def test_memory_in_use_now_is_a_warning_not_a_refusal(machine):
    machine(memory_gb=128, free_gb=500, available_gb=8)
    (warning,) = fit.check(
        "ggml-org/gpt-oss-20b-GGUF", **TWO_64K, files=GPT_OSS_20B
    ).warnings
    assert "8.0 GB is free now" in warning


def test_a_tag_the_repository_lacks_is_refused(machine):
    machine(memory_gb=128, free_gb=500)
    with pytest.raises(TdxError, match="no GGUF model file tagged Q3_K_S"):
        fit.check("unsloth/Qwen3-Coder-Next-GGUF:Q3_K_S", **TWO_64K, files=QWEN)


def test_create_checks_the_fit_first_and_fit_check_off_skips_it(fake, monkeypatch):
    def too_big(llm, **_):
        raise TdxError(f"{llm} does not fit")

    monkeypatch.setattr(fit, "check", too_big)
    meta = fake.plan_system("fake4", {"PORT": _free_port()})
    with pytest.raises(TdxError, match="does not fit"):
        fake.provision_system(meta)
    assert not fake._root(meta).exists()

    meta = fake.plan_system("fake5", {"PORT": _free_port(), "FIT_CHECK": "off"})
    try:
        fake.provision_system(meta)
        assert fake.system_status(meta)[0]
    finally:
        fake.destroy_system(meta)
    with pytest.raises(TdxError, match="--fit-check takes on or off"):
        fake.plan_system("fake6", {"PORT": "1", "FIT_CHECK": "maybe"})
