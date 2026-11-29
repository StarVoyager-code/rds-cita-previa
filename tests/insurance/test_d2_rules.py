"""Tests for the D2 rules that go beyond contracts/insurance_v1.py.

The frozen contract (tests/contracts/test_insurance_contract.py) fixes the
minimum. This file covers what D2 added: waiting period, authorisation per
specialty with an expiry date, the evaluation order and the demo data.

    python -m unittest tests.insurance.test_d2_rules -v
"""

from __future__ import annotations

import datetime as dt
import hashlib
import random
import sqlite3
import unittest
from pathlib import Path

import seed as seed_module
from app import db, security
from app.services import booking
from app.services.insurance import demo as d2
from app.services.insurance import demo_data
from contracts import implementations
from contracts.insurance_v1 import EligibilityRequest

from tests.helpers import fresh_db

AS_OF = dt.date(2026, 12, 1)
DAY = dt.timedelta(days=1)


def _digest(label: str) -> str:
    return hashlib.sha256(label.encode("utf-8")).hexdigest()


def _add_policy(
    conn: sqlite3.Connection,
    label: str,
    status: str = "ACTIVE",
    coverage: str = '["*"]',
    requires_authorization: int = 0,
) -> str:
    digest = _digest(label)
    conn.execute(
        """
        INSERT INTO policy (patient_id, policy_hash, provider, status, coverage,
                            requires_authorization, holder_ref, created_at)
        VALUES (NULL, ?, 'Seguros Ficticios Alfa', ?, ?, ?, 'REF-TEST', '2026-11-25T10:00')
        """,
        (digest, status, coverage, requires_authorization),
    )
    return digest


class _D2Case(unittest.TestCase):
    """Fresh database, D2 implementation built directly, evaluation date AS_OF."""

    def setUp(self) -> None:
        implementations.reset()
        self._ctx = fresh_db()
        self.conn, self.path = self._ctx.__enter__()
        self.addCleanup(lambda: self._ctx.__exit__(None, None, None))
        self.addCleanup(implementations.reset)
        self.impl = d2.build(self.conn)
        d2.set_evaluation_date(self.conn, AS_OF)

    def verify(self, digest: str, specialty: str = "Cardiología"):
        return self.impl.verify(EligibilityRequest(digest, specialty))


class WaitingPeriodTest(_D2Case):
    def test_policy_in_waiting_period_is_not_active(self) -> None:
        digest = _add_policy(self.conn, "waiting")
        d2.set_waiting_period(self.conn, digest, AS_OF + DAY)
        result = self.verify(digest)
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, "POLICY_NOT_ACTIVE")
        self.assertEqual(result.provider, "Seguros Ficticios Alfa")

    def test_first_covered_day_is_covered(self) -> None:
        digest = _add_policy(self.conn, "boundary")
        d2.set_waiting_period(self.conn, digest, AS_OF)
        self.assertTrue(self.verify(digest).ok)

    def test_finished_waiting_period_allows_booking(self) -> None:
        digest = _add_policy(self.conn, "finished")
        d2.set_waiting_period(self.conn, digest, AS_OF - 10 * DAY)
        self.assertTrue(self.verify(digest).ok)


class AuthorizationTest(_D2Case):
    def test_valid_authorisation_for_the_specialty_allows_booking(self) -> None:
        digest = _add_policy(self.conn, "auth-ok", requires_authorization=1)
        d2.grant_authorization(self.conn, digest, "Cardiología", AS_OF + 30 * DAY)
        result = self.verify(digest)
        self.assertTrue(result.ok)
        self.assertIsNone(result.reason)
        self.assertTrue(result.requires_authorization, "still describes the policy")

    def test_authorisation_for_another_specialty_does_not_count(self) -> None:
        digest = _add_policy(self.conn, "auth-other", requires_authorization=1)
        d2.grant_authorization(self.conn, digest, "Dermatología", AS_OF + 30 * DAY)
        result = self.verify(digest, "Cardiología")
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, "AUTH_REQUIRED")

    def test_expired_authorisation_is_ignored(self) -> None:
        digest = _add_policy(self.conn, "auth-expired", requires_authorization=1)
        d2.grant_authorization(self.conn, digest, "Cardiología", AS_OF - DAY)
        self.assertEqual(self.verify(digest).reason, "AUTH_REQUIRED")

    def test_authorisation_is_valid_on_its_last_day(self) -> None:
        digest = _add_policy(self.conn, "auth-last-day", requires_authorization=1)
        d2.grant_authorization(self.conn, digest, "Cardiología", AS_OF)
        self.assertTrue(self.verify(digest).ok)


