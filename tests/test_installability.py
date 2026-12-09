"""Tests for the installable shell (D4's minimum, implemented from D1).

The promise to defend in the demo is narrow and these tests keep it narrow:

  * the manifest exists, parses, and carries what a browser needs to offer
    "Install app" (name, short_name, start_url, standalone, icons 192/512);
  * every icon declared in the manifest exists on disk at the declared size;
  * the page links the manifest, sets a theme colour and an iOS touch icon;
  * the server will actually serve ``.webmanifest`` and ``.png`` with the right
    content type - a manifest served as octet-stream is silently rejected;
  * the service worker does NOT cache anything, because "installable" must not
    quietly become "offline copy of personal data".
"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from app import web

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"
MANIFEST = STATIC / "manifest.webmanifest"
INDEX = STATIC / "index.html"


class ManifestTest(unittest.TestCase):
    def setUp(self) -> None:
        self.assertTrue(MANIFEST.is_file(), "manifest.webmanifest is missing")
        self.manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))

    def test_has_the_fields_a_browser_requires(self) -> None:
        for field in ("name", "short_name", "start_url", "display", "icons"):
            self.assertIn(field, self.manifest, f"manifest missing {field!r}")
        self.assertEqual(self.manifest["display"], "standalone")
        self.assertEqual(self.manifest["lang"], "es")
        self.assertEqual(self.manifest["start_url"], "/")

    def test_declares_192_and_512_and_a_maskable_variant(self) -> None:
        sizes = {icon["sizes"] for icon in self.manifest["icons"]}
        self.assertIn("192x192", sizes)
        self.assertIn("512x512", sizes)
        purposes = {icon.get("purpose", "any") for icon in self.manifest["icons"]}
        self.assertIn("maskable", purposes, "Android crops icons; maskable avoids a clipped logo")

    def test_every_declared_icon_exists_at_its_size(self) -> None:
        # PNG dimensions are in the IHDR chunk: 8-byte signature, then
        # length+type (8 bytes), then width and height as big-endian uint32.
        # Parsed by hand so this test needs no image library - CI has none.
        for icon in self.manifest["icons"]:
            path = STATIC / icon["src"].lstrip("/")
            self.assertTrue(path.is_file(), f"{icon['src']} declared but not on disk")
            data = path.read_bytes()[:24]
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n", f"{icon['src']} is not a PNG")
            width = int.from_bytes(data[16:20], "big")
            height = int.from_bytes(data[20:24], "big")
            expected = icon["sizes"]
            self.assertEqual(
                f"{width}x{height}", expected, f"{icon['src']} is {width}x{height}, declared {expected}"
            )

    def test_theme_colour_matches_the_stylesheet_accent(self) -> None:
        css = (STATIC / "style.css").read_text(encoding="utf-8")
        accent = re.search(r"--accent:\s*(#[0-9a-fA-F]{6})", css).group(1).lower()
        self.assertEqual(self.manifest["theme_color"].lower(), accent)


class PageWiringTest(unittest.TestCase):
    def setUp(self) -> None:
        self.html = INDEX.read_text(encoding="utf-8")

    def test_page_links_manifest_and_icons(self) -> None:
        self.assertIn('rel="manifest"', self.html)
        self.assertIn("manifest.webmanifest", self.html)
        self.assertIn('rel="apple-touch-icon"', self.html)
        self.assertIn('name="theme-color"', self.html)

    def test_viewport_allows_safe_areas(self) -> None:
        self.assertIn("viewport-fit=cover", self.html)

    def test_service_worker_is_registered_from_a_file(self) -> None:
        # Inline would be blocked by the CSP (script-src 'self').
        self.assertIn("register-sw.js", self.html)
        self.assertTrue((STATIC / "register-sw.js").is_file())


class ServiceWorkerTest(unittest.TestCase):
    @staticmethod
    def _code_only(source: str) -> str:
        """Drop comments: a comment saying "no respondWith" is not a cache."""
        without_blocks = re.sub(r"/\*.*?\*/", "", source, flags=re.S)
        return re.sub(r"^\s*//.*$", "", without_blocks, flags=re.M)

    def test_worker_does_not_cache_anything(self) -> None:
        source = self._code_only((STATIC / "sw.js").read_text(encoding="utf-8"))
        for forbidden in ("caches.open", "cache.add", "cache.put", "respondWith"):
            self.assertNotIn(
                forbidden, source, f"the minimal worker must not cache ({forbidden})"
            )


class ServerTest(unittest.TestCase):
    def test_static_route_serves_the_new_file_types(self) -> None:
        for path in (
            "/manifest.webmanifest",
            "/icons/icon-192.png",
            "/icons/icon-maskable-512.png",
            "/sw.js",
            "/register-sw.js",
        ):
            self.assertIsNotNone(web._STATIC.match(path), f"{path} would 404")
        self.assertEqual(web._CONTENT_TYPES[".webmanifest"], "application/manifest+json")
        self.assertEqual(web._CONTENT_TYPES[".png"], "image/png")

    def test_static_route_still_rejects_traversal(self) -> None:
        for path in ("/../schema.sql", "/icons/../../app/schema.sql", "/icons/evil.txt"):
            self.assertIsNone(web._STATIC.match(path), f"{path} must not match the whitelist")


if __name__ == "__main__":
    unittest.main()
