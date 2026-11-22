#
# Copyright 2026 Tabsdata Inc.
#

"""``create-data --defects``: data that fails data-quality checks on purpose.

A defect's share of an entity's rows moves with every run that changes it --
the load is run 0 -- some up while others go down; each run breaks or repairs
rows to meet it, only ever breaking rows that pass, and a replay plans the
same. Without the flag a model plans what it always did. The finance model
breaks current subscriptions; revops, accounts. No system is reached."""

import itertools
import random

import pytest
from tabsdata_dev.common.systems import (
    constants,
    datagen,
    descriptor,
    dispatch,
    manifest,
)
from tabsdata_dev.common.systems.datagen import (
    ChangeSpec,
    Defect,
    DefectBook,
    OpKind,
    OpSelector,
)
from tabsdata_dev.common.systems.models.finance import datagenerator as finance
from tabsdata_dev.common.systems.models.revops import datagenerator as revops

SUBS, ACCOUNTS = "customer_subscriptions", "sf_accounts"
RUNS = 8


def test_a_share_stays_within_its_bounds_and_moves():
    d = Defect("x", 0.05, 0.30, period=6, phase=0.25)
    shares = [d.share(r) for r in range(40)]
    assert all(0.05 <= s <= 0.30 for s in shares)
    assert len({round(s, 6) for s in shares}) > 30


def test_the_book_meets_every_share_and_changes_each_count_every_run():
    book = DefectBook(
        [Defect("a", 0.1, 0.4, period=5), Defect("b", 0.05, 0.2, period=7)]
    )
    keys = list(range(200))
    counts = []
    for _ in range(RUNS):
        moves = book.step(
            len(keys), lambda name: [k for k in keys if k not in book.broken[name]]
        )
        for action, name, key in moves:
            if action == "break":
                assert key not in book.broken[name]
                book.broken[name][key] = "before"
            else:
                book.broken[name].pop(key)
        counts.append({name: len(b) for name, b in book.broken.items()})
    for before, after in itertools.pairwise(counts):
        assert all(before[n] != after[n] for n in before)
    # some rise while others fall, at least once
    assert any(
        (b["a"] - a["a"]) * (b["b"] - a["b"]) < 0 for a, b in itertools.pairwise(counts)
    )


def _model(name, defects=True):
    m = datagen.load_model(name)
    m.defects = defects
    return m


def _load(name, size, defects=True):
    m = _model(name, defects)
    return {
        t.name: t
        for t in m.build_initial(
            random.Random(datagen.INITIAL_SEED), datagen.BASE_SIZE * size
        )
    }


def _plans(name, size, entities, ops, sets, *, defects=True, verbs=None):
    """RUNS consecutive runs, each planned by a model of its own from the runs
    before it, as modify-data does."""
    tables = _load(name, size, defects)
    counts = {n: len(t.rows) for n, t in tables.items()}
    history, out = [], []
    for s in range(1, RUNS + 1):
        m = _model(name, defects)
        per = {e.table: e.rows_per_set for e in m.entities}
        spec = ChangeSpec(
            entities, ops, sets, {e: per[e] for e in entities}, s, s * 1000
        )
        out.append(
            datagen.plan(m, spec, counts, size=size, history=list(history), verbs=verbs)
        )
        history.append(ChangeSpec.from_dict(spec.to_dict()))
    return tables, out


def _failing(rows, checks):
    return {c: sum(not f(r) for r in rows.values()) for c, f in checks.items()}


def _replay(tables, runs, table, key, checks):
    """Each check's failing rows after the load and after each run."""
    rows = {r[key]: dict(r) for r in tables[table].rows}
    out = [_failing(rows, checks)]
    for txns in runs:
        for t in txns:
            for c in t:
                if c.table != table:
                    continue
                if c.kind is OpKind.UPDATE:
                    rows[c.where[key]].update(c.set_values)
                elif c.kind is OpKind.INSERT:
                    rows[c.row[key]] = dict(c.row)
        out.append(_failing(rows, checks))
    return out


def _moves_every_run(series):
    return all(a[c] != b[c] for a, b in itertools.pairwise(series) for c in a)


SUB_CHECKS = {
    "status": lambda r: (
        r["status"] in {*finance.LIVE_STATUSES, "CANCELED", "EXPIRED", "INCOMPLETE"}
    ),
    "seats": lambda r: r["quantity"] > 0,
    "payment": lambda r: r["payment_method_id"] is not None,
    "currency": lambda r: r["currency"] in finance.KNOWN_CURRENCIES,
}
SUB_RUN = (["customer_subscriptions", "payment_methods"], OpSelector.UPDATE, 2)


def test_finance_without_defects_plans_what_it_always_did():
    plain_tables, plain = _plans("finance", 3, *SUB_RUN, defects=False)
    model = datagen.load_model("finance")
    assert model.defects is False
    base = {
        t.name: t
        for t in model.build_initial(
            random.Random(datagen.INITIAL_SEED), datagen.BASE_SIZE * 3
        )
    }
    assert [r for r in plain_tables[SUBS].rows] == base[SUBS].rows
    assert (
        _failing({r["subscription_id"]: r for r in base[SUBS].rows}, SUB_CHECKS)[
            "seats"
        ]
        == 0
    )
    assert all(len(txns) == 2 for txns in plain)  # the two sets, nothing more


