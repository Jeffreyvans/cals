"""One registry for every icon used in the interface.

The emoji live here and nowhere else. Templates ask for a concept with
``{% icon "fees" %}``; the tag chooses the emoji or the matching small line
icon from the institution's icon-style setting. Email subjects and printable
documents never use this module to add decoration: :func:`strip_emoji` is the
guard they call instead.

Only emoji encoded in Unicode 12 or earlier are used, because older Android
phones in the target market do not render newer ones. "Health" uses the older
hospital symbol rather than the Unicode 13 stethoscope for that reason.
"""

from __future__ import annotations

import re

from django.conf import settings
from django.utils.html import escape, format_html
from django.utils.safestring import mark_safe

EMOJI_STYLE = "emoji"
LINE_STYLE = "line"
ICON_STYLES = (EMOJI_STYLE, LINE_STYLE)

# A sparse set of simple 24x24 line paths. Many concepts share a shape: the
# concept registry below decides which shape belongs to which word.
_SVG_PATHS = {
    "home": '<path d="M3 10 12 3l9 7M5 9v11h14V9M9.5 20v-6h5v6"/>',
    "grid": '<rect x="3" y="3" width="7.5" height="7.5" rx="1.5"/><rect x="13.5" y="3" width="7.5" height="7.5" rx="1.5"/><rect x="3" y="13.5" width="7.5" height="7.5" rx="1.5"/><rect x="13.5" y="13.5" width="7.5" height="7.5" rx="1.5"/>',
    "users": '<circle cx="9" cy="8" r="3"/><path d="M3.5 20a5.5 5.5 0 0 1 11 0M16 5.5a3 3 0 0 1 0 6M17 14.5a5.5 5.5 0 0 1 4 5.5"/>',
    "book": '<path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v16H6.5A2.5 2.5 0 0 0 4 21.5Z"/><path d="M4 5.5v16M8 7h8M8 11h6"/>',
    "calendar": '<rect x="3.5" y="5" width="17" height="16" rx="2"/><path d="M3.5 10h17M8 3v4M16 3v4M8 14h2M14 14h2"/>',
    "check": '<circle cx="12" cy="12" r="8.5"/><path d="m8.5 12 2.3 2.3 4.7-5"/>',
    "cash": '<rect x="2.5" y="6" width="19" height="12" rx="2"/><circle cx="12" cy="12" r="2.5"/><path d="M6 9v6M18 9v6"/>',
    "card": '<rect x="2.5" y="5" width="19" height="14" rx="2"/><path d="M2.5 10h19M6 15h4"/>',
    "file": '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8Z"/><path d="M14 3v5h5M9 13h6M9 17h4"/>',
    "chart": '<path d="M3 20h18M6.5 20v-8M12 20V4M17.5 20v-5"/>',
    "megaphone": '<path d="M3 10.5v3A1.5 1.5 0 0 0 4.5 15H7l6 4V5L7 9H4.5A1.5 1.5 0 0 0 3 10.5Z"/><path d="M7 15v4M18 8a4 4 0 0 1 0 8"/>',
    "message": '<path d="M4 5h16v11H9l-5 4Z"/>',
    "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7v5l3 2"/>',
    "heart": '<path d="M12 20S3.5 15 3.5 9.3A4.8 4.8 0 0 1 12 6a4.8 4.8 0 0 1 8.5 3.3C20.5 15 12 20 12 20Z"/>',
    "handshake": '<path d="m3 12 4-4 3 1 2-1 2 1 3-1 4 4M8 11l3 3a2 2 0 0 0 3 0l3-3"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M12 2.5v2.2M12 19.3v2.2M4.9 4.9l1.6 1.6M17.5 17.5l1.6 1.6M2.5 12h2.2M19.3 12h2.2M4.9 19.1l1.6-1.6M17.5 6.5l1.6-1.6"/>',
    "key": '<circle cx="8" cy="15" r="4"/><path d="m11 12 9-9M17 6l2 2M14 9l2 2"/>',
    "building": '<path d="M4 21V5a1 1 0 0 1 1-1h9a1 1 0 0 1 1 1v16M15 9h4a1 1 0 0 1 1 1v11M2 21h20M8 8h3M8 12h3M8 16h3"/>',
    "clipboard": '<rect x="5" y="4" width="14" height="17" rx="2"/><path d="M9 4V3h6v1M9 10h6M9 14h6M9 18h4"/>',
    "tag": '<path d="M3 12V5a2 2 0 0 1 2-2h7l9 9-9 9Z"/><circle cx="8" cy="8" r="1.3"/>',
    "mail": '<rect x="2.5" y="5" width="19" height="14" rx="2"/><path d="m3.5 7 8.5 6 8.5-6"/>',
    "bell": '<path d="M18 15.5H6l1.5-2.2V9a4.5 4.5 0 0 1 9 0v4.3Z"/><path d="M10 18a2 2 0 0 0 4 0M12 3v1.5"/>',
    "lock": '<rect x="4.5" y="10" width="15" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3M12 14v3"/>',
    "shield": '<path d="M12 3 20 6v5.5c0 5-3.4 8.4-8 9.5-4.6-1.1-8-4.5-8-9.5V6Z"/><path d="m9 12 2 2 4-4"/>',
    "warning": '<path d="M12 3 22 20H2Z"/><path d="M12 9v5M12 17h.01"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5h.01"/>',
    "menu": '<path d="M4 7h16M4 12h16M4 17h16"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.2-3.2"/>',
    "logout": '<path d="M9 4H5a1.5 1.5 0 0 0-1.5 1.5v13A1.5 1.5 0 0 0 5 20h4M16 8l4 4-4 4M20 12H9"/>',
    "spark": '<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8Z"/>',
}

