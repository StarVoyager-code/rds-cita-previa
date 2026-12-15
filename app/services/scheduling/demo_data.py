"""D3 demo data: the cases that make the D3 rules visible in the demo.

    python seed.py --reset
    python -m app.services.scheduling.demo_data                  # reference date: today
    python -m app.services.scheduling.demo_data --today 2026-12-01

Everything is fictional. Running it twice changes nothing; running it with
another ``--today`` recomputes the demo dates from the new reference date.

What it adds (it never modifies the hospitals or existing slots created by seed.py):

    Specialty rules (``d3_specialty_rule``):
      Dermatología   20 min
      Cardiología    30 min
      Traumatología  40 min (overrides the 30-min default)
      Neurología     45 min

    Overlap pair (``Hospital Simulado Alameda``, ``Traumatología``, as_of + 2d):
      13:00 and 13:20 -> holding/booking 13:00 (40 min) hides 13:20 from search()
                         and rejects hold(13:20) with SLOT_TAKEN

    Parallel capacity (``Centro Médico Simulado Delta``, ``Endocrinología``, as_of + 8d):
      13:00 with capacity=2 -> supports two parallel bookings before SLOT_TAKEN

    Scoped block (``Hospital Simulado Alameda``, ``Digestivo``, as_of + 4d):
      13:00 inside MAINTENANCE window [12:45, 14:30) -> excluded from search()

    Global holiday (``Centro Médico Simulado Delta``, ``Cardiología``, as_of + 10d):
      10:00 inside full-day HOLIDAY block -> excluded across all hospitals

``load`` does not open a transaction, so it can also be called from inside
``seed.py``'s own transaction.
"""

from __future__ import annotations

import argparse
import datetime as dt
import sqlite3
import sys
from typing import Callable

from app.services.scheduling.demo import (
    block_day,
    block_range,
    ensure_schema,
    set_slot_capacity,
    set_specialty_rule,
)

# (specialty, duration_minutes)
SPECIALTY_RULES: tuple[tuple[str, int], ...] = (
    ("Dermatología", 20),
    ("Cardiología", 30),
    ("Traumatología", 40),
    ("Neurología", 45),
)

OVERLAP_HOSPITAL = "Hospital Simulado Alameda"
OVERLAP_SPECIALTY = "Traumatología"
OVERLAP_DAY_OFFSET = 2
OVERLAP_TIMES: tuple[str, ...] = ("13:00", "13:20")

CAPACITY_HOSPITAL = "Centro Médico Simulado Delta"
CAPACITY_SPECIALTY = "Endocrinología"
CAPACITY_DAY_OFFSET = 8
CAPACITY_TIME = "13:00"
CAPACITY_VALUE = 2

BLOCKED_HOSPITAL = "Hospital Simulado Alameda"
BLOCKED_SPECIALTY = "Digestivo"
BLOCKED_DAY_OFFSET = 4
BLOCKED_SLOT_TIME = "13:00"
BLOCKED_WINDOW = ("12:45", "14:30")
BLOCKED_REASON = "MAINTENANCE"

HOLIDAY_HOSPITAL = "Centro Médico Simulado Delta"
HOLIDAY_SPECIALTY = "Cardiología"
HOLIDAY_DAY_OFFSET = 10
HOLIDAY_SLOT_TIME = "10:00"
HOLIDAY_REASON = "HOLIDAY"


def _hospital_id(conn: sqlite3.Connection, name: str) -> int:
    row = conn.execute("SELECT id FROM hospital WHERE name = ?", (name,)).fetchone()
    if row is None:
        raise RuntimeError(f"{name} is not in the database: run `python seed.py --reset` first")
    return int(row["id"])


def _ensure_slot(
    conn: sqlite3.Connection, hospital_id: int, specialty: str, start_at: str
) -> tuple[int, int]:
    cur = conn.execute(
        "INSERT OR IGNORE INTO slot (hospital_id, specialty, start_at, taken) VALUES (?, ?, ?, 0)",
        (hospital_id, specialty, start_at),
    )
    row = conn.execute(
        "SELECT id FROM slot WHERE hospital_id = ? AND specialty = ? AND start_at = ?",
        (hospital_id, specialty, start_at),
    ).fetchone()
    assert row is not None
    return int(row["id"]), int(cur.rowcount)


def _block_exists(
    conn: sqlite3.Connection,
    *,
    hospital_id: int | None,
    specialty: str | None,
    start_at: str,
    end_at: str,
    reason: str,
) -> bool:
    row = conn.execute(
        """
        SELECT 1 FROM d3_block
         WHERE hospital_id IS ?
           AND specialty IS ?
           AND start_at = ?
           AND end_at = ?
           AND reason = ?
         LIMIT 1
        """,
        (hospital_id, specialty, start_at, end_at, reason),
    ).fetchone()
    return row is not None


def _ensure_block_range(
    conn: sqlite3.Connection,
    start_at: str,
    end_at: str,
    *,
    hospital_id: int | None = None,
    specialty: str | None = None,
    reason: str = "BLOCKED",
) -> int:
    if _block_exists(
        conn,
        hospital_id=hospital_id,
        specialty=specialty,
        start_at=start_at,
        end_at=end_at,
        reason=reason,
    ):
        return 0
    block_range(
        conn,
        start_at,
        end_at,
        hospital_id=hospital_id,
        specialty=specialty,
        reason=reason,
    )
    return 1