class EvaluationOrderTest(_D2Case):
    def test_waiting_period_is_reported_before_coverage(self) -> None:
        digest = _add_policy(self.conn, "order-1", coverage='["Dermatología"]')
        d2.set_waiting_period(self.conn, digest, AS_OF + DAY)
        self.assertEqual(self.verify(digest, "Cardiología").reason, "POLICY_NOT_ACTIVE")

    def test_uncovered_specialty_is_reported_before_missing_authorisation(self) -> None:
        digest = _add_policy(
            self.conn, "order-2", coverage='["Dermatología"]', requires_authorization=1
        )
        self.assertEqual(self.verify(digest, "Cardiología").reason, "SPECIALTY_NOT_COVERED")


class DeterminismTest(_D2Case):
    def test_rules_follow_the_stored_date_not_the_clock(self) -> None:
        digest = _add_policy(self.conn, "clock")
        d2.set_waiting_period(self.conn, digest, AS_OF + 5 * DAY)
        self.assertFalse(self.verify(digest).ok)
        d2.set_evaluation_date(self.conn, AS_OF + 5 * DAY)
        self.assertTrue(self.verify(digest).ok)
        self.assertEqual(self.verify(digest), self.verify(digest))

    def test_missing_evaluation_date_is_conservative(self) -> None:
        waiting = _add_policy(self.conn, "no-date-waiting")
        d2.set_waiting_period(self.conn, waiting, AS_OF - 365 * DAY)
        authorised = _add_policy(self.conn, "no-date-auth", requires_authorization=1)
        d2.grant_authorization(self.conn, authorised, "Cardiología", AS_OF + 365 * DAY)
        self.conn.execute("DELETE FROM d2_settings")
        self.assertEqual(self.verify(waiting).reason, "POLICY_NOT_ACTIVE")
        self.assertEqual(self.verify(authorised).reason, "AUTH_REQUIRED")

    def test_policy_without_d2_rows_needs_no_date(self) -> None:
        digest = _add_policy(self.conn, "plain")
        self.conn.execute("DELETE FROM d2_settings")
        self.assertTrue(self.verify(digest).ok)


