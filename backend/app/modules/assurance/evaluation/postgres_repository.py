"""Durable PostgreSQL V4 Repository for Supplier Assurance Evaluation Engine (WP-30C Sub-Wave 7C-1).

Persists evaluation runs and findings directly into the canonical V4 `assurance` domain
tables (`assurance.evaluation_runs`, `assurance.evaluation_results`) via `CanonicalV4Base`
and writes compliance audit events to protected `public.audit_logs` (`ODD-04`) with full
`app.current_tenant_id` forced RLS isolation.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import set_rls_org_context
from app.models.entities import AuditLog
from app.models.v4_canonical_schemas import (
    CanonicalEvaluationResult,
    CanonicalEvaluationRun,
)
from app.modules.assurance.evaluation.schemas import (
    AssuranceFinding,
    EvaluationAuditEvent,
    EvaluationScope,
    SupplierAssuranceEvaluationResult,
)


class PostgresV4EvaluationRepository:
    """Durable canonical PostgreSQL implementation of SupplierAssuranceEvaluationRepository."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def _org_uuid(self, tenant_id: str) -> UUID:
        return UUID(str(tenant_id))

    def save(self, result: SupplierAssuranceEvaluationResult) -> None:
        org_id = self._org_uuid(result.tenant_id)
        set_rls_org_context(self._db, org_id)

        run_id = uuid4()
        try:
            run_id = UUID(result.evaluation_id)
        except ValueError:
            pass

        payload_json = result.model_dump(mode="json")
        now_iso = datetime.now(timezone.utc).isoformat()
        run = self._db.scalar(
            select(CanonicalEvaluationRun).where(
                CanonicalEvaluationRun.tenant_id == org_id,
                CanonicalEvaluationRun.record_code == result.evaluation_id,
            )
        )
        if run is None:
            run = CanonicalEvaluationRun(
                id=run_id,
                tenant_id=org_id,
                record_code=result.evaluation_id,
                title=f"Evaluation {result.scope.value} ({result.target_identifier})",
                status="COMPLETED",
                payload_json={
                    "engine_version": "4.0.0",
                    "rule_set_version": result.scope.value[:32],
                    "started_at": now_iso,
                    "completed_at": now_iso,
                    "input_fingerprint": result.provenance.input_fingerprint,
                    "scope": result.scope.value,
                    "target_identifier": result.target_identifier,
                    "evaluation_result": payload_json,
                },
            )
            self._db.add(run)
            self._db.flush()

        for f in result.findings:
            exposure = Decimal("0.0000")
            if f.financial_impact and f.financial_impact.variance_amount is not None:
                try:
                    exposure = Decimal(str(f.financial_impact.variance_amount))
                except Exception:
                    exposure = Decimal("0.0000")
            currency = (
                (f.financial_impact.currency if f.financial_impact and f.financial_impact.currency else "USD")
                .strip()
                .upper()[:3]
            )
            sev = (f.severity.value if hasattr(f.severity, "value") else str(f.severity))[:24]
            cat = (f.category.value if hasattr(f.category, "value") else str(f.category))[:32]
            f_row = CanonicalEvaluationResult(
                id=uuid4(),
                tenant_id=org_id,
                record_code=f.finding_id[:64],
                decision_outcome=sev,
                calculated_exposure=exposure,
                payload_json={
                    "evaluation_run_id": str(run.id),
                    "rule_id": f.rule_id[:64],
                    "scenario_code": cat,
                    "severity": sev,
                    "currency_code": currency,
                    "explanation": f.summary or f.title,
                    "status": "OPEN",
                },
            )
            self._db.add(f_row)

        self._db.commit()

    def _hydrate(self, run: CanonicalEvaluationRun) -> Optional[SupplierAssuranceEvaluationResult]:
        summary = run.payload_json or {}
        raw = summary.get("evaluation_result")
        if not isinstance(raw, dict):
            return None
        return SupplierAssuranceEvaluationResult.model_validate(raw)

    def get(
        self, *, tenant_id: str, evaluation_id: str
    ) -> Optional[SupplierAssuranceEvaluationResult]:
        org_id = self._org_uuid(tenant_id)
        set_rls_org_context(self._db, org_id)
        run = self._db.scalar(
            select(CanonicalEvaluationRun).where(
                CanonicalEvaluationRun.tenant_id == org_id,
                CanonicalEvaluationRun.record_code == evaluation_id,
            )
        )
        return self._hydrate(run) if run else None

    def find_by_fingerprint(
        self, *, tenant_id: str, input_fingerprint: str
    ) -> Optional[SupplierAssuranceEvaluationResult]:
        org_id = self._org_uuid(tenant_id)
        set_rls_org_context(self._db, org_id)
        runs = self._db.scalars(
            select(CanonicalEvaluationRun).where(
                CanonicalEvaluationRun.tenant_id == org_id,
            )
        ).all()
        for run in reversed(runs):
            if (run.payload_json or {}).get("input_fingerprint") == input_fingerprint:
                res = self._hydrate(run)
                if res is not None:
                    return res
        return None

    def list_history(
        self,
        *,
        tenant_id: str,
        scope: Optional[EvaluationScope] = None,
        target_identifier: Optional[str] = None,
    ) -> list[SupplierAssuranceEvaluationResult]:
        org_id = self._org_uuid(tenant_id)
        set_rls_org_context(self._db, org_id)
        runs = self._db.scalars(
            select(CanonicalEvaluationRun).where(
                CanonicalEvaluationRun.tenant_id == org_id,
            )
        ).all()
        out: list[SupplierAssuranceEvaluationResult] = []
        for run in reversed(runs):
            res = self._hydrate(run)
            if res is None:
                continue
            if scope is not None and res.scope != scope:
                continue
            if target_identifier and res.target_identifier != target_identifier:
                continue
            out.append(res)
        return out

    def list_findings(
        self,
        *,
        tenant_id: str,
        evaluation_id: Optional[str] = None,
        supplier_code: Optional[str] = None,
    ) -> list[AssuranceFinding]:
        history = self.list_history(tenant_id=tenant_id)
        out: list[AssuranceFinding] = []
        for rec in history:
            if evaluation_id and rec.evaluation_id != evaluation_id:
                continue
            for f in rec.findings:
                if supplier_code and f.supplier_code != supplier_code:
                    continue
                out.append(f)
        return out

    def get_finding(self, *, tenant_id: str, finding_id: str) -> Optional[AssuranceFinding]:
        for f in self.list_findings(tenant_id=tenant_id):
            if f.finding_id == finding_id:
                return f
        return None

    def append_audit(self, event: EvaluationAuditEvent) -> None:
        org_id = self._org_uuid(event.tenant_id)
        set_rls_org_context(self._db, org_id)
        entry = AuditLog(
            organization_id=org_id,
            actor_name=event.actor_name or "System",
            actor_role=event.actor_role or "System",
            module="SUPPLIER_ASSURANCE_EVAL",
            action=event.action,
            entity_type="assurance.evaluation_runs",
            entity_ref=event.evaluation_id or event.target_identifier or "eval",
            outcome="Success",
            details=event.details or "",
            after_state=event.model_dump(mode="json"),
        )
        self._db.add(entry)
        self._db.commit()

    def list_audits(self, *, tenant_id: str) -> list[EvaluationAuditEvent]:
        org_id = self._org_uuid(tenant_id)
        set_rls_org_context(self._db, org_id)
        rows = self._db.scalars(
            select(AuditLog)
            .where(
                AuditLog.organization_id == org_id,
                AuditLog.module == "SUPPLIER_ASSURANCE_EVAL",
            )
            .order_by(AuditLog.created_at.desc())
        ).all()
        out: list[EvaluationAuditEvent] = []
        for r in rows:
            if isinstance(r.after_state, dict):
                try:
                    out.append(EvaluationAuditEvent.model_validate(r.after_state))
                except Exception:
                    continue
        return out
