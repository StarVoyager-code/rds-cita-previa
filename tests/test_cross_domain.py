"""Cross-domain regression: swap the implementations, the flow must not notice.

This is the test that turns "three decoupled domains" from a claim into a
property. It replaces D2 and D3 through the environment variables the real
system uses, then runs the same user flow:

  * the flow completes and produces a confirmed appointment;
  * the insurer name shown to the patient is the one the *current* D2 reports,
    not a hard-coded string;
  * the candidate list shrinks to one and D1 copes (no assumption of "5 slots");
  * the alternate classes satisfy the contracts structurally (Protocol check);
  * removing the override restores the reference behaviour.
"""

from __future__ import annotations

import datetime as dt
import os
import random
import unittest
from typing import Any

import seed as seed_module
from app import db
from app.services import booking
from contracts import implementations
from contracts.insurance_v1 import InsuranceProvider
from contracts.scheduling_v1 import HospitalDirectory

from tests import fake_domains
from tests.helpers import fresh_db

OVERRIDES = {
    "RDS_IMPL_INSURANCE": "tests.fake_domains:build_insurance",
    "RDS_IMPL_SCHEDULING": "tests.fake_domains:build_scheduling",
}


def _intake(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "alias": "Swap-01",
        "birth_year": 1990,
        "city": "Madrid",
        "insurance": "ALFA-1001",
        "specialty": "Cardiología",
        "window_days": 7,
    }
    payload.update(overrides)
    return payload


class AlternateImplementationTest(unittest.TestCase):
    def setUp(self) -> None:
        self._saved = {key: os.environ.get(key) for key in OVERRIDES}
        for key, value in OVERRIDES.items():
            os.environ[key] = value
        implementations.reset()
        self.addCleanup(self._restore)
        self._ctx = fresh_db()
        self.conn, _path = self._ctx.__enter__()
        self.addCleanup(lambda: self._ctx.__exit__(None, None, None))
        seed_module.seed(self.conn, dt.date.today(), random.Random(42))

    def _restore(self) -> None:
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        implementations.reset()

    # -- the registry actually picked the alternates up --------------------
    def test_registry_resolves_the_override(self) -> None:
        insurance = implementations.insurance_provider(self.conn)
        scheduling = implementations.hospital_directory(self.conn)
        self.assertIsInstance(insurance, fake_domains.RenamedInsurer)
        self.assertIsInstance(scheduling, fake_domains.SingleSlotDirectory)

    # -- structural conformance, not inheritance ---------------------------
    def test_alternates_satisfy_the_contracts_structurally(self) -> None:
        insurance = implementations.insurance_provider(self.conn)
        scheduling = implementations.hospital_directory(self.conn)
        self.assertIsInstance(insurance, InsuranceProvider)
        self.assertIsInstance(scheduling, HospitalDirectory)

    # -- the flow keeps working --------------------------------------------
    def test_flow_completes_with_alternate_implementations(self) -> None:
        match = booking.match(self.conn, _intake())

        self.assertEqual(match["eligibility"]["provider"], fake_domains.FAKE_PROVIDER)
        self.assertEqual(len(match["candidates"]), 1, "the wrapper offers exactly one")

        candidate = match["candidates"][0]
        result = booking.book(self.conn, _intake(), candidate["slot_ref"])
        appointment = result["appointment"]

        self.assertEqual(appointment["status"], "CONFIRMED")
        self.assertTrue(appointment["code"].startswith("RDS-"))
        self.assertEqual(appointment["hospital_name"], candidate["hospital_name"])
        self.assertEqual(appointment["start_at"], candidate["start_at"])

        fetched = booking.get_appointment(self.conn, appointment["code"], result["access_token"])
        self.assertEqual(fetched["code"], appointment["code"])
        self.assertEqual(db.verify_invariants(self.conn), [])

    def test_d1_shows_the_provider_the_domain_reports(self) -> None:
        """A hard-coded insurer name in D1 would fail here."""
        match = booking.match(self.conn, _intake())
        self.assertNotEqual(match["eligibility"]["provider"], "Seguros Ficticios Alfa")
        self.assertEqual(match["eligibility"]["provider"], fake_domains.FAKE_PROVIDER)

    def test_cancellation_works_through_the_alternate_directory(self) -> None:
        match = booking.match(self.conn, _intake())
        slot_ref = match["candidates"][0]["slot_ref"]
        booked = booking.book(self.conn, _intake(), slot_ref)

        cancelled = booking.cancel_appointment(
            self.conn, booked["appointment"]["code"], booked["access_token"]
        )
        self.assertEqual(cancelled["status"], "CANCELLED")
        self.assertEqual(
            self.conn.execute("SELECT taken FROM slot WHERE id = ?", (int(slot_ref),)).fetchone()[0],
            0,
            "cancel must free the slot through the contract",
        )

    # -- and removing the override restores the reference -------------------
    def test_reverting_the_override_restores_reference_behaviour(self) -> None:
        for key in OVERRIDES:
            os.environ.pop(key, None)
        implementations.reset()

        match = booking.match(self.conn, _intake(alias="Back-01"))
        self.assertEqual(match["eligibility"]["provider"], "Seguros Ficticios Alfa")
        self.assertGreater(len(match["candidates"]), 1)
        self.assertNotIsInstance(
            implementations.hospital_directory(self.conn), fake_domains.SingleSlotDirectory
        )


if __name__ == "__main__":
    unittest.main()
