"""Tests for the retention policy (PRIVACY.md section 3).

A privacy document that promises "we keep data for six months" without a test
is a wish. These tests are what makes the promise checkable: they age rows
artificially and assert that exactly the expired ones disappear.

Note: the fixture builds its own rows with explicit old timestamps - it never
touches the demo database, and it does not depend on the seed content.
"""

from __future__ import annotations

import datetime as dt
import sqlite3
import unittest

from app import audit, db, retention
from contracts import implementations

from tests.helpers import fresh_db

NOW = dt.datetime(2026, 11, 25, 12, 0, 0)


def _old(days: int, *, seconds: str = "T09:00:00") -> str:
    return (NOW - dt.timedelta(days=days)).strftime("%Y-%m-%d") + seconds


def _iso(days: int) -> str:
    return (NOW - dt.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M")


def _hospital(conn: sqlite3.Connection) -> int:
    cur = conn.execute(
        "INSERT INTO hospital (name, city, specialties, accepted_providers) "
        "VALUES ('Hospital Simulado Retention', 'Madrid', '[\"Cardiología\"]', NULL)"
    )
    return int(cur.lastrowid or 0)


def _slot(conn: sqlite3.Connection, hospital_id: int, start_at: str, taken: int = 0) -> int:
    cur = conn.execute(
        "INSERT INTO slot (hospital_id, specialty, start_at, taken) VALUES (?, 'Cardiología', ?, ?)",
        (hospital_id, start_at, taken),
    )
    return int(cur.lastrowid or 0)


def _patient(conn: sqlite3.Connection, alias: str, created_at: str) -> int:
    digest = f"{abs(hash(alias)):064x}"[:64]
    cur = conn.execute(
        """
        INSERT INTO patient (alias, birth_year, city, insurance_id_hash,
                             insurance_last4, access_token_hash, created_at)
        VALUES (?, 1990, 'Madrid', ?, '1001', ?, ?)
        """,
        (alias, digest, digest, created_at),
    )
    return int(cur.lastrowid or 0)


def _appointment(
    conn: sqlite3.Connection,
    patient_id: int,
    slot_id: int,
    status: str,
    code: str,
    updated_at: str,
) -> int:
    cur = conn.execute(
        """
        INSERT INTO appointment (patient_id, slot_id, status, confirmation_code,
                                 created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (patient_id, slot_id, status, code, updated_at, updated_at),
    )
    return int(cur.lastrowid or 0)


class RetentionTest(unittest.TestCase):
    def setUp(self) -> None:
        implementations.reset()
        self.addCleanup(implementations.reset)
        self._ctx = fresh_db()
        self.conn, _path = self._ctx.__enter__()
        self.addCleanup(lambda: self._ctx.__exit__(None, None, None))
        self.hospital = _hospital(self.conn)

    # -- cancelled appointments: 30 days -----------------------------------
    def test_cancelled_appointment_older_than_30_days_is_deleted(self) -> None:
        slot = _slot(self.conn, self.hospital, _iso(60), taken=1)
        patient = _patient(self.conn, "RET-01", _old(10))
        _appointment(self.conn, patient, slot, "CANCELLED", "RDS-OLD001", _old(45))

        report = retention.purge(self.conn, now=NOW)

        self.assertEqual(report["appointments_cancelled"], 1)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM appointment").fetchone()[0], 0)
        self.assertEqual(
            self.conn.execute("SELECT taken FROM slot WHERE id = ?", (slot,)).fetchone()[0], 0,
            "the slot must be freed through the D3 contract",
        )

    def test_recent_cancelled_appointment_is_kept(self) -> None:
        slot = _slot(self.conn, self.hospital, _iso(10), taken=0)
        patient = _patient(self.conn, "RET-02", _old(5))
        _appointment(self.conn, patient, slot, "CANCELLED", "RDS-NEW001", _old(10))

        report = retention.purge(self.conn, now=NOW)

        self.assertEqual(report["appointments_cancelled"], 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM appointment").fetchone()[0], 1)

    # -- confirmed appointments: 180 days after the appointment ------------
    def test_confirmed_appointment_past_six_months_is_deleted(self) -> None:
        slot = _slot(self.conn, self.hospital, _iso(200), taken=1)
        patient = _patient(self.conn, "RET-03", _old(210))
        _appointment(self.conn, patient, slot, "CONFIRMED", "RDS-FAR001", _old(205))

        report = retention.purge(self.conn, now=NOW)

        self.assertEqual(report["appointments_expired"], 1)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM appointment").fetchone()[0], 0)

    def test_confirmed_appointment_inside_six_months_is_kept(self) -> None:
        slot = _slot(self.conn, self.hospital, _iso(100), taken=1)
        patient = _patient(self.conn, "RET-04", _old(100))
        _appointment(self.conn, patient, slot, "CONFIRMED", "RDS-NEAR01", _old(95))

        report = retention.purge(self.conn, now=NOW)

        self.assertEqual(report["appointments_expired"], 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM appointment").fetchone()[0], 1)

    def test_future_appointment_is_never_purged(self) -> None:
        slot = _slot(self.conn, self.hospital, _iso(-30), taken=1)  # 30 days ahead
        patient = _patient(self.conn, "RET-05", _old(2))
        _appointment(self.conn, patient, slot, "CONFIRMED", "RDS-FUTR01", _old(2))

        report = retention.purge(self.conn, now=NOW)

        self.assertEqual(report["appointments_expired"], 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM appointment").fetchone()[0], 1)

    # -- patients without ties: 12 months ----------------------------------
    def test_inactive_patient_without_appointments_is_deleted(self) -> None:
        _patient(self.conn, "RET-06", _old(400))

        report = retention.purge(self.conn, now=NOW)

        self.assertEqual(report["patients_inactive"], 1)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM patient").fetchone()[0], 0)

    def test_patient_with_recent_appointment_is_kept(self) -> None:
        slot = _slot(self.conn, self.hospital, _iso(10), taken=1)
        patient = _patient(self.conn, "RET-07", _old(400))
        _appointment(self.conn, patient, slot, "CONFIRMED", "RDS-LIVE01", _old(10))

        report = retention.purge(self.conn, now=NOW)

        self.assertEqual(report["patients_inactive"], 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM patient").fetchone()[0], 1)

    # -- audit log: 12 months ----------------------------------------------
    def test_old_audit_entries_are_removed_and_recent_ones_kept(self) -> None:
        for days in (400, 30):
            self.conn.execute(
                "INSERT INTO audit_log (ts, actor, action, target) VALUES (?, 'test', 'X', 'y')",
                (_old(days),),
            )

        report = retention.purge(self.conn, now=NOW)

        self.assertEqual(report["audit_entries"], 1)
        remaining = self.conn.execute(
            "SELECT COUNT(*) FROM audit_log WHERE action = 'X'"
        ).fetchone()[0]
        self.assertEqual(remaining, 1, "the recent entry stays, the old one goes")

    # -- operational guarantees --------------------------------------------
    def test_dry_run_changes_nothing(self) -> None:
        slot = _slot(self.conn, self.hospital, _iso(60), taken=1)
        patient = _patient(self.conn, "RET-08", _old(10))
        _appointment(self.conn, patient, slot, "CANCELLED", "RDS-DRY001", _old(45))
        before = (
            self.conn.execute("SELECT COUNT(*) FROM appointment").fetchone()[0],
            self.conn.execute("SELECT COUNT(*) FROM patient").fetchone()[0],
            self.conn.execute("SELECT taken FROM slot WHERE id = ?", (slot,)).fetchone()[0],
        )

        report = retention.purge(self.conn, now=NOW, dry_run=True)

        after = (
            self.conn.execute("SELECT COUNT(*) FROM appointment").fetchone()[0],
            self.conn.execute("SELECT COUNT(*) FROM patient").fetchone()[0],
            self.conn.execute("SELECT taken FROM slot WHERE id = ?", (slot,)).fetchone()[0],
        )
        self.assertTrue(report["dry_run"])
        self.assertEqual(report["appointments_cancelled"], 1, "the report still counts")
        self.assertEqual(before, after, "a dry run must not write anything")

    def test_purge_is_audited_and_idempotent(self) -> None:
        slot = _slot(self.conn, self.hospital, _iso(60), taken=1)
        patient = _patient(self.conn, "RET-09", _old(10))
        _appointment(self.conn, patient, slot, "CANCELLED", "RDS-IDM001", _old(45))

        first = retention.purge(self.conn, now=NOW)
        second = retention.purge(self.conn, now=NOW)

        self.assertEqual(first["appointments_cancelled"], 1)
        self.assertEqual(second["appointments_cancelled"], 0, "the second run has nothing to do")
        entries = self.conn.execute(
            "SELECT COUNT(*) FROM audit_log WHERE action = ?", (audit.RETENTION_PURGED,)
        ).fetchone()[0]
        self.assertEqual(entries, 2, "every purge run leaves a trace")

    def test_invariants_hold_after_purge(self) -> None:
        slot = _slot(self.conn, self.hospital, _iso(200), taken=1)
        patient = _patient(self.conn, "RET-10", _old(210))
        _appointment(self.conn, patient, slot, "CONFIRMED", "RDS-INV001", _old(205))

        retention.purge(self.conn, now=NOW)

        self.assertEqual(db.verify_invariants(self.conn), [])

    def test_cutoffs_are_the_documented_periods(self) -> None:
        cutoffs = retention.policy(NOW)
        self.assertTrue(cutoffs["cancelled_before"].startswith("2026-10-26"))
        self.assertTrue(cutoffs["confirmed_before"].startswith("2026-05-29"))
        self.assertTrue(cutoffs["inactive_patient_before"].startswith("2025-11-25"))
        self.assertTrue(cutoffs["audit_before"].startswith("2025-11-25"))


if __name__ == "__main__":
    unittest.main()
