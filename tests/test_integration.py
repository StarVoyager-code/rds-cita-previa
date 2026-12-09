"""Integration tests: the places where two parts of the system touch.

The unit and contract suites each prove their own module. These tests prove the
seams, which is where a demo actually breaks:

  * two requests racing for the same last slot - exactly one must win;
  * an expired hold must put the slot back on the market, not swallow it;
  * a rejected booking must not leave a patient row behind (privacy);
  * after the retention purge, a real booking flow must still work on the freed
    slot, with the invariants intact.

Nothing here needs the demo database: every test builds its own fixtures.
"""

from __future__ import annotations

import datetime as dt
import random
import sqlite3
import threading
import unittest
from typing import Any

import seed as seed_module
from app import db, retention
from app.services import booking
from app.services.scheduling.demo import build as build_scheduling
from contracts import implementations
from contracts.errors import DomainError

from tests.helpers import fresh_db


def _intake(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "alias": "Lince-01",
        "birth_year": 1990,
        "city": "Madrid",
        "insurance": "ALFA-1001",
        "specialty": "Cardiología",
        "window_days": 7,
    }
    payload.update(overrides)
    return payload


def _hospital(conn: sqlite3.Connection, name: str = "Hospital Simulado Race") -> int:
    cur = conn.execute(
        "INSERT INTO hospital (name, city, specialties, accepted_providers) "
        "VALUES (?, 'Madrid', '[\"Cardiología\"]', NULL)",
        (name,),
    )
    return int(cur.lastrowid or 0)


def _slot(conn: sqlite3.Connection, hospital_id: int, start_at: str = "2026-12-20T09:00") -> int:
    cur = conn.execute(
        "INSERT INTO slot (hospital_id, specialty, start_at, taken) "
        "VALUES (?, 'Cardiología', ?, 0)",
        (hospital_id, start_at),
    )
    return int(cur.lastrowid or 0)


class SlotRaceTest(unittest.TestCase):
    """The DB-level claim, exercised by two real threads.

    The implementations are built directly here instead of through
    ``contracts.implementations``: that registry caches one instance per
    connection, and its cache is process-wide, so two threads calling
    ``reset()`` would fight. Bypassing it keeps the test about the claim, not
    about the registry's thread-safety.
    """

    def setUp(self) -> None:
        self._ctx = fresh_db()
        self.conn, self.path = self._ctx.__enter__()
        self.addCleanup(lambda: self._ctx.__exit__(None, None, None))
        self.hospital = _hospital(self.conn)
        self.slot = _slot(self.conn, self.hospital)

    def _claim(self, slot_ref: str, results: list[Any], index: int, barrier: threading.Barrier) -> None:
        conn = db.connect(self.path)
        try:
            directory = build_scheduling(conn)
            barrier.wait(timeout=5)
            try:
                hold = directory.hold(slot_ref, ttl_seconds=60)
                reservation = directory.confirm(hold.hold_ref)
                results[index] = ("ok", reservation.start_at)
            except DomainError as error:
                results[index] = ("domain-error", error.code)
            except sqlite3.OperationalError as error:  # pragma: no cover - would be a finding
                results[index] = ("sqlite-error", str(error))
        finally:
            conn.close()

    def test_two_threads_claiming_the_last_slot_leave_exactly_one_winner(self) -> None:
        results: list[Any] = [None, None]
        barrier = threading.Barrier(2)
        threads = [
            threading.Thread(target=self._claim, args=(str(self.slot), results, index, barrier))
            for index in (0, 1)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)

        winners = [item for item in results if item and item[0] == "ok"]
        losers = [item for item in results if item and item[0] == "domain-error"]
        self.assertEqual(len(winners), 1, f"expected exactly one winner, got {results}")
        self.assertEqual(len(losers), 1, f"expected exactly one loser, got {results}")
        self.assertEqual(losers[0][1], "SLOT_TAKEN")

        taken = self.conn.execute("SELECT taken FROM slot WHERE id = ?", (self.slot,)).fetchone()[0]
        self.assertEqual(taken, 1)
        # No `verify_invariants()` here on purpose: that invariant says
        # "taken=1 iff there is a CONFIRMED appointment", and this slot was
        # claimed through the D3 contract only - no appointment exists yet.
        # In the real flow D1 confirms the hold and inserts the appointment in
        # ONE transaction, so a crash rolls both back. Claiming without an
        # appointment is exactly what the checker is supposed to detect, and
        # the next test proves it does.
        confirmed = self.conn.execute(
            "SELECT COUNT(*) FROM appointment WHERE slot_id = ?", (self.slot,)
        ).fetchone()[0]
        self.assertEqual(confirmed, 0)

    def test_invariant_checker_detects_a_claim_without_appointment(self) -> None:
        """The checker must catch the failure mode the flow avoids by design."""
        self.conn.execute("UPDATE slot SET taken = 1 WHERE id = ?", (self.slot,))
        problems = db.verify_invariants(self.conn)
        self.assertTrue(problems, "a taken slot with no appointment must be reported")
        self.assertIn(str(self.slot), problems[0])


