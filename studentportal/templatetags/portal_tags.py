from django import template

register = template.Library()


@register.filter
def count_range(value):
    """Return 1..value for evaluation rating scales."""
    try:
        return range(1, int(value) + 1)
    except (TypeError, ValueError):
        return range(1, 6)
