#
# Copyright 2026 Tabsdata Inc.
#

"""Data generator for the ``revops`` model.

The revenue-operations side of the ``finance`` model, for a file domain: the
Salesforce Accounts finance bills (its ``accounts.csv``, so every account's
``Id`` is a ``customers.salesforce_account_id``), their Opportunity pipeline,
and the product usage of each account with a live subscription. Columns keep
Salesforce's API names, as an export of the org would.

* ``sf_accounts`` -- the 351 accounts, plus an owner and a rating. A snapshot
  (``Entity.snapshot``): its file is the whole state, so a file domain takes
  its UPDATEs. An INSERT is now and then a new prospect, an account finance
  does not bill; most INSERTs add nothing.
* ``sf_opportunities`` -- zero to five per account, closed won or lost, or
  open at a stage. A snapshot too: an UPDATE moves an open one a stage on,
  or loses it; an INSERT opens a new one at Prospecting.
* ``product_usage_daily`` -- one row per day per account whose current
  subscription is live, its seats the subscription's quantity: ``--size``
  thirty-day blocks up to finance's frozen now. Append-only: an INSERT is the
  next day, every account at once.

The changes depend on the earlier ones (the next day, an opportunity's
stage), so the model replays (``Model.replays``): ``prepare`` rebuilds the
state from the seed and every earlier run. A usage row's values are a function
of its account and day alone, so a replay draws them again unchanged.

In a domain loaded with ``create-data --defects`` the accounts also fail
data-quality checks on purpose (``ACCOUNT_DEFECTS``): no industry, revenue or
country, a rating or type off Salesforce's picklists, a headcount out of
range. The load breaks a share of them, and each run that changes
``sf_accounts`` breaks or repairs accounts until each defect holds that run's
share, so every check's pass rate moves from run to run. An account the export
left without a value stays as it is: the defects are on top of it.
"""

from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import ClassVar

from tabsdata_dev.common.systems.datagen import (
    BASE_SIZE,
    INITIAL_SEED,
    Change,
    Defect,
    DefectBook,
    Entity,
    Model,
    OpKind,
    PlanContext,
    Transaction,
    base36,
)
from tabsdata_dev.common.systems.emit import Column, Table
from tabsdata_dev.common.systems.models.finance import datagenerator as finance

ACCOUNTS = "sf_accounts"
OPPORTUNITIES = "sf_opportunities"
USAGE = "product_usage_daily"

# Finance's frozen now, without a zone (the models' times carry none).
NOW = finance.NOW.replace(tzinfo=None)
DAYS_PER_SIZE = 30

OWNERS = [
    "Ava Brooks",
    "Diego Ramos",
    "Hana Sato",
    "Liam Carter",
    "Maya Patel",
    "Noah Fischer",
    "Sofia Rossi",
    "Theo Laurent",
]
RATINGS = ["Hot", "Warm", "Cold"]
CUSTOMER_TYPES = ["Customer - Direct", "Customer - Channel", "Partner"]
INDUSTRIES = [
    "Technology",
    "Healthcare",
    "Finance",
    "Manufacturing",
    "Retail",
    "Education",
    "Consulting",
]
# With --defects: the column each defect breaks, each at its own pace.
ACCOUNT_DEFECTS = [
    Defect("no_industry", 0.02, 0.12, period=7, phase=0.0),
    Defect("unknown_rating", 0.03, 0.15, period=5, phase=0.3),
    Defect("unknown_type", 0.01, 0.08, period=9, phase=0.55),
    Defect("no_revenue", 0.02, 0.14, period=6, phase=0.75),
    Defect("headcount_out_of_range", 0.01, 0.10, period=8, phase=0.15),
    Defect("no_country", 0.02, 0.09, period=4, phase=0.45),
]
DEFECT_COLUMN = {
    "no_industry": "Industry",
    "unknown_rating": "Rating",
    "unknown_type": "Type",
    "no_revenue": "AnnualRevenue",
    "headcount_out_of_range": "NumberOfEmployees",
    "no_country": "BillingCountry",
}
ACCOUNT_TYPES = (*CUSTOMER_TYPES, "Prospect")


