"""Acceptance tests for the data model (deliverable D+2).

They lock in the promises made in BRIEF.md section 6 and 7:
  * the patient table cannot hold personal identifiers;
  * insurance numbers are stored as keyed digests only;
  * the storage layer refuses double bookings by itself;
  * the seed dataset is self-consistent and contains no PII.
"""

from __future__ import annotations

import datetime as dt
import random
import sqlite3
import unittest
from pathlib import Path

import seed as seed_module
from app import db

from tests.helpers import add_hospital, add_patient, add_slot, fresh_db

REFERENCE_DATE = dt.date(2026, 11, 25)


class PatientSchemaTest(unittest.TestCase):
    def test_patient_table_has_no_personal_identifier_columns(self) -> None:
        with fresh_db() as (conn, _path):
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(patient)")}

        forbidden = {
            "name", "surname", "full_name", "first_name", "last_name",
            "phone", "telephone", "email", "address", "dni", "nif", "ssn",
        }
        self.assertEqual(columns & forbidden, set(), "patient table must not hold identifiers")
        self.assertTrue({"alias", "birth_year", "city", "insurance_id_hash"} <= columns)

    def test_alias_is_unique(self) -> None:
        with fresh_db() as (conn, _path):
            add_patient(conn, "TEST-01")
            with self.assertRaises(sqlite3.IntegrityError):
                add_patient(conn, "TEST-01")


class InsuranceHashingTest(unittest.TestCase):
    def test_insurance_number_is_not_stored_in_clear_text(self) -> None:
        numbers = [policy[0] for policy in seed_module.POLICIES]
        with fresh_db() as (conn, path):
            seed_module.seed(conn, REFERENCE_DATE, random.Random(42))
            conn.execute("PRAGMA wal_checkpoint(FULL)")
            haystack = Path(path).read_bytes()

        leaked = [number for number in numbers if number.encode() in haystack]
        self.assertEqual(leaked, [], "insurance numbers must never reach the database file")

    def test_stored_digest_is_keyed_and_stable(self) -> None:
        from app import security

        first = security.hash_insurance("alfa-1001")
        second = security.hash_insurance("ALFA-1001")
        self.assertEqual(first, second, "normalisation must make both spellings equal")
        self.assertEqual(len(first), 64)

    def test_wrong_format_is_rejected_before_touching_the_database(self) -> None:
        from app import security

        for invalid in ("", "abc", "1001", "ALFA-", "ALFA-XX11"):
            with self.assertRaises(security.InvalidInsuranceNumber) as raised:
                security.hash_insurance(invalid)
            # The backend must answer with a code, never with a sentence.
            self.assertEqual(raised.exception.code, "INVALID_POLICY_FORMAT")
            self.assertEqual(str(raised.exception), "INVALID_POLICY_FORMAT")


