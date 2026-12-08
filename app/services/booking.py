"""D1 orchestration - the only module that knows both domains exist.

Everything else in the system is a leaf: the web layer renders, D2 decides
eligibility, D3 owns availability. This file is where a patient's single form
becomes an appointment, and it is deliberately the only place with that kind of
knowledge - which is why replacing D2 or D3 never touches it.

Atomicity
---------
``book()`` opens ONE transaction that covers: claim the slot (D3), store the
patient, store the appointment, write the audit row. Because D3 does not open
its own transaction, its ``UPDATE slot ... WHERE taken = 0`` joins ours. If
anything fails, the slot claim rolls back with everything else - no orphan
"taken" slot.

Nothing personal is stored before the booking succeeds: a rejected policy or a
full agenda leaves no patient row behind.
"""

from __future__ import annotations

import datetime as dt
import sqlite3
from dataclasses import dataclass
from typing import Any

from app import audit, db, security
from contracts import implementations
from contracts.errors import DomainError
from contracts.insurance_v1 import EligibilityRequest
from contracts.scheduling_v1 import SlotQuery

CONFIRMATION_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CONFIRMATION_PREFIX = "RDS-"
HOLD_TTL_SECONDS = 120
WINDOW_CHOICES = (3, 7, 14)
MAX_WINDOW_DAYS = 14


@dataclass(frozen=True)
class Intake:
    """The one form the patient fills exactly once (BRIEF section 4, step 1)."""

    alias: str
    birth_year: int
    city: str
    insurance: str
    specialty: str
    window_days: int


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------
def _text(payload: dict[str, Any], field: str) -> str:
    value = payload.get(field)
    if not isinstance(value, str) or not value.strip():
        raise DomainError("VALIDATION_ERROR", {"field": field})
    return value.strip()


def _int(payload: dict[str, Any], field: str) -> int:
    value = payload.get(field)
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise DomainError("VALIDATION_ERROR", {"field": field}) from exc


def parse_intake(payload: dict[str, Any], today: dt.date | None = None) -> Intake:
    """Validate the form. Raises ``DomainError`` with the offending field."""
    alias = _text(payload, "alias")
    if not 3 <= len(alias) <= 32:
        raise DomainError("VALIDATION_ERROR", {"field": "alias"})
    # The alias is the one free-text field a patient writes about themselves.
    # Refuse anything shaped like an e-mail or a phone number: that is how real
    # identities leak into a "pseudonymous" system.
    if "@" in alias or any(pattern.search(alias) for pattern in db.PII_PATTERNS.values()):
        raise DomainError("VALIDATION_ERROR", {"field": "alias"})

    current_year = (today or dt.date.today()).year
    birth_year = _int(payload, "birth_year")
    if not 1900 <= birth_year <= current_year:
        raise DomainError("VALIDATION_ERROR", {"field": "birth_year"})

    city = _text(payload, "city")
    specialty = _text(payload, "specialty")
    window_days = _int(payload, "window_days")
    if window_days not in WINDOW_CHOICES:
        raise DomainError("VALIDATION_ERROR", {"field": "window_days"})

    insurance = _text(payload, "insurance")
    security.validate_insurance(insurance)  # raises INVALID_POLICY_FORMAT

    return Intake(
        alias=alias,
        birth_year=birth_year,
        city=city,
        insurance=security.normalize_insurance(insurance),
        specialty=specialty,
        window_days=window_days,
    )


