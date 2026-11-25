"""Shared fixtures for the test-suite.

Every test gets its own throwaway SQLite file under ``data/_tests``: no test
touches the demo database, and no test depends on another one's leftovers.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import shutil
import sqlite3
import uuid
from pathlib import Path
from typing import Iterator

from app import config, db

TEST_SECRET = "test-only-hmac-key"
# Pinned before any hashing happens, so digests are stable across runs and the
# test-suite never depends on a developer's data/.secret file.
os.environ.setdefault("RDS_SECRET", TEST_SECRET)


@contextlib.contextmanager
def fresh_db() -> Iterator[tuple[sqlite3.Connection, Path]]:
    root = config.data_dir() / "_tests"
    root.mkdir(parents=True, exist_ok=True)
    # NOTE: not tempfile.mkdtemp(). On this Windows host a directory created by
    # mkdtemp carries a security descriptor that prevents SQLite from creating
    # the database file inside it ("unable to open database file"), while a
    # directory made with Path.mkdir works. See HANDOVER.md, known limitations.
    path = root / f"case-{uuid.uuid4().hex[:12]}" / "rds.sqlite"
    path.parent.mkdir(parents=True, exist_ok=False)
    conn = db.connect(path)
    try:
        db.init_db(conn)
        yield conn, path
    finally:
        conn.close()
        shutil.rmtree(path.parent, ignore_errors=True)
        try:
            root.rmdir()  # keep the tree clean; fails harmlessly if not empty
        except OSError:
            pass


def add_hospital(conn: sqlite3.Connection, name: str = "Hospital Simulado Test") -> int:
    cur = conn.execute(
        "INSERT INTO hospital (name, city, specialties, accepted_providers) "
        "VALUES (?, 'Madrid', '[\"Cardiología\"]', NULL)",
        (name,),
    )
    return int(cur.lastrowid or 0)


def add_slot(conn: sqlite3.Connection, hospital_id: int, start_at: str = "2026-12-01T09:00") -> int:
    cur = conn.execute(
        "INSERT INTO slot (hospital_id, specialty, start_at, taken) VALUES (?, 'Cardiología', ?, 0)",
        (hospital_id, start_at),
    )
    return int(cur.lastrowid or 0)


def add_patient(conn: sqlite3.Connection, alias: str = "TEST-01") -> int:
    # Digests derived from the alias: unique per patient, shape-valid, and
    # never a real credential.
    digest = hashlib.sha256(f"{TEST_SECRET}:{alias}".encode("utf-8")).hexdigest()
    cur = conn.execute(
        """
        INSERT INTO patient (alias, birth_year, city, insurance_id_hash,
                             insurance_last4, access_token_hash, created_at)
        VALUES (?, 1990, 'Madrid', ?, '1001', ?, '2026-11-25T10:00')
        """,
        (alias, digest, digest),
    )
    return int(cur.lastrowid or 0)
