"""Stage 2: the shell top bar, breadcrumb and keyboard command palette.

The palette is progressive enhancement over the server-rendered search form.
These checks protect the rendered fallback, the combobox/listbox contract, the
permission gate around global search, the external-script boundary and the CSS
rules that keep the top bar inside the viewport at every breakpoint.
"""

import re
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from core.icons import has_emoji
from core.models import Institution
from core.roles import ensure_roles

ROOT = Path(__file__).resolve().parents[2]
STATIC_DIR = ROOT / "static"
User = get_user_model()

ROLES = ("admin", "registrar", "bursar", "lecturer", "student", "parent")


def _read(relative):
    return (ROOT / relative).read_text(encoding="utf-8")


class CommandPaletteMarkupTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.inst = Institution.objects.create(
            name="Palette School", slug="palette-school", type="secondary"
        )
        ensure_roles(cls.inst)

    def _login(self, role, name=None):
        user = User.objects.create_user(
            name or f"palette-{role}",
            password="pw123456",
            role=role,
            institution=self.inst,
        )
        self.client.force_login(user)
        return user

    def _page(self):
        return self.client.get(reverse("help_center"))

    def test_signed_in_pages_render_a_native_dialog_palette(self):
        self._login("admin")
        html = self._page().content.decode()
        self.assertIn('<dialog class="command-palette" id="commandPalette"', html)
        self.assertIn('aria-labelledby="commandPaletteLabel"', html)
        self.assertIn('aria-describedby="commandPaletteHelp"', html)
        self.assertIn('aria-keyshortcuts="Control+K Meta+K"', html)
        self.assertIn('role="combobox"', html)
        self.assertIn('aria-autocomplete="list"', html)
        self.assertIn('aria-controls="commandPaletteResults"', html)
        self.assertIn('aria-activedescendant=""', html)
        self.assertIn('role="listbox"', html)
        self.assertIn('role="status"', html)
        self.assertIn('aria-live="polite"', html)
        self.assertIn('aria-haspopup="dialog"', html)

    def test_search_form_remains_a_working_fallback_without_javascript(self):
        self._login("admin")
        html = self._page().content.decode()
        action = re.escape(reverse("global_search"))
        self.assertRegex(
            html,
            r'<form class="topbar-search" action="' + action + r'" method="get" '
            r'role="search" data-command-form',
        )
        self.assertIn('name="q"', html)
        self.assertIn("data-command-input", html)
        self.assertIn('class="icon-btn command-nojs"', html)
        self.assertIn(f'href="{reverse("global_search")}"', html)
        self.assertIn("data-command-kbd", html)

    def test_global_search_is_only_offered_when_the_permission_exists(self):
        self._login("admin")
        admin_html = self._page().content.decode()
        self.assertIn(
            f'data-global-search-url="{reverse("global_search")}"', admin_html
        )
        self.assertIn('class="icon-btn command-nojs"', admin_html)
        self.assertIn('class="topbar-search"', admin_html)

        self._login("student")
        student_html = self._page().content.decode()
        self.assertNotIn("data-global-search-url", student_html)
        self.assertNotIn('class="icon-btn command-nojs"', student_html)
        self.assertNotIn('class="topbar-search"', student_html)
        self.assertIn("command-toggle-only", student_html)

    def test_every_role_gets_the_palette_and_a_semantic_breadcrumb(self):
        for role in ROLES:
            with self.subTest(role=role):
                self._login(role, f"palette-role-{role}")
                html = self._page().content.decode()
                self.assertIn('id="commandPalette"', html)
                self.assertIn('aria-label="Breadcrumb"', html)
                self.assertIn('class="crumb', html)
                self.assertIn('class="crumb-icon"', html)

    def test_platform_footer_no_longer_carries_inline_style(self):
        source = _read("templates/base.html")
        footer = re.search(r'<footer class="platform-footer"[^>]*>', source)
        self.assertIsNotNone(footer)
        self.assertNotIn("style=", footer.group(0))

    def test_the_palette_ship_is_external_and_not_inline(self):
        self._login("admin")
        html = self._page().content.decode()
        self.assertIn("command-palette.js", html)
        for match in re.finditer(r"<script\b[^>]*>(.*?)</script>", html, re.S):
            self.assertNotIn("commandPalette", match.group(1))


