"""Interface contracts shared by the three work domains.

    D1 (orchestrator + patient UI)  ->  owns this package's consumers
    D2 (insurance eligibility)      ->  implements InsuranceProvider
    D3 (scheduling directory)       ->  implements HospitalDirectory

Rule of the house: D1 never imports a concrete implementation. It asks
``contracts.implementations`` for the configured one, so replacing D2 or D3
with a teammate's version is an environment variable, not a code change.

Versioning: each contract module carries ``VERSION``. A breaking change to a
signature or to a named tuple bumps it, and the handover notes record the old
value, so a stale implementation fails loudly instead of corrupting appointments.
"""

from __future__ import annotations

__version__ = "0.2.0"
