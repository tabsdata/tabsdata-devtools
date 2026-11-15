#
# Copyright 2026 Tabsdata Inc.
#

"""The revops model: Salesforce accounts, opportunities and product usage that
join the finance model on its accounts, for a file domain. Every account is a
finance customer's, usage covers the accounts whose current subscription is
live, and each run continues the state the seed and the earlier runs left --
the next usage day, an opportunity a stage on -- with the two snapshots
restaged as their whole state. No system is reached: the file domain stages
under a temporary folder."""

import argparse
import json
import random
from datetime import timedelta

import pytest
from tabsdata_dev.common.systems import constants, datagen, descriptor, emit
from tabsdata_dev.common.systems.datagen import ChangeSpec, OpKind, OpSelector
from tabsdata_dev.common.systems.models.finance import datagenerator as finance
from tabsdata_dev.common.systems.models.revops import datagenerator as revops

MODEL = "revops"
ACCOUNTS, OPPS, USAGE = "sf_accounts", "sf_opportunities", "product_usage_daily"
OPEN = [s for s, _ in revops.OPEN_STAGES]


def _seed(size=1):
    tables = datagen.load_model(MODEL).build_initial(
        random.Random(datagen.INITIAL_SEED), datagen.BASE_SIZE * size
    )
    return {t.name: t for t in tables}


@pytest.fixture(scope="module")
def seed():
    return _seed()


def _fs_verbs():
    from tabsdata_dev.common.systems.systems.fs.backend import Fs

    return lambda e: datagen.verbs_on(Fs(), e)


def _runs(seed, count):
    """`count` consecutive Mix runs (seeds 1..count) on a file domain, each
    planned by a model of its own from the runs before it, as modify-data
    does."""
    counts = {name: len(t.rows) for name, t in seed.items()}
    model = datagen.load_model(MODEL)
    rows = {e.table: e.rows_per_set for e in model.entities}
    history, out = [], []
    for s in range(1, count + 1):
        spec = ChangeSpec(list(rows), OpSelector.MIX, 3, rows, s, s * 1000)
        out.append(
            datagen.plan(
                datagen.load_model(MODEL),
                spec,
                counts,
                history=list(history),
                verbs=_fs_verbs(),
            )
        )
        history.append(ChangeSpec.from_dict(spec.to_dict()))
    return out


def _changes(txns, table, kind=None):
    return [
        c
        for t in txns
        for c in t
        if c.table == table and (kind is None or c.kind is kind)
    ]


def test_every_account_is_a_finance_customers_and_joins_back(seed):
    customers = {a["Id"] for a in finance.load_accounts()}
    accounts = {r["Id"] for r in seed[ACCOUNTS].rows}
    assert accounts == customers
    assert all(len(i) == 18 for i in accounts)
    assert {r["AccountId"] for r in seed[OPPS].rows} <= accounts
    assert {r["AccountId"] for r in seed[USAGE].rows} <= accounts
    assert len({r["Id"] for r in seed[OPPS].rows}) == len(seed[OPPS].rows)


def test_usage_is_the_live_subscriptions_seats_for_thirty_days_a_size(seed):
    current = finance.current_subscriptions(finance.load_accounts())
    live = {a: s for a, s in current.items() if s["status"] in revops.LIVE}
    usage = seed[USAGE].rows
    assert {r["AccountId"] for r in usage} == set(live)
    for r in usage:
        assert r["LicensedSeats"] == live[r["AccountId"]]["quantity"]
        assert r["PlanCode"] == live[r["AccountId"]]["plan_code"]
    days = sorted({r["UsageDate"] for r in usage})
    assert days[-1] == revops.NOW.date()
    assert len(days) == revops.DAYS_PER_SIZE
    assert (
        len({r["UsageDate"] for r in _seed(3)[USAGE].rows}) == 3 * revops.DAYS_PER_SIZE
    )
    # some accounts use more seats than they pay for: the expansion signal
    assert any(r["ActiveUsers"] > r["LicensedSeats"] for r in usage)


