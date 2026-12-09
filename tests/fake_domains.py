"""Alternative domain implementations, used to prove a claim.

The claim: D1 depends on the *contracts*, not on the implementations. If that
were false - if `booking.py` had quietly learned something about the reference
class, its provider name or how many candidates it returns - swapping the
implementation would break the flow, and the whole three-domain split would be
decoration.

So these proxies delegate to the reference implementation and change exactly one
observable thing each:

  * ``RenamedInsurer``  -> reports a different provider name (same decisions);
  * ``SingleSlotDirectory`` -> offers at most one candidate per search.

D1 must keep working with both, and must display whatever they say instead of
anything hard-coded.

They are imported through the same registry the real system uses
(``RDS_IMPL_INSURANCE`` / ``RDS_IMPL_SCHEDULING``), so the test exercises the
seam rather than monkey-patching it away.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from app.services.insurance.demo import build as build_insurance_reference
from app.services.scheduling.demo import build as build_scheduling_reference

FAKE_PROVIDER = "Aseguradora De Prueba"


class RenamedInsurer:
    """Same eligibility decisions, different insurer label."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner

    def verify(self, request: Any) -> Any:
        result = self._inner.verify(request)
        if result.ok:
            return result._replace(provider=FAKE_PROVIDER)
        return result

    def health(self) -> Any:
        return self._inner.health()


class SingleSlotDirectory:
    """Same slots, but never offers more than one at a time."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner

    def search(self, query: Any) -> Any:
        result = self._inner.search(query)
        return result._replace(candidates=result.candidates[:1])

    def hold(self, *args: Any, **kwargs: Any) -> Any:
        return self._inner.hold(*args, **kwargs)

    def confirm(self, *args: Any, **kwargs: Any) -> Any:
        return self._inner.confirm(*args, **kwargs)

    def release(self, *args: Any, **kwargs: Any) -> Any:
        return self._inner.release(*args, **kwargs)

    def cancel(self, *args: Any, **kwargs: Any) -> Any:
        return self._inner.cancel(*args, **kwargs)

    def catalog(self) -> Any:
        return self._inner.catalog()

    def health(self) -> Any:
        return self._inner.health()


def build_insurance(conn: sqlite3.Connection) -> RenamedInsurer:
    return RenamedInsurer(build_insurance_reference(conn))


def build_scheduling(conn: sqlite3.Connection) -> SingleSlotDirectory:
    return SingleSlotDirectory(build_scheduling_reference(conn))