# ---------------------------------------------------------------------------
# Step 2 + 3: eligibility, then matching
# ---------------------------------------------------------------------------
def match(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    """Verify the policy and return candidate slots. Stores nothing personal."""
    intake = parse_intake(payload)
    # Say it now, not after the patient has chosen and reviewed a slot. book()
    # keeps its own check: another patient can take the alias in between.
    if conn.execute("SELECT 1 FROM patient WHERE alias = ?", (intake.alias,)).fetchone():
        raise DomainError("ALIAS_TAKEN", {"alias": intake.alias})
    catalog = implementations.hospital_directory(conn).catalog()
    if intake.city not in catalog.cities:
        raise DomainError("VALIDATION_ERROR", {"field": "city"})
    if intake.specialty not in catalog.specialties:
        raise DomainError("VALIDATION_ERROR", {"field": "specialty"})

    digest = security.hash_insurance(intake.insurance)
    verification = implementations.insurance_provider(conn).verify(
        EligibilityRequest(policy_hash=digest, specialty=intake.specialty)
    )

    if not verification.ok:
        with db.transaction(conn):
            audit.write(
                conn,
                "anon",
                audit.INSURANCE_REJECTED,
                f"policy:{digest[:8]}",
                detail=verification.reason,
            )
        raise DomainError(
            verification.reason or "INTERNAL_ERROR",
            {
                "provider": verification.provider,
                "specialty": intake.specialty,
                "coverage": ", ".join(verification.coverage),
                "last4": security.last4(intake.insurance),
            },
        )

    now = dt.datetime.now()
    result = implementations.hospital_directory(conn).search(
        SlotQuery(
            specialty=intake.specialty,
            city=intake.city,
            window_start=now.strftime(db.ISO_FMT),
            window_end=(now + dt.timedelta(days=intake.window_days)).strftime(db.ISO_FMT),
            insurer_provider=verification.provider,
            limit=5,
        )
    )

    with db.transaction(conn):
        audit.write(
            conn,
            "anon",
            audit.INSURANCE_VERIFIED,
            f"policy:{digest[:8]}",
            detail=f"{verification.provider} ruleset={verification.ruleset_version}",
        )
        audit.write(
            conn,
            "anon",
            audit.SLOTS_SEARCHED,
            f"specialty:{intake.specialty}",
            detail=f"city={intake.city} window={intake.window_days}d "
            f"found={len(result.candidates)} refused={len(result.refused_hospitals)}",
        )

    if not result.candidates:
        if result.refused_hospitals:
            raise DomainError(
                "HOSPITAL_REFUSES_INSURER",
                {"hospital": result.refused_hospitals[0], "provider": verification.provider},
            )
        raise DomainError(
            "NO_SLOTS_AVAILABLE",
            {
                "specialty": intake.specialty,
                "city": intake.city,
                "days": intake.window_days,
            },
        )

    return {
        "eligibility": {
            "provider": verification.provider,
            "coverage": list(verification.coverage),
            "requires_authorization": verification.requires_authorization,
        },
        "candidates": [
            {
                "slot_ref": candidate.slot_ref,
                "hospital_name": candidate.hospital_name,
                "city": candidate.city,
                "specialty": candidate.specialty,
                "start_at": candidate.start_at,
            }
            for candidate in result.candidates
        ],
        "refused_hospitals": list(result.refused_hospitals),
    }


# ---------------------------------------------------------------------------
# Step 4: book (atomic)
# ---------------------------------------------------------------------------
def book(
    conn: sqlite3.Connection, payload: dict[str, Any], slot_ref: str
) -> dict[str, Any]:
    """Claim the slot and store the appointment in one transaction."""
    intake = parse_intake(payload)
    digest = security.hash_insurance(intake.insurance)

    directory = implementations.hospital_directory(conn)
    provider = implementations.insurance_provider(conn)

    # Re-verify: the client could have skipped the match step, and a policy can
    # expire between two clicks. Never trust a previous answer.
    verification = provider.verify(
        EligibilityRequest(policy_hash=digest, specialty=intake.specialty)
    )
    if not verification.ok:
        raise DomainError(
            verification.reason or "INTERNAL_ERROR",
            {
                "provider": verification.provider,
                "specialty": intake.specialty,
                "coverage": ", ".join(verification.coverage),
                "last4": security.last4(intake.insurance),
            },
        )

    token = security.new_access_token()
    now = db.now_iso()

    with db.transaction(conn):
        hold = directory.hold(slot_ref, ttl_seconds=HOLD_TTL_SECONDS)
        reservation = directory.confirm(hold.hold_ref)

        try:
            cursor = conn.execute(
                """
                INSERT INTO patient (alias, birth_year, city, insurance_id_hash,
                                     insurance_last4, access_token_hash, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    intake.alias,
                    intake.birth_year,
                    intake.city,
                    digest,
                    security.last4(intake.insurance),
                    security.hash_access_token(token),
                    now,
                ),
            )
        except sqlite3.IntegrityError as exc:
            # UNIQUE(alias) or UNIQUE(access_token_hash); the alias case is the
            # one a patient can actually trigger.
            raise DomainError("ALIAS_TAKEN", {"alias": intake.alias}) from exc

        patient_id = int(cursor.lastrowid or 0)
        conn.execute(
            "UPDATE policy SET patient_id = ? WHERE policy_hash = ? AND patient_id IS NULL",
            (patient_id, digest),
        )

        code = _new_confirmation_code(conn)
        conn.execute(
            """
            INSERT INTO appointment (patient_id, slot_id, status, confirmation_code,
                                     created_at, updated_at)
            VALUES (?, ?, 'CONFIRMED', ?, ?, ?)
            """,
            (patient_id, int(reservation.slot_ref), code, now, now),
        )
        audit.write(
            conn,
            f"patient:{patient_id}",
            audit.APPOINTMENT_CREATED,
            f"appointment:{code}",
            detail=f"slot={reservation.slot_ref} hospital={reservation.hospital_name}",
            subject_ref=f"patient:{patient_id}",
        )

    return {
        "appointment": {
            "code": code,
            "status": "CONFIRMED",
            "start_at": reservation.start_at,
            "hospital_name": reservation.hospital_name,
            "city": reservation.city,
            "specialty": reservation.specialty,
            "patient_alias": intake.alias,
            "patient_id": patient_id,
        },
        "access_token": token,
    }


def _new_confirmation_code(conn: sqlite3.Connection) -> str:
    import secrets

    for _ in range(20):
        code = CONFIRMATION_PREFIX + "".join(
            secrets.choice(CONFIRMATION_ALPHABET) for _ in range(6)
        )
        exists = conn.execute(
            "SELECT 1 FROM appointment WHERE confirmation_code = ?", (code,)
        ).fetchone()
        if not exists:
            return code
    raise DomainError("INTERNAL_ERROR", {"field": "confirmation_code"})


# ---------------------------------------------------------------------------
# Step 5: query, cancel, erase
# ---------------------------------------------------------------------------
def _patient_by_token(conn: sqlite3.Connection, token: str) -> sqlite3.Row:
    if not token:
        raise DomainError("UNAUTHORIZED")
    row = conn.execute(
        "SELECT * FROM patient WHERE access_token_hash = ?",
        (security.hash_access_token(token),),
    ).fetchone()
    if row is None:
        raise DomainError("UNAUTHORIZED")
    return row


def _appointment_view(conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
    slot = conn.execute(
        """
        SELECT s.start_at, s.specialty, h.name AS hospital_name, h.city
          FROM slot s JOIN hospital h ON h.id = s.hospital_id
         WHERE s.id = ?
        """,
        (row["slot_id"],),
    ).fetchone()
    patient = conn.execute("SELECT alias FROM patient WHERE id = ?", (row["patient_id"],)).fetchone()
    return {
        "code": row["confirmation_code"],
        "status": row["status"],
        "created_at": row["created_at"],
        "start_at": slot["start_at"] if slot else None,
        "specialty": slot["specialty"] if slot else None,
        "hospital_name": slot["hospital_name"] if slot else None,
        "city": slot["city"] if slot else None,
        "patient_alias": patient["alias"] if patient else None,
    }


def get_appointment(conn: sqlite3.Connection, code: str, token: str) -> dict[str, Any]:
    patient = _patient_by_token(conn, token)
    row = conn.execute(
        "SELECT * FROM appointment WHERE confirmation_code = ?", (code,)
    ).fetchone()
    if row is None:
        raise DomainError("NOT_FOUND")
    if row["patient_id"] != patient["id"]:
        # Logged, because probing other people's codes is exactly the event an
        # audit trail exists for.
        with db.transaction(conn):
            audit.write(
                conn,
                f"patient:{patient['id']}",
                audit.ACCESS_DENIED,
                f"appointment:{code}",
                detail="token does not own this appointment",
                subject_ref=f"patient:{patient['id']}",
            )
        raise DomainError("UNAUTHORIZED")
    with db.transaction(conn):
        audit.write(
            conn,
            f"patient:{patient['id']}",
            audit.APPOINTMENT_VIEWED,
            f"appointment:{code}",
            subject_ref=f"patient:{patient['id']}",
        )
    return _appointment_view(conn, row)


def cancel_appointment(conn: sqlite3.Connection, code: str, token: str) -> dict[str, Any]:
    patient = _patient_by_token(conn, token)
    with db.transaction(conn):
        row = conn.execute(
            "SELECT * FROM appointment WHERE confirmation_code = ?", (code,)
        ).fetchone()
        if row is None:
            raise DomainError("NOT_FOUND")
        if row["patient_id"] != patient["id"]:
            raise DomainError("UNAUTHORIZED")
        if row["status"] == "CONFIRMED":
            implementations.hospital_directory(conn).cancel(str(row["slot_id"]))
            conn.execute(
                "UPDATE appointment SET status = 'CANCELLED', updated_at = ? WHERE id = ?",
                (db.now_iso(), row["id"]),
            )
            audit.write(
                conn,
                f"patient:{patient['id']}",
                audit.APPOINTMENT_CANCELLED,
                f"appointment:{code}",
                detail=f"slot={row['slot_id']}",
                subject_ref=f"patient:{patient['id']}",
            )
            row = conn.execute(
                "SELECT * FROM appointment WHERE id = ?", (row["id"],)
            ).fetchone()
    return _appointment_view(conn, row)


def erase_patient(conn: sqlite3.Connection, token: str) -> dict[str, Any]:
    """Right to erasure: cascade the personal data, keep the audit trail."""
    patient = _patient_by_token(conn, token)
    patient_id = int(patient["id"])

    with db.transaction(conn):
        slot_ids = [
            int(row["slot_id"])
            for row in conn.execute(
                "SELECT slot_id FROM appointment WHERE patient_id = ?", (patient_id,)
            )
        ]
        directory = implementations.hospital_directory(conn)
        for slot_id in slot_ids:
            directory.cancel(str(slot_id))
        conn.execute("DELETE FROM appointment WHERE patient_id = ?", (patient_id,))
        conn.execute("DELETE FROM patient WHERE id = ?", (patient_id,))
        audit.write(
            conn,
            f"patient:{patient_id}",
            audit.PATIENT_DELETED,
            f"patient:{patient_id}",
            detail=f"appointments={len(slot_ids)} slots_freed={len(slot_ids)}",
            subject_ref=f"patient:{patient_id}",
        )

    return {"deleted": True, "appointments_removed": len(slot_ids)}


def audit_trail(conn: sqlite3.Connection, limit: int = 50) -> list[dict[str, Any]]:
    return [dict(row) for row in audit.recent(conn, limit=limit)]
