"""Verified PDF letters for online document requests."""

from html import escape
from io import BytesIO

import qrcode
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from core.branding import primary_colour
from core.document_header import build_header, platform_attribution
from core.icons import strip_emoji


def _safe(value):
    return escape(strip_emoji(value))


def _qr(url):
    code = qrcode.QRCode(box_size=4, border=1)
    code.add_data(url)
    code.make(fit=True)
    buffer = BytesIO()
    code.make_image(fill_color="black", back_color="white").save(buffer, format="PNG")
    return Image(BytesIO(buffer.getvalue()), width=2.5 * cm, height=2.5 * cm)


def build_request_pdf(request_obj, verify_url):
    """Return branded PDF bytes with an unguessable verification QR."""
    student = request_obj.student
    institution = student.institution
    primary = primary_colour(institution)
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "PortalDocTitle", parent=styles["Title"], fontSize=17, leading=20,
        textColor=colors.HexColor(primary))
    body = ParagraphStyle(
        "PortalDocBody", parent=styles["BodyText"], fontSize=10, leading=14)
    small = ParagraphStyle(
        "PortalDocSmall", parent=styles["BodyText"], fontSize=8, leading=10,
        textColor=colors.HexColor("#64748b"))
    title = request_obj.get_kind_display()
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4, leftMargin=1.6 * cm, rightMargin=1.6 * cm,
        topMargin=1.3 * cm, bottomMargin=1.6 * cm,
        title=f"{title} - {student.name}", author=institution.name)
    header = build_header(
        institution, title, subtitle=f"Issued {timezone.localdate():%d %B %Y}",
        title_style=title_style, small_style=small, logo_size=1.7 * cm,
        widths=(2.2 * cm, 10.8 * cm, 5 * cm), primary=primary)
    intro = (
        f"This is to confirm that <b>{_safe(student.name)}</b>, "
        f"student number {_safe(student.student_no)}, requested an official "
        f"{_safe(title.lower())} on {request_obj.created_at:%d %B %Y}."
    )
    if request_obj.kind == "clearance":
        intro += " The institution records no outstanding clearance holds at issue time."
    story = [
        header, Spacer(1, 0.4 * cm), Paragraph(intro, body), Spacer(1, 0.3 * cm),
    ]
    table = Table([
        ["Student", _safe(student.name)],
        ["Programme", _safe(student.programme.name if student.programme_id else "")],
        ["Document", _safe(title)],
        ["Reference", _safe(request_obj.public_id)],
        ["Issued", f"{timezone.localdate():%d %B %Y}"],
    ], colWidths=[4 * cm, 13 * cm])
    table.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#e2e8f0")),
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f5f8f7")),
        ("PADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(table)
    verify = Table([[_qr(verify_url), Paragraph(
        "<b>Check this document</b><br/>Scan the code or visit "
        f"{_safe(verify_url)}", small)]], colWidths=[3 * cm, 14 * cm])
    verify.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor(primary)),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.extend([Spacer(1, 0.7 * cm), verify])
    attribution = platform_attribution(institution)
    if attribution:
        story.extend([Spacer(1, 0.25 * cm), Paragraph(_safe(attribution), small)])
    doc.build(story)
    return buffer.getvalue()
