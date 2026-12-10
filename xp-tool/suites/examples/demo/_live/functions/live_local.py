#
# Copyright 2026 Tabsdata Inc.
#

"""live_local -- one project with a bit of everything, kept changing until it is
killed: a demo of a live project, all on local systems.

    billing_src   pub_billing     MySQL queries (finance: customers, subscriptions,
                                  subscription events), every minute by cron
    bank_cdc      stream_bank     Postgres CDC stream (employeescdc: accounts, ledger)
    events_kafka  stream_events   Kafka stream (employees: departments, employees),
                                  messages whose shape varies; the refused ones go to
    events_dead   stream_dead       the dead-letter topic, read back
    files_src     pub_events      local files (bronze), a format each: append events
                                  csv, with data quality and its trend;
                  pub_snapshots   period snapshots parquet;  run in pub_events' plan
                  pub_upserts     upserted rows avro;        (trigger_by its table): a
                  pub_logs        log lines LOG;             source reads one format
                  pub_control     the live script's control file (csv)
    ops           tfr_live_subscriptions, tfr_events_in_review, tfr_bank_activity,
                  tfr_staff, tfr_log_errors: the marts
    audit         tfr_audit       fails when the control file says so (its own
                                  collection, so only its transaction stalls)
    out           sub_*           each mart to a local file, a format per mart

``scripts/live.py`` changes every source each cycle -- MySQL and Postgres rows
(``modify-data`` Mix), Kafka messages (varied shapes every few cycles), new
local files (skipped every third cycle: a version with no data) -- triggers
pub_events and, every fifth cycle, makes the audit fail. The cron publisher and
the streams need no trigger.

The streams are in live_bank.py and live_events.py: xp fills a file's
``${D0__...}`` from the domain of each collection it is registered in, so a
file names one domain's keys.
"""

from __future__ import annotations

from datetime import datetime, timezone

from tabsdatak.api import (
    CronTrigger,
    TableFrameSpec,
    TableFramesSpec,
    TablesTrigger,
    publisher,
    subscriber,
    transformer,
)
from tabsdatak.conn.common.file.typing_ import DestFileFormat, SrcFileFormat
from tabsdatak.conn.localfile import LocalFileDest, LocalFileSrc
from tabsdatak.conn.mysql import MySQLSrc
from tabsdatak.dataquality import (
    DataQuality,
    IsIn,
    IsNotNull,
    IsPositive,
    Summary,
    Trends,
)
from tabsdatak.tableframe.functions import col, concat

# ---------------------------------------------------------------- MySQL, cron ----

# The JSON columns (metadata) left out, the decimals read as doubles.
_CUSTOMERS = (
    "SELECT customer_id, name, email, country, default_currency, is_active, "
    "created_at, updated_at FROM customers ORDER BY customer_id"
)
_SUBSCRIPTIONS = (
    "SELECT subscription_id, customer_id, plan_id, currency, "
    "CAST(unit_amount AS DOUBLE) AS unit_amount, quantity, "
    "CAST(total_amount AS DOUBLE) AS total_amount, status, started_at, "
    "current_period_end, updated_at FROM customer_subscriptions ORDER BY subscription_id"
)
_SUBSCRIPTION_EVENTS = (
    "SELECT event_id, subscription_id, event_type, from_status, to_status, "
    "CAST(amount AS DOUBLE) AS amount, currency, occurred_at, actor "
    "FROM customer_subscription_events ORDER BY event_id"
)


@publisher(
    source=MySQLSrc(queries=[_CUSTOMERS, _SUBSCRIPTIONS, _SUBSCRIPTION_EVENTS]),
    output_tables=["customers", "subscriptions", "subscription_events"],
    trigger_by=CronTrigger(mask="* * * * *"),
)
def pub_billing(
    customers: TableFrameSpec, subscriptions: TableFrameSpec, events: TableFrameSpec
) -> tuple[TableFrameSpec, TableFrameSpec, TableFrameSpec]:
    return customers, subscriptions, events


# ------------------------------------------------------------- local files ----

#: Every file once, then the files written since the publisher's last run: a
#: cycle with no new file publishes None, a version with no data.
_SINCE = datetime(2000, 1, 1, tzinfo=timezone.utc)
_EVENT_STATUSES = {"active", "pending", "draft", "archived", "review"}


def _fold(frames: TableFramesSpec) -> TableFrameSpec:
    # The new files' frames as one; None when there is none.
    return concat(frames, how="diagonal_relaxed") if frames else None


def _files(glob: str, fmt: SrcFileFormat) -> LocalFileSrc:
    # A source reads one format: AUTO does not infer one for a mix of paths.
    return LocalFileSrc(paths=[glob], format=fmt, initial_last_modified=_SINCE)


#: The other file publishers run in the plan of the events' one: the live
#: script triggers pub_events alone.
_AFTER_EVENTS = TablesTrigger(tables=["files_src/events"])


@publisher(
    source=_files("csv/brz_append_events_2*.csv", SrcFileFormat.CSV),
    output_tables=["events"],
    on_tables=[
        DataQuality(
            table="events",
            classifiers=[
                IsNotNull([("name", "name_present")]),
                IsIn([("status", "status_known")], values=_EVENT_STATUSES),
                IsPositive([("amount", "amount_positive")]),
            ],
            operators=[Summary(trends=Trends())],
        )
    ],
)
def pub_events(events: TableFramesSpec) -> TableFrameSpec:
    return _fold(events)


