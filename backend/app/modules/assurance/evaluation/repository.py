"""Tenant-Isolated Versioned Evaluation Repository (Phase 1, Task 11)."""
from __future__ import annotations

from typing import Optional, Protocol

from app.modules.assurance.evaluation.schemas import (
    AssuranceFinding,
    EvaluationAuditEvent,
    EvaluationScope,
    SupplierAssuranceEvaluationResult,
)


class SupplierAssuranceEvaluationRepository(Protocol):
    def save(self, result: SupplierAssuranceEvaluationResult) -> None: ...
    def get(
        self, *, tenant_id: str, evaluation_id: str
    ) -> Optional[SupplierAssuranceEvaluationResult]: ...
    def find_by_fingerprint(
        self, *, tenant_id: str, input_fingerprint: str
    ) -> Optional[SupplierAssuranceEvaluationResult]: ...
    def list_history(
        self,
        *,
        tenant_id: str,
        scope: Optional[EvaluationScope] = None,
        target_identifier: Optional[str] = None,
    ) -> list[SupplierAssuranceEvaluationResult]: ...
    def list_findings(
        self,
        *,
        tenant_id: str,
        evaluation_id: Optional[str] = None,
        supplier_code: Optional[str] = None,
    ) -> list[AssuranceFinding]: ...
    def get_finding(self, *, tenant_id: str, finding_id: str) -> Optional[AssuranceFinding]: ...
    def append_audit(self, event: EvaluationAuditEvent) -> None: ...
    def list_audits(self, *, tenant_id: str) -> list[EvaluationAuditEvent]: ...


class InMemoryEvaluationRepository:
    """Tenant-isolated, version-preserving in-memory repository (zero DB migrations required)."""

    def __init__(self) -> None:
        self._evaluations: dict[str, SupplierAssuranceEvaluationResult] = {}
        self._audits: list[EvaluationAuditEvent] = []

    def clear(self) -> None:
        self._evaluations.clear()
        self._audits.clear()

    def save(self, result: SupplierAssuranceEvaluationResult) -> None:
        self._evaluations[result.evaluation_id] = result.model_copy(deep=True)

    def get(
        self, *, tenant_id: str, evaluation_id: str
    ) -> Optional[SupplierAssuranceEvaluationResult]:
        rec = self._evaluations.get(evaluation_id)
        if rec is None or rec.tenant_id != tenant_id:
            return None
        return rec.model_copy(deep=True)

    def find_by_fingerprint(
        self, *, tenant_id: str, input_fingerprint: str
    ) -> Optional[SupplierAssuranceEvaluationResult]:
        for rec in self._evaluations.values():
            if rec.tenant_id == tenant_id and rec.provenance.input_fingerprint == input_fingerprint:
                return rec.model_copy(deep=True)
        return None

    def list_history(
        self,
        *,
        tenant_id: str,
        scope: Optional[EvaluationScope] = None,
        target_identifier: Optional[str] = None,
    ) -> list[SupplierAssuranceEvaluationResult]:
        items = [r.model_copy(deep=True) for r in self._evaluations.values() if r.tenant_id == tenant_id]
        if scope is not None:
            items = [r for r in items if r.scope == scope]
        if target_identifier:
            items = [r for r in items if r.target_identifier == target_identifier]
        items.sort(key=lambda r: (r.provenance.evaluated_at_utc, r.provenance.evaluation_version), reverse=True)
        return items

    def list_findings(
        self,
        *,
        tenant_id: str,
        evaluation_id: Optional[str] = None,
        supplier_code: Optional[str] = None,
    ) -> list[AssuranceFinding]:
        out: list[AssuranceFinding] = []
        for rec in self._evaluations.values():
            if rec.tenant_id != tenant_id:
                continue
            if evaluation_id and rec.evaluation_id != evaluation_id:
                continue
            for f in rec.findings:
                if supplier_code and f.supplier_code != supplier_code:
                    continue
                out.append(f.model_copy(deep=True))
        return out

    def get_finding(self, *, tenant_id: str, finding_id: str) -> Optional[AssuranceFinding]:
        for rec in self._evaluations.values():
            if rec.tenant_id != tenant_id:
                continue
            for f in rec.findings:
                if f.finding_id == finding_id:
                    return f.model_copy(deep=True)
        return None

    def append_audit(self, event: EvaluationAuditEvent) -> None:
        self._audits.append(event.model_copy(deep=True))

    def list_audits(self, *, tenant_id: str) -> list[EvaluationAuditEvent]:
        return [a.model_copy(deep=True) for a in self._audits if a.tenant_id == tenant_id]


default_evaluation_repository = InMemoryEvaluationRepository()
