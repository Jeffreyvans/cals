"""The public surface uses the Vanpere brand system.

The checks match the brief:

* the raw brand palette lives in ``static/css/tokens.css`` and every public
  template resolves its colours through those tokens (navy ``#243B53``, warm
  ivory, coral, teal, lavender, golden yellow and soft blue);
* the main text, button and border pairs reach WCAG AA contrast in both themes;
* the browser theme colour is navy ``#243B53`` and focus is a visible outline
  driven by ``--focus-ring``;
* every public and access page renders with the shared stylesheets, never a 500;
* institution branding appears without applying the institution's colours;
* photos get a CSS-only brand duotone and keep meaningful alt text;
* the verification, invitation and reset emails carry the brand palette and a
  plain-text version.

The scan reads the stylesheet and the templates as text, so it also covers the
HTML email templates that carry inline CSS.
"""

import re
import shutil
import tempfile
from datetime import timedelta
from io import BytesIO
from pathlib import Path

from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.template.loader import render_to_string
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.functional import empty
from django.utils.http import urlsafe_base64_encode
from PIL import Image

from accounts.models import EmailVerification, SignupLink, UserInvitation
from config.brand import PRODUCT_NAME
from core.branding import contrast_ratio
from core.logo import save_logo
from core.models import Institution, OutboundMessage

ROOT = Path(__file__).resolve().parents[2]
TOKENS_PATH = ROOT / "static" / "css" / "tokens.css"
CSS_PATH = ROOT / "static" / "css" / "public.css"
TEMPLATES_DIR = ROOT / "templates"

User = get_user_model()

# The raw brand palette. These names never change; components use the semantic
# roles in tokens.css instead.
BRAND = {
    "navy": "#243b53",
    "ivory": "#f8f6f1",
    "coral": "#f28b68",
    "teal": "#55a99b",
    "lavender": "#a99ae8",
    "golden": "#f2c66d",
    "blue": "#8cb9dd",
    "white": "#ffffff",
}

# Colours from earlier themes that must not creep back into the public surface.
OLD_COLOURS = {
    "#2b1a12",
    "#3e2723",
    "#4e342e",
    "#5d4037",
    "#6f4a36",
    "#8d6e63",
    "#a1887f",
    "#c4a998",
    "#dcc8b6",
    "#efe2d3",
    "#faf4ec",
    "#12403c",
    "#0b2b28",
    "#e8a317",
    "#a86f00",
    "#f7f5ef",
}

# Text and background pairs that must reach 4.5:1, in both themes.
CONTRAST_PAIRS = [
    ("--ink", "--bg"),
    ("--ink", "--surface"),
    ("--ink", "--surface-2"),
    ("--muted", "--bg"),
    ("--muted", "--surface"),
    ("--muted", "--surface-2"),
    ("--brand", "--bg"),
    ("--brand", "--surface"),
    ("--brand-strong", "--bg"),
    ("--on-brand", "--brand"),
    ("--on-brand", "--brand-strong"),
    ("--on-band", "--band"),
    ("--on-band", "--band-strong"),
    ("--bad", "--bad-bg"),
    ("--ok", "--bad-bg"),
]

TOKEN_CONTRAST_PAIRS = [
    ("--color-ink", "--color-bg"),
    ("--color-ink", "--color-surface"),
    ("--color-ink", "--color-surface-2"),
    ("--color-muted", "--color-bg"),
    ("--color-muted", "--color-surface"),
    ("--color-muted", "--color-surface-2"),
    ("--color-primary", "--color-bg"),
    ("--color-on-primary", "--color-primary"),
    ("--color-on-accent", "--color-accent"),
    ("--color-teal", "--color-bg"),
    ("--color-lavender", "--color-bg"),
    ("--color-golden", "--color-bg"),
    ("--color-blue", "--color-bg"),
    ("--color-ok", "--color-ok-bg"),
    ("--color-bad", "--color-bad-bg"),
    ("--color-warn", "--color-warn-bg"),
]

