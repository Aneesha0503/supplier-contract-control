"""End-to-End Gated Document Intelligence Foundation Pipeline (Phase 1, Task 6).

Orchestrates:
  RECEIVED -> VALIDATING -> SCANNING (ClamAV fail-closed) -> STORED (MinIO/S3)
  -> PARSING -> (OCR_REQUIRED -> OCR_PROCESSING if needed) -> PARSED

Quarantined, infected, corrupt, or scanner-error files are strictly blocked from
reaching storage, parsing, or OCR. Zero LLM calls or business-record ingestion occur here.
"""
from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Optional
from uuid import UUID, uuid4

from app.modules.doc_intel.lifecycle import (
    DocumentLifecycleTracker,
    DocumentProcessingState,
    MalwareScanState,
)
from app.modules.doc_intel.malware import ClamAvMalwareScanner, MalwareScanResult
from app.modules.doc_intel.ocr import OcrAdapter, RapidOcrAdapter
from app.modules.doc_intel.parsers import dispatch_parser
from app.modules.doc_intel.schemas import ParsedDocumentResult
from app.modules.doc_intel.storage import DocumentStorageService, StoredObjectMetadata
from app.modules.doc_intel.validation import FileValidationResult, FileValidationService


@dataclass
class FoundationProcessOutcome:
    document_id: UUID
    organization_id: UUID
    final_state: DocumentProcessingState
    state_history: list[dict[str, str]]
    validation: FileValidationResult
    malware_scan: Optional[MalwareScanResult] = None
    stored_object: Optional[StoredObjectMetadata] = None
    parsed_result: Optional[ParsedDocumentResult] = None
    error_detail: Optional[str] = None


class DocumentIntelligenceFoundationService:
    def __init__(
        self,
        *,
        storage: DocumentStorageService,
        validator: Optional[FileValidationService] = None,
        scanner: Optional[ClamAvMalwareScanner] = None,
        ocr_adapter: Optional[OcrAdapter] = None,
    ) -> None:
        self.storage = storage
        self.validator = validator or FileValidationService()
        self.scanner = scanner or ClamAvMalwareScanner()
        self.ocr_adapter = ocr_adapter or RapidOcrAdapter()

    def process_document(
        self,
        *,
        organization_id: UUID,
        filename: str,
        content: bytes,
        version: str = "v1.0",
        declared_mime: Optional[str] = None,
        document_id: Optional[UUID] = None,
    ) -> FoundationProcessOutcome:
        doc_id = document_id or uuid4()
        fsm = DocumentLifecycleTracker()

        # 1. VALIDATING
        fsm.transition(DocumentProcessingState.VALIDATING, reason="Starting file validation")
        val = self.validator.validate(filename=filename, content=content, declared_mime=declared_mime)
        if not val.valid or not val.detected_mime:
            fsm.transition(DocumentProcessingState.QUARANTINED, reason="; ".join(val.errors))
            return FoundationProcessOutcome(
                document_id=doc_id,
                organization_id=organization_id,
                final_state=fsm.state,
                state_history=fsm.history,
                validation=val,
                error_detail="; ".join(val.errors),
            )

        # 2. SCANNING (ClamAV fail-closed gate)
        fsm.transition(DocumentProcessingState.SCANNING, reason="Submitting to ClamAV malware scanner")
        scan = self.scanner.scan_bytes(content)
        if not scan.is_clean or scan.state != MalwareScanState.CLEAN:
            fsm.transition(DocumentProcessingState.QUARANTINED, reason=scan.detail)
            return FoundationProcessOutcome(
                document_id=doc_id,
                organization_id=organization_id,
                final_state=fsm.state,
                state_history=fsm.history,
                validation=val,
                malware_scan=scan,
                error_detail=scan.detail,
            )

        # 3. STORED (Encrypted S3/MinIO object storage with SHA-256 verification)
        stored = self.storage.store_document(
            organization_id=organization_id,
            document_id=doc_id,
            version=version,
            original_filename=filename,
            mime_type=val.detected_mime,
            stream=io.BytesIO(content),
            max_size_bytes=self.validator.max_file_size_bytes,
        )
        fsm.transition(DocumentProcessingState.STORED, reason=f"Stored at {stored.storage_key}")

        # 4. PARSING (+ OCR_REQUIRED -> OCR_PROCESSING when applicable)
        fsm.transition(DocumentProcessingState.PARSING, reason=f"Parsing verified MIME {val.detected_mime}")
        try:
            base_meta = {
                "tenant_id": str(organization_id),
                "document_id": str(doc_id),
                "document_version": version,
                "storage_key": stored.storage_key,
                "sha256": stored.sha256,
                "original_filename": filename,
                "mime_type": val.detected_mime,
            }
            parsed = dispatch_parser(
                mime_type=val.detected_mime,
                content=content,
                base_meta=base_meta,
                ocr_adapter=self.ocr_adapter,
            )
            if parsed.ocr_pages_count > 0:
                fsm.transition(
                    DocumentProcessingState.OCR_REQUIRED,
                    reason=f"{parsed.ocr_pages_count} page(s) required OCR",
                )
                fsm.transition(
                    DocumentProcessingState.OCR_PROCESSING,
                    reason=f"Executed {self.ocr_adapter.engine_name}",
                )
            fsm.transition(DocumentProcessingState.PARSED, reason="Parsing and provenance capture completed")
        except Exception as exc:
            fsm.transition(DocumentProcessingState.PROCESSING_FAILED, reason=str(exc))
            return FoundationProcessOutcome(
                document_id=doc_id,
                organization_id=organization_id,
                final_state=fsm.state,
                state_history=fsm.history,
                validation=val,
                malware_scan=scan,
                stored_object=stored,
                error_detail=str(exc),
            )

        return FoundationProcessOutcome(
            document_id=doc_id,
            organization_id=organization_id,
            final_state=fsm.state,
            state_history=fsm.history,
            validation=val,
            malware_scan=scan,
            stored_object=stored,
            parsed_result=parsed,
        )
