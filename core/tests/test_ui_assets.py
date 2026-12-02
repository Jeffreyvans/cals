"""Static assets resolve and low-data mode keeps the table fallback.

Every ``{% static %}`` reference and hard-coded ``/static/`` URL must point at a
file that the staticfiles finders can serve. The low-data stylesheet may hide
charts and illustrations, but it must not hide the whole chart card because
that card carries the accessible table fallback.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from django.contrib.staticfiles import finders
from django.test import SimpleTestCase

from config import brand

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES_DIR = ROOT / "templates"
STATIC_DIR = ROOT / "static"

STATIC_TAG_RE = re.compile(r"{%\s*static\s+['\"]([^'\"]+)['\"]\s*%}")
HARD_CODED_STATIC_RE = re.compile(r"/static/([A-Za-z0-9_./-]+)")
CSS_URL_RE = re.compile(r"url\(\s*['\"]?([^'\")]+)['\"]?\s*\)")


class StaticReferenceTests(SimpleTestCase):
    def test_every_template_static_reference_resolves(self):
        missing = []
        for template in sorted(TEMPLATES_DIR.rglob("*.html")):
            text = template.read_text(encoding="utf-8")
            references = STATIC_TAG_RE.findall(text)
            references += HARD_CODED_STATIC_RE.findall(text)
            for reference in references:
                if finders.find(reference) is None:
                    missing.append(f"{template.relative_to(ROOT)}: {reference}")
        self.assertEqual(missing, [], "Template static references without a file")

    def test_css_url_references_resolve(self):
        missing = []
        for stylesheet in sorted(STATIC_DIR.glob("css/*.css")):
            text = stylesheet.read_text(encoding="utf-8")
            for reference in CSS_URL_RE.findall(text):
                reference = reference.strip()
                if reference.startswith(("data:", "http:", "https:", "#")):
                    continue
                reference = reference.removeprefix("/static/")
                if finders.find(reference) is None:
                    missing.append(f"{stylesheet.relative_to(ROOT)}: {reference}")
        self.assertEqual(missing, [], "CSS assets without a file")

    def test_brand_assets_and_the_manifest_icons_exist(self):
        assets = [
            brand.LOGO_PUBLIC,
            brand.LOGO_APP,
            brand.LOGO_MARIGOLD,
            brand.FAVICON,
        ]
        manifest = json.loads((STATIC_DIR / "manifest.json").read_text(encoding="utf-8"))
        assets += [
            icon["src"].removeprefix("/static/") for icon in manifest["icons"]
        ]
        missing = [asset for asset in assets if finders.find(asset) is None]
        self.assertEqual(missing, [], "Brand assets without a file")


class LowDataStyleTests(SimpleTestCase):
    def test_low_data_hides_charts_and_illustrations_not_the_fallback_card(self):
        css = (STATIC_DIR / "css" / "components.css").read_text(encoding="utf-8")
        self.assertIn(".low-data .chart-wrap", css)
        self.assertIn(".low-data .illustration", css)
        self.assertIn(".low-data .workspace-hero .hero-art", css)
        self.assertIn(".low-data [data-chart]", css)
        self.assertNotIn(".low-data .chart-card", css)