# UI borders need 3:1 rather than 4.5:1.
BORDER_PAIRS = [
    ("--line-strong", "--field"),
    ("--line-strong", "--bg"),
]

FOCUS_LIGHT = "#b45232"
FOCUS_DARK = "#f2a387"


def _public_templates():
    """Every template that belongs to the public, signed-out surface."""
    found = []
    for path in TEMPLATES_DIR.rglob("*.html"):
        text = path.read_text(encoding="utf-8")
        if (
            path.name == "public_base.html"
            or "public_base.html" in text
            or "css/public.css" in text
            or path.parent.name in {"public", "emails"}
        ):
            found.append(path)
    return found


def _hex_variants(raw):
    """Every spelling of a hex literal that counts as the same colour."""
    raw = raw.lower()
    if len(raw) in (3, 4):
        raw = "".join(char * 2 for char in raw)
    return "#" + raw[:6]


def _old_colour_hits(text):
    """Old theme colour literals in ``text``."""
    hits = []
    for match in re.finditer(r"#([0-9a-fA-F]{3,8})\b", text):
        value = _hex_variants(match.group(1))
        if value in OLD_COLOURS:
            hits.append(value)
    return hits


def _block_with(text, selector_re, needle="--color-bg"):
    # A selector can be written as a list (``:root[data-theme="dark"],
    # html.dark``), so allow anything that is not a brace before the body.
    blocks = [
        match.group(1)
        for match in re.finditer(selector_re + r"[^{}]*\{(.*?)\}", text, re.DOTALL)
    ]
    for block in blocks:
        if needle in block:
            return block
    for block in blocks:
        if "--bg" in block:
            return block
    return ""


def _variables(block):
    return {
        name: value.strip()
        for name, value in re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", block)
    }


def _resolve(variables, token, depth=0):
    value = variables.get(token, "")
    match = re.fullmatch(r"var\((--[\w-]+)\)", value.strip())
    if match and depth < 10:
        return _resolve(variables, match.group(1), depth + 1)
    return value.strip()


def _resolve_colour(variables, token, base_token="--bg", depth=0):
    """A token as an opaque hex colour, compositing translucent tints."""
    if depth > 10:
        return ""
    value = _resolve(variables, token)
    if not value:
        return ""
    match = re.fullmatch(r"rgba?\(([^)]*)\)", value.strip(), re.IGNORECASE)
    if not match:
        return value
    parts = [part for part in re.split(r"[,\s/]+", match.group(1).strip()) if part]
    try:
        channels = [int(float(part)) for part in parts[:3]]
        alpha = float(parts[3]) if len(parts) > 3 else 1.0
    except (ValueError, IndexError):
        return ""
    base = _resolve_colour(variables, base_token, "--bg", depth + 1)
    base_match = re.fullmatch(r"#([0-9a-fA-F]{6})", base.strip())
    if not base_match:
        return ""
    base_channels = [int(base_match.group(1)[i:i + 2], 16) for i in (0, 2, 4)]
    blended = [
        round(alpha * channel + (1 - alpha) * behind)
        for channel, behind in zip(channels, base_channels, strict=True)
    ]
    return "#" + "".join(f"{channel:02x}" for channel in blended)


def _rule(text, selector):
    match = re.search(re.escape(selector) + r"\s*\{(.*?)\}", text, re.DOTALL)
    return match.group(1) if match else ""


def _theme_variants(text):
    """The public stylesheet's light, dark and system-driven token sets."""
    light = _variables(_block_with(text, r":root"))
    dark = dict(light)
    dark.update(_variables(_block_with(text, r':root\[data-theme="dark"\]')))
    media = dict(light)
    media.update(
        _variables(_block_with(text, r':root:not\(\[data-theme="light"\]\)'))
    )
    return light, dark, media


