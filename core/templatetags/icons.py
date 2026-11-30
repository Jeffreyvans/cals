"""Template tags for the single icon registry.

Load this library and ask for a concept, never for an emoji::

    {% load icons %}
    <h1>{% icon "fees" %} Fees</h1>
    {% icon "success" standalone=True %}

The tag reads the icon style and formal-mode flags from the request context,
so a school can switch to line icons and official views can hide decoration
without changing a template.
"""

from django import template

from core.icons import (
    ICON_REGISTRY,
    default_style,
    icon_for_request,
    icon_markup,
    normalise_style,
)

register = template.Library()


@register.simple_tag(takes_context=True)
def icon(context, key, label=None, standalone=False):
    """Render one registry icon with the current style and formal-mode flags."""
    style = normalise_style(context.get("ICON_STYLE") or default_style())
    formal = bool(context.get("FORMAL_MODE", False))
    return icon_markup(
        key, style=style, formal=formal, label=label, decorative=not standalone
    )


@register.simple_tag
def icon_for(request, default="dashboard"):
    """Render the icon for the current page crumb."""
    return icon_for_request(request, default=default)


@register.simple_tag(takes_context=True)
def icon_style(context):
    """The effective icon style for this request."""
    return normalise_style(context.get("ICON_STYLE") or default_style())


@register.filter
def icon_name(key):
    """The accessible name of a registry key, for tooltips and tests."""
    return ICON_REGISTRY.get(key, ("", "", "Information"))[2]
