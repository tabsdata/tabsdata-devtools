#
# Copyright 2026 Tabsdata Inc.
#

"""The finance model's changes: enough for a CDC stream to carry a billing
story. Only a customer's current subscription changes -- its status with the
dates that go with it, its seats, or its plan at list price -- so one live
subscription per customer holds; each change leaves the event that records it,
written by the next INSERT of events; payment methods get new cards, renewals
and retirements. Each run continues the state the earlier ones left. No system
is reached."""

import random

import pytest
from tabsdata_dev.common.systems import datagen
from tabsdata_dev.common.systems.datagen import ChangeSpec, OpKind, OpSelector
from tabsdata_dev.common.systems.models.finance import datagenerator as finance

MODEL = "finance"
SUBS, EVENTS = "customer_subscriptions", "customer_subscription_events"
PMS, CUSTOMERS = "payment_methods", "customers"
SIZE = 3
PLANS = {p.plan_id: p for p in finance._build_plans()}


@pytest.fixture(scope="module")
def seed():
    tables = datagen.load_model(MODEL).build_initial(
        random.Random(datagen.INITIAL_SEED), datagen.BASE_SIZE * SIZE
    )
    return {t.name: t for t in tables}


def _runs(seed, count, ops=OpSelector.MIX, sets=6, entities=None):
    """`count` consecutive runs (seeds 1..count), each planned by a model of
    its own from the runs before it, as modify-data does."""
    counts = {name: len(t.rows) for name, t in seed.items()}
    model = datagen.load_model(MODEL)
    rows = {e.table: e.rows_per_set for e in model.entities}
    names = entities or list(rows)
    history, out = [], []
    for s in range(1, count + 1):
        spec = ChangeSpec(names, ops, sets, {n: rows[n] for n in names}, s, s * 1000)
        out.append(
            datagen.plan(
                datagen.load_model(MODEL),
                spec,
                counts,
                size=SIZE,
                history=list(history),
            )
        )
        history.append(ChangeSpec.from_dict(spec.to_dict()))
    return out


def _changes(runs, table, kind=None):
    return [
        c
        for txns in runs
        for t in txns
        for c in t
        if c.table == table and (kind is None or c.kind is kind)
    ]


def test_each_table_takes_its_verbs():
    model = datagen.load_model(MODEL)
    assert {e.table: e.supports for e in model.entities} == {
        CUSTOMERS: (OpKind.INSERT, OpKind.UPDATE),
        PMS: (OpKind.INSERT, OpKind.UPDATE),
        SUBS: (OpKind.UPDATE,),
        EVENTS: (OpKind.INSERT, OpKind.DELETE),
    }
    assert model.replays


def test_only_current_subscriptions_change_and_one_stays_live_per_customer(seed):
    first = {}
    for r in seed[SUBS].rows:
        first.setdefault(r["customer_id"], r)
    current = {r["subscription_id"]: dict(r) for r in first.values()}
    updates = _changes(_runs(seed, 4), SUBS, OpKind.UPDATE)
    assert len({c.where["subscription_id"] for c in updates}) > 20
    for c in updates:
        assert c.where["subscription_id"] in current  # never a past one
        current[c.where["subscription_id"]].update(c.set_values)
    live = [r for r in current.values() if r["status"] in finance.LIVE_STATUSES]
    assert len({r["customer_id"] for r in live}) == len(live)


def test_a_change_keeps_the_subscription_consistent(seed):
    for c in _changes(_runs(seed, 4), SUBS, OpKind.UPDATE):
        v = c.set_values
        if "status" in v:
            assert (v["ended_at"] is not None) == (
                v["status"] in ("CANCELED", "EXPIRED")
            )
            assert (v["canceled_at"] is not None) == (v["status"] == "CANCELED")
            if v["ended_at"] is not None:
                assert v["ended_at"] > finance.NOW.replace(tzinfo=None)
        if "plan_id" in v:
            plan = PLANS[v["plan_id"]]
            assert v["price_id"] == plan.price_id and v["unit_amount"] == plan.amount
            assert v["total_amount"] == round(plan.amount * v["quantity"], 4)
            assert v["quantity"] >= 1


