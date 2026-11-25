"""Contract tests for D3 (hospital directory and scheduling).

Same rule as D2: this file is the specification. An implementation may be
rewritten from scratch as long as these tests pass untouched.

Run directly:

    python -m unittest tests.contracts.test_scheduling_contract -v
"""

from __future__ import annotations

import sqlite3
import unittest

from contracts import implementations
from contracts.errors import DomainError
from contracts.scheduling_v1 import VERSION, SlotQuery

from tests.helpers import fresh_db

WINDOW_START = "2026-11-25T00:00"
WINDOW_END = "2026-12-31T00:00"


def _add_hospital(
    conn: sqlite3.Connection,
    name: str = "Hospital Simulado Test",
    city: str = "Madrid",
    specialties: str = '["Cardiología"]',
    accepted: str | None = None,
) -> int:
    cur = conn.execute(
        "INSERT INTO hospital (name, city, specialties, accepted_providers) VALUES (?, ?, ?, ?)",
        (name, city, specialties, accepted),
    )
    return int(cur.lastrowid or 0)


def _add_slot(
    conn: sqlite3.Connection,
    hospital_id: int,
    start_at: str,
    specialty: str = "Cardiología",
) -> int:
    cur = conn.execute(
        "INSERT INTO slot (hospital_id, specialty, start_at, taken) VALUES (?, ?, ?, 0)",
        (hospital_id, specialty, start_at),
    )
    return int(cur.lastrowid or 0)


def _query(**overrides: object) -> SlotQuery:
    base = dict(
        specialty="Cardiología",
        city="Madrid",
        window_start=WINDOW_START,
        window_end=WINDOW_END,
        insurer_provider=None,
        limit=20,
    )
    base.update(overrides)
    return SlotQuery(**base)  # type: ignore[arg-type]


