"""Student consent categories and versioned, plain-language wording."""

from datetime import date

VERSION = "2026-11-30"

CATEGORIES = {
    "publicity": (
        "We may use photographs or videos taken at institutional events in "
        "newsletters and on the institution's website. You can say no, and you "
        "can withdraw permission at any time."
    ),
    "sponsor": (
        "We may share your results with a named sponsor who pays for your "
        "studies, so they can confirm their support is helping. Your full "
        "academic record is not shared."
    ),
    "marketing": (
        "We may send you news about courses, events and opportunities. You "
        "can stop these messages at any time."
    ),
    "partners": (
        "We may share your name and contact details with a partner running a "
        "service you asked for, such as a bank or employer. We do not share "
        "health, counselling or disciplinary information."
    ),
}

CATEGORY_LABELS = {
    "publicity": "Photos and videos for publicity",
    "sponsor": "Sharing results with a sponsor",
    "marketing": "Marketing messages",
    "partners": "Sharing with partners",
}


def is_minor(student, today=None):
    """A student under 18 needs a parent or guardian to answer for them."""
    dob = getattr(student, "date_of_birth", None)
    if dob is None:
        return False
    today = today or date.today()
    age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
    return age < 18


def current_choices(student):
    """Latest non-withdrawn answer for each category."""
    from .models import ConsentChoice

    rows = {}
    for row in ConsentChoice.objects.filter(student=student).order_by("decided_at", "pk"):
        rows[row.category] = row
    return {key: value for key, value in rows.items() if not value.withdrawn_at}
