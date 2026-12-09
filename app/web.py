"""HTTP layer - standard library only, on purpose.

Why ``http.server`` instead of FastAPI/Flask: the deliverable must be portable
and reproducible with zero installation (see ARCHITECTURE.md section 7). The
cost is that routing, JSON parsing and security headers are written here by
hand; the benefit is that every one of them is visible and auditable, which is
exactly what the defence asks about.

Rules this layer follows:
  * it never returns localised text - only ``{"error": {"code", "params"}}``;
  * it never builds SQL - it calls ``app.services.booking``;
  * it binds to loopback by default;
  * every response carries the security headers below.
"""

from __future__ import annotations

import json
import re
import secrets
import sys
import traceback
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from app import __version__, config, db, i18n
from app.services import booking
from contracts import implementations, insurance_v1, scheduling_v1
from contracts.errors import DomainError

STATIC_DIR = Path(__file__).resolve().parent / "static"
MAX_BODY_BYTES = 64 * 1024

_APPOINTMENT = re.compile(r"^/api/appointments/([A-Za-z0-9\-]+)$")
_APPOINTMENT_CANCEL = re.compile(r"^/api/appointments/([A-Za-z0-9\-]+)/cancel$")
_I18N = re.compile(r"^/i18n/([a-z]{2})\.json$")
_STATIC = re.compile(
    r"^/((?:icons/)?[a-z0-9._-]+\.(?:html|css|js|svg|ico|png|webmanifest))$"
)

_CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
    ".json": "application/json; charset=utf-8",
    # Installability: the browser refuses a manifest served as octet-stream or
    # text/plain, so the exact type matters as much as the file itself.
    ".webmanifest": "application/manifest+json",
    ".png": "image/png",
}

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; "
        "img-src 'self' data:; connect-src 'self'; base-uri 'none'; "
        "form-action 'none'; frame-ancestors 'none'"
    ),
}


