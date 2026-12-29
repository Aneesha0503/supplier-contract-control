"""Deterministic Finding Factory & Aggregation Helpers (Phase 1, Task 11)."""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Optional

from app.modules.assurance.evaluation.provenance import compute_finding_id
from app.modules.assurance.evaluation.schemas import (
    AssuranceFinding,
    EvidencePointer,
    FindingCategory,
    FindingClassification,
    FindingSeverity,
)

MONEY_QUANT = Decimal("0.0001")


def q_money(val: Decimal) -> str:
    return str(val.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP))


def build_finding(
    *,
    tenant_id: str,
    evaluation_id: str,
    evaluation_version: int,
    evaluated_at_utc: str,
    rule_id: str,
    discriminator: str,
    category: FindingCategory,
    classification: FindingClassification,
    severity: FindingSeverity,
    explanation: str,
    recommended_next_action: str,
    supplier_code: Optional[str] = None,
    contract_number: Optional[str] = None,
    po_number: Optional[str] = None,
    invoice_number: Optional[str] = None,
    financial_exposure: Optional[Decimal] = None,
    currency: Optional[str] = None,
    expected_value: Optional[Any] = None,
    observed_value: Optional[Any] = None,
    supporting_evidence: Optional[list[EvidencePointer]] = None,
    correlation_states: Optional[list[str]] = None,
    missing_evidence: Optional[list[str]] = None,
    conflicting_evidence: Optional[list[str]] = None,
) -> AssuranceFinding:
    return AssuranceFinding(
        finding_id=compute_finding_id(
            tenant_id=tenant_id,
            evaluation_id=evaluation_id,
            rule_id=rule_id,
            discriminator=discriminator,
        ),
        tenant_id=tenant_id,
        supplier_code=supplier_code,
        contract_number=contract_number,
        po_number=po_number,
        invoice_number=invoice_number,
        category=category,
        rule_id=rule_id,
        rule_version="1.0.0",
        classification=classification,
        severity=severity,
        financial_exposure=q_money(financial_exposure) if financial_exposure is not None else None,
        currency=currency,
        explanation=explanation,
        expected_value=expected_value,
        observed_value=observed_value,
        supporting_evidence=supporting_evidence or [],
        correlation_states=sorted(set(correlation_states or [])),
        missing_evidence=missing_evidence or [],
        conflicting_evidence=conflicting_evidence or [],
        recommended_next_action=recommended_next_action,
        evaluated_at_utc=evaluated_at_utc,
        evaluation_version=evaluation_version,
    )