def _token_theme_variants(text):
    """The token stylesheet's light and dark token sets."""
    light = _variables(_block_with(text, r":root"))
    dark = dict(light)
    dark.update(_variables(_block_with(text, r'\.dark,\s*:root\[data-theme="dark"\]')))
    return light, dark


class PublicBrandTokenTests(TestCase):
    """The brand palette is defined once and used by the public surface."""

    def test_tokens_define_every_brand_colour(self):
        text = TOKENS_PATH.read_text(encoding="utf-8")
        for name, value in BRAND.items():
            with self.subTest(colour=name):
                self.assertIn(f"--brand-{name}: {value};", text)

    def test_tokens_define_the_semantic_roles(self):
        text = TOKENS_PATH.read_text(encoding="utf-8")
        expected = {
            "--color-bg": "var(--brand-ivory)",
            "--color-surface": "var(--brand-white)",
            "--color-primary": "var(--brand-navy)",
            "--color-accent": "var(--brand-coral)",
            "--color-on-accent": "var(--brand-navy)",
        }
        for token, value in expected.items():
            with self.subTest(token=token):
                self.assertIn(f"{token}: {value};", text)

    def test_tokens_define_the_focus_ring(self):
        text = TOKENS_PATH.read_text(encoding="utf-8")
        self.assertIn(f"--focus-ring: {FOCUS_LIGHT};", text)
        self.assertIn(f"--focus-ring: {FOCUS_DARK};", text)

    def test_the_public_stylesheet_aliases_the_brand(self):
        text = CSS_PATH.read_text(encoding="utf-8")
        expected = {
            "--brown-900": BRAND["navy"],
            "--brown-50": BRAND["ivory"],
            "--brown-100": "#f1ede5",
            "--brown-200": "#e3ded4",
            "--coral": BRAND["coral"],
            "--lavender": BRAND["lavender"],
            "--golden": BRAND["golden"],
            "--soft-blue": BRAND["blue"],
        }
        for token, value in expected.items():
            with self.subTest(token=token):
                self.assertIn(f"{token}: {value};", text)
        self.assertIn("--brand: var(--brown-900);", text)
        self.assertIn("--brand-strong: var(--brown-950);", text)

    def test_no_old_theme_colours_remain(self):
        for path in [TOKENS_PATH, CSS_PATH, *_public_templates()]:
            text = path.read_text(encoding="utf-8")
            with self.subTest(file=path.name):
                self.assertEqual(
                    _old_colour_hits(text),
                    [],
                    f"Old theme colours in {path.name}: {_old_colour_hits(text)}",
                )

    def test_the_public_base_loads_the_shared_stylesheets(self):
        text = (TEMPLATES_DIR / "public_base.html").read_text(encoding="utf-8")
        self.assertIn("css/tokens.css", text)
        self.assertIn("css/components.css", text)
        self.assertIn("css/public.css", text)
        self.assertNotIn("css/landing.css", text)

    def test_the_login_page_loads_the_shared_stylesheets(self):
        text = (TEMPLATES_DIR / "registration" / "login.html").read_text(
            encoding="utf-8"
        )
        self.assertIn("css/tokens.css", text)
        self.assertIn("css/components.css", text)
        self.assertIn("css/public.css", text)
        self.assertNotIn("css/landing.css", text)

    def test_the_browser_theme_colour_is_navy(self):
        for name in ("public_base.html", "registration/login.html"):
            with self.subTest(template=name):
                text = (TEMPLATES_DIR / name).read_text(encoding="utf-8")
                self.assertIn(
                    '<meta name="theme-color" content="#243B53">', text
                )