def _broken_value(defect: str, rng: random.Random):
    """What a defect leaves in its column: nothing, or a value off the
    picklist or the range."""
    return {
        "unknown_rating": "Lukewarm",
        "unknown_type": "Reseller",
        "headcount_out_of_range": rng.choice([0, 250_000]),
    }.get(defect)


def _passes(defect: str, value) -> bool:
    """Whether an account's value passes the check a defect breaks."""
    if defect == "unknown_rating":
        return value in RATINGS
    if defect == "unknown_type":
        return value in ACCOUNT_TYPES
    if defect == "headcount_out_of_range":
        return value is not None and 1 <= value <= 100_000
    return value is not None


# (stage, probability) in the order an opportunity moves through them.
OPEN_STAGES = [
    ("Prospecting", 10),
    ("Qualification", 25),
    ("Proposal", 50),
    ("Negotiation", 75),
]
WON, LOST = "Closed Won", "Closed Lost"
LIVE = ("ACTIVE", "TRIALING", "PAST_DUE", "PAUSED")
PLAN_PRICE = {code: price for code, _, _, _, _, _, price in finance.PLANS}
PLAN_YEARLY = {
    code: price if interval == "YEAR" else price * 12
    for code, _, _, interval, _, _, price in finance.PLANS
}

ACCOUNT_COLUMNS = [
    Column("Id", "varchar(18)", nullable=False),
    Column("Name", "varchar(255)", nullable=False),
    Column("Industry", "varchar(40)"),
    Column("Type", "varchar(40)"),
    Column("AnnualRevenue", "decimal(18,2)"),
    Column("NumberOfEmployees", "int"),
    Column("BillingCity", "varchar(40)"),
    Column("BillingState", "varchar(80)"),
    Column("BillingCountry", "varchar(80)"),
    Column("OwnerName", "varchar(80)", nullable=False),
    Column("Rating", "varchar(10)", nullable=False),
    Column("CreatedDate", "timestamp", nullable=False),
    Column("LastModifiedDate", "timestamp", nullable=False),
]
OPPORTUNITY_COLUMNS = [
    Column("Id", "varchar(18)", nullable=False),
    Column("AccountId", "varchar(18)", nullable=False),
    Column("Name", "varchar(120)", nullable=False),
    Column("Type", "varchar(40)", nullable=False),
    Column("StageName", "varchar(40)", nullable=False),
    Column("Probability", "int", nullable=False),
    Column("PlanCode", "varchar(64)", nullable=False),
    Column("Quantity", "int", nullable=False),
    Column("Amount", "decimal(18,2)", nullable=False),
    Column("CloseDate", "date", nullable=False),
    Column("IsClosed", "boolean", nullable=False),
    Column("IsWon", "boolean", nullable=False),
    Column("OwnerName", "varchar(80)", nullable=False),
    Column("CreatedDate", "timestamp", nullable=False),
    Column("LastModifiedDate", "timestamp", nullable=False),
]
USAGE_COLUMNS = [
    Column("AccountId", "varchar(18)", nullable=False),
    Column("UsageDate", "date", nullable=False),
    Column("PlanCode", "varchar(64)", nullable=False),
    Column("LicensedSeats", "int", nullable=False),
    Column("ActiveUsers", "int", nullable=False),
    Column("ApiCalls", "bigint", nullable=False),
    Column("StorageGb", "decimal(12,2)", nullable=False),
]

# Salesforce Ids are 18 characters: a 3-character key prefix (001 Account,
# 006 Opportunity), then ours -- "XP" and a base-36 ordinal -- so a made-up
# Id never collides with one from the org the accounts came from.
_ID_WIDTH = 13


