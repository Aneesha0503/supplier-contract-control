"""Controlled Document Processing State Machine and Malware Scan States (Phase 1, Task 6).

Strictly separates document processing status from semantic extraction and business assurance status.
Rejects illegal transitions and guarantees QUARANTINED / PROCESSING_FAILED files can never enter
parsing or OCR.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum


class DocumentProcessingState(str, Enum):
    RECEIVED = "RECEIVED"
    VALIDATING = "VALIDATING"
    QUARANTINED = "QUARANTINED"
    SCANNING = "SCANNING"
    STORED = "STORED"
    PARSING = "PARSING"
    PARSED = "PARSED"
    OCR_REQUIRED = "OCR_REQUIRED"
    OCR_PROCESSING = "OCR_PROCESSING"
    PROCESSING_FAILED = "PROCESSING_FAILED"


class MalwareScanState(str, Enum):
    PENDING = "PENDING"
    SCANNING = "SCANNING"
    CLEAN = "CLEAN"
    INFECTED = "INFECTED"
    ERROR = "ERROR"
    QUARANTINED = "QUARANTINED"


VALID_DOC_TRANSITIONS: dict[DocumentProcessingState, frozenset[DocumentProcessingState]] = {
    DocumentProcessingState.RECEIVED: frozenset({
        DocumentProcessingState.VALIDATING,
        DocumentProcessingState.QUARANTINED,
        DocumentProcessingState.PROCESSING_FAILED,
    }),
    DocumentProcessingState.VALIDATING: frozenset({
        DocumentProcessingState.SCANNING,
        DocumentProcessingState.QUARANTINED,
        DocumentProcessingState.PROCESSING_FAILED,
    }),
    DocumentProcessingState.SCANNING: frozenset({
        DocumentProcessingState.STORED,
        DocumentProcessingState.QUARANTINED,
        DocumentProcessingState.PROCESSING_FAILED,
    }),
    DocumentProcessingState.STORED: frozenset({
        DocumentProcessingState.PARSING,
        DocumentProcessingState.OCR_REQUIRED,
        DocumentProcessingState.QUARANTINED,
    }),
    DocumentProcessingState.PARSING: frozenset({
        DocumentProcessingState.PARSED,
        DocumentProcessingState.OCR_REQUIRED,
        DocumentProcessingState.PROCESSING_FAILED,
    }),
    DocumentProcessingState.OCR_REQUIRED: frozenset({
        DocumentProcessingState.OCR_PROCESSING,
        DocumentProcessingState.PROCESSING_FAILED,
    }),
    DocumentProcessingState.OCR_PROCESSING: frozenset({
        DocumentProcessingState.PARSED,
        DocumentProcessingState.PROCESSING_FAILED,
    }),
    DocumentProcessingState.PARSED: frozenset(),
    # QUARANTINED is strictly terminal for automated processing (cannot enter PARSING or OCR)
    DocumentProcessingState.QUARANTINED: frozenset(),
    DocumentProcessingState.PROCESSING_FAILED: frozenset(),
}


class IllegalDocumentStateTransition(ValueError):
    """Raised when an invalid document processing state transition is attempted."""


@dataclass
class DocumentLifecycleTracker:
    state: DocumentProcessingState = DocumentProcessingState.RECEIVED
    history: list[dict[str, str]] = field(default_factory=list)

    def transition(self, target: DocumentProcessingState, *, reason: str = "") -> DocumentProcessingState:
        allowed = VALID_DOC_TRANSITIONS.get(self.state, frozenset())
        if target not in allowed:
            raise IllegalDocumentStateTransition(
                f"Illegal document processing transition: {self.state.value} -> {target.value}"
            )
        prev = self.state
        self.state = target
        self.history.append(
            {
                "from": prev.value,
                "to": target.value,
                "reason": reason,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        )
        return self.state
