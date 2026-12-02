"""Template tags for the single icon registry.

Load this library and ask for a concept, never for a file name::

    {% load icons %}
    <h1>{% icon "fees" %} Fees</h1>
    {% icon "success" standalone=True %}
    {% icon "search" size=16 %}

Every icon is an inline, locally stored Lucide SVG. The tag has no style or
formal-mode switches: the same calm line icon set is used everywhere.
"""

from django import template

from core.icons import ICON_REGISTRY, icon_for_request, icon_markup

register = template.Library()


@register.simple_tag
def icon(key, label=None, standalone=False, size=None, classes=""):
    """Render one registry icon."""
    return icon_markup(
        key, label=label, decorative=not standalone, classes=classes, size=size
    )


@register.simple_tag
def icon_for(request, default="dashboard"):
    """Return the registry key for the current page crumb."""
    return icon_for_request(request, default=default)


@register.filter
def icon_name(key):
    """The accessible name of a registry key, for tooltips and tests."""
    return ICON_REGISTRY.get(key, ICON_REGISTRY["info"])[1]