def _sf_id(prefix: str, n: int) -> str:
    return f"{prefix}XP{base36(n, _ID_WIDTH)}"


def _rng(*parts: object) -> random.Random:
    key = ":".join(str(p) for p in (finance.SEED, *parts)).encode()
    return random.Random(int.from_bytes(hashlib.sha256(key).digest()[:8], "big"))


def _money(v: float) -> Decimal:
    return Decimal(f"{v:.2f}")


def _account_row(a: dict) -> dict:
    rng = _rng(a["Id"], "revops-account")
    created = (
        datetime.strptime(a["CreatedDate"], "%Y-%m-%dT%H:%M:%S.%f%z")
        .astimezone(UTC)
        .replace(tzinfo=None)
    )
    revenue = float(a["AnnualRevenue"]) if a.get("AnnualRevenue") else None
    employees = (
        int(float(a["NumberOfEmployees"])) if a.get("NumberOfEmployees") else None
    )
    return {
        "Id": a["Id"],
        "Name": a["Name"],
        "Industry": a.get("Industry") or None,
        "Type": a.get("Type") or None,
        "AnnualRevenue": _money(revenue) if revenue is not None else None,
        "NumberOfEmployees": employees,
        "BillingCity": a.get("BillingCity") or None,
        "BillingState": a.get("BillingState") or None,
        "BillingCountry": a.get("BillingCountry") or None,
        "OwnerName": rng.choice(OWNERS),
        "Rating": rng.choice(RATINGS),
        "CreatedDate": created,
        "LastModifiedDate": max(created, NOW - timedelta(days=rng.randint(1, 90))),
    }


def _opportunity(
    rng: random.Random,
    opp_id: str,
    account: dict,
    current: dict | None,
    stage: str,
    created: datetime,
    close: date,
) -> dict:
    if current and current["status"] in LIVE:
        kind = rng.choice(["Upsell", "Upsell", "Renewal"])
        plan = current["plan_code"]
    else:
        kind = "New Business"
        plan = rng.choice(list(PLAN_PRICE))
    quantity = rng.choice([1, 2, 5, 10, 25, 50])
    probability = dict(OPEN_STAGES).get(stage, 100 if stage == WON else 0)
    return {
        "Id": opp_id,
        "AccountId": account["Id"],
        "Name": f"{account['Name']} - {kind} - {plan}"[:120],
        "Type": kind,
        "StageName": stage,
        "Probability": probability,
        "PlanCode": plan,
        "Quantity": quantity,
        "Amount": _money(PLAN_YEARLY[plan] * quantity),
        "CloseDate": close,
        "IsClosed": stage in (WON, LOST),
        "IsWon": stage == WON,
        "OwnerName": account["OwnerName"],
        "CreatedDate": created,
        "LastModifiedDate": created,
    }


def _seed_opportunities(accounts: list[dict], current: dict[str, dict]) -> list[dict]:
    rows: list[dict] = []
    for a in accounts:
        rng = _rng(a["Id"], "revops-opps")
        for _ in range(rng.choices([0, 1, 2, 3, 4, 5], [10, 25, 25, 20, 12, 8])[0]):
            roll = rng.random()
            if roll < 0.35:
                stage = WON
            elif roll < 0.55:
                stage = LOST
            else:
                stage = rng.choice(OPEN_STAGES)[0]
            created = NOW - timedelta(
                days=rng.randint(20, 400), hours=rng.randint(0, 23)
            )
            if stage in (WON, LOST):
                close = (created + timedelta(days=rng.randint(10, 90))).date()
                close = min(close, NOW.date())
            else:
                close = (NOW + timedelta(days=rng.randint(7, 120))).date()
            opp_id = _sf_id("006", len(rows) + 1)
            rows.append(
                _opportunity(
                    rng, opp_id, a, current.get(a["Id"]), stage, created, close
                )
            )
    return rows


