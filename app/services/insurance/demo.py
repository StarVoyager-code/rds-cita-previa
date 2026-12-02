"""D2 - insurance eligibility, owned by D2 (see OWNERSHIP.md).

    domain: insurance | impl: d2-owner | contract: v1.0 | ruleset: 2.0.0

This module replaces the reference scaffolding that D1 wrote so the flow could
be demonstrated before D2 started (recorded in OWNERSHIP.md, "Registro de
sustituciones"). It keeps the file name because the implementation registry
(``contracts/implementations.py``, frozen) already points here.

Rules, in the order they are evaluated
--------------------------------------
    1. ``policy_hash`` is not a 64-char hex digest   -> DomainError(VALIDATION_ERROR)
    2. the insurer does not know the policy          -> UNKNOWN_POLICY
    3. status EXPIRED or SUSPENDED                   -> POLICY_NOT_ACTIVE
    4. waiting period ("carencia") not over yet       -> POLICY_NOT_ACTIVE
    5. specialty outside the policy's coverage        -> SPECIALTY_NOT_COVERED
    6. policy needs prior authorisation and there is
       no authorisation valid for *this* specialty    -> AUTH_REQUIRED
    7. otherwise                                      -> ok

Why this order: the patient is told about the biggest problem first. A policy
that is not in force (3, 4) makes coverage irrelevant, and asking for an
authorisation for a specialty the policy does not cover (5 before 6) would send
the patient to do paperwork that cannot succeed.

Determinism
-----------
Rules 4 and 6 compare dates. They never read the system clock: they compare
against the *evaluation date* stored in ``d2_settings`` (key ``as_of``), so
``verify`` stays a pure function of the request and of stored rows, as the
contract requires. If that date is missing, both rules take the conservative
answer (still in waiting period, authorisation not valid).

A policy with no rows in the ``d2_*`` tables behaves exactly as the contract's
minimum rules describe, which is why the 11 frozen contract cases still pass.

Own tables (documented in PRIVACY.md)
-------------------------------------
    d2_settings        key/value; holds the evaluation date
    d2_waiting_period  policy_hash -> first covered day
    d2_authorization   (policy_hash, specialty) -> last valid day
"""

from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3

from contracts.errors import DomainError
from contracts.insurance_v1 import (
    EligibilityRequest,
    EligibilityResult,
    HealthStatus,
)

RULESET_VERSION = "2.0.0"
AS_OF_KEY = "as_of"

_DIGEST = re.compile(r"^[0-9a-f]{64}$")
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DATE_CHECK = "GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]'"

