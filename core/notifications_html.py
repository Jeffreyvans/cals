"""Rendered HTML fallback for emails that did not supply their own template."""
import re

from django.template.loader import render_to_string
from django.utils.html import linebreaks

from config.brand import PRODUCT_NAME
from core.icons import ICON_REGISTRY

# Subject words mapped to a key in the icon registry. Only registered keys are
# ever passed to the template, so a stray word cannot turn into arbitrary HTML.
_SUBJECT_ICON_HINTS = (
    (("receipt", "receipts"), "receipts"),
    (("invoice", "invoices"), "invoices"),
    (("fee", "fees", "payment", "payments", "paid"), "fees"),
    (("notice", "notices", "announcement", "circular"), "notices"),
    (("result", "results", "exam", "grade", "report card"), "results"),
    (("application", "applications", "admission"), "applications"),
    (("attendance",), "attendance"),
    (("library",), "library"),
    (("health", "medical"), "health"),
    (("message", "messages"), "messages"),
)


def _icon_key_for_subject(subject):
    """Return a decorative registry key when the subject names a known topic."""
    text = (subject or "").lower()
    for words, key in _SUBJECT_ICON_HINTS:
        if any(re.search(r"(?<!\w)" + re.escape(word) + r"(?!\w)", text)
               for word in words):
            return key if key in ICON_REGISTRY else None
    return None


def render_generic_email_html(subject, body, institution=None):
    """Return a themed HTML version of a plain-text email.

    Messages queued without a bespoke template still get the brown platform
    shell and an HTML part, so every email has both text and HTML versions.
    """
    try:
        return render_to_string("emails/generic.html", {
            "subject": subject or f"{PRODUCT_NAME}",
            "body_html": linebreaks(body or ""),
            "institution": institution,
            "icon_key": _icon_key_for_subject(subject),
        })
    except Exception:  # pragma: no cover - a broken template must not stop a send
        return ""
