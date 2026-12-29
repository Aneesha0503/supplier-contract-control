"""Common Parser Result & Provenance Schemas (Phase 1, Task 6).

Preserves full traceability (tenant_id, document_id, document_version, storage_key, sha256,
original_filename, mime_type, parser_name/version, ocr_engine/version, extracted_at) and
exact structural locations (page, paragraph, table/row/col, sheet/cell, json_path).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal, Optional


TextOrigin = Literal["NATIVE_TEXT", "OCR_TEXT"]


@dataclass(frozen=True)
class DocumentProvenance:
    tenant_id: str
    document_id: str
    document_version: str
    storage_key: str
    sha256: str
    original_filename: str
    mime_type: str
    parser_name: str
    parser_version: str
    ocr_engine: Optional[str]
    ocr_version: Optional[str]
    extracted_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ParsedBlock:
    block_index: int
    text: str
    text_origin: TextOrigin = "NATIVE_TEXT"
    page_number: Optional[int] = None
    paragraph_index: Optional[int] = None
    section_heading: Optional[str] = None
    json_path: Optional[str] = None
    ocr_confidence: Optional[float] = None
    bbox: Optional[tuple[float, float, float, float]] = None


@dataclass(frozen=True)
class ParsedCell:
    row_index: int
    col_index: int
    text: str
    cell_ref: Optional[str] = None  # e.g. "B4" for XLSX
    header_name: Optional[str] = None


@dataclass(frozen=True)
class ParsedTable:
    table_index: int
    page_number: Optional[int] = None
    sheet_name: Optional[str] = None
    headers: list[str] = field(default_factory=list)
    cells: list[ParsedCell] = field(default_factory=list)


@dataclass(frozen=True)
class ParsedPage:
    page_number: int
    text_origin: TextOrigin
    ocr_applied: bool
    ocr_confidence: Optional[float] = None
    blocks: list[ParsedBlock] = field(default_factory=list)
    tables: list[ParsedTable] = field(default_factory=list)


@dataclass(frozen=True)
class ParsedEmailAttachmentMeta:
    filename: str
    mime_type: str
    size_bytes: int
    sha256: str


@dataclass(frozen=True)
class ParsedDocumentResult:
    provenance: DocumentProvenance
    pages: list[ParsedPage] = field(default_factory=list)
    tables: list[ParsedTable] = field(default_factory=list)
    email_headers: dict[str, Any] = field(default_factory=dict)
    email_attachments: list[ParsedEmailAttachmentMeta] = field(default_factory=list)
    ocr_pages_count: int = 0
    native_pages_count: int = 0
    warnings: list[str] = field(default_factory=list)

    @property
    def full_text(self) -> str:
        parts: list[str] = []
        for p in self.pages:
            for b in p.blocks:
                if b.text:
                    parts.append(b.text)
        return "\n".join(parts)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
