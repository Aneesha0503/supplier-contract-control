"""Deterministic, pure-Python PDF 1.4 document generator.

Produces valid, multi-page, text-searchable PDF 1.4 documents with exact xref byte offsets
and zero external dependencies. Byte-for-byte deterministic for identical input.
"""
from __future__ import annotations

import textwrap
from pathlib import Path
from typing import Sequence

from .checksums import sha256_bytes


def _pdf_escape(text: str) -> str:
    # Keep printable ASCII for Helvetica Type1 standard encoding
    safe = (
        text.replace("\u2014", "--")
        .replace("\u2013", "-")
        .replace("\u20ac", "EUR ")
        .replace("\u00a3", "GBP ")
        .replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
    )
    ascii_only = safe.encode("ascii", errors="replace").decode("ascii")
    return ascii_only.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def render_pdf_bytes(
    *,
    title: str,
    subtitle: str,
    metadata: Sequence[tuple[str, str]],
    sections: Sequence[tuple[str, Sequence[str]]],
    footer: str = "Synthetic Enterprise Data Factory — Fictional Test Document",
) -> bytes:
    """Build a valid multi-page PDF 1.4 byte stream."""
    # Flatten lines with (font_key, font_size, text)
    lines: list[tuple[str, int, str]] = [
        ("F2", 15, title),
        ("F1", 10, subtitle),
        ("F1", 9, "-" * 92),
    ]
    for k, v in metadata:
        for wrapped in textwrap.wrap(f"{k}: {v}", width=90) or [f"{k}: "]:
            lines.append(("F1", 9, wrapped))
    lines.append(("F1", 9, "-" * 92))

    for heading, body_lines in sections:
        lines.append(("F1", 6, ""))
        lines.append(("F2", 11, heading))
        for raw_line in body_lines:
            if not raw_line:
                lines.append(("F1", 9, ""))
                continue
            for wrapped in textwrap.wrap(raw_line, width=92) or [""]:
                lines.append(("F1", 9, wrapped))

    # Paginate (Letter 612 x 792 pt, margins 50 pt top/bottom)
    lines_per_page = 48
    pages_lines: list[list[tuple[str, int, str]]] = [
        lines[i : i + lines_per_page] for i in range(0, len(lines), lines_per_page)
    ] or [[("F2", 14, title)]]

    objects: list[bytes] = []
    # Object 1: Catalog, Object 2: Pages, Object 3: Helvetica, Object 4: Helvetica-Bold
    objects.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    page_obj_ids: list[int] = []
    page_objects: list[bytes] = []

    next_obj_id = 5
    total_pages = len(pages_lines)
    for page_idx, plines in enumerate(pages_lines, start=1):
        content_cmds: list[str] = ["BT"]
        y = 742
        for font_key, font_size, line_text in plines:
            content_cmds.append(f"/{font_key} {font_size} Tf")
            content_cmds.append(f"1 0 0 1 48 {y} Tm")
            content_cmds.append(f"({_pdf_escape(line_text)}) Tj")
            y -= max(font_size + 4, 13)
        # Footer
        content_cmds.append("/F1 8 Tf")
        content_cmds.append("1 0 0 1 48 30 Tm")
        content_cmds.append(f"({_pdf_escape(f'{footer}   |   Page {page_idx} of {total_pages}')}) Tj")
        content_cmds.append("ET\n")

        stream_bytes = "\n".join(content_cmds).encode("ascii")
        content_id = next_obj_id
        page_id = next_obj_id + 1
        next_obj_id += 2
        page_obj_ids.append(page_id)

        page_objects.append(
            f"{content_id} 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"endstream\nendobj\n"
        )
        page_objects.append(
            (
                f"{page_id} 0 obj\n"
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> "
                f"/Contents {content_id} 0 R >>\nendobj\n"
            ).encode("ascii")
        )

    kids_str = " ".join(f"{pid} 0 R" for pid in page_obj_ids)
    objects.append(f"2 0 obj\n<< /Type /Pages /Kids [{kids_str}] /Count {len(page_obj_ids)} >>\nendobj\n".encode("ascii"))
    objects.append(b"3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n")
    objects.append(b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>\nendobj\n")
    objects.extend(page_objects)

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: list[int] = [0]
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))

    out.extend(
        (
            f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(out)


def write_pdf_file(
    path: Path,
    *,
    title: str,
    subtitle: str,
    metadata: Sequence[tuple[str, str]],
    sections: Sequence[tuple[str, Sequence[str]]],
    footer: str = "Synthetic Enterprise Data Factory — Fictional Test Document",
) -> tuple[int, str, bytes]:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = render_pdf_bytes(
        title=title,
        subtitle=subtitle,
        metadata=metadata,
        sections=sections,
        footer=footer,
    )
    path.write_bytes(raw)
    return len(raw), sha256_bytes(raw), raw
