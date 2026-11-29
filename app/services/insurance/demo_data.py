"""D2 demo data: the cases that make the D2 rules visible in the demo.

    python seed.py --reset
    python -m app.services.insurance.demo_data                  # evaluation date: today
    python -m app.services.insurance.demo_data --today 2026-12-01

Everything is fictional. Insurance numbers are turned into keyed digests by
the function the caller passes in (``app.security.hash_insurance``), exactly
as ``seed.py`` does, so no number reaches the database in clear text.
Running it twice changes nothing; running it with another ``--today`` moves
the evaluation date and the dates computed from it.

What it adds (it never modifies the policies created by seed.py):

    ALFA-1003  new active policy, covers everything, in its waiting period
               until as_of + 30 days                     -> POLICY_NOT_ACTIVE
    BETA-2001  existing policy that needs authorisation:
               Dermatología   valid until as_of + 90     -> ok
               Traumatología  expired on as_of - 1       -> AUTH_REQUIRED
               Cardiología    no authorisation           -> AUTH_REQUIRED (as before)

``load`` does not open a transaction, so it can also be called from inside
``seed.py``'s own transaction if D1 decides to hook it in.
"""

from __future__ import annotations

import argparse
import datetime as dt
import sqlite3
import sys
from typing import Callable

from app.services.insurance.demo import (
    ensure_schema,
    grant_authorization,
    set_evaluation_date,
    set_waiting_period,
)

WAITING_POLICY = "ALFA-1003"
WAITING_PROVIDER = "Seguros Ficticios Alfa"
WAITING_DAYS = 30

AUTH_POLICY = "BETA-2001"
# (specialty, days from the evaluation date to the last valid day)
AUTHORIZATIONS: tuple[tuple[str, int], ...] = (
    ("Dermatología", 90),
    ("Traumatología", -1),
)


def load(
    conn: sqlite3.Connection, as_of: dt.date, digest: Callable[[str], str]
) -> dict[str, int]:
    """Insert the D2 demo rows. Requires the policies from seed.py."""
    ensure_schema(conn)
    set_evaluation_date(conn, as_of)

    auth_hash = digest(AUTH_POLICY)
    if conn.execute("SELECT 1 FROM policy WHERE policy_hash = ?", (auth_hash,)).fetchone() is None:
        raise RuntimeError(f"{AUTH_POLICY} is not in the database: run `python seed.py --reset` first")

    waiting_hash = digest(WAITING_POLICY)
    cur = conn.execute(
        """
        INSERT OR IGNORE INTO policy (patient_id, policy_hash, provider, status, coverage,
                                      requires_authorization, holder_ref, created_at)
        VALUES (NULL, ?, ?, 'ACTIVE', '["*"]', 0, ?, ?)
        """,
        (
            waiting_hash,
            WAITING_PROVIDER,
            # 8 hex characters, not 10: a run of 9 digits would be flagged as a
            # phone number by db.pii_report().
            "REF-" + waiting_hash[:8].upper(),
            f"{as_of.isoformat()}T00:00",
        ),
    )
    set_waiting_period(conn, waiting_hash, as_of + dt.timedelta(days=WAITING_DAYS))

    for specialty, days in AUTHORIZATIONS:
        grant_authorization(conn, auth_hash, specialty, as_of + dt.timedelta(days=days))

    return {
        "policies_added": cur.rowcount,
        "waiting_periods": 1,
        "authorizations": len(AUTHORIZATIONS),
    }


def main(argv: list[str] | None = None) -> int:
    from app import config, db, security

    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except (AttributeError, OSError):  # pragma: no cover
        pass

    parser = argparse.ArgumentParser(description="Load the D2 (insurance) demo data.")
    parser.add_argument("--today", help="evaluation date YYYY-MM-DD (default: today)")
    args = parser.parse_args(argv)
    as_of = dt.date.fromisoformat(args.today) if args.today else dt.date.today()

    if not config.db_path().exists():
        print("No database yet: run `python seed.py --reset` first.", file=sys.stderr)
        return 1

    conn = db.connect()
    try:
        try:
            with db.transaction(conn):
                stats = load(conn, as_of, security.hash_insurance)
        except RuntimeError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        problems = db.pii_report(conn) + db.verify_invariants(conn)
    finally:
        conn.close()

    print(f"D2 demo data loaded · evaluation date {as_of.isoformat()} · {stats}")
    print(f"  {WAITING_POLICY:<10} in waiting period until "
          f"{(as_of + dt.timedelta(days=WAITING_DAYS)).isoformat()}  -> POLICY_NOT_ACTIVE")
    for specialty, days in AUTHORIZATIONS:
        until = as_of + dt.timedelta(days=days)
        outcome = "ok" if days >= 0 else "AUTH_REQUIRED (expired)"
        print(f"  {AUTH_POLICY:<10} {specialty:<14} authorised until {until.isoformat()}  -> {outcome}")
    print(f"  {AUTH_POLICY:<10} {'Cardiología':<14} no authorisation  -> AUTH_REQUIRED")
    if problems:
        print("\nPROBLEMS:")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