class SchedulingContract(unittest.TestCase):
    def setUp(self) -> None:
        implementations.reset()
        self._ctx = fresh_db()
        self.conn, _path = self._ctx.__enter__()
        self.addCleanup(lambda: self._ctx.__exit__(None, None, None))
        try:
            self.impl = implementations.hospital_directory(self.conn)
        except NotImplementedError as exc:
            self.skipTest(str(exc))

        self.hospital_id = _add_hospital(self.conn)
        self.early = _add_slot(self.conn, self.hospital_id, "2026-12-01T09:00")
        self.late = _add_slot(self.conn, self.hospital_id, "2026-12-02T17:30")
        self.other_city = _add_hospital(
            self.conn, name="Clinica Ficticia Otra", city="Valencia"
        )
        _add_slot(self.conn, self.other_city, "2026-12-01T10:00")
        self.exclusive = _add_hospital(
            self.conn,
            name="Clinica Ficticia Altamira",
            accepted='["Aseguradora Gamma Demo"]',
        )
        _add_slot(self.conn, self.exclusive, "2026-12-01T11:00")

    # -- search -------------------------------------------------------------
    def test_search_filters_by_specialty_and_city(self) -> None:
        result = self.impl.search(_query())
        self.assertTrue(result.candidates)
        for candidate in result.candidates:
            self.assertEqual(candidate.specialty, "Cardiología")
            self.assertEqual(candidate.city, "Madrid")

    def test_search_respects_the_time_window(self) -> None:
        result = self.impl.search(
            _query(window_start="2026-12-02T00:00", window_end="2026-12-03T00:00")
        )
        self.assertEqual([candidate.start_at for candidate in result.candidates], ["2026-12-02T17:30"])

    def test_search_is_sorted_ascending(self) -> None:
        result = self.impl.search(_query())
        starts = [candidate.start_at for candidate in result.candidates]
        self.assertEqual(starts, sorted(starts))

    def test_search_excludes_hospitals_that_refuse_the_insurer(self) -> None:
        result = self.impl.search(_query(insurer_provider="Seguros Ficticios Alfa"))
        names = {candidate.hospital_name for candidate in result.candidates}
        self.assertNotIn("Clinica Ficticia Altamira", names)
        self.assertIn("Clinica Ficticia Altamira", result.refused_hospitals)

    def test_search_without_insurer_does_not_report_refusals(self) -> None:
        result = self.impl.search(_query(insurer_provider=None))
        self.assertEqual(result.refused_hospitals, ())

    def test_search_with_no_matches_is_an_empty_answer_not_an_error(self) -> None:
        result = self.impl.search(_query(specialty="Neurología"))
        self.assertEqual(result.candidates, ())

    def test_search_respects_the_limit(self) -> None:
        for index in range(5):
            _add_slot(self.conn, self.hospital_id, f"2026-12-1{index}T08:00")
        result = self.impl.search(_query(limit=3))
        self.assertEqual(len(result.candidates), 3)

    # -- hold / confirm / release ------------------------------------------
    def test_hold_removes_the_slot_from_search(self) -> None:
        candidate = self.impl.search(_query()).candidates[0]
        self.impl.hold(candidate.slot_ref, ttl_seconds=60)
        remaining = {item.slot_ref for item in self.impl.search(_query()).candidates}
        self.assertNotIn(candidate.slot_ref, remaining)

    def test_second_hold_on_the_same_slot_is_rejected(self) -> None:
        candidate = self.impl.search(_query()).candidates[0]
        self.impl.hold(candidate.slot_ref, ttl_seconds=60)
        with self.assertRaises(DomainError) as raised:
            self.impl.hold(candidate.slot_ref, ttl_seconds=60)
        self.assertEqual(raised.exception.code, "SLOT_TAKEN")

    def test_hold_of_unknown_slot_raises_not_found(self) -> None:
        with self.assertRaises(DomainError) as raised:
            self.impl.hold("does-not-exist", ttl_seconds=60)
        self.assertEqual(raised.exception.code, "NOT_FOUND")

    def test_confirm_returns_the_reservation_facts(self) -> None:
        candidate = self.impl.search(_query()).candidates[0]
        hold = self.impl.hold(candidate.slot_ref, ttl_seconds=60)
        reservation = self.impl.confirm(hold.hold_ref)
        self.assertEqual(reservation.slot_ref, candidate.slot_ref)
        self.assertEqual(reservation.start_at, candidate.start_at)
        self.assertEqual(reservation.hospital_name, candidate.hospital_name)
        self.assertEqual(reservation.specialty, candidate.specialty)
        self.assertTrue(reservation.reservation_ref)

    def test_confirmed_slot_leaves_the_market(self) -> None:
        candidate = self.impl.search(_query()).candidates[0]
        hold = self.impl.hold(candidate.slot_ref, ttl_seconds=60)
        self.impl.confirm(hold.hold_ref)
        remaining = {item.slot_ref for item in self.impl.search(_query()).candidates}
        self.assertNotIn(candidate.slot_ref, remaining)

    def test_confirm_with_unknown_hold_raises_invalid_hold(self) -> None:
        with self.assertRaises(DomainError) as raised:
            self.impl.confirm("no-such-hold")
        self.assertEqual(raised.exception.code, "INVALID_HOLD")

    def test_expired_hold_cannot_be_confirmed(self) -> None:
        candidate = self.impl.search(_query()).candidates[0]
        hold = self.impl.hold(candidate.slot_ref, ttl_seconds=0)
        with self.assertRaises(DomainError) as raised:
            self.impl.confirm(hold.hold_ref)
        self.assertEqual(raised.exception.code, "HOLD_EXPIRED")

    def test_release_is_idempotent_and_frees_the_slot(self) -> None:
        candidate = self.impl.search(_query()).candidates[0]
        hold = self.impl.hold(candidate.slot_ref, ttl_seconds=60)
        self.impl.release(hold.hold_ref)
        self.impl.release(hold.hold_ref)  # must not raise
        self.impl.release("never-existed")  # must not raise either
        back = {item.slot_ref for item in self.impl.search(_query()).candidates}
        self.assertIn(candidate.slot_ref, back)

    # -- cancel and catalog (contract v1.1) --------------------------------
    def test_cancel_frees_a_confirmed_slot(self) -> None:
        candidate = self.impl.search(_query()).candidates[0]
        hold = self.impl.hold(candidate.slot_ref, ttl_seconds=60)
        self.impl.confirm(hold.hold_ref)
        self.impl.cancel(candidate.slot_ref)
        back = {item.slot_ref for item in self.impl.search(_query()).candidates}
        self.assertIn(candidate.slot_ref, back)

    def test_cancel_is_idempotent(self) -> None:
        candidate = self.impl.search(_query()).candidates[0]
        hold = self.impl.hold(candidate.slot_ref, ttl_seconds=60)
        self.impl.confirm(hold.hold_ref)
        self.impl.cancel(candidate.slot_ref)
        self.impl.cancel(candidate.slot_ref)  # double click must not raise

    def test_cancel_of_unknown_slot_raises_not_found(self) -> None:
        with self.assertRaises(DomainError) as raised:
            self.impl.cancel("never-existed")
        self.assertEqual(raised.exception.code, "NOT_FOUND")

    def test_catalog_lists_cities_and_specialties(self) -> None:
        catalog = self.impl.catalog()
        self.assertIn("Madrid", catalog.cities)
        self.assertIn("Valencia", catalog.cities)
        self.assertIn("Cardiología", catalog.specialties)
        self.assertEqual(list(catalog.cities), sorted(catalog.cities))

    # -- hygiene ------------------------------------------------------------
    def test_health_reports_counts(self) -> None:
        health = self.impl.health()
        self.assertTrue(health.version)
        self.assertEqual(health.slots_total, 4)
        self.assertGreaterEqual(health.slots_free, 1)

    def test_contract_version_is_declared(self) -> None:
        self.assertEqual(VERSION, "1.1")


if __name__ == "__main__":
    unittest.main()
