"""Static assets resolve and low-data mode keeps the table fallback.

Every ``{% static %}`` reference and hard-coded ``/static/`` URL must point at a
file that the staticfiles finders can serve. The low-data stylesheet may hide
charts and illustrations, but it must not hide the whole chart card because
that card carries the accessible table fallback.
"""

from __future__ import annotations

import json
import os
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
EMPTY_IMAGE_SRC_RE = re.compile(r"<img\b[^>]*\bsrc\s*=\s*\"\"", re.I | re.S)


def _exact_static_file(path):
    """True when ``path`` exists with exactly this filename case.

    ``Path.exists`` is case-insensitive on Windows, so a template that points
    at ``Logo.svg`` can pass locally and 404 on a Linux container. Walk the
    static tree one component at a time and compare the real directory names.
    """
    try:
        relative = path.relative_to(STATIC_DIR)
    except ValueError:
        return False
    current = STATIC_DIR
    for part in relative.parts:
        if not current.is_dir():
            return False
        names = {entry.name for entry in current.iterdir()}
        if part not in names:
            return False
        current = current / part
    return current.is_file()


def _static_reference_path(reference, base=STATIC_DIR):
    reference = reference.strip()
    if reference.startswith("/static/"):
        reference = reference.removeprefix("/static/")
    elif reference.startswith("/"):
        return None
    return Path(os.path.normpath(base / reference))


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
                # Resolve relative URLs from the stylesheet's own folder, the
                # same way the browser and collectstatic do.
                path = _static_reference_path(reference, stylesheet.parent)
                if path is None or not _exact_static_file(path):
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

    def test_template_references_match_the_committed_filename_case(self):
        wrong_case = []
        for template in sorted(TEMPLATES_DIR.rglob("*.html")):
            text = template.read_text(encoding="utf-8")
            references = STATIC_TAG_RE.findall(text)
            references += [
                f"img/{rest}" if not rest.startswith("img/") else rest
                for rest in HARD_CODED_STATIC_RE.findall(text)
            ]
            for reference in references:
                if finders.find(reference) is None:
                    continue
                path = _static_reference_path(reference)
                if path is None or not _exact_static_file(path):
                    wrong_case.append(
                        f"{template.relative_to(ROOT)}: {reference}"
                    )
        self.assertEqual(
            wrong_case,
            [],
            "Static references whose filename case differs from the file on disk",
        )

    def test_css_references_match_the_committed_filename_case(self):
        wrong_case = []
        for stylesheet in sorted(STATIC_DIR.glob("css/*.css")):
            text = stylesheet.read_text(encoding="utf-8")
            for reference in CSS_URL_RE.findall(text):
                reference = reference.strip()
                if reference.startswith(("data:", "http:", "https:", "#")):
                    continue
                # Relative URLs such as ../img/foo.svg resolve from the
                # stylesheet's own folder; /static/... starts at STATIC_DIR.
                path = _static_reference_path(reference, stylesheet.parent)
                if path is None:
                    continue
                if not _exact_static_file(path):
                    wrong_case.append(
                        f"{stylesheet.relative_to(ROOT)}: {reference}"
                    )
        self.assertEqual(
            wrong_case,
            [],
            "CSS references whose filename case differs from the file on disk",
        )

    def test_brand_and_manifest_assets_match_the_committed_filename_case(self):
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
        wrong_case = [
            asset
            for asset in assets
            if finders.find(asset) is not None
            and not _exact_static_file(STATIC_DIR / asset)
        ]
        self.assertEqual(
            wrong_case,
            [],
            "Brand or manifest filenames that differ from the disk case",
        )

    def test_every_generated_landing_variant_exists(self):
        import importlib.util

        path = ROOT / "scripts" / "build_landing_images.py"
        spec = importlib.util.spec_from_file_location("build_landing_images", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        missing = []
        for stem, widths in module.IMAGES.items():
            for width in widths:
                for extension in ("webp", "jpg"):
                    reference = f"img/landing/{stem}-{width}.{extension}"
                    if not _exact_static_file(STATIC_DIR / reference):
                        missing.append(reference)
        self.assertEqual(missing, [], "Generated landing variants without a file")


class TypographyFoundationTests(SimpleTestCase):
    """The stage 1 type foundation stays self-hosted and consistent.

    These contracts protect the parts a screenshot cannot: the font is served
    from ``static/fonts`` with ``font-display: swap``, no template quietly adds
    a third-party font host, numbers line up, and motion stays in the designed
    150-250ms band.
    """

    def setUp(self):
        self.tokens = (STATIC_DIR / "css" / "tokens.css").read_text(encoding="utf-8")
        self.app = (STATIC_DIR / "css" / "app.css").read_text(encoding="utf-8")

    def test_figtree_is_self_hosted_and_swaps(self):
        self.assertIn('font-family: "Figtree"', self.tokens)
        self.assertGreaterEqual(self.tokens.count("@font-face"), 2)
        self.assertIn("font-display: swap", self.tokens)
        for file in (
            "../fonts/figtree/figtree-latin-400-800.woff2",
            "../fonts/figtree/figtree-latin-ext-400-800.woff2",
        ):
            with self.subTest(file=file):
                self.assertIn(file, self.tokens)
                path = _static_reference_path(file, STATIC_DIR / "css")
                self.assertTrue(_exact_static_file(path))

    def test_no_template_or_stylesheet_uses_a_third_party_font_host(self):
        offenders = []
        for path in list(TEMPLATES_DIR.rglob("*.html")) + list(
            STATIC_DIR.glob("css/*.css")
        ):
            text = path.read_text(encoding="utf-8")
            if "fonts.googleapis.com" in text or "fonts.gstatic.com" in text:
                offenders.append(str(path.relative_to(ROOT)))
        self.assertEqual(offenders, [], "Third-party font hosts found")

    def test_editorial_scale_and_tabular_numerals_are_defined(self):
        for token in (
            "--font-display",
            "--text-display",
            "--leading-snug",
            "--leading-relaxed",
            "--weight-semibold",
            "--numeric",
        ):
            with self.subTest(token=token):
                self.assertIn(token, self.tokens)
        self.assertIn("font-variant-numeric: var(--numeric)", self.app)

    def test_motion_tokens_stay_in_the_designed_band(self):
        self.assertIn("--motion-fast: 150ms", self.tokens)
        self.assertIn("--motion-base: 200ms", self.tokens)
        self.assertIn("--motion-slow: 250ms", self.tokens)
        self.assertIn("prefers-reduced-motion: reduce", self.tokens)


class EmptyImageSourceTests(SimpleTestCase):
    def test_no_template_hard_codes_an_empty_image_source(self):
        offenders = []
        for template in sorted(TEMPLATES_DIR.rglob("*.html")):
            text = template.read_text(encoding="utf-8")
            if EMPTY_IMAGE_SRC_RE.search(text):
                offenders.append(str(template.relative_to(ROOT)))
        self.assertEqual(offenders, [], "Templates that emit src=\"\"")

    def test_the_setup_preview_only_sets_a_source_when_one_exists(self):
        text = (TEMPLATES_DIR / "core" / "setup_wizard.html").read_text(
            encoding="utf-8"
        )
        self.assertIn(
            '{% if logo_preview %} src="{{ logo_preview }}"{% endif %}',
            text,
        )
        self.assertNotIn(
            '<img class="logo-preview" src="{{ logo_preview }}"',
            text,
        )
        self.assertNotIn(
            '<img class="logo-preview" id="wizard-logo-preview" '
            'src="{{ logo_preview }}"',
            text,
        )


class LowDataStyleTests(SimpleTestCase):
    def test_low_data_hides_charts_and_illustrations_not_the_fallback_card(self):
        css = (STATIC_DIR / "css" / "components.css").read_text(encoding="utf-8")
        self.assertIn(".low-data .chart-wrap", css)
        self.assertIn(".low-data .illustration", css)
        self.assertIn(".low-data .workspace-hero .hero-art", css)
        self.assertIn(".low-data [data-chart]", css)
        self.assertNotIn(".low-data .chart-card", css)


class PermissionLayoutAssetTests(SimpleTestCase):
    """Static guarantees for the long roles and permission screens.

    A real headless browser is not part of this project's test dependencies, so
    these tests protect the CSS/JS contract that keeps the matrix reachable:
    one scroll container, a documented stacking scale, room for the sticky Save
    bar and focus that is not hidden under the sticky top bar.
    """

    def setUp(self):
        self.components = (STATIC_DIR / "css" / "components.css").read_text(
            encoding="utf-8"
        )
        self.tokens = (STATIC_DIR / "css" / "tokens.css").read_text(
            encoding="utf-8"
        )

    def test_the_stacking_scale_is_documented_in_tokens(self):
        for token in (
            "--z-table-head",
            "--z-sticky",
            "--z-sticky-actions",
            "--z-topbar",
            "--z-dropdown",
            "--z-mobile-tabs",
            "--sticky-bar-h",
        ):
            with self.subTest(token=token):
                self.assertIn(token, self.tokens)

    def test_the_sticky_table_header_only_applies_inside_the_matrix(self):
        self.assertIn(".matrix-scroll .tbl th", self.components)
        # The plain table header must never be sticky on its own; only the
        # matrix rule (which starts with ``.matrix-scroll``) may be sticky.
        self.assertNotRegex(
            self.components,
            r"(?m)^\.tbl th \{\n\s+position:\s+sticky",
        )
        self.assertIn(".matrix-sticky", self.components)
        self.assertIn("overflow-x: auto", self.components)

    def test_the_save_bar_reserves_page_space_and_focus_stays_visible(self):
        self.assertIn(".sticky-actions", self.components)
        self.assertIn("var(--z-sticky-actions)", self.components)
        self.assertIn("padding-bottom: calc(var(--sticky-bar-h)", self.components)
        self.assertIn("scroll-padding-top", self.components)
        self.assertIn("scroll-margin-top", self.components)

    def test_the_permission_script_enhances_without_taking_over(self):
        script = (STATIC_DIR / "js" / "permissions.js").read_text(encoding="utf-8")
        for hook in (
            "data-matrix-role",
            "data-select-all",
            "data-row-select",
            "data-permission-search",
            "data-permission-custom-only",
        ):
            with self.subTest(hook=hook):
                self.assertIn(hook, script)
        # Progressive enhancement: never replace the server-rendered page.
        self.assertNotIn("innerHTML", script)
