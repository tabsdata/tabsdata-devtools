#
# Copyright 2026 Tabsdata Inc.
#

import pathlib

import pytest

RESOURCES = pathlib.Path(__file__).parents[2] / "resources" / "test"


@pytest.fixture(autouse=True)
def _own_data_dir(monkeypatch):
    """No test reads the developer's store through $TDD_DATA_DIR, and none
    leaves one behind: a run given --data-dir sets it for itself and its
    children (`store.use`), in this process. Set empty rather than deleted, so
    the teardown removes what a run set; empty reads as unset."""
    monkeypatch.setenv("TDD_DATA_DIR", "")


@pytest.fixture
def resource_folder(request) -> pathlib.Path:
    """src/resources/test/<test module>/: the files of the requesting module."""
    return RESOURCES / request.path.stem


@pytest.fixture
def small_store(tmp_path, monkeypatch):
    """A tdd dir holding two container-free systems, dev1 and fs1, and a batch
    runner that records what it would have started instead of starting it."""
    from tabsdata_dev.common.core import batch as core_batch
    from tabsdata_dev.common.systems import constants, main

    monkeypatch.chdir(tmp_path)  # an fs root is relative to the cwd
    monkeypatch.setenv("TDD_DIR", str(tmp_path / "tdd"))
    monkeypatch.setenv("_TDD_CRYPTO_KEY", "a-key-for-the-test-only")
    monkeypatch.delenv("_TDD_TOOL", raising=False)
    for slug, name in (("dev", "dev1"), ("fs", "fs1")):
        rc = main.run(
            constants.SYS_TOOL,
            [constants.V_CREATE, "--type", slug, "--sys", name, "--format", "json"],
        )
        assert rc == 0, (slug, name)
    started: list[list[str]] = []

    def execute(label, tasks, spawn, out, **kwargs):
        started.extend(step for task in tasks for step in task.steps)
        return 0

    monkeypatch.setattr(core_batch, "execute", execute)
    return started