# One statement per entry: executed with conn.execute(), never executescript(),
# because executescript() commits any open transaction and build() can be
# called for the first time from inside one.
SCHEMA: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS d2_settings (
        key    TEXT PRIMARY KEY,
        value  TEXT NOT NULL
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS d2_waiting_period (
        policy_hash   TEXT PRIMARY KEY
                      REFERENCES policy(policy_hash) ON DELETE CASCADE,
        covered_from  TEXT NOT NULL CHECK (covered_from {_DATE_CHECK})
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS d2_authorization (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        policy_hash  TEXT NOT NULL REFERENCES policy(policy_hash) ON DELETE CASCADE,
        specialty    TEXT NOT NULL CHECK (length(specialty) BETWEEN 2 AND 60),
        valid_until  TEXT NOT NULL CHECK (valid_until {_DATE_CHECK}),
        UNIQUE (policy_hash, specialty)
    )
    """,
)


def ensure_schema(conn: sqlite3.Connection) -> None:
    """Create the D2 tables if they do not exist (idempotent)."""
    for statement in SCHEMA:
        conn.execute(statement)


# ---------------------------------------------------------------------------
# Writers used by the demo data loader and by the tests
# ---------------------------------------------------------------------------
def set_evaluation_date(conn: sqlite3.Connection, day: dt.date) -> None:
    """Store the date that rules 4 and 6 compare against."""
    ensure_schema(conn)
    conn.execute(
        "INSERT INTO d2_settings (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (AS_OF_KEY, day.isoformat()),
    )


def set_waiting_period(conn: sqlite3.Connection, policy_hash: str, covered_from: dt.date) -> None:
    """The policy covers nothing before ``covered_from`` (that day included is covered)."""
    ensure_schema(conn)
    conn.execute(
        "INSERT INTO d2_waiting_period (policy_hash, covered_from) VALUES (?, ?) "
        "ON CONFLICT(policy_hash) DO UPDATE SET covered_from = excluded.covered_from",
        (policy_hash, covered_from.isoformat()),
    )


def grant_authorization(
    conn: sqlite3.Connection, policy_hash: str, specialty: str, valid_until: dt.date
) -> None:
    """Record an authorisation for one specialty, valid up to ``valid_until`` included."""
    ensure_schema(conn)
    conn.execute(
        "INSERT INTO d2_authorization (policy_hash, specialty, valid_until) VALUES (?, ?, ?) "
        "ON CONFLICT(policy_hash, specialty) DO UPDATE SET valid_until = excluded.valid_until",
        (policy_hash, specialty, valid_until.isoformat()),
    )


# ---------------------------------------------------------------------------
# The InsuranceProvider implementation
# ---------------------------------------------------------------------------
class D2InsuranceProvider:
    """Eligibility rules over ``policy`` plus the ``d2_*`` tables."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def verify(self, request: EligibilityRequest) -> EligibilityResult:
        policy_hash = request.policy_hash or ""
        if not _DIGEST.match(policy_hash):
            raise DomainError("VALIDATION_ERROR", {"field": "policy_hash"})
        specialty = (request.specialty or "").strip()
        if not specialty:
            raise DomainError("VALIDATION_ERROR", {"field": "specialty"})

        row = self.conn.execute(
            """
            SELECT provider, status, coverage, requires_authorization
              FROM policy
             WHERE policy_hash = ?
            """,
            (policy_hash,),
        ).fetchone()

        # Rule 2
        if row is None:
            return self._reject("UNKNOWN_POLICY", None, ())

        provider = row["provider"]
        coverage = tuple(json.loads(row["coverage"]))
        needs_auth = bool(row["requires_authorization"])
        as_of = self._evaluation_date()

        # Rule 3
        if row["status"] != "ACTIVE":
            return self._reject("POLICY_NOT_ACTIVE", provider, coverage, needs_auth)
        # Rule 4
        if self._in_waiting_period(policy_hash, as_of):
            return self._reject("POLICY_NOT_ACTIVE", provider, coverage, needs_auth)
        # Rule 5
        if "*" not in coverage and specialty not in coverage:
            return self._reject("SPECIALTY_NOT_COVERED", provider, coverage, needs_auth)
        # Rule 6
        if needs_auth and not self._has_valid_authorization(policy_hash, specialty, as_of):
            return self._reject("AUTH_REQUIRED", provider, coverage, needs_auth)

        # Rule 7. requires_authorization keeps describing the policy: it can be
        # True here, meaning "this policy needs authorisation and it has one
        # valid for this specialty"; ok=True is what says nothing is pending.
        return EligibilityResult(
            ok=True,
            provider=provider,
            coverage=coverage,
            requires_authorization=needs_auth,
            reason=None,
            ruleset_version=RULESET_VERSION,
        )

    def health(self) -> HealthStatus:
        total = self.conn.execute("SELECT COUNT(*) AS n FROM policy").fetchone()["n"]
        return HealthStatus(
            version="1.0",
            impl=self.__class__.__name__,
            ruleset_version=RULESET_VERSION,
            policies=int(total),
        )

    # -- helpers ------------------------------------------------------------
    def _evaluation_date(self) -> str | None:
        """ISO date stored in d2_settings, or None if missing or malformed."""
        row = self.conn.execute(
            "SELECT value FROM d2_settings WHERE key = ?", (AS_OF_KEY,)
        ).fetchone()
        value = row["value"] if row is not None else None
        if value is None or not _ISO_DATE.match(value):
            return None
        try:
            dt.date.fromisoformat(value)
        except ValueError:
            return None
        return value

    def _in_waiting_period(self, policy_hash: str, as_of: str | None) -> bool:
        row = self.conn.execute(
            "SELECT covered_from FROM d2_waiting_period WHERE policy_hash = ?",
            (policy_hash,),
        ).fetchone()
        if row is None:
            return False
        if as_of is None:
            return True  # conservative: cannot prove the waiting period is over
        return as_of < row["covered_from"]  # ISO dates compare correctly as text

    def _has_valid_authorization(self, policy_hash: str, specialty: str, as_of: str | None) -> bool:
        row = self.conn.execute(
            "SELECT valid_until FROM d2_authorization WHERE policy_hash = ? AND specialty = ?",
            (policy_hash, specialty),
        ).fetchone()
        if row is None or as_of is None:
            return False  # conservative: no proof of a valid authorisation
        return row["valid_until"] >= as_of

    def _reject(
        self,
        reason: str,
        provider: str | None,
        coverage: tuple[str, ...],
        needs_auth: bool = False,
    ) -> EligibilityResult:
        return EligibilityResult(
            ok=False,
            provider=provider,
            coverage=coverage,
            requires_authorization=needs_auth,
            reason=reason,
            ruleset_version=RULESET_VERSION,
        )


def build(conn: sqlite3.Connection) -> D2InsuranceProvider:
    """Factory used by ``contracts.implementations`` (receives the connection, never opens it)."""
    ensure_schema(conn)
    return D2InsuranceProvider(conn)
