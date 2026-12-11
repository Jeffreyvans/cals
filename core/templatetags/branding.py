"""Template helpers for an institution's logo and initials.

The sidebar, the public institution page, receipts, statements and emails all
show the same logo. A page asks for it with::

    {% load branding %}
    {% institution_logo institution 160 as logo_url %}
    {% if logo_url %}<img src="{{ logo_url }}" alt="">{% endif %}
    {% else %}{{ institution.initials }}{% endif %}

When there is no logo the templates fall back to the institution's initials,
so a school that has not uploaded one still gets a recognisable mark.
"""

from django import template

from config.brand import logo_asset
from config.brand import values as brand_values
from core.branding import primary_colour, readable_text
from core.document_header import header_context
from core.logo import (
    absolute_logo_url,
    institution_logo_png_url,
    institution_logo_url,
    logo_state,
)

register = template.Library()


# --- platform brand --------------------------------------------------------
# These tags read config.brand so no template needs the product name typed into
# it. They work without a request too, which matters for HTML emails rendered
# with render_to_string().


@register.simple_tag
def brand_value(name):
    """Any brand value by its key, for example ``{% brand_value 'copyright' %}``."""
    return brand_values().get(str(name).strip().lower(), "")


@register.simple_tag
def brand_name():
    """The product name (Vanpere by default)."""
    return brand_values()["product_name"]


@register.simple_tag
def brand_name_for(institution=None):
    """Product name, or the institution's own name for a white-label tenant."""
    if institution is not None and not getattr(institution, "show_platform_branding", True):
        return getattr(institution, "name", "") or brand_values()["product_name"]
    return brand_values()["product_name"]


@register.simple_tag
def brand_company():
    """The publisher name (Vanpere Digital Solutions by default)."""
    return brand_values()["company_name"]


@register.simple_tag
def brand_tagline():
    return brand_values()["tagline"]


@register.simple_tag
def brand_copyright():
    return brand_values()["copyright"]


@register.simple_tag
def brand_support_email():
    return brand_values()["support_email"]


@register.simple_tag
def brand_support_phone():
    return brand_values()["support_phone"]


@register.simple_tag
def brand_support_phone_display():
    return brand_values()["support_phone_display"]


@register.simple_tag
def brand_website():
    return brand_values()["website"]


def _asset_url(value, absolute=False):
    """A full URL for a bundled static asset or an uploaded media file."""
    if not value:
        return ""
    if value.startswith(("http://", "https://")):
        return value
    if value.startswith("/"):
        url = value
    else:
        from django.templatetags.static import static

        url = static(value)
    if absolute:
        site = (brand_values().get("website") or "").rstrip("/")
        if site and url.startswith("/"):
            return site + url
    return url


def _brand_logo_path(variant="wide"):
    v = (variant or "wide").strip().lower()
    data = brand_values()
    if v in ("wide", "public", "app", "logo", "logo_public", "logo_app"):
        # Uploaded public logo overrides the bundled wide mark.
        return data.get("logo_public") or logo_asset("wide")
    if v in ("wide-dark", "dark", "wide_dark"):
        return logo_asset("wide-dark")
    if v in ("mark", "icon"):
        # No upload slot for the mark; keep bundled mark as the stable source.
        return logo_asset("mark")
    if v in ("favicon", "favicon-png"):
        return data.get("favicon") or logo_asset("favicon")
    if v in ("favicon-ico",):
        return logo_asset("favicon-ico")
    if v in ("apple-touch", "apple_touch", "apple"):
        return logo_asset("apple-touch")
    if v in ("social", "og", "share"):
        return logo_asset("social")
    return logo_asset(v)


@register.simple_tag
def brand_logo(variant="wide"):
    """URL for a platform logo variant (wide, mark, favicon, ...)."""
    return _asset_url(_brand_logo_path(variant))


@register.simple_tag
def brand_logo_abs(variant="wide"):
    """Absolute URL for a platform logo variant (for emails/PDF/social)."""
    return _asset_url(_brand_logo_path(variant), absolute=True)


@register.simple_tag
def brand_favicon():
    """Back-compat: favicon path/value."""
    return _brand_logo_path("favicon")


@register.simple_tag
def brand_powered_by():
    return brand_values()["powered_by"]


@register.simple_tag
def brand_via():
    return brand_values()["via_brand"]


@register.simple_tag
def brand_via_for(institution=None):
    """The ``via Brand`` suffix, or '' for a white-label institution email."""
    if institution is not None and not getattr(institution, "show_platform_branding", True):
        return ""
    return brand_values()["via_brand"]


@register.simple_tag
def brand_favicon_url():
    return _asset_url(_brand_logo_path("favicon"))


@register.simple_tag
def brand_logo_url():
    return _asset_url(_brand_logo_path("wide"))


@register.simple_tag
def institution_logo(institution, size=160):
    """The URL of the institution's logo at ``size``, or an empty string."""
    return institution_logo_url(institution, size)


@register.simple_tag
def institution_logo_state(institution, size=160):
    """How to render the mark: present logo, configured-but-missing, or none.

    Templates use this instead of asking :func:`institution_logo` alone, so a
    path left behind after a storage change becomes a text wordmark rather than
    an empty image frame.
    """
    return logo_state(institution, size)


@register.simple_tag
def institution_logo_abs(institution, size=160):
    """The absolute logo URL, for HTML email and other off-site documents."""
    return absolute_logo_url(institution, size=size)


@register.simple_tag
def institution_logo_png(institution):
    """The URL of the PNG fallback logo, or an empty string."""
    return institution_logo_png_url(institution)


@register.simple_tag
def institution_initials(institution):
    """Up to two initials, used when there is no logo."""
    if institution is None:
        return "?"
    return institution.initials()


@register.simple_tag
def institution_brand_colour(institution):
    """The institution's primary colour, or the platform default."""
    return primary_colour(institution)


@register.simple_tag
def institution_brand_text(institution):
    """Text that stays readable on the institution's primary colour."""
    return readable_text(primary_colour(institution))


@register.inclusion_tag("core/_document_header.html")
def document_masthead(institution, layout=None, size=160):
    """The shared logo/name/address/VAT header for a printable screen."""
    return header_context(institution, layout=layout or None, size=size)
