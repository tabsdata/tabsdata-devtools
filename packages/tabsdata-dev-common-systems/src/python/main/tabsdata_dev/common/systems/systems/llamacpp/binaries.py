#
# Copyright 2026 Tabsdata Inc.
#

"""The llama.cpp build a ``llamacpp`` system runs, for this machine's platform.

llama.cpp publishes a release per build (``b<number>``), several a day, each a
prerelease with one archive per platform and accelerator. One build is pinned
(:data:`PINNED_BUILD`), so every machine runs the same server until the pin is
moved on purpose; ``--build`` on create picks another.

The archives are ``.tar.gz`` on macOS and Linux, holding one top-level
directory (``llama-<build>/``) with the programs and their shared libraries
(some of them symlinks), and ``.zip`` on Windows, flat so far. The Linux ones
are built on Ubuntu, so a distribution with an older C library may not run
them. Either is checked
against the ``sha256`` digest GitHub's release API records for the asset, and
cached by name in ``<tdd_dir>/data/system-native-cache/llamacpp/``: a system's
own tree is a copy, so destroying a system never costs a download.
"""

from __future__ import annotations

import json
import platform
import shutil
import tarfile
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from tabsdata_dev.common.core import datadir
from tabsdata_dev.common.systems.errors import TdxError
from tabsdata_dev.common.systems.systems._common.hosting.native import download

REPOSITORY = "ggml-org/llama.cpp"
#: The build every system runs unless ``--build`` names another. Moving it,
#: check that :mod:`.fit` still takes the files ``-hf`` takes
#: (``find_best_model`` in ``common/download.cpp``) from the cache it reads
#: (``common/hf-cache.cpp``).
PINNED_BUILD = "b12125"
RELEASE_API = f"https://api.github.com/repos/{REPOSITORY}/releases/tags/{{build}}"
RELEASE_DOWNLOAD = (
    f"https://github.com/{REPOSITORY}/releases/download/{{build}}/{{asset}}"
)
API_HEADERS = {"Accept": "application/vnd.github+json"}
#: The accelerators an archive is built for. macOS takes none: its arm64
#: build carries Metal, its x64 build runs on the CPU.
ACCELERATORS = ("cpu", "vulkan")
CACHE = "system-native-cache"


def cache_directory() -> Path:
    return datadir.data_dir(CACHE) / "llamacpp"


def _arch(machine: str) -> str:
    arch = {"arm64": "arm64", "aarch64": "arm64", "x86_64": "x64", "amd64": "x64"}
    found = arch.get(machine.lower())
    if found is None:
        raise TdxError(f"no llama.cpp build for a {machine} machine")
    return found


def asset_name(
    build: str,
    accel: str = "cpu",
    system: str | None = None,
    machine: str | None = None,
) -> str:
    """The release asset for this machine (the arguments are for tests)."""
    system = system or platform.system()
    arch = _arch(machine or platform.machine())
    if accel not in ACCELERATORS:
        raise TdxError(
            f"unknown accelerator {accel!r} (one of {', '.join(ACCELERATORS)})"
        )
    if system == "Darwin":
        if accel != "cpu":
            raise TdxError(
                "on macOS llama.cpp uses Metal (arm64) or the CPU: no --accel"
            )
        return f"llama-{build}-bin-macos-{arch}.tar.gz"
    if system == "Linux":
        flavour = "ubuntu-vulkan" if accel == "vulkan" else "ubuntu"
        return f"llama-{build}-bin-{flavour}-{arch}.tar.gz"
    if system == "Windows":
        return f"llama-{build}-bin-win-{accel}-{arch}.zip"
    raise TdxError(f"no llama.cpp build for {system}")


def asset_digest(release: dict, asset: str) -> str:
    """The sha256 GitHub records for `asset` in a release document."""
    for entry in release.get("assets", []):
        if entry.get("name") == asset:
            digest = entry.get("digest") or ""
            if digest.startswith("sha256:"):
                return digest.removeprefix("sha256:")
            raise TdxError(f"the release lists {asset} without a sha256 digest")
    raise TdxError(f"llama.cpp {release.get('tag_name', '?')} has no asset {asset}")


def archive(build: str, accel: str) -> Path:
    """The cached archive for this machine, downloaded and checked once."""
    asset = asset_name(build, accel)
    path = cache_directory() / asset
    if path.is_file() and path.stat().st_size > 0:
        print(f">>> llama.cpp {build} already cached at {path}")
        return path
    release = json.loads(
        download.read(
            RELEASE_API.format(build=build),
            what=f"the llama.cpp {build} release",
            headers=API_HEADERS,
        )
    )
    return download.fetch(
        RELEASE_DOWNLOAD.format(build=build, asset=asset),
        path,
        what=f"llama.cpp {build} ({asset})",
        sha256=asset_digest(release, asset),
    )


def expand(archive_path: Path, tree: Path) -> None:
    """Unpack an archive as `tree`, holding ``llama-server`` itself. Either
    kind may hold one top-level directory, which is dropped; either is unpacked
    beside `tree` and renamed, so a failure halfway leaves no tree."""
    tree.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=tree.parent, prefix=".unpack-") as scratch:
        root = Path(scratch) / "tree"
        unpacked = Path(scratch) / "unpacked"
        if archive_path.name.endswith(".zip"):
            with zipfile.ZipFile(archive_path) as zf:
                for info in zf.infolist():
                    if not _safe_member(info.filename):
                        raise TdxError(
                            f"{archive_path} holds an unsafe path {info.filename}"
                        )
                zf.extractall(unpacked)
        else:
            with tarfile.open(archive_path, "r:gz") as tar:
                tar.extractall(unpacked, filter="data")
        tops = list(unpacked.iterdir())
        only = tops[0] if len(tops) == 1 and tops[0].is_dir() else unpacked
        only.rename(root)
        if not any(root.glob("llama-server*")):
            raise TdxError(f"{archive_path} holds no llama-server")
        if tree.exists():
            shutil.rmtree(tree)
        root.rename(tree)


def _safe_member(name: str) -> bool:
    """Whether an archive member stays inside the directory it is unpacked in,
    on every platform: no root, drive or ``..``."""
    path = PurePosixPath(name.replace("\\", "/"))
    return not (
        path.is_absolute()
        or ".." in path.parts
        or (path.parts and path.parts[0].endswith(":"))
    )