class RdsHandler(BaseHTTPRequestHandler):
    server_version = f"RDS/{__version__}"
    protocol_version = "HTTP/1.1"

    # -- plumbing ----------------------------------------------------------
    def log_message(self, fmt: str, *args: Any) -> None:
        sys.stderr.write(f"{self.address_string()} {fmt % args}\n")

    def _headers(self, content_type: str, length: int, extra: dict[str, str] | None = None) -> None:
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        for key, value in SECURITY_HEADERS.items():
            self.send_header(key, value)
        for key, value in (extra or {}).items():
            self.send_header(key, value)

    def _send_bytes(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self._headers(content_type, len(body))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, body, _CONTENT_TYPES[".json"])

    def _send_error_code(self, error: DomainError) -> None:
        self._send_json(error.http_status, {"error": error.as_dict()})

    def _send_status(self, status: int, code: str) -> None:
        self._send_json(status, {"error": {"code": code, "params": {}}})

    def _body_json(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError as exc:
            raise DomainError("VALIDATION_ERROR", {"field": "Content-Length"}) from exc
        if length <= 0:
            return {}
        if length > MAX_BODY_BYTES:
            raise DomainError("VALIDATION_ERROR", {"field": "body_too_large"})
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise DomainError("VALIDATION_ERROR", {"field": "body"}) from exc
        if not isinstance(payload, dict):
            raise DomainError("VALIDATION_ERROR", {"field": "body"})
        return payload

    def _extract_token(self) -> str:
        header = self.headers.get("Authorization") or ""
        if header.lower().startswith("bearer "):
            return header[7:].strip()
        return (self.headers.get("X-Access-Token") or "").strip()

    # -- dispatch ----------------------------------------------------------
    def do_HEAD(self) -> None:  # noqa: N802
        self.do_GET()

    def do_GET(self) -> None:  # noqa: N802
        path = urlsplit(self.path).path
        try:
            if path in ("/", "/index.html"):
                return self._serve_static("index.html")
            match = _STATIC.match(path)
            if match:
                return self._serve_static(match.group(1))
            match = _I18N.match(path)
            if match:
                return self._serve_i18n(match.group(1))
            if path == "/api/catalog":
                return self._with_conn(self._api_catalog)
            if path == "/api/health":
                return self._with_conn(self._api_health)
            if path == "/api/audit":
                return self._with_conn(self._api_audit)
            match = _APPOINTMENT.match(path)
            if match:
                return self._with_conn(
                    lambda conn: self._api_get_appointment(conn, match.group(1))
                )
            self._send_status(HTTPStatus.NOT_FOUND, "NOT_FOUND")
        except DomainError as error:
            self._send_error_code(error)
        except Exception:  # pragma: no cover - last-resort guard
            self._log_crash()
            self._send_status(HTTPStatus.INTERNAL_SERVER_ERROR, "INTERNAL_ERROR")

    def do_POST(self) -> None:  # noqa: N802
        path = urlsplit(self.path).path
        try:
            if path == "/api/match":
                return self._with_conn(lambda conn: self._api_match(conn))
            if path == "/api/appointments":
                return self._with_conn(lambda conn: self._api_book(conn))
            match = _APPOINTMENT_CANCEL.match(path)
            if match:
                return self._with_conn(
                    lambda conn: self._api_cancel(conn, match.group(1))
                )
            self._send_status(HTTPStatus.NOT_FOUND, "NOT_FOUND")
        except DomainError as error:
            self._send_error_code(error)
        except Exception:  # pragma: no cover
            self._log_crash()
            self._send_status(HTTPStatus.INTERNAL_SERVER_ERROR, "INTERNAL_ERROR")

    def do_DELETE(self) -> None:  # noqa: N802
        path = urlsplit(self.path).path
        try:
            if path == "/api/me":
                return self._with_conn(self._api_erase)
            self._send_status(HTTPStatus.NOT_FOUND, "NOT_FOUND")
        except DomainError as error:
            self._send_error_code(error)
        except Exception:  # pragma: no cover
            self._log_crash()
            self._send_status(HTTPStatus.INTERNAL_SERVER_ERROR, "INTERNAL_ERROR")

    def _log_crash(self) -> None:
        sys.stderr.write("--- unhandled error ---\n")
        traceback.print_exc()

    def _with_conn(self, handler) -> None:
        """One connection per request, and a fresh set of domain instances.

        The implementation registry caches instances per connection id; a
        closed connection's id can be reused by the OS, so the cache is cleared
        before every request. D3's holds are per-instance and per-request by
        design: a booking confirmation happens inside a single request.
        """
        implementations.reset()
        conn = db.connect()
        try:
            handler(conn)
        finally:
            conn.close()

    # -- static / i18n -----------------------------------------------------
    def _serve_static(self, name: str) -> None:
        target = (STATIC_DIR / name).resolve()
        if STATIC_DIR not in target.parents and target.parent != STATIC_DIR:
            self._send_status(HTTPStatus.NOT_FOUND, "NOT_FOUND")
            return
        if not target.is_file():
            self._send_status(HTTPStatus.NOT_FOUND, "NOT_FOUND")
            return
        content_type = _CONTENT_TYPES.get(target.suffix, "application/octet-stream")
        self._send_bytes(HTTPStatus.OK, target.read_bytes(), content_type)

    def _serve_i18n(self, locale: str) -> None:
        if locale not in i18n.SUPPORTED_LOCALES:
            self._send_status(HTTPStatus.NOT_FOUND, "NOT_FOUND")
            return
        path = i18n.CATALOG_DIR / f"{locale}.json"
        if not path.is_file():
            self._send_status(HTTPStatus.NOT_FOUND, "NOT_FOUND")
            return
        self._send_bytes(HTTPStatus.OK, path.read_bytes(), _CONTENT_TYPES[".json"])

    # -- api ---------------------------------------------------------------
    def _api_catalog(self, conn) -> None:
        catalog = implementations.hospital_directory(conn).catalog()
        self._send_json(
            HTTPStatus.OK,
            {
                "version": __version__,
                "cities": list(catalog.cities),
                "specialties": list(catalog.specialties),
                "windows": list(booking.WINDOW_CHOICES),
                "locales": i18n.locale_choices(),
                "default_locale": i18n.negotiate(self.headers.get("Accept-Language")),
                "contracts": {
                    "insurance": insurance_v1.VERSION,
                    "scheduling": scheduling_v1.VERSION,
                },
            },
        )

    def _api_health(self, conn) -> None:
        insurance = implementations.insurance_provider(conn).health()
        scheduling = implementations.hospital_directory(conn).health()
        self._send_json(
            HTTPStatus.OK,
            {
                "version": __version__,
                "insurance": insurance._asdict(),
                "scheduling": scheduling._asdict(),
                "invariants": db.verify_invariants(conn),
                "pii": db.pii_report(conn),
            },
        )

    def _api_match(self, conn) -> None:
        payload = self._body_json()
        self._send_json(HTTPStatus.OK, booking.match(conn, payload))

    def _api_book(self, conn) -> None:
        payload = self._body_json()
        slot_ref = str(payload.pop("slot_ref", "") or "")
        if not slot_ref:
            raise DomainError("VALIDATION_ERROR", {"field": "slot_ref"})
        result = booking.book(conn, payload, slot_ref)
        self._send_json(HTTPStatus.CREATED, result)

    def _api_get_appointment(self, conn, code: str) -> None:
        self._send_json(
            HTTPStatus.OK, booking.get_appointment(conn, unquote(code), self._extract_token())
        )

    def _api_cancel(self, conn, code: str) -> None:
        self._send_json(
            HTTPStatus.OK, booking.cancel_appointment(conn, unquote(code), self._extract_token())
        )

    def _api_erase(self, conn) -> None:
        self._send_json(HTTPStatus.OK, booking.erase_patient(conn, self._extract_token()))

    def _api_audit(self, conn) -> None:
        expected = getattr(self.server, "admin_token", "")
        provided = (self.headers.get("X-Admin-Token") or "").strip()
        if not expected or not provided or not secrets.compare_digest(provided, expected):
            raise DomainError("UNAUTHORIZED")
        rows = booking.audit_trail(conn, limit=50)
        self._send_json(HTTPStatus.OK, {"entries": rows})


class RdsServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], admin_token: str) -> None:
        super().__init__(address, RdsHandler)
        self.admin_token = admin_token


def make_server(host: str, port: int, admin_token: str) -> RdsServer:
    return RdsServer((host, port), admin_token)
