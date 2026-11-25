"""Data retention: the implementation behind PRIVACY.md section 3.

The privacy document promises concrete periods; this module is the only place
where they exist as code, so "storage limitation" is not a sentence in a
document but a command someone can run (and CI can test).

Periods (PRIVACY.md section 3):

    cancelled appointment   30 days
    confirmed appointment   6 months after the appointment date
    patient with no ties    12 months since creation
    audit_log               12 months

Deleting is done through the same interfaces everyone else uses: slots are
freed via the D3 contract (`cancel`), never by writing `slot` from here.
"""

from __future__ import annotations

import datetime as dt
import sqlite3
from typing import Any

from app import audit, db
from contracts import implementations

CANCELLED_APPOINTMENT_DAYS = 30
CONFIRMED_APPOINTMENT_DAYS = 180
INACTIVE_PATIENT_DAYS = 365
AUDIT_LOG_DAYS = 365

ISO_SECONDS = "%Y-%m-%dT%H:%M:%S"


def _cutoff(now: dt.datetime, days: int) -> str:
    return (now - dt.timedelta(days=days)).strftime(ISO_SECONDS)


def policy(now: dt.datetime | None = None) -> dict[str, str]:
    """The cutoffs in force, for display in `--purge --dry-run`."""
    moment = now or dt.datetime.now()
    return {
        "cancelled_before": _cutoff(moment, CANCELLED_APPOINTMENT_DAYS),
        "confirmed_before": _cutoff(moment, CONFIRMED_APPOINTMENT_DAYS),
        "inactive_patient_before": _cutoff(moment, INACTIVE_PATIENT_DAYS),
        "audit_before": _cutoff(moment, AUDIT_LOG_DAYS),
    }


def purge(
    conn: sqlite3.Connection,
    now: dt.datetime | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Delete everything past its retention period. Idempotent and audited.

    Returns a report with the number of rows per category, so the caller can
    print it and the audit log can record it.
    """
    moment = now or dt.datetime.now()
    cutoffs = policy(moment)
    report: dict[str, Any] = {
        "dry_run": dry_run,
        "cutoffs": cutoffs,
        "appointments_cancelled": 0,
        "appointments_expired": 0,
        "patients_inactive": 0,
        "audit_entries": 0,
        "slots_freed": 0,
    }

    with db.transaction(conn):
        # 1. Cancelled appointments past their window.
        cancelled = conn.execute(
            """
            SELECT id, slot_id FROM appointment
             WHERE status = 'CANCELLED' AND updated_at < ?
            """,
            (cutoffs["cancelled_before"],),
        ).fetchall()

        # 2. Confirmed appointments whose date is far enough in the past.
        expired = conn.execute(
            """
            SELECT a.id AS id, a.slot_id AS slot_id
              FROM appointment a JOIN slot s ON s.id = a.slot_id
             WHERE a.status = 'CONFIRMED' AND s.start_at < ?
            """,
            (cutoffs["confirmed_before"],),
        ).fetchall()

        directory = implementations.hospital_directory(conn)
        for row in list(cancelled) + list(expired):
            # Dry run counts, it does not write: freeing a slot is a write.
            if not dry_run:
                directory.cancel(str(row["slot_id"]))
            report["slots_freed"] += 1
        for row in cancelled:
            if not dry_run:
                conn.execute("DELETE FROM appointment WHERE id = ?", (row["id"],))
        for row in expired:
            if not dry_run:
                conn.execute("DELETE FROM appointment WHERE id = ?", (row["id"],))
        report["appointments_cancelled"] = len(cancelled)
        report["appointments_expired"] = len(expired)

        # 3. Patients with nothing left tying them to us.
        inactive = conn.execute(
            """
            SELECT p.id AS id FROM patient p
             WHERE p.created_at < ?
               AND NOT EXISTS (SELECT 1 FROM appointment a WHERE a.patient_id = p.id)
            """,
            (cutoffs["inactive_patient_before"],),
        ).fetchall()
        for row in inactive:
            if not dry_run:
                conn.execute("DELETE FROM patient WHERE id = ?", (row["id"],))
        report["patients_inactive"] = len(inactive)

        # 4. Audit entries past their window (they are pseudonymous by then).
        stale_audit = conn.execute(
            "SELECT COUNT(*) AS n FROM audit_log WHERE ts < ?",
            (cutoffs["audit_before"],),
        ).fetchone()["n"]
        report["audit_entries"] = int(stale_audit)
        if not dry_run and stale_audit:
            conn.execute("DELETE FROM audit_log WHERE ts < ?", (cutoffs["audit_before"],))

        if not dry_run:
            audit.write(
                conn,
                "system",
                audit.RETENTION_PURGED,
                "retention:purge",
                detail=" ".join(
                    f"{key}={report[key]}"
                    for key in (
                        "appointments_cancelled",
                        "appointments_expired",
                        "patients_inactive",
                        "audit_entries",
                    )
                ),
            )

    return report
