"""Shared PDF generation helper backed by WeasyPrint with honest %PDF-1.4 fallback."""

from __future__ import annotations


def _escape_pdf_text(text: str) -> str:
    safe = text.encode("latin-1", "replace").decode("latin-1")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build_simple_pdf_bytes(lines: list[str]) -> bytes:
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


def render_html_with_pdf_fallback(html_body: str, fallback_lines: list[str]) -> tuple[bytes, str]:
    """Render PDF via WeasyPrint if GTK/Pango runtime is present, else use fallback writer."""
    try:
        import weasyprint

        pdf_bytes = weasyprint.HTML(string=html_body).write_pdf()
        return pdf_bytes, "live"
    except (ImportError, OSError):
        return build_simple_pdf_bytes(fallback_lines), "mock"
