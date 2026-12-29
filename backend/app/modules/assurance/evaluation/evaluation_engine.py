"""Deterministic Read-Only Supplier Assurance Evaluation Engine (Phase 1, Task 11).

Orchestrates contractual authority, delivery, quantity, quality, financial (Decimal-only),
and email/evidence rules with strict tenant isolation, idempotency, versioned history,
and advisory-only case readiness. Never creates cases, payment holds, or supplier emails.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Optional
from uuid import uuid4

from app.modules.assurance.evaluation.provenance import (
    compute_evaluation_fingerprint,
    compute_evaluation_id,
)
from app.modules.assurance.evaluation.repository import SupplierAssuranceEvaluationRepository
from app.modules.assurance.evaluation.rules.contractual import evaluate_contractual_authority
from app.modules.assurance.evaluation.rules.delivery import evaluate_delivery_rules
from app.modules.assurance.evaluation.rules.evidence import evaluate_evidence_rules
from app.modules.assurance.evaluation.rules.financial import evaluate_financial_rules
from app.modules.assurance.evaluation.rules.quality import evaluate_quality_rules
from app.modules.assurance.evaluation.rules.quantity import evaluate_quantity_rules
from app.modules.assurance.evaluation.schemas import (
    AssuranceFinding,
    EvaluationAuditEvent,
    EvaluationProvenance,
    EvaluationScope,
    SupplierAssuranceEvaluationResult,
)
from app.modules.assurance.evaluation.scoring import (
    build_case_readiness_recommendation,
    compute_highest_severity,
    compute_overall_classification,
)
from app.modules.correlation.schemas import CorrelationRecord
from app.modules.normalization.schemas import CanonicalEntityType, NormalizedRecordResult


def _now_utc() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class SupplierAssuranceEvaluationEngine:
    """Deterministic, read-only Supplier Assurance Evaluation Engine."""

    def __init__(self, repository: SupplierAssuranceEvaluationRepository) -> None:
        self.repo = repository

    def evaluate(
        self,
        *,
        tenant_id: str,
        scope: EvaluationScope,
        target_identifier: str,
        normalized_records: list[NormalizedRecordResult],
        correlations: Optional[list[CorrelationRecord]] = None,
        as_of_date: Optional[str] = None,
        actor_id: Optional[str] = None,
        actor_name: str = "Assurance Engine",
        actor_role: str = "SYSTEM",
    ) -> SupplierAssuranceEvaluationResult:
        # Strict tenant boundary filter (never mixes cross-tenant records)
        tenant_records = [r for r in normalized_records if r.tenant_id == tenant_id and r.canonical_payload is not None]
        tenant_corrs = [c for c in (correlations or []) if c.tenant_id == tenant_id]

        fingerprint = compute_evaluation_fingerprint(
            tenant_id=tenant_id,
            scope=scope,
            target_identifier=target_identifier,
            records=tenant_records,
            correlations=tenant_corrs,
            as_of_date=as_of_date,
        )

        # Idempotency: identical unchanged inputs return existing evaluation without duplicating
        existing_same = self.repo.find_by_fingerprint(tenant_id=tenant_id, input_fingerprint=fingerprint)
        if existing_same is not None:
            return existing_same.model_copy(update={"change_status": "UNCHANGED_IDEMPOTENT"})

        prior_history = self.repo.list_history(
            tenant_id=tenant_id, scope=scope, target_identifier=target_identifier
        )
        eval_version = (max(h.provenance.evaluation_version for h in prior_history) + 1) if prior_history else 1
        change_status = "VERSION_INCREMENTED" if prior_history else "NEW"

        eval_id = compute_evaluation_id(
            tenant_id=tenant_id,
            scope=scope,
            target_identifier=target_identifier,
            input_fingerprint=fingerprint,
        )
        now = _now_utc()
        parsed_as_of = date.fromisoformat(as_of_date[:10]) if as_of_date else None

        by_type: dict[CanonicalEntityType, list[NormalizedRecordResult]] = {}
        for r in tenant_records:
            by_type.setdefault(r.entity_type, []).append(r)

        contracts = by_type.get(CanonicalEntityType.SUPPLIER_CONTRACT, [])
        amendments = by_type.get(CanonicalEntityType.CONTRACT_AMENDMENT, [])
        versions = by_type.get(CanonicalEntityType.CONTRACT_VERSION, [])
        pos = by_type.get(CanonicalEntityType.PURCHASE_ORDER, [])
        grns = by_type.get(CanonicalEntityType.GOODS_RECEIPT, [])
        invoices = by_type.get(CanonicalEntityType.INVOICE, [])
        credit_notes = by_type.get(CanonicalEntityType.CREDIT_NOTE, [])
        debit_notes = by_type.get(CanonicalEntityType.DEBIT_NOTE, [])
        inspections = by_type.get(CanonicalEntityType.QUALITY_INSPECTION, [])
        defects = by_type.get(CanonicalEntityType.DEFECT, [])
        ncrs = by_type.get(CanonicalEntityType.NCR, [])
        capas = by_type.get(CanonicalEntityType.CAPA, [])
        certificates = by_type.get(CanonicalEntityType.QUALITY_CERTIFICATE, [])
        email_threads = by_type.get(CanonicalEntityType.EMAIL_THREAD, [])
        email_messages = by_type.get(CanonicalEntityType.EMAIL_MESSAGE, [])

        all_findings: list[AssuranceFinding] = []

        # 1. Contractual Authority & Amendments
        ctr_ctx, ctr_findings = evaluate_contractual_authority(
            tenant_id=tenant_id,
            evaluation_id=eval_id,
            evaluation_version=eval_version,
            evaluated_at_utc=now,
            contracts=contracts,
            amendments=amendments,
            versions=versions,
            pos=pos,
            as_of_date=parsed_as_of,
        )
        all_findings.extend(ctr_findings)

        # 2. Delivery Rules
        all_findings.extend(
            evaluate_delivery_rules(
                tenant_id=tenant_id,
                evaluation_id=eval_id,
                evaluation_version=eval_version,
                evaluated_at_utc=now,
                ctr_ctx=ctr_ctx,
                pos=pos,
                grns=grns,
                invoices=invoices,
            )
        )

        # 3. Quantity & QMS Acceptance Rules
        qty_metrics, qty_findings = evaluate_quantity_rules(
            tenant_id=tenant_id,
            evaluation_id=eval_id,
            evaluation_version=eval_version,
            evaluated_at_utc=now,
            ctr_ctx=ctr_ctx,
            pos=pos,
            grns=grns,
            inspections=inspections,
            invoices=invoices,
        )
        all_findings.extend(qty_findings)

        # 4. Quality Rules (Inspections, Defects, NCR, CAPA, Certificates)
        all_findings.extend(
            evaluate_quality_rules(
                tenant_id=tenant_id,
                evaluation_id=eval_id,
                evaluation_version=eval_version,
                evaluated_at_utc=now,
                ctr_ctx=ctr_ctx,
                inspections=inspections,
                defects=defects,
                ncrs=ncrs,
                capas=capas,
                certificates=certificates,
                as_of_date=parsed_as_of,
            )
        )

        # 5. Financial Rules (100% Python Decimal)
        fin_summary, fin_findings = evaluate_financial_rules(
            tenant_id=tenant_id,
            evaluation_id=eval_id,
            evaluation_version=eval_version,
            evaluated_at_utc=now,
            ctr_ctx=ctr_ctx,
            qty_metrics=qty_metrics,
            pos=pos,
            invoices=invoices,
            credit_notes=credit_notes,
            debit_notes=debit_notes,
        )
        all_findings.extend(fin_findings)

        # 6. Email & Cross-Source Evidence Rules
        all_findings.extend(
            evaluate_evidence_rules(
                tenant_id=tenant_id,
                evaluation_id=eval_id,
                evaluation_version=eval_version,
                evaluated_at_utc=now,
                ctr_ctx=ctr_ctx,
                email_threads=email_threads,
                email_messages=email_messages,
                correlations=tenant_corrs,
            )
        )

        overall_cls = compute_overall_classification(all_findings)
        highest_sev = compute_highest_severity(all_findings)
        case_readiness = build_case_readiness_recommendation(all_findings)

        sup_code = (
            ((pos[0].canonical_payload or {}).get("supplier_code") if pos else None)
            or ((contracts[0].canonical_payload or {}).get("supplier_code") if contracts else None)
            or ((invoices[0].canonical_payload or {}).get("supplier_code") if invoices else None)
        )
        po_num = (pos[0].canonical_payload or {}).get("po_number") if pos else None
        inv_num = (invoices[0].canonical_payload or {}).get("invoice_number") if invoices else None

        result = SupplierAssuranceEvaluationResult(
            evaluation_id=eval_id,
            tenant_id=tenant_id,
            scope=scope,
            target_identifier=target_identifier,
            supplier_code=sup_code,
            contract_number=ctr_ctx.contract_number,
            po_number=po_num,
            invoice_number=inv_num,
            overall_classification=overall_cls,
            highest_severity=highest_sev,
            authoritative_contract_version=ctr_ctx.authoritative_version,
            unsigned_drafts_excluded=ctr_ctx.unsigned_drafts_excluded,
            quantity_summary=qty_metrics.to_dto(),
            financial_summary=fin_summary,
            findings=all_findings,
            case_readiness=case_readiness,
            provenance=EvaluationProvenance(
                tenant_id=tenant_id,
                evaluation_scope=scope,
                target_identifier=target_identifier,
                evaluation_version=eval_version,
                input_fingerprint=fingerprint,
                evaluated_at_utc=now,
                evaluated_by_actor_id=actor_id,
                evaluated_by_name=actor_name,
                record_count=len(tenant_records),
                correlation_count=len(tenant_corrs),
            ),
            change_status=change_status,  # type: ignore[arg-type]
        )
        self.repo.save(result)
        self.repo.append_audit(
            EvaluationAuditEvent(
                audit_id=f"aud_eval_{uuid4().hex[:12]}",
                tenant_id=tenant_id,
                actor_id=actor_id,
                actor_name=actor_name,
                actor_role=actor_role,
                action="SUPPLIER_ASSURANCE_EVALUATED",
                evaluation_id=eval_id,
                details=(
                    f"Read-only evaluation v{eval_version} for {scope.value}:{target_identifier} -> "
                    f"{overall_cls.value} ({len(all_findings)} findings)."
                ),
                created_at_utc=now,
            )
        )
        return result