def test_opportunities_carry_their_stage_and_close(seed):
    for r in seed[OPPS].rows:
        assert r["IsClosed"] == (r["StageName"] in (revops.WON, revops.LOST))
        assert r["IsWon"] == (r["StageName"] == revops.WON)
        assert r["Amount"] == revops._money(
            revops.PLAN_YEARLY[r["PlanCode"]] * r["Quantity"]
        )
        if r["IsClosed"]:
            assert r["CloseDate"] <= revops.NOW.date()
        else:
            assert r["CloseDate"] > revops.NOW.date()
    assert {r["StageName"] for r in seed[OPPS].rows} == {*OPEN, revops.WON, revops.LOST}


def test_each_table_takes_its_verbs_on_a_file_domain():
    model = datagen.load_model(MODEL)
    verbs = {e.table: _fs_verbs()(e) for e in model.entities}
    assert verbs == {
        ACCOUNTS: (OpKind.INSERT, OpKind.UPDATE),
        OPPS: (OpKind.INSERT, OpKind.UPDATE),
        USAGE: (OpKind.INSERT,),
    }


def test_the_same_runs_plan_the_same_changes(seed):
    def flat(runs):
        return [
            (c.kind, c.table, c.row, c.where, c.set_values)
            for txns in runs
            for t in txns
            for c in t
        ]

    assert flat(_runs(seed, 3)) == flat(_runs(seed, 3))


def test_each_run_adds_the_next_day_and_moves_open_opportunities_on(seed):
    runs = _runs(seed, 3)
    opps = {r["Id"]: dict(r) for r in seed[OPPS].rows}
    day = revops.NOW.date()
    for txns in runs:
        days = {c.row["UsageDate"] for c in _changes(txns, USAGE)}
        day += timedelta(days=1)
        assert days == {day}
        for c in _changes(txns, OPPS, OpKind.INSERT):
            assert c.row["StageName"] == "Prospecting" and c.row["Id"] not in opps
            opps[c.row["Id"]] = dict(c.row)
        updates = _changes(txns, OPPS, OpKind.UPDATE)
        assert updates
        for c in updates:
            before = opps[c.where["Id"]]
            assert not before["IsClosed"]  # only an open one moves
            stage = c.set_values["StageName"]
            following = OPEN[OPEN.index(before["StageName"]) + 1 :] or [revops.WON]
            assert stage in (revops.LOST, following[0])
            before.update(c.set_values)


def test_a_change_is_stamped_after_every_earlier_one(seed):
    stamps = [
        (c.row or c.set_values)["LastModifiedDate"]
        for txns in _runs(seed, 3)
        for t in txns
        for c in t
        if c.table in (ACCOUNTS, OPPS)
    ]
    assert stamps == sorted(stamps) and len(set(stamps)) == len(stamps)
    seeded = [
        r[col]
        for name in (ACCOUNTS, OPPS)
        for r in seed[name].rows
        for col in ("CreatedDate", "LastModifiedDate")
    ]
    assert stamps[0] > max(seeded)  # never before what it changes


# ---- a file domain: snapshots restaged as their state ------------------------


@pytest.fixture
def ndjson_only(monkeypatch):
    """One format, the one the standard library reads back: the staging is
    the same for every format."""
    pytest.importorskip("polars")
    monkeypatch.setattr(emit, "FILE_FORMATS", ("ndjson",))


def _fs_domain(tmp_path, monkeypatch):
    from tabsdata_dev.common.core import render
    from tabsdata_dev.common.systems import console
    from tabsdata_dev.common.systems.systems.fs.backend import Fs

    console.bind(render.Renderer(constants.DOM_TOOL))
    monkeypatch.setenv("_TDD_CRYPTO_KEY", "a-test-secret-long-enough")
    system = Fs()
    meta = system.domain_meta({"SYS_PATH": str(tmp_path / "root")}, "d1", "")
    path = tmp_path / "d1.desc"
    descriptor.write_domain(
        path, "fs", "d1", sys_name="fs", external_name="d1", meta=meta
    )
    descriptor.set_model(path, MODEL, datagen.entities_of(MODEL))
    return system, path, tmp_path / "root" / "d1"


