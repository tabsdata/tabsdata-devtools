#
# Copyright 2026 Tabsdata Inc.
#

"""live_local's Kafka streams (see live_local.py): the events and their dead
letters, both on the events domain. A file of its own: xp fills ``${D0__...}``
for each collection a file's functions are registered in, from that
collection's domain, so a file names one domain's keys."""

from __future__ import annotations

import json

# noinspection PyProtectedMember
from tabsdatak._api import unsafe_seconds
from tabsdatak.api import TableFrameSpec, TableFramesSpec, stream_publisher
from tabsdatak.conn.kafka import KafkaStreamSrc
from tabsdatak.tableframe.functions import concat

_PREFIX = "${D0__DB}"
_DEAD_TOPIC = f"{_PREFIX}.dead"


def _object(required: str, **properties: str) -> dict:
    return {
        "type": "object",
        "properties": {k: {"type": v} for k, v in properties.items()},
        "required": [required],
    }


# Only the first field required: a message with a field added or dropped still
# validates and its frame is folded in, the missing values null; a message whose
# first field is another JSON type is refused to the dead-letter topic.
_EVENTS_SCHEMA = json.dumps(
    {
        "anyOf": [
            _object("dept_no", dept_no="string", dept_name="string"),
            _object(
                "emp_no",
                emp_no="integer",
                birth_date="string",
                first_name="string",
                last_name="string",
                gender="string",
                hire_date="string",
            ),
        ]
    }
)
_KAFKA_CFG = {"tabsdata.kafka.poll.max_secs": 2, "kafka.connect_timeout_secs": 10}


@stream_publisher(
    source=KafkaStreamSrc(
        topic=f"^{_PREFIX}\\.(departments|employees)$",
        data_format="json",
        schema=_EVENTS_SCHEMA,
        dlq_topic=_DEAD_TOPIC,
        src_cfg=_KAFKA_CFG,
    ),
    batch_min_secs=unsafe_seconds(20),
    batch_max_secs=unsafe_seconds(20),
    output_tables=["departments_events", "employees_events"],
)
def stream_events(rows: TableFramesSpec) -> tuple[TableFrameSpec, TableFrameSpec]:
    # A frame is an employee's when it has emp_no -- the one field its schema
    # requires, so a message with another field dropped is still one -- and a
    # department's otherwise; frames of one topic may differ in their columns,
    # so diagonal_relaxed.
    employees = [f for f in rows or [] if f is not None and "emp_no" in f.columns]
    departments = [f for f in rows or [] if f is not None and "emp_no" not in f.columns]
    return (
        concat(departments, how="diagonal_relaxed"),
        concat(employees, how="diagonal_relaxed"),
    )


@stream_publisher(
    source=KafkaStreamSrc(
        topic=_DEAD_TOPIC,
        data_format="json",
        schema=json.dumps(
            {
                "type": "object",
                "properties": {
                    "original_value": {"type": ["string", "null"]},
                    "topic": {"type": "string"},
                },
                "required": ["original_value", "topic"],
            }
        ),
        src_cfg=_KAFKA_CFG,
    ),
    batch_min_secs=unsafe_seconds(20),
    batch_max_secs=unsafe_seconds(20),
    output_tables=["dead_letters"],
)
def stream_dead(rows: TableFramesSpec) -> TableFrameSpec:
    return concat(rows, how="diagonal_relaxed")