def _usage_row(account_id: str, plan: str, seats: int, day: date) -> dict:
    """An account's usage on `day`: a function of the two alone, so a replay
    draws the same row. Each account has a utilisation of its own -- some use
    more seats than they pay for -- and weekends are quieter."""
    base = _rng(account_id, "revops-usage")
    utilisation = base.uniform(0.3, 1.4)
    calls_per_user = base.randint(50, 400)
    rng = _rng(account_id, "revops-usage", day.isoformat())
    weekend = 0.35 if day.weekday() >= 5 else 1.0
    active = max(0, round(seats * utilisation * weekend * rng.uniform(0.85, 1.15)))
    return {
        "AccountId": account_id,
        "UsageDate": day,
        "PlanCode": plan,
        "LicensedSeats": seats,
        "ActiveUsers": active,
        "ApiCalls": active * calls_per_user + rng.randint(0, 100),
        "StorageGb": _money(seats * base.uniform(0.5, 4.0) + rng.uniform(0, 1)),
    }


def _usage_day(licensed: dict[str, tuple[str, int]], day: date) -> list[dict]:
    return [
        _usage_row(aid, plan, seats, day) for aid, (plan, seats) in licensed.items()
    ]


@dataclass
class _State:
    """What the changes continue: both snapshots, the last usage day and the
    clock every changed row is stamped with."""

    accounts: dict[str, dict]
    opportunities: dict[str, dict]
    current: dict[str, dict]
    licensed: dict[str, tuple[str, int]]
    last_day: date
    clock: datetime = NOW
    new_accounts: int = 0
    new_opportunities: int = 0

    def tick(self) -> datetime:
        self.clock += timedelta(seconds=1)
        return self.clock


class _RevopsEntity(Entity):
    rows_per_set = 1

    def __init__(self, model: _Revops) -> None:
        self._model = model

    @property
    def st(self) -> _State:
        return self._model.state


class _Accounts(_RevopsEntity):
    """An UPDATE changes an account's rating, owner, type or headcount; an
    INSERT is a new prospect one time in four, else nothing."""

    table = ACCOUNTS
    columns: ClassVar[list[Column]] = ACCOUNT_COLUMNS
    supports = (OpKind.INSERT, OpKind.UPDATE)
    snapshot = True
    rows_per_set = 5

    def new_rows(self, rng, i):
        st = self.st
        if rng.random() >= 0.25:
            return []
        st.new_accounts += 1
        n = st.new_accounts
        now = st.tick()
        row = {
            "Id": _sf_id("001", n),
            "Name": f"Prospect {n:04d} {rng.choice(['Labs', 'Group', 'Systems', 'Corp'])}",
            "Industry": rng.choice(INDUSTRIES),
            "Type": "Prospect",
            "AnnualRevenue": _money(rng.randint(1, 500) * 1_000_000),
            "NumberOfEmployees": rng.randint(10, 5000),
            "BillingCity": None,
            "BillingState": None,
            "BillingCountry": "United States",
            "OwnerName": rng.choice(OWNERS),
            "Rating": rng.choice(RATINGS),
            "CreatedDate": now,
            "LastModifiedDate": now,
        }
        st.accounts[row["Id"]] = row
        return [dict(row)]

    def pick(self, kind, rng, i, existing):
        st = self.st
        ids = list(st.accounts)
        key = ids[i % len(ids)]
        row = st.accounts[key]
        what = rng.choice(["Rating", "OwnerName", "Type", "NumberOfEmployees"])
        if what == "Rating":
            value = rng.choice([r for r in RATINGS if r != row["Rating"]])
        elif what == "OwnerName":
            value = rng.choice([o for o in OWNERS if o != row["OwnerName"]])
        elif what == "Type":
            others = [t for t in CUSTOMER_TYPES if t != row["Type"]]
            value = (
                "Customer - Direct" if row["Type"] == "Prospect" else rng.choice(others)
            )
        else:
            base = row["NumberOfEmployees"] or 10
            value = max(1, round(base * rng.uniform(0.9, 1.15)))
        set_values = {what: value, "LastModifiedDate": st.tick()}
        row.update(set_values)
        self._model.overwrote(key, what)
        return {"Id": key}, set_values


