"""Tests for the D3 scheduling rules beyond contracts/scheduling_v1.py.

The frozen contract (tests/contracts/test_scheduling_contract.py) fixes the
minimum. This file covers what D3 added: specialty durations & overlap,
contiguous multi-slot bookings, capacity > 1 per slot, blocked dates/ranges,
persistent holds in SQLite, atomic reschedule, and concurrency.

    python -m unittest tests.scheduling.test_d3_rules -v
"""

from __future__ import annotations

import datetime as dt
import random
import sqlite3
import threading
import unittest
from typing import Any

import seed as seed_module
from app import db
from app.services import booking
from app.services.scheduling import demo as d3
from app.services.scheduling import demo_data
from contracts import implementations
from contracts.errors import DomainError
from contracts.scheduling_v1 import SlotQuery

from tests.helpers import fresh_db

WINDOW_START = "2026-12-01T00:00"
WINDOW_END = "2026-12-10T00:00"


def _add_hospital(
    conn: sqlite3.Connection,
    name: str = "Hospital Simulado D3",
    city: str = "Madrid",
    specialties: str = '["Cardiología", "Dermatología", "Rehabilitación"]',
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


class _D3Case(unittest.TestCase):
    def setUp(self) -> None:
        implementations.reset()
        self._ctx = fresh_db()
        self.conn, self.path = self._ctx.__enter__()
        self.addCleanup(lambda: self._ctx.__exit__(None, None, None))
        self.addCleanup(implementations.reset)
        self.impl = d3.build(self.conn)
        self.hospital_id = _add_hospital(self.conn)


class DurationAndOverlapTest(_D3Case):
    def test_default_durations_match_specialty_catalog(self) -> None:
        self.assertEqual(self.impl.rule_for("Dermatología").duration_minutes, 20)
        self.assertEqual(self.impl.rule_for("Cardiología").duration_minutes, 30)
        self.assertEqual(self.impl.rule_for("Neurología").duration_minutes, 45)
        self.assertEqual(self.impl.rule_for("Especialidad Nueva").duration_minutes, 30)

    def test_holding_or_confirming_excludes_overlapping_slots(self) -> None:
        s_0900 = _add_slot(self.conn, self.hospital_id, "2026-12-01T09:00", "Cardiología")
        s_0915 = _add_slot(self.conn, self.hospital_id, "2026-12-01T09:15", "Cardiología")
        s_0930 = _add_slot(self.conn, self.hospital_id, "2026-12-01T09:30", "Cardiología")

        hold = self.impl.hold(str(s_0900), ttl_seconds=60)
        starts = [c.start_at for c in self.impl.search(_query()).candidates]
        self.assertEqual(starts, ["2026-12-01T09:30"])

        with self.assertRaises(DomainError) as raised:
            self.impl.hold(str(s_0915), ttl_seconds=60)
        self.assertEqual(raised.exception.code, "SLOT_TAKEN")

        # 09:30 starts exactly when 09:00 (30 min) finishes: allowed.
        h2 = self.impl.hold(str(s_0930), ttl_seconds=60)
        self.impl.confirm(h2.hold_ref)

        # Releasing 09:00 makes 09:15 overlap with 09:30 (15+30 > 09:30) still blocked
        # until 09:30 is cancelled.
        self.impl.release(hold.hold_ref)
        starts_after_release = [c.start_at for c in self.impl.search(_query()).candidates]
        self.assertEqual(starts_after_release, ["2026-12-01T09:00"])

        self.impl.cancel(str(s_0930))
        starts_all_free = [c.start_at for c in self.impl.search(_query()).candidates]
        self.assertEqual(
            starts_all_free,
            ["2026-12-01T09:00", "2026-12-01T09:15", "2026-12-01T09:30"],
        )

    def test_overlap_is_scoped_to_hospital_and_specialty(self) -> None:
        cardio = _add_slot(self.conn, self.hospital_id, "2026-12-01T09:00", "Cardiología")
        derma = _add_slot(self.conn, self.hospital_id, "2026-12-01T09:10", "Dermatología")
        other_hosp = _add_hospital(self.conn, name="Hospital Simulado Otro")
        other_cardio = _add_slot(self.conn, other_hosp, "2026-12-01T09:10", "Cardiología")

        self.impl.hold(str(cardio), ttl_seconds=60)
        derma_refs = {c.slot_ref for c in self.impl.search(_query(specialty="Dermatología")).candidates}
        cardio_refs = {c.slot_ref for c in self.impl.search(_query()).candidates}
        self.assertIn(str(derma), derma_refs)
        self.assertIn(str(other_cardio), cardio_refs)


class ContiguousSlotsTest(_D3Case):
    def setUp(self) -> None:
        super().setUp()
        d3.set_specialty_rule(
            self.conn, "Rehabilitación", duration_minutes=45, contiguous_slots=3, slot_step_minutes=15
        )
        self.s1 = _add_slot(self.conn, self.hospital_id, "2026-12-02T09:00", "Rehabilitación")
        self.s2 = _add_slot(self.conn, self.hospital_id, "2026-12-02T09:15", "Rehabilitación")
        self.s3 = _add_slot(self.conn, self.hospital_id, "2026-12-02T09:30", "Rehabilitación")
        self.s4 = _add_slot(self.conn, self.hospital_id, "2026-12-02T09:45", "Rehabilitación")

    def test_search_only_offers_starts_with_full_contiguous_block(self) -> None:
        starts = [c.start_at for c in self.impl.search(_query(specialty="Rehabilitación")).candidates]
        self.assertEqual(starts, ["2026-12-02T09:00", "2026-12-02T09:15"])

    def test_gap_in_middle_prevents_hold(self) -> None:
        # Block the 09:30 slot -> neither 09:00 nor 09:15 has 3 contiguous slots.
        self.conn.execute("UPDATE slot SET taken = 1 WHERE id = ?", (self.s3,))
        self.assertEqual(self.impl.search(_query(specialty="Rehabilitación")).candidates, ())
        with self.assertRaises(DomainError) as raised:
            self.impl.hold(str(self.s1), ttl_seconds=60)
        self.assertEqual(raised.exception.code, "SLOT_TAKEN")

    def test_hold_confirm_and_cancel_cover_all_contiguous_slots(self) -> None:
        hold = self.impl.hold(str(self.s1), ttl_seconds=60)
        self.assertEqual(self.impl.health().holds, 1)
        self.assertEqual(self.impl.health().slots_free, 1)  # only s4 unheld
        self.assertEqual(self.impl.search(_query(specialty="Rehabilitación")).candidates, ())

        res = self.impl.confirm(hold.hold_ref)
        self.assertEqual(res.slot_ref, str(self.s1))
        taken = [
            self.conn.execute("SELECT taken FROM slot WHERE id = ?", (sid,)).fetchone()["taken"]
            for sid in (self.s1, self.s2, self.s3, self.s4)
        ]
        self.assertEqual(taken, [1, 1, 1, 0])

        self.impl.cancel(str(self.s1))
        starts = [c.start_at for c in self.impl.search(_query(specialty="Rehabilitación")).candidates]
        self.assertEqual(starts, ["2026-12-02T09:00", "2026-12-02T09:15"])


class SlotCapacityTest(_D3Case):
    def test_parallel_doctors_stay_bookable_until_capacity_exhausted(self) -> None:
        slot_id = _add_slot(self.conn, self.hospital_id, "2026-12-03T10:00", "Cardiología")
        d3.set_slot_capacity(self.conn, slot_id, 3)

        h1 = self.impl.hold(str(slot_id), ttl_seconds=60)
        self.impl.confirm(h1.hold_ref)
        h2 = self.impl.hold(str(slot_id), ttl_seconds=60)
        self.impl.confirm(h2.hold_ref)

        # 2 confirmed out of 3: still in search, taken still 0.
        self.assertEqual(len(self.impl.search(_query()).candidates), 1)
        self.assertEqual(
            self.conn.execute("SELECT taken FROM slot WHERE id = ?", (slot_id,)).fetchone()["taken"], 0
        )

        # 3rd hold exhausts remaining capacity -> leaves search, 4th rejected.
        h3 = self.impl.hold(str(slot_id), ttl_seconds=60)
        self.assertEqual(self.impl.search(_query()).candidates, ())
        with self.assertRaises(DomainError) as raised:
            self.impl.hold(str(slot_id), ttl_seconds=60)
        self.assertEqual(raised.exception.code, "SLOT_TAKEN")

        self.impl.confirm(h3.hold_ref)
        self.assertEqual(
            self.conn.execute("SELECT taken FROM slot WHERE id = ?", (slot_id,)).fetchone()["taken"], 1
        )

        # Cancelling 1 frees 1 spot back to 2/3.
        self.impl.cancel(str(slot_id))
        self.assertEqual(len(self.impl.search(_query()).candidates), 1)
        self.assertEqual(
            self.conn.execute("SELECT taken FROM slot WHERE id = ?", (slot_id,)).fetchone()["taken"], 0
        )

    def test_cannot_shrink_capacity_below_confirmed(self) -> None:
        slot_id = _add_slot(self.conn, self.hospital_id, "2026-12-03T11:00", "Cardiología")
        d3.set_slot_capacity(self.conn, slot_id, 2)
        for _ in range(2):
            h = self.impl.hold(str(slot_id), ttl_seconds=60)
            self.impl.confirm(h.hold_ref)

        with self.assertRaises(DomainError) as raised:
            d3.set_slot_capacity(self.conn, slot_id, 1)
        self.assertEqual(raised.exception.code, "VALIDATION_ERROR")

    def test_concurrent_threads_respect_capacity_two(self) -> None:
        slot_id = _add_slot(self.conn, self.hospital_id, "2026-12-03T12:00", "Cardiología")
        d3.set_slot_capacity(self.conn, slot_id, 2)
        results: list[Any] = [None, None, None]
        barrier = threading.Barrier(3)

        def worker(idx: int) -> None:
            conn = db.connect(self.path)
            try:
                directory = d3.build(conn)
                barrier.wait(timeout=5)
                try:
                    hold = directory.hold(str(slot_id), ttl_seconds=60)
                    directory.confirm(hold.hold_ref)
                    results[idx] = "ok"
                except DomainError as exc:
                    results[idx] = exc.code
            finally:
                conn.close()

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)

        self.assertEqual(results.count("ok"), 2, results)
        self.assertEqual(results.count("SLOT_TAKEN"), 1, results)


