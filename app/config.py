"""Runtime configuration: paths, network binding and the HMAC secret.

Every path is derived from this file's own location, never from the current
working directory, so the project can be copied anywhere and started with
``python -m app`` from any folder.

Environment variables (all optional):
    RDS_DATA_DIR   directory holding the database and the secret file
    RDS_DB         explicit path to the SQLite file
    RDS_HOST       bind address (default 127.0.0.1, loopback only)
    RDS_PORT       TCP port (default 8000)
    RDS_SECRET     HMAC key for insurance-number hashing (overrides data/.secret)
"""

from __future__ import annotations

import os
import secrets
from pathlib import Path

DEFAULT_HOST = "127.0.0.1"  # loopback only: the prototype is never LAN-exposed
DEFAULT_PORT = 8000
DB_FILENAME = "rds.sqlite"
SECRET_FILENAME = ".secret"


def project_root() -> Path:
    """Absolute path of the project directory (parent of ``app/``)."""
    return Path(__file__).resolve().parent.parent


def data_dir() -> Path:
    """Directory for the database and generated secrets; created on demand."""
    override = os.environ.get("RDS_DATA_DIR")
    path = Path(override).expanduser() if override else project_root() / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path


def db_path() -> Path:
    """Path of the SQLite database file."""
    override = os.environ.get("RDS_DB")
    if override:
        return Path(override).expanduser()
    return data_dir() / DB_FILENAME


def host() -> str:
    return os.environ.get("RDS_HOST", DEFAULT_HOST)


def port() -> int:
    raw = os.environ.get("RDS_PORT", str(DEFAULT_PORT))
    try:
        value = int(raw)
    except ValueError as exc:  # pragma: no cover - guarded at process start
        raise SystemExit(f"RDS_PORT must be an integer, got {raw!r}") from exc
    if not 1 <= value <= 65535:  # pragma: no cover - guarded at process start
        raise SystemExit(f"RDS_PORT must be within 1..65535, got {value}")
    return value


def secret() -> bytes:
    """HMAC key used to hash insurance numbers.

    Precedence: ``RDS_SECRET`` environment variable, then ``data/.secret``
    (generated on first use). The key never appears in the database, so a
    leaked SQLite file alone cannot be brute-forced offline.

    Portability note: the key belongs to the instance, exactly like the
    database file. Shipping the database therefore requires shipping (or
    re-creating) the key - see ARCHITECTURE.md, "Known limitations".
    """
    env = os.environ.get("RDS_SECRET")
    if env:
        return env.encode("utf-8")

    path = data_dir() / SECRET_FILENAME
    if path.exists():
        stored = path.read_bytes().strip()
        if stored:
            return stored

    value = secrets.token_hex(32).encode("ascii")
    path.write_bytes(value)
    try:
        path.chmod(0o600)
    except OSError:  # pragma: no cover - Windows treats POSIX modes as advisory
        pass
    return value
