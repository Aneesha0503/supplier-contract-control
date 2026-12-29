"""Deterministic pure-Python OOXML (.docx) Word document exporter."""
from __future__ import annotations

import io
import zipfile
from pathlib import Path
from typing import Sequence
from xml.sax.saxutils import escape

from .checksums import sha256_bytes

FIXED_ZIP_DT = (2026, 1, 15, 9, 0, 0)


def _para(text: str, *, bold: bool = False, size_half_pt: int = 22) -> str:
    rpr = f"<w:rPr>{'<w:b/>' if bold else ''}<w:sz w:val=\"{size_half_pt}\"/></w:rPr>"
    return f"<w:p><w:r>{rpr}<w:t xml:space=\"preserve\">{escape(text)}</w:t></w:r></w:p>"


def _write_zip_entry(zf: zipfile.ZipFile, name: str, data: bytes) -> None:
    info = zipfile.ZipInfo(filename=name, date_time=FIXED_ZIP_DT)
    info.compress_type = zipfile.ZIP_DEFLATED
    zf.writestr(info, data)


def write_docx_file(
    path: Path,
    *,
    title: str,
    subtitle: str,
    metadata: Sequence[tuple[str, str]],
    sections: Sequence[tuple[str, Sequence[str]]],
) -> tuple[int, str]:
    """Write a valid OOXML .docx document deterministically."""
    path.parent.mkdir(parents=True, exist_ok=True)
    body_parts: list[str] = [
        _para(title, bold=True, size_half_pt=32),
        _para(subtitle, bold=False, size_half_pt=22),
        _para("", size_half_pt=18),
    ]
    for key, val in metadata:
        body_parts.append(_para(f"{key}: {val}", bold=False, size_half_pt=20))
    for heading, paragraphs in sections:
        body_parts.append(_para("", size_half_pt=16))
        body_parts.append(_para(heading, bold=True, size_half_pt=24))
        for p in paragraphs:
            body_parts.append(_para(p, bold=False, size_half_pt=20))

    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f'<w:body>{"".join(body_parts)}<w:sectPr/></w:body>'
        "</w:document>"
    ).encode("utf-8")

    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    ).encode("utf-8")

    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        "</Relationships>"
    ).encode("utf-8")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        _write_zip_entry(zf, "[Content_Types].xml", content_types)
        _write_zip_entry(zf, "_rels/.rels", root_rels)
        _write_zip_entry(zf, "word/document.xml", document_xml)

    raw = buf.getvalue()
    path.write_bytes(raw)
    return len(raw), sha256_bytes(raw)
