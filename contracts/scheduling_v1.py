"""D3 contract - hospital directory and slot scheduling (version 1.1).

Changes in 1.1 (2026-11-25, before any implementation was handed over)
----------------------------------------------------------------------
* added ``catalog()``: the UI needs the list of cities and specialties, and
  letting D1 read the ``hospital`` table would have blurred the ownership rule;
* added ``cancel(slot_ref)``: the 1.0 contract could book but not un-book.
  Orchestration found the gap - a confirmed appointment could never free its
  slot, so "cancelar" would have leaked availability until D+9. ``cancel``
  takes the *slot* reference, not the reservation reference, so it keeps
  working after a restart (reservations live in memory; slots do not).

Domain boundary
---------------
Input:  a ``SlotQuery`` (specialty, city, time window, insurer name).
Output: candidates, then a two-phase reservation (``hold`` -> ``confirm``).

D3 owns the ``hospital`` and ``slot`` tables. Nobody else writes them: not D1,
not D2. That is what makes "the slot cannot be booked twice" a property of one
module instead of a hope spread across three.

Why hold/confirm instead of a single book()
-------------------------------------------
Between "the patient sees a slot" and "the patient clicks confirm" another
patient may grab it. A hold gives the slot a short lease, so the losing
request gets ``SLOT_TAKEN`` at hold time - before any personal data is stored -
instead of after the confirmation e-mail is imagined to have been sent.

Hold state lifetime
-------------------
Implementations may keep holds in memory (the reference one does). Then a
process restart drops them, and ``health()`` must report ``holds: 0``. A
persistent implementation is the domain owner's call; if it adopts one, it
adds a ``hold`` table and documents it in ``PRIVACY.md`` (data minimisation
applies to holds too: no patient identifier, only a random reference).

HTTP mapping (reserved, deliberately NOT implemented)
-----------------------------------------------------
    POST   /scheduling/v1/search             SlotQuery      -> SearchResult
    POST   /scheduling/v1/hold               {slot_ref, ttl_seconds} -> Hold
    POST   /scheduling/v1/hold/{ref}/confirm -> Reservation
    DELETE /scheduling/v1/hold/{ref}         -> 204
    GET    /scheduling/v1/health             -> HealthStatus
"""

from __future__ import annotations

import sqlite3
from typing import NamedTuple, Protocol, runtime_checkable

VERSION = "1.1"


class Catalog(NamedTuple):
    """What the intake form can offer, straight from D3's own tables."""

    cities: tuple[str, ...]
    specialties: tuple[str, ...]


class SlotQuery(NamedTuple):
    specialty: str
    city: str
    window_start: str  # ISO local, inclusive
    window_end: str    # ISO local, exclusive
    insurer_provider: str | None  # None = do not filter by insurer acceptance
    limit: int = 20


class SlotCandidate(NamedTuple):
    slot_ref: str        # opaque handle, stable for the lifetime of the slot
    hospital_ref: str
    hospital_name: str
    city: str
    specialty: str
    start_at: str        # ISO local, minute precision


class SearchResult(NamedTuple):
    """Empty ``candidates`` is a normal answer, not an error.

    ``refused_hospitals`` names the hospitals that were excluded because they
    do not work with the patient's insurer. D1 needs those names to say
    "Clínica X no acepta tu aseguradora" instead of the useless "no slots",
    which is a completely different message for the patient.
    """

    candidates: tuple[SlotCandidate, ...]
    refused_hospitals: tuple[str, ...]


class Hold(NamedTuple):
    hold_ref: str
    slot_ref: str
    expires_at: str  # ISO local


class Reservation(NamedTuple):
    reservation_ref: str
    slot_ref: str
    hospital_name: str
    city: str
    specialty: str
    start_at: str


class HealthStatus(NamedTuple):
    version: str
    impl: str
    slots_total: int
    slots_free: int
    holds: int


@runtime_checkable
class HospitalDirectory(Protocol):
    """Implement this class to own D3.

    Constructor convention: ``Implementation(conn: sqlite3.Connection)``.
    """

    def search(self, query: SlotQuery) -> SearchResult:
        """Free slots matching the query, sorted by ``start_at`` ascending.

        Must exclude slots whose hospital does not accept ``insurer_provider``
        and report those hospitals in ``refused_hospitals``.
        """
        ...

    def hold(self, slot_ref: str, ttl_seconds: int) -> Hold:
        """Lease a slot atomically.

        Raises ``DomainError("SLOT_TAKEN")`` if another request won the race,
        ``DomainError("NOT_FOUND")`` for an unknown ``slot_ref``.
        """
        ...

    def confirm(self, hold_ref: str) -> Reservation:
        """Turn a hold into a reservation.

        Raises ``DomainError("INVALID_HOLD")`` for an unknown reference and
        ``DomainError("HOLD_EXPIRED")`` when the lease has run out (the slot is
        released, not silently lost).
        """
        ...

    def release(self, hold_ref: str) -> None:
        """Give the slot back. Idempotent: releasing twice, or releasing an
        unknown reference, is not an error (cancellation must be retry-safe)."""
        ...

    def cancel(self, slot_ref: str) -> None:
        """Free an already confirmed slot (the patient cancelled).

        Idempotent by design: cancelling twice, or cancelling a slot that is
        already free, is not an error - a double click must not produce a
        support ticket. Raises ``DomainError("NOT_FOUND")`` only for a slot
        reference that does not exist at all.
        """
        ...

    def catalog(self) -> Catalog:
        """Cities and specialties that currently have bookable slots.

        D1 renders the intake form from this, so the form cannot offer a
        specialty that no hospital provides.
        """
        ...

    def health(self) -> HealthStatus:
        ...


def implementation(conn: sqlite3.Connection) -> HospitalDirectory:
    """Return the configured D3 implementation (see ``contracts.implementations``)."""
    from . import implementations

    return implementations.hospital_directory(conn)