class CommandPaletteScriptTests(SimpleTestCase):
    def setUp(self):
        self.script = _read("static/js/command-palette.js")
        self.navigation = _read("static/js/navigation.js")

    def test_keyboard_contract_is_implemented(self):
        for needle in (
            "metaKey",
            "ctrlKey",
            "ArrowDown",
            "ArrowUp",
            "Home",
            "End",
            "Enter",
            "Escape",
            "aria-activedescendant",
            "showModal",
            "lastFocus",
            "focus()",
            "preventDefault",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, self.script)

    def test_palette_collects_real_shell_destinations(self):
        for needle in (
            ".side nav .nav-group",
            ".topbar-quick .dropdown-panel a",
            "[data-theme-toggle]",
            "data-global-search-url",
            "encodeURIComponent",
            "window.location.assign",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, self.script)

    def test_typed_text_can_never_become_markup(self):
        self.assertNotIn("innerHTML", self.script)
        self.assertNotIn("insertAdjacentHTML", self.script)
        self.assertNotIn("outerHTML", self.script)
        self.assertIn("textContent", self.script)
        self.assertIn("createElement", self.script)
        self.assertIn("replaceChildren", self.script)

    def test_dropdown_enhancement_supports_escape_and_outside_click(self):
        for needle in (
            'querySelectorAll("details.dropdown")',
            'setAttribute("aria-haspopup", "menu")',
            'setAttribute("aria-expanded"',
            'event.key === "Escape"',
            "pointerdown",
            "other.open = false",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, self.navigation)


class CommandPaletteStyleTests(SimpleTestCase):
    def setUp(self):
        self.css = _read("static/css/components.css")

    def test_topbar_is_a_single_row_that_cannot_overflow(self):
        self.assertRegex(
            self.css,
            r"\.topbar \{[^}]*flex-wrap: nowrap;[^}]*min-width: 0;[^}]*max-width: 100%;",
            re.S,
        )
        self.assertRegex(self.css, r"\.topbar-left \{[^}]*overflow: hidden;", re.S)
        self.assertRegex(
            self.css, r"\.topbar-actions \{[^}]*flex-wrap: nowrap;", re.S
        )
        for control in (
            ".menu",
            ".nav-collapse",
            ".command-toggle",
            ".bell",
            ".theme-toggle",
            ".topbar-quick",
            ".topbar-profile",
        ):
            with self.subTest(control=control):
                self.assertIn(control, self.css)

    def test_closed_dropdown_panels_do_not_take_layout_space(self):
        self.assertRegex(
            self.css,
            r"\.dropdown:not\(\[open\]\) > \.dropdown-panel \{[^}]*display: none;",
            re.S,
        )

    def test_quick_actions_panel_is_right_aligned_and_viewport_safe(self):
        block = re.search(
            r"\.topbar-quick \.dropdown-panel \{(?P<body>[^}]*)\}", self.css, re.S
        )
        self.assertIsNotNone(block)
        body = block.group("body")
        self.assertIn("right: 0", body)
        self.assertIn("left: auto", body)
        self.assertIn("calc(100vw", body)

    def test_optional_controls_hide_progressively(self):
        for breakpoint in ("1500", "1200", "1100", "900"):
            with self.subTest(breakpoint=breakpoint):
                self.assertIn(f"@media (max-width: {breakpoint}px)", self.css)
        for selector in (
            ".topbar-optional",
            ".topbar-feedback",
            ".profile-text",
            ".command-toggle",
            ".crumb-kicker",
        ):
            with self.subTest(selector=selector):
                self.assertIn(selector, self.css)

    def test_no_javascript_gets_a_plain_search_link(self):
        self.assertIn("html.no-js .command-toggle", self.css)
        self.assertIn("html.no-js .command-nojs", self.css)
        self.assertIn(".command-nojs", self.css)

    def test_palette_is_viewport_bounded_and_respects_reduced_motion(self):
        self.assertIn(".command-palette", self.css)
        self.assertIn("calc(100vw", self.css)
        self.assertIn("::backdrop", self.css)
        self.assertRegex(
            self.css,
            r"@media \(prefers-reduced-motion: reduce\) \{[^}]*"
            r"\.command-palette\[open\] \{[^}]*animation: none;",
            re.S,
        )


class ShellCacheAndAssetTests(TestCase):
    def test_the_palette_script_is_cached_with_the_shell(self):
        response = self.client.get(reverse("service_worker"))
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        match = re.search(r"const SHELL = (\[.*?\]);", body)
        self.assertIsNotNone(match)
        self.assertIn("js/command-palette.js", match.group(1))

    def test_stage_two_files_contain_no_emoji(self):
        for relative in (
            "templates/base.html",
            "static/js/command-palette.js",
            "static/js/navigation.js",
            "static/css/components.css",
        ):
            with self.subTest(relative=relative):
                self.assertFalse(has_emoji(_read(relative)))
