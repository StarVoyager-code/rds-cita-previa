"""Append-only audit trail.

Every state-changing operation calls ``write()`` inside the same transaction as
the change it describes, so it is impossible to book or cancel an appointment
without leaving a trace. The trail deliberately outlives the patient record:
``subject_ref`` holds a pseudonymous pointer ("patient:7") and never personal
data (see PRIVACY.md, "right to erasure").
"""

from __future__ import annotations

import sqlite3

from .db import now_iso

# Canonical action names. Keeping them as constants avoids typo drift in the
# log, which would otherwise make the trail useless months later.
PATIENT_CREATED = "PATIENT_CREATED"
PATIENT_DELETED = "PATIENT_DELETED"
INSURANCE_VERIFIED = "INSURANCE_VERIFIED"
INSURANCE_REJECTED = "INSURANCE_REJECTED"
SLOTS_SEARCHED = "SLOTS_SEARCHED"
APPOINTMENT_CREATED = "APPOINTMENT_CREATED"
APPOINTMENT_CANCELLED = "APPOINTMENT_CANCELLED"
APPOINTMENT_VIEWED = "APPOINTMENT_VIEWED"
ACCESS_DENIED = "ACCESS_DENIED"
SEED_LOADED = "SEED_LOADED"
RETENTION_PURGED = "RETENTION_PURGED"


def write(
    conn: sqlite3.Connection,
    actor: str,
    action: str,
    target: str,
    detail: str | None = None,
    subject_ref: str | None = None,
) -> int:
    cur = conn.execute(
        """
        INSERT INTO audit_log (ts, actor, action, target, detail, subject_ref)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (now_iso(), actor, action, target, detail, subject_ref),
    )
    return int(cur.lastrowid or 0)


def recent(conn: sqlite3.Connection, limit: int = 50) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()
