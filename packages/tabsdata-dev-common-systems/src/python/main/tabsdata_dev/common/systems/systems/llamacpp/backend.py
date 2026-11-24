#
# Copyright 2026 Tabsdata Inc.
#

"""A local LLM: llama.cpp's ``llama-server`` serving one model on this machine,
over the OpenAI-compatible API (``/v1/chat/completions``, tools included).

The server is the system; a domain is a copy of its credentials, as with the
``anthropic`` and ``openai`` systems. Each system owns
``<tdd_dir>/data/system-native/<system>/``::

    llama.cpp/          its own copy of the build (llama-server and its libraries)
    api-key             the key every request must carry, read by the server
    llama-server.log    the server's output
    server.json         the running server's pid and start time

The model is pulled by the server itself (``-hf``) into the Hugging Face cache
llama.cpp shares with ``huggingface_hub`` (:func:`.fit.cache_dir`), never into the
system's directory: a model of several gigabytes outlives the system, and one
pulled by hand is reused.
That download is also why the type is in ``NOT_IN_ALL``: ``--type ALL`` never
creates it, and why every start first checks that the model fits the machine's
memory and the cache's disk (:mod:`.fit`; ``--fit-check off`` skips it); create
records the weights' size as ``WEIGHTS_BYTES``, so a restart checks without the
network. It is served under the model's own name (:func:`served_name`), which
``info`` gives as ``MODEL``.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import psutil
from tabsdata_dev.common.systems import options
from tabsdata_dev.common.systems.errors import TdxError
from tabsdata_dev.common.systems.systems._common.hosting.native._base import (
    EXE_SUFFIX,
    NATIVE_DIR_KEY,
    NativeHosting,
)
from tabsdata_dev.common.systems.systems._common.nature.credential.ai import (
    AiProvider,
)
from tabsdata_dev.common.systems.systems.llamacpp import binaries, fit

DEFAULT_LLM = "ggml-org/gpt-oss-20b-GGUF"
DEFAULT_CTX = "65536"
DEFAULT_PARALLEL = "2"

TREE = "llama.cpp"
KEY_FILE = "api-key"
SERVER_LOG = "llama-server.log"
PID_FILE = "server.json"
WEIGHTS = "WEIGHTS_BYTES"

#: The server always runs on this machine.
PROBE_HOST = "127.0.0.1"
_POLL_SECONDS = 2
_PROGRESS_SECONDS = 30
_STOP_TIMEOUT = 30
#: How far a process's start time may stray from the one recorded: Linux
#: derives it from a boot time that clock adjustments can move.
_START_TOLERANCE = 1.0


class Llamacpp(NativeHosting, AiProvider):
    slug = "llamacpp"
    label = "llama.cpp server"
    env_prefix = "LLAMACPP"
    cred_keys = ("API_KEY",)
    # The first start pulls the model, which takes as long as the network does.
    ready_timeout = 3600

    def options(self) -> tuple[options.Option, ...]:
        return (
            options.Option("PORT", "port", options.PORT, "a free host port"),
            options.Option(
                "API_KEY", "api-key", options.RANDOM, "a generated key", secret=True
            ),
            options.Option(
                "LLM",
                "llm",
                options.SYNTH,
                f"{DEFAULT_LLM} (a Hugging Face repo[:quant])",
            ),
            options.Option(
                "CTX", "ctx", options.SYNTH, f"{DEFAULT_CTX} tokens per request slot"
            ),
            options.Option(
                "PARALLEL",
                "parallel",
                options.SYNTH,
                f"{DEFAULT_PARALLEL} request slots",
            ),
            options.Option(
                "ACCEL",
                "accel",
                options.SYNTH,
                f"cpu ({' or '.join(binaries.ACCELERATORS)}; macOS arm64 always has Metal)",
            ),
            options.Option(
                "FIT_CHECK",
                "fit-check",
                options.SYNTH,
                "on (refuse a model the machine's memory or disk cannot hold)",
            ),
            options.Option(
                "BUILD",
                "build",
                options.SYNTH,
                f"{binaries.PINNED_BUILD} (a llama.cpp release)",
            ),
        )

    def synth_default(self, name: str, sys_name: str) -> str:
        return {
            "LLM": DEFAULT_LLM,
            "CTX": DEFAULT_CTX,
            "PARALLEL": DEFAULT_PARALLEL,
            "ACCEL": "cpu",
            "FIT_CHECK": "on",
            "BUILD": binaries.PINNED_BUILD,
        }[name]

    # ---- paths ----------------------------------------------------------

    @staticmethod
    def _root(meta: dict[str, str]) -> Path:
        value = meta.get(NATIVE_DIR_KEY, "")
        if not value:
            raise TdxError(f"the descriptor has no {NATIVE_DIR_KEY}")
        return Path(value)

    @staticmethod
    def _program(root: Path) -> Path:
        return root / TREE / f"llama-server{EXE_SUFFIX}"

    # ---- the server -----------------------------------------------------

    def server_args(self, root: Path, meta: dict[str, str]) -> list[str]:
        """The command line: the key from a file, never argv, where every
        process listing would show it; a context of CTX tokens for each of the
        PARALLEL slots (one shared pool, each slot capped)."""
        return [
            str(self._program(root)),
            "--host",
            "0.0.0.0" if self.listens_everywhere(meta) else PROBE_HOST,
            "--port",
            meta["PORT"],
            "--api-key-file",
            str(root / KEY_FILE),
            "--hf-repo",
            meta["LLM"],
            "--alias",
            meta["MODEL"],
            "--jinja",
            "--no-mmproj",
            "--parallel",
            meta["PARALLEL"],
            "--kv-unified",
            "--kv-unified-per-slot",
            meta["CTX"],
        ]

    @staticmethod
    def server_env(environ: dict[str, str] | None = None) -> dict[str, str]:
        """This process's environment without llama.cpp's own settings: a
        ``LLAMA_ARG_*`` or ``LLAMA_API_KEY`` a developer exported for another
        server must not reach this one. ``LLAMA_CACHE`` and ``HF_*`` pass."""
        source = os.environ if environ is None else environ
        return {
            k: v
            for k, v in source.items()
            if not (k.startswith("LLAMA_ARG_") or k == "LLAMA_API_KEY")
        }

    def _launch(self, root: Path, meta: dict[str, str]) -> subprocess.Popen:
        """Start the server detached from this process, which exits long
        before it: a session of its own on POSIX, a detached process group on
        Windows. Its output goes to a file, never a pipe, which a server that
        outlives its reader would block on."""
        flags: dict = {}
        if sys.platform == "win32":
            flags["creationflags"] = (
                subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
            )
        else:
            flags["start_new_session"] = True
        print(f">>> starting {self.label} from {root}")
        with open(root / SERVER_LOG, "ab") as log:
            process = subprocess.Popen(
                self.server_args(root, meta),
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                env=self.server_env(),
                cwd=root,
                **flags,
            )
        started = psutil.Process(process.pid).create_time()
        record = root / f"{PID_FILE}.tmp"
        record.write_text(
            json.dumps({"pid": process.pid, "started": started}), encoding="utf-8"
        )
        os.replace(record, root / PID_FILE)
        return process

    @staticmethod
    def _process(root: Path) -> psutil.Process | None:
        """The running server, or None. The start time recorded beside the pid
        tells it apart from a later process that was given the same pid. A
        process this user may not inspect is neither: it raises."""
        path = root / PID_FILE
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            process = psutil.Process(int(record["pid"]))
            if abs(process.create_time() - float(record["started"])) > _START_TOLERANCE:
                return None
            return process if process.is_running() else None
        except psutil.AccessDenied:
            raise TdxError(
                f"cannot tell whether the server recorded in {path} runs: "
                "its process may not be inspected",
                f"if no server of this system is running, remove {path}",
            ) from None
        except (OSError, ValueError, KeyError, psutil.NoSuchProcess):
            return None

    @staticmethod
    def health(port: str, timeout: float = 5.0) -> tuple[int, str]:
        """``GET /health`` (no key needed): 200 once the model is loaded, 503
        while it loads; 0 when nothing answers."""
        url = f"http://{PROBE_HOST}:{port}/health"
        try:
            with urllib.request.urlopen(url, timeout=timeout) as response:
                return response.status, response.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as error:
            return error.code, error.read().decode("utf-8", "replace")
        except (urllib.error.URLError, OSError):
            return 0, ""

    def _tail(self, root: Path, lines: int = 30) -> str:
        path = root / SERVER_LOG
        if not path.is_file():
            return ""
        text = path.read_text(encoding="utf-8", errors="replace").splitlines()
        return f"{path}:\n  " + "\n  ".join(text[-lines:])

    def _wait_ready(self, root: Path, meta: dict[str, str], process) -> None:
        """Until /health says the model is loaded, the process exits, or the
        timeout passes, printing the server's last line now and then: the
        first start downloads the model, which can take many minutes."""
        deadline = time.monotonic() + self.ready_timeout
        progress = time.monotonic() + _PROGRESS_SECONDS
        while time.monotonic() < deadline:
            status, _ = self.health(meta["PORT"])
            if status == 200:
                return
            if process.poll() is not None:
                raise TdxError(
                    f"{self.label} exited ({process.returncode}) before it was ready",
                    self._tail(root),
                )
            if time.monotonic() >= progress:
                last = self._tail(root, 1).splitlines()[-1:] or [""]
                print(f">>> waiting for {meta['LLM']}: {last[0].strip()}")
                progress = time.monotonic() + _PROGRESS_SECONDS
            time.sleep(_POLL_SECONDS)
        raise TdxError(
            f"{self.label} was not ready after {self.ready_timeout}s", self._tail(root)
        )

    @staticmethod
    def _fits(meta: dict[str, str], *, warn: bool = True) -> dict[str, str]:
        """Refuse a model this machine cannot hold, before anything is
        downloaded or loaded; ``--fit-check off`` (``FIT_CHECK``) skips it.
        Returns the weights' size for the descriptor."""
        if meta.get("FIT_CHECK", "on") == "off":
            print(">>> fit check off: not checking the machine's memory and disk")
            return {}
        known = meta.get(WEIGHTS)
        found = fit.check(
            meta["LLM"],
            ctx=int(meta["CTX"]),
            parallel=int(meta["PARALLEL"]),
            weights=int(known) if known else None,
        )
        if warn:
            for warning in found.warnings:
                print(f">>> warning: {warning}")
        return {WEIGHTS: str(found.weights)}

    def _start(self, root: Path, meta: dict[str, str]) -> None:
        process = self._launch(root, meta)
        try:
            self._wait_ready(root, meta, process)
        except BaseException:
            self._stop(root)
            raise

    def _stop(self, root: Path) -> None:
        """Terminate the server and anything it started; kill what is still
        there once the timeout passes. No signal is assumed: psutil terminates
        a process the way its platform does."""
        process = self._process(root)
        if process is not None:
            print(f">>> stopping {self.label} in {root}")
            family = [*process.children(recursive=True), process]
            for member in family:
                try:
                    member.terminate()
                except psutil.NoSuchProcess:
                    pass
            _, alive = psutil.wait_procs(family, timeout=_STOP_TIMEOUT)
            for member in alive:
                try:
                    member.kill()
                except psutil.NoSuchProcess:
                    pass
            psutil.wait_procs(alive, timeout=_STOP_TIMEOUT)
        (root / PID_FILE).unlink(missing_ok=True)

    # ---- system lifecycle ----------------------------------------------

    def plan_system(
        self, name: str, overrides: dict[str, str] | None = None
    ) -> dict[str, str]:
        o = overrides or {}
        host = self.hostname
        port = o.get("PORT") or str(self.next_free_port())
        meta = {
            "INTERNAL_HOST": host,
            "EXTERNAL_HOST": host,
            "PORT": port,
            "API_KEY": o.get("API_KEY") or self.generate_password(),
            "API_BASE": f"http://{_url_host(host)}:{port}/v1",
            "MODEL": served_name(o.get("LLM") or DEFAULT_LLM),
            "LLM": o.get("LLM") or DEFAULT_LLM,
            "CTX": o.get("CTX") or DEFAULT_CTX,
            "PARALLEL": o.get("PARALLEL") or DEFAULT_PARALLEL,
            "ACCEL": o.get("ACCEL") or "cpu",
            "FIT_CHECK": o.get("FIT_CHECK") or "on",
            "BUILD": o.get("BUILD") or binaries.PINNED_BUILD,
            NATIVE_DIR_KEY: str(self.native_dir(name)),
        }
        for key in ("CTX", "PARALLEL"):
            if not meta[key].isdigit() or int(meta[key]) < 1:
                raise TdxError(
                    f"--{key.lower()} takes a positive number, not {meta[key]!r}"
                )
        if meta["FIT_CHECK"] not in ("on", "off"):
            raise TdxError(f"--fit-check takes on or off, not {meta['FIT_CHECK']!r}")
        binaries.asset_name(meta["BUILD"], meta["ACCEL"])
        return meta

    def fetch_bin(self, done: set[str]) -> None:
        key = f"llamacpp-{binaries.PINNED_BUILD}-cpu"
        if key in done:
            return
        binaries.archive(binaries.PINNED_BUILD, "cpu")
        done.add(key)

    def provision_system(
        self, meta: dict[str, str], *, force: bool = False
    ) -> dict[str, str]:
        root = self._root(meta)
        if root.exists():
            if not force:
                raise TdxError(f"{root} already exists (use --force)")
            self._stop(root)
            self.remove_dir(root)
            print(f">>> --force: removed {root}")
        extra = self._fits(meta)
        root.mkdir(parents=True)
        binaries.expand(binaries.archive(meta["BUILD"], meta["ACCEL"]), root / TREE)
        key = root / KEY_FILE
        key.write_text(meta["API_KEY"] + "\n", encoding="utf-8")
        key.chmod(0o600)
        self._start(root, meta)
        return extra

    def destroy_system(self, meta: dict[str, str]) -> None:
        root = self._root(meta)
        if not root.exists():
            raise TdxError(f"{root} does not exist")
        self._stop(root)
        self.remove_dir(root)

    def system_status(self, meta: dict[str, str]) -> tuple[bool, str]:
        root = self._root(meta)
        if not self._program(root).is_file():
            return False, f"{root} holds no {self.label}"
        if self._process(root) is None:
            return False, f"{self.label} in {root} is stopped"
        status, _ = self.health(meta.get("PORT", ""))
        where = f"{meta.get('EXTERNAL_HOST', PROBE_HOST)}:{meta.get('PORT', '')}"
        if status == 200:
            return True, f"{self.label} on {where} serving {meta.get('LLM', '?')}"
        if status == 503:
            return False, f"{self.label} on {where} is loading {meta.get('LLM', '?')}"
        return False, f"{self.label} is running but {where} does not answer"

    def restart_system(self, meta: dict[str, str]) -> str:
        """Restart a running server, or start one the machine's restart (or a
        crash) left stopped -- which is what restart is for."""
        root = self._root(meta)
        if not self._program(root).is_file():
            raise TdxError(f"{root} holds no {self.label}")
        running = self._process(root) is not None
        # Before the stop, so a refusal leaves a running server running; the
        # memory it holds would make a warning about free memory wrong.
        self._fits(meta, warn=not running)
        if running:
            self._stop(root)
        self._start(root, meta)
        return "restarted" if running else "started"

    def stop_system(self, meta: dict[str, str]) -> str:
        """Stop the server and keep its binaries and model: `restart` starts it
        again."""
        root = self._root(meta)
        if not self._program(root).is_file():
            raise TdxError(f"{root} holds no {self.label}")
        if self._process(root) is None:
            return "already stopped"
        self._stop(root)
        return "stopped"

    # ---- domains: a copy of the credentials, answering when the server does

    def domain_status(self, domain_meta: dict[str, str]) -> tuple[bool, str]:
        present, why = self._creds_present(domain_meta, f"{self.label} domain")
        if not present:
            return present, why
        return self.system_status(domain_meta)


def served_name(llm: str) -> str:
    """The name the server answers to: ``llm``'s model without its user and
    its ``-GGUF`` suffix, with its tag, e.g. ``gpt-oss-20b`` for
    ``ggml-org/gpt-oss-20b-GGUF`` and ``Qwen3-Coder-Next:Q8_0`` for
    ``unsloth/Qwen3-Coder-Next-GGUF:Q8_0``."""
    repo, tag = fit.split_repo(llm)
    name = re.sub(r"[-_.]gguf$", "", repo.rsplit("/", 1)[-1], flags=re.IGNORECASE)
    return f"{name}:{tag}" if tag else name


def _url_host(host: str) -> str:
    return f"[{host}]" if ":" in host else host