class BlockedDatesTest(_D3Case):
    def test_holiday_blocks_all_hospitals_and_unblock_restores(self) -> None:
        other = _add_hospital(self.conn, name="Hospital Simulado Dos")
        s1 = _add_slot(self.conn, self.hospital_id, "2026-12-04T09:00", "Cardiología")
        s2 = _add_slot(self.conn, other, "2026-12-04T10:00", "Cardiología")
        s_next_day = _add_slot(self.conn, self.hospital_id, "2026-12-05T09:00", "Cardiología")

        bid = d3.block_day(self.conn, dt.date(2026, 12, 4), reason="HOLIDAY")
        refs = [c.slot_ref for c in self.impl.search(_query()).candidates]
        self.assertEqual(refs, [str(s_next_day)])

        for blocked_id in (s1, s2):
            with self.assertRaises(DomainError) as raised:
                self.impl.hold(str(blocked_id), ttl_seconds=60)
            self.assertEqual(raised.exception.code, "SLOT_TAKEN")

        d3.unblock(self.conn, bid)
        refs_after = {c.slot_ref for c in self.impl.search(_query()).candidates}
        self.assertEqual(refs_after, {str(s1), str(s2), str(s_next_day)})

    def test_operating_theatre_block_targets_single_hospital_specialty_and_hours(self) -> None:
        s_blocked = _add_slot(self.conn, self.hospital_id, "2026-12-06T10:00", "Cardiología")
        s_afternoon = _add_slot(self.conn, self.hospital_id, "2026-12-06T16:00", "Cardiología")
        s_derma = _add_slot(self.conn, self.hospital_id, "2026-12-06T10:00", "Dermatología")

        d3.block_range(
            self.conn,
            "2026-12-06T09:00",
            "2026-12-06T13:00",
            hospital_id=self.hospital_id,
            specialty="Cardiología",
            reason="OPERATING_THEATRE",
        )
        cardio_refs = [c.slot_ref for c in self.impl.search(_query()).candidates]
        derma_refs = [c.slot_ref for c in self.impl.search(_query(specialty="Dermatología")).candidates]
        self.assertEqual(cardio_refs, [str(s_afternoon)])
        self.assertEqual(derma_refs, [str(s_derma)])
        with self.assertRaises(DomainError):
            self.impl.hold(str(s_blocked), ttl_seconds=60)

    def test_block_validation(self) -> None:
        with self.assertRaises(DomainError):
            d3.block_range(self.conn, "2026-12-06T12:00", "2026-12-06T10:00")
        with self.assertRaises(DomainError):
            d3.block_range(self.conn, "2026-12-06T10:00", "2026-12-06T12:00", reason="UNKNOWN")


