"""Regression tests for the D1 fixes of 2026-12-08.

    python -m unittest tests.test_robustness -v
"""

from __future__ import annotations

import datetime as dt
import hashlib
import sqlite3
import unittest

import seed as seed_module
from app import db, security
from app.services import booking

from tests.helpers import add_patient, fresh_db


class HolderRefTest(unittest.TestCase):
    """seed.py failed at random: holder_ref could contain nine digits in a row."""

    def test_holder_ref_never_looks_like_personal_data(self) -> None:
        for i in range(5000):
            digest = hashlib.sha256(f"key-{i}".encode()).hexdigest()
            ref = seed_module.holder_ref(digest)
            for label, pattern in db.PII_PATTERNS.items():
                self.assertIsNone(pattern.search(ref), f"{ref} looks like a {label}")

    def test_the_old_ten_characters_did_fail(self) -> None:
        # Documents why the length changed: this digest gave "REF-5565026600".
        ten = "REF-" + "5565026600"
        self.assertIsNotNone(db.PII_PATTERNS["phone"].search(ten))
        self.assertIsNone(db.PII_PATTERNS["phone"].search(seed_module.holder_ref("5565026600" + "0" * 54)))


class BirthYearTest(unittest.TestCase):
    """The upper bound is the current year, not a constant 2026."""

    PAYLOAD = {
        "alias": "Lince-01", "birth_year": 2027, "city": "Madrid",
        "specialty": "Cardiología", "insurance": "ALFA-1001", "window_days": 7,
    }

    def test_next_years_birth_is_valid_next_year(self) -> None:
        intake = booking.parse_intake(dict(self.PAYLOAD), today=dt.date(2027, 3, 1))
        self.assertEqual(intake.birth_year, 2027)

    def test_future_year_is_still_refused(self) -> None:
        from contracts.errors import DomainError

        with self.assertRaises(DomainError) as raised:
            booking.parse_intake(dict(self.PAYLOAD), today=dt.date(2026, 12, 8))
        self.assertEqual(raised.exception.params["field"], "birth_year")

    def test_database_does_not_hard_code_the_year(self) -> None:
        with fresh_db() as (conn, _path):
            patient = add_patient(conn, "LATE-01")
            conn.execute("UPDATE patient SET birth_year = 2027 WHERE id = ?", (patient,))
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("UPDATE patient SET birth_year = 1899 WHERE id = ?", (patient,))


class InsuranceSpacingTest(unittest.TestCase):
    """'ALFA 1001' (a gap instead of the hyphen) is the same policy."""

    def test_space_instead_of_hyphen_is_accepted(self) -> None:
        reference = security.hash_insurance("ALFA-1001")
        for spelling in ("ALFA 1001", "alfa 1001", "ALFA  1001", " alfa - 1001 ", "ALFA\u00a01001"):
            self.assertEqual(security.hash_insurance(spelling), reference, spelling)
        self.assertEqual(security.last4("ALFA 1001"), "1001")

    def test_other_wrong_shapes_are_still_rejected(self) -> None:
        for invalid in ("ALFA1001", "AL FA 1001", "ALFA 10", "1001 ALFA", "A 1001"):
            with self.assertRaises(security.InvalidInsuranceNumber, msg=invalid):
                security.hash_insurance(invalid)


if __name__ == "__main__":
    unittest.main()