def _run(module, system, path, tmp_path, verb, **opts):
    from tabsdata_dev.common.systems import cli

    return module.run(
        cli.Context(
            tool=constants.DOM_TOOL,
            verb=verb,
            slug="fs",
            system=system,
            args=argparse.Namespace(**opts),
            name="d1",
            info=descriptor.load(path),
            path=path,
            store_dir=tmp_path,
        )
    )


def _as_staged(values):
    """A trail's values as the ndjson file spells them: a timestamp with a
    space, where the trail has ISO's ``T``."""
    return {
        k: v.replace("T", " ", 1)
        if isinstance(v, str) and len(v) == 19 and v[10] == "T"
        else v
        for k, v in values.items()
    }


def _read(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]


def test_a_file_domain_restages_both_snapshots_and_appends_a_day(
    tmp_path, monkeypatch, ndjson_only
):
    """Two Mix runs: the newest file of each snapshot is the seed's rows with
    every run's trail applied, and usage gets a file of the next day."""
    from tabsdata_dev.common.systems.systems._common.commands import (
        dom_create_data,
        dom_modify_data,
    )

    system, path, root = _fs_domain(tmp_path, monkeypatch)
    load = {"size": 1, "force": False, "dry_run": False, "emit_ops": None}
    assert _run(dom_create_data, system, path, tmp_path, "create-data", **load) == 0
    state = {}
    for name in (ACCOUNTS, OPPS):
        [f] = (root / "ndjson").glob(f"{name}_*.ndjson")
        state[name] = {r["Id"]: r for r in _read(f)}
    trail = tmp_path / "trail.jsonl"
    modify = {
        "entity": "ALL",
        "sets": 3,
        "ops": "Mix",
        "seed": "AUTO",
        "trx_mode": "serial",
        "trx_concurrency": 4,
        "dry_run": False,
        "emit_ops": str(trail),
    }
    for run in (1, 2):
        before = set(root.rglob("*"))
        assert (
            _run(dom_modify_data, system, path, tmp_path, "modify-data", **modify) == 0
        )
        new = {p.relative_to(root).as_posix() for p in set(root.rglob("*")) - before}
        lines = [x for x in _read(trail) if x["seed"] == run]
        for name in (ACCOUNTS, OPPS):
            for x in (x for x in lines if x["entity"] == name):
                if x["op"] == "insert":
                    state[name][x["row"]["Id"]] = _as_staged(x["row"])
                else:
                    state[name][x["key"]["Id"]].update(_as_staged(x["set"]))
            [snap] = [p for p in new if p.startswith(f"ndjson/{name}_")]
            assert {r["Id"]: r for r in _read(root / snap)} == state[name]
        [usage] = [p for p in new if p.startswith(f"ndjson/{USAGE}_")]
        rows = _read(root / usage)
        assert {r["UsageDate"] for r in rows} == {
            (revops.NOW.date() + timedelta(days=run)).isoformat()
        }
    assert [c["seed"] for c in descriptor.load(path).changes] == [1, 2]


def test_a_sql_system_does_not_take_revops():
    """revops is a file model: no SQL system has DDL for it, so none loads it."""
    from tabsdata_dev.common.systems import systems
    from tabsdata_dev.common.systems.systems._common.nature.database.sql import (
        SqlDatabase,
    )

    for slug in systems.all_slugs():
        backend = systems.get(slug)
        if isinstance(backend, SqlDatabase) and backend.supports_models:
            # druid takes any model's create-model; it has no DDL to look for
            assert not any(backend._ddl_dir(MODEL).glob("*.ddl")), slug