# key: (emoji, line shape, accessible label)
ICON_REGISTRY = {
    "home": ("🏠", "home", "Home"),
    "dashboard": ("📊", "grid", "Dashboard"),
    "students": ("🎓", "users", "Students"),
    "staff": ("👥", "users", "Staff"),
    "parents": ("👨‍👩‍👧", "users", "Parents"),
    "courses": ("📚", "book", "Courses"),
    "timetable": ("🗓️", "calendar", "Timetable"),
    "attendance": ("✅", "check", "Attendance"),
    "results": ("📝", "file", "Results"),
    "report_card": ("📄", "file", "Report card"),
    "fees": ("💰", "cash", "Fees"),
    "payments": ("💳", "card", "Payments"),
    "receipts": ("🧾", "file", "Receipts"),
    "invoices": ("📑", "file", "Invoices"),
    "reports": ("📈", "chart", "Reports"),
    "notices": ("📢", "megaphone", "Notices"),
    "messages": ("💬", "message", "Messages"),
    "library": ("📖", "book", "Library"),
    "exams": ("🧪", "spark", "Exams"),
    "assignments": ("📥", "clipboard", "Assignments"),
    "online_class": ("💻", "grid", "Online classes"),
    "residence": ("🛏️", "home", "Residence"),
    "transport": ("🚌", "grid", "Transport"),
    "health": ("🏥", "heart", "Health"),
    "counselling": ("🤝", "handshake", "Counselling"),
    "settings": ("⚙️", "settings", "Settings"),
    "users": ("🔑", "key", "Users"),
    "institutions": ("🏫", "building", "Institutions"),
    "applications": ("📋", "clipboard", "Applications"),
    "plans": ("🏷️", "tag", "Plans"),
    "subscriptions": ("🔄", "settings", "Subscriptions"),
    "email_health": ("📧", "mail", "Email health"),
    "audit": ("🔍", "search", "Audit"),
    "errors": ("⚠️", "warning", "Errors"),
    "help": ("❓", "info", "Help"),
    "notifications": ("🔔", "bell", "Notifications"),
    "consent": ("🔒", "lock", "Consent"),
    "documents": ("📁", "file", "Documents"),
    "profile": ("👤", "users", "Profile"),
    "sign_out": ("🚪", "logout", "Sign out"),
    "success": ("✅", "check", "Success"),
    "warning": ("⚠️", "warning", "Warning"),
    "error": ("❌", "warning", "Error"),
    "info": ("ℹ️", "info", "Information"),
    "search": ("🔎", "search", "Search"),
    "inbox": ("📥", "clipboard", "Inbox"),
    "grants": ("🔐", "lock", "Consent grants"),
    "security": ("🛡️", "shield", "Security"),
    "ai": ("✨", "spark", "AI assistance"),
    "department": ("🏢", "building", "Department"),
    "services": ("🧰", "grid", "School services"),
    "data": ("🗂️", "file", "Data"),
    "approvals": ("👍", "check", "Approvals"),
    "setup": ("🛠️", "settings", "Set up"),
    "system": ("📡", "info", "System status"),
    "finance": ("💵", "cash", "Finance"),
    "admissions": ("🎒", "clipboard", "Admissions"),
    "alumni": ("🎓", "users", "Alumni"),
    "certificates": ("📜", "file", "Certificates"),
    "id_cards": ("📇", "card", "ID cards"),
    "graduation": ("🎓", "users", "Graduation"),
    "lifecycle": ("🔁", "settings", "Student lifecycle"),
    "entry_requirements": ("📃", "file", "Entry requirements"),
    "bulk_import": ("📤", "file", "Bulk import"),
    "numbering": ("🔢", "info", "Numbering"),
    "workflows": ("🔀", "settings", "Workflows"),
    "api_keys": ("🔑", "key", "API keys"),
    "goals": ("🎯", "check", "Goals"),
    "requests": ("🙋", "message", "Requests"),
    "employment": ("💼", "clipboard", "Employment"),
    "meals": ("🍽️", "heart", "Meals"),
    "bank": ("🏦", "building", "Bank referral"),
    "more": ("🧩", "grid", "More"),
    "menu": ("☰", "menu", "Menu"),
}