class _Opportunities(_RevopsEntity):
    """An UPDATE moves an open opportunity a stage on (closing it won from
    Negotiation), or loses it one time in five; an INSERT opens a new one."""

    table = OPPORTUNITIES
    columns: ClassVar[list[Column]] = OPPORTUNITY_COLUMNS
    supports = (OpKind.INSERT, OpKind.UPDATE)
    snapshot = True
    rows_per_set = 8

    def new_rows(self, rng, i):
        st = self.st
        account = st.accounts[rng.choice(list(st.accounts))]
        st.new_opportunities += 1
        now = st.tick()
        close = (now + timedelta(days=rng.randint(14, 120))).date()
        opp_id = _sf_id("006", 1_000_000 + st.new_opportunities)
        row = _opportunity(
            rng,
            opp_id,
            account,
            st.current.get(account["Id"]),
            "Prospecting",
            now,
            close,
        )
        st.opportunities[opp_id] = row
        return [dict(row)]

    def pick(self, kind, rng, i, existing):
        st = self.st
        open_ids = [k for k, r in st.opportunities.items() if not r["IsClosed"]]
        if not open_ids:
            return None
        key = open_ids[i % len(open_ids)]
        row = st.opportunities[key]
        stages = [s for s, _ in OPEN_STAGES]
        now = st.tick()
        if rng.random() < 0.2:
            stage = LOST
        elif row["StageName"] == stages[-1]:
            stage = WON
        else:
            stage = stages[stages.index(row["StageName"]) + 1]
        closed = stage in (WON, LOST)
        set_values = {
            "StageName": stage,
            "Probability": dict(OPEN_STAGES).get(stage, 100 if stage == WON else 0),
            "IsClosed": closed,
            "IsWon": stage == WON,
            "LastModifiedDate": now,
        }
        if closed:
            set_values["CloseDate"] = now.date()
        row.update(set_values)
        return {"Id": key}, set_values


class _Usage(_RevopsEntity):
    """An INSERT is the next day: a row for every account with a live
    subscription."""

    table = USAGE
    columns: ClassVar[list[Column]] = USAGE_COLUMNS
    supports = (OpKind.INSERT,)

    def new_rows(self, rng, i):
        st = self.st
        st.last_day += timedelta(days=1)
        return _usage_day(st.licensed, st.last_day)


