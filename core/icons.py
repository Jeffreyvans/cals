"""One registry for every icon used in the interface.

Templates ask for a concept with ``{% icon "fees" %}`` and never for an emoji
or a file name. The registry below maps that concept to a local Lucide SVG.
Lucide is copied into ``static/icons/lucide`` (ISC licence, see
``docs/ASSETS.md``); nothing is fetched from a CDN at runtime.

The SVG is inlined into the page so it inherits ``currentColor`` and can be
sized by CSS. Decorative icons are hidden from assistive technology; a
standalone icon carries its own accessible label.

Email subjects and printable documents never use this module to add
decoration: :func:`strip_emoji` remains the guard they call instead.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from django.conf import settings
from django.utils.html import escape, format_html
from django.utils.safestring import mark_safe

# key: (Lucide file stem, accessible label)
ICON_REGISTRY = {
    # Navigation and workspaces
    "home": ("house", "Home"),
    "dashboard": ("layout-dashboard", "Dashboard"),
    "students": ("graduation-cap", "Students"),
    "staff": ("users-round", "Staff"),
    "parents": ("users", "Parents"),
    "courses": ("book-open", "Courses"),
    "timetable": ("calendar-days", "Timetable"),
    "attendance": ("check-check", "Attendance"),
    "results": ("file-text", "Results"),
    "report_card": ("scroll-text", "Report card"),
    "fees": ("banknote", "Fees"),
    "payments": ("credit-card", "Payments"),
    "receipts": ("receipt-text", "Receipts"),
    "invoices": ("file-stack", "Invoices"),
    "reports": ("chart-column", "Reports"),
    "notices": ("megaphone", "Notices"),
    "messages": ("message-square", "Messages"),
    "library": ("library", "Library"),
    "exams": ("flask-conical", "Exams"),
    "assignments": ("clipboard-list", "Assignments"),
    "online_class": ("monitor-play", "Online classes"),
    "residence": ("bed-double", "Residence"),
    "transport": ("bus", "Transport"),
    "health": ("heart-pulse", "Health"),
    "counselling": ("handshake", "Counselling"),
    # Account and platform
    "settings": ("settings", "Settings"),
    "users": ("key-round", "Users"),
    "institutions": ("school", "Institutions"),
    "applications": ("clipboard-list", "Applications"),
    "plans": ("tags", "Plans"),
    "subscriptions": ("repeat", "Subscriptions"),
    "email_health": ("mail-check", "Email health"),
    "audit": ("file-search", "Audit"),
    "errors": ("triangle-alert", "Errors"),
    "help": ("circle-help", "Help"),
    "notifications": ("bell", "Notifications"),
    "consent": ("lock-keyhole", "Consent"),
    "documents": ("folder-open", "Documents"),
    "profile": ("user-round", "Profile"),
    "sign_out": ("log-out", "Sign out"),
    # States and feedback
    "success": ("circle-check", "Success"),
    "warning": ("triangle-alert", "Warning"),
    "error": ("circle-x", "Error"),
    "info": ("info", "Information"),
    "search": ("search", "Search"),
    "inbox": ("inbox", "Inbox"),
    "grants": ("key-round", "Consent grants"),
    "security": ("shield-check", "Security"),
    "ai": ("sparkles", "AI assistance"),
    "department": ("building-2", "Department"),
    "services": ("layout-grid", "School services"),
    "data": ("database", "Data"),
    "approvals": ("check-check", "Approvals"),
    "setup": ("wrench", "Set up"),
    "system": ("activity", "System status"),
    "finance": ("landmark", "Finance"),
    "admissions": ("backpack", "Admissions"),
    "alumni": ("graduation-cap", "Alumni"),
    "certificates": ("scroll-text", "Certificates"),
    "id_cards": ("contact-round", "ID cards"),
    "graduation": ("graduation-cap", "Graduation"),
    "lifecycle": ("refresh-cw", "Student lifecycle"),
    "entry_requirements": ("file-text", "Entry requirements"),
    "bulk_import": ("upload", "Bulk import"),
    "numbering": ("hash", "Numbering"),
    "workflows": ("workflow", "Workflows"),
    "api_keys": ("key-round", "API keys"),
    "goals": ("target", "Goals"),
    "requests": ("message-square", "Requests"),
    "employment": ("briefcase-business", "Employment"),
    "meals": ("utensils", "Meals"),
    "bank": ("landmark", "Bank referral"),
    "more": ("ellipsis", "More"),
    "menu": ("menu", "Menu"),
    # Interface and component affordances
    "sun": ("sun", "Light theme"),
    "moon": ("moon", "Dark theme"),
    "globe": ("globe", "Language"),
    "external_link": ("external-link", "Open in a new tab"),
    "arrow_right": ("arrow-right", "Next"),
    "chevron_down": ("chevron-down", "Show"),
    "chevron_right": ("chevron-right", "Open"),
    "close": ("x", "Close"),
    "plus": ("plus", "Add"),
    "edit": ("pencil", "Edit"),
    "delete": ("trash-2", "Delete"),
    "filter": ("filter", "Filter"),
    "download": ("download", "Download"),
    "upload": ("upload", "Upload"),
    "print": ("printer", "Print"),
    "phone": ("phone", "Phone"),
    "mail": ("mail", "Email"),
    "location": ("map-pin", "Location"),
    "clock": ("clock", "Clock"),
    "check": ("check", "Done"),
    "alert": ("circle-alert", "Alert"),
    "trend_up": ("trending-up", "Increasing"),
    "trend_down": ("trending-down", "Decreasing"),
    "table": ("table-2", "Table view"),
    "chart": ("chart-column", "Chart view"),
    "panel_close": ("panel-left-close", "Collapse navigation"),
    "panel_open": ("panel-left-open", "Expand navigation"),
    "user_check": ("user-check", "Account verified"),
}

_FALLBACK_KEY = "info"
_ICON_DIR = Path("static") / "icons" / "lucide"

# Emoji are supplementary-plane or dingbat code points. Variation selectors and
# ZWJ are removed too, so a family emoji leaves no invisible fragments behind.
_EMOJI_RE = re.compile(
    "["
    "\U0001f000-\U0001faff"
    "\u2600-\u27bf"
    "\u2b00-\u2bff"
    "\ufe00-\ufe0f"
    "\u200d"
    "]"
)

_SVG_RE = re.compile(r"<svg\b[^>]*>(.*?)</svg>", re.DOTALL | re.IGNORECASE)


def has_emoji(value):
    """True when `value` contains an emoji or emoji modifier."""
    return bool(_EMOJI_RE.search("" if value is None else str(value)))


def strip_emoji(value):
    """Remove emoji from text used in PDFs and email subject lines."""
    if value is None:
        return ""
    text = _EMOJI_RE.sub("", str(value))
    text = re.sub(r"\s+", " ", text).strip()
    return text


@lru_cache(maxsize=256)
def _icon_inner(stem):
    """Return the inner markup of a local Lucide SVG, or ``None``."""
    # Never build a path from caller input unless it is a registry stem.
    allowed = {spec[0] for spec in ICON_REGISTRY.values()}
    if stem not in allowed:
        stem = ICON_REGISTRY[_FALLBACK_KEY][0]
    path = Path(settings.BASE_DIR) / _ICON_DIR / f"{stem}.svg"
    try:
        source = path.read_text(encoding="utf-8")
    except OSError:
        return None
    match = _SVG_RE.search(source)
    if not match:
        return None
    body = match.group(1).strip()
    # Remove source comments and normalise whitespace without losing paths.
    body = re.sub(r"<!--.*?-->", "", body, flags=re.DOTALL)
    body = re.sub(r">\s+<", "><", body)
    return body


def icon_spec(key):
    """Return ``(file_stem, label)`` for a registry key."""
    return ICON_REGISTRY.get(str(key or "").strip(), ICON_REGISTRY[_FALLBACK_KEY])


def icon_markup(key, label=None, decorative=True, classes="", size=None):
    """Render one inline Lucide SVG.

    ``decorative`` icons are hidden from screen readers because visible text
    sits beside them. A standalone icon (``decorative=False``) gets
    ``role="img"`` and an accessible label.
    """
    stem, fallback_label = icon_spec(key)
    known = key in ICON_REGISTRY
    inner = _icon_inner(stem) or _icon_inner(ICON_REGISTRY[_FALLBACK_KEY][0]) or ""
    extra = f" {classes.strip()}" if classes else ""
    size_attr = f' data-size="{escape(str(size))}"' if size else ""
    accessible = (
        f'role="img" aria-label="{escape(label or fallback_label)}"'
        if not decorative else 'aria-hidden="true"'
    )
    svg_hidden = ' aria-hidden="true"' if decorative else ""
    return format_html(
        '<span class="icon-glyph icon-{}{}{}"{} {}>'
        '<svg class="icon-svg" viewBox="0 0 24 24" width="20" height="20" '
        'fill="none" stroke="currentColor" stroke-width="1.75" '
        'stroke-linecap="round" stroke-linejoin="round" focusable="false" '
        'data-icon="{}"{}>{}</svg></span>',
        escape(stem), " icon-fallback" if not known else "", extra, mark_safe(size_attr),
        mark_safe(accessible), escape(stem), mark_safe(svg_hidden), mark_safe(inner),
    )


def icon_for_request(request, default="dashboard"):
    """The concept for the current URL, used by the page heading crumb."""
    match = getattr(request, "resolver_match", None)
    name = getattr(match, "url_name", "") or ""
    full = getattr(match, "view_name", "") or name
    key = PAGE_ICONS.get(full) or PAGE_ICONS.get(name)
    return key or default


# The page crumb gets an icon without every view having to pass one.
PAGE_ICONS = {
    "student_portal": "home",
    "student_more": "more",
    "my_timetable": "timetable",
    "my_report": "report_card",
    "my_registration": "applications",
    "my_attendance": "attendance",
    "my_assignments": "assignments",
    "student_requests": "requests",
    "student_goals": "goals",
    "dashboard": "dashboard",
    "role_dashboard": "dashboard",
    "platform_admin:dashboard": "dashboard",
    "notices": "notices",
    "notifications": "notifications",
    "student_search": "students",
    "institution_settings": "settings",
    "school_settings": "settings",
    "help_center": "help",
    "system_status": "system",
    "global_search": "search",
    "parent_portal": "parents",
    "lecturer_portal": "courses",
    "department_portal": "department",
    "module_directory": "services",
    "audit_trail": "audit",
    "user_list": "users",
}