class HoldExpiryTest(unittest.TestCase):
    def setUp(self) -> None:
        implementations.reset()
        self.addCleanup(implementations.reset)
        self._ctx = fresh_db()
        self.conn, _path = self._ctx.__enter__()
        self.addCleanup(lambda: self._ctx.__exit__(None, None, None))
        self.hospital = _hospital(self.conn)
        self.slot = _slot(self.conn, self.hospital)
        self.directory = build_scheduling(self.conn)

    def test_expired_hold_returns_the_slot_to_the_market(self) -> None:
        hold = self.directory.hold(str(self.slot), ttl_seconds=0)

        with self.assertRaises(DomainError) as raised:
            self.directory.confirm(hold.hold_ref)
        self.assertEqual(raised.exception.code, "HOLD_EXPIRED")

        listed = self.conn.execute(
            "SELECT taken FROM slot WHERE id = ?", (self.slot,)
        ).fetchone()[0]
        self.assertEqual(listed, 0, "a slot held by an expired lease must stay bookable")

        # And it can be claimed again right away.
        second = self.directory.hold(str(self.slot), ttl_seconds=60)
        reservation = self.directory.confirm(second.hold_ref)
        self.assertEqual(reservation.slot_ref, str(self.slot))


class BookingFalloutTest(unittest.TestCase):
    """What a *failed* booking must not leave behind."""

    def setUp(self) -> None:
        implementations.reset()
        self.addCleanup(implementations.reset)
        self._ctx = fresh_db()
        self.conn, _path = self._ctx.__enter__()
        self.addCleanup(lambda: self._ctx.__exit__(None, None, None))
        seed_module.seed(self.conn, dt.date.today(), random.Random(42))

    def test_lost_race_creates_no_patient_row(self) -> None:
        match = booking.match(self.conn, _intake(alias="Winner-01"))
        slot_ref = match["candidates"][0]["slot_ref"]
        booking.book(self.conn, _intake(alias="Winner-01"), slot_ref)

        with self.assertRaises(DomainError) as raised:
            booking.book(self.conn, _intake(alias="Loser-02"), slot_ref)
        self.assertEqual(raised.exception.code, "SLOT_TAKEN")

        losers = self.conn.execute(
            "SELECT COUNT(*) FROM patient WHERE alias = ?", ("Loser-02",)
        ).fetchone()[0]
        self.assertEqual(losers, 0, "a rejected booking must not store the patient")
        self.assertEqual(db.verify_invariants(self.conn), [])

    def test_cancelled_slot_can_be_booked_by_someone_else(self) -> None:
        first = booking.match(self.conn, _intake(alias="First-01"))
        slot_ref = first["candidates"][0]["slot_ref"]
        booked = booking.book(self.conn, _intake(alias="First-01"), slot_ref)
        booking.cancel_appointment(
            self.conn, booked["appointment"]["code"], booked["access_token"]
        )

        match = booking.match(self.conn, _intake(alias="Second-02"))
        self.assertIn(slot_ref, [candidate["slot_ref"] for candidate in match["candidates"]])
        second = booking.book(self.conn, _intake(alias="Second-02"), slot_ref)
        self.assertEqual(second["appointment"]["status"], "CONFIRMED")

        confirmed = self.conn.execute(
            "SELECT COUNT(*) FROM appointment WHERE slot_id = ? AND status = 'CONFIRMED'",
            (int(slot_ref),),
        ).fetchone()[0]
        self.assertEqual(confirmed, 1, "the partial unique index must hold")
        self.assertEqual(db.verify_invariants(self.conn), [])


class PurgeOnLiveFlowTest(unittest.TestCase):
    """Retention, exercised through the same path a patient uses."""

    def setUp(self) -> None:
        implementations.reset()
        self.addCleanup(implementations.reset)
        self._ctx = fresh_db()
        self.conn, _path = self._ctx.__enter__()
        self.addCleanup(lambda: self._ctx.__exit__(None, None, None))
        seed_module.seed(self.conn, dt.date.today(), random.Random(42))

    def test_purging_an_old_cancelled_booking_frees_the_slot_for_real(self) -> None:
        match = booking.match(self.conn, _intake(alias="Old-01"))
        slot_ref = match["candidates"][0]["slot_ref"]
        booked = booking.book(self.conn, _intake(alias="Old-01"), slot_ref)
        booking.cancel_appointment(
            self.conn, booked["appointment"]["code"], booked["access_token"]
        )

        # Age the cancellation past the 30-day window.
        aged = (dt.datetime.now() - dt.timedelta(days=45)).strftime("%Y-%m-%dT%H:%M:%S")
        self.conn.execute(
            "UPDATE appointment SET updated_at = ? WHERE confirmation_code = ?",
            (aged, booked["appointment"]["code"]),
        )

        report = retention.purge(self.conn)
        self.assertEqual(report["appointments_cancelled"], 1)
        self.assertEqual(report["slots_freed"], 1)
        self.assertEqual(
            self.conn.execute("SELECT taken FROM slot WHERE id = ?", (int(slot_ref),)).fetchone()[0],
            0,
        )

        # The slot is genuinely reusable afterwards.
        again = booking.match(self.conn, _intake(alias="New-02"))
        self.assertIn(slot_ref, [candidate["slot_ref"] for candidate in again["candidates"]])
        booking.book(self.conn, _intake(alias="New-02"), slot_ref)
        self.assertEqual(db.verify_invariants(self.conn), [])
        self.assertEqual(db.pii_report(self.conn), [])

    def test_purge_never_touches_a_future_appointment(self) -> None:
        match = booking.match(self.conn, _intake(alias="Future-01"))
        booked = booking.book(self.conn, _intake(alias="Future-01"), match["candidates"][0]["slot_ref"])

        report = retention.purge(self.conn)

        self.assertEqual(report["appointments_expired"], 0)
        still_there = self.conn.execute(
            "SELECT COUNT(*) FROM appointment WHERE confirmation_code = ?",
            (booked["appointment"]["code"],),
        ).fetchone()[0]
        self.assertEqual(still_there, 1)


if __name__ == "__main__":
    unittest.main()