_FALLBACK = ("•", "info", "Information")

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


def normalise_style(style):
    """Only the two supported icon styles are allowed."""
    return style if style in ICON_STYLES else EMOJI_STYLE


def default_style():
    """The platform default, overridable with ``APP_ICON_STYLE``."""
    value = getattr(settings, "APP_ICON_STYLE", EMOJI_STYLE)
    return normalise_style(str(value).strip().lower())


def icon_markup(key, style=EMOJI_STYLE, formal=False, label=None,
                decorative=True, classes=""):
    """Render one icon span.

    Decorative icons are hidden from screen readers; visible text stays beside
    them. A standalone icon (``decorative=False``) carries its own aria-label.
    Formal mode suppresses decoration completely.
    """
    if formal and decorative:
        return ""
    emoji, shape, fallback_label = ICON_REGISTRY.get(key, _FALLBACK)
    style = normalise_style(style)
    extra = f" {classes.strip()}" if classes else ""
    accessible = (
        f'role="img" aria-label="{escape(label or fallback_label)}"'
        if not decorative else 'aria-hidden="true"'
    )
    if style == LINE_STYLE:
        path = _SVG_PATHS.get(shape, _SVG_PATHS["info"])
        return mark_safe(format_html(
            '<span class="icon-glyph icon-line{}{}" {}><svg viewBox="0 0 24 24" '
            'focusable="false" aria-hidden="true" fill="none" stroke="currentColor" '
            'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{}</svg></span>',
            extra, " icon-fallback" if key not in ICON_REGISTRY else "",
            mark_safe(accessible), mark_safe(path),
        ))
    return format_html(
        '<span class="icon-glyph icon-emoji{}{}" {}>{}</span>',
        extra, " icon-fallback" if key not in ICON_REGISTRY else "",
        mark_safe(accessible), emoji,
    )


def icon_for_request(request, default="dashboard"):
    """The concept for the current URL, used by the page heading crumb."""
    match = getattr(request, "resolver_match", None)
    name = getattr(match, "url_name", "") or ""
    full = getattr(match, "view_name", "") or name
    key = PAGE_ICONS.get(full) or PAGE_ICONS.get(name)
    return key or default
