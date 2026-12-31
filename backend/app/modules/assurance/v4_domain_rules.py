"""Deterministic V4 Commercial, Procurement, Quality & Evidence Assurance Rules Engine.

Evaluates live tenant-scoped V4 canonical PostgreSQL tables using exact Decimal math
(ROUND_HALF_UP, zero floating-point arithmetic) for:
  - C02: Volume Rebate Leakage (`v4_rebate_programs`)
  - C05: Tooling Amortization Overcharge (`v4_commercial_schedules`)
  - P02: Late Delivery SLA Penalty (`v4_purchase_order_schedules`)
  - Q02: Quality Certificate / PPAP Expiry & Defect Exposure (`v4_quality_certificates`)

Persists every evaluation run, finding, evidence assessment, and immutable AuditLog entry
atomically inside PostgreSQL (`v4_evaluation_runs`, `v4_findings`, `v4_evidence_assessments`, `audit_logs`).
"""
from __future__ import annotations

import hashlib
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Optional
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import write_audit_log
from app.core.database import set_rls_org_context
from app.core.security import CurrentUser
from app.models.v4_canonical_schemas import (
    CanonicalEvaluationResult,
    CanonicalEvaluationRun,
)
from app.models.v4_core_domains_complete import (
    V4CommercialSchedulesORM,
    V4EvidenceAssessmentsORM,
    V4PurchaseOrderSchedulesORM,
    V4QualityCertificatesORM,
    V4RebateProgramsORM,
)

Q4 = Decimal("0.0001")
HUNDRED = Decimal("100")


def _dec(val: Any, default: Decimal = Decimal("0")) -> Decimal:
    if val is None or val == "":
        return default
    return Decimal(str(val))


def _quant(val: Decimal) -> Decimal:
    return val.quantize(Q4, rounding=ROUND_HALF_UP)