class _Revops(Model):
    replays = True

    def __init__(self) -> None:
        self.entities = [_Accounts(self), _Opportunities(self), _Usage(self)]
        self._state: _State | None = None
        self._book: DefectBook | None = None

    def overwrote(self, account_id: str, column: str) -> None:
        """An ordinary change wrote `column` of an account, over whatever a
        defect left in it."""
        if self._book is not None:
            self._book.forget(
                account_id, *(d for d, c in DEFECT_COLUMN.items() if c == column)
            )

    def _break_and_repair(self, accounts: dict[str, dict]) -> list[str]:
        """This run's defects, applied to `accounts` in place: the Ids of
        those changed."""
        book = self._book
        assert book is not None
        keys = list(accounts)

        def passing(defect: str) -> list[str]:
            column = DEFECT_COLUMN[defect]
            return [
                k
                for k in keys
                if k not in book.broken[defect] and _passes(defect, accounts[k][column])
            ]

        run = book.run
        changed: list[str] = []
        for action, defect, key in book.step(len(keys), passing):
            column = DEFECT_COLUMN[defect]
            row = accounts[key]
            if action == "break":
                book.broken[defect][key] = row[column]
                row[column] = _broken_value(defect, _rng(key, defect, run))
            else:
                row[column] = book.broken[defect].pop(key)
            if key not in changed:
                changed.append(key)
        return changed

    def defect_changes(self, tables: set[str]) -> Transaction:
        if ACCOUNTS not in tables or self._book is None:
            return []
        st = self.state
        out: Transaction = []
        for key in self._break_and_repair(st.accounts):
            row = st.accounts[key]
            row["LastModifiedDate"] = st.tick()
            values = {c: row[c] for c in DEFECT_COLUMN.values()}
            values["LastModifiedDate"] = row["LastModifiedDate"]
            out.append(
                Change(
                    OpKind.UPDATE,
                    ACCOUNTS,
                    ACCOUNT_COLUMNS,
                    set_values=values,
                    where={"Id": key},
                )
            )
        return out

    @property
    def state(self) -> _State:
        if self._state is None:
            raise RuntimeError("revops: a change planned before prepare()")
        return self._state

    def prepare(self, ctx: PlanContext) -> None:
        """The seed's state, then every earlier run planned again on it."""
        n = BASE_SIZE * ctx.size
        tables = {t.name: t for t in self.build_initial(random.Random(INITIAL_SEED), n)}
        accounts = finance.load_accounts()
        current = finance.current_subscriptions(accounts)
        self._state = _State(
            accounts={r["Id"]: dict(r) for r in tables[ACCOUNTS].rows},
            opportunities={r["Id"]: dict(r) for r in tables[OPPORTUNITIES].rows},
            current=current,
            licensed=_licensed(current),
            last_day=max(r["UsageDate"] for r in tables[USAGE].rows),
            # Some accounts were created after finance's frozen now: a change
            # is stamped after everything the seed holds.
            clock=max(
                r[col]
                for name in (ACCOUNTS, OPPORTUNITIES)
                for r in tables[name].rows
                for col in ("CreatedDate", "LastModifiedDate")
            ),
        )
        for spec in ctx.history:
            ctx.replan(self, spec)

    def restage(self, tables: set[str]) -> dict[str, list[Table]]:
        st = self.state
        out: dict[str, list[Table]] = {}
        if ACCOUNTS in tables:
            rows = [dict(r) for r in st.accounts.values()]
            out[ACCOUNTS] = [Table(ACCOUNTS, ACCOUNT_COLUMNS, rows)]
        if OPPORTUNITIES in tables:
            rows = [dict(r) for r in st.opportunities.values()]
            out[OPPORTUNITIES] = [Table(OPPORTUNITIES, OPPORTUNITY_COLUMNS, rows)]
        return out

    def build_initial(self, rng: random.Random, n: int) -> list[Table]:
        accounts = finance.load_accounts()
        current = finance.current_subscriptions(accounts)
        account_rows = [_account_row(a) for a in accounts]
        if self.defects:
            # Run 0, on the accounts as loaded; prepare builds its state from
            # these rows, broken as loaded.
            self._book = DefectBook(ACCOUNT_DEFECTS)
            self._break_and_repair({r["Id"]: r for r in account_rows})
        days = DAYS_PER_SIZE * max(1, n // BASE_SIZE)
        licensed = _licensed(current)
        usage = [
            row
            for d in range(days - 1, -1, -1)
            for row in _usage_day(licensed, NOW.date() - timedelta(days=d))
        ]
        return [
            Table(ACCOUNTS, ACCOUNT_COLUMNS, account_rows),
            Table(
                OPPORTUNITIES,
                OPPORTUNITY_COLUMNS,
                _seed_opportunities(account_rows, current),
            ),
            Table(USAGE, USAGE_COLUMNS, usage),
        ]


def _licensed(current: dict[str, dict]) -> dict[str, tuple[str, int]]:
    """The accounts that use the product -- a live current subscription --
    with its plan and seats."""
    return {
        aid: (sub["plan_code"], sub["quantity"])
        for aid, sub in current.items()
        if sub["status"] in LIVE
    }


def datagenerator() -> Model:
    return _Revops()
