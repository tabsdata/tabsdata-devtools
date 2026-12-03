#
# Copyright 2026 Tabsdata Inc.
#

"""Resolve a system/domain *name* to its descriptor file path.

Systems and domains are addressed by *name* (a plain identifier), each stored as
a file under one data dir: ``<data_dir>/system/<name>`` and
``<data_dir>/domain/<name>``. The data dir is ``<tdd_dir>/data`` (see
``common.core.datadir``) unless ``$TDD_DATA_DIR`` names another.

``--data-dir DIR``, which every verb of both tools takes, is applied once by the
dispatcher through :func:`use`, which sets ``$TDD_DATA_DIR`` for the run. One
root rather than a directory per store, and the environment rather than an
argument threaded through: a verb reads both stores (a domain create loads its
system, a system destroy scans the domains on it), the batch weighs its targets
from the store, and the children a batch or a toolset reroute spawns inherit the
environment -- so every read of the run, in every process, sees the same store.
``~`` is expanded; the directories are created by the writer's mkdir on first
use.
"""

from __future__ import annotations

import os
from pathlib import Path

from tabsdata_dev.common.core import datadir
from tabsdata_dev.common.systems import constants


def use(dir_opt: str | None) -> None:
    """Point this run, and every child it spawns, at the data dir `dir_opt`.
    Absolute, so a child started in another working directory reads the same
    store; nothing changes when the flag was not given."""
    if dir_opt:
        os.environ[constants.ENV_DATA_DIR] = os.path.abspath(Path(dir_opt).expanduser())


def data_dir() -> Path:
    """The root holding ``system/`` and ``domain/``."""
    raw = os.environ.get(constants.ENV_DATA_DIR)
    return Path(raw).expanduser() if raw else datadir.tdd_dir() / "data"


def system_dir() -> Path:
    return data_dir() / constants.SYS_TOOL


def domain_dir() -> Path:
    return data_dir() / constants.DOM_TOOL


def system_path(name: str) -> Path:
    return system_dir() / name


def domain_path(name: str) -> Path:
    return domain_dir() / name