class StorageConstraintsTest(unittest.TestCase):
    def test_duplicate_slot_is_rejected(self) -> None:
        with fresh_db() as (conn, _path):
            hospital_id = add_hospital(conn)
            add_slot(conn, hospital_id)
            with self.assertRaises(sqlite3.IntegrityError):
                add_slot(conn, hospital_id)  # same hospital/specialty/start_at

    def test_only_one_confirmed_appointment_per_slot(self) -> None:
        with fresh_db() as (conn, _path):
            hospital_id = add_hospital(conn)
            slot_id = add_slot(conn, hospital_id)
            patient_a = add_patient(conn, "TEST-01")
            patient_b = add_patient(conn, "TEST-02")
            conn.execute(
                "INSERT INTO appointment (patient_id, slot_id, status, confirmation_code,"
                " created_at, updated_at) VALUES (?, ?, 'CONFIRMED', 'RDS-AAAAAA',"
                " '2026-11-25T10:00', '2026-11-25T10:00')",
                (patient_a, slot_id),
            )
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO appointment (patient_id, slot_id, status, confirmation_code,"
                    " created_at, updated_at) VALUES (?, ?, 'CONFIRMED', 'RDS-BBBBBB',"
                    " '2026-11-25T10:01', '2026-11-25T10:01')",
                    (patient_b, slot_id),
                )

    def test_cancelled_appointment_frees_the_slot(self) -> None:
        with fresh_db() as (conn, _path):
            hospital_id = add_hospital(conn)
            slot_id = add_slot(conn, hospital_id)
            patient_a = add_patient(conn, "TEST-01")
            patient_b = add_patient(conn, "TEST-02")
            conn.execute(
                "INSERT INTO appointment (patient_id, slot_id, status, confirmation_code,"
                " created_at, updated_at) VALUES (?, ?, 'CANCELLED', 'RDS-AAAAAA',"
                " '2026-11-25T10:00', '2026-11-25T10:00')",
                (patient_a, slot_id),
            )
            conn.execute(
                "INSERT INTO appointment (patient_id, slot_id, status, confirmation_code,"
                " created_at, updated_at) VALUES (?, ?, 'CONFIRMED', 'RDS-BBBBBB',"
                " '2026-11-25T10:01', '2026-11-25T10:01')",
                (patient_b, slot_id),
            )
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM appointment").fetchone()[0], 2)

    def test_audit_log_survives_patient_deletion(self) -> None:
        with fresh_db() as (conn, _path):
            patient_id = add_patient(conn, "TEST-03")
            conn.execute(
                "INSERT INTO audit_log (ts, actor, action, target, subject_ref)"
                " VALUES ('2026-11-25T10:00', 'test', 'PATIENT_CREATED', ?, ?)",
                (f"patient:{patient_id}", f"patient:{patient_id}"),
            )
            conn.execute("DELETE FROM patient WHERE id = ?", (patient_id,))
            remaining = conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]
        self.assertEqual(remaining, 1, "audit trail must outlive the patient record")


class SeedDatasetTest(unittest.TestCase):
    def test_seed_is_consistent_and_pii_free(self) -> None:
        with fresh_db() as (conn, _path):
            result = seed_module.seed(conn, REFERENCE_DATE, random.Random(42))
            stats = result.stats

            self.assertGreaterEqual(stats["hospitals"], 6)
            self.assertGreater(stats["slots"], 100)
            self.assertGreaterEqual(stats["policies"], 6)
            self.assertEqual(db.verify_invariants(conn), [])
            self.assertEqual(db.pii_report(conn), [])

    def test_seed_covers_every_failure_path(self) -> None:
        with fresh_db() as (conn, _path):
            seed_module.seed(conn, REFERENCE_DATE, random.Random(42))

            statuses = {
                row["status"]
                for row in conn.execute("SELECT status FROM policy")
            }
            self.assertTrue({"ACTIVE", "EXPIRED", "SUSPENDED"} <= statuses)

            needs_auth = conn.execute(
                "SELECT COUNT(*) FROM policy WHERE requires_authorization = 1"
            ).fetchone()[0]
            self.assertGreaterEqual(needs_auth, 1)

            restrictive = conn.execute(
                "SELECT COUNT(*) FROM hospital WHERE accepted_providers IS NOT NULL"
            ).fetchone()[0]
            self.assertGreaterEqual(restrictive, 1, "need a hospital that refuses an insurer")

            far_slots = conn.execute(
                "SELECT COUNT(*) FROM slot WHERE specialty = ? AND start_at > ?",
                (seed_module.GENETIC_SPECIALTY, "2026-12-04T00:00"),
            ).fetchone()[0]
            self.assertGreaterEqual(far_slots, 1, "need a specialty with no near-term slots")

    def test_seed_is_deterministic(self) -> None:
        runs = []
        for _ in range(2):
            with fresh_db() as (conn, _path):
                seed_module.seed(conn, REFERENCE_DATE, random.Random(42))
                runs.append(
                    conn.execute(
                        "SELECT hospital_id, specialty, start_at FROM slot "
                        "ORDER BY hospital_id, specialty, start_at"
                    ).fetchall()
                )
        self.assertEqual([tuple(row) for row in runs[0]], [tuple(row) for row in runs[1]])


if __name__ == "__main__":
    unittest.main()
