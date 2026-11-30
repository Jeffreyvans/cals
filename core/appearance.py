"""Appearance settings shared by signed-in and public templates.

The platform default lives in ``APP_ICON_STYLE``. An institution can override
it in its own ``settings`` JSON without a schema migration. Formal mode is a
per-request view of the same setting, also available as ``?formal=1`` when a
person wants an official, decoration-free screen.
"""

from core.icons import ICON_STYLES, default_style


def appearance(request):
    """Template values for the icon style and formal mode."""
    institution = getattr(request, "institution", None)
    values = getattr(institution, "settings", None) or {}
    if not isinstance(values, dict):
        values = {}
    style = str(values.get("icon_style") or default_style()).strip().lower()
    if style not in ICON_STYLES:
        style = default_style()
    formal = bool(values.get("formal_mode")) or str(
        request.GET.get("formal", "")
    ).strip().lower() in {"1", "true", "yes"}
    return {"ICON_STYLE": style, "FORMAL_MODE": formal}
