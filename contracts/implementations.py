"""Implementation registry: the only place that names a concrete domain class.

D1 calls ``insurance_provider(conn)`` / ``hospital_directory(conn)`` and never
imports ``app.services.*`` directly. Replacing a domain is therefore an
environment variable, not a merge conflict:

    RDS_IMPL_INSURANCE=demo                     reference implementation
    RDS_IMPL_SCHEDULING=demo                    reference implementation
    RDS_IMPL_INSURANCE=app.services.insurance.real:build

The value is either a short alias registered here or a ``module:attribute``
path, so a teammate can point at their own package without editing this file.

One instance per (domain, connection)
-------------------------------------
The registry caches the instance, because a stateful implementation (D3 keeps
its holds in memory) must survive between two HTTP requests. Creating a fresh
object per call would silently drop holds and turn a working demo into a
mystery "INVALID_HOLD".
"""

from __future__ import annotations

import importlib
import os
import sqlite3
from typing import Any, Callable

_ALIASES: dict[str, dict[str, str]] = {
    "insurance": {"demo": "app.services.insurance.demo:build"},
    "scheduling": {"demo": "app.services.scheduling.demo:build"},
}

_ENV = {"insurance": "RDS_IMPL_INSURANCE", "scheduling": "RDS_IMPL_SCHEDULING"}

_CACHE: dict[tuple[str, int], Any] = {}


def _target(domain: str) -> str:
    raw = (os.environ.get(_ENV[domain]) or "demo").strip() or "demo"
    target = _ALIASES[domain].get(raw, raw)
    if ":" not in target:
        raise RuntimeError(
            f"{_ENV[domain]} must be 'demo' or 'module:attribute', got {raw!r}"
        )
    return target


def _factory(domain: str) -> Callable[[sqlite3.Connection], Any]:
    module_name, attribute = _target(domain).split(":", 1)
    try:
        module = importlib.import_module(module_name)
    except ModuleNotFoundError as exc:
        raise NotImplementedError(
            f"domain '{domain}' has no implementation yet: {module_name} is missing. "
            f"The contract (contracts/{domain}_v1.py) is the specification; "
            f"whoever owns this domain provides that module."
        ) from exc
    try:
        return getattr(module, attribute)
    except AttributeError as exc:
        raise RuntimeError(f"{module_name} has no attribute {attribute!r}") from exc


def insurance_provider(conn: sqlite3.Connection) -> Any:
    """Return the D2 implementation bound to ``conn`` (cached per connection)."""
    return _resolve("insurance", conn)


def hospital_directory(conn: sqlite3.Connection) -> Any:
    """Return the D3 implementation bound to ``conn`` (cached per connection)."""
    return _resolve("scheduling", conn)


def _resolve(domain: str, conn: sqlite3.Connection) -> Any:
    key = (domain, id(conn))
    if key not in _CACHE:
        _CACHE[key] = _factory(domain)(conn)
    return _CACHE[key]


def reset() -> None:
    """Forget cached instances (tests, and after swapping an implementation)."""
    _CACHE.clear()


def describe() -> dict[str, str]:
    """What is configured right now, for ``contracts.check`` and ``--selftest``."""
    return {domain: _target(domain) for domain in _ALIASES}