class PersistentHoldsAndPrivacyTest(_D3Case):
    def test_hold_survives_registry_reset_and_new_connection(self) -> None:
        s1 = _add_slot(self.conn, self.hospital_id, "2026-12-07T09:00", "Cardiología")
        hold = self.impl.hold(str(s1), ttl_seconds=60)

        # Simulate a new request / restarted process opening a fresh connection.
        implementations.reset()
        conn2 = db.connect(self.path)
        try:
            dir2 = d3.build(conn2)
            self.assertEqual(dir2.health().holds, 1)
            self.assertEqual(dir2.search(_query()).candidates, ())
            res = dir2.confirm(hold.hold_ref)
            self.assertEqual(res.slot_ref, str(s1))
            self.assertEqual(dir2.health().holds, 0)
        finally:
            conn2.close()

    def test_build_inside_caller_transaction_is_safe(self) -> None:
        with db.transaction(self.conn):
            directory = d3.build(self.conn)
            self.assertEqual(directory.health().slots_total, 0)

    def test_d3_tables_contain_no_pii_and_hold_refs_never_match_phone_pattern(self) -> None:
        s1 = _add_slot(self.conn, self.hospital_id, "2026-12-07T10:00", "Cardiología")
        d3.set_slot_capacity(self.conn, s1, 2)
        d3.set_specialty_rule(self.conn, "Cardiología", 30)
        d3.block_day(self.conn, dt.date(2026, 12, 25), reason="HOLIDAY")
        self.impl.hold(str(s1), ttl_seconds=60)

        d3_tables = ("d3_hold", "d3_specialty_rule", "d3_slot_capacity", "d3_block", "d3_contiguous_booking")
        self.assertEqual(db.pii_report(self.conn, tables=d3_tables), [])

        for _ in range(5000):
            ref = d3.D3HospitalDirectory._new_hold_ref()
            for label, pattern in db.PII_PATTERNS.items():
                self.assertIsNone(pattern.search(ref), f"{ref} matched {label}")