@publisher(
    source=_files("parquet/brz_period_snapshot_2*.parquet", SrcFileFormat.PARQUET),
    output_tables=["snapshots"],
    trigger_by=_AFTER_EVENTS,
)
def pub_snapshots(snapshots: TableFramesSpec) -> TableFrameSpec:
    return _fold(snapshots)


@publisher(
    source=_files("avro/brz_insup_no_delete_2*.avro", SrcFileFormat.AVRO),
    output_tables=["upserts"],
    trigger_by=_AFTER_EVENTS,
)
def pub_upserts(upserts: TableFramesSpec) -> TableFrameSpec:
    return _fold(upserts)


@publisher(
    source=_files("log/brz_log_lines_2*.log", SrcFileFormat.LOG),
    output_tables=["log_lines"],
    trigger_by=_AFTER_EVENTS,
)
def pub_logs(lines: TableFramesSpec) -> TableFrameSpec:
    # A row per line: file and message.
    return _fold(lines)


@publisher(
    source=_files("control/control_*.csv", SrcFileFormat.CSV),
    output_tables=["control"],
    trigger_by=_AFTER_EVENTS,
)
def pub_control(control: TableFramesSpec) -> TableFrameSpec:
    return _fold(control)


# -------------------------------------------------------------------- marts ----

_LIVE_SUBSCRIPTION = ["TRIALING", "ACTIVE", "PAST_DUE", "PAUSED"]


@transformer(
    input_tables=["billing_src/subscriptions@HEAD", "billing_src/customers@HEAD"],
    output_tables=["live_subscriptions"],
)
def tfr_live_subscriptions(
    subscriptions: TableFrameSpec, customers: TableFrameSpec
) -> TableFrameSpec:
    # The subscriptions still running, with whose they are.
    if subscriptions is None or customers is None:
        return None
    live = subscriptions.filter(col("status").is_in(_LIVE_SUBSCRIPTION))
    who = customers.select("customer_id", "name", "country")
    return live.join(who, on="customer_id", how="left").sort("subscription_id")


@transformer(
    input_tables=["files_src/events@HEAD"],
    output_tables=["events_in_review"],
)
def tfr_events_in_review(events: TableFrameSpec) -> TableFrameSpec:
    # The newest files' events waiting on a review; None when no file came.
    if events is None:
        return None
    return events.filter(col("status") == "review")


@transformer(
    input_tables=["bank_cdc/ledger_changes@HEAD"],
    output_tables=["bank_activity"],
)
def tfr_bank_activity(ledger: TableFrameSpec) -> TableFrameSpec:
    # The ledger's last flush of changes, as they came.
    return ledger


@transformer(
    input_tables=["events_kafka/employees_events@HEAD"],
    output_tables=["staff"],
)
def tfr_staff(employees: TableFrameSpec) -> TableFrameSpec:
    # The employees' last batch; its columns follow the messages' shape.
    return employees


@transformer(
    input_tables=["files_src/log_lines@HEAD"],
    output_tables=["log_errors"],
)
def tfr_log_errors(lines: TableFrameSpec) -> TableFrameSpec:
    # The newest log files' ERROR lines.
    if lines is None:
        return None
    return lines.filter(col("message").str.contains(" ERROR "))


# -------------------------------------------------------------------- audit ----


@transformer(
    input_tables=["files_src/control@HEAD"],
    output_tables=["audit_log"],
)
def tfr_audit(control: TableFrameSpec) -> TableFrameSpec:
    # The live script writes a control file a cycle; one saying fail=1 makes
    # this run fail, as a refused audit would.
    if control is None:
        return None
    if not control.filter(col("fail") == 1).is_empty():
        raise ValueError("audit refused this cycle's files (control file: fail=1)")
    return control


# ---------------------------------------------------------------- local out ----


def _out(name: str, fmt: DestFileFormat) -> LocalFileDest:
    return LocalFileDest(paths=[f"marts/{name}"], format=fmt)


@subscriber(
    destination=_out("live_subscriptions.parquet", DestFileFormat.PARQUET),
    input_tables=["ops/live_subscriptions"],
)
def sub_live_subscriptions(live: TableFrameSpec) -> TableFrameSpec:
    return live


@subscriber(
    destination=_out("events_in_review.csv", DestFileFormat.CSV),
    input_tables=["ops/events_in_review"],
)
def sub_events_in_review(events: TableFrameSpec) -> TableFrameSpec:
    return events


@subscriber(
    destination=_out("bank_activity.json", DestFileFormat.JSON),
    input_tables=["ops/bank_activity"],
)
def sub_bank_activity(activity: TableFrameSpec) -> TableFrameSpec:
    return activity


@subscriber(
    destination=_out("staff.avro", DestFileFormat.AVRO),
    input_tables=["ops/staff"],
)
def sub_staff(staff: TableFrameSpec) -> TableFrameSpec:
    return staff


@subscriber(
    destination=_out("log_errors.csv", DestFileFormat.CSV),
    input_tables=["ops/log_errors"],
)
def sub_log_errors(errors: TableFrameSpec) -> TableFrameSpec:
    return errors
