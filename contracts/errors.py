"""Domain error codes: the only vocabulary shared across the three domains.

Why codes instead of sentences: the backend must never ship Spanish (or
English, or Chinese) text. It ships ``code`` + ``params`` and the browser
renders the message with the active locale (see ``app/i18n.py``). Adding a
fourth language then costs one JSON file, not a grep through Python.

Every code below has an ``error.<CODE>`` entry in ``app/i18n/*.json``; a test
asserts that the three catalogs cover all of them.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping


@dataclass(frozen=True)
class Code:
    """One error code: HTTP status plus a note for maintainers."""

    http_status: int
    note: str = ""


CODES: dict[str, Code] = {
    # --- generic -----------------------------------------------------------
    "VALIDATION_ERROR": Code(400, "A request field is missing or malformed."),
    "UNAUTHORIZED": Code(401, "Missing or wrong access token."),
    "NOT_FOUND": Code(404, "The requested object does not exist."),
    "INTERNAL_ERROR": Code(500, "Unexpected failure; details stay in the log."),
    # --- D2: insurance -----------------------------------------------------
    "INVALID_POLICY_FORMAT": Code(400, "Insurance number does not match the expected shape."),
    "UNKNOWN_POLICY": Code(404, "The (simulated) insurer does not know this policy."),
    "POLICY_NOT_ACTIVE": Code(409, "Policy is expired or suspended."),
    "AUTH_REQUIRED": Code(409, "Policy is valid but needs prior authorisation."),
    "SPECIALTY_NOT_COVERED": Code(409, "Policy does not cover the requested specialty."),
    # --- D1: orchestration -------------------------------------------------
    "ALIAS_TAKEN": Code(409, "Another patient already uses this alias."),
    # --- D3: scheduling ----------------------------------------------------
    "HOSPITAL_REFUSES_INSURER": Code(409, "Hospital works with a different insurer."),
    "NO_SLOTS_AVAILABLE": Code(404, "No free slot inside the requested window."),
    "SLOT_TAKEN": Code(409, "Slot was taken between search and hold."),
    "INVALID_HOLD": Code(409, "Hold reference is unknown or already consumed."),
    "HOLD_EXPIRED": Code(409, "Hold expired before confirmation."),
}


class DomainError(Exception):
    """An expected, user-presentable failure - not a bug.

    ``str(exc)`` is the code, deliberately: it keeps exception logs free of
    localised text. Use ``error_message()`` for anything a human reads.
    """

    def __init__(self, code: str, params: Mapping[str, Any] | None = None) -> None:
        if code not in CODES:
            raise KeyError(f"unknown domain error code: {code!r}")
        super().__init__(code)
        self.code = code
        self.params: dict[str, Any] = dict(params or {})

    @property
    def http_status(self) -> int:
        return CODES[self.code].http_status

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "params": self.params}