class RescheduleTest(_D3Case):
    def setUp(self) -> None:
        super().setUp()
        self.s1 = _add_slot(self.conn, self.hospital_id, "2026-12-08T09:00", "Cardiología")
        self.s2 = _add_slot(self.conn, self.hospital_id, "2026-12-08T10:00", "Cardiología")
        self.s_taken = _add_slot(self.conn, self.hospital_id, "2026-12-08T11:00", "Cardiología")
        self.conn.execute("UPDATE slot SET taken = 1 WHERE id = ?", (self.s_taken,))

    def test_reschedule_active_hold_swaps_atomically(self) -> None:
        h1 = self.impl.hold(str(self.s1), ttl_seconds=60)
        h2 = self.impl.reschedule(h1.hold_ref, str(self.s2), ttl_seconds=60)
        self.assertEqual(h2.slot_ref, str(self.s2))
        self.assertEqual(self.impl.health().holds, 1)

        # s1 is free again; old hold is gone; new hold confirms s2.
        refs = [c.slot_ref for c in self.impl.search(_query()).candidates]
        self.assertEqual(refs, [str(self.s1)])
        with self.assertRaises(DomainError) as raised:
            self.impl.confirm(h1.hold_ref)
        self.assertEqual(raised.exception.code, "INVALID_HOLD")
        self.assertEqual(self.impl.confirm(h2.hold_ref).slot_ref, str(self.s2))

    def test_reschedule_hold_rolls_back_when_new_slot_taken(self) -> None:
        h1 = self.impl.hold(str(self.s1), ttl_seconds=60)
        with self.assertRaises(DomainError) as raised:
            self.impl.reschedule(h1.hold_ref, str(self.s_taken), ttl_seconds=60)
        self.assertEqual(raised.exception.code, "SLOT_TAKEN")

        # Original hold must survive intact.
        self.assertEqual(self.impl.confirm(h1.hold_ref).slot_ref, str(self.s1))

    def test_reschedule_confirmed_slot_swaps_and_rolls_back_on_failure(self) -> None:
        h1 = self.impl.hold(str(self.s1), ttl_seconds=60)
        self.impl.confirm(h1.hold_ref)

        # Failed reschedule keeps s1 confirmed (taken=1).
        with self.assertRaises(DomainError) as raised:
            self.impl.reschedule(str(self.s1), str(self.s_taken), ttl_seconds=60)
        self.assertEqual(raised.exception.code, "SLOT_TAKEN")
        self.assertEqual(
            self.conn.execute("SELECT taken FROM slot WHERE id = ?", (self.s1,)).fetchone()["taken"], 1
        )

        # Successful reschedule frees s1 and holds s2.
        h2 = self.impl.reschedule(str(self.s1), str(self.s2), ttl_seconds=60)
        self.assertEqual(
            self.conn.execute("SELECT taken FROM slot WHERE id = ?", (self.s1,)).fetchone()["taken"], 0
        )
        self.assertEqual(self.impl.confirm(h2.hold_ref).slot_ref, str(self.s2))

    def test_reschedule_inside_caller_transaction_uses_savepoint(self) -> None:
        h1 = self.impl.hold(str(self.s1), ttl_seconds=60)
        with db.transaction(self.conn):
            with self.assertRaises(DomainError):
                self.impl.reschedule(h1.hold_ref, str(self.s_taken), ttl_seconds=60)
            # Outer transaction still healthy and h1 still valid.
            res = self.impl.confirm(h1.hold_ref)
            self.assertEqual(res.slot_ref, str(self.s1))

    def test_reschedule_expired_or_unknown_hold_errors(self) -> None:
        expired = self.impl.hold(str(self.s1), ttl_seconds=0)
        with self.assertRaises(DomainError) as raised_exp:
            self.impl.reschedule(expired.hold_ref, str(self.s2), ttl_seconds=60)
        self.assertEqual(raised_exp.exception.code, "HOLD_EXPIRED")

        with self.assertRaises(DomainError) as raised_inv:
            self.impl.reschedule("HLD-NONE-000000", str(self.s2), ttl_seconds=60)
        self.assertEqual(raised_inv.exception.code, "INVALID_HOLD")


