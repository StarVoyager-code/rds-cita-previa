"""End-to-end tests for the D1 flow (BRIEF sections 4, 5 and 10).

These call the service layer directly - no HTTP - so a failure points at the
rule that broke, not at the transport. The happy path, every failure path and
the right to erasure are covered here; `tests/test_web.py` covers the HTTP
shell separately.

Fixture data comes from `seed.py` (deterministic), so the insurance numbers and
the demo hospital names used below are the ones the demo script will use.
"""

from __future__ import annotations

import datetime as dt
import random
import unittest

import seed as seed_module
from app import audit, db
from app.services import booking
from contracts import implementations
from contracts.errors import DomainError

from tests.helpers import fresh_db

# The single form, exactly as the browser sends it.
INTAKE = {
    "alias": "Lince-01",
    "birth_year": 1990,
    "city": "Madrid",
    "insurance": "ALFA-1001",
    "specialty": "Cardiología",
    "window_days": 7,
}


def intake(**overrides: object) -> dict[str, object]:
    payload = dict(INTAKE)
    payload.update(overrides)
    return payload


class FlowTest(unittest.TestCase):
    def setUp(self) -> None:
        implementations.reset()
        self._ctx = fresh_db()
        self.conn, _path = self._ctx.__enter__()
        self.addCleanup(lambda: self._ctx.__exit__(None, None, None))
        self.addCleanup(implementations.reset)
        seed_module.seed(self.conn, dt.date.today(), random.Random(42))

    # -- happy path ---------------------------------------------------------
    def test_one_form_ends_in_a_confirmed_appointment(self) -> None:
        match = booking.match(self.conn, intake())
        self.assertTrue(match["candidates"])
        self.assertEqual(match["eligibility"]["provider"], "Seguros Ficticios Alfa")

        candidate = match["candidates"][0]
        result = booking.book(self.conn, intake(), candidate["slot_ref"])

        appointment = result["appointment"]
        self.assertTrue(appointment["code"].startswith("RDS-"))
        self.assertEqual(appointment["status"], "CONFIRMED")
        self.assertEqual(appointment["hospital_name"], candidate["hospital_name"])
        self.assertTrue(result["access_token"])

        fetched = booking.get_appointment(self.conn, appointment["code"], result["access_token"])
        self.assertEqual(fetched["code"], appointment["code"])
        self.assertEqual(fetched["start_at"], candidate["start_at"])

    def test_a_patient_cannot_read_someone_elses_appointment(self) -> None:
        first = booking.match(self.conn, intake(alias="Lince-01"))
        booked = booking.book(self.conn, intake(alias="Lince-01"), first["candidates"][0]["slot_ref"])
        second = booking.match(self.conn, intake(alias="Nutria-02"))
        other = booking.book(self.conn, intake(alias="Nutria-02"), second["candidates"][0]["slot_ref"])

        with self.assertRaises(DomainError) as raised:
            booking.get_appointment(self.conn, booked["appointment"]["code"], other["access_token"])
        self.assertEqual(raised.exception.code, "UNAUTHORIZED")

        denied = self.conn.execute(
            "SELECT COUNT(*) FROM audit_log WHERE action = ?", (audit.ACCESS_DENIED,)
        ).fetchone()[0]
        self.assertGreaterEqual(denied, 1, "probing another patient's code must be audited")

    # -- failure path 1: insurance -----------------------------------------
    def test_unknown_policy_is_refused_with_a_reason(self) -> None:
        with self.assertRaises(DomainError) as raised:
            booking.match(self.conn, intake(insurance="ALFA-9999"))
        self.assertEqual(raised.exception.code, "UNKNOWN_POLICY")
        self.assertEqual(raised.exception.params["last4"], "9999")

    def test_expired_policy_is_refused(self) -> None:
        with self.assertRaises(DomainError) as raised:
            booking.match(self.conn, intake(insurance="BETA-2002"))
        self.assertEqual(raised.exception.code, "POLICY_NOT_ACTIVE")

    def test_suspended_policy_is_refused(self) -> None:
        with self.assertRaises(DomainError) as raised:
            booking.match(self.conn, intake(insurance="GAMMA-3002"))
        self.assertEqual(raised.exception.code, "POLICY_NOT_ACTIVE")

    def test_policy_needing_authorisation_stops_the_flow(self) -> None:
        with self.assertRaises(DomainError) as raised:
            booking.match(self.conn, intake(insurance="BETA-2001"))
        self.assertEqual(raised.exception.code, "AUTH_REQUIRED")
        self.assertEqual(raised.exception.params["provider"], "Mutua Simulada Beta")

    def test_uncovered_specialty_is_refused(self) -> None:
        with self.assertRaises(DomainError) as raised:
            booking.match(self.conn, intake(insurance="ALFA-1002", specialty="Cardiología"))
        self.assertEqual(raised.exception.code, "SPECIALTY_NOT_COVERED")

    def test_malformed_insurance_number_never_reaches_the_database(self) -> None:
        with self.assertRaises(DomainError) as raised:
            booking.match(self.conn, intake(insurance="1234"))
        self.assertEqual(raised.exception.code, "INVALID_POLICY_FORMAT")

    def test_failed_match_stores_nothing_personal(self) -> None:
        before = self.conn.execute("SELECT COUNT(*) FROM patient").fetchone()[0]
        with self.assertRaises(DomainError):
            booking.match(self.conn, intake(insurance="BETA-2002"))
        after = self.conn.execute("SELECT COUNT(*) FROM patient").fetchone()[0]
        self.assertEqual(after, before, "no patient row may survive a rejected attempt")
        stored = self.conn.execute(
            "SELECT COUNT(*) FROM patient WHERE alias = ?", (intake()["alias"],)
        ).fetchone()[0]
        self.assertEqual(stored, 0)

    # -- failure path 2: no slots ------------------------------------------
    def test_no_slots_in_the_window_is_explained(self) -> None:
        # Genética Clínica only has slots 11-13 days out in the seed data.
        with self.assertRaises(DomainError) as raised:
            booking.match(
                self.conn,
                intake(insurance="ALFA-1001", specialty="Genética Clínica", window_days=3),
            )
        self.assertEqual(raised.exception.code, "NO_SLOTS_AVAILABLE")
        self.assertEqual(raised.exception.params["days"], 3)

    # -- failure path 3: hospital refuses the insurer ----------------------
    def test_hospital_that_refuses_the_insurer_is_named(self) -> None:
        # Rehabilitación is only offered by Clínica Ficticia Altamira, which
        # works with Alfa and not with Gamma.
        with self.assertRaises(DomainError) as raised:
            booking.match(
                self.conn,
                intake(insurance="GAMMA-3001", specialty="Rehabilitación"),
            )
        self.assertEqual(raised.exception.code, "HOSPITAL_REFUSES_INSURER")
        self.assertEqual(raised.exception.params["hospital"], "Clínica Ficticia Altamira")
        self.assertEqual(raised.exception.params["provider"], "Aseguradora Gamma Demo")

    def test_same_hospital_accepts_the_right_insurer(self) -> None:
        match = booking.match(
            self.conn, intake(insurance="ALFA-1001", specialty="Rehabilitación")
        )
        self.assertTrue(match["candidates"])
        self.assertTrue(
            all(candidate["hospital_name"] == "Clínica Ficticia Altamira" for candidate in match["candidates"])
        )

    # -- conflict ----------------------------------------------------------
    def test_second_booking_of_the_same_slot_is_refused(self) -> None:
        match = booking.match(self.conn, intake(alias="Lince-01"))
        slot_ref = match["candidates"][0]["slot_ref"]
        booking.book(self.conn, intake(alias="Lince-01"), slot_ref)

        with self.assertRaises(DomainError) as raised:
            booking.book(self.conn, intake(alias="Nutria-02"), slot_ref)
        self.assertEqual(raised.exception.code, "SLOT_TAKEN")

    def test_duplicate_alias_is_refused(self) -> None:
        match = booking.match(self.conn, intake(alias="Lince-01"))
        booking.book(self.conn, intake(alias="Lince-01"), match["candidates"][0]["slot_ref"])

        # Refused as soon as the form is sent, before choosing a slot (2026-12-08;
        # until then it was only refused on booking).
        with self.assertRaises(DomainError) as raised:
            booking.match(self.conn, intake(alias="Lince-01"))
        self.assertEqual(raised.exception.code, "ALIAS_TAKEN")

    def test_alias_taken_between_match_and_booking_is_still_refused(self) -> None:
        first = booking.match(self.conn, intake(alias="Lince-01"))
        second = booking.match(self.conn, intake(alias="Lince-01"))
        booking.book(self.conn, intake(alias="Lince-01"), first["candidates"][0]["slot_ref"])
        with self.assertRaises(DomainError) as raised:
            booking.book(self.conn, intake(alias="Lince-01"), second["candidates"][1]["slot_ref"])
        self.assertEqual(raised.exception.code, "ALIAS_TAKEN")

    # -- cancel and erasure ------------------------------------------------
    def test_cancel_frees_the_slot(self) -> None:
        match = booking.match(self.conn, intake())
        slot_ref = match["candidates"][0]["slot_ref"]
        booked = booking.book(self.conn, intake(), slot_ref)
        code = booked["appointment"]["code"]
        token = booked["access_token"]

        cancelled = booking.cancel_appointment(self.conn, code, token)
        self.assertEqual(cancelled["status"], "CANCELLED")

        # Another patient looks for slots (since 2026-12-08 the same alias is
        # refused at match time, and it would have been refused on booking anyway).
        again = booking.match(self.conn, intake(alias="Nutria-02"))
        self.assertIn(slot_ref, [candidate["slot_ref"] for candidate in again["candidates"]])

    def test_erasure_removes_personal_data_and_keeps_the_audit_trail(self) -> None:
        match = booking.match(self.conn, intake())
        slot_ref = match["candidates"][0]["slot_ref"]
        booked = booking.book(self.conn, intake(), slot_ref)
        token = booked["access_token"]
        patient_id = booked["appointment"]["patient_id"]

        result = booking.erase_patient(self.conn, token)
        self.assertTrue(result["deleted"])
        self.assertEqual(result["appointments_removed"], 1)

        # The seeded demo patients exist in this fixture, so assert on *this*
        # patient rather than on the table being empty.
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM patient WHERE id = ?", (patient_id,)).fetchone()[0],
            0,
        )
        self.assertEqual(
            self.conn.execute(
                "SELECT COUNT(*) FROM appointment WHERE patient_id = ?", (patient_id,)
            ).fetchone()[0],
            0,
        )
        self.assertEqual(db.verify_invariants(self.conn), [])
        self.assertEqual(db.pii_report(self.conn), [])

        # The audit trail survives, pseudonymously.
        rows = self.conn.execute(
            "SELECT subject_ref FROM audit_log WHERE action = ?", (audit.PATIENT_DELETED,)
        ).fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["subject_ref"], f"patient:{patient_id}")

        # The slot is reusable and the token is dead.
        again = booking.match(self.conn, intake(alias="Nutria-02"))
        self.assertIn(slot_ref, [candidate["slot_ref"] for candidate in again["candidates"]])
        with self.assertRaises(DomainError):
            booking.get_appointment(self.conn, booked["appointment"]["code"], token)

    # -- validation --------------------------------------------------------
    def test_alias_that_looks_like_an_email_is_refused(self) -> None:
        with self.assertRaises(DomainError) as raised:
            booking.parse_intake(intake(alias="lince@example.com"))
        self.assertEqual(raised.exception.code, "VALIDATION_ERROR")
        self.assertEqual(raised.exception.params["field"], "alias")

    def test_unknown_city_is_refused(self) -> None:
        with self.assertRaises(DomainError) as raised:
            booking.match(self.conn, intake(city="Lisboa"))
        self.assertEqual(raised.exception.code, "VALIDATION_ERROR")
        self.assertEqual(raised.exception.params["field"], "city")

    def test_window_outside_the_allowed_choices_is_refused(self) -> None:
        with self.assertRaises(DomainError):
            booking.match(self.conn, intake(window_days=90))


if __name__ == "__main__":
    unittest.main()