class PublicContrastTests(TestCase):
    """The main text, button and border pairs must be readable in both themes."""

    def setUp(self):
        self.text = CSS_PATH.read_text(encoding="utf-8")
        self.light, self.dark, self.media = _theme_variants(self.text)
        self.tokens_text = TOKENS_PATH.read_text(encoding="utf-8")
        self.token_light, self.token_dark = _token_theme_variants(self.tokens_text)

    def _check(self, variables, label, pairs, minimum):
        for foreground, background in pairs:
            with self.subTest(theme=label, pair=f"{foreground} on {background}"):
                base = "--color-surface" if "--color-surface" in variables else "--surface"
                ratio = contrast_ratio(
                    _resolve_colour(variables, foreground, base),
                    _resolve_colour(variables, background, base),
                )
                self.assertIsNotNone(ratio)
                self.assertGreaterEqual(
                    round(ratio, 2),
                    minimum,
                    f"{foreground} on {background} is {ratio}",
                )

    def test_light_mode_pairs_meet_aa(self):
        self._check(self.light, "light", CONTRAST_PAIRS, 4.5)

    def test_dark_mode_pairs_meet_aa(self):
        self._check(self.dark, "dark", CONTRAST_PAIRS, 4.5)

    def test_brand_tokens_meet_aa_in_both_themes(self):
        self._check(self.token_light, "light", TOKEN_CONTRAST_PAIRS, 4.5)
        self._check(self.token_dark, "dark", TOKEN_CONTRAST_PAIRS, 4.5)

    def test_ui_borders_meet_three_to_one(self):
        self._check(self.light, "light", BORDER_PAIRS, 3.0)
        self._check(self.dark, "dark", BORDER_PAIRS, 3.0)

    def test_the_system_setting_matches_the_toggle(self):
        self.assertEqual(set(self.dark), set(self.media))
        for token in self.dark:
            with self.subTest(token=token):
                self.assertEqual(
                    _resolve(self.dark, token), _resolve(self.media, token)
                )

    def test_the_primary_button_pair_is_readable(self):
        block = _rule(self.text, ".btn")
        self.assertIn("background: var(--brand)", block)
        self.assertIn("color: var(--on-brand)", block)
        for label, theme in (("light", self.light), ("dark", self.dark)):
            with self.subTest(theme=label):
                ratio = contrast_ratio(
                    _resolve(theme, "--on-brand"), _resolve(theme, "--brand")
                )
                self.assertGreaterEqual(round(ratio, 2), 4.5)

    def test_the_deep_button_pair_is_readable(self):
        block = _rule(self.text, ".btn-deep")
        self.assertIn("background: var(--brand-strong)", block)
        self.assertIn("color: var(--on-brand-strong)", block)
        for label, theme in (("light", self.light), ("dark", self.dark)):
            with self.subTest(theme=label):
                ratio = contrast_ratio(
                    _resolve(theme, "--on-brand-strong"),
                    _resolve(theme, "--brand-strong"),
                )
                self.assertGreaterEqual(round(ratio, 2), 4.5)

    def test_focus_is_a_thick_navy_outline_with_a_cream_offset(self):
        self.assertIn("outline: 4px solid var(--brown-900);", self.text)
        self.assertIn("outline-offset: 3px;", self.text)
        # The dark variant flips the outline to cream for the navy page.
        self.assertIn("outline-color: var(--brown-50);", self.text)
        self.assertGreaterEqual(
            round(contrast_ratio(BRAND["navy"], BRAND["ivory"]), 2), 4.5
        )

    def test_the_focus_ring_tokens_are_contrast_safe(self):
        self.assertGreaterEqual(round(contrast_ratio(FOCUS_LIGHT, "#f8f6f1"), 2), 3.0)
        self.assertGreaterEqual(round(contrast_ratio(FOCUS_DARK, "#15232f"), 2), 3.0)

    def test_alerts_carry_an_icon_as_well_as_colour(self):
        self.assertIn('content: "i";', self.text)
        self.assertIn('content: "!";', self.text)
        self.assertIn('content: "\\2713";', self.text)


