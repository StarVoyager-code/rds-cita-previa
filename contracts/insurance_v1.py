"""D2 contract - insurance eligibility (version 1.0).

Domain boundary
---------------
Input:  the **hash** of the insurance number. D1 hashes it; the plaintext
        number never crosses this boundary and is not a D2 concern.
Output: an ``EligibilityResult``.

D2 may read the ``policy`` table. D2 must NOT touch ``patient``,
``appointment`` or ``audit_log``, and must not return user-facing text - only
``reason`` codes from ``contracts.errors``. D1 audits whatever D2 decides.

Semantics of ``ok``
-------------------
``ok is True`` means "this policy may be used to book *this specialty* right
now, with no further paperwork". So a policy that requires authorisation
returns ``ok=False, requires_authorization=True,
reason="AUTH_REQUIRED"`` - the flow stops and shows the patient what to do.

Determinism
-----------
``verify`` is a pure function of (policy_hash, specialty) and of the stored
policy row: same input, same output, no clocks, no randomness. A test asserts
it, because non-determinism here would make the demo unreproducible.

HTTP mapping (reserved, deliberately NOT implemented)
-----------------------------------------------------
All three domains are Python and call each other in-process, so the Protocol
below *is* the wire. The table is kept so the domain could be extracted into a
service later without renegotiating semantics:

    POST /insurance/v1/verify   EligibilityRequest  -> EligibilityResult
    GET  /insurance/v1/health   -> HealthStatus
"""

from __future__ import annotations

import sqlite3
from typing import NamedTuple, Protocol, runtime_checkable

VERSION = "1.0"


class EligibilityRequest(NamedTuple):
    """What D1 asks about. ``policy_hash`` is an opaque 64-char hex digest."""

    policy_hash: str
    specialty: str


class EligibilityResult(NamedTuple):
    """What D2 answers.

    Attributes:
        ok: bookable as-is (no pending paperwork).
        provider: insurer name, for display ("Seguros Ficticios Alfa").
        coverage: covered specialties; ``("*",)`` means all of them.
        requires_authorization: the policy needs prior authorisation.
        reason: ``None`` when ``ok``; otherwise one of the ``contracts.errors``
            codes ``UNKNOWN_POLICY``, ``POLICY_NOT_ACTIVE``, ``AUTH_REQUIRED``,
            ``SPECIALTY_NOT_COVERED``.
        ruleset_version: version string of the eligibility rules in use, so a
            decision can be reproduced after the rules change.
    """

    ok: bool
    provider: str | None
    coverage: tuple[str, ...]
    requires_authorization: bool
    reason: str | None
    ruleset_version: str


class HealthStatus(NamedTuple):
    version: str
    impl: str
    ruleset_version: str
    policies: int


@runtime_checkable
class InsuranceProvider(Protocol):
    """Implement this class to own D2.

    Constructor convention: ``Implementation(conn: sqlite3.Connection)``.
    The connection is supplied by whoever assembles the system, so the
    implementation never opens the database itself and stays testable.
    """

    def verify(self, request: EligibilityRequest) -> EligibilityResult:
        """Decide eligibility. Never raises for a *rejected* policy.

        A rejection is a normal answer (``ok=False`` + ``reason``). Raising
        ``DomainError`` is reserved for genuinely broken input, e.g. a
        ``policy_hash`` that is not 64 hex characters.
        """
        ...

    def health(self) -> HealthStatus:
        """Cheap self-description, used by ``python -m contracts.check``."""
        ...


def implementation(conn: sqlite3.Connection) -> InsuranceProvider:
    """Return the configured D2 implementation (see ``contracts.implementations``)."""
    from . import implementations

    return implementations.insurance_provider(conn)
