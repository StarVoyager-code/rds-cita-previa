"""Language negotiation and message rendering.

Message catalogs live in ``app/i18n/<locale>.json`` and are served verbatim to
the browser (``GET /i18n/<locale>.json``). One file per language is therefore
the single source of truth: Python renders server-side messages (validation,
CLI output) and JavaScript renders the interface, from the same strings. There
is no second translation table to drift.

Fallback chain: requested locale -> Spanish -> English -> the key itself
(returning the key is deliberate: a missing translation must be visible in the
UI, never silently replaced by plausible-looking text).
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

DEFAULT_LOCALE = "es"
SUPPORTED_LOCALES: tuple[str, ...] = ("es", "en", "zh")
FALLBACK_ORDER: tuple[str, ...] = ("es", "en")
CATALOG_DIR = Path(__file__).resolve().parent / "i18n"

LOCALE_NAMES = {"es": "Español", "en": "English", "zh": "中文"}

_MISSING: set[tuple[str, str]] = set()


def missing_keys() -> frozenset[tuple[str, str]]:
    """(locale, key) pairs that had no translation when rendered.

    Collected instead of printed: tests need to assert on it, and a stray
    ``print`` inside a request handler is how logs become unreadable.
    """
    return frozenset(_MISSING)


class _SafeDict(dict[str, Any]):
    """Leaves unknown placeholders untouched instead of raising KeyError."""

    def __missing__(self, key: str) -> str:  # noqa: D105
        return "{" + key + "}"


@lru_cache(maxsize=None)
def catalog(locale: str) -> dict[str, str]:
    """Load (and cache) one catalog. Unknown locales yield an empty mapping."""
    path = CATALOG_DIR / f"{locale}.json"
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def available() -> tuple[str, ...]:
    return tuple(locale for locale in SUPPORTED_LOCALES if (CATALOG_DIR / f"{locale}.json").is_file())


def normalize_tag(tag: str) -> str | None:
    """Map a BCP-47-ish tag onto a supported locale: 'zh-CN' -> 'zh'."""
    primary = (tag or "").strip().replace("_", "-").split("-")[0].lower()
    return primary if primary in SUPPORTED_LOCALES else None


def negotiate(accept_language: str | None) -> str:
    """Pick the best supported locale from an ``Accept-Language`` header."""
    if not accept_language:
        return DEFAULT_LOCALE

    scored: list[tuple[float, int, str]] = []
    for position, chunk in enumerate(accept_language.split(",")):
        parts = [part.strip() for part in chunk.split(";")]
        if not parts or not parts[0]:
            continue
        quality = 1.0
        for part in parts[1:]:
            if part.startswith("q="):
                try:
                    quality = float(part[2:])
                except ValueError:
                    quality = 0.0
        candidate = normalize_tag(parts[0])
        if candidate:
            # Higher quality first; on ties, earlier in the header wins.
            scored.append((-quality, position, candidate))

    for _, _, candidate in sorted(scored):
        return candidate
    return DEFAULT_LOCALE


def translate(locale: str, key: str, **params: Any) -> str:
    """Render ``key`` in ``locale``, falling back through the chain."""
    chain: list[str] = []
    for candidate in (locale, *FALLBACK_ORDER):
        if candidate and candidate not in chain:
            chain.append(candidate)

    for candidate in chain:
        message = catalog(candidate).get(key)
        if message is not None:
            break
    else:
        _MISSING.add((locale, key))
        return key

    return message.format_map(_SafeDict(params)) if params else message


def error_message(locale: str, code: str, params: Mapping[str, Any] | None = None) -> str:
    """Render a ``contracts.errors`` code; never invent a message for unknown codes."""
    return translate(locale, f"error.{code}", **dict(params or {}))


def locale_choices() -> list[dict[str, str]]:
    """Data for the language selector, in display order."""
    return [
        {"code": code, "label": LOCALE_NAMES.get(code, code.upper())}
        for code in available()
    ]
