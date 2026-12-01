"""Offer Letter HTML/PDF generator backed by WeasyPrint (live) with honest fallback."""

from __future__ import annotations

import html
from dataclasses import dataclass


@dataclass(frozen=True)
class RenderedOfferPDF:
    html_body: str
    pdf_bytes: bytes
    render_mode: str  # "live" when WeasyPrint renders cleanly, "mock" when host lacks GTK/Pango


def _escape_pdf_text(text: str) -> str:
    safe = text.encode("latin-1", "replace").decode("latin-1")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _build_fallback_pdf_bytes(lines: list[str]) -> bytes:
    """Build a valid multi-line %PDF-1.4 document when native WeasyPrint GTK libs are absent."""
    ops = ["BT", "/F1 11 Tf", "48 760 Td", "15 TL"]
    for idx, raw_line in enumerate(lines[:44]):
        line = _escape_pdf_text(raw_line[:95])
        if idx == 0:
            ops.append(f"({line}) Tj")
        else:
            ops.append(f"T* ({line}) Tj")
    ops.append("ET")
    stream = "\n".join(ops).encode("latin-1")

    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        (
            b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n"
        ),
        (
            f"4 0 obj << /Length {len(stream)} >> stream\n".encode("latin-1")
            + stream
            + b"\nendstream\nendobj\n"
        ),
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]

    chunks: list[bytes] = [b"%PDF-1.4\n"]
    cursor = len(chunks[0])
    offsets: list[int] = []
    for obj in objects:
        offsets.append(cursor)
        chunks.append(obj)
        cursor += len(obj)
    xref_start = cursor
    chunks.append(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets:
        chunks.append(f"{off:010d} 00000 n \n".encode("latin-1"))
    chunks.append(
        (
            f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_start}\n%%EOF\n"
        ).encode("latin-1")
    )
    return b"".join(chunks)


def format_inr(amount: int) -> str:
    return f"INR {int(amount):,}"


def render_offer_letter_pdf(
    *,
    company_name: str,
    candidate_name: str,
    designation: str,
    work_location: str,
    joining_date_str: str,
    probation_months: int,
    validity_days: int,
    annual_ctc_inr: int,
    ctc_breakup: dict[str, int],
    terms_and_conditions: str,
    template_html: str = "",
) -> RenderedOfferPDF:
    """Render offer letter HTML and PDF bytes via WeasyPrint or honest fallback."""
    breakup_rows_html = "".join(
        f"<tr><td style='padding:6px;border:1px solid #e2e8f0;'>"
        f"{html.escape(k.replace('_', ' ').title())}</td>"
        f"<td style='padding:6px;border:1px solid #e2e8f0;text-align:right;'>"
        f"{html.escape(format_inr(v))}</td></tr>"
        for k, v in ctc_breakup.items()
    )
    intro_block = (
        template_html.replace("{{candidate_name}}", html.escape(candidate_name))
        .replace("{{company_name}}", html.escape(company_name))
        .replace("{{designation}}", html.escape(designation))
        .replace("{{joining_date}}", html.escape(joining_date_str))
        .replace("{{work_location}}", html.escape(work_location))
        .replace("{{annual_ctc_inr}}", html.escape(format_inr(annual_ctc_inr)))
        if template_html
        else (
            f"<p>Dear {html.escape(candidate_name)}, we are pleased to offer you the position of "
            f"<strong>{html.escape(designation)}</strong> at {html.escape(company_name)}.</p>"
        )
    )
    rendered_html = f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><title>Offer Letter — {html.escape(designation)}</title></head>
<body style="font-family:Arial,sans-serif;color:#0f172a;padding:24px;">
  <div style="border-bottom:2px solid #2563eb;padding-bottom:12px;margin-bottom:16px;">
    <h1 style="margin:0;color:#1e40af;">{html.escape(company_name)}</h1>
    <p style="margin:4px 0 0;color:#475569;">Formal Employment Offer Letter</p>
  </div>
  {intro_block}
  <p><strong>Designation:</strong> {html.escape(designation)}<br>
     <strong>Work Location:</strong> {html.escape(work_location)}<br>
     <strong>Joining Date:</strong> {html.escape(joining_date_str)}<br>
     <strong>Probation Period:</strong> {probation_months} months<br>
     <strong>Offer Validity:</strong> {validity_days} days<br>
     <strong>Annual CTC:</strong> {html.escape(format_inr(annual_ctc_inr))}</p>
  <h3 style="color:#1e40af;">Annual INR CTC Breakup</h3>
  <table style="border-collapse:collapse;width:100%;margin-bottom:16px;">
    <thead>
      <tr style="background:#eff6ff;">
        <th style="padding:6px;border:1px solid #bfdbfe;text-align:left;">Component</th>
        <th style="padding:6px;border:1px solid #bfdbfe;text-align:right;">Annual Amount</th>
      </tr>
    </thead>
    <tbody>
      {breakup_rows_html}
    </tbody>
  </table>
  <h3 style="color:#1e40af;">Terms &amp; Conditions</h3>
  <p style="white-space:pre-line;">{html.escape(terms_and_conditions)}</p>
</body>
</html>"""

    try:
        import weasyprint

        pdf_bytes = weasyprint.HTML(string=rendered_html).write_pdf()
        return RenderedOfferPDF(
            html_body=rendered_html,
            pdf_bytes=pdf_bytes,
            render_mode="live",
        )
    except (ImportError, OSError):
        lines = [
            f"{company_name} - Formal Offer Letter",
            f"Candidate: {candidate_name}",
            f"Designation: {designation}",
            f"Work Location: {work_location}",
            f"Joining Date: {joining_date_str} | Probation: {probation_months} months",
            f"Offer Validity: {validity_days} days",
            f"Total Annual CTC: {format_inr(annual_ctc_inr)}",
            "--- Annual CTC Breakup ---",
        ]
        for k, v in ctc_breakup.items():
            lines.append(f"  {k.replace('_', ' ').title()}: {format_inr(v)}")
        lines.append("--- Terms & Conditions ---")
        for chunk in (terms_and_conditions or "").splitlines():
            lines.append(chunk[:92])
        return RenderedOfferPDF(
            html_body=rendered_html,
            pdf_bytes=_build_fallback_pdf_bytes(lines),
            render_mode="mock",
        )
