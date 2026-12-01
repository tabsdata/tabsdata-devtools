#
# Copyright 2026 Tabsdata Inc.
#

"""Data generator for the ``finance`` model.

Subscription-billing data keyed to Salesforce Accounts — the finance half of a
Salesforce/Finance pair. It ships a snapshot of SF Accounts in ``accounts.csv``
and emits one ``customer`` per account deterministically (a per-account RNG
seeded by the SF Id), so the dataset is reproducible across runs.

The account-keyed entities (``customers``, ``payment_methods``) and the plan
catalogue are fixed by that snapshot — growing them would mint customers with no
Salesforce Account to join. The size multiplier scales the fact tables instead:
each customer gets ``--size`` subscriptions (its one current subscription, as at
size 1, plus past ones) and the matching event history.

Four entities take deltas, enough for a CDC stream to carry a billing story:
``customers`` (insert / update; inserts omit the auto id and give every NOT
NULL column a value), ``payment_methods`` (a new card; a card renewed or a
method retired), ``customer_subscriptions`` (update only: a customer's current
subscription changes status, seats or plan) and the leaf
``customer_subscription_events`` (insert: the event each subscription change
left, else a renewal; delete). The model replays its earlier runs
(``Model.replays``), so a change continues the plan, seats and status the
earlier ones left, and stamps itself after them.

In a domain loaded with ``create-data --defects`` the current subscriptions
also fail data-quality checks on purpose (``SUBSCRIPTION_DEFECTS``): an unknown
currency, no payment method, no seats, an unknown status. The load breaks a
share of them, and each run that changes ``customer_subscriptions`` breaks or
repairs rows until each defect holds that run's share, so every check's pass
rate moves from run to run -- some up while others go down.
"""

from __future__ import annotations

import csv
import hashlib
import random
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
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
)
from tabsdata_dev.common.systems.emit import Column, Table

_ACCOUNTS_CSV = Path(__file__).parent / "accounts.csv"

# Frozen "now" so repeat runs produce identical timestamps.
NOW = datetime(2026, 4, 19, 12, 0, 0, tzinfo=UTC)

# Base seed folded into every per-account RNG.
SEED = 42

COUNTRY_TO_ISO2 = {
    "United States": "US",
    "USA": "US",
    "Canada": "CA",
    "United Kingdom": "GB",
    "Germany": "DE",
    "France": "FR",
    "Spain": "ES",
    "Australia": "AU",
}

# (plan_code, name, description, interval, interval_count, trial_days, price_usd)
PLANS = [
    (
        "STARTER_M",
        "Starter (Monthly)",
        "Entry tier for small teams.",
        "MONTH",
        1,
        14,
        29.00,
    ),
    (
        "PRO_M",
        "Pro (Monthly)",
        "Growing teams, standard support.",
        "MONTH",
        1,
        0,
        99.00,
    ),
    (
        "BUSINESS_M",
        "Business (Monthly)",
        "Mid-market, priority support.",
        "MONTH",
        1,
        0,
        499.00,
    ),
    (
        "ENTERPRISE_Y",
        "Enterprise (Annual)",
        "Enterprise, SLA, custom terms.",
        "YEAR",
        1,
        0,
        12000.00,
    ),
    (
        "SCALE_Y",
        "Scale (Annual)",
        "Annual plan with volume discount.",
        "YEAR",
        1,
        0,
        4800.00,
    ),
]

STATUS_WEIGHTS = [
    ("ACTIVE", 0.68),
    ("TRIALING", 0.08),
    ("PAST_DUE", 0.05),
    ("PAUSED", 0.03),
    ("CANCELED", 0.10),
    ("EXPIRED", 0.04),
    ("INCOMPLETE", 0.02),
]
# Statuses for the past subscriptions a size multiplier adds. Both sit outside
# the live set the DDL's one-live-per-(customer, plan) unique index covers, so a
# customer can hold any number of them next to its one current subscription.
PAST_STATUS_WEIGHTS = [
    ("CANCELED", 0.70),
    ("EXPIRED", 0.30),
]
PAYMENT_METHOD_WEIGHTS = [
    ("CARD", 0.75),
    ("ACH", 0.15),
    ("WIRE", 0.07),
    ("SEPA", 0.03),
]
CARD_BRANDS = ["VISA", "MASTERCARD", "AMEX", "DISCOVER"]


def _rng(sf_id: str, salt: str) -> random.Random:
    key = f"{SEED}:{sf_id}:{salt}".encode()
    digest = hashlib.sha256(key).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def _pick(rng: random.Random, choices: list[tuple[str, float]]) -> str:
    r = rng.random()
    acc = 0.0
    for name, w in choices:
        acc += w
        if r <= acc:
            return name
    return choices[-1][0]


def _slug_email(name: str, rng: random.Random) -> str:
    base = "".join(c.lower() if c.isalnum() else "" for c in name)[:24] or "customer"
    domains = ["example.com", "acme-mail.test", "corp.invalid", "billing.test"]
    return f"billing+{base}@{rng.choice(domains)}"