class DemoDataTest(unittest.TestCase):
    """Seeded database + D3 demo data, as in the live demo."""

    def setUp(self) -> None:
        implementations.reset()
        self._ctx = fresh_db()
        self.conn, self.path = self._ctx.__enter__()
        self.addCleanup(lambda: self._ctx.__exit__(None, None, None))
        self.addCleanup(implementations.reset)
        self.today = dt.date.today()
        seed_module.seed(self.conn, self.today, random.Random(42))
        demo_data.load(self.conn, self.today)
        self.impl = implementations.hospital_directory(self.conn)

    def test_registry_uses_the_d3_implementation(self) -> None:
        self.assertIsInstance(self.impl, d3.D3HospitalDirectory)

    def test_specialty_rule_and_overlap_demo_case(self) -> None:
        self.assertEqual(self.impl.rule_for(demo_data.OVERLAP_SPECIALTY).duration_minutes, 40)
        day = (self.today + dt.timedelta(days=demo_data.OVERLAP_DAY_OFFSET)).isoformat()
        result = self.impl.search(
            SlotQuery(
                specialty=demo_data.OVERLAP_SPECIALTY,
                city="Madrid",
                window_start=f"{day}T12:45",
                window_end=f"{day}T14:00",
                insurer_provider=None,
                limit=10,
            )
        )
        starts = [c.start_at for c in result.candidates]
        self.assertEqual(starts, [f"{day}T13:00", f"{day}T13:20"])

        first_ref, second_ref = (c.slot_ref for c in result.candidates)
        hold = self.impl.hold(first_ref, ttl_seconds=60)
        remaining = self.impl.search(
            SlotQuery(
                specialty=demo_data.OVERLAP_SPECIALTY,
                city="Madrid",
                window_start=f"{day}T12:45",
                window_end=f"{day}T14:00",
                insurer_provider=None,
                limit=10,
            )
        )
        self.assertEqual(remaining.candidates, ())
        with self.assertRaises(DomainError) as raised:
            self.impl.hold(second_ref, ttl_seconds=60)
        self.assertEqual(raised.exception.code, "SLOT_TAKEN")

        self.impl.release(hold.hold_ref)
        restored = self.impl.search(
            SlotQuery(
                specialty=demo_data.OVERLAP_SPECIALTY,
                city="Madrid",
                window_start=f"{day}T12:45",
                window_end=f"{day}T14:00",
                insurer_provider=None,
                limit=10,
            )
        )
        self.assertEqual([c.start_at for c in restored.candidates], starts)

    def test_parallel_capacity_demo_case(self) -> None:
        day = (self.today + dt.timedelta(days=demo_data.CAPACITY_DAY_OFFSET)).isoformat()
        query = SlotQuery(
            specialty=demo_data.CAPACITY_SPECIALTY,
            city="Madrid",
            window_start=f"{day}T12:45",
            window_end=f"{day}T13:30",
            insurer_provider=None,
            limit=10,
        )
        candidates = self.impl.search(query).candidates
        self.assertEqual(len(candidates), 1)
        slot_ref = candidates[0].slot_ref

        h1 = self.impl.hold(slot_ref, ttl_seconds=60)
        self.impl.confirm(h1.hold_ref)
        self.assertEqual(len(self.impl.search(query).candidates), 1)

        h2 = self.impl.hold(slot_ref, ttl_seconds=60)
        self.impl.confirm(h2.hold_ref)
        self.assertEqual(self.impl.search(query).candidates, ())

        with self.assertRaises(DomainError) as raised:
            self.impl.hold(slot_ref, ttl_seconds=60)
        self.assertEqual(raised.exception.code, "SLOT_TAKEN")

        self.impl.cancel(slot_ref)
        self.assertEqual(len(self.impl.search(query).candidates), 1)

    def test_blocked_range_and_holiday_demo_cases(self) -> None:
        blocked_day = (self.today + dt.timedelta(days=demo_data.BLOCKED_DAY_OFFSET)).isoformat()
        blocked_start = f"{blocked_day}T{demo_data.BLOCKED_SLOT_TIME}"
        blocked_row = self.conn.execute(
            """
            SELECT s.id FROM slot s JOIN hospital h ON h.id = s.hospital_id
             WHERE h.name = ? AND s.specialty = ? AND s.start_at = ?
            """,
            (demo_data.BLOCKED_HOSPITAL, demo_data.BLOCKED_SPECIALTY, blocked_start),
        ).fetchone()
        self.assertIsNotNone(blocked_row)
        blocked_search = self.impl.search(
            SlotQuery(
                specialty=demo_data.BLOCKED_SPECIALTY,
                city="Madrid",
                window_start=f"{blocked_day}T12:45",
                window_end=f"{blocked_day}T14:00",
                insurer_provider=None,
                limit=10,
            )
        )
        self.assertEqual(blocked_search.candidates, ())
        with self.assertRaises(DomainError) as raised:
            self.impl.hold(str(blocked_row["id"]), ttl_seconds=60)
        self.assertEqual(raised.exception.code, "SLOT_TAKEN")

        holiday_day = (self.today + dt.timedelta(days=demo_data.HOLIDAY_DAY_OFFSET)).isoformat()
        holiday_start = f"{holiday_day}T{demo_data.HOLIDAY_SLOT_TIME}"
        holiday_row = self.conn.execute(
            """
            SELECT s.id FROM slot s JOIN hospital h ON h.id = s.hospital_id
             WHERE h.name = ? AND s.specialty = ? AND s.start_at = ?
            """,
            (demo_data.HOLIDAY_HOSPITAL, demo_data.HOLIDAY_SPECIALTY, holiday_start),
        ).fetchone()
        self.assertIsNotNone(holiday_row)
        holiday_search = self.impl.search(
            SlotQuery(
                specialty=demo_data.HOLIDAY_SPECIALTY,
                city="Madrid",
                window_start=f"{holiday_day}T00:00",
                window_end=f"{holiday_day}T23:59",
                insurer_provider=None,
                limit=10,
            )
        )
        self.assertEqual(holiday_search.candidates, ())
        with self.assertRaises(DomainError) as raised_holiday:
            self.impl.hold(str(holiday_row["id"]), ttl_seconds=60)
        self.assertEqual(raised_holiday.exception.code, "SLOT_TAKEN")

    def test_seeded_demo_flows_keep_their_outcome(self) -> None:
        cardio = booking.match(
            self.conn,
            {
                "alias": "Lince-D3-1",
                "birth_year": 1990,
                "city": "Madrid",
                "insurance": "ALFA-1001",
                "specialty": "Cardiología",
                "window_days": 7,
            },
        )
        self.assertTrue(cardio["candidates"])

        with self.assertRaises(DomainError) as refused:
            booking.match(
                self.conn,
                {
                    "alias": "Lince-D3-2",
                    "birth_year": 1990,
                    "city": "Madrid",
                    "insurance": "GAMMA-3001",
                    "specialty": "Rehabilitación",
                    "window_days": 7,
                },
            )
        self.assertEqual(refused.exception.code, "HOSPITAL_REFUSES_INSURER")

        with self.assertRaises(DomainError) as no_slots:
            booking.match(
                self.conn,
                {
                    "alias": "Lince-D3-3",
                    "birth_year": 1990,
                    "city": "Madrid",
                    "insurance": "ALFA-1001",
                    "specialty": "Genética Clínica",
                    "window_days": 3,
                },
            )
        self.assertEqual(no_slots.exception.code, "NO_SLOTS_AVAILABLE")

        genetic_ok = booking.match(
            self.conn,
            {
                "alias": "Lince-D3-4",
                "birth_year": 1990,
                "city": "Madrid",
                "insurance": "ALFA-1001",
                "specialty": "Genética Clínica",
                "window_days": 14,
            },
        )
        self.assertTrue(genetic_ok["candidates"])

    def test_load_is_idempotent(self) -> None:
        def counts() -> tuple[int, ...]:
            return tuple(
                self.conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"]
                for table in ("slot", "d3_specialty_rule", "d3_slot_capacity", "d3_block")
            )

        before = counts()
        stats = demo_data.load(self.conn, self.today)
        self.assertEqual(stats["slots_added"], 0)
        self.assertEqual(stats["blocks_added"], 0)
        self.assertEqual(counts(), before)

    def test_demo_data_adds_no_pii_and_keeps_invariants(self) -> None:
        d3_tables = (
            "d3_hold",
            "d3_specialty_rule",
            "d3_slot_capacity",
            "d3_block",
            "d3_contiguous_booking",
        )
        self.assertEqual(db.pii_report(self.conn, tables=d3_tables), [])
        self.assertEqual(db.verify_invariants(self.conn), [])

    def test_load_requires_the_seeded_hospitals(self) -> None:
        with fresh_db() as (empty, _path):
            with self.assertRaises(RuntimeError):
                demo_data.load(empty, self.today)


if __name__ == "__main__":
    unittest.main()
