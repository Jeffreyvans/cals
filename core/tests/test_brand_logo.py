"""Brand logo asset and rendering tests.

The platform logo source of truth is static/img/brand/vanpere-logo.png. Derived
assets are generated from it and committed.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from django.contrib.staticfiles import finders
from django.test import Client, SimpleTestCase, TestCase
from django.urls import reverse

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "static" / "img" / "brand"

DERIVED = [
    "vanpere-logo-wide.png",
    "vanpere-logo-wide-2x.png",
    "vanpere-logo-wide.webp",
    "vanpere-logo-wide-2x.webp",
    "vanpere-logo-wide-dark.png",
    "vanpere-logo-wide-dark-2x.png",
    "vanpere-logo-wide-dark.webp",
    "vanpere-logo-wide-dark-2x.webp",
    "vanpere-mark-32.png",
    "vanpere-mark-48.png",
    "vanpere-mark-64.png",
    "vanpere-mark-180.png",
    "vanpere-mark-192.png",
    "vanpere-mark-512.png",
    "vanpere-mark-512-maskable.png",
    "favicon.ico",
    "favicon-16.png",
    "favicon-32.png",
    "apple-touch-icon.png",
    "vanpere-social-1200x630.png",
    "vanpere-social-1200x630.webp",
]

# Size limits (bytes) - generous but catch accidental huge files.
SIZE_LIMITS = {
    "vanpere-logo.png": 600_000,
    "vanpere-logo-wide.png": 120_000,
    "vanpere-logo-wide-2x.png": 250_000,
    "vanpere-logo-wide-dark.png": 120_000,
    "vanpere-logo-wide-dark-2x.png": 250_000,
    "vanpere-mark-512.png": 120_000,
    "vanpere-mark-512-maskable.png": 120_000,
    "vanpere-social-1200x630.png": 250_000,
    "favicon.ico": 20_000,
}


class BrandLogoAssetTests(SimpleTestCase):
    def test_source_logo_exists(self):
        self.assertTrue((STATIC / "vanpere-logo.png").exists())

    def test_all_derived_files_exist_and_under_size_limits(self):
        missing = []
        too_big = []
        for name in DERIVED:
            path = STATIC / name
            if not path.exists():
                missing.append(name)
                continue
            limit = SIZE_LIMITS.get(name, 300_000)
            size = path.stat().st_size
            if size > limit:
                too_big.append(f"{name}={size}>{limit}")
            if size <= 0:
                too_big.append(f"{name}=empty")
        self.assertEqual(missing, [], "Missing derived brand assets")
        self.assertEqual(too_big, [], "Brand assets over size limit/empty")

    def test_static_finders_resolve_brand_assets(self):
        for name in ["img/brand/vanpere-logo.png", "img/brand/vanpere-logo-wide.png",
                     "img/brand/vanpere-mark-64.png", "img/brand/favicon.ico",
                     "img/brand/vanpere-mark-512-maskable.png"]:
            with self.subTest(name=name):
                self.assertIsNotNone(finders.find(name), name)

    def test_manifest_lists_valid_icons(self):
        manifest = json.loads((ROOT / "static" / "manifest.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(manifest["icons"]), 3)
        sizes = set()
        purposes = set()
        for icon in manifest["icons"]:
            src = icon["src"]
            self.assertTrue(src.startswith("/static/img/brand/"))
            rel = src.removeprefix("/static/")
            found = finders.find(rel)
            self.assertIsNotNone(found, f"Manifest icon not found: {rel}")
            sizes.add(icon["sizes"])
            purposes.add(icon.get("purpose", ""))
            self.assertEqual(icon["type"], "image/png")
        self.assertIn("192x192", sizes)
        self.assertIn("512x512", sizes)
        self.assertIn("maskable", purposes)

    def test_no_reference_to_old_logo_names_remains(self):
        old_names = [
            "vanpere-wordmark-brown.svg",
            "vanpere-wordmark-green.svg",
            "vanpere-wordmark-marigold.svg",
            "vanpere-favicon.svg",
            "img/brand/icon-192.png",
            "img/brand/icon-512.png",
        ]
        offenders = []
        skip_dirs = {".git", "staticfiles", "node_modules", "__pycache__", ".pytest_cache", ".ruff_cache", "venv", ".venv", "media"}
        for path in ROOT.rglob("*"):
            if not path.is_file():
                continue
            if any(part in skip_dirs for part in path.relative_to(ROOT).parts):
                continue
            if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".ico", ".webp", ".woff", ".woff2", ".ttf", ".pdf", ".zip", ".pyc", ".sqlite3"}:
                continue
            # this test file and the history notes mention the names on purpose
            if path.name in {"test_brand_logo.py", "PROGRESS.md", "PLAN.md"}:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except Exception:
                continue
            for name in old_names:
                if name in text:
                    offenders.append(f"{path.relative_to(ROOT)}: {name}")
        self.assertEqual(offenders, [], "Old logo references remain")

    def test_collectstatic_finds_every_brand_file(self):
        # Use production-like staticfiles settings. Run collectstatic end-to-end in a
        # subprocess, overriding STATIC_ROOT in-process (settings hardcode STATIC_ROOT).
        static_root = ROOT / ".tmp_test_staticfiles_brand"
        if static_root.exists():
            import shutil

            shutil.rmtree(static_root)
        env = os.environ.copy()
        env["DJANGO_SETTINGS_MODULE"] = "config.settings"
        env["SECRET_KEY"] = "test-secret-key-for-collectstatic-brand"
        env["DEBUG"] = "0"
        env["ALLOWED_HOSTS"] = "localhost"
        env["SITE_URL"] = "https://example.com"
        # Satisfy production storage validation; collectstatic writes to STATIC_ROOT.
        env.setdefault("STORAGE_BACKEND", "s3")
        env.setdefault("AWS_STORAGE_BUCKET_NAME", "test-bucket")
        env.setdefault("AWS_ACCESS_KEY_ID", "test-key")
        env.setdefault("AWS_SECRET_ACCESS_KEY", "test-secret")
        env.setdefault("AWS_S3_ENDPOINT_URL", "https://s3.example.com")
        code = (
            "import os, django; "
            "os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings'); "
            "django.setup(); "
            "from django.conf import settings; "
            f"settings.STATIC_ROOT=r'''{static_root}'''; "
            "from django.core.management import call_command; "
            "call_command('collectstatic', interactive=False, clear=True, verbosity=0)"
        )
        cmd = [sys.executable, "-c", code]
        res = subprocess.run(cmd, cwd=str(ROOT), env=env, capture_output=True, text=True)
        try:
            self.assertEqual(
                res.returncode, 0, f"collectstatic failed:\n{res.stdout}\n{res.stderr}"
            )
            for name in [
                "img/brand/vanpere-logo-wide.png",
                "img/brand/vanpere-mark-192.png",
                "img/brand/vanpere-mark-512-maskable.png",
                "img/brand/favicon.ico",
            ]:
                self.assertTrue((static_root / name).exists(), name)
        finally:
            import shutil

            if static_root.exists():
                shutil.rmtree(static_root, ignore_errors=True)


class BrandLogoRenderTests(TestCase):
    def test_favicon_link_present_on_key_pages(self):
        client = Client()
        for url in [reverse("login"), reverse("about")]:
            res = client.get(url)
            self.assertEqual(res.status_code, 200)
            body = res.content.decode()
            self.assertIn("rel=\"icon\"", body)
            self.assertIn("brand/favicon-32.png", body)
            self.assertIn("apple-touch-icon", body)

    def test_public_templates_render_logo_with_alt_vanpere(self):
        client = Client()
        for url in [reverse("login"), reverse("about")]:
            res = client.get(url)
            self.assertEqual(res.status_code, 200)
            body = res.content.decode()
            self.assertIn("vanpere-logo-wide.png", body)
            self.assertIn("alt=\"Vanpere\"", body)