class PublicPageRenderTests(TestCase):
    """Every public page loads with the stylesheet and never a 500."""

    @classmethod
    def setUpTestData(cls):
        cls.institution = Institution.objects.create(
            name="Mavambo College",
            slug="mavambo",
            type="college",
            tagline="Learn. Serve. Lead.",
            about="A community college in Harare.",
            public_registration=True,
            staff_positions=["teacher"],
            contact_email="registrar@mavambo.test",
            contact_phone="+263771000111",
            primary_color="#123456",
            accent_color="#abcdef",
        )
        cls.user = User.objects.create_user(
            "tariro",
            password="Str0ngPassw0rd",
            role="student",
            institution=cls.institution,
            email="tariro@example.test",
            first_name="Tariro",
            last_name="Moyo",
        )

    def assertPublic(self, response):
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "css/tokens.css")
        self.assertContains(response, "css/components.css")
        self.assertContains(response, "css/public.css")
        self.assertContains(response, 'name="theme-color" content="#243B53"')

    def test_every_public_page_loads_with_the_stylesheet(self):
        link = SignupLink.objects.create(
            institution=self.institution, kind=SignupLink.Kind.ANY
        )
        urls = [
            reverse("landing"),
            reverse("login"),
            reverse("learn_index"),
            reverse("learn_features"),
            reverse("learn_for_schools"),
            reverse("learn_for_colleges"),
            reverse("learn_for_parents_and_students"),
            reverse("learn_security_and_privacy"),
            reverse("learn_pricing_and_contact"),
            reverse("learn_faq"),
            reverse("institution_public", args=[self.institution.slug]),
            reverse("institution_login", args=[self.institution.slug]),
            reverse("register_choice"),
            reverse("register_student"),
            reverse("register_staff"),
            reverse("register_staff_sent"),
            reverse("register_contact", args=[self.institution.pk]),
            reverse("signup_link", args=[link.token]),
            reverse("password_reset"),
            reverse("password_reset_done"),
            reverse("password_reset_complete"),
            reverse("privacy_notice"),
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertPublic(self.client.get(url))

    def test_password_reset_confirm_page_loads(self):
        uid = urlsafe_base64_encode(force_bytes(self.user.pk))
        token = default_token_generator.make_token(self.user)
        url = reverse(
            "password_reset_confirm", kwargs={"uidb64": uid, "token": token}
        )
        self.assertPublic(self.client.get(url, follow=True))

    def test_verify_email_page_loads(self):
        verification = EmailVerification.objects.create(user=self.user)
        response = self.client.get(
            reverse("register_verify_email", args=[verification.token])
        )
        self.assertPublic(response)

    def test_invitation_page_loads(self):
        invitation = UserInvitation.objects.create(
            user=self.user, expires_at=timezone.now() + timedelta(hours=72)
        )
        response = self.client.get(
            reverse("accept_invitation", args=[invitation.token])
        )
        self.assertPublic(response)

    def test_force_password_change_page_loads(self):
        self.user.must_change_password = True
        self.user.save(update_fields=["must_change_password"])
        self.client.force_login(self.user)
        self.assertPublic(self.client.get(reverse("password_change")))

    def test_the_landing_page_redirects_signed_in_visitors_to_the_dashboard(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("landing"))
        self.assertRedirects(
            response, reverse("dashboard"), fetch_redirect_response=False
        )

    def test_unknown_institution_is_a_404_not_a_500(self):
        response = self.client.get(
            reverse("institution_public", args=["does-not-exist"])
        )
        self.assertEqual(response.status_code, 404)


class InstitutionBrandingOnPublicPagesTests(PublicPageRenderTests):
    """Institution branding stays, but the page colours stay on-brand."""

    def test_the_institution_page_shows_name_tagline_and_about(self):
        response = self.client.get(
            reverse("institution_public", args=[self.institution.slug])
        )
        self.assertPublic(response)
        self.assertContains(response, "Mavambo College")
        self.assertContains(response, "Learn. Serve. Lead.")
        self.assertContains(response, "A community college in Harare.")
        self.assertContains(response, "brand-badge")
        self.assertContains(response, f"Powered by {PRODUCT_NAME}")

    def test_the_institution_colours_are_not_applied_to_public_pages(self):
        for url in (
            reverse("institution_public", args=[self.institution.slug]),
            reverse("institution_login", args=[self.institution.slug]),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertNotContains(response, "#123456")
                self.assertNotContains(response, "#abcdef")
                self.assertNotContains(response, "--inst-primary")

    def test_the_institution_page_keeps_the_brand_palette(self):
        response = self.client.get(
            reverse("institution_public", args=[self.institution.slug])
        )
        self.assertContains(response, "institution-page")
        self.assertContains(response, 'name="theme-color" content="#243B53"')
        self.assertIn("css/public.css", response.content.decode())

    def test_a_logo_gets_a_soft_ivory_backing(self):
        text = CSS_PATH.read_text(encoding="utf-8")
        badge = _rule(text, ".brand-badge")
        self.assertIn("background: var(--brown-50)", badge)
        self.assertIn("border: 1px solid var(--brown-200)", badge)
        contact = _rule(text, ".contact-logo")
        self.assertIn("background: var(--brown-50)", contact)
        self.assertIn("object-fit: contain", contact)

    def test_a_very_light_and_a_very_dark_logo_render_on_the_badge(self):
        for label, colour in (
            ("light", (250, 247, 240)),
            ("dark", (12, 9, 7)),
        ):
            with self.subTest(logo=label):
                with self._logo_media():
                    self._store_logo(colour)
                    response = self.client.get(
                        reverse("institution_public", args=[self.institution.slug])
                    )
                    self.assertPublic(response)
                    body = response.content.decode()
                    self.assertIn("institutions/mavambo/logos/", body)
                    self.assertIn('alt="Mavambo College logo"', body)
                    self.assertIn("brand-badge", body)

    def _logo_media(self):
        return _MediaRoot()

    def _store_logo(self, colour):
        buffer = BytesIO()
        Image.new("RGB", (400, 400), colour).save(buffer, format="PNG")
        save_logo(
            self.institution,
            SimpleUploadedFile("crest.png", buffer.getvalue(), "image/png"),
        )
        self.institution.refresh_from_db()


class _MediaRoot:
    """Point file storage at a throwaway folder for one test."""

    def __enter__(self):
        self.path = tempfile.mkdtemp(prefix="edusphere-public-media-")
        self.override = override_settings(MEDIA_ROOT=self.path)
        self.override.enable()
        default_storage._wrapped = empty
        return self

    def __exit__(self, *exc_info):
        self.override.disable()
        default_storage._wrapped = empty
        shutil.rmtree(self.path, ignore_errors=True)
        return False


class PublicPhotoTreatmentTests(PublicPageRenderTests):
    """Photos get a CSS-only brand overlay and keep meaningful alt text."""

    def test_the_photos_use_a_css_only_brand_duotone(self):
        text = CSS_PATH.read_text(encoding="utf-8")
        image_rule = _rule(text, ".media img")
        self.assertIn("filter: sepia(", image_rule)
        self.assertIn("saturate(", image_rule)
        overlay = re.search(r"\.media::after\s*\{(.*?)\}", text, re.DOTALL).group(1)
        self.assertIn("linear-gradient", overlay)
        self.assertIn("mix-blend-mode: multiply", overlay)
        self.assertIn("rgba(36, 59, 83", overlay)
        self.assertIn("rgba(21, 35, 47", overlay)

    def test_photos_keep_meaningful_alt_text(self):
        response = self.client.get(reverse("login"))
        body = response.content.decode()
        self.assertIn(
            'alt="Students working together at desks in a bright classroom."',
            body,
        )
        self.assertIn(
            'alt="Secondary school students at work in a classroom."', body
        )
        self.assertNotIn('alt=""', body)

    def test_reduced_motion_is_respected(self):
        text = CSS_PATH.read_text(encoding="utf-8")
        self.assertIn("@media (prefers-reduced-motion: reduce)", text)
        self.assertIn("animation-duration: 0.001ms !important", text)


class PublicThemeToggleTests(PublicPageRenderTests):
    """The dark variant is switched by the system and by a remembered toggle."""

    def test_public_pages_offer_the_theme_toggle(self):
        for url in (
            reverse("landing"),
            reverse("login"),
            reverse("register_choice"),
            reverse("learn_index"),
            reverse("institution_public", args=[self.institution.slug]),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, "data-theme-toggle")
                self.assertContains(response, "edusphere.public.theme")

    def test_the_stylesheet_honours_a_remembered_choice(self):
        text = CSS_PATH.read_text(encoding="utf-8")
        self.assertIn(':root[data-theme="dark"]', text)
        self.assertIn(':root:not([data-theme="light"])', text)
        self.assertIn(':root[data-theme="dark"] .theme-toggle .icon-sun', text)

    def test_the_signed_in_app_keeps_its_own_theme(self):
        staff = User.objects.create_user(
            "registrar",
            password="Str0ngPassw0rd",
            role="registrar",
            institution=self.institution,
        )
        self.client.force_login(staff)
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "css/app.css")
        self.assertNotContains(response, "css/public.css")


class PublicEmailTests(PublicPageRenderTests):
    """Verification, invitation and reset emails carry the brand palette."""

    def assertBrandEmail(self, html):
        self.assertIn("#f8f6f1", html)
        self.assertIn("#243b53", html)
        self.assertIn("#e3ded4", html)
        self.assertIn("#556572", html)
        self.assertEqual(_old_colour_hits(html), [])

    def test_the_email_templates_use_the_brand_palette(self):
        for path in (TEMPLATES_DIR / "emails").glob("*.html"):
            text = path.read_text(encoding="utf-8")
            with self.subTest(template=path.name):
                self.assertEqual(
                    _old_colour_hits(text),
                    [],
                    f"Old theme colours in {path.name}: {_old_colour_hits(text)}",
                )

    def test_the_verification_email_has_html_and_plain_text(self):
        from accounts.registration import send_email_verification

        verification = send_email_verification(self.user)
        self.assertIsNotNone(verification)
        message = OutboundMessage.all_objects.filter(
            recipient=self.user.email
        ).latest("pk")
        self.assertIn(str(verification.token), message.body)
        self.assertNotIn("<", message.body)
        self.assertBrandEmail(message.html_body)

    def test_the_invitation_email_has_html_and_plain_text(self):
        from accounts.user_admin import create_invitation

        invitation = create_invitation(self.user)
        message = OutboundMessage.all_objects.filter(
            recipient=self.user.email
        ).latest("pk")
        self.assertIn(str(invitation.token), message.body)
        self.assertNotIn("<", message.body)
        self.assertBrandEmail(message.html_body)

    def test_the_password_reset_email_template_renders_in_brand_colours(self):
        html = render_to_string(
            "emails/password_reset.html",
            {
                "user": self.user,
                "protocol": "https",
                "domain": "example.test",
                "uid": "abc",
                "token": "xyz",
            },
        )
        self.assertBrandEmail(html)
        self.assertIn("/reset/", html)

    def test_a_password_reset_sends_an_html_alternative_and_plain_text(self):
        mail.outbox = []
        response = self.client.post(
            reverse("password_reset"), {"email": self.user.email}
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        alternatives = [content for content, _ in message.alternatives]
        self.assertTrue(alternatives)
        self.assertBrandEmail(alternatives[0])
        # The plain-text version is kept alongside the rich one.
        self.assertIn("/reset/", message.body)
        self.assertNotIn("<", message.body)
