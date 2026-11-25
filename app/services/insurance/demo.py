"""D2 - reference implementation of insurance eligibility.

    domain: insurance | impl: reference-scaffolding | contract: v1.0
    owner: D2 (see OWNERSHIP.md) | replaceable: yes

What this file deliberately does NOT do (the domain owner's job):

    TODO(owner D2): waiting periods ("carencia") - a policy that exists but does
        not cover yet. Needs a start date on `policy`.
    TODO(owner D2): co-payment per specialty.
    TODO(owner D2): provider network (concerted hospitals per insurer).
    TODO(owner D2): authorisation with an expiry date instead of a boolean.

It covers the contract's happy path and every rejection code, which is exactly
what D1 needs to demonstrate the flow end to end.
"""

from __future__ import annotations

import json
import re
import sqlite3

from contracts.errors import DomainError
from contracts.insurance_v1 import (
    EligibilityRequest,
    EligibilityResult,
    HealthStatus,
)

RULESET_VERSION = "1.0.0-ref"
_DIGEST = re.compile(r"^[0-9a-f]{64}$")


class ReferenceInsuranceProvider:
    """Eligibility rules over the `policy` table."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def verify(self, request: EligibilityRequest) -> EligibilityResult:
        if not _DIGEST.match(request.policy_hash or ""):
            raise DomainError("VALIDATION_ERROR", {"field": "policy_hash"})
        if not (request.specialty or "").strip():
            raise DomainError("VALIDATION_ERROR", {"field": "specialty"})

        row = self.conn.execute(
            """
            SELECT provider, status, coverage, requires_authorization
              FROM policy
             WHERE policy_hash = ?
            """,
            (request.policy_hash,),
        ).fetchone()

        if row is None:
            return self._reject("UNKNOWN_POLICY", None, ())

        provider = row["provider"]
        coverage = tuple(json.loads(row["coverage"]))
        needs_auth = bool(row["requires_authorization"])

        # Order matters: an inactive policy is reported as inactive even if it
        # also needs authorisation - the patient has to fix the bigger problem
        # first, and the UI says so.
        if row["status"] != "ACTIVE":
            return self._reject("POLICY_NOT_ACTIVE", provider, coverage, needs_auth)
        if needs_auth:
            return self._reject("AUTH_REQUIRED", provider, coverage, needs_auth)
        if "*" not in coverage and request.specialty not in coverage:
            return self._reject("SPECIALTY_NOT_COVERED", provider, coverage, needs_auth)

        return EligibilityResult(
            ok=True,
            provider=provider,
            coverage=coverage,
            requires_authorization=False,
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


def build(conn: sqlite3.Connection) -> ReferenceInsuranceProvider:
    """Factory used by `contracts.implementations`."""
    return ReferenceInsuranceProvider(conn)