def _ensure_block_day(
    conn: sqlite3.Connection,
    day: dt.date,
    *,
    hospital_id: int | None = None,
    specialty: str | None = None,
    reason: str = "HOLIDAY",
) -> int:
    start_at = f"{day.isoformat()}T00:00"
    end_at = f"{(day + dt.timedelta(days=1)).isoformat()}T00:00"
    if _block_exists(
        conn,
        hospital_id=hospital_id,
        specialty=specialty,
        start_at=start_at,
        end_at=end_at,
        reason=reason,
    ):
        return 0
    block_day(
        conn,
        day,
        hospital_id=hospital_id,
        specialty=specialty,
        reason=reason,
    )
    return 1


def load(
    conn: sqlite3.Connection,
    as_of: dt.date,
    digest: Callable[[str], str] | None = None,
) -> dict[str, int]:
    """Insert the D3 demo rows. Requires the hospitals from seed.py."""
    del digest  # D3 stores no hashed identifiers; kept for uniform loader signature.
    ensure_schema(conn)

    hospital_ids = {
        name: _hospital_id(conn, name)
        for name in {OVERLAP_HOSPITAL, CAPACITY_HOSPITAL, BLOCKED_HOSPITAL, HOLIDAY_HOSPITAL}
    }

    for specialty, duration_minutes in SPECIALTY_RULES:
        set_specialty_rule(conn, specialty, duration_minutes)

    slots_added = 0
    overlap_day = (as_of + dt.timedelta(days=OVERLAP_DAY_OFFSET)).isoformat()
    for hhmm in OVERLAP_TIMES:
        _, added = _ensure_slot(
            conn, hospital_ids[OVERLAP_HOSPITAL], OVERLAP_SPECIALTY, f"{overlap_day}T{hhmm}"
        )
        slots_added += added

    capacity_day = (as_of + dt.timedelta(days=CAPACITY_DAY_OFFSET)).isoformat()
    capacity_slot_id, added = _ensure_slot(
        conn,
        hospital_ids[CAPACITY_HOSPITAL],
        CAPACITY_SPECIALTY,
        f"{capacity_day}T{CAPACITY_TIME}",
    )
    slots_added += added
    set_slot_capacity(conn, capacity_slot_id, CAPACITY_VALUE)

    blocked_day = (as_of + dt.timedelta(days=BLOCKED_DAY_OFFSET)).isoformat()
    _, added = _ensure_slot(
        conn,
        hospital_ids[BLOCKED_HOSPITAL],
        BLOCKED_SPECIALTY,
        f"{blocked_day}T{BLOCKED_SLOT_TIME}",
    )
    slots_added += added
    blocks_added = _ensure_block_range(
        conn,
        f"{blocked_day}T{BLOCKED_WINDOW[0]}",
        f"{blocked_day}T{BLOCKED_WINDOW[1]}",
        hospital_id=hospital_ids[BLOCKED_HOSPITAL],
        specialty=BLOCKED_SPECIALTY,
        reason=BLOCKED_REASON,
    )

    holiday_day = as_of + dt.timedelta(days=HOLIDAY_DAY_OFFSET)
    _, added = _ensure_slot(
        conn,
        hospital_ids[HOLIDAY_HOSPITAL],
        HOLIDAY_SPECIALTY,
        f"{holiday_day.isoformat()}T{HOLIDAY_SLOT_TIME}",
    )
    slots_added += added
    blocks_added += _ensure_block_day(conn, holiday_day, reason=HOLIDAY_REASON)

    return {
        "slots_added": slots_added,
        "specialty_rules": len(SPECIALTY_RULES),
        "capacities": 1,
        "blocks_added": blocks_added,
    }


def main(argv: list[str] | None = None) -> int:
    from app import config, db

    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except (AttributeError, OSError):  # pragma: no cover
        pass

    parser = argparse.ArgumentParser(description="Load the D3 (scheduling) demo data.")
    parser.add_argument("--today", help="reference date YYYY-MM-DD (default: today)")
    args = parser.parse_args(argv)
    as_of = dt.date.fromisoformat(args.today) if args.today else dt.date.today()

    if not config.db_path().exists():
        print("No database yet: run `python seed.py --reset` first.", file=sys.stderr)
        return 1

    conn = db.connect()
    try:
        try:
            with db.transaction(conn):
                stats = load(conn, as_of)
        except RuntimeError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        d3_tables = (
            "d3_hold",
            "d3_specialty_rule",
            "d3_slot_capacity",
            "d3_block",
            "d3_contiguous_booking",
        )
        problems = db.pii_report(conn, tables=d3_tables) + db.verify_invariants(conn)
    finally:
        conn.close()

    overlap_day = (as_of + dt.timedelta(days=OVERLAP_DAY_OFFSET)).isoformat()
    capacity_day = (as_of + dt.timedelta(days=CAPACITY_DAY_OFFSET)).isoformat()
    blocked_day = (as_of + dt.timedelta(days=BLOCKED_DAY_OFFSET)).isoformat()
    holiday_day = (as_of + dt.timedelta(days=HOLIDAY_DAY_OFFSET)).isoformat()

    print(f"D3 demo data loaded · reference date {as_of.isoformat()} · {stats}")
    print(f"  {OVERLAP_SPECIALTY:<15} {overlap_day} 13:00 & 13:20 ({OVERLAP_HOSPITAL}) -> 40-min overlap")
    print(f"  {CAPACITY_SPECIALTY:<15} {capacity_day} {CAPACITY_TIME} ({CAPACITY_HOSPITAL}) -> capacity={CAPACITY_VALUE}")
    print(f"  {BLOCKED_SPECIALTY:<15} {blocked_day} {BLOCKED_SLOT_TIME} ({BLOCKED_HOSPITAL}) -> {BLOCKED_REASON} block")
    print(f"  {'ALL':<15} {holiday_day} ({HOLIDAY_HOSPITAL} {HOLIDAY_SLOT_TIME}) -> {HOLIDAY_REASON} block")
    if problems:
        print("\nPROBLEMS:")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
