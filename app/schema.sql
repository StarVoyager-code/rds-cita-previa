-- schema.sql - minimal data model for the RDS prototype.
--
-- Applied idempotently (IF NOT EXISTS) by app/db.py:init_db().
-- Everything here is fictional; no column can hold a real name, address,
-- phone number or e-mail address (that is the point of the model).
--
-- Conventions
--   * timestamps / datetimes: TEXT, ISO-8601 local time, minute precision
--   * JSON arrays: TEXT holding a JSON array (SQLite has no array type)
--   * booleans: INTEGER 0/1 constrained by CHECK

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------------------
-- patient: pseudonymous identity. There is deliberately no name/phone/email
-- column. Three fields go beyond the minimum in the brief and are justified
-- in PRIVACY.md: insurance_id_hash, insurance_last4, access_token_hash.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS patient (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    alias               TEXT    NOT NULL UNIQUE
                                CHECK (length(alias) BETWEEN 3 AND 32),
    -- Upper bound = current year, checked in booking.parse_intake(): a CHECK
    -- cannot read the clock, and a fixed 2026 would reject valid years from 2027.
    birth_year          INTEGER NOT NULL CHECK (birth_year >= 1900),
    city                TEXT    NOT NULL CHECK (length(city) BETWEEN 2 AND 40),
    insurance_id_hash   TEXT    NOT NULL CHECK (length(insurance_id_hash) = 64),
    insurance_last4     TEXT    NOT NULL CHECK (length(insurance_last4) = 4),
    access_token_hash   TEXT    NOT NULL UNIQUE CHECK (length(access_token_hash) = 64),
    created_at          TEXT    NOT NULL
);

-- ---------------------------------------------------------------------------
-- policy: the *simulated insurer's* registry, not ours. policy_no is never
-- stored in clear text; the lookup key is an HMAC of the insurance number.
-- patient_id is NULL until a verified policy is linked to a local patient
-- (and is reset to NULL when the patient exercises the right to erasure).
--
-- requires_authorization is not in the brief's minimal table; it is needed by
-- the flow in section 4 ("?necesita autorizacion?") and is documented in
-- PRIVACY.md.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS policy (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id              INTEGER REFERENCES patient(id) ON DELETE SET NULL,
    policy_hash             TEXT    NOT NULL UNIQUE CHECK (length(policy_hash) = 64),
    provider                TEXT    NOT NULL,
    status                  TEXT    NOT NULL
                                    CHECK (status IN ('ACTIVE', 'EXPIRED', 'SUSPENDED')),
    coverage                TEXT    NOT NULL,  -- JSON array, ["*"] = all specialties
    requires_authorization  INTEGER NOT NULL DEFAULT 0
                                    CHECK (requires_authorization IN (0, 1)),
    holder_ref              TEXT    NOT NULL,  -- pseudonymous insurer-side reference
    created_at              TEXT    NOT NULL
);

-- ---------------------------------------------------------------------------
-- hospital: fictional directory. accepted_providers (JSON array, NULL = all)
-- exists so the "hospital refuses the insurer" failure path can be
-- demonstrated on purpose; justified in PRIVACY.md.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS hospital (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    name                TEXT    NOT NULL UNIQUE,
    city                TEXT    NOT NULL,
    specialties         TEXT    NOT NULL,  -- JSON array
    accepted_providers  TEXT               -- JSON array, NULL = accepts every provider
);

-- ---------------------------------------------------------------------------
-- slot: bookable time windows. UNIQUE(hospital_id, specialty, start_at) makes
-- double booking impossible at the storage layer, not merely in application
-- code. taken is a denormalised mirror of "there is a CONFIRMED appointment";
-- db.verify_invariants() checks that mirror.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS slot (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    hospital_id  INTEGER NOT NULL REFERENCES hospital(id) ON DELETE CASCADE,
    specialty    TEXT    NOT NULL,
    start_at     TEXT    NOT NULL,
    taken        INTEGER NOT NULL DEFAULT 0 CHECK (taken IN (0, 1)),
    UNIQUE (hospital_id, specialty, start_at)
);

CREATE INDEX IF NOT EXISTS ix_slot_search
    ON slot (specialty, start_at) WHERE taken = 0;

-- ---------------------------------------------------------------------------
-- appointment: at most one CONFIRMED appointment per slot (partial unique
-- index), so a cancelled booking frees the window while history is kept.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS appointment (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id         INTEGER NOT NULL REFERENCES patient(id) ON DELETE CASCADE,
    slot_id            INTEGER NOT NULL REFERENCES slot(id) ON DELETE RESTRICT,
    status             TEXT    NOT NULL
                               CHECK (status IN ('CONFIRMED', 'CANCELLED')),
    confirmation_code  TEXT    NOT NULL UNIQUE,
    created_at         TEXT    NOT NULL,
    updated_at         TEXT    NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_appointment_active_slot
    ON appointment (slot_id) WHERE status = 'CONFIRMED';

CREATE INDEX IF NOT EXISTS ix_appointment_patient
    ON appointment (patient_id, status);

-- ---------------------------------------------------------------------------
-- audit_log: append-only trail. Deliberately NOT foreign-keyed to patient, so
-- records survive the exercise of the right to erasure; subject_ref keeps a
-- pseudonymous pointer ("patient:7") instead of any personal data.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS audit_log (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    ts           TEXT NOT NULL,
    actor        TEXT NOT NULL,
    action       TEXT NOT NULL,
    target       TEXT NOT NULL,
    detail       TEXT,
    subject_ref  TEXT
);

CREATE INDEX IF NOT EXISTS ix_audit_ts ON audit_log (ts);
CREATE INDEX IF NOT EXISTS ix_audit_subject ON audit_log (subject_ref);

PRAGMA user_version = 1;
