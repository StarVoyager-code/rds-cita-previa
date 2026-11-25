"""Entry point: ``python -m app``.

    python seed.py --reset     # once, to create the fictional dataset
    python -m app              # http://127.0.0.1:8000
    python -m app --selftest   # checks the wiring without starting the server
"""

from __future__ import annotations

import argparse
import os
import secrets
import sys
import webbrowser
from pathlib import Path

from app import __version__, config, db, i18n, web
from contracts import implementations


def _say(text: str = "") -> None:
    print(text)


def _selftest() -> int:
    """Verify the assembly: database, both domains, invariants, i18n."""
    problems: list[str] = []
    _say("RDS self-test")
    _say(f"  python      : {sys.version.split()[0]}")
    _say(f"  database    : {config.db_path()}")

    if not Path(config.db_path()).is_file():
        _say("  -> database missing: run 'python seed.py --reset' first")
        return 1

    implementations.reset()
    conn = db.connect()
    try:
        hospitals = conn.execute("SELECT COUNT(*) AS n FROM hospital").fetchone()["n"]
        slots = conn.execute("SELECT COUNT(*) AS n FROM slot").fetchone()["n"]
        _say(f"  data        : {hospitals} hospitals, {slots} slots")

        insurance = implementations.insurance_provider(conn).health()
        scheduling = implementations.hospital_directory(conn).health()
        _say(f"  D2 insurance: {insurance.impl} (ruleset {insurance.ruleset_version}, {insurance.policies} policies)")
        _say(f"  D3 scheduling: {scheduling.impl} ({scheduling.slots_free}/{scheduling.slots_total} free)")

        catalog = implementations.hospital_directory(conn).catalog()
        _say(f"  catalog     : {len(catalog.cities)} cities, {len(catalog.specialties)} specialties")
        _say(f"  locales     : {', '.join(i18n.available())}")

        problems += db.verify_invariants(conn)
        problems += db.pii_report(conn)
    finally:
        conn.close()

    if problems:
        _say()
        for problem in problems:
            _say(f"  PROBLEM: {problem}")
        return 1

    _say("  invariants  : ok")
    _say("  privacy     : no PII-shaped values stored")
    _say()
    _say("Assembly looks sane. Start it with: python -m app")
    return 0


def _purge(dry_run: bool) -> int:
    """Apply the retention periods promised in PRIVACY.md section 3."""
    from app import retention

    if not Path(config.db_path()).is_file():
        _say("No database. Run:  python seed.py --reset")
        return 1

    implementations.reset()
    conn = db.connect()
    try:
        report = retention.purge(conn, dry_run=dry_run)
        _say("Retention policy")
        for key, value in report["cutoffs"].items():
            _say(f"  {key:<26} {value}")
        _say("")
        _say(f"{'would delete' if dry_run else 'deleted'}:")
        for key in (
            "appointments_cancelled",
            "appointments_expired",
            "patients_inactive",
            "audit_entries",
        ):
            _say(f"  {key:<26} {report[key]}")
        _say(f"  {'slots_freed':<26} {report['slots_freed']}")
        problems = db.verify_invariants(conn)
        if problems:
            _say("")
            for problem in problems:
                _say(f"  PROBLEM: {problem}")
            return 1
        _say("")
        _say("Invariants: ok")
        if dry_run:
            _say("Dry run: nothing was written.")
        return 0
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except (AttributeError, OSError):  # pragma: no cover
        pass

    parser = argparse.ArgumentParser(prog="python -m app", description="RDS appointment prototype")
    parser.add_argument("--host", default=config.host(), help="bind address (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=config.port(), help="TCP port (default 8000)")
    parser.add_argument("--open", action="store_true", help="open the browser once the server is up")
    parser.add_argument("--selftest", action="store_true", help="check the wiring and exit")
    parser.add_argument(
        "--purge",
        action="store_true",
        help="delete data past its retention period (see PRIVACY.md section 3)",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="with --purge: report what would be deleted"
    )
    args = parser.parse_args(argv)

    if args.selftest:
        return _selftest()

    if args.purge:
        return _purge(dry_run=args.dry_run)

    if not Path(config.db_path()).is_file():
        _say("No database yet. Run:  python seed.py --reset")
        return 1

    conn = db.connect()
    try:
        if conn.execute("SELECT COUNT(*) AS n FROM hospital").fetchone()["n"] == 0:
            _say("The database is empty. Run:  python seed.py --reset")
            return 1
    finally:
        conn.close()

    admin_token = os.environ.get("RDS_ADMIN_TOKEN") or secrets.token_urlsafe(24)
    server = web.make_server(args.host, args.port, admin_token)
    url = f"http://{args.host}:{args.port}/"

    _say("")
    _say(f"  RDS prototype {__version__} - {i18n.LOCALE_NAMES['es']} / English / 中文")
    _say(f"  open   : {url}")
    _say(f"  admin  : X-Admin-Token: {admin_token}")
    _say(f"  locales: {', '.join(i18n.available())}")
    _say("  stop   : Ctrl+C")
    _say("")

    if args.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        _say("\nBye.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
