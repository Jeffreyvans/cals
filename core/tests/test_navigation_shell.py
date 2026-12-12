"""Accessible navigation shell and the single Lucide icon registry.

These checks are deliberately source-and-render based: the shell has to work as
server-rendered HTML and its browser behaviour has to live in small external
files. The tests cover the aria contracts, the no-JavaScript path, local icon
files, the document/email emoji guards, and a render sweep for every role.
"""

import json
import re
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.urls import reverse

from core.icons import _EMOJI_RE, ICON_REGISTRY, has_emoji, icon_markup
from core.models import Institution
from core.notifications import DjangoEmailProvider, queue_message
from core.notifications_html import render_generic_email_html

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES_DIR = ROOT / "templates"
STATIC_DIR = ROOT / "static"
User = get_user_model()

ROLES = (
    "admin",
    "registrar",
    "bursar",
    "lecturer",
    "student",
    "parent",
)


def _read(relative):
    return (ROOT / relative).read_text(encoding="utf-8")


def _head(html):
    return html[: html.lower().find("</head>")]


def _inline_scripts(head):
    scripts = []
    for match in re.finditer(r"<script\b[^>]*>.*?</script>", head, re.I | re.S):
        opening = match.group(0).split(">", 1)[0]
        if not re.search(r"\bsrc\s*=", opening, re.I):
            scripts.append(match.group(0))
    return scripts


class IconRegistryTests(TestCase):
    def test_every_key_maps_to_a_local_lucide_file_and_a_label(self):
        for key, (stem, label) in ICON_REGISTRY.items():
            with self.subTest(key=key):
                self.assertTrue(stem)
                self.assertTrue(label)
                self.assertTrue(
                    (STATIC_DIR / "icons" / "lucide" / f"{stem}.svg").is_file(),
                    f"missing local icon file for {key}: {stem}.svg",
                )

    def test_the_lucide_licence_ships_with_the_icons(self):
        licence = STATIC_DIR / "icons" / "lucide" / "LICENSE"
        self.assertTrue(licence.is_file())
        self.assertIn("ISC", licence.read_text(encoding="utf-8"))

    def test_unknown_keys_fall_back_without_breaking_the_page(self):
        markup = icon_markup("not-a-real-concept")
        self.assertIn("icon-fallback", markup)
        self.assertIn('aria-hidden="true"', markup)
        self.assertIn('data-icon="info"', markup)

    def test_decorative_icons_are_hidden_and_standalone_icons_are_labelled(self):
        decorative = icon_markup("fees")
        standalone = icon_markup("fees", decorative=False)
        self.assertIn('aria-hidden="true"', decorative)
        self.assertNotIn("aria-label", decorative)
        self.assertIn('role="img"', standalone)
        self.assertIn('aria-label="Fees"', standalone)
        self.assertNotIn("aria-hidden", standalone)

    def test_icons_are_inline_lucide_svgs_with_the_shared_stroke(self):
        for key in ICON_REGISTRY:
            with self.subTest(key=key):
                markup = icon_markup(key)
                self.assertIn("<svg", markup)
                self.assertIn('focusable="false"', markup)
                self.assertIn('stroke="currentColor"', markup)
                self.assertIn('stroke-width="1.75"', markup)
                self.assertIn('stroke-linecap="round"', markup)
                self.assertIn('stroke-linejoin="round"', markup)
                self.assertFalse(has_emoji(markup))

    def test_sizes_follow_the_shared_scale(self):
        self.assertIn('data-size="16"', icon_markup("fees", size=16))
        self.assertIn('data-size="24"', icon_markup("fees", size=24))

    def test_no_template_types_an_emoji_literal(self):
        offenders = []
        for path in TEMPLATES_DIR.rglob("*.html"):
            for match in _EMOJI_RE.finditer(path.read_text(encoding="utf-8")):
                offenders.append((path.relative_to(ROOT), match.group(0)))
        self.assertEqual(offenders, [])

    def test_every_literal_icon_key_in_a_template_is_registered(self):
        keys = set()
        for path in TEMPLATES_DIR.rglob("*.html"):
            text = path.read_text(encoding="utf-8")
            keys.update(re.findall(r"\{%\s*icon\s+\"([^\"]+)\"", text))
        self.assertTrue(keys)
        self.assertEqual(keys - set(ICON_REGISTRY), set())

    def test_the_icon_style_and_formal_mode_switches_are_gone(self):
        for relative in ("core/icons.py", "core/templatetags/icons.py"):
            source = _read(relative)
            for banned in ("EMOJI_STYLE", "LINE_STYLE", "formal", "icon_style"):
                with self.subTest(file=relative, token=banned):
                    self.assertNotIn(banned, source)


class ShellMarkupTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.inst = Institution.objects.create(
            name="Alpha School", slug="alpha", type="secondary"
        )

    def _login(self, role, name=None):
        user = User.objects.create_user(
            name or f"shell-{role}", password="pw123456", role=role,
            institution=self.inst,
        )
        self.client.force_login(user)
        return user

    def _help_page(self, query=""):
        return self.client.get(reverse("help_center") + query)

    def test_signed_in_page_has_the_full_accessible_shell(self):
        self._login("admin")
        response = self._help_page()
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('class="app-shell no-js', html)
        self.assertNotIn("nav-collapsed", html)
        self.assertIn("Skip to content", html)
        self.assertIn('href="#main-content"', html)
        self.assertIn('id="side" aria-label="Main navigation"', html)
        self.assertIn('<nav aria-label="Main navigation">', html)
        self.assertIn('id="menuToggle"', html)
        self.assertIn('aria-controls="side" aria-expanded="false"', html)
        self.assertIn('id="navCollapse"', html)
        self.assertIn('aria-expanded="true"', html)
        self.assertIn('data-nav-storage="edusphere.nav.collapsed.', html)
        self.assertIn('data-nav-groups-storage="edusphere.nav.groups.', html)
        self.assertIn('data-theme-storage="edusphere.app.theme"', html)
        self.assertIn("data-theme-toggle", html)

    def test_toggle_and_drawer_states_are_driven_by_external_javascript(self):
        navigation = _read("static/js/navigation.js")
        for needle in (
            'setAttribute("aria-expanded"',
            'setAttribute("aria-label"',
            'setAttribute("aria-current", "page")',
            'event.key === "Escape"',
            'event.key === "["',
            'event.key === "Tab"',
            "setDrawer(false)",
            "dx > 60",
            "localStorage.setItem",
            "data-nav-group-toggle",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, navigation)

    def test_shared_components_are_enhanced_by_an_external_file(self):
        components = _read("static/js/components.js")
        for needle in (
            "data-theme-toggle",
            "data-data-table",
            "data-table-search",
            "data-table-filter",
            "data-column-toggle",
            "showModal",
            'role="tab"',
            "data-toast-close",
            "prefers-color-scheme: dark",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, components)

    def test_charts_load_locally_and_only_on_chart_pages(self):
        charts = _read("static/js/charts.js")
        self.assertIn("window.Chart", charts)
        self.assertIn("data-chart-values", charts)
        self.assertIn("MutationObserver", charts)
        for template in (
            "templates/academics/role_dashboard.html",
            "templates/academics/staff_dashboard.html",
            "templates/academics/student_portal.html",
            "templates/platform_admin/dashboard.html",
        ):
            self.assertIn("vendor/chartjs/chart.umd.js", _read(template))
        self.assertNotIn("vendor/chartjs/chart.umd.js", _read("templates/base.html"))
        self.assertTrue(
            (STATIC_DIR / "vendor" / "chartjs" / "chart.umd.js").is_file())

    def test_state_is_loaded_before_paint_without_an_inline_script(self):
        prepaint = _read("static/js/prepaint.js")
        for needle in (
            'root.classList.remove("no-js")',
            'getAttribute("data-theme-storage")',
            'getAttribute("data-nav-storage")',
            'localStorage.getItem(navKey) === "1"',
            'classList.add("nav-collapsed")',
        ):
            self.assertIn(needle, prepaint)

        for url in (reverse("learn_index"), reverse("help_center")):
            if url == reverse("help_center"):
                self._login("admin")
            response = self.client.get(url)
            head = _head(response.content.decode())
            self.assertEqual(_inline_scripts(head), [])
            self.assertIn("js/prepaint.js", head)
            self.assertLess(head.index("js/prepaint.js"), head.index('rel="stylesheet"'))

    def test_no_javascript_keeps_the_navigation_visible(self):
        self._login("student")
        response = self._help_page()
        html = response.content.decode()
        self.assertIn("no-js", html)
        self.assertIn('id="side"', html)
        self.assertIn('class="mobile-tabs"', html)
        css = _read("static/css/navigation.css")
        self.assertIn("html.no-js .side", css)
        self.assertIn("html.no-js .menu", css)

    def test_responsive_breakpoints_and_reduced_motion_are_declared(self):
        css = _read("static/css/navigation.css") + _read("static/css/components.css")
        for needle in (
            "@media (min-width: 1025px)",
            "html.nav-collapsed",
            "attr(title)",
            "@media (max-width: 1024px)",
            ".side.open",
            "@media (max-width: 860px)",
            ".mobile-tab",
            ":focus-visible",
            "@media (prefers-reduced-motion: reduce)",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, css)

    def test_every_sidebar_link_uses_a_registry_icon_and_a_text_label(self):
        source = _read("templates/base.html")
        nav = re.search(
            r'<nav aria-label="Main navigation">(?P<body>.*?)</nav>', source, re.S
        )
        self.assertIsNotNone(nav)
        links = re.findall(r"<a\b[^>]*>.*?</a>", nav.group("body"), re.S)
        self.assertGreater(len(links), 30)
        for link in links:
            with self.subTest(link=link[:100]):
                self.assertIn('{% icon "', link)
                self.assertIn('class="nav-text"', link)
                self.assertIn('aria-label="', link)
                self.assertIn('title="', link)

    def test_every_role_renders_the_shell_at_each_breakpoint_contract(self):
        for role in ROLES:
            with self.subTest(role=role):
                self._login(role, f"viewport-{role}")
                response = self._help_page()
                self.assertEqual(response.status_code, 200)
                html = response.content.decode()
                self.assertIn('id="side"', html)
                self.assertIn('id="menuToggle"', html)
                self.assertIn('class="mobile-tabs"', html)
                self.assertEqual(len(re.findall(r'class="mobile-tab(?:\s|")', html)), 5)
                self.assertRegex(html, r'class="icon-glyph icon-[a-z0-9-]+')
                self.assertNotIn("icon-emoji", html)

    def test_student_phone_tabs_are_the_five_agreed_destinations(self):
        self._login("student")
        html = self._help_page().content.decode()
        tabs = re.search(r'<nav class="mobile-tabs".*?</nav>', html, re.S)
        self.assertIsNotNone(tabs)
        labels = re.findall(r'aria-label="([^"]+)" title="', tabs.group(0))
        self.assertEqual(labels, ["Home", "Timetable", "Results", "Fees", "More"])

    def test_public_header_stays_simple_and_uses_the_shared_registry(self):
        response = self.client.get(reverse("learn_index"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('data-theme-storage="edusphere.public.theme"', html)
        self.assertIn("js/prepaint.js", html)
        self.assertIn('data-nav-toggle aria-controls="siteNav"', html)
        self.assertIn('aria-expanded="false" aria-label="Open menu"', html)
        self.assertIn('class="icon-glyph icon-menu', html)


class DocumentAndEmailIconTests(TestCase):
    def test_pdf_helpers_strip_emoji(self):
        from academics.documents import _safe as academics_safe
        from admissions.documents import _safe as admissions_safe
        from finance.invoices import _safe as invoices_safe
        from finance.receipts import _safe as receipts_safe
        from operations.documents import _safe as operations_safe
        from studentportal.documents import _safe as portal_safe

        for helper in (
            academics_safe,
            admissions_safe,
            invoices_safe,
            receipts_safe,
            operations_safe,
            portal_safe,
        ):
            with self.subTest(helper=helper.__module__):
                self.assertEqual(helper("School fees 💰"), "School fees")
                self.assertEqual(helper(None), "")

    def test_shared_document_masthead_strips_emoji(self):
        from core.document_header import safe

        self.assertEqual(safe("Main campus 🏫"), "Main campus")

    def test_queued_and_sent_subjects_never_carry_emoji(self):
        message = queue_message(
            "email", "parent@example.test", "Body", subject="School fees 💰"
        )
        self.assertFalse(has_emoji(message.subject))
        self.assertEqual(message.subject, "School fees")

        mail.outbox = []
        result = DjangoEmailProvider().send(
            "email", "parent@example.test", "Receipt 🧾", "Body"
        )
        self.assertTrue(result["ok"])
        self.assertEqual(mail.outbox[0].subject, "Receipt")

    def test_generic_email_html_uses_an_optional_decorative_icon(self):
        html = render_generic_email_html("Fees are due", "Please pay.")
        self.assertIn("icon-glyph", html)
        self.assertIn('aria-hidden="true"', html)
        self.assertIn("Please pay.", html)

        plain = render_generic_email_html("Hello there", "No topic here.")
        self.assertNotIn("icon-glyph", plain)
        self.assertFalse(has_emoji(plain))


class ServiceWorkerTests(TestCase):
    def test_worker_is_generated_with_a_versioned_cache_and_fresh_shell(self):
        response = self.client.get(reverse("service_worker"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Service-Worker-Allowed"], "/")
        self.assertEqual(response["Cache-Control"], "no-cache")
        body = response.content.decode()
        self.assertRegex(
            body, r'const CACHE = "vanpere-shell-(?:v\d+-)?[0-9a-f]{12}";'
        )
        self.assertNotIn("__CACHE__", body)
        self.assertNotIn("__SHELL__", body)
        match = re.search(r"const SHELL = (\[.*?\]);", body)
        self.assertIsNotNone(match)
        shell = json.loads(match.group(1))
        for expected in (
            "css/tokens.css",
            "css/app.css",
            "css/public.css",
            "css/navigation.css",
            "css/components.css",
            "js/components.js",
            "js/prepaint.js",
            "js/navigation.js",
        ):
            self.assertTrue(any(expected in url for url in shell), expected)
        self.assertIn("/offline/", shell)
        self.assertIn("/errors/catalogue.js", shell)
        self.assertIn("keys.filter((key) => key !== CACHE)", body)

    def test_the_cache_name_changes_with_the_shell(self):
        from core.views import _shell_cache_name

        self.assertNotEqual(
            _shell_cache_name(["/static/a.js"]), _shell_cache_name(["/static/b.js"])
        )

    def test_the_worker_source_keeps_its_public_cache_guards(self):
        source = _read("static/js/sw.js")
        for needle in (
            "X-EduSphere-Offline-Public",
            "Set-Cookie",
            'caches.match("/offline/")',
            'request.method !== "GET"',
            "offline-snapshot.js",
        ):
            self.assertIn(needle, source)
