"""D3 - reference implementation of the hospital directory and slot engine.

    domain: scheduling | impl: reference-scaffolding | contract: v1.0
    owner: D3 (see OWNERSHIP.md) | replaceable: yes

What this file deliberately does NOT do (the domain owner's job):

    TODO(owner D3): duration per specialty and contiguous slots.
    TODO(owner D3): capacity > 1 per slot (several doctors at the same hour).
    TODO(owner D3): blocked dates (holidays, operating theatre, holidays).
    TODO(owner D3): persistent holds. These live in memory: a restart drops them
        (health() reports holds=0). A persistent version needs a `hold` table,
        which is a schema + PRIVACY.md change.
    TODO(owner D3): reschedule as release + hold inside one transaction.

Concurrency note: the claim is the single statement
``UPDATE slot SET taken = 1 WHERE id = ? AND taken = 0`` plus ``rowcount``.
No BEGIN here on purpose: if the caller (D1) already opened a transaction, this
statement joins it, so "confirm the hold + store the appointment" can be made
atomic by the orchestrator. Read-modify-write in Python would be the bug.
"""

from __future__ import annotations

import itertools
import json
import secrets
import sqlite3
from datetime import datetime, timedelta
from typing import NamedTuple

from contracts.errors import DomainError
from contracts.scheduling_v1 import (
    Catalog,
    Hold,
    HealthStatus,
    Reservation,
    SearchResult,
    SlotCandidate,
    SlotQuery,
)

_HOLD_TIME_FORMAT = "%Y-%m-%dT%H:%M:%S"
_MAX_SCAN = 200  # hard stop so a huge window cannot make the demo hang


class _StoredHold(NamedTuple):
    hold_ref: str
    slot_ref: str
    expires_at: datetime


class ReferenceHospitalDirectory:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self._holds: dict[str, _StoredHold] = {}
        self._slot_to_hold: dict[str, str] = {}
        self._counter = itertools.count(1)

    # -- search -------------------------------------------------------------
    def search(self, query: SlotQuery) -> SearchResult:
        if query.limit <= 0:
            raise DomainError("VALIDATION_ERROR", {"field": "limit"})
        if not (query.specialty or "").strip() or not (query.city or "").strip():
            raise DomainError("VALIDATION_ERROR", {"field": "specialty/city"})
        self._purge_expired()

        rows = self.conn.execute(
            """
            SELECT s.id           AS slot_id,
                   s.start_at     AS start_at,
                   s.specialty    AS specialty,
                   h.id           AS hospital_id,
                   h.name         AS name,
                   h.city         AS city,
                   h.accepted_providers AS accepted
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
            slot_ref = str(row["slot_id"])
            if slot_ref in self._slot_to_hold:
                continue  # held by someone (possibly this session)
            if not self._accepts(row["accepted"], query.insurer_provider):
                if row["name"] not in refused:
                    refused.append(row["name"])
                continue
            candidates.append(
                SlotCandidate(
                    slot_ref=slot_ref,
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

    # -- hold / confirm / release ------------------------------------------
    def hold(self, slot_ref: str, ttl_seconds: int) -> Hold:
        self._purge_expired()
        slot_id = self._slot_id(slot_ref)

        row = self.conn.execute("SELECT taken FROM slot WHERE id = ?", (slot_id,)).fetchone()
        if row is None:
            raise DomainError("NOT_FOUND", {"slot_ref": slot_ref})
        if row["taken"] or slot_ref in self._slot_to_hold:
            raise DomainError("SLOT_TAKEN", {"slot_ref": slot_ref})

        expires_at = datetime.now() + timedelta(seconds=max(0, int(ttl_seconds)))
        hold_ref = f"H{next(self._counter):06d}{secrets.token_hex(3)}"
        stored = _StoredHold(hold_ref=hold_ref, slot_ref=slot_ref, expires_at=expires_at)
        self._holds[hold_ref] = stored
        self._slot_to_hold[slot_ref] = hold_ref
        return Hold(
            hold_ref=hold_ref,
            slot_ref=slot_ref,
            expires_at=expires_at.strftime(_HOLD_TIME_FORMAT),
        )

    def confirm(self, hold_ref: str) -> Reservation:
        stored = self._holds.get(hold_ref)
        if stored is None:
            raise DomainError("INVALID_HOLD", {"hold_ref": hold_ref})
        if datetime.now() >= stored.expires_at:
            self._drop(hold_ref)
            raise DomainError("HOLD_EXPIRED", {"hold_ref": hold_ref})

        slot_id = self._slot_id(stored.slot_ref)
        cursor = self.conn.execute(
            "UPDATE slot SET taken = 1 WHERE id = ? AND taken = 0", (slot_id,)
        )
        if cursor.rowcount == 0:
            self._drop(hold_ref)
            raise DomainError("SLOT_TAKEN", {"slot_ref": stored.slot_ref})

        row = self.conn.execute(
            """
            SELECT s.start_at, s.specialty, h.name, h.city
              FROM slot s JOIN hospital h ON h.id = s.hospital_id
             WHERE s.id = ?
            """,
            (slot_id,),
        ).fetchone()
        self._drop(hold_ref)
        return Reservation(
            reservation_ref=f"RSV-{hold_ref}",
            slot_ref=stored.slot_ref,
            hospital_name=row["name"],
            city=row["city"],
            specialty=row["specialty"],
            start_at=row["start_at"],
        )

    def release(self, hold_ref: str) -> None:
        self._drop(hold_ref)

    def cancel(self, slot_ref: str) -> None:
        slot_id = self._slot_id(slot_ref)
        row = self.conn.execute("SELECT taken FROM slot WHERE id = ?", (slot_id,)).fetchone()
        if row is None:
            raise DomainError("NOT_FOUND", {"slot_ref": slot_ref})
        # Idempotent: an already-free slot is a no-op, not an error.
        self.conn.execute("UPDATE slot SET taken = 0 WHERE id = ?", (slot_id,))
        hold_ref = self._slot_to_hold.pop(slot_ref, None)
        if hold_ref:
            self._holds.pop(hold_ref, None)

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
        total = self.conn.execute("SELECT COUNT(*) AS n FROM slot").fetchone()["n"]
        free = self.conn.execute("SELECT COUNT(*) AS n FROM slot WHERE taken = 0").fetchone()["n"]
        return HealthStatus(
            version="1.0",
            impl=self.__class__.__name__,
            slots_total=int(total),
            slots_free=int(free) - len(self._slot_to_hold),
            holds=len(self._holds),
        )

    # -- internals ----------------------------------------------------------
    @staticmethod
    def _slot_id(slot_ref: str) -> int:
        try:
            return int(slot_ref)
        except (TypeError, ValueError) as exc:
            raise DomainError("NOT_FOUND", {"slot_ref": slot_ref}) from exc

    @staticmethod
    def _accepts(accepted_json: str | None, provider: str | None) -> bool:
        if not provider or accepted_json is None:
            return True
        try:
            accepted = json.loads(accepted_json)
        except json.JSONDecodeError:
            return True  # a malformed row must not hide the hospital silently
        return provider in accepted

    def _drop(self, hold_ref: str) -> None:
        stored = self._holds.pop(hold_ref, None)
        if stored is not None:
            self._slot_to_hold.pop(stored.slot_ref, None)

    def _purge_expired(self) -> None:
        now = datetime.now()
        for hold_ref, stored in list(self._holds.items()):
            if stored.expires_at <= now:
                self._drop(hold_ref)


def build(conn: sqlite3.Connection) -> ReferenceHospitalDirectory:
    """Factory used by `contracts.implementations`."""
    return ReferenceHospitalDirectory(conn)
