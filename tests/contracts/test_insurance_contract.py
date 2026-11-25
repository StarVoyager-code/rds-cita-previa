"""Contract tests for D2 (insurance eligibility).

These are the specification, not a smoke test: whoever implements D2 must make
this file pass unchanged, and may then add tests of its own. If the module
under test is missing, the suite *skips* (visible in the report) instead of
failing - a domain that has not started yet is not a broken build.

Run directly:

    python -m unittest tests.contracts.test_insurance_contract -v
"""

from __future__ import annotations

import hashlib
import sqlite3
import unittest

from contracts import implementations
from contracts.errors import DomainError
from contracts.insurance_v1 import VERSION, EligibilityRequest

from tests.helpers import fresh_db


def _digest(label: str) -> str:
    return hashlib.sha256(label.encode("utf-8")).hexdigest()


def _add_policy(
    conn: sqlite3.Connection,
    label: str,
    status: str = "ACTIVE",
    coverage: str = '["*"]',
    requires_authorization: int = 0,
    provider: str = "Seguros Ficticios Alfa",
) -> str:
    digest = _digest(label)
    conn.execute(
        """
        INSERT INTO policy (patient_id, policy_hash, provider, status, coverage,
                            requires_authorization, holder_ref, created_at)
        VALUES (NULL, ?, ?, ?, ?, ?, 'REF-TEST', '2026-11-25T10:00')
        """,
        (digest, provider, status, coverage, requires_authorization),
    )
    return digest


class InsuranceProviderContract(unittest.TestCase):
    """One test per clause of contracts/insurance_v1.py."""

    def setUp(self) -> None:
        implementations.reset()
        self._ctx = fresh_db()
        self.conn, _path = self._ctx.__enter__()
        self.addCleanup(lambda: self._ctx.__exit__(None, None, None))
        try:
            self.impl = implementations.insurance_provider(self.conn)
        except NotImplementedError as exc:
            self.skipTest(str(exc))

    # -- happy path ---------------------------------------------------------
    def test_active_policy_covers_any_specialty(self) -> None:
        digest = _add_policy(self.conn, "any")
        result = self.impl.verify(EligibilityRequest(digest, "Cardiología"))
        self.assertTrue(result.ok)
        self.assertIsNone(result.reason)
        self.assertEqual(result.provider, "Seguros Ficticios Alfa")
        self.assertIn("*", result.coverage)
        self.assertFalse(result.requires_authorization)
        self.assertTrue(result.ruleset_version, "ruleset version must be reported")

    def test_narrow_coverage_accepts_a_covered_specialty(self) -> None:
        digest = _add_policy(self.conn, "narrow", coverage='["Dermatología"]')
        result = self.impl.verify(EligibilityRequest(digest, "Dermatología"))
        self.assertTrue(result.ok)

    # -- rejection paths ----------------------------------------------------
    def test_unknown_policy_is_a_normal_rejection(self) -> None:
        result = self.impl.verify(EligibilityRequest(_digest("nope"), "Cardiología"))
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, "UNKNOWN_POLICY")

    def test_expired_policy_is_rejected(self) -> None:
        digest = _add_policy(self.conn, "expired", status="EXPIRED")
        result = self.impl.verify(EligibilityRequest(digest, "Cardiología"))
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, "POLICY_NOT_ACTIVE")

    def test_suspended_policy_is_rejected(self) -> None:
        digest = _add_policy(self.conn, "suspended", status="SUSPENDED")
        result = self.impl.verify(EligibilityRequest(digest, "Cardiología"))
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, "POLICY_NOT_ACTIVE")

    def test_authorisation_is_required_but_not_a_hard_failure(self) -> None:
        digest = _add_policy(self.conn, "auth", requires_authorization=1)
        result = self.impl.verify(EligibilityRequest(digest, "Cardiología"))
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, "AUTH_REQUIRED")
        self.assertTrue(result.requires_authorization)

    def test_uncovered_specialty_is_rejected(self) -> None:
        digest = _add_policy(self.conn, "narrow2", coverage='["Dermatología"]')
        result = self.impl.verify(EligibilityRequest(digest, "Cardiología"))
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, "SPECIALTY_NOT_COVERED")

    # -- contract hygiene ---------------------------------------------------
    def test_result_is_deterministic(self) -> None:
        digest = _add_policy(self.conn, "deterministic")
        request = EligibilityRequest(digest, "Cardiología")
        self.assertEqual(self.impl.verify(request), self.impl.verify(request))

    def test_result_never_echoes_the_policy_hash(self) -> None:
        digest = _add_policy(self.conn, "echo")
        result = self.impl.verify(EligibilityRequest(digest, "Cardiología"))
        self.assertNotIn(digest, repr(result), "a digest is not a display value")

    def test_malformed_digest_raises_domain_error(self) -> None:
        with self.assertRaises(DomainError):
            self.impl.verify(EligibilityRequest("not-a-digest", "Cardiología"))

    def test_contract_version_is_declared(self) -> None:
        self.assertEqual(VERSION, "1.0")
        _add_policy(self.conn, "health")
        health = self.impl.health()
        self.assertTrue(health.version.startswith("1."))
        self.assertTrue(health.impl)
        self.assertEqual(health.policies, 1, "health() must report the real row count")


if __name__ == "__main__":
    unittest.main()