def evaluate_v4_domain_rules(
    db: Session,
    *,
    organization_id: UUID,
    actor: CurrentUser,
    as_of_date: Optional[date] = None,
    scenarios: Optional[list[str]] = None,
) -> dict[str, Any]:
    """Run deterministic V4 C02/C05/P02/Q02 rules against live PostgreSQL tables."""
    set_rls_org_context(db, organization_id)
    eval_date = as_of_date or date.today()
    enabled = {s.upper() for s in scenarios} if scenarios else {"C02", "C05", "P02", "Q02"}

    run_id = uuid4()
    run_code = f"V4-RULE-RUN-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{run_id.hex[:6].upper()}"
    now_iso = datetime.now(timezone.utc).isoformat()
    run = CanonicalEvaluationRun(
        id=run_id,
        tenant_id=organization_id,
        record_code=run_code,
        title=f"V4 Domain Rules ({', '.join(sorted(enabled))})",
        status="COMPLETED",
        payload_json={
            "engine_version": "4.0.0",
            "rule_set_version": "v4-domain-rules",
            "started_at": now_iso,
            "completed_at": now_iso,
            "as_of_date": eval_date.isoformat(),
            "scenarios": sorted(enabled),
        },
    )
    db.add(run)
    db.flush()

    findings_out: list[dict[str, Any]] = []
    total_exposure = Decimal("0.0000")

    def _record_finding(
        *,
        scenario: str,
        rule_id: str,
        severity: str,
        source_table: str,
        source_id: UUID,
        record_code: str,
        exposure: Decimal,
        currency: str,
        explanation: str,
        correlation_link_id: Optional[UUID],
        calc_details: dict[str, Any],
    ) -> None:
        nonlocal total_exposure
        exp_q = _quant(exposure)
        total_exposure += exp_q
        finding_code = f"{scenario}-{record_code[:24]}-{uuid4().hex[:6].upper()}"
        finding = CanonicalEvaluationResult(
            id=uuid4(),
            tenant_id=organization_id,
            record_code=finding_code,
            decision_outcome=severity,
            calculated_exposure=exp_q,
            payload_json={
                "evaluation_run_id": str(run.id),
                "rule_id": rule_id,
                "scenario_code": scenario,
                "severity": severity,
                "currency_code": currency,
                "explanation": explanation,
                "status": "OPEN",
            },
        )
        db.add(finding)
        db.flush()

        ev_hash = hashlib.sha256(f"{source_table}:{source_id}:{exp_q}:{eval_date.isoformat()}".encode()).hexdigest()
        ev = V4EvidenceAssessmentsORM(
            id=uuid4(),
            organization_id=organization_id,
            record_code=f"EV-{finding_code[:40]}",
            name=f"Deterministic Evidence Assessment for {finding_code}",
            status="VERIFIED",
            parent_entity_id=finding.id,
            correlation_link_id=correlation_link_id,
            currency_code=currency,
            amount_value=exp_q,
            rate_or_score=Decimal("1.000000"),
            effective_from=eval_date,
            source_system="SCC_V4_DETERMINISTIC_ENGINE",
            external_ref=str(source_id),
            description=explanation,
            attributes_json={
                "source_table": source_table,
                "source_id": str(source_id),
                "evidence_sha256": ev_hash,
                "calculation": calc_details,
            },
            created_by_actor_id=actor.id,
        )
        db.add(ev)
        findings_out.append(
            {
                "findingId": str(finding.id),
                "evidenceAssessmentId": str(ev.id),
                "findingCode": finding.finding_code,
                "scenarioCode": scenario,
                "ruleId": rule_id,
                "severity": severity,
                "sourceTable": source_table,
                "sourceRecordCode": record_code,
                "financialExposureAmount": str(exp_q),
                "currencyCode": currency,
                "explanation": explanation,
                "calculation": calc_details,
            }
        )

    # ── C02: Volume Rebate Leakage (v4_rebate_programs) ───────────────────────
    if "C02" in enabled:
        rebates = db.scalars(
            select(V4RebateProgramsORM).where(
                V4RebateProgramsORM.organization_id == organization_id,
                V4RebateProgramsORM.is_active.is_(True),
            )
        ).all()
        for r in rebates:
            attrs = r.attributes_json or {}
            accrued_spend = _dec(attrs.get("accrued_spend_amount"), r.amount_value or Decimal("0"))
            threshold = _dec(attrs.get("threshold_volume"), r.quantity_value or Decimal("0"))
            rebate_pct = _dec(attrs.get("rebate_rate_pct"), r.rate_or_score or Decimal("0"))
            credited = _dec(attrs.get("credited_rebate_amount"), Decimal("0"))
            if accrued_spend >= threshold and rebate_pct > Decimal("0"):
                expected = _quant(accrued_spend * rebate_pct / HUNDRED)
                leakage = _quant(expected - credited)
                if leakage > Decimal("0"):
                    _record_finding(
                        scenario="C02",
                        rule_id="V4_C02_VOLUME_REBATE_LEAKAGE",
                        severity="HIGH",
                        source_table="v4_rebate_programs",
                        source_id=r.id,
                        record_code=r.record_code,
                        exposure=leakage,
                        currency=(r.currency_code or "USD").upper(),
                        explanation=(
                            f"Rebate program {r.record_code} qualified (spend {accrued_spend} >= threshold {threshold}) "
                            f"at {rebate_pct}%: expected rebate {expected}, credited {credited}, leakage {leakage}."
                        ),
                        correlation_link_id=r.correlation_link_id,
                        calc_details={
                            "accrued_spend": str(accrued_spend),
                            "threshold": str(threshold),
                            "rebate_rate_pct": str(rebate_pct),
                            "expected_rebate": str(expected),
                            "credited_rebate": str(credited),
                            "leakage": str(leakage),
                        },
                    )

    # ── C05: Tooling Amortization Overcharge (v4_commercial_schedules) ────────
    if "C05" in enabled:
        schedules = db.scalars(
            select(V4CommercialSchedulesORM).where(
                V4CommercialSchedulesORM.organization_id == organization_id,
                V4CommercialSchedulesORM.is_active.is_(True),
            )
        ).all()
        for s in schedules:
            attrs = s.attributes_json or {}
            cap_units = _dec(attrs.get("amortization_cap_units"), s.quantity_value or Decimal("0"))
            billed_units = _dec(attrs.get("billed_units"), Decimal("0"))
            unit_surcharge = _dec(attrs.get("tooling_unit_surcharge"), s.rate_or_score or Decimal("0"))
            if cap_units > Decimal("0") and billed_units > cap_units and unit_surcharge > Decimal("0"):
                excess_units = billed_units - cap_units
                overcharge = _quant(excess_units * unit_surcharge)
                _record_finding(
                    scenario="C05",
                    rule_id="V4_C05_TOOLING_AMORTIZATION_OVERCHARGE",
                    severity="HIGH",
                    source_table="v4_commercial_schedules",
                    source_id=s.id,
                    record_code=s.record_code,
                    exposure=overcharge,
                    currency=(s.currency_code or "USD").upper(),
                    explanation=(
                        f"Commercial schedule {s.record_code} exceeded tooling amortization cap ({billed_units} > {cap_units} units): "
                        f"{excess_units} excess units x {unit_surcharge} = {overcharge} overcharge."
                    ),
                    correlation_link_id=s.correlation_link_id,
                    calc_details={
                        "amortization_cap_units": str(cap_units),
                        "billed_units": str(billed_units),
                        "excess_units": str(excess_units),
                        "tooling_unit_surcharge": str(unit_surcharge),
                        "overcharge": str(overcharge),
                    },
                )

    # ── P02: Late Delivery SLA Penalty (v4_purchase_order_schedules) ──────────
    if "P02" in enabled:
        po_scheds = db.scalars(
            select(V4PurchaseOrderSchedulesORM).where(
                V4PurchaseOrderSchedulesORM.organization_id == organization_id,
                V4PurchaseOrderSchedulesORM.is_active.is_(True),
            )
        ).all()
        for p in po_scheds:
            attrs = p.attributes_json or {}
            promised_raw = attrs.get("promised_delivery_date")
            actual_raw = attrs.get("actual_delivery_date")
            promised = date.fromisoformat(promised_raw) if isinstance(promised_raw, str) else p.effective_from
            actual = date.fromisoformat(actual_raw) if isinstance(actual_raw, str) else p.effective_to
            order_amt = _dec(attrs.get("order_line_amount"), p.amount_value or Decimal("0"))
            daily_pct = _dec(attrs.get("daily_penalty_rate_pct"), p.rate_or_score or Decimal("0"))
            if promised and actual and actual > promised and order_amt > Decimal("0") and daily_pct > Decimal("0"):
                late_days = (actual - promised).days
                penalty = _quant(order_amt * daily_pct / HUNDRED * Decimal(late_days))
                _record_finding(
                    scenario="P02",
                    rule_id="V4_P02_LATE_DELIVERY_SLA_PENALTY",
                    severity="MEDIUM",
                    source_table="v4_purchase_order_schedules",
                    source_id=p.id,
                    record_code=p.record_code,
                    exposure=penalty,
                    currency=(p.currency_code or "USD").upper(),
                    explanation=(
                        f"PO schedule {p.record_code} delivered {late_days} days late ({actual.isoformat()} vs {promised.isoformat()}): "
                        f"penalty {order_amt} x {daily_pct}%/day x {late_days}d = {penalty}."
                    ),
                    correlation_link_id=p.correlation_link_id,
                    calc_details={
                        "promised_delivery_date": promised.isoformat(),
                        "actual_delivery_date": actual.isoformat(),
                        "late_days": late_days,
                        "order_line_amount": str(order_amt),
                        "daily_penalty_rate_pct": str(daily_pct),
                        "penalty": str(penalty),
                    },
                )

    # ── Q02: Quality Certificate / PPAP Expiry & Defect Exposure ──────────────
    if "Q02" in enabled:
        certs = db.scalars(
            select(V4QualityCertificatesORM).where(
                V4QualityCertificatesORM.organization_id == organization_id,
                V4QualityCertificatesORM.is_active.is_(True),
            )
        ).all()
        for q in certs:
            attrs = q.attributes_json or {}
            exp_raw = attrs.get("expiry_date")
            expiry = date.fromisoformat(exp_raw) if isinstance(exp_raw, str) else q.effective_to
            defective_qty = _dec(attrs.get("defective_qty"), q.quantity_value or Decimal("0"))
            unit_cost = _dec(attrs.get("unit_cost_amount"), q.amount_value or Decimal("0"))
            is_expired = expiry is not None and expiry < eval_date
            defect_exposure = _quant(defective_qty * unit_cost) if defective_qty > Decimal("0") and unit_cost > Decimal("0") else Decimal("0.0000")
            if is_expired or defect_exposure > Decimal("0"):
                reasons = []
                if is_expired:
                    reasons.append(f"certificate expired on {expiry.isoformat()} (< {eval_date.isoformat()})")
                if defect_exposure > Decimal("0"):
                    reasons.append(f"uncredited defective units ({defective_qty} x {unit_cost} = {defect_exposure})")
                _record_finding(
                    scenario="Q02",
                    rule_id="V4_Q02_QUALITY_CERT_PPAP_COMPLIANCE",
                    severity="HIGH" if is_expired else "MEDIUM",
                    source_table="v4_quality_certificates",
                    source_id=q.id,
                    record_code=q.record_code,
                    exposure=defect_exposure,
                    currency=(q.currency_code or "USD").upper(),
                    explanation=f"Quality certificate {q.record_code} non-compliant: {'; '.join(reasons)}.",
                    correlation_link_id=q.correlation_link_id,
                    calc_details={
                        "expiry_date": expiry.isoformat() if expiry else None,
                        "is_expired": is_expired,
                        "defective_qty": str(defective_qty),
                        "unit_cost_amount": str(unit_cost),
                        "defect_exposure": str(defect_exposure),
                    },
                )

    summary_payload = {
        **(run.payload_json or {}),
        "as_of_date": eval_date.isoformat(),
        "scenarios": sorted(enabled),
        "findings_count": len(findings_out),
        "total_exposure": str(_quant(total_exposure)),
    }
    run.payload_json = summary_payload
    write_audit_log(
        db,
        organization_id=organization_id,
        actor=actor,
        module="V4_DOMAIN_RULES",
        action="V4_DETERMINISTIC_RULES_EXECUTED",
        entity_type="assurance.evaluation_runs",
        entity_ref=run.record_code or str(run.id),
        details=f"Executed V4 domain rules ({','.join(sorted(enabled))}): {len(findings_out)} findings, exposure={_quant(total_exposure)}",
        after_state=summary_payload,
    )
    db.commit()
    return {
        "evaluationRunId": str(run.id),
        "runCode": run.record_code,
        "asOfDate": eval_date.isoformat(),
        "scenariosEvaluated": sorted(enabled),
        "findingsCount": len(findings_out),
        "totalExposureAmount": str(_quant(total_exposure)),
        "findings": findings_out,
    }
