#
# Copyright 2026 Tabsdata Inc.
#

"""The orders lifecycle: what each of the twelve runs publishes, and what it must
leave behind. Standard library only: the functions build their frame from it, and
the suite's scripts check the run against it.

A run is one trigger of ``orders_feed``; the ``DataGenSrc`` hands it the next
``ROWS`` rows of ``rows()``, every one carrying its ``run``. What the run does
with them:

    run  publishes                      schema of orders                 audit
    1-3  200 rows                       base                             ok
    4    200 rows                       + channel                        ok
    5    no rows (an empty version)     as run 4                         ok
    6    200 rows, 12 discounts of 300  as run 4                         FAILS, plan cancelled
    7    200 rows                       amount Int64 cents -> Float64 $  ok
    8    nothing (None: no new data)    as run 7                         ok
    9    200 rows                       as run 7                         ok
    10   200 rows                       - created                        ok
    11   no rows (an empty version)     as run 10                        ok
    12   200 rows, 12 discounts of 300  as run 10                        FAILS, left Stalled

Every run with rows carries defects in disjoint rows, so each data quality
classifier's tally per run is exact: some improve run by run, one holds steady,
some go up and down -- the trends have something to show.
"""

from __future__ import annotations

from datetime import date, timedelta

RUNS = 12
ROWS = 200

#: Runs whose rows hold a discount past 100%: orders_audit refuses them.
FAIL_RUNS = frozenset({6, 12})
#: The failed run whose plan the suite cancels; the other is left Stalled.
CANCEL_RUNS = frozenset({6})
#: Runs that publish an empty frame: a version that holds no rows.
EMPTY_RUNS = frozenset({5, 11})
#: Runs that publish nothing: a version without new data.
NONE_RUNS = frozenset({8})
#: Schema changes, by the run that makes them.
CHANNEL_FROM = 4  # adds channel
DOLLARS_FROM = 7  # amount: Int64 cents -> Float64 dollars
NO_CREATED_FROM = 10  # drops created
SCHEMA_CHANGES = {
    CHANNEL_FROM: "adds channel",
    DOLLARS_FROM: "amount becomes Float64 dollars",
    NO_CREATED_FROM: "drops created",
}

#: Every column the source frame carries; a run publishes those its schema has.
COLUMNS = [
    "run",
    "order_id",
    "customer",
    "amount",
    "status",
    "discount_pct",
    "created",
    "channel",
]
STATUSES = ("placed", "paid", "shipped", "delivered", "returned")
CHANNELS = ("web", "store", "phone")
EMAIL_REGEX = r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$"
MAX_DISCOUNT = 100
OVER_DISCOUNT = 300

#: The engine's default prefix on a verdict name: what a summary row's
#: dq.classifier and a trend row's classifier hold.
DQ_PREFIX = "@td.dq."

#: The boolean classifiers on orders, by verdict name.
CUSTOMER_PRESENT = "customer_present"
CUSTOMER_EMAIL_VALID = "customer_email_valid"
STATUS_VALID = "status_valid"
AMOUNT_POSITIVE = "amount_positive"
DISCOUNT_IN_RANGE = "discount_in_range"
CLASSIFIERS = (
    CUSTOMER_PRESENT,
    CUSTOMER_EMAIL_VALID,
    STATUS_VALID,
    AMOUNT_POSITIVE,
    DISCOUNT_IN_RANGE,
)
#: The categorizers on orders_clean, by verdict name.
CATEGORIZERS = ("amount_bucket", "discount_bucket")


def summarized(name: str) -> str:
    """A verdict name as summary and trend rows hold it."""
    return DQ_PREFIX + name


def has_rows(run: int) -> bool:
    return run not in EMPTY_RUNS and run not in NONE_RUNS


def columns(run: int) -> list[str]:
    """The columns of orders a run publishes, in order."""
    out = [c for c in COLUMNS if c != "channel"]
    if run >= CHANNEL_FROM:
        out.append("channel")
    if run >= NO_CREATED_FROM:
        out.remove("created")
    return out


def amount_type(run: int) -> str:
    return "Float64" if run >= DOLLARS_FROM else "Int64"


def defects(run: int) -> dict[str, int]:
    """How many rows of `run` carry each defect. Disjoint rows, so each tally is exact."""
    return {
        "missing_customer": max(1, 15 - run),  # improves run by run
        "malformed_email": (run * 7) % 11 + 1,  # up and down
        "bad_status": 3,  # steady
        "non_positive_amount": run % 4 + 1,  # up and down
        "negative_discount": (run * 5) % 9,  # up and down, none at run 9
        "over_discount": 12 if run in FAIL_RUNS else 0,  # the audit's refusal
    }


def expected(run: int) -> dict[str, dict[str, int]]:
    """Each classifier's summary tallies for a run with rows, by its name in the
    summary: dq.true/false/none."""
    d = defects(run)
    missing = d["missing_customer"]

    def tally(false: int, none: int = 0) -> dict[str, int]:
        return {"dq.true": ROWS - false - none, "dq.false": false, "dq.none": none}

    return {
        summarized(CUSTOMER_PRESENT): tally(missing),
        # A missing customer is no verdict on its email.
        summarized(CUSTOMER_EMAIL_VALID): tally(d["malformed_email"], missing),
        summarized(STATUS_VALID): tally(d["bad_status"]),
        summarized(AMOUNT_POSITIVE): tally(d["non_positive_amount"]),
        summarized(DISCOUNT_IN_RANGE): tally(d["negative_discount"] + d["over_discount"]),
    }


def _row(run: int, i: int, defect: str | None) -> tuple:
    order_id = run * 10_000 + i + 1
    customer: str | None = f"customer{order_id}@example.com"
    cents = 500 + (order_id * 37) % 20_000
    status = STATUSES[order_id % len(STATUSES)]
    discount = (order_id * 13) % 31
    if defect == "missing_customer":
        customer = None
    elif defect == "malformed_email":
        customer = f"customer{order_id}.example.com"
    elif defect == "bad_status":
        status = "lost"
    elif defect == "non_positive_amount":
        cents = -cents
    elif defect == "negative_discount":
        discount = -5
    elif defect == "over_discount":
        discount = OVER_DISCOUNT
    created = date(2026, 11, 1) + timedelta(days=run)
    return (
        run,
        order_id,
        customer,
        cents,
        status,
        discount,
        created,
        CHANNELS[i % len(CHANNELS)],
    )


def rows(run: int) -> list[tuple]:
    """The ROWS source rows of `run`, as COLUMNS, amounts in cents: the first rows
    carry the defects, kind after kind."""
    kinds = [k for k, n in defects(run).items() for _ in range(n)]
    return [_row(run, i, kinds[i] if i < len(kinds) else None) for i in range(ROWS)]


def all_rows() -> list[tuple]:
    """Every run's source rows, oldest first: the DataGenSrc's frame."""
    return [r for run in range(1, RUNS + 1) for r in rows(run)]
