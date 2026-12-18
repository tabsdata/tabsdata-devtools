#
# Copyright 2026 Tabsdata Inc.
#

"""What the Snowflake smoke reads of the Snowflake CLI's answers
(`snow sql --format JSON`, directly or through `tdd admin snow`).

The CLI writes one statement's rows as a list of objects, and several
statements' as a list of such lists. Snowflake's column names are lowercase in
a `SHOW`/`DESCRIBE` and uppercase in a `SELECT`, so a field is looked up
without regard to case.

The job services an instance runs its workers in are read into the shape of a
`kubectl get pods --output json` (`pods`), so the worker-log check the cluster
smokes run (`tdd _smoke live-workers`, `worker-pods-gone`) runs on them as it
is: each service's comment carries the pod's labels, the worker id among them,
and its status says when it ended.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re

#: The privileges the app's manifest (manifest_version 2) asks for, which
#: Snowflake is expected to grant at install without anybody running a GRANT.
MANIFEST_PRIVILEGES = (
    "CREATE COMPUTE POOL",
    "BIND SERVICE ENDPOINT",
    "CREATE EXTERNAL ACCESS INTEGRATION",
    "EXECUTE TASK",
    "EXECUTE MANAGED TASK",
)

#: A job service's status once it ran to its end (tr-snowapp's
#: SERVICE_SETTLED_STATUSES), as the pod phase the worker-log helpers read.
SETTLED = {"DONE": "Succeeded", "FAILED": "Failed", "INTERNAL_ERROR": "Failed"}

#: SCRAM-SHA-256 as PostgreSQL computes it for `\\password`: what the server
#: keeps, so the plain password never reaches it.
SCRAM_ITERATIONS = 4096

_CIDR = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}/\d{1,2}\b")


def statements(text: str) -> list[list[dict]]:
    """The rows of each statement of a `snow sql --format JSON` answer."""
    found = json.loads(text) if text.strip() else []
    if isinstance(found, dict):
        found = [found]
    if found and all(isinstance(item, list) for item in found):
        return [[row for row in items if isinstance(row, dict)] for items in found]
    return [[row for row in found if isinstance(row, dict)]]


def rows(text: str) -> list[dict]:
    """Every row of every statement, in order."""
    return [row for items in statements(text) for row in items]


def field(row: dict, name: str):
    """A row's NAME, its case aside; None when the row has no such column."""
    lowered = name.lower()
    return next((v for k, v in row.items() if k.lower() == lowered), None)


def _text(value) -> str:
    return "" if value is None else str(value)


def _matches(row: dict, where: dict[str, str]) -> bool:
    return all(
        _text(field(row, key)).lower() == value.lower() for key, value in where.items()
    )


def value(text: str, name: str, where: dict[str, str] | None = None) -> str | None:
    """NAME of the first row matching every WHERE (`column -> value`, their
    case aside); None when no row does or none has the column."""
    for row in rows(text):
        if _matches(row, where or {}) and field(row, name) is not None:
            return _text(field(row, name))
    return None


def largest(text: str, name: str, where: dict[str, str] | None = None) -> str | None:
    """The largest whole number NAME holds in the rows matching every WHERE:
    the latest patch of a version in `SHOW VERSIONS IN APPLICATION PACKAGE`."""
    found = [
        int(_text(field(row, name)))
        for row in rows(text)
        if _matches(row, where or {}) and _text(field(row, name)).isdigit()
    ]
    return str(max(found)) if found else None


def prop(text: str, name: str) -> str | None:
    """The value of a DESCRIBE's property NAME: a `property`/`value` row."""
    return value(text, "value", {"property": name})


def cidrs(text: str) -> list[str]:
    """The IPv4 ranges an answer holds, in order, once each: what
    `SYSTEM$GET_SNOWFLAKE_EGRESS_IP_RANGES()` returns as JSON inside a column."""
    return list(dict.fromkeys(_CIDR.findall(text)))


def password(text: str) -> str:
    """The password a `RESET ACCESS` answered with, never shown."""
    for row in rows(text):
        found = field(row, "password")
        if found:
            return str(found)
    raise ValueError("the answer holds no password")


def auto_granted(
    text: str, privileges=MANIFEST_PRIVILEGES
) -> tuple[list[str], list[str]]:
    """Of PRIVILEGES, those `SHOW GRANTS TO APPLICATION` lists as granted
    without a grantor -- by Snowflake, from the manifest -- and those it does
    not list that way."""
    auto = {
        _text(field(row, "privilege")).upper()
        for row in rows(text)
        if not _text(field(row, "granted_by")).strip()
    }
    return (
        [p for p in privileges if p in auto],
        [p for p in privileges if p not in auto],
    )


def latest(text: str, name: str) -> tuple[str, str] | None:
    """The latest sequence of the specification NAME in a `SHOW SPECIFICATIONS
    IN APPLICATION`, and its status; None when the app holds none."""
    best: tuple[int, str] | None = None
    for row in rows(text):
        if _text(field(row, "name")).upper() != name.upper():
            continue
        sequence = re.sub(r"\D", "", _text(field(row, "sequence_number")))
        if not sequence:
            continue
        if best is None or int(sequence) > best[0]:
            best = (int(sequence), _text(field(row, "status")).upper())
    return None if best is None else (str(best[0]), best[1])


def _labels(comment: str) -> dict[str, str]:
    try:
        found = json.loads(comment) if comment else {}
    except ValueError:
        return {}
    labels = found.get("labels") if isinstance(found, dict) else None
    return labels if isinstance(labels, dict) else {}


def pods(text: str) -> dict:
    """A `SHOW SERVICES` as a `kubectl get pods --output json`: a pod per
    service, its labels from the service's comment, its phase from its status
    (Succeeded or Failed once it settled, Running before)."""
    items = []
    for row in rows(text):
        status = _text(field(row, "status")).upper()
        items.append(
            {
                "metadata": {
                    "name": _text(field(row, "name")),
                    "labels": _labels(_text(field(row, "comment"))),
                },
                "status": {"phase": SETTLED.get(status, "Running")},
            }
        )
    return {"items": items}


def scram_verifier(secret: str, salt: bytes | None = None) -> str:
    """The SCRAM-SHA-256 verifier PostgreSQL keeps for SECRET, the one
    `\\password` would send."""
    salt = os.urandom(16) if salt is None else salt
    salted = hashlib.pbkdf2_hmac("sha256", secret.encode(), salt, SCRAM_ITERATIONS)
    client_key = hmac.new(salted, b"Client Key", hashlib.sha256).digest()
    stored_key = hashlib.sha256(client_key).digest()
    server_key = hmac.new(salted, b"Server Key", hashlib.sha256).digest()

    def b64(data: bytes) -> str:
        return base64.b64encode(data).decode()

    return f"SCRAM-SHA-256${SCRAM_ITERATIONS}:{b64(salt)}${b64(stored_key)}:{b64(server_key)}"
