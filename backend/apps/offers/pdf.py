"""Offer Letter HTML/PDF generator backed by WeasyPrint (live) with honest fallback."""

from __future__ import annotations

import html
from dataclasses import dataclass

from apps.core.pdf import render_html_with_pdf_fallback


@dataclass(frozen=True)
class RenderedOfferPDF:
    html_body: str
    pdf_bytes: bytes
    render_mode: str  # "live" when WeasyPrint renders cleanly, "mock" when host lacks GTK/Pango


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

    pdf_bytes, render_mode = render_html_with_pdf_fallback(rendered_html, lines)
    return RenderedOfferPDF(html_body=rendered_html, pdf_bytes=pdf_bytes, render_mode=render_mode)
