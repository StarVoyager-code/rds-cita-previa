"""D3 - hospital directory and slot engine, owned by D3 (see OWNERSHIP.md).

    domain: scheduling | impl: d3-owner | contract: v1.1 | ruleset: 2.0.0

This module replaces the reference scaffolding that D1 wrote so the flow could
be demonstrated before D3 started (recorded in OWNERSHIP.md, "Registro de
sustituciones"). It keeps the file name because the implementation registry
(``contracts/implementations.py``, frozen) already points here.

Agenda rules implemented beyond the frozen v1.1 contract
--------------------------------------------------------
1. **Duration per specialty & contiguous slots** (``d3_specialty_rule``,
   ``d3_contiguous_booking``):
   Each specialty has a consultation duration (20/30/45 min defaults, overridable
   in ``d3_specialty_rule``) and an optional ``contiguous_slots`` count with
   ``slot_step_minutes``. Holding or confirming a slot reserves the full block
   and excludes overlapping slots at the same hospital and specialty.
2. **Capacity > 1 per slot** (``d3_slot_capacity``):
   By default every slot has capacity 1. When configured with capacity > 1
   (parallel consultations at the same hour), the slot stays bookable until
   ``confirmed + active_holds == capacity``; ``slot.taken`` flips to 1 only
   when capacity is exhausted, and ``cancel()`` decrements back down.
3. **Blocked ranges / dates** (``d3_block``):
   Global holidays, hospital closures, or specialty-specific blocks (vacations,
   operating theatre, maintenance) exclude overlapping slots from ``search()``
   and reject ``hold()`` with ``SLOT_TAKEN``.
4. **Persistent holds** (``d3_hold``):
   Holds live in SQLite instead of process memory, so they survive restarts and
   are visible across connections. ``d3_hold`` stores only a random opaque
   ``hold_ref``, ``slot_id``, and ``expires_at`` (no PII; documented in
   ``PRIVACY.md``). ``health()`` reports live persisted active holds.
5. **Atomic reschedule** (``reschedule()``):
   Releases an active hold (or cancels a confirmed slot) and holds the new
   target slot inside one transaction (``BEGIN IMMEDIATE`` or ``SAVEPOINT`` if
   already inside a caller transaction). Any failure rolls back cleanly so the
   original hold or reservation is never lost.

Concurrency note: when called outside a transaction, writes acquire
``BEGIN IMMEDIATE`` so concurrent requests serialize at SQLite instead of
racing; when called inside a caller transaction (e.g. D1's ``booking.book``),
writes join it using a ``SAVEPOINT`` and check ``rowcount`` atomically.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import itertools
import json
import secrets
import sqlite3
from typing import Iterator, NamedTuple

from contracts.errors import DomainError
from contracts.scheduling_v1 import (
    VERSION as CONTRACT_VERSION,
    Catalog,
    HealthStatus,
    Hold,
    Reservation,
    SearchResult,
    SlotCandidate,
    SlotQuery,
)

RULESET_VERSION = "2.0.0"

_SLOT_TIME_FORMAT = "%Y-%m-%dT%H:%M"
_HOLD_DISPLAY_FORMAT = "%Y-%m-%dT%H:%M:%S"
_HOLD_DB_FORMAT = "%Y-%m-%dT%H:%M:%S.%f"
_MAX_SCAN = 500

DEFAULT_DURATION_MINUTES = 30
DEFAULT_SPECIALTY_DURATIONS: dict[str, int] = {
    "Dermatología": 20,
    "Oftalmología": 20,
    "ORL": 20,
    "Urología": 20,
    "Cardiología": 30,
    "Traumatología": 30,
    "Digestivo": 30,
    "Endocrinología": 30,
    "Ginecología": 30,
    "Neumología": 30,
    "Reumatología": 30,
    "Neurología": 45,
    "Rehabilitación": 45,
    "Genética Clínica": 45,
}

BLOCK_REASONS: frozenset[str] = frozenset(
    {"HOLIDAY", "VACATION", "OPERATING_THEATRE", "MAINTENANCE", "BLOCKED"}
)
ALLOWED_DURATIONS: frozenset[int] = frozenset({15, 20, 30, 40, 45, 60})
_SAFE_ALPHA = "ABCDEFGHJKLMNPQRSTUVWXYZ"

# One statement per entry: executed with conn.execute(), never executescript(),
# because executescript() commits any open transaction and build() can be
# called for the first time from inside one.
SCHEMA: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS d3_hold (
        hold_ref    TEXT    NOT NULL,
        slot_id     INTEGER NOT NULL REFERENCES slot(id) ON DELETE CASCADE,
        seq         INTEGER NOT NULL DEFAULT 0,
        expires_at  TEXT    NOT NULL,
        PRIMARY KEY (hold_ref, slot_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_d3_hold_slot ON d3_hold (slot_id)",
    "CREATE INDEX IF NOT EXISTS ix_d3_hold_expires ON d3_hold (expires_at)",
    """
    CREATE TABLE IF NOT EXISTS d3_specialty_rule (
        specialty          TEXT    PRIMARY KEY CHECK (length(specialty) BETWEEN 2 AND 60),
        duration_minutes   INTEGER NOT NULL CHECK (duration_minutes IN (15, 20, 30, 40, 45, 60)),
        contiguous_slots   INTEGER NOT NULL DEFAULT 1 CHECK (contiguous_slots >= 1),
        slot_step_minutes  INTEGER NOT NULL DEFAULT 30 CHECK (slot_step_minutes >= 5)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS d3_slot_capacity (
        slot_id    INTEGER PRIMARY KEY REFERENCES slot(id) ON DELETE CASCADE,
        capacity   INTEGER NOT NULL DEFAULT 1 CHECK (capacity >= 1),
        confirmed  INTEGER NOT NULL DEFAULT 0 CHECK (confirmed >= 0 AND confirmed <= capacity)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS d3_block (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        hospital_id  INTEGER REFERENCES hospital(id) ON DELETE CASCADE,
        specialty    TEXT,
        start_at     TEXT    NOT NULL,
        end_at       TEXT    NOT NULL,
        reason       TEXT    NOT NULL DEFAULT 'BLOCKED'
                     CHECK (reason IN ('HOLIDAY', 'VACATION', 'OPERATING_THEATRE', 'MAINTENANCE', 'BLOCKED')),
        CHECK (start_at < end_at)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_d3_block_window ON d3_block (start_at, end_at)",
    """
    CREATE TABLE IF NOT EXISTS d3_contiguous_booking (
        primary_slot_id  INTEGER NOT NULL REFERENCES slot(id) ON DELETE CASCADE,
        member_slot_id   INTEGER NOT NULL REFERENCES slot(id) ON DELETE CASCADE,
        PRIMARY KEY (primary_slot_id, member_slot_id)
    )
    """,
)

_REQUIRED_TABLES: frozenset[str] = frozenset(
    {
        "d3_hold",
        "d3_specialty_rule",
        "d3_slot_capacity",
        "d3_block",
        "d3_contiguous_booking",
    }
)


class SpecialtyRule(NamedTuple):
    duration_minutes: int
    contiguous_slots: int
    slot_step_minutes: int


_SP_COUNTER = itertools.count(1)


@contextlib.contextmanager
def _write_tx(conn: sqlite3.Connection) -> Iterator[None]:
    """Serialize standalone writes with ``BEGIN IMMEDIATE``, or nest with ``SAVEPOINT``."""
    if conn.in_transaction:
        sp = f"d3_sp_{next(_SP_COUNTER)}"
        conn.execute(f"SAVEPOINT {sp}")
        try:
            yield
        except BaseException:
            conn.execute(f"ROLLBACK TO SAVEPOINT {sp}")
            conn.execute(f"RELEASE SAVEPOINT {sp}")
            raise
        else:
            conn.execute(f"RELEASE SAVEPOINT {sp}")
    else:
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        else:
            conn.execute("COMMIT")


def ensure_schema(conn: sqlite3.Connection) -> None:
    """Create the D3 tables if any are missing (idempotent, transaction-safe)."""
    existing = {
        row["name"]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    if _REQUIRED_TABLES <= existing:
        return
    with _write_tx(conn):
        for statement in SCHEMA:
            conn.execute(statement)


# ---------------------------------------------------------------------------
# Configuration helpers used by tests, admin scripts, and seed extensions
# ---------------------------------------------------------------------------
def set_specialty_rule(
    conn: sqlite3.Connection,
    specialty: str,
    duration_minutes: int,
    contiguous_slots: int = 1,
    slot_step_minutes: int | None = None,
) -> None:
    """Configure consultation duration and contiguous-slot count for a specialty."""
    ensure_schema(conn)
    clean_spec = (specialty or "").strip()
    if not 2 <= len(clean_spec) <= 60:
        raise DomainError("VALIDATION_ERROR", {"field": "specialty"})
    if duration_minutes not in ALLOWED_DURATIONS:
        raise DomainError("VALIDATION_ERROR", {"field": "duration_minutes"})
    if contiguous_slots < 1:
        raise DomainError("VALIDATION_ERROR", {"field": "contiguous_slots"})
    if slot_step_minutes is None:
        if contiguous_slots > 1 and duration_minutes % contiguous_slots == 0:
            step = duration_minutes // contiguous_slots
        else:
            step = duration_minutes
    else:
        step = slot_step_minutes
    if step < 5:
        raise DomainError("VALIDATION_ERROR", {"field": "slot_step_minutes"})

    with _write_tx(conn):
        conn.execute(
            """
            INSERT INTO d3_specialty_rule (specialty, duration_minutes, contiguous_slots, slot_step_minutes)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(specialty) DO UPDATE SET
                duration_minutes = excluded.duration_minutes,
                contiguous_slots = excluded.contiguous_slots,
                slot_step_minutes = excluded.slot_step_minutes
            """,
            (clean_spec, int(duration_minutes), int(contiguous_slots), int(step)),
        )


def set_slot_capacity(conn: sqlite3.Connection, slot_ref: str | int, capacity: int) -> None:
    """Configure parallel capacity (> 1 for multiple doctors) on an existing slot."""
    ensure_schema(conn)
    if capacity < 1:
        raise DomainError("VALIDATION_ERROR", {"field": "capacity"})
    slot_id = D3HospitalDirectory._slot_id(str(slot_ref))

    with _write_tx(conn):
        slot_row = conn.execute("SELECT taken FROM slot WHERE id = ?", (slot_id,)).fetchone()
        if slot_row is None:
            raise DomainError("NOT_FOUND", {"slot_ref": str(slot_ref)})
        cap_row = conn.execute(
            "SELECT confirmed FROM d3_slot_capacity WHERE slot_id = ?", (slot_id,)
        ).fetchone()
        confirmed = int(cap_row["confirmed"]) if cap_row is not None else int(slot_row["taken"])
        if confirmed > capacity:
            raise DomainError("VALIDATION_ERROR", {"field": "capacity"})

        conn.execute(
            """
            INSERT INTO d3_slot_capacity (slot_id, capacity, confirmed)
            VALUES (?, ?, ?)
            ON CONFLICT(slot_id) DO UPDATE SET
                capacity = excluded.capacity,
                confirmed = excluded.confirmed
            """,
            (slot_id, int(capacity), confirmed),
        )
        new_taken = 1 if confirmed >= capacity else 0
        conn.execute("UPDATE slot SET taken = ? WHERE id = ?", (new_taken, slot_id))


def block_range(
    conn: sqlite3.Connection,
    start_at: str,
    end_at: str,
    *,
    hospital_id: int | None = None,
    specialty: str | None = None,
    reason: str = "BLOCKED",
) -> int:
    """Block a half-open time range ``[start_at, end_at)`` globally, per hospital, or per specialty."""
    ensure_schema(conn)
    if reason not in BLOCK_REASONS:
        raise DomainError("VALIDATION_ERROR", {"field": "reason"})
    try:
        start_dt = dt.datetime.strptime(start_at, _SLOT_TIME_FORMAT)
        end_dt = dt.datetime.strptime(end_at, _SLOT_TIME_FORMAT)
    except ValueError as exc:
        raise DomainError("VALIDATION_ERROR", {"field": "block_window"}) from exc
    if start_dt >= end_dt:
        raise DomainError("VALIDATION_ERROR", {"field": "block_window"})

    clean_spec = specialty.strip() if specialty else None
    with _write_tx(conn):
        cur = conn.execute(
            """
            INSERT INTO d3_block (hospital_id, specialty, start_at, end_at, reason)
            VALUES (?, ?, ?, ?, ?)
            """,
            (hospital_id, clean_spec, start_at, end_at, reason),
        )
        return int(cur.lastrowid or 0)


def block_day(
    conn: sqlite3.Connection,
    day: dt.date | str,
    *,
    hospital_id: int | None = None,
    specialty: str | None = None,
    reason: str = "HOLIDAY",
) -> int:
    """Block an entire calendar day ``[day 00:00, day+1 00:00)``."""
    target = dt.date.fromisoformat(day) if isinstance(day, str) else day
    start_at = f"{target.isoformat()}T00:00"
    end_at = f"{(target + dt.timedelta(days=1)).isoformat()}T00:00"
    return block_range(
        conn,
        start_at,
        end_at,
        hospital_id=hospital_id,
        specialty=specialty,
        reason=reason,
    )


def unblock(conn: sqlite3.Connection, block_id: int) -> None:
    """Remove a block by id (idempotent)."""
    ensure_schema(conn)
    with _write_tx(conn):
        conn.execute("DELETE FROM d3_block WHERE id = ?", (int(block_id),))


# ---------------------------------------------------------------------------
# The HospitalDirectory implementation
# ---------------------------------------------------------------------------
class D3HospitalDirectory:
    """Persistent, concurrency-safe hospital directory and slot scheduler."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    # -- inspection helpers -------------------------------------------------
    def rule_for(self, specialty: str) -> SpecialtyRule:
        """Return duration and contiguous-slot rule for ``specialty``."""
        row = self.conn.execute(
            """
            SELECT duration_minutes, contiguous_slots, slot_step_minutes
              FROM d3_specialty_rule
             WHERE specialty = ?
            """,
            (specialty,),
        ).fetchone()
        if row is not None:
            return SpecialtyRule(
                duration_minutes=int(row["duration_minutes"]),
                contiguous_slots=int(row["contiguous_slots"]),
                slot_step_minutes=int(row["slot_step_minutes"]),
            )
        duration = DEFAULT_SPECIALTY_DURATIONS.get(specialty, DEFAULT_DURATION_MINUTES)
        return SpecialtyRule(
            duration_minutes=duration,
            contiguous_slots=1,
            slot_step_minutes=duration,
        )

    # -- search -------------------------------------------------------------
    def search(self, query: SlotQuery) -> SearchResult:
        if query.limit <= 0:
            raise DomainError("VALIDATION_ERROR", {"field": "limit"})
        if not (query.specialty or "").strip() or not (query.city or "").strip():
            raise DomainError("VALIDATION_ERROR", {"field": "specialty/city"})

        self._purge_expired()
        now_db = self._now_db()
        rule = self.rule_for(query.specialty)

        rows = self.conn.execute(
            """
            SELECT s.id                  AS slot_id,
                   s.start_at            AS start_at,
                   s.specialty           AS specialty,
                   s.taken               AS taken,
                   h.id                  AS hospital_id,
                   h.name                AS name,
                   h.city                AS city,
                   h.accepted_providers  AS accepted
              FROM slot s
              JOIN hospital h ON h.id = s.hospital_id
             WHERE s.specialty = ?
               AND h.city = ?
               AND s.start_at >= ?
               AND s.start_at < ?
               AND s.taken = 0
             ORDER BY s.start_at
             LIMIT ?
            """,
            (query.specialty, query.city, query.window_start, query.window_end, _MAX_SCAN),
        ).fetchall()

        candidates: list[SlotCandidate] = []
        refused: list[str] = []
        for row in rows:
            member_ids = self._resolve_available_block(
                hospital_id=int(row["hospital_id"]),
                specialty=row["specialty"],
                start_at=row["start_at"],
                rule=rule,
                now_db=now_db,
            )
            if member_ids is None:
                continue

            if not self._accepts(row["accepted"], query.insurer_provider):
                if row["name"] not in refused:
                    refused.append(row["name"])
                continue

            candidates.append(
                SlotCandidate(
                    slot_ref=str(row["slot_id"]),
                    hospital_ref=str(row["hospital_id"]),
                    hospital_name=row["name"],
                    city=row["city"],
                    specialty=row["specialty"],
                    start_at=row["start_at"],
                )
            )

        return SearchResult(
            candidates=tuple(candidates[: query.limit]),
            refused_hospitals=tuple(refused),
        )

    # -- hold / confirm / release / cancel / reschedule ---------------------
    def hold(self, slot_ref: str, ttl_seconds: int) -> Hold:
        slot_id = self._slot_id(slot_ref)
        with _write_tx(self.conn):
            return self._hold_locked(slot_id, slot_ref, ttl_seconds)

    def confirm(self, hold_ref: str) -> Reservation:
        expired = False
        reservation: Reservation | None = None

        with _write_tx(self.conn):
            rows = self.conn.execute(
                """
                SELECT slot_id, expires_at
                  FROM d3_hold
                 WHERE hold_ref = ?
                 ORDER BY seq
                """,
                (hold_ref,),
            ).fetchall()
            if not rows:
                raise DomainError("INVALID_HOLD", {"hold_ref": hold_ref})

            expires_at = dt.datetime.fromisoformat(rows[0]["expires_at"])
            if dt.datetime.now() >= expires_at:
                self.conn.execute("DELETE FROM d3_hold WHERE hold_ref = ?", (hold_ref,))
                expired = True
            else:
                slot_ids = [int(r["slot_id"]) for r in rows]
                primary_slot_id = slot_ids[0]
                for sid in slot_ids:
                    self._claim_slot_locked(sid)

                if len(slot_ids) > 1:
                    for sid in slot_ids:
                        self.conn.execute(
                            """
                            INSERT OR IGNORE INTO d3_contiguous_booking (primary_slot_id, member_slot_id)
                            VALUES (?, ?)
                            """,
                            (primary_slot_id, sid),
                        )

                self.conn.execute("DELETE FROM d3_hold WHERE hold_ref = ?", (hold_ref,))
                info = self.conn.execute(
                    """
                    SELECT s.start_at, s.specialty, h.name, h.city
                      FROM slot s JOIN hospital h ON h.id = s.hospital_id
                     WHERE s.id = ?
                    """,
                    (primary_slot_id,),
                ).fetchone()
                reservation = Reservation(
                    reservation_ref=f"RSV-{hold_ref}",
                    slot_ref=str(primary_slot_id),
                    hospital_name=info["name"],
                    city=info["city"],
                    specialty=info["specialty"],
                    start_at=info["start_at"],
                )

        if expired:
            raise DomainError("HOLD_EXPIRED", {"hold_ref": hold_ref})
        assert reservation is not None
        return reservation

    def release(self, hold_ref: str) -> None:
        with _write_tx(self.conn):
            self.conn.execute("DELETE FROM d3_hold WHERE hold_ref = ?", (hold_ref,))

    def cancel(self, slot_ref: str) -> None:
        slot_id = self._slot_id(slot_ref)
        with _write_tx(self.conn):
            self._cancel_locked(slot_id, slot_ref)

    def reschedule(
        self, old_ref: str, new_slot_ref: str, ttl_seconds: int = 120
    ) -> Hold:
        """Atomically release a hold or cancel a slot, and hold ``new_slot_ref``.

        Runs inside one transaction (``BEGIN IMMEDIATE`` or ``SAVEPOINT``). If
        holding ``new_slot_ref`` fails for any reason (e.g. ``SLOT_TAKEN`` or
        ``NOT_FOUND``), the transaction rolls back so ``old_ref`` stays intact.
        """
        new_slot_id = self._slot_id(new_slot_ref)
        is_int_slot = self._try_slot_id(old_ref) is not None
        expired = False
        result_hold: Hold | None = None

        with _write_tx(self.conn):
            if is_int_slot:
                self._purge_expired_locked()
                old_slot_id = self._slot_id(old_ref)
                self._cancel_locked(old_slot_id, old_ref)
                result_hold = self._hold_locked(new_slot_id, new_slot_ref, ttl_seconds)
            else:
                row = self.conn.execute(
                    "SELECT expires_at FROM d3_hold WHERE hold_ref = ? LIMIT 1", (old_ref,)
                ).fetchone()
                if row is None:
                    raise DomainError("INVALID_HOLD", {"hold_ref": old_ref})
                if dt.datetime.now() >= dt.datetime.fromisoformat(row["expires_at"]):
                    self.conn.execute("DELETE FROM d3_hold WHERE hold_ref = ?", (old_ref,))
                    expired = True
                else:
                    self.conn.execute("DELETE FROM d3_hold WHERE hold_ref = ?", (old_ref,))
                    result_hold = self._hold_locked(new_slot_id, new_slot_ref, ttl_seconds)

        if expired:
            raise DomainError("HOLD_EXPIRED", {"hold_ref": old_ref})
        assert result_hold is not None
        return result_hold

    def catalog(self) -> Catalog:
        cities = tuple(
            row["city"]
            for row in self.conn.execute("SELECT DISTINCT city FROM hospital ORDER BY city")
        )
        specialties = tuple(
            row["specialty"]
            for row in self.conn.execute(
                "SELECT DISTINCT specialty FROM slot ORDER BY specialty"
            )
        )
        return Catalog(cities=cities, specialties=specialties)

    # -- health -------------------------------------------------------------
    def health(self) -> HealthStatus:
        self._purge_expired()
        now_db = self._now_db()
        total = self.conn.execute("SELECT COUNT(*) AS n FROM slot").fetchone()["n"]
        holds = self.conn.execute(
            "SELECT COUNT(DISTINCT hold_ref) AS n FROM d3_hold WHERE expires_at > ?",
            (now_db,),
        ).fetchone()["n"]

        free_rows = self.conn.execute(
            """
            SELECT s.id AS slot_id,
                   COALESCE(c.capacity, 1) AS capacity,
                   COALESCE(c.confirmed, 0) AS confirmed,
                   (SELECT COUNT(*) FROM d3_hold h
                     WHERE h.slot_id = s.id AND h.expires_at > ?) AS active_holds
              FROM slot s
              LEFT JOIN d3_slot_capacity c ON c.slot_id = s.id
             WHERE s.taken = 0
            """,
            (now_db,),
        ).fetchall()
        slots_free = sum(
            1
            for row in free_rows
            if int(row["confirmed"]) + int(row["active_holds"]) < int(row["capacity"])
        )
        return HealthStatus(
            version=CONTRACT_VERSION,
            impl=self.__class__.__name__,
            slots_total=int(total),
            slots_free=int(slots_free),
            holds=int(holds),
        )

    # -- internals ----------------------------------------------------------
    def _hold_locked(self, slot_id: int, slot_ref: str, ttl_seconds: int) -> Hold:
        self._purge_expired_locked()
        now = dt.datetime.now()
        now_db = now.strftime(_HOLD_DB_FORMAT)

        row = self.conn.execute(
            """
            SELECT id, hospital_id, specialty, start_at, taken
              FROM slot
             WHERE id = ?
            """,
            (slot_id,),
        ).fetchone()
        if row is None:
            raise DomainError("NOT_FOUND", {"slot_ref": slot_ref})

        rule = self.rule_for(row["specialty"])
        member_ids = self._resolve_available_block(
            hospital_id=int(row["hospital_id"]),
            specialty=row["specialty"],
            start_at=row["start_at"],
            rule=rule,
            now_db=now_db,
        )
        if member_ids is None:
            raise DomainError("SLOT_TAKEN", {"slot_ref": slot_ref})

        expires_at = now + dt.timedelta(seconds=max(0, int(ttl_seconds)))
        expires_db = expires_at.strftime(_HOLD_DB_FORMAT)
        hold_ref = self._new_hold_ref()

        for seq, sid in enumerate(member_ids):
            self.conn.execute(
                """
                INSERT INTO d3_hold (hold_ref, slot_id, seq, expires_at)
                VALUES (?, ?, ?, ?)
                """,
                (hold_ref, sid, seq, expires_db),
            )

        return Hold(
            hold_ref=hold_ref,
            slot_ref=slot_ref,
            expires_at=expires_at.strftime(_HOLD_DISPLAY_FORMAT),
        )

    def _claim_slot_locked(self, slot_id: int) -> None:
        cap_row = self.conn.execute(
            "SELECT capacity, confirmed FROM d3_slot_capacity WHERE slot_id = ?",
            (slot_id,),
        ).fetchone()
        if cap_row is None:
            cursor = self.conn.execute(
                "UPDATE slot SET taken = 1 WHERE id = ? AND taken = 0",
                (slot_id,),
            )
            if cursor.rowcount == 0:
                raise DomainError("SLOT_TAKEN", {"slot_ref": str(slot_id)})
            return

        capacity = int(cap_row["capacity"])
        if capacity == 1:
            cursor = self.conn.execute(
                "UPDATE slot SET taken = 1 WHERE id = ? AND taken = 0",
                (slot_id,),
            )
            if cursor.rowcount == 0:
                raise DomainError("SLOT_TAKEN", {"slot_ref": str(slot_id)})
            self.conn.execute(
                "UPDATE d3_slot_capacity SET confirmed = 1 WHERE slot_id = ?",
                (slot_id,),
            )
            return

        # Capacity > 1: increment confirmed atomically, flip taken=1 only when full.
        slot_row = self.conn.execute(
            "SELECT taken FROM slot WHERE id = ?", (slot_id,)
        ).fetchone()
        if slot_row is None or slot_row["taken"]:
            raise DomainError("SLOT_TAKEN", {"slot_ref": str(slot_id)})

        cursor = self.conn.execute(
            """
            UPDATE d3_slot_capacity
               SET confirmed = confirmed + 1
             WHERE slot_id = ? AND confirmed < capacity
            """,
            (slot_id,),
        )
        if cursor.rowcount == 0:
            raise DomainError("SLOT_TAKEN", {"slot_ref": str(slot_id)})

        updated = self.conn.execute(
            "SELECT confirmed, capacity FROM d3_slot_capacity WHERE slot_id = ?",
            (slot_id,),
        ).fetchone()
        if int(updated["confirmed"]) >= int(updated["capacity"]):
            self.conn.execute("UPDATE slot SET taken = 1 WHERE id = ?", (slot_id,))

    def _cancel_locked(self, slot_id: int, slot_ref: str) -> None:
        row = self.conn.execute("SELECT taken FROM slot WHERE id = ?", (slot_id,)).fetchone()
        if row is None:
            raise DomainError("NOT_FOUND", {"slot_ref": slot_ref})

        members = self.conn.execute(
            "SELECT member_slot_id FROM d3_contiguous_booking WHERE primary_slot_id = ?",
            (slot_id,),
        ).fetchall()
        member_ids = [int(r["member_slot_id"]) for r in members] if members else [slot_id]
        if members:
            self.conn.execute(
                "DELETE FROM d3_contiguous_booking WHERE primary_slot_id = ?",
                (slot_id,),
            )

        for mid in member_ids:
            cap_row = self.conn.execute(
                "SELECT capacity, confirmed FROM d3_slot_capacity WHERE slot_id = ?",
                (mid,),
            ).fetchone()
            if cap_row is not None and int(cap_row["capacity"]) > 1:
                if int(cap_row["confirmed"]) > 0:
                    self.conn.execute(
                        "UPDATE d3_slot_capacity SET confirmed = confirmed - 1 WHERE slot_id = ?",
                        (mid,),
                    )
                self.conn.execute("UPDATE slot SET taken = 0 WHERE id = ?", (mid,))
            else:
                if cap_row is not None:
                    self.conn.execute(
                        "UPDATE d3_slot_capacity SET confirmed = 0 WHERE slot_id = ?",
                        (mid,),
                    )
                self.conn.execute("UPDATE slot SET taken = 0 WHERE id = ?", (mid,))
                self.conn.execute("DELETE FROM d3_hold WHERE slot_id = ?", (mid,))

    def _resolve_available_block(
        self,
        *,
        hospital_id: int,
        specialty: str,
        start_at: str,
        rule: SpecialtyRule,
        now_db: str,
    ) -> list[int] | None:
        """Return contiguous slot IDs if the whole block is free, unblocked, and non-overlapping."""
        try:
            start_dt = dt.datetime.strptime(start_at, _SLOT_TIME_FORMAT)
        except ValueError:
            return None

        expected_times = [
            (start_dt + dt.timedelta(minutes=idx * rule.slot_step_minutes)).strftime(_SLOT_TIME_FORMAT)
            for idx in range(rule.contiguous_slots)
        ]

        placeholders = ", ".join("?" for _ in expected_times)
        slot_rows = self.conn.execute(
            f"""
            SELECT s.id AS slot_id,
                   s.start_at AS start_at,
                   s.taken AS taken,
                   COALESCE(c.capacity, 1) AS capacity,
                   COALESCE(c.confirmed, 0) AS confirmed,
                   (SELECT COUNT(*) FROM d3_hold h
                     WHERE h.slot_id = s.id AND h.expires_at > ?) AS active_holds
              FROM slot s
              LEFT JOIN d3_slot_capacity c ON c.slot_id = s.id
             WHERE s.hospital_id = ?
               AND s.specialty = ?
               AND s.start_at IN ({placeholders})
             ORDER BY s.start_at
            """,
            (now_db, hospital_id, specialty, *expected_times),
        ).fetchall()

        if len(slot_rows) != rule.contiguous_slots:
            return None

        by_time = {r["start_at"]: r for r in slot_rows}
        member_ids: list[int] = []
        for t in expected_times:
            r = by_time.get(t)
            if r is None or r["taken"]:
                return None
            if int(r["confirmed"]) + int(r["active_holds"]) >= int(r["capacity"]):
                return None
            member_ids.append(int(r["slot_id"]))

        span_minutes = max(rule.duration_minutes, rule.contiguous_slots * rule.slot_step_minutes)
        block_end = (start_dt + dt.timedelta(minutes=span_minutes)).strftime(_SLOT_TIME_FORMAT)

        # 1. Blocked ranges (global, hospital-wide, or hospital+specialty).
        blocked = self.conn.execute(
            """
            SELECT 1 FROM d3_block
             WHERE (hospital_id IS NULL OR hospital_id = ?)
               AND (specialty IS NULL OR specialty = ?)
               AND start_at < ?
               AND end_at > ?
             LIMIT 1
            """,
            (hospital_id, specialty, block_end, start_at),
        ).fetchone()
        if blocked is not None:
            return None

        # 2. Overlap with any occupied/full external slot of the same hospital & specialty.
        lookback_start = (start_dt - dt.timedelta(minutes=rule.duration_minutes)).strftime(
            _SLOT_TIME_FORMAT
        )
        member_id_set = set(member_ids)
        nearby = self.conn.execute(
            """
            SELECT s.id AS slot_id,
                   s.start_at AS start_at,
                   s.taken AS taken,
                   COALESCE(c.capacity, 1) AS capacity,
                   COALESCE(c.confirmed, 0) AS confirmed,
                   (SELECT COUNT(*) FROM d3_hold h
                     WHERE h.slot_id = s.id AND h.expires_at > ?) AS active_holds
              FROM slot s
              LEFT JOIN d3_slot_capacity c ON c.slot_id = s.id
             WHERE s.hospital_id = ?
               AND s.specialty = ?
               AND s.start_at > ?
               AND s.start_at < ?
            """,
            (now_db, hospital_id, specialty, lookback_start, block_end),
        ).fetchall()

        for other in nearby:
            other_id = int(other["slot_id"])
            if other_id in member_id_set:
                continue
            is_occupied = bool(other["taken"]) or (
                int(other["confirmed"]) + int(other["active_holds"]) >= int(other["capacity"])
            )
            if not is_occupied:
                continue
            try:
                other_start = dt.datetime.strptime(other["start_at"], _SLOT_TIME_FORMAT)
            except ValueError:
                continue
            other_end = (other_start + dt.timedelta(minutes=rule.duration_minutes)).strftime(
                _SLOT_TIME_FORMAT
            )
            if other["start_at"] < block_end and other_end > start_at:
                return None

        return member_ids

    def _purge_expired(self) -> None:
        now_db = self._now_db()
        # Fast read check so read-only calls avoid taking a write lock when nothing expired.
        has_expired = self.conn.execute(
            "SELECT 1 FROM d3_hold WHERE expires_at <= ? LIMIT 1",
            (now_db,),
        ).fetchone()
        if has_expired is None:
            return
        with _write_tx(self.conn):
            self._purge_expired_locked()

    def _purge_expired_locked(self) -> None:
        self.conn.execute(
            "DELETE FROM d3_hold WHERE expires_at <= ?",
            (self._now_db(),),
        )

    @staticmethod
    def _now_db() -> str:
        return dt.datetime.now().strftime(_HOLD_DB_FORMAT)

    @staticmethod
    def _new_hold_ref() -> str:
        # Letters + 6 hex chars ensures 9+ consecutive digits can never appear (PII scan safe).
        prefix = "".join(secrets.choice(_SAFE_ALPHA) for _ in range(4))
        return f"HLD-{prefix}-{secrets.token_hex(3).upper()}"

    @staticmethod
    def _try_slot_id(slot_ref: str) -> int | None:
        try:
            return int(slot_ref)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _slot_id(slot_ref: str) -> int:
        parsed = D3HospitalDirectory._try_slot_id(slot_ref)
        if parsed is None:
            raise DomainError("NOT_FOUND", {"slot_ref": slot_ref})
        return parsed

    @staticmethod
    def _accepts(accepted_json: str | None, provider: str | None) -> bool:
        if not provider or accepted_json is None:
            return True
        try:
            accepted = json.loads(accepted_json)
        except json.JSONDecodeError:
            return True  # a malformed row must not hide the hospital silently
        return provider in accepted


def build(conn: sqlite3.Connection) -> D3HospitalDirectory:
    """Factory used by ``contracts.implementations`` (receives the connection, never opens it)."""
    ensure_schema(conn)
    return D3HospitalDirectory(conn)
