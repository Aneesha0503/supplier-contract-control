"""Cross-Source Evidence Correlation Engine for SCC (Phase 1, Task 10)."""
from app.modules.correlation.candidates import NormalizedRecordIndex
from app.modules.correlation.engine import CrossSourceCorrelationEngine
from app.modules.correlation.errors import CorrelationError, CorrelationErrorCode
from app.modules.correlation.provenance import (
    compute_correlation_id,
    compute_correlation_idempotency_key,
)
from app.modules.correlation.postgres_repository import PostgresCorrelationRepository
from app.modules.correlation.repository import (
    ALLOWED_CORRELATION_TRANSITIONS,
    CorrelationRepository,
    CorrelationReviewService,
    InMemoryCorrelationRepository,
    default_correlation_repository,
    default_correlation_review_service,
)
from app.modules.correlation.rules import generate_all_correlation_candidates
from app.modules.correlation.schemas import (
    ConflictingEvidenceItem,
    CorrelationAuditEvent,
    CorrelationBatchResult,
    CorrelationCandidate,
    CorrelationHistoryEntry,
    CorrelationProvenance,
    CorrelationRecord,
    CorrelationState,
    CorrelationValidationResult,
    EvidencePriorityTier,
    MatchingEvidenceItem,
    RelationshipType,
    ScoreBreakdown,
)
from app.modules.correlation.scoring import (
    DEFAULT_SCORING_CONFIG,
    CorrelationScoringConfig,
    score_correlation_candidate,
)
from app.modules.correlation.validators import validate_correlation_candidate

__all__ = [
    "ALLOWED_CORRELATION_TRANSITIONS",
    "ConflictingEvidenceItem",
    "CorrelationAuditEvent",
    "CorrelationBatchResult",
    "CorrelationCandidate",
    "CorrelationError",
    "CorrelationErrorCode",
    "CorrelationHistoryEntry",
    "CorrelationProvenance",
    "CorrelationRecord",
    "CorrelationRepository",
    "CorrelationReviewService",
    "CorrelationScoringConfig",
    "CorrelationState",
    "CorrelationValidationResult",
    "CrossSourceCorrelationEngine",
    "DEFAULT_SCORING_CONFIG",
    "EvidencePriorityTier",
    "InMemoryCorrelationRepository",
    "MatchingEvidenceItem",
    "NormalizedRecordIndex",
    "RelationshipType",
    "ScoreBreakdown",
    "compute_correlation_id",
    "compute_correlation_idempotency_key",
    "default_correlation_repository",
    "default_correlation_review_service",
    "generate_all_correlation_candidates",
    "score_correlation_candidate",
    "validate_correlation_candidate",
]
