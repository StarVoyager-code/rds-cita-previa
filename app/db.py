"""SQLite access layer: connection, schema bootstrap, integrity helpers.

Deliberately thin. Business rules live in ``app/services``; this module only
knows how to open a database, apply the schema and check that what is inside
it is still consistent.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import re
import sqlite3
from pathlib import Path
from typing import Iterator

from . import config

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"
SCHEMA_VERSION = 1
ISO_FMT = "%Y-%m-%dT%H:%M"

# Text patterns that must never appear inside stored data (acceptance
# criterion: "the database contains no real-format names/phones/e-mails").
PII_PATTERNS: dict[str, re.Pattern[str]] = {
    "email": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "phone": re.compile(r"(?:\+\d{1,3}[\s.-]?)?(?:\d[\s.-]?){8,13}\d"),
    "dni": re.compile(r"\b\d{8}[A-Za-z]\b"),
    "postal_address": re.compile(r"\b(?:Calle|Avenida|Avda|Plaza|Paseo)\.?\s+[A-Z]", re.IGNORECASE),
}

# Columns holding digests are checked structurally instead of by pattern:
# a 64-char lowercase hex string cannot be a phone number, but it *can*
# accidentally contain a run of nine digits, so pattern scanning there only
# produces false positives. The shape check is strictly stronger anyway.
HASH_COLUMN_RE = re.compile(r"^[0-9a-f]{64}$")
HASH_SUFFIX = "_hash"


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    """Open a connection with the pragmas this project depends on."""
    target = Path(path) if path is not None else config.db_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=15.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


@contextlib.contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Explicit write transaction.

    ``BEGIN IMMEDIATE`` takes the write lock up front: two concurrent bookings
    for the last free slot are serialised by SQLite instead of racing.
    """
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def init_db(conn: sqlite3.Connection) -> None:
    """Create every table/index if missing and assert the schema version."""
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version != SCHEMA_VERSION:  # pragma: no cover - corrupt file
        raise RuntimeError(f"unsupported schema version {version}, expected {SCHEMA_VERSION}")


def now_iso() -> str:
    """Current local time, minute precision, as stored in the database."""
    return dt.datetime.now().strftime(ISO_FMT)


def parse_iso(value: str) -> dt.datetime:
    return dt.datetime.strptime(value, ISO_FMT)


def verify_invariants(conn: sqlite3.Connection) -> list[str]:
    """Return a list of broken invariants (empty list == healthy database)."""
    problems: list[str] = []

    rows = conn.execute(
        """
        SELECT s.id AS slot_id, s.taken AS taken,
               (SELECT COUNT(*) FROM appointment a
                 WHERE a.slot_id = s.id AND a.status = 'CONFIRMED') AS active
          FROM slot s
        """
    ).fetchall()
    for row in rows:
        expected = 1 if row["active"] else 0
        if row["taken"] != expected:
            problems.append(
                f"slot {row['slot_id']}: taken={row['taken']} but "
                f"{row['active']} confirmed appointment(s)"
            )

    for row in conn.execute("PRAGMA foreign_key_check").fetchall():
        problems.append(f"foreign key violation: {tuple(row)}")

    return problems


def pii_report(
    conn: sqlite3.Connection,
    tables: tuple[str, ...] = ("patient", "policy", "audit_log"),
) -> list[str]:
    """Scan the given tables for personal data that should not be there.

    Two rules:
      * ``*_hash`` columns must contain a 64-char lowercase hex digest - not a
        plausible-looking value with a phone number smuggled inside;
      * every other TEXT column is matched against the PII patterns above.

    The answer must be an empty list (checked by the test-suite and by
    ``seed.py``).
    """
    hits: list[str] = []
    for table in tables:
        info = conn.execute(f"PRAGMA table_info({table})").fetchall()
        text_columns = [row["name"] for row in info if (row["type"] or "").upper().startswith("TEXT")]
        for column in text_columns:
            values = [
                str(row[0])
                for row in conn.execute(
                    f"SELECT {column} FROM {table} WHERE {column} IS NOT NULL"
                )
            ]
            if column.endswith(HASH_SUFFIX):
                hits.extend(
                    f"{table}.{column}: not a 64-char hex digest: {value[:20]!r}"
                    for value in values
                    if not HASH_COLUMN_RE.match(value)
                )
                continue
            for value in values:
                for label, pattern in PII_PATTERNS.items():
                    if pattern.search(value):
                        hits.append(f"{table}.{column}: {label} match in {value[:40]!r}")
    return hits
