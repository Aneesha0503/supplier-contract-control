"""Deterministic Evaluation Fingerprinting & ID Utilities (Phase 1, Task 11)."""
from __future__ import annotations

import hashlib
import uuid
from typing import Optional

from app.modules.assurance.evaluation.schemas import EvaluationScope
from app.modules.correlation.schemas import CorrelationRecord
from app.modules.normalization.schemas import NormalizedRecordResult

EVAL_UUID_NAMESPACE = uuid.UUID("9a1b2c3d-4e5f-4a6b-8c7d-0e1f2a3b4c5d")


def compute_evaluation_fingerprint(
    *,
    tenant_id: str,
    scope: EvaluationScope,
    target_identifier: str,
    records: list[NormalizedRecordResult],
    correlations: list[CorrelationRecord],
    as_of_date: Optional[str] = None,
) -> str:
    rec_fps = sorted(
        f"{r.entity_type.value}:{r.source_record_id}@{r.provenance.record_version_fingerprint}"
        for r in records
    )
    corr_fps = sorted(
        f"{c.correlation_id}:{c.state.value}@{c.provenance.idempotency_key}"
        for c in correlations
    )
    raw = (
        f"{tenant_id}|{scope.value}|{target_identifier}|{as_of_date or ''}|"
        f"R:{','.join(rec_fps)}|C:{','.join(corr_fps)}"
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def compute_evaluation_id(
    *,
    tenant_id: str,
    scope: EvaluationScope,
    target_identifier: str,
    input_fingerprint: str,
) -> str:
    seed = f"{tenant_id}|{scope.value}|{target_identifier}|{input_fingerprint}"
    return str(uuid.uuid5(EVAL_UUID_NAMESPACE, seed))


def compute_finding_id(
    *,
    tenant_id: str,
    evaluation_id: str,
    rule_id: str,
    discriminator: str,
) -> str:
    seed = f"{tenant_id}|{evaluation_id}|{rule_id}|{discriminator}"
    return str(uuid.uuid5(EVAL_UUID_NAMESPACE, seed))
