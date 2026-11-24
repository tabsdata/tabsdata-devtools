#
# Copyright 2026 Tabsdata Inc.
#

"""Whether a model fits this machine, asked before the server downloads or
loads it, so nobody fills a laptop's disk or memory by mistake.

The files are the ones llama.cpp's ``-hf`` would take (``find_best_model`` in
its ``common/download.cpp``): the tag given, matched as a whole token, else
``Q4_K_M``, else ``Q8_0``, else the first model file -- never an ``imatrix`` or
a sidecar (a projector or a draft head) -- with every shard of a split model.
Their sizes come from Hugging Face's API.

- **Memory**: the weights, 2 GB for the compute buffers, and the context:
  every slot's (``--parallel`` x ``--ctx`` tokens, the pool llama.cpp
  allocates) at a fifth of the weights per 128k tokens, as measured on
  gpt-oss-20b (12.1 GB of weights, 3.4 GB beside them with two 64k slots). All
  must fit in three quarters of the machine's memory: what macOS lets its GPU
  take by default, and what leaves room for the instance and the rest on any
  system. The context's share is that one model's; a model without sliding
  window attention takes more.
- **Disk**: what is not in the cache yet, and 5 GB more, must fit on the disk
  the cache is on -- the one llama.cpp uses: ``LLAMA_CACHE``, else
  ``HF_HUB_CACHE``, else ``HUGGINGFACE_HUB_CACHE``, else ``HF_HOME/hub``, else
  ``XDG_CACHE_HOME/huggingface/hub``, else ``.cache/huggingface/hub`` in the
  home folder.

The weights' size, once known, is kept in the system's descriptor: a restart
checks the memory with it, asking Hugging Face nothing. ``--fit-check off``
skips both, for a machine that knows better.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import urllib.parse
from dataclasses import dataclass
from pathlib import Path

import psutil
from tabsdata_dev.common.systems.errors import TdxError
from tabsdata_dev.common.systems.systems._common.hosting.native import download

GB = 1_000_000_000
FILES_API = "https://huggingface.co/api/models/{repo}/tree/main?recursive=true"
DEFAULT_TAGS = ("Q4_K_M", "Q8_0")
SIDECARS = ("mmproj", "mtp-", "dflash-", "eagle3-", "dspark-")
#: The share of the machine's memory a model may take.
MEMORY_SHARE = 0.75
#: The share of the weights the context takes per CALIBRATED_TOKENS of it.
CONTEXT_SHARE = 0.2
CALIBRATED_TOKENS = 2 * 65536
BUFFERS = 2 * GB
DISK_MARGIN = 5 * GB

_SPLIT = re.compile(r"^(.+)-([0-9]{5})-of-([0-9]{5})\.gguf$", re.IGNORECASE)


@dataclass(frozen=True)
class ModelFile:
    path: str
    size: int


@dataclass(frozen=True)
class Fit:
    weights: int
    warnings: tuple[str, ...]


def split_repo(llm: str) -> tuple[str, str]:
    """``user/model[:tag]`` as ``(repo, tag)``."""
    repo, _, tag = llm.partition(":")
    return repo, tag


def _is_model(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return (
        name.endswith(".gguf")
        and "imatrix" not in name
        and not any(keyword in name for keyword in SIDECARS)
    )


def _first_shard_or_whole(path: str) -> bool:
    split = _SPLIT.match(path)
    return split is None or int(split.group(2)) == 1


def model_files(files: list[ModelFile], tag: str) -> list[ModelFile]:
    """The files ``-hf`` downloads for ``tag`` (empty: llama.cpp's default),
    every shard included; empty when none matches."""
    candidates = [
        f for f in files if _is_model(f.path) and _first_shard_or_whole(f.path)
    ]
    primary = None
    for wanted in (tag,) if tag else DEFAULT_TAGS:
        token = re.compile(rf"(^|[-./]){re.escape(wanted)}[.-]", re.IGNORECASE)
        primary = next((f for f in candidates if token.search(f.path)), None)
        if primary is not None:
            break
    if primary is None and not tag and candidates:
        primary = candidates[0]
    if primary is None:
        return []
    split = _SPLIT.match(primary.path)
    if split is None:
        return [primary]
    prefix, count = split.group(1), split.group(3)
    names = {f"{prefix}-{i:05d}-of-{count}.gguf" for i in range(1, int(count) + 1)}
    return [f for f in files if f.path in names]


def repo_files(repo: str) -> list[ModelFile]:
    """Every file of a Hugging Face model repository, with its size."""
    token = os.environ.get("HF_TOKEN", "").strip()
    listing = json.loads(
        download.read(
            FILES_API.format(repo=urllib.parse.quote(repo, safe="/")),
            what=f"the files of {repo}",
            headers={"Authorization": f"Bearer {token}"} if token else None,
        )
    )
    return [
        ModelFile(
            entry["path"],
            int((entry.get("lfs") or {}).get("size") or entry.get("size") or 0),
        )
        for entry in listing
        if entry.get("type") == "file"
    ]


def cache_dir(environ: dict[str, str] | None = None, home: Path | None = None) -> Path:
    """Where llama.cpp keeps what ``-hf`` downloads (the arguments are for tests)."""
    env = os.environ if environ is None else environ
    for name, below in (
        ("LLAMA_CACHE", ()),
        ("HF_HUB_CACHE", ()),
        ("HUGGINGFACE_HUB_CACHE", ()),
        ("HF_HOME", ("hub",)),
        ("XDG_CACHE_HOME", ("huggingface", "hub")),
    ):
        if env.get(name):
            return Path(env[name], *below)
    return (home or Path.home()) / ".cache" / "huggingface" / "hub"


def cached(cache: Path, repo: str, path: str) -> bool:
    """Whether ``path`` of ``repo`` is already in the cache, in any snapshot."""
    snapshots = cache / f"models--{repo.replace('/', '--')}" / "snapshots"
    return snapshots.is_dir() and any((s / path).is_file() for s in snapshots.iterdir())


def _existing(path: Path) -> Path:
    while not path.exists() and path != path.parent:
        path = path.parent
    return path


def _gb(size: float) -> str:
    return f"{size / GB:.1f} GB"


def memory_needed(weights: int, ctx: int, parallel: int) -> float:
    context = weights * CONTEXT_SHARE * ctx * parallel / CALIBRATED_TOKENS
    return weights + context + BUFFERS


def check(
    llm: str,
    *,
    ctx: int,
    parallel: int,
    files: list[ModelFile] | None = None,
    weights: int | None = None,
) -> Fit:
    """Refuse a model this machine cannot hold. With `weights`, the size found
    when the system was created, only the memory is checked and Hugging Face is
    not asked: the model was downloaded then. Returns the weights' size and the
    warnings that do not refuse it (memory in use right now)."""
    repo, tag = split_repo(llm)
    chosen = None
    if weights is None:
        chosen = model_files(repo_files(repo) if files is None else files, tag)
        if not chosen:
            raise TdxError(
                f"{repo} has no GGUF model file"
                + (f" tagged {tag}" if tag else "")
                + " that llama.cpp would load"
            )
        weights = sum(f.size for f in chosen)
    needed = memory_needed(weights, ctx, parallel)
    total = psutil.virtual_memory().total
    allowed = total * MEMORY_SHARE
    escape = "pass --fit-check off to run it anyway"
    if needed > allowed:
        raise TdxError(
            f"{llm} needs about {_gb(needed)} of memory ({_gb(weights)} of weights, "
            f"{parallel} slots of {ctx} tokens), and this machine allows "
            f"{_gb(allowed)} (three quarters of {_gb(total)}): pick a smaller model, "
            f"fewer slots or a smaller context, or {escape}"
        )
    cache = cache_dir()
    missing = (
        sum(f.size for f in chosen if not cached(cache, repo, f.path)) if chosen else 0
    )
    if missing:
        free = shutil.disk_usage(_existing(cache)).free
        if missing + DISK_MARGIN > free:
            raise TdxError(
                f"{llm} downloads {_gb(missing)} into {cache}, which has "
                f"{_gb(free)} free (5 GB must stay free): make room or {escape}"
            )
    warnings = []
    available = psutil.virtual_memory().available
    if needed > available:
        warnings.append(
            f"{llm} needs about {_gb(needed)} of memory and {_gb(available)} is free "
            f"now: another model or program may have to give way"
        )
    return Fit(weights, tuple(warnings))
