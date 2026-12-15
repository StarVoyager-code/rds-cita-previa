"""Deterministic, entirely fictional seed data.

    python seed.py            # add data to the current database
    python seed.py --reset    # delete the database first (recommended)
    python seed.py --today 2026-11-25   # pin the reference date

Everything generated here is invented: hospital names announce themselves as
"Simulado"/"Ficticia", insurers are fictional, insurance numbers are
synthetic. The generator is seeded with a fixed value, so the same command on
the same reference date always produces the same dataset - that is what makes
the demo reproducible. The only non-deterministic part is which future dates
fall on which weekday.

Output prints the demo insurance numbers and the one-time access tokens of the
two seeded patients. Neither is stored in clear text on disk.
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import importlib
import json
import random
import sqlite3
import sys
from pathlib import Path

from app import audit, config, db, security

# Optional per-domain demo data. A domain that grows rules which need their own
# rows (D2: waiting periods, authorisations; D3: specialty rules, capacity,
# blocks) can export `load(conn, as_of, digest)`; seed.py calls it inside its
# own transaction so the demo stays a single command. Absent modules are simply
# skipped: the reference setup must still work with a bare checkout.
DOMAIN_DEMO_MODULES: tuple[str, ...] = (
    "app.services.insurance.demo_data",
    "app.services.scheduling.demo_data",
)

RNG_SEED = 42
MORNING = ("09:00", "10:30", "12:00")
AFTERNOON = ("16:00", "17:30", "19:00")
GENETIC_SPECIALTY = "Genética Clínica"

# (name, city, specialties, accepted_providers or None = accepts everyone)
HOSPITALS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...] | None], ...] = (
    ("Hospital Simulado Alameda", "Madrid",
     ("Cardiología", "Dermatología", "Traumatología", "Digestivo"), None),
    ("Clínica Ficticia Norte", "Madrid",
     ("Neurología", "Oftalmología", "ORL"), None),
    ("Centro Médico Simulado Delta", "Madrid",
     ("Cardiología", "Endocrinología", GENETIC_SPECIALTY), None),
    ("Hospital Simulado Aurora", "Barcelona",
     ("Dermatología", "Traumatología", "Ginecología"), None),
    ("Clínica Ficticia Levante", "Valencia",
     ("Cardiología", "Neumología", "Urología"), None),
    ("Hospital Simulado Guadalquivir", "Sevilla",
     ("Digestivo", "Reumatología", "Traumatología"), None),
    ("Centro Médico Simulado Cantábrico", "Bilbao",
     ("Oftalmología", "ORL"), None),
    # This one only works with Alfa, and it is the only hospital offering
    # Rehabilitación: that combination is what makes the "hospital refuses your
    # insurer" path reachable on purpose (otherwise another hospital would
    # always offer an alternative and the demo would silently succeed).
    ("Clínica Ficticia Altamira", "Madrid",
     ("Cardiología", "Dermatología", "Neurología", "Rehabilitación"),
     ("Seguros Ficticios Alfa",)),
)

# (insurance number, provider, status, coverage, requires_authorization)
# "*" means every specialty is covered.
POLICIES: tuple[tuple[str, str, str, tuple[str, ...], int], ...] = (
    ("ALFA-1001", "Seguros Ficticios Alfa", "ACTIVE", ("*",), 0),          # happy path
    ("ALFA-1002", "Seguros Ficticios Alfa", "ACTIVE", ("Dermatología",), 0),  # narrow coverage
    ("BETA-2001", "Mutua Simulada Beta", "ACTIVE", ("*",), 1),             # needs authorisation
    ("BETA-2002", "Mutua Simulada Beta", "EXPIRED", ("*",), 0),            # expired
    ("GAMMA-3001", "Aseguradora Gamma Demo", "ACTIVE", ("*",), 0),         # refused by Altamira
    ("GAMMA-3002", "Aseguradora Gamma Demo", "SUSPENDED", ("*",), 0),      # suspended
)

# (alias, birth_year, city, insurance number)
DEMO_PATIENTS: tuple[tuple[str, int, str, str], ...] = (
    ("DEMO-01", 1988, "Madrid", "ALFA-1001"),
    ("DEMO-02", 1995, "Madrid", "GAMMA-3001"),
)

CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


@dataclasses.dataclass
class SeedResult:
    """What one seed run produced (printed by main(), asserted by tests)."""

    stats: dict[str, int]
    tokens: dict[str, str]
    booked: list[tuple[str, str, str]]
    demo: dict[str, dict[str, int]] = dataclasses.field(default_factory=dict)


def holder_ref(digest: str) -> str:
    """Pseudonymous insurer-side reference derived from the keyed digest.

    Never built from the insurance number itself: a "REF-" prefix must not
    smuggle the plaintext back into the file. Eight hex characters, not ten:
    with ten, about one key in ten produced a run of nine digits somewhere
    (e.g. "REF-5565026600") that db.pii_report() flags as a phone number, and
    `seed.py --reset` failed at random on a fresh data/.secret.
    """
    return "REF-" + digest[:8].upper()


def _confirmation_code(rng: random.Random) -> str:
    return "RDS-" + "".join(rng.choice(CODE_ALPHABET) for _ in range(6))


def _slot_plan(specialty: str, rng: random.Random) -> list[tuple[int, str]]:
    """Days (offset from the reference date) and start times for one specialty."""
    if specialty == GENETIC_SPECIALTY:
        # Only far away, so a "next 3 days" search legitimately finds nothing.
        return [(day, rng.choice(MORNING)) for day in (11, 12, 13)]
    days = sorted(rng.sample(range(0, 10), rng.randint(3, 5)))
    plan: list[tuple[int, str]] = []
    for day in days:
        plan.append((day, rng.choice(MORNING)))
        plan.append((day, rng.choice(AFTERNOON)))
    return plan


def _reset_database() -> None:
    base = config.db_path()
    for path in (base, Path(f"{base}-wal"), Path(f"{base}-shm")):
        if path.exists():
            path.unlink()
            print(f"  removed {path.name}")


def _book(
    conn: sqlite3.Connection,
    patient_id: int,
    slot_id: int,
    code: str,
    rng: random.Random,
) -> None:
    now = db.now_iso()
    conn.execute(
        """
        INSERT INTO appointment (patient_id, slot_id, status, confirmation_code,
                                 created_at, updated_at)
        VALUES (?, ?, 'CONFIRMED', ?, ?, ?)
        """,
        (patient_id, slot_id, code, now, now),
    )
    conn.execute("UPDATE slot SET taken = 1 WHERE id = ?", (slot_id,))
    audit.write(conn, "seed", audit.APPOINTMENT_CREATED, f"appointment:{code}",
                detail=f"slot={slot_id}", subject_ref=f"patient:{patient_id}")


def _first_free_slot(conn: sqlite3.Connection, hospital_name: str, specialty: str) -> int | None:
    row = conn.execute(
        """
        SELECT s.id FROM slot s
          JOIN hospital h ON h.id = s.hospital_id
         WHERE h.name = ? AND s.specialty = ? AND s.taken = 0
         ORDER BY s.start_at LIMIT 1
        """,
        (hospital_name, specialty),
    ).fetchone()
    return int(row["id"]) if row else None


def seed(
    conn: sqlite3.Connection, reference: dt.date, rng: random.Random
) -> SeedResult:
    """Populate the database. Returns the stats, tokens and bookings for reuse."""
    stats = {"hospitals": 0, "slots": 0, "policies": 0, "patients": 0,
             "appointments": 0, "audit": 0}
    now = db.now_iso()

    hospital_ids: dict[str, int] = {}
    for name, city, specialties, accepted in HOSPITALS:
        cur = conn.execute(
            """
            INSERT INTO hospital (name, city, specialties, accepted_providers)
            VALUES (?, ?, ?, ?)
            """,
            (
                name,
                city,
                json.dumps(list(specialties), ensure_ascii=False),
                json.dumps(list(accepted), ensure_ascii=False) if accepted else None,
            ),
        )
        hospital_ids[name] = int(cur.lastrowid or 0)
        stats["hospitals"] += 1

    for name, _city, specialties, _accepted in HOSPITALS:
        hospital_id = hospital_ids[name]
        for specialty in specialties:
            for day, hhmm in _slot_plan(specialty, rng):
                start_at = dt.datetime.combine(
                    reference + dt.timedelta(days=day), dt.time.fromisoformat(hhmm)
                ).strftime(db.ISO_FMT)
                cur = conn.execute(
                    "INSERT OR IGNORE INTO slot (hospital_id, specialty, start_at, taken) "
                    "VALUES (?, ?, ?, 0)",
                    (hospital_id, specialty, start_at),
                )
                if cur.rowcount:
                    stats["slots"] += 1

    policy_ids: dict[str, int] = {}
    for number, provider, status, coverage, needs_auth in POLICIES:
        cur = conn.execute(
            """
            INSERT OR IGNORE INTO policy (patient_id, policy_hash, provider, status,
                                          coverage, requires_authorization,
                                          holder_ref, created_at)
            VALUES (NULL, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                security.hash_insurance(number),
                provider,
                status,
                json.dumps(list(coverage), ensure_ascii=False),
                needs_auth,
                holder_ref(security.hash_insurance(number)),
                now,
            ),
        )
        if cur.rowcount:
            stats["policies"] += 1
            policy_ids[number] = int(cur.lastrowid or 0)

    # Domains may add their own demo rows here. Runs inside this transaction, so
    # `seed.py --reset` stays the single command the README promises.
    demo_loaded: dict[str, dict[str, int]] = {}
    for module_name in DOMAIN_DEMO_MODULES:
        try:
            module = importlib.import_module(module_name)
        except ModuleNotFoundError:
            continue
        counts = dict(module.load(conn, reference, security.hash_insurance) or {})
        demo_loaded[module_name] = counts
        stats["audit"] += 1
        audit.write(conn, "seed", audit.SEED_LOADED, f"demo:{module_name}",
                    detail=json.dumps(counts, ensure_ascii=False))

    tokens: dict[str, str] = {}
    patient_ids: dict[str, int] = {}
    for alias, birth_year, city, insurance in DEMO_PATIENTS:
        token = security.new_access_token()
        cur = conn.execute(
            """
            INSERT OR IGNORE INTO patient (alias, birth_year, city, insurance_id_hash,
                                           insurance_last4, access_token_hash, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                alias,
                birth_year,
                city,
                security.hash_insurance(insurance),
                security.last4(insurance),
                security.hash_access_token(token),
                now,
            ),
        )
        if not cur.rowcount:
            continue
        patient_id = int(cur.lastrowid or 0)
        patient_ids[alias] = patient_id
        tokens[alias] = token
        stats["patients"] += 1
        stats["audit"] += 1
        audit.write(conn, "seed", audit.PATIENT_CREATED, f"patient:{patient_id}",
                    detail="demo patient", subject_ref=f"patient:{patient_id}")
        if insurance in policy_ids:
            conn.execute(
                "UPDATE policy SET patient_id = ? WHERE id = ?",
                (patient_id, policy_ids[insurance]),
            )

    booked: list[tuple[str, str, str]] = []
    if "DEMO-01" in patient_ids:
        slot_id = _first_free_slot(conn, "Hospital Simulado Alameda", "Cardiología")
        if slot_id is not None:
            code = _confirmation_code(rng)
            _book(conn, patient_ids["DEMO-01"], slot_id, code, rng)
            booked.append(("DEMO-01", code, "Hospital Simulado Alameda / Cardiología"))
            stats["appointments"] += 1
            stats["audit"] += 1
    if "DEMO-02" in patient_ids:
        slot_id = _first_free_slot(conn, "Clínica Ficticia Norte", "Neurología")
        if slot_id is not None:
            code = _confirmation_code(rng)
            _book(conn, patient_ids["DEMO-02"], slot_id, code, rng)
            booked.append(("DEMO-02", code, "Clínica Ficticia Norte / Neurología"))
            stats["appointments"] += 1
            stats["audit"] += 1

    stats["audit"] += 1
    audit.write(conn, "seed", audit.SEED_LOADED, f"db:{config.db_path().name}",
                detail=json.dumps(stats, ensure_ascii=False))

    return SeedResult(stats=stats, tokens=tokens, booked=booked, demo=demo_loaded)


def _print_summary(
    stats: dict[str, int],
    tokens: dict[str, str],
    booked: list[tuple[str, str, str]],
    demo: dict[str, dict[str, int]] | None = None,
) -> None:
    print()
    print("Seed complete")
    print(f"  database : {config.db_path()}")
    print(f"  rows     : {stats['hospitals']} hospitals, {stats['slots']} slots, "
          f"{stats['policies']} policies, {stats['patients']} patients, "
          f"{stats['appointments']} appointments")
    print()
    print("Demo insurance numbers (fictional):")
    for number, provider, status, coverage, needs_auth in POLICIES:
        note = "needs authorisation" if needs_auth else "no authorisation"
        covered = "all specialties" if coverage == ("*",) else ", ".join(coverage)
        print(f"  {number:<12} {provider:<24} {status:<9} {covered} ({note})")
    if tokens:
        print()
        print("One-time access tokens (not stored in clear text - copy now):")
        for alias, token in tokens.items():
            print(f"  {alias}: {token}")
    if booked:
        print()
        print("Pre-booked appointments (use them to test conflict detection):")
        for alias, code, where in booked:
            print(f"  {code}  {alias}  {where}")
    for module_name, counts in (demo or {}).items():
        print()
        print(f"Domain demo data from {module_name}:")
        for key, value in counts.items():
            print(f"  {key:<24} {value}")
        print("  (see the domain README for demo details)")


def _plaintext_targets() -> tuple[str, ...]:
    """Every insurance number that must not appear in the database file.

    Includes the ones a domain contributes through its optional demo module:
    the gate has to cover the data that actually ended up in the database, not
    just the ones this file knows about.
    """
    numbers = [number for number, *_rest in POLICIES]
    for module_name in DOMAIN_DEMO_MODULES:
        try:
            module = importlib.import_module(module_name)
        except ModuleNotFoundError:
            continue
        for attribute in ("WAITING_POLICY", "AUTH_POLICY"):
            value = getattr(module, attribute, None)
            if isinstance(value, str) and value not in numbers:
                numbers.append(value)
    return tuple(numbers)


def _assert_no_plaintext(numbers: tuple[str, ...]) -> list[str]:
    """Fail loudly if any demo insurance number reached the database file.

    A hash-only design still leaks if some "harmless" auxiliary column keeps a
    copy of the number (a real bug in the first draft of this file). This check
    reads the database bytes, WAL included, and refuses to call the seed
    successful while a plaintext number is findable.
    """
    base = config.db_path()
    blobs = [p.read_bytes() for p in (base, Path(f"{base}-wal"), Path(f"{base}-shm")) if p.exists()]
    haystack = b"".join(blobs)
    return [f"plaintext insurance number found in database file: {n}" for n in numbers if n.encode() in haystack]


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except (AttributeError, OSError):  # pragma: no cover - non-Windows/redirected
        pass

    parser = argparse.ArgumentParser(description="Load deterministic fictional seed data.")
    parser.add_argument("--reset", action="store_true", help="delete the database first")
    parser.add_argument("--today", metavar="YYYY-MM-DD",
                        help="reference date for generated slots (default: today)")
    args = parser.parse_args(argv)

    reference = dt.date.fromisoformat(args.today) if args.today else dt.date.today()
    print(f"Reference date: {reference.isoformat()}")
    if args.reset:
        _reset_database()

    conn = db.connect()
    try:
        db.init_db(conn)
        existing = conn.execute("SELECT COUNT(*) AS n FROM hospital").fetchone()["n"]
        if existing and not args.reset:
            print("Database already contains hospitals; nothing to do. "
                  "Use --reset to rebuild from scratch.")
            return 0
        with db.transaction(conn):
            result = seed(conn, reference, random.Random(RNG_SEED))
        problems = db.verify_invariants(conn)
        problems += db.pii_report(conn)
        problems += _assert_no_plaintext(_plaintext_targets())
        if problems:
            print("\nPROBLEMS:")
            for problem in problems:
                print(f"  - {problem}")
            return 1
        _print_summary(result.stats, result.tokens, result.booked, result.demo)
        print("\nInvariants: OK")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
