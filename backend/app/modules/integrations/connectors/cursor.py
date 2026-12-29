"""Cursor, Pagination & Source Retrieval Envelope Models (Phase 1, Task 12)."""
from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class IngestionCursor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cursor_token: Optional[str] = None
    watermark_utc: Optional[str] = None
    page_number: int = 1
    has_more: bool = False


class SourceRecordEnvelope(BaseModel):
    """Single structured source record retrieved by a connector."""

    model_config = ConfigDict(extra="forbid")

    source_system: str
    entity_type: str
    source_record_id: str
    source_record_version: str = "1.0"
    schema_version: str = "1.0"
    source_updated_at: Optional[str] = None
    payload: dict[str, Any]
    event_type: Literal["UPSERT", "DELETE", "SNAPSHOT"] = "UPSERT"


class SourceFileDescriptor(BaseModel):
    """Unstructured file reference retrieved from a source connector."""

    model_config = ConfigDict(extra="forbid")

    source_system: str
    source_file_id: str
    file_name: str
    mime_type: str
    file_format: str
    size_bytes: int = Field(ge=0)
    expected_sha256: Optional[str] = None
    source_version: str = "1.0"
    download_ref: str
    related_record_id: Optional[str] = None


class PageResult(BaseModel):
    """Single paginated response from a connector retrieval call."""

    model_config = ConfigDict(extra="forbid")

    records: list[SourceRecordEnvelope] = Field(default_factory=list)
    files: list[SourceFileDescriptor] = Field(default_factory=list)
    next_cursor: IngestionCursor = Field(default_factory=IngestionCursor)
    schema_version: str = "1.0"
    http_status: int = 200
    rate_limit_remaining: Optional[int] = None
