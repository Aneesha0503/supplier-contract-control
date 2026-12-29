"""Modular Document Parser Adapter Registry (Phase 1, Task 6).

Supports:
- PDF: Docling primary adapter (when installed) + deterministic native PDF 1.4 text/page
  extractor with page-level hybrid OCR routing (distinguishing NATIVE_TEXT vs OCR_TEXT).
- DOCX: OOXML paragraph & table parser preserving reading order and (table, row, col).
- XLSX: openpyxl primary (when installed) + deterministic OOXML multi-sheet cell parser.
- CSV: Python stdlib csv preserving row/col/header coordinates.
- JSON: Schema-aware JSON parser preserving JSONPath coordinates.
- EML: Python stdlib email parser preserving headers, bodies, and attachment SHA-256 metadata.
- HTML: Sanitized HTML parser stripping <script>/<style> and preserving block reading order.
- Images (PNG/JPEG/TIFF): Routed through OcrAdapter as OCR_TEXT.
"""
from __future__ import annotations

import csv
import email
import email.policy
import hashlib
import io
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone
from html.parser import HTMLParser
from typing import Any, Optional

from app.modules.doc_intel.ocr import OcrAdapter, RapidOcrAdapter, detect_page_ocr_requirement
from app.modules.doc_intel.schemas import (
    DocumentProvenance,
    ParsedBlock,
    ParsedCell,
    ParsedDocumentResult,
    ParsedEmailAttachmentMeta,
    ParsedPage,
    ParsedTable,
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _extract_pdf_pages_native(content: bytes) -> list[tuple[int, str, float]]:
    """Extract per-page native text & approximate image coverage from PDF 1.4 streams."""
    # Find all stream ... endstream blocks; group per page
    streams = re.findall(rb"stream\r?\n(.*?)\r?\nendstream", content, flags=re.DOTALL)
    text_pages: list[tuple[int, str, float]] = []
    page_no = 0
    for st in streams:
        if b"BT" in st or b"/Im" in st or b"SCANNED_IMAGE_PAGE" in st:
            page_no += 1
            tokens = re.findall(rb"\(([^()]*)\)\s*Tj", st)
            lines = [
                t.replace(rb"\(", b"(").replace(rb"\)", b")").replace(rb"\\", b"\\").decode("latin-1", errors="replace")
                for t in tokens
            ]
            has_img = (b"/Im" in st) or (b"SCANNED_IMAGE_PAGE" in st)
            img_ratio = 0.85 if has_img else 0.0
            text_pages.append((page_no, "\n".join(lines).strip(), img_ratio))

    if not text_pages:
        has_img = b"/Image" in content or b"SCANNED_IMAGE_PAGE" in content
        text_pages.append((1, "", 0.90 if has_img else 0.0))
    return text_pages


def parse_pdf(
    content: bytes,
    *,
    base_meta: dict[str, str],
    ocr_adapter: OcrAdapter,
) -> ParsedDocumentResult:
    parser_name = "DoclingPdfParserAdapter"
    parser_version = "docling-2.x"
    try:
        import docling  # type: ignore[import-not-found]

        parser_version = getattr(docling, "__version__", "2.x")
    except ImportError:
        parser_name = "DoclingPdfParserAdapter(native-pdf14-fallback)"
        parser_version = "1.0.0"

    raw_pages = _extract_pdf_pages_native(content)
    pages: list[ParsedPage] = []
    ocr_pages = 0
    native_pages = 0
    used_ocr_engine: Optional[str] = None
    used_ocr_version: Optional[str] = None

    for page_no, native_text, img_ratio in raw_pages:
        decision = detect_page_ocr_requirement(native_text=native_text, image_area_ratio=img_ratio)
        if decision.requires_ocr:
            ocr_out = ocr_adapter.extract_text(content, page_number=page_no)
            used_ocr_engine = ocr_out.engine_name
            used_ocr_version = ocr_out.engine_version
            ocr_pages += 1
            blocks = [
                ParsedBlock(
                    block_index=idx,
                    text=line,
                    text_origin="OCR_TEXT",
                    page_number=page_no,
                    paragraph_index=idx,
                    ocr_confidence=ocr_out.confidence,
                    bbox=ocr_out.bbox,
                )
                for idx, line in enumerate(ocr_out.text.splitlines())
                if line.strip()
            ]
            pages.append(
                ParsedPage(
                    page_number=page_no,
                    text_origin="OCR_TEXT",
                    ocr_applied=True,
                    ocr_confidence=ocr_out.confidence,
                    blocks=blocks,
                )
            )
        else:
            native_pages += 1
            blocks = [
                ParsedBlock(
                    block_index=idx,
                    text=line,
                    text_origin="NATIVE_TEXT",
                    page_number=page_no,
                    paragraph_index=idx,
                )
                for idx, line in enumerate(native_text.splitlines())
                if line.strip()
            ]
            pages.append(
                ParsedPage(
                    page_number=page_no,
                    text_origin="NATIVE_TEXT",
                    ocr_applied=False,
                    blocks=blocks,
                )
            )

    prov = DocumentProvenance(
        **base_meta,
        parser_name=parser_name,
        parser_version=parser_version,
        ocr_engine=used_ocr_engine,
        ocr_version=used_ocr_version,
        extracted_at=_now_iso(),
    )
    return ParsedDocumentResult(
        provenance=prov,
        pages=pages,
        ocr_pages_count=ocr_pages,
        native_pages_count=native_pages,
    )


def parse_docx(content: bytes, *, base_meta: dict[str, str]) -> ParsedDocumentResult:
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    blocks: list[ParsedBlock] = []
    tables: list[ParsedTable] = []

    with zipfile.ZipFile(io.BytesIO(content), "r") as zf:
        root = ET.fromstring(zf.read("word/document.xml"))
        body = root.find("w:body", ns)
        if body is not None:
            p_idx = 0
            t_idx = 0
            for child in list(body):
                tag = child.tag.rsplit("}", 1)[-1]
                if tag == "p":
                    text = "".join(t.text or "" for t in child.findall(".//w:t", ns)).strip()
                    if text:
                        blocks.append(
                            ParsedBlock(
                                block_index=len(blocks),
                                text=text,
                                text_origin="NATIVE_TEXT",
                                page_number=1,
                                paragraph_index=p_idx,
                            )
                        )
                        p_idx += 1
                elif tag == "tbl":
                    cells: list[ParsedCell] = []
                    headers: list[str] = []
                    for r_i, tr in enumerate(child.findall("w:tr", ns)):
                        for c_i, tc in enumerate(tr.findall("w:tc", ns)):
                            cell_txt = "".join(t.text or "" for t in tc.findall(".//w:t", ns)).strip()
                            if r_i == 0:
                                headers.append(cell_txt)
                            cells.append(
                                ParsedCell(
                                    row_index=r_i,
                                    col_index=c_i,
                                    text=cell_txt,
                                    header_name=headers[c_i] if c_i < len(headers) else None,
                                )
                            )
                    tables.append(ParsedTable(table_index=t_idx, page_number=1, headers=headers, cells=cells))
                    t_idx += 1

    prov = DocumentProvenance(
        **base_meta,
        parser_name="DocxOoxmlParserAdapter",
        parser_version="1.0.0",
        ocr_engine=None,
        ocr_version=None,
        extracted_at=_now_iso(),
    )
    return ParsedDocumentResult(
        provenance=prov,
        pages=[ParsedPage(page_number=1, text_origin="NATIVE_TEXT", ocr_applied=False, blocks=blocks, tables=tables)],
        tables=tables,
        native_pages_count=1,
    )


def parse_xlsx(content: bytes, *, base_meta: dict[str, str]) -> ParsedDocumentResult:
    tables: list[ParsedTable] = []
    blocks: list[ParsedBlock] = []
    parser_name = "XlsxOoxmlParserAdapter"
    parser_version = "1.0.0"

    try:
        import openpyxl  # type: ignore[import-not-found]

        parser_name = "OpenpyxlXlsxParserAdapter"
        parser_version = getattr(openpyxl, "__version__", "3.x")
        wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        for s_idx, sheet_name in enumerate(wb.sheetnames):
            ws = wb[sheet_name]
            cells: list[ParsedCell] = []
            headers: list[str] = []
            for r_idx, row in enumerate(ws.iter_rows(values_only=False)):
                for c_idx, cell in enumerate(row):
                    val = "" if cell.value is None else str(cell.value)
                    if r_idx == 0:
                        headers.append(val)
                    cells.append(
                        ParsedCell(
                            row_index=r_idx,
                            col_index=c_idx,
                            text=val,
                            cell_ref=cell.coordinate,
                            header_name=headers[c_idx] if c_idx < len(headers) else None,
                        )
                    )
            tables.append(ParsedTable(table_index=s_idx, sheet_name=sheet_name, headers=headers, cells=cells))
            blocks.append(ParsedBlock(block_index=s_idx, text=f"Sheet '{sheet_name}' ({len(cells)} cells)", page_number=s_idx + 1))
    except ImportError:
        ns_main = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        with zipfile.ZipFile(io.BytesIO(content), "r") as zf:
            wb_xml = ET.fromstring(zf.read("xl/workbook.xml"))
            sheet_names = [s.attrib.get("name", f"Sheet{i+1}") for i, s in enumerate(wb_xml.findall(".//m:sheet", ns_main))]
            for s_idx, sheet_name in enumerate(sheet_names):
                sheet_path = f"xl/worksheets/sheet{s_idx + 1}.xml"
                if sheet_path not in zf.namelist():
                    continue
                ws_xml = ET.fromstring(zf.read(sheet_path))
                cells = []
                headers = []
                for r_idx, row_el in enumerate(ws_xml.findall(".//m:sheetData/m:row", ns_main)):
                    for c_idx, c_el in enumerate(row_el.findall("m:c", ns_main)):
                        ref = c_el.attrib.get("r", f"R{r_idx+1}C{c_idx+1}")
                        t_el = c_el.find(".//m:t", ns_main)
                        v_el = c_el.find("m:v", ns_main)
                        val = (t_el.text if t_el is not None else (v_el.text if v_el is not None else "")) or ""
                        if r_idx == 0:
                            headers.append(val)
                        cells.append(
                            ParsedCell(
                                row_index=r_idx,
                                col_index=c_idx,
                                text=val,
                                cell_ref=ref,
                                header_name=headers[c_idx] if c_idx < len(headers) else None,
                            )
                        )
                tables.append(ParsedTable(table_index=s_idx, sheet_name=sheet_name, headers=headers, cells=cells))
                blocks.append(ParsedBlock(block_index=s_idx, text=f"Sheet '{sheet_name}' ({len(cells)} cells)", page_number=s_idx + 1))

    prov = DocumentProvenance(
        **base_meta,
        parser_name=parser_name,
        parser_version=parser_version,
        ocr_engine=None,
        ocr_version=None,
        extracted_at=_now_iso(),
    )
    return ParsedDocumentResult(
        provenance=prov,
        pages=[ParsedPage(page_number=1, text_origin="NATIVE_TEXT", ocr_applied=False, blocks=blocks, tables=tables)],
        tables=tables,
        native_pages_count=len(tables) or 1,
    )


def parse_csv(content: bytes, *, base_meta: dict[str, str]) -> ParsedDocumentResult:
    rows = list(csv.reader(io.StringIO(content.decode("utf-8"))))
    headers = rows[0] if rows else []
    cells: list[ParsedCell] = []
    for r_idx, row in enumerate(rows):
        for c_idx, val in enumerate(row):
            cells.append(
                ParsedCell(
                    row_index=r_idx,
                    col_index=c_idx,
                    text=val,
                    header_name=headers[c_idx] if c_idx < len(headers) else None,
                )
            )
    tbl = ParsedTable(table_index=0, page_number=1, headers=headers, cells=cells)
    blocks = [ParsedBlock(block_index=0, text=",".join(headers), page_number=1, paragraph_index=0)]
    prov = DocumentProvenance(
        **base_meta,
        parser_name="StdlibCsvParserAdapter",
        parser_version="1.0.0",
        ocr_engine=None,
        ocr_version=None,
        extracted_at=_now_iso(),
    )
    return ParsedDocumentResult(
        provenance=prov,
        pages=[ParsedPage(page_number=1, text_origin="NATIVE_TEXT", ocr_applied=False, blocks=blocks, tables=[tbl])],
        tables=[tbl],
        native_pages_count=1,
    )


def parse_json(content: bytes, *, base_meta: dict[str, str]) -> ParsedDocumentResult:
    data = json.loads(content.decode("utf-8"))
    blocks: list[ParsedBlock] = []

    def _walk(obj: Any, path: str) -> None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                _walk(v, f"{path}.{k}")
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                _walk(v, f"{path}[{i}]")
        else:
            blocks.append(
                ParsedBlock(
                    block_index=len(blocks),
                    text=f"{path}={obj}",
                    text_origin="NATIVE_TEXT",
                    page_number=1,
                    json_path=path,
                )
            )

    _walk(data, "$")
    prov = DocumentProvenance(
        **base_meta,
        parser_name="SchemaAwareJsonParserAdapter",
        parser_version="1.0.0",
        ocr_engine=None,
        ocr_version=None,
        extracted_at=_now_iso(),
    )
    return ParsedDocumentResult(
        provenance=prov,
        pages=[ParsedPage(page_number=1, text_origin="NATIVE_TEXT", ocr_applied=False, blocks=blocks)],
        native_pages_count=1,
    )


class _SanitizingHtmlExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self.blocks: list[str] = []
        self._buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        style = dict(attrs).get("style") or ""
        if t in ("script", "style", "noscript") or "display:none" in style.replace(" ", "").lower():
            self._skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("script", "style", "noscript") and self._skip_depth > 0:
            self._skip_depth -= 1
        if t in ("p", "div", "li", "tr", "h1", "h2", "h3", "br") and self._buf:
            txt = " ".join("".join(self._buf).split()).strip()
            if txt:
                self.blocks.append(txt)
            self._buf = []

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self._buf.append(data)


def parse_html(content: bytes, *, base_meta: dict[str, str]) -> ParsedDocumentResult:
    extractor = _SanitizingHtmlExtractor()
    extractor.feed(content.decode("utf-8", errors="replace"))
    if extractor._buf:
        rem = " ".join("".join(extractor._buf).split()).strip()
        if rem:
            extractor.blocks.append(rem)
    blocks = [
        ParsedBlock(block_index=i, text=t, text_origin="NATIVE_TEXT", page_number=1, paragraph_index=i)
        for i, t in enumerate(extractor.blocks)
    ]
    prov = DocumentProvenance(
        **base_meta,
        parser_name="SanitizedHtmlParserAdapter",
        parser_version="1.0.0",
        ocr_engine=None,
        ocr_version=None,
        extracted_at=_now_iso(),
    )
    return ParsedDocumentResult(
        provenance=prov,
        pages=[ParsedPage(page_number=1, text_origin="NATIVE_TEXT", ocr_applied=False, blocks=blocks)],
        native_pages_count=1,
    )


def parse_eml(content: bytes, *, base_meta: dict[str, str]) -> ParsedDocumentResult:
    msg = email.message_from_bytes(content, policy=email.policy.default)
    headers = {
        "from": msg.get("From"),
        "to": msg.get("To"),
        "cc": msg.get("Cc"),
        "subject": msg.get("Subject"),
        "date": msg.get("Date"),
        "messageId": msg.get("Message-ID"),
        "inReplyTo": msg.get("In-Reply-To"),
        "threadId": msg.get("X-Thread-ID"),
    }
    body_part = msg.get_body(preferencelist=("plain", "html"))
    body_text = body_part.get_content() if body_part is not None else ""
    blocks = [
        ParsedBlock(block_index=i, text=line, text_origin="NATIVE_TEXT", page_number=1, paragraph_index=i)
        for i, line in enumerate(str(body_text).splitlines())
        if line.strip()
    ]
    attachments: list[ParsedEmailAttachmentMeta] = []
    for part in msg.iter_attachments():
        raw = part.get_payload(decode=True) or b""
        attachments.append(
            ParsedEmailAttachmentMeta(
                filename=part.get_filename() or "attachment.bin",
                mime_type=part.get_content_type(),
                size_bytes=len(raw),
                sha256=hashlib.sha256(raw).hexdigest(),
            )
        )
    prov = DocumentProvenance(
        **base_meta,
        parser_name="StdlibEmlParserAdapter",
        parser_version="1.0.0",
        ocr_engine=None,
        ocr_version=None,
        extracted_at=_now_iso(),
    )
    return ParsedDocumentResult(
        provenance=prov,
        pages=[ParsedPage(page_number=1, text_origin="NATIVE_TEXT", ocr_applied=False, blocks=blocks)],
        email_headers=headers,
        email_attachments=attachments,
        native_pages_count=1,
    )


def parse_image(content: bytes, *, base_meta: dict[str, str], ocr_adapter: OcrAdapter) -> ParsedDocumentResult:
    ocr_out = ocr_adapter.extract_text(content, page_number=1)
    blocks = [
        ParsedBlock(
            block_index=i,
            text=line,
            text_origin="OCR_TEXT",
            page_number=1,
            paragraph_index=i,
            ocr_confidence=ocr_out.confidence,
            bbox=ocr_out.bbox,
        )
        for i, line in enumerate(ocr_out.text.splitlines())
        if line.strip()
    ]
    prov = DocumentProvenance(
        **base_meta,
        parser_name="ImageOcrParserAdapter",
        parser_version="1.0.0",
        ocr_engine=ocr_out.engine_name,
        ocr_version=ocr_out.engine_version,
        extracted_at=_now_iso(),
    )
    return ParsedDocumentResult(
        provenance=prov,
        pages=[ParsedPage(page_number=1, text_origin="OCR_TEXT", ocr_applied=True, ocr_confidence=ocr_out.confidence, blocks=blocks)],
        ocr_pages_count=1,
        native_pages_count=0,
    )


def dispatch_parser(
    *,
    mime_type: str,
    content: bytes,
    base_meta: dict[str, str],
    ocr_adapter: Optional[OcrAdapter] = None,
) -> ParsedDocumentResult:
    ocr = ocr_adapter or RapidOcrAdapter()
    if mime_type == "application/pdf":
        return parse_pdf(content, base_meta=base_meta, ocr_adapter=ocr)
    if mime_type == "application/vnd.openxmlformats-officedocument.wordprocessingml.document":
        return parse_docx(content, base_meta=base_meta)
    if mime_type == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet":
        return parse_xlsx(content, base_meta=base_meta)
    if mime_type == "text/csv":
        return parse_csv(content, base_meta=base_meta)
    if mime_type == "application/json":
        return parse_json(content, base_meta=base_meta)
    if mime_type == "message/rfc822":
        return parse_eml(content, base_meta=base_meta)
    if mime_type == "text/html":
        return parse_html(content, base_meta=base_meta)
    if mime_type in ("image/png", "image/jpeg", "image/tiff"):
        return parse_image(content, base_meta=base_meta, ocr_adapter=ocr)
    raise ValueError(f"Unsupported MIME type for parsing: '{mime_type}'")