class SchemaTest(_D2Case):
    def test_build_is_idempotent(self) -> None:
        d2.build(self.conn)
        tables = {
            row["name"]
            for row in self.conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        self.assertTrue({"d2_settings", "d2_waiting_period", "d2_authorization"} <= tables)

    def test_deleting_a_policy_removes_its_d2_rows(self) -> None:
        digest = _add_policy(self.conn, "cascade", requires_authorization=1)
        d2.set_waiting_period(self.conn, digest, AS_OF)
        d2.grant_authorization(self.conn, digest, "Cardiología", AS_OF)
        self.conn.execute("DELETE FROM policy WHERE policy_hash = ?", (digest,))
        for table in ("d2_waiting_period", "d2_authorization"):
            count = self.conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"]
            self.assertEqual(count, 0, table)

    def test_schema_rejects_malformed_dates(self) -> None:
        digest = _add_policy(self.conn, "bad-date")
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(
                "INSERT INTO d2_waiting_period (policy_hash, covered_from) VALUES (?, 'mañana')",
                (digest,),
            )

    def test_ruleset_version_is_reported(self) -> None:
        digest = _add_policy(self.conn, "version")
        self.assertEqual(self.verify(digest).ruleset_version, d2.RULESET_VERSION)
        self.assertEqual(self.impl.health().ruleset_version, "2.0.0")


class DemoDataTest(unittest.TestCase):
    """Seeded database + D2 demo data, as in the live demo."""

    def setUp(self) -> None:
        implementations.reset()
        self._ctx = fresh_db()
        self.conn, self.path = self._ctx.__enter__()
        self.addCleanup(lambda: self._ctx.__exit__(None, None, None))
        self.addCleanup(implementations.reset)
        self.today = dt.date.today()
        seed_module.seed(self.conn, self.today, random.Random(42))
        demo_data.load(self.conn, self.today, security.hash_insurance)
        self.impl = implementations.insurance_provider(self.conn)  # the registered default

    def check(self, number: str, specialty: str):
        return self.impl.verify(EligibilityRequest(security.hash_insurance(number), specialty))

    def test_registry_uses_the_d2_implementation(self) -> None:
        self.assertIsInstance(self.impl, d2.D2InsuranceProvider)

    def test_demo_cases(self) -> None:
        self.assertEqual(self.check("ALFA-1003", "Cardiología").reason, "POLICY_NOT_ACTIVE")
        self.assertTrue(self.check("BETA-2001", "Dermatología").ok)
        self.assertEqual(self.check("BETA-2001", "Traumatología").reason, "AUTH_REQUIRED")
        self.assertEqual(self.check("BETA-2001", "Cardiología").reason, "AUTH_REQUIRED")

    def test_seeded_demo_policies_keep_their_outcome(self) -> None:
        self.assertTrue(self.check("ALFA-1001", "Cardiología").ok)
        self.assertEqual(self.check("ALFA-1002", "Cardiología").reason, "SPECIALTY_NOT_COVERED")
        self.assertEqual(self.check("BETA-2002", "Cardiología").reason, "POLICY_NOT_ACTIVE")
        self.assertEqual(self.check("GAMMA-3002", "Cardiología").reason, "POLICY_NOT_ACTIVE")
        self.assertTrue(self.check("GAMMA-3001", "Rehabilitación").ok)

    def test_authorised_specialty_reaches_the_slot_search(self) -> None:
        result = booking.match(
            self.conn,
            {
                "alias": "Lince-D2",
                "birth_year": 1990,
                "city": "Madrid",
                "insurance": "BETA-2001",
                "specialty": "Dermatología",
                "window_days": 7,
            },
        )
        self.assertTrue(result["candidates"])
        self.assertTrue(result["eligibility"]["requires_authorization"])

    def test_load_is_idempotent(self) -> None:
        def counts() -> tuple[int, ...]:
            return tuple(
                self.conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"]
                for table in ("policy", "d2_waiting_period", "d2_authorization")
            )

        before = counts()
        stats = demo_data.load(self.conn, self.today, security.hash_insurance)
        self.assertEqual(stats["policies_added"], 0)
        self.assertEqual(counts(), before)

    def test_demo_data_adds_no_personal_data_and_no_clear_text_number(self) -> None:
        # Only what D2 adds is checked here; the policies written by seed.py are
        # covered by D1's own tests.
        d2_tables = ("d2_settings", "d2_waiting_period", "d2_authorization")
        self.assertEqual(db.pii_report(self.conn, tables=d2_tables), [])
        row = self.conn.execute(
            "SELECT holder_ref FROM policy WHERE policy_hash = ?",
            (security.hash_insurance(demo_data.WAITING_POLICY),),
        ).fetchone()
        for label, pattern in db.PII_PATTERNS.items():
            self.assertIsNone(pattern.search(row["holder_ref"]), label)
        self.assertEqual(db.verify_invariants(self.conn), [])
        self.conn.execute("PRAGMA wal_checkpoint(FULL)")
        haystack = Path(self.path).read_bytes()
        self.assertNotIn(demo_data.WAITING_POLICY.encode(), haystack)

    def test_load_requires_the_seeded_policies(self) -> None:
        with fresh_db() as (empty, _path):
            with self.assertRaises(RuntimeError):
                demo_data.load(empty, self.today, security.hash_insurance)


if __name__ == "__main__":
    unittest.main()