def test_every_subscription_change_is_recorded_by_an_event_in_order(seed):
    runs = _runs(seed, 4)
    updates = _changes(runs, SUBS, OpKind.UPDATE)
    recorded = [
        c.row
        for c in _changes(runs, EVENTS, OpKind.INSERT)
        if c.row["event_type"] != "RENEWED"
    ]
    # Mix puts the inserts before the updates in each cycle, so the last
    # cycle's changes are still waiting; every earlier one is recorded, oldest
    # first, at the time it was made.
    assert recorded
    assert [(r["subscription_id"], r["occurred_at"]) for r in recorded] == [
        (c.where["subscription_id"], c.set_values["updated_at"])
        for c in updates[: len(recorded)]
    ]
    for r, c in zip(recorded, updates):
        if "status" in c.set_values:
            assert r["to_status"] == c.set_values["status"]
            assert r["event_type"] == finance.TRANSITION_EVENTS[r["to_status"]]
        assert r["metadata"] == "{}"


def test_stamps_follow_one_another_across_runs(seed):
    stamps = []
    for txns in _runs(seed, 3, entities=[CUSTOMERS, PMS, SUBS]):
        for t in txns:
            for c in t:
                stamps.append((c.row or c.set_values)["updated_at"])
    assert stamps == sorted(stamps) and len(set(stamps)) == len(stamps)
    assert stamps[0] > finance.CHANGE_EPOCH


def test_every_customer_change_stamps_updated_at(seed):
    """A cursor on updated_at sees every insert and every update."""
    changes = _changes(_runs(seed, 3, entities=[CUSTOMERS]), CUSTOMERS)
    assert {c.kind for c in changes} == {OpKind.INSERT, OpKind.UPDATE}
    for c in changes:
        values = c.row or c.set_values
        assert values["updated_at"] > finance.CHANGE_EPOCH
        if c.kind is OpKind.INSERT:
            assert values["created_at"] == values["updated_at"]


def test_the_seed_is_stamped_before_every_change(seed):
    """The seed carries its own updated_at, not the load's clock: every
    change after it is newer, whenever the domain was loaded."""
    for table in (CUSTOMERS, PMS, SUBS):
        stamps = [r["updated_at"] for r in seed[table].rows]
        assert stamps and all(s is not None for s in stamps), table
        assert max(stamps) < finance.CHANGE_EPOCH, table
        assert all(r["updated_at"] >= r["created_at"] for r in seed[table].rows), table


def test_payment_methods_never_retire_a_default(seed):
    defaults = {r["payment_method_id"] for r in seed[PMS].rows if r["is_default"]}
    pms = _changes(_runs(seed, 4), PMS)
    assert {c.kind for c in pms} == {OpKind.INSERT, OpKind.UPDATE}
    for c in pms:
        if c.kind is OpKind.INSERT:
            assert c.row["is_default"] == 0 and c.row["customer_id"] >= 1
        elif c.set_values.get("is_active") == 0:
            assert c.where["payment_method_id"] not in defaults


def test_the_same_runs_plan_the_same_changes(seed):
    def flat(runs):
        return [
            (c.kind, c.table, c.row, c.where, c.set_values)
            for txns in runs
            for t in txns
            for c in t
        ]

    assert flat(_runs(seed, 3)) == flat(_runs(seed, 3))


def test_the_sql_takes_every_dialects_not_null_columns(seed):
    """snowflake and databricks give the events' metadata no default; the
    INSERT carries it."""
    [ins, *_] = _changes(_runs(seed, 1), EVENTS, OpKind.INSERT)
    sql = datagen.render_sql(ins)
    assert "metadata" in sql and "'{}'" in sql