def _plan_index(
    revenue: float | None, employees: int | None, rng: random.Random
) -> int:
    score = 0
    if revenue:
        if revenue >= 250_000_000:
            score += 3
        elif revenue >= 100_000_000:
            score += 2
        elif revenue >= 25_000_000:
            score += 1
    if employees:
        if employees >= 2500:
            score += 3
        elif employees >= 1000:
            score += 2
        elif employees >= 250:
            score += 1
    score += rng.randint(-1, 1)
    if score >= 5:
        return 3  # ENTERPRISE_Y
    if score >= 3:
        return 4  # SCALE_Y
    if score >= 2:
        return 2  # BUSINESS_M
    if score >= 1:
        return 1  # PRO_M
    return 0  # STARTER_M


def _parse_sf_dt(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%f%z").astimezone(UTC)


def _to_naive_utc(dt: datetime) -> datetime:
    return dt.astimezone(UTC).replace(tzinfo=None)


@dataclass
class _Plan:
    plan_id: int
    price_id: int
    plan_code: str
    name: str
    description: str
    interval: str
    interval_count: int
    trial_days: int
    currency: str
    amount: float


def _build_plans() -> list[_Plan]:
    return [
        _Plan(
            plan_id=i,
            price_id=i,
            plan_code=code,
            name=name,
            description=desc,
            interval=interval,
            interval_count=count,
            trial_days=trial,
            currency="USD",
            amount=amount,
        )
        for i, (code, name, desc, interval, count, trial, amount) in enumerate(
            PLANS, start=1
        )
    ]


def _compute_period(
    started: datetime, plan: _Plan
) -> tuple[datetime, datetime, datetime]:
    if plan.interval == "YEAR":
        delta = timedelta(days=365 * plan.interval_count)
    elif plan.interval == "MONTH":
        delta = timedelta(days=30 * plan.interval_count)
    elif plan.interval == "WEEK":
        delta = timedelta(days=7 * plan.interval_count)
    else:
        delta = timedelta(days=plan.interval_count)
    period_start = started
    while period_start + delta < NOW:
        period_start += delta
    period_end = period_start + delta
    return period_start, period_end, period_end


PLAN_COLUMNS = [
    Column("plan_id", "bigint", auto=True),
    Column("plan_code", "varchar(64)"),
    Column("name", "varchar(255)"),
    Column("description", "text"),
    Column("billing_interval", "varchar(16)"),
    Column("billing_interval_count", "smallint"),
    Column("trial_period_days", "smallint"),
    Column("is_active", "boolean"),
]
PRICE_COLUMNS = [
    Column("price_id", "bigint", auto=True),
    Column("plan_id", "bigint"),
    Column("currency", "char(3)"),
    Column("amount", "decimal(19,4)"),
    Column("effective_from", "datetime"),
    Column("effective_to", "datetime", nullable=True),
    Column("is_active", "boolean"),
]
CUSTOMER_COLUMNS = [
    Column("customer_id", "bigint", auto=True),
    Column("salesforce_account_id", "varchar(18)"),
    Column("name", "varchar(255)"),
    Column("email", "varchar(320)"),
    Column("phone", "varchar(64)", nullable=True),
    Column("country", "char(2)"),
    Column("default_currency", "char(3)"),
    Column("is_active", "boolean"),
    Column("created_at", "datetime"),
    Column("updated_at", "datetime"),
]
PAYMENT_METHOD_COLUMNS = [
    Column("payment_method_id", "bigint", auto=True),
    Column("customer_id", "bigint"),
    Column("method_type", "varchar(32)"),
    Column("brand", "varchar(32)", nullable=True),
    Column("last_four", "char(4)", nullable=True),
    Column("exp_month", "smallint", nullable=True),
    Column("exp_year", "smallint", nullable=True),
    Column("billing_country", "char(2)"),
    Column("is_default", "boolean"),
    Column("is_active", "boolean"),
    Column("created_at", "datetime"),
    Column("updated_at", "datetime"),
]
SUBSCRIPTION_COLUMNS = [
    Column("subscription_id", "bigint", auto=True),
    Column("customer_id", "bigint"),
    Column("plan_id", "bigint"),
    Column("price_id", "bigint"),
    Column("currency", "char(3)"),
    Column("unit_amount", "decimal(19,4)"),
    Column("quantity", "int"),
    Column("discount_amount", "decimal(19,4)"),
    Column("tax_amount", "decimal(19,4)"),
    Column("total_amount", "decimal(19,4)"),
    Column("status", "varchar(32)"),
    Column("started_at", "datetime"),
    Column("trial_start", "datetime", nullable=True),
    Column("trial_end", "datetime", nullable=True),
    Column("current_period_start", "datetime"),
    Column("current_period_end", "datetime"),
    Column("next_billing_at", "datetime", nullable=True),
    Column("cancel_at", "datetime", nullable=True),
    Column("canceled_at", "datetime", nullable=True),
    Column("ended_at", "datetime", nullable=True),
    Column("cancel_at_period_end", "boolean"),
    Column("payment_method_id", "bigint", nullable=True),
    Column("created_at", "datetime"),
    Column("updated_at", "datetime"),
]
EVENT_COLUMNS = [
    Column("event_id", "bigint", auto=True),
    Column("subscription_id", "bigint"),
    Column("event_type", "varchar(64)"),
    Column("from_status", "varchar(32)", nullable=True),
    Column("to_status", "varchar(32)", nullable=True),
    Column("occurred_at", "datetime"),
    Column("actor", "varchar(128)"),
]


def _build_tables(accounts: list[dict], subs_per_customer: int) -> list[Table]:
    plans = _build_plans()

    plan_rows = [
        {
            "plan_id": p.plan_id,
            "plan_code": p.plan_code,
            "name": p.name,
            "description": p.description,
            "billing_interval": p.interval,
            "billing_interval_count": p.interval_count,
            "trial_period_days": p.trial_days,
            "is_active": True,
        }
        for p in plans
    ]
    effective_from = _to_naive_utc(NOW - timedelta(days=365))
    price_rows = [
        {
            "price_id": p.price_id,
            "plan_id": p.plan_id,
            "currency": p.currency,
            "amount": p.amount,
            "effective_from": effective_from,
            "effective_to": None,
            "is_active": True,
        }
        for p in plans
    ]
    customer_rows: list[dict] = []
    customer_ids: list[int] = []
    for idx, a in enumerate(accounts, start=1):
        rng = _rng(a["Id"], "customer")
        country = COUNTRY_TO_ISO2.get(a.get("BillingCountry", "").strip(), "US")
        customer_rows.append(
            {
                "customer_id": idx,
                "salesforce_account_id": a["Id"],
                "name": a["Name"],
                "email": _slug_email(a["Name"], rng),
                "phone": a.get("Phone") or None,
                "country": country,
                "default_currency": "USD",
                "is_active": rng.random() > 0.05,
                "created_at": _to_naive_utc(_parse_sf_dt(a["CreatedDate"])),
                "updated_at": _to_naive_utc(_parse_sf_dt(a["CreatedDate"])),
            }
        )
        customer_ids.append(idx)

    pm_rows: list[dict] = []
    default_pm: dict[int, int] = {}
    pm_id = 0
    for a, cid in zip(accounts, customer_ids):
        rng = _rng(a["Id"], "pm")
        country = COUNTRY_TO_ISO2.get(a.get("BillingCountry", "").strip(), "US")
        count = rng.choices([1, 2, 3], weights=[0.55, 0.35, 0.10])[0]
        for i in range(count):
            pm_id += 1
            method = _pick(rng, PAYMENT_METHOD_WEIGHTS)
            brand = rng.choice(CARD_BRANDS) if method == "CARD" else None
            last_four = f"{rng.randint(0, 9999):04d}" if method == "CARD" else None
            exp_m = rng.randint(1, 12) if method == "CARD" else None
            exp_y = rng.randint(2026, 2031) if method == "CARD" else None
            created = _to_naive_utc(NOW - timedelta(days=rng.randint(30, 700)))
            pm_rows.append(
                {
                    "payment_method_id": pm_id,
                    "customer_id": cid,
                    "method_type": method,
                    "brand": brand,
                    "last_four": last_four,
                    "exp_month": exp_m,
                    "exp_year": exp_y,
                    "billing_country": country,
                    "is_default": (i == 0),
                    "is_active": True,
                    "created_at": created,
                    "updated_at": created,
                }
            )
            if i == 0:
                default_pm[cid] = pm_id

    sub_rows: list[dict] = []
    event_rows: list[dict] = []
    sub_id = 0
    for a, cid in zip(accounts, customer_ids):
        rng = _rng(a["Id"], "sub")
        revenue = float(a["AnnualRevenue"]) if a.get("AnnualRevenue") else None
        employees = (
            int(float(a["NumberOfEmployees"])) if a.get("NumberOfEmployees") else None
        )
        for k in range(subs_per_customer):
            sub_id += 1
            plan = plans[_plan_index(revenue, employees, rng)]

            account_created = _parse_sf_dt(a["CreatedDate"])
            max_start = NOW - timedelta(days=1)
            if account_created >= max_start:
                started = account_created
            else:
                span_days = max(1, (max_start - account_created).days)
                started = account_created + timedelta(days=rng.randint(0, span_days))

            # The first subscription is the customer's live one; the extras a
            # size multiplier adds are past subscriptions, whose terminal status
            # keeps the one-live-per-(customer, plan) unique index satisfied.
            status = _pick(rng, STATUS_WEIGHTS if k == 0 else PAST_STATUS_WEIGHTS)

            trial_start = None
            trial_end = None
            if plan.trial_days > 0 and rng.random() < 0.30:
                trial_start = started
                trial_end = started + timedelta(days=plan.trial_days)

            quantity = rng.choices(
                [1, 1, 1, 2, 5, 10, 25],
                weights=[0.55, 0.15, 0.10, 0.08, 0.06, 0.04, 0.02],
            )[0]
            unit_amount = plan.amount
            discount_rate = rng.choice([0, 0, 0, 0.05, 0.10, 0.15])
            discount_amount = round(unit_amount * quantity * discount_rate, 4)
            taxable = unit_amount * quantity - discount_amount
            tax_rate = rng.choice([0, 0.05, 0.0725, 0.08])
            tax_amount = round(taxable * tax_rate, 4)
            total_amount = round(taxable + tax_amount, 4)

            period_start, period_end, _next = _compute_period(started, plan)
            next_billing: datetime | None = _next

            cancel_at = None
            canceled_at = None
            ended_at = None
            cancel_at_period_end = False
            if status == "CANCELED":
                canceled_at = period_start + timedelta(days=rng.randint(0, 20))
                ended_at = canceled_at
                next_billing = None
            elif status == "EXPIRED":
                ended_at = period_end - timedelta(days=1)
                next_billing = None
            elif status in ("PAUSED", "INCOMPLETE"):
                next_billing = None
            elif status == "TRIALING" and trial_end:
                next_billing = trial_end
            elif status == "ACTIVE" and rng.random() < 0.15:
                cancel_at_period_end = True
                cancel_at = period_end

            if status == "TRIALING" and not trial_end:
                trial_start = started
                trial_end = started + timedelta(days=max(plan.trial_days, 7))
                next_billing = trial_end

            sub_rows.append(
                {
                    "subscription_id": sub_id,
                    "customer_id": cid,
                    "plan_id": plan.plan_id,
                    "price_id": plan.price_id,
                    "currency": plan.currency,
                    "unit_amount": unit_amount,
                    "quantity": quantity,
                    "discount_amount": discount_amount,
                    "tax_amount": tax_amount,
                    "total_amount": total_amount,
                    "status": status,
                    "started_at": _to_naive_utc(started),
                    "trial_start": _to_naive_utc(trial_start) if trial_start else None,
                    "trial_end": _to_naive_utc(trial_end) if trial_end else None,
                    "current_period_start": _to_naive_utc(period_start),
                    "current_period_end": _to_naive_utc(period_end),
                    "next_billing_at": (
                        _to_naive_utc(next_billing) if next_billing else None
                    ),
                    "cancel_at": _to_naive_utc(cancel_at) if cancel_at else None,
                    "canceled_at": _to_naive_utc(canceled_at) if canceled_at else None,
                    "ended_at": _to_naive_utc(ended_at) if ended_at else None,
                    "cancel_at_period_end": cancel_at_period_end,
                    "payment_method_id": default_pm.get(cid),
                    "created_at": _to_naive_utc(started),
                    # its last change by finance's frozen now (never before
                    # it started; every one before CHANGE_EPOCH)
                    "updated_at": _to_naive_utc(
                        max(
                            started,
                            min(
                                NOW,
                                max(t for t in (started, canceled_at, ended_at) if t),
                            ),
                        )
                    ),
                }
            )

            def _evt(
                etype: str,
                fr: str | None,
                to: str | None,
                when: datetime,
                actor: str,
                sub_id=sub_id,
            ) -> None:
                event_rows.append(
                    {
                        "subscription_id": sub_id,
                        "event_type": etype,
                        "from_status": fr,
                        "to_status": to,
                        "occurred_at": _to_naive_utc(when),
                        "actor": actor,
                    }
                )

            _evt("CREATED", None, "INCOMPLETE", started, "system")
            activation = "TRIALING" if trial_end else "ACTIVE"
            _evt(
                "ACTIVATED",
                "INCOMPLETE",
                activation,
                started + timedelta(minutes=1),
                "system",
            )
            if trial_end and status not in ("INCOMPLETE",) and status != "TRIALING":
                _evt("RENEWED", "TRIALING", status, trial_end, "system")
            if status in ("ACTIVE", "PAST_DUE", "PAUSED"):
                cursor = started + timedelta(days=plan.trial_days if trial_end else 0)
                delta_days = 365 if plan.interval == "YEAR" else 30
                while cursor + timedelta(days=delta_days) < period_start:
                    cursor = cursor + timedelta(days=delta_days)
                    _evt("RENEWED", "ACTIVE", "ACTIVE", cursor, "system")
            if status == "PAST_DUE":
                _evt(
                    "PAYMENT_FAILED",
                    "ACTIVE",
                    "PAST_DUE",
                    period_start + timedelta(days=3),
                    "webhook:stripe",
                )
            if status == "PAUSED":
                _evt(
                    "PAUSED",
                    "ACTIVE",
                    "PAUSED",
                    period_start + timedelta(days=5),
                    "user:admin",
                )
            if cancel_at_period_end:
                _evt(
                    "CANCEL_SCHEDULED",
                    "ACTIVE",
                    "ACTIVE",
                    period_start + timedelta(days=2),
                    "user:admin",
                )
            if status == "CANCELED" and canceled_at:
                _evt("CANCELED", "ACTIVE", "CANCELED", canceled_at, "user:admin")
            if status == "EXPIRED" and ended_at:
                _evt("EXPIRED", "ACTIVE", "EXPIRED", ended_at, "system")

    return [
        Table("subscription_plans", PLAN_COLUMNS, plan_rows),
        Table("subscription_plan_prices", PRICE_COLUMNS, price_rows),
        Table("customers", CUSTOMER_COLUMNS, customer_rows),
        Table("payment_methods", PAYMENT_METHOD_COLUMNS, pm_rows),
        Table("customer_subscriptions", SUBSCRIPTION_COLUMNS, sub_rows),
        Table("customer_subscription_events", EVENT_COLUMNS, event_rows),
    ]


def load_accounts() -> list[dict]:
    """The Salesforce Account snapshot every customer is made from, as read
    from ``accounts.csv``: the rows another model joins finance on."""
    with _ACCOUNTS_CSV.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def current_subscriptions(accounts: list[dict]) -> dict[str, dict]:
    """Each account's current subscription in the seed, by Salesforce Id: its
    ``plan_code``, ``quantity`` and ``status``. The current one is a
    customer's first and is drawn first from the customer's own RNG, so it is
    the same at every ``--size``."""
    codes = {p.plan_id: p.plan_code for p in _build_plans()}
    tables = {t.name: t for t in _build_tables(accounts, 1)}
    by_customer = {
        r["customer_id"]: r["salesforce_account_id"] for r in tables["customers"].rows
    }
    return {
        by_customer[r["customer_id"]]: {
            "plan_code": codes[r["plan_id"]],
            "quantity": r["quantity"],
            "status": r["status"],
        }
        for r in tables["customer_subscriptions"].rows
    }


# Every change is stamped from here on, a second apart: after finance's frozen
# now and every account's creation (some came that afternoon), so an ended_at
# never precedes its started_at, and each run's stamps follow the last run's.
CHANGE_EPOCH = datetime(2026, 4, 20, 0, 0, 0)
LIVE_STATUSES = ("TRIALING", "ACTIVE", "PAST_DUE", "PAUSED")
# The status an UPDATE moves a current subscription to, and how often.
TRANSITION_WEIGHTS = [
    ("ACTIVE", 0.35),
    ("PAST_DUE", 0.15),
    ("PAUSED", 0.10),
    ("CANCELED", 0.25),
    ("EXPIRED", 0.15),
]
# With --defects: what a current subscription is broken with, each at its own
# pace. A status off the lifecycle, a currency not billed in, no card, no seats
# -- each fails a check a reader of the table would make. Shares of the current
# subscriptions, the ones that change: at --size N the past ones are N - 1 for
# each, so a table-wide share is about these over N.
SUBSCRIPTION_DEFECTS = [
    Defect("unknown_currency", 0.03, 0.25, period=6, phase=0.0),
    Defect("no_payment_method", 0.05, 0.35, period=9, phase=0.35),
    Defect("no_seats", 0.02, 0.15, period=5, phase=0.6),
    Defect("unknown_status", 0.03, 0.20, period=8, phase=0.8),
]
KNOWN_CURRENCIES = ("USD", "EUR", "GBP")
BROKEN_CURRENCY = "CAD"
BROKEN_STATUS = "UNPAID"


# The event a transition is recorded as, by the status it reaches.
TRANSITION_EVENTS = {
    "ACTIVE": "RESUMED",
    "PAST_DUE": "PAYMENT_FAILED",
    "PAUSED": "PAUSED",
    "CANCELED": "CANCELED",
    "EXPIRED": "EXPIRED",
}


@dataclass
class _Sub:
    """What the changes know of a customer's current subscription."""

    subscription_id: int
    customer_id: int
    plan_id: int
    quantity: int
    status: str


@dataclass
class _State:
    subs: list[_Sub]
    payment_methods: list[dict]
    pending: list[dict]
    clock: datetime = CHANGE_EPOCH

    def tick(self) -> datetime:
        self.clock += timedelta(seconds=1)
        return self.clock


class _FinanceEntity(Entity):
    rows_per_set = 1

    def __init__(self, model: _Finance) -> None:
        self._model = model

    @property
    def st(self) -> _State:
        return self._model.state


class _Customers(_FinanceEntity):
    """An INSERT adds a customer, an UPDATE renames one; both stamp
    ``updated_at`` (and an INSERT ``created_at``) from the change clock, so a
    cursor on ``updated_at`` sees them."""

    table = "customers"
    columns: ClassVar[list[Column]] = [
        Column("customer_id", "bigint", nullable=False, auto=True),
        Column("external_id", "varchar(36)", nullable=False),
        Column("name", "varchar(255)", nullable=False),
        Column("email", "varchar(320)"),
        Column("is_active", "smallint", nullable=False),
        Column("created_at", "timestamp", nullable=False),
        Column("updated_at", "timestamp", nullable=False),
    ]
    supports = (OpKind.INSERT, OpKind.UPDATE)
    rows_per_set = 1

    def new_row(self, rng: random.Random, i: int) -> dict:
        now = self.st.tick()
        return {
            "external_id": f"chg-cust-{i:010d}",
            "name": f"Change Customer {i}"[:255],
            "email": f"chg{i}@example.com"[:320],
            "is_active": 1,
            "created_at": now,
            "updated_at": now,
        }

    def target(self, i: int, existing: int) -> dict:
        # BIGSERIAL, loaded in order -> customer_id runs 1..N.
        return {"customer_id": i + 1}

    def mutate(self, rng: random.Random, i: int, existing: int) -> dict:
        return {
            "name": f"Updated Customer {i}"[:255],
            "email": f"upd{i}@example.com"[:320],
            "updated_at": self.st.tick(),
        }


class _PaymentMethods(_FinanceEntity):
    """An INSERT puts a new card on file for a seeded customer; an UPDATE
    renews a card's expiry, or retires a method that is not the default."""

    table = "payment_methods"
    columns: ClassVar[list[Column]] = [
        Column("payment_method_id", "bigint", nullable=False, auto=True),
        Column("customer_id", "bigint", nullable=False),
        Column("method_type", "varchar(32)", nullable=False),
        Column("brand", "varchar(32)"),
        Column("last_four", "char(4)"),
        Column("exp_month", "smallint"),
        Column("exp_year", "smallint"),
        Column("billing_country", "char(2)"),
        Column("is_default", "smallint", nullable=False),
        Column("is_active", "smallint", nullable=False),
        Column("created_at", "timestamp", nullable=False),
        Column("updated_at", "timestamp", nullable=False),
    ]
    supports = (OpKind.INSERT, OpKind.UPDATE)

    def new_row(self, rng: random.Random, i: int) -> dict:
        sub = rng.choice(self.st.subs)
        now = self.st.tick()
        return {
            "customer_id": sub.customer_id,
            "method_type": "CARD",
            "brand": rng.choice(CARD_BRANDS),
            "last_four": f"{rng.randint(0, 9999):04d}",
            "exp_month": rng.randint(1, 12),
            "exp_year": rng.randint(2028, 2032),
            "billing_country": "US",
            "is_default": 0,
            "is_active": 1,
            "created_at": now,
            "updated_at": now,
        }

    def pick(self, kind, rng, i, existing):
        rows = self.st.payment_methods
        row = rows[i % len(rows)]
        now = self.st.tick()
        if row["is_default"] or not row["is_active"] or rng.random() < 0.5:
            set_values = {
                "exp_month": rng.randint(1, 12),
                "exp_year": rng.randint(2028, 2032),
                "updated_at": now,
            }
        else:
            set_values = {"is_active": 0, "updated_at": now}
        row.update({k: v for k, v in set_values.items() if k != "updated_at"})
        return {"payment_method_id": row["payment_method_id"]}, set_values


class _Subscriptions(_FinanceEntity):
    """An UPDATE changes a customer's current subscription: its status (the
    dates that go with it too), its seats, or its plan, repriced at list.
    Only a customer's current subscription changes -- the past ones a size
    multiplier adds stay as they ended -- so one live subscription per
    customer, and per (customer, plan), holds whatever the change. Each change
    leaves the event that records it for the next INSERT of events."""

    table = "customer_subscriptions"
    columns: ClassVar[list[Column]] = [
        Column("subscription_id", "bigint", nullable=False, auto=True),
        Column("plan_id", "bigint", nullable=False),
        Column("price_id", "bigint", nullable=False),
        # What the defects break and repair (defect_changes).
        Column("currency", "char(3)", nullable=False),
        Column("payment_method_id", "bigint"),
        Column("unit_amount", "decimal(19,4)", nullable=False),
        Column("quantity", "int", nullable=False),
        Column("discount_amount", "decimal(19,4)", nullable=False),
        Column("tax_amount", "decimal(19,4)", nullable=False),
        Column("total_amount", "decimal(19,4)", nullable=False),
        Column("status", "varchar(32)", nullable=False),
        Column("next_billing_at", "timestamp"),
        Column("cancel_at", "timestamp"),
        Column("canceled_at", "timestamp"),
        Column("ended_at", "timestamp"),
        Column("cancel_at_period_end", "smallint", nullable=False),
        Column("updated_at", "timestamp", nullable=False),
    ]
    supports = (OpKind.UPDATE,)
    rows_per_set = 5

    def pick(self, kind, rng, i, existing):
        st = self.st
        sub = st.subs[i % len(st.subs)]
        now = st.tick()
        plans = _build_plans()
        roll = rng.random()
        event: dict = {"subscription_id": sub.subscription_id, "occurred_at": now}
        if roll < 0.45:
            moves = [w for w in TRANSITION_WEIGHTS if w[0] != sub.status]
            status = rng.choices([m for m, _ in moves], [w for _, w in moves])[0]
            set_values = _status_fields(status, now)
            event.update(
                event_type=TRANSITION_EVENTS[status],
                from_status=sub.status,
                to_status=status,
                actor="webhook:stripe" if status == "PAST_DUE" else "user:admin",
            )
            sub.status = status
            self._model.overwrote(sub.subscription_id, "unknown_status")
        else:
            if roll < 0.75:
                sub.quantity = max(1, sub.quantity + rng.choice([-2, -1, 1, 2, 5]))
                etype = "QUANTITY_CHANGED"
            else:
                old = sub.plan_id
                sub.plan_id = rng.choice([p.plan_id for p in plans if p.plan_id != old])
                etype = "UPGRADED" if sub.plan_id > old else "DOWNGRADED"
            self._model.overwrote(sub.subscription_id, "no_seats")
            plan = plans[sub.plan_id - 1]
            set_values = {
                "plan_id": plan.plan_id,
                "price_id": plan.price_id,
                "unit_amount": plan.amount,
                "quantity": sub.quantity,
                "discount_amount": 0,
                "tax_amount": 0,
                "total_amount": round(plan.amount * sub.quantity, 4),
            }
            event.update(
                event_type=etype,
                from_status=sub.status,
                to_status=sub.status,
                actor="user:admin",
            )
        set_values["updated_at"] = now
        st.pending.append(event)
        return {"subscription_id": sub.subscription_id}, set_values


def _status_fields(status: str, now: datetime) -> dict:
    """The columns a move to `status` sets, consistent with it."""
    out: dict = {
        "status": status,
        "next_billing_at": None,
        "cancel_at": None,
        "canceled_at": None,
        "ended_at": None,
        "cancel_at_period_end": 0,
    }
    if status == "ACTIVE":
        out["next_billing_at"] = now + timedelta(days=30)
    elif status == "PAST_DUE":
        out["next_billing_at"] = now + timedelta(days=3)
    elif status == "CANCELED":
        out["canceled_at"] = now
        out["ended_at"] = now
    elif status == "EXPIRED":
        out["ended_at"] = now
    return out


class _SubscriptionEvents(_FinanceEntity):
    """An INSERT records a subscription change an UPDATE made, the oldest
    first, or else a renewal of a live subscription; a DELETE removes a seeded
    event from the tail -- a leaf, so no foreign key breaks."""

    table = "customer_subscription_events"
    columns: ClassVar[list[Column]] = [
        Column("event_id", "bigint", nullable=False, auto=True),
        Column("subscription_id", "bigint", nullable=False),
        Column("event_type", "varchar(64)", nullable=False),
        Column("from_status", "varchar(32)"),
        Column("to_status", "varchar(32)"),
        Column("occurred_at", "timestamp", nullable=False),
        Column("actor", "varchar(128)"),
        # NOT NULL with no default on snowflake and databricks.
        Column("metadata", "text", nullable=False),
    ]
    supports = (OpKind.INSERT, OpKind.DELETE)
    rows_per_set = 5

    def new_row(self, rng: random.Random, i: int) -> dict:
        st = self.st
        if st.pending:
            event = st.pending.pop(0)
        else:
            live = [s for s in st.subs if s.status in LIVE_STATUSES]
            sub = rng.choice(live or st.subs)
            event = {
                "subscription_id": sub.subscription_id,
                "event_type": "RENEWED",
                "from_status": sub.status,
                "to_status": sub.status,
                "occurred_at": st.tick(),
                "actor": "system",
            }
        return {**event, "metadata": "{}"}

    def target(self, i: int, existing: int) -> dict:
        return {"event_id": i + 1}


class _Finance(Model):
    # A change continues the earlier ones: a subscription's plan, seats and
    # status, the events still to record, the clock.
    replays = True

    def __init__(self) -> None:
        self.entities = [
            _Customers(self),
            _PaymentMethods(self),
            _Subscriptions(self),
            _SubscriptionEvents(self),
        ]
        self._state: _State | None = None
        self._book: DefectBook | None = None
        # The current subscriptions' currency and payment method, as loaded
        # before any defect: what a repair puts back and a defect breaks.
        self._currency: dict[int, str] = {}
        self._payment: dict[int, int | None] = {}

    @property
    def state(self) -> _State:
        if self._state is None:
            raise RuntimeError("finance: a change planned before prepare()")
        return self._state

    def overwrote(self, subscription_id: int, *defects: str) -> None:
        """An ordinary change wrote over what these defects broke."""
        if self._book is not None:
            self._book.forget(subscription_id, *defects)

    def prepare(self, ctx: PlanContext) -> None:
        """The seed's current subscriptions and payment methods, then every
        earlier run planned again on them."""
        tables = {
            t.name: t
            for t in self.build_initial(
                random.Random(INITIAL_SEED), BASE_SIZE * ctx.size
            )
        }
        first = _current_rows(tables["customer_subscriptions"].rows)
        # The state is what the rows hold for the changes to continue: a
        # defect's value is the book's, the row's own before it, for each
        # loaded broken.
        held = self._book.broken if self._book is not None else {}

        def own(r: dict, defect: str, column: str):
            if r["subscription_id"] not in held.get(defect, {}):
                return r[column]
            before = held[defect][r["subscription_id"]]
            return before[column] if isinstance(before, dict) else before

        self._state = _State(
            subs=[
                _Sub(
                    r["subscription_id"],
                    r["customer_id"],
                    r["plan_id"],
                    own(r, "no_seats", "quantity"),
                    own(r, "unknown_status", "status"),
                )
                for r in first
            ],
            payment_methods=[dict(r) for r in tables["payment_methods"].rows],
            pending=[],
        )
        for spec in ctx.history:
            ctx.replan(self, spec)

    def build_initial(self, rng: random.Random, n: int) -> list[Table]:
        random.seed(SEED)
        tables = _build_tables(load_accounts(), max(1, n // BASE_SIZE))
        if self.defects:
            subs = next(t for t in tables if t.name == "customer_subscriptions")
            self._load_defects(_current_rows(subs.rows))
        return tables

    def _load_defects(self, current: list[dict]) -> None:
        """Run 0 of the defects, on the current subscriptions as loaded: the
        rows are broken in place and the book holds what they were."""
        self._currency = {r["subscription_id"]: r["currency"] for r in current}
        self._payment = {r["subscription_id"]: r["payment_method_id"] for r in current}
        self._book = DefectBook(SUBSCRIPTION_DEFECTS)
        by = {r["subscription_id"]: r for r in current}
        keys = list(by)
        for action, defect, key in self._book.step(len(keys), self._passing(keys)):
            assert action == "break"  # nothing is broken before the load
            row = by[key]
            breaks = _breaks(defect)
            self._book.broken[defect][key] = {c: row[c] for c in breaks}
            row.update(breaks)

    def _passing(self, keys: list[int]):
        """For a defect, the subscriptions it may break: those its check
        passes on as loaded and it has not broken."""
        book = self._book
        assert book is not None

        def passing(defect: str) -> list[int]:
            ok = {
                "unknown_currency": lambda k: self._currency[k] in KNOWN_CURRENCIES,
                "no_payment_method": lambda k: self._payment[k] is not None,
            }.get(defect, lambda k: True)
            return [k for k in keys if k not in book.broken[defect] and ok(k)]

        return passing

    def defect_changes(self, tables: set[str]) -> Transaction:
        if "customer_subscriptions" not in tables or self._book is None:
            return []
        st = self.state
        by = {s.subscription_id: s for s in st.subs}
        keys = list(by)
        sets: dict[int, dict] = {}
        for action, defect, key in self._book.step(len(keys), self._passing(keys)):
            values = sets.setdefault(key, {})
            if action == "break":
                broken = _breaks(defect)
                sub = by[key]
                plan = _build_plans()[sub.plan_id - 1]
                before = {
                    "currency": self._currency[key],
                    "payment_method_id": self._payment[key],
                    "quantity": sub.quantity,
                    "total_amount": round(plan.amount * sub.quantity, 4),
                    "status": sub.status,
                }
                self._book.broken[defect][key] = {c: before[c] for c in broken}
                values.update(broken)
            else:
                values.update(self._book.broken[defect].pop(key))
        entity = next(e for e in self.entities if e.table == "customer_subscriptions")
        out: Transaction = []
        for key, values in sets.items():
            values["updated_at"] = st.tick()
            out.append(
                Change(
                    OpKind.UPDATE,
                    entity.table,
                    entity.columns,
                    set_values=values,
                    where={"subscription_id": key},
                )
            )
        return out


def _current_rows(rows: list[dict]) -> list[dict]:
    """Each customer's current subscription: its first, in load order."""
    first: dict[int, dict] = {}
    for r in rows:
        first.setdefault(r["customer_id"], r)
    return list(first.values())


def _breaks(defect: str) -> dict:
    """The values a defect leaves in a subscription."""
    return {
        "unknown_currency": {"currency": BROKEN_CURRENCY},
        "no_payment_method": {"payment_method_id": None},
        "no_seats": {"quantity": 0, "total_amount": 0},
        "unknown_status": {"status": BROKEN_STATUS},
    }[defect]


def datagenerator() -> Model:
    return _Finance()