def test_finance_loads_defects_and_moves_every_checks_failures_every_run():
    tables, runs = _plans("finance", 3, *SUB_RUN)
    series = _replay(tables, runs, SUBS, "subscription_id", SUB_CHECKS)
    assert all(v > 0 for v in series[0].values())
    assert _moves_every_run(series)
    # only current subscriptions break: a past one is as it was loaded
    plain = _load("finance", 3, defects=False)
    current = {r["subscription_id"] for r in finance._current_rows(plain[SUBS].rows)}
    for new, old in zip(tables[SUBS].rows, plain[SUBS].rows):
        if old["subscription_id"] not in current:
            assert new == old


def test_finance_replans_a_run_as_it_was():
    _, once = _plans("finance", 3, *SUB_RUN)
    _, again = _plans("finance", 3, *SUB_RUN)
    as_tuples = lambda runs: [
        [(c.table, c.kind, c.where, c.set_values) for t in txns for c in t]
        for txns in runs
    ]
    assert as_tuples(once) == as_tuples(again)


def test_finance_breaks_nothing_on_a_run_that_leaves_subscriptions_alone():
    _, runs = _plans("finance", 3, ["customers"], OpSelector.UPDATE, 2)
    assert not [c for txns in runs for t in txns for c in t if c.table == SUBS]


def test_finance_repairs_put_back_what_the_row_held():
    _, runs = _plans("finance", 3, *SUB_RUN)
    loaded = {
        r["subscription_id"]: r for r in _load("finance", 3, defects=False)[SUBS].rows
    }
    for txns in runs:
        for c in txns[-1]:
            if c.table == SUBS and c.set_values.get("currency") not in (
                None,
                finance.BROKEN_CURRENCY,
            ):
                assert (
                    c.set_values["currency"]
                    == loaded[c.where["subscription_id"]]["currency"]
                )


ACCOUNT_CHECKS = {
    "industry": lambda r: r["Industry"] is not None,
    "rating": lambda r: r["Rating"] in revops.RATINGS,
    "type": lambda r: r["Type"] in revops.ACCOUNT_TYPES,
    "revenue": lambda r: r["AnnualRevenue"] is not None,
    "employees": lambda r: (
        r["NumberOfEmployees"] is not None and 1 <= r["NumberOfEmployees"] <= 100_000
    ),
    "country": lambda r: r["BillingCountry"] is not None,
}


def _fs_verbs():
    from tabsdata_dev.common.systems.systems.fs.backend import Fs

    return lambda e: datagen.verbs_on(Fs(), e)


ACCOUNT_RUN = ([ACCOUNTS, "sf_opportunities", "product_usage_daily"], OpSelector.MIX, 2)


def test_revops_loads_defects_on_top_of_the_exports_and_moves_them_every_run():
    tables, runs = _plans("revops", 1, *ACCOUNT_RUN, verbs=_fs_verbs())
    series = _replay(tables, runs, ACCOUNTS, "Id", ACCOUNT_CHECKS)
    plain = _load("revops", 1, defects=False)
    natural = _failing({r["Id"]: r for r in plain[ACCOUNTS].rows}, ACCOUNT_CHECKS)
    assert all(series[0][c] > natural[c] for c in natural)
    assert _moves_every_run(series)
    # an account the export left without a value is never counted as repaired
    for s in series:
        assert all(s[c] >= natural[c] for c in natural)


def test_revops_restages_the_accounts_as_broken():
    tables = _load("revops", 1)
    counts = {n: len(t.rows) for n, t in tables.items()}
    m = _model("revops")
    per = {e.table: e.rows_per_set for e in m.entities}
    spec = ChangeSpec(
        [ACCOUNTS], OpSelector.UPDATE, 2, {ACCOUNTS: per[ACCOUNTS]}, 1, 1000
    )
    txns = datagen.plan(m, spec, counts, verbs=_fs_verbs())
    staged = {r["Id"]: r for r in m.restage({ACCOUNTS})[ACCOUNTS][0].rows}
    for c in txns[-1]:
        assert all(staged[c.where["Id"]][k] == v for k, v in c.set_values.items())


def test_a_manifest_entrys_defects_go_to_its_create_data_step():
    entry = {"name": "d1", "sys": "pg", "model": "finance", "size": 1, "defects": True}
    create, _, data = dispatch._entry_steps(constants.DOM_TOOL, entry, force=False)
    assert constants.OPT_DEFECTS in data and constants.OPT_DEFECTS not in create
    assert "--defects" not in " ".join(create)
    *_, plain = dispatch._entry_steps(
        constants.DOM_TOOL, {**entry, "defects": False}, force=False
    )
    assert constants.OPT_DEFECTS not in plain


@pytest.mark.parametrize("defects", [True, False])
def test_a_domains_manifest_entry_keeps_its_defects(defects):
    info = descriptor.DomainInfo(
        system="pg",
        name="d1",
        started="now",
        sys_name="pg",
        external_name="d1",
        model="finance",
        data="1",
        defects=defects,
    )
    assert ("defects" in manifest.domain_entry(info)) is defects
