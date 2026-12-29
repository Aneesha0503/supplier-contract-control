"""Structured Source Data Normalization Engine for SCC (Phase 1, Task 9)."""
from app.modules.normalization.base import BaseEntityNormalizer, ReferenceContext
from app.modules.normalization.errors import (
    IssueSeverity,
    NormalizationError,
    NormalizationErrorCode,
    NormalizationIssue,
)
from app.modules.normalization.provenance import (
    InMemoryIdempotencyLedger,
    compute_deterministic_canonical_id,
    compute_idempotency_key,
    compute_payload_sha256,
)
from app.modules.normalization.registry import (
    NormalizationRegistry,
    build_default_normalization_registry,
)
from app.modules.normalization.schemas import (
    CanonicalEntityType,
    CrossSourceReference,
    FieldProvenance,
    NormalizationOutcome,
    NormalizationProvenance,
    NormalizedRecordResult,
    SourceProviderCode,
    ValueState,
)

__all__ = [
    "BaseEntityNormalizer",
    "CanonicalEntityType",
    "CrossSourceReference",
    "FieldProvenance",
    "InMemoryIdempotencyLedger",
    "IssueSeverity",
    "NormalizationError",
    "NormalizationErrorCode",
    "NormalizationIssue",
    "NormalizationOutcome",
    "NormalizationProvenance",
    "NormalizationRegistry",
    "NormalizedRecordResult",
    "ReferenceContext",
    "SourceProviderCode",
    "ValueState",
    "build_default_normalization_registry",
    "compute_deterministic_canonical_id",
    "compute_idempotency_key",
    "compute_payload_sha256",
]
