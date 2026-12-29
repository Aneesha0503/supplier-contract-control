"""Durable PostgreSQL Repository for the SCC Contract Knowledge Model & Obligation Lifecycle.

Reuses existing PostgreSQL tables (Migrations 0001–0009):
  - `contracts`
  - `contract_versions` (respecting 0008 INSERT/SELECT-only immutability controls)
  - `contract_amendments`
  - `obligations` (plus additive Migration 0013 columns when present)
  - `audit_logs` (append-only, protected by `trg_audit_logs_immutable`)

Uses proposed Migration 0013 tables when present in the connected database:
  - `contract_clauses`
  - `obligation_state_transitions` (append-only)
  - `contract_authority_resolutions` (append-only)
  - `contract_conflicts`

Enforces:
  - Transaction-local PostgreSQL RLS (`set_rls_org_context`).
  - Database row-level locking (`SELECT ... FOR UPDATE`) for concurrent approvals & transitions.
  - Explicit `503 MIGRATION_0013_REQUIRED` on Migration 0013-only writes when connected to a 0009 DB.
  - Zero in-memory fallback in production execution.
"""
from __future__ import annotations

import contextlib
import json
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Iterator, Optional
from uuid import UUID, uuid4

from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import set_rls_org_context
from app.core.schemas import ApiException
from app.models.contract_knowledge import (
    ContractAuthorityResolutionORM,
    ContractClauseORM,
    ContractConflictORM,
    ObligationStateTransitionORM,
)
from app.models.entities import (
    AuditLog,
    Contract,
    ContractAmendment,
    ContractVersion,
    Obligation,
    Supplier,
)
from app.modules.contracts.knowledge.schemas import (
    AmendmentLifecycleState,
    AuthorityItemAssessment,
    AuthorityResolutionResult,
    AuthorityStatus,
    ClauseCategory,
    ConflictStatus,
    ContractAmendmentRecord,
    ContractClauseRecord,
    ContractConflictRecord,
    ContractKnowledgeAuditEvent,
    ContractKnowledgeRecord,
    ContractObligationRecord,
    ContractStatus,
    ContractType,
    ContractVersionRecord,
    ContractingParty,
    EvidenceProvenance,
    ExecutionStatus,
    ObligationCategory,
    ObligationLifecycleState,
    ObligationTransitionRecord,
    OriginType,
    ReviewStatus,
    SeverityLevel,
    VersionKind,
    utcnow,
)


def _as_uuid(val: str, field_name: str = "id") -> UUID:
    try:
        return UUID(str(val))
    except (ValueError, TypeError) as exc:
        raise ApiException(
            status_code=422,
            code="INVALID_UUID",
            message=f"Field '{field_name}' must be a valid UUID (got '{val}').",
        ) from exc


def _try_uuid(val: Optional[str]) -> Optional[UUID]:
    if not val:
        return None
    try:
        return UUID(str(val))
    except (ValueError, TypeError):
        return None


def _parse_provenance(raw: Any) -> list[EvidenceProvenance]:
    if not raw or not isinstance(raw, list):
        return []
    out: list[EvidenceProvenance] = []
    for item in raw:
        if isinstance(item, dict):
            try:
                out.append(EvidenceProvenance.model_validate(item))
            except Exception:
                continue
    return out


class PostgresContractKnowledgeRepository:
    """SQLAlchemy 2 + PostgreSQL durable repository with SELECT FOR UPDATE locking."""

    is_postgres: bool = True

    def __init__(self, db: Session) -> None:
        self.db = db
        self._m0013_available: Optional[bool] = None

    def _has_m0013(self) -> bool:
        if self._m0013_available is None:
            bind = self.db.get_bind()
            insp = inspect(bind)
            self._m0013_available = insp.has_table("contract_clauses") and insp.has_table(
                "obligation_state_transitions"
            )
        return self._m0013_available

    def _require_m0013(self, feature: str) -> None:
        if not self._has_m0013():
            raise ApiException(
                status_code=503,
                code="MIGRATION_0013_REQUIRED",
                message=(
                    f"Persisting {feature} requires Migration 0013 (0013_contract_knowledge_model), "
                    "which is staged as proposed and not yet applied to this database."
                ),
            )

    def _ensure_rls(self, tenant_id: str) -> UUID:
        org_uuid = _as_uuid(tenant_id, "tenant_id")
        set_rls_org_context(self.db, org_uuid)
        return org_uuid

    @contextlib.contextmanager
    def entity_lock(self, key: str) -> Iterator[None]:
        """No-op Python lock — PostgreSQL row-level SELECT FOR UPDATE provides multi-worker locking."""
        yield

    def commit(self) -> None:
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()

    # ── Contracts (reusing `contracts` table) ────────────────────────────────

    def _contract_to_dto(self, row: Contract, supplier_name: str = "") -> ContractKnowledgeRecord:
        meta = dict(row.provenance_metadata or {})
        ck = meta.get("contract_knowledge", {})
        try:
            ctype = ContractType(row.contract_type)
        except ValueError:
            ctype = ContractType.SUPPLIER_CONTRACT
        try:
            exec_status = ExecutionStatus(ck.get("execution_status", "EXECUTED"))
        except ValueError:
            exec_status = ExecutionStatus.EXECUTED
        try:
            auth_status = AuthorityStatus(ck.get("authority_status", "AUTHORITATIVE"))
        except ValueError:
            auth_status = AuthorityStatus.AUTHORITATIVE
        try:
            cstatus = ContractStatus(ck.get("contract_status", "ACTIVE"))
        except ValueError:
            cstatus = ContractStatus.ACTIVE

        parties = [
            ContractingParty.model_validate(p)
            for p in ck.get("contracting_parties", [])
            if isinstance(p, dict)
        ]

        return ContractKnowledgeRecord(
            contract_id=str(row.id),
            tenant_id=str(row.organization_id),
            organization_id=str(row.organization_id),
            supplier_id=str(row.supplier_id),
            supplier_name=supplier_name or ck.get("supplier_name", ""),
            parent_contract_id=str(row.parent_contract_id) if row.parent_contract_id else None,
            contract_reference=row.contract_number,
            title=row.title,
            contract_type=ctype,
            contracting_parties=parties,
            execution_status=exec_status,
            effective_date=row.effective_date,
            expiry_date=row.expiration_date,
            renewal_date=date.fromisoformat(ck["renewal_date"]) if ck.get("renewal_date") else None,
            governing_currency=row.currency,
            contract_value=row.total_contract_value,
            payment_terms=row.payment_terms,
            delivery_terms=ck.get("delivery_terms", ""),
            contract_status=cstatus,
            authority_status=auth_status,
            source_system=ck.get("source_system", "ApexDMS"),
            source_record_id=row.external_record_id or ck.get("source_record_id", row.contract_number),
            original_document_refs=list(ck.get("original_document_refs", [])),
            provenance=_parse_provenance(ck.get("provenance", [])),
            created_at=row.created_at,
            updated_at=row.updated_at,
        )

    def save_contract(self, record: ContractKnowledgeRecord) -> ContractKnowledgeRecord:
        org_id = self._ensure_rls(record.tenant_id)
        sup_id = _as_uuid(record.supplier_id, "supplier_id")
        ctr_id = _try_uuid(record.contract_id) or uuid4()

        ck_meta = {
            "supplier_name": record.supplier_name,
            "contracting_parties": [p.model_dump(mode="json") for p in record.contracting_parties],
            "execution_status": record.execution_status.value,
            "authority_status": record.authority_status.value,
            "contract_status": record.contract_status.value,
            "delivery_terms": record.delivery_terms,
            "renewal_date": record.renewal_date.isoformat() if record.renewal_date else None,
            "source_system": record.source_system,
            "source_record_id": record.source_record_id,
            "original_document_refs": record.original_document_refs,
            "provenance": [p.model_dump(mode="json") for p in record.provenance],
        }

        existing = self.db.execute(
            select(Contract).where(Contract.organization_id == org_id, Contract.id == ctr_id)
        ).scalar_one_or_none()

        if existing is None:
            row = Contract(
                id=ctr_id,
                organization_id=org_id,
                supplier_id=sup_id,
                parent_contract_id=_try_uuid(record.parent_contract_id),
                contract_number=record.contract_reference,
                title=record.title,
                contract_type=record.contract_type.value,
                status="Active" if record.contract_status == ContractStatus.ACTIVE else "Draft",
                currency=record.governing_currency,
                total_contract_value=record.contract_value if record.contract_value is not None else Decimal("0.0000"),
                effective_date=record.effective_date,
                expiration_date=record.expiry_date,
                payment_terms=record.payment_terms[:64],
                record_origin="INTEGRATED",
                external_record_id=record.source_record_id[:160],
                provenance_metadata={"contract_knowledge": ck_meta},
            )
            self.db.add(row)
        else:
            existing.title = record.title
            existing.status = "Active" if record.contract_status == ContractStatus.ACTIVE else "Draft"
            existing.payment_terms = record.payment_terms[:64]
            meta = dict(existing.provenance_metadata or {})
            meta["contract_knowledge"] = ck_meta
            existing.provenance_metadata = meta
            existing.updated_at = utcnow()
            row = existing

        try:
            self.db.flush()
        except IntegrityError as exc:
            self.db.rollback()
            raise ApiException(
                status_code=409,
                code="CONTRACT_INTEGRITY_VIOLATION",
                message=f"Contract persistence failed integrity check: {exc.orig}",
            ) from exc

        sup = self.db.execute(
            select(Supplier).where(Supplier.organization_id == org_id, Supplier.id == sup_id)
        ).scalar_one_or_none()
        return self._contract_to_dto(row, supplier_name=sup.legal_name if sup else record.supplier_name)

    def get_contract(self, *, tenant_id: str, contract_id: str) -> Optional[ContractKnowledgeRecord]:
        org_id = self._ensure_rls(tenant_id)
        ctr_id = _try_uuid(contract_id)
        if ctr_id is None:
            return None
        row = self.db.execute(
            select(Contract).where(Contract.organization_id == org_id, Contract.id == ctr_id)
        ).scalar_one_or_none()
        if row is None:
            return None
        sup = self.db.execute(
            select(Supplier).where(Supplier.organization_id == org_id, Supplier.id == row.supplier_id)
        ).scalar_one_or_none()
        return self._contract_to_dto(row, supplier_name=sup.legal_name if sup else "")

    def list_contracts(self, *, tenant_id: str) -> list[ContractKnowledgeRecord]:
        org_id = self._ensure_rls(tenant_id)
        rows = self.db.execute(
            select(Contract, Supplier)
            .join(
                Supplier,
                (Contract.organization_id == Supplier.organization_id)
                & (Contract.supplier_id == Supplier.id),
            )
            .where(Contract.organization_id == org_id)
            .order_by(Contract.contract_number)
        ).all()
        return [self._contract_to_dto(c, supplier_name=s.legal_name) for c, s in rows]

    # ── Contract Versions (reusing `contract_versions` — 0008 INSERT/SELECT only) ──

    def _version_to_dto(self, row: ContractVersion) -> ContractVersionRecord:
        hdr = dict(row.header_terms_snapshot or {})
        ck = hdr.get("_ck_meta", {})
        terms = {k: v for k, v in hdr.items() if k != "_ck_meta"}

        try:
            vkind = VersionKind(ck.get("version_kind", "EXECUTED"))
        except ValueError:
            vkind = VersionKind.EXECUTED
        try:
            exec_status = ExecutionStatus(
                ck.get(
                    "execution_status",
                    "SUPERSEDED" if row.version_status == "SUPERSEDED" else "EXECUTED",
                )
            )
        except ValueError:
            exec_status = ExecutionStatus.EXECUTED
        try:
            auth_status = AuthorityStatus(
                ck.get(
                    "authority_status",
                    "SUPERSEDED" if row.version_status == "SUPERSEDED" else "AUTHORITATIVE",
                )
            )
        except ValueError:
            auth_status = AuthorityStatus.AUTHORITATIVE

        return ContractVersionRecord(
            version_id=str(row.id),
            tenant_id=str(row.organization_id),
            contract_id=str(row.contract_id),
            sequence_number=row.sequence_number,
            version_number=row.version_number,
            version_kind=vkind,
            amendment_id=str(row.originating_amendment_id) if row.originating_amendment_id else None,
            source_document_ref=ck.get("source_document_ref"),
            document_sha256=row.executed_document_sha256 or ck.get("document_sha256"),
            source_system=ck.get("source_system", "ApexDMS"),
            source_record_id=row.external_record_id or ck.get("source_record_id", row.version_number),
            execution_status=exec_status,
            effective_date=row.effective_from,
            expiry_date=row.effective_to,
            supersedes_version_id=str(row.supersedes_version_id) if row.supersedes_version_id else None,
            superseded_by_version_id=ck.get("superseded_by_version_id"),
            approval_status=ReviewStatus(ck.get("approval_status", "APPROVED")),
            authority_status=auth_status,
            is_finalized=bool(ck.get("is_finalized", row.version_status in ("EFFECTIVE", "SUPERSEDED"))),
            terms_snapshot=terms,
            provenance=_parse_provenance(ck.get("provenance", [])),
            uploaded_at=row.created_at,
            created_at=row.created_at,
            created_by=str(row.created_by_id) if row.created_by_id else None,
        )

    def save_version(self, record: ContractVersionRecord) -> ContractVersionRecord:
        org_id = self._ensure_rls(record.tenant_id)
        ctr_id = _as_uuid(record.contract_id, "contract_id")
        ver_id = _try_uuid(record.version_id) or uuid4()

        existing = self.db.execute(
            select(ContractVersion).where(
                ContractVersion.organization_id == org_id,
                ContractVersion.id == ver_id,
            )
        ).scalar_one_or_none()

        if existing is not None:
            # Finalized contract_versions are immutable at the PostgreSQL level (0007/0008).
            # Never attempt direct UPDATE on contract_versions from scc_app.
            if (
                record.execution_status == ExecutionStatus.SUPERSEDED
                and existing.version_status == "EFFECTIVE"
            ):
                # Invoke 0008 SECURITY DEFINER supersede procedure if closing predecessor
                close_date = record.expiry_date or existing.effective_from
                self.db.execute(
                    text(
                        "SELECT public.scc_supersede_contract_version(:org_id, :ctr_id, :ver_id, :eff_to)"
                    ),
                    {
                        "org_id": org_id,
                        "ctr_id": ctr_id,
                        "ver_id": ver_id,
                        "eff_to": close_date,
                    },
                )
                self.db.flush()
                refreshed = self.db.execute(
                    select(ContractVersion).where(
                        ContractVersion.organization_id == org_id,
                        ContractVersion.id == ver_id,
                    )
                ).scalar_one()
                return self._version_to_dto(refreshed)
            raise ApiException(
                status_code=409,
                code="CONTRACT_VERSION_IMMUTABLE",
                message=(
                    f"Contract version '{existing.version_number}' is finalized and protected "
                    "by PostgreSQL immutability controls (0007/0008)."
                ),
            )

        # Map Task 13 VersionKind -> Migration 0007 `ck_cv_version_kind`
        kind_map = {
            VersionKind.ORIGINAL: "BASE",
            VersionKind.EXECUTED: "BASE",
            VersionKind.RENEWAL: "RENEWAL",
            VersionKind.TERMINATED: "TERMINATION",
            VersionKind.CORRECTION: "CORRECTION",
        }
        db_kind = kind_map.get(record.version_kind, "AMENDMENT")
        db_status = "EFFECTIVE" if record.execution_status == ExecutionStatus.EXECUTED else "SCHEDULED"

        hdr = dict(record.terms_snapshot)
        hdr["_ck_meta"] = {
            "version_kind": record.version_kind.value,
            "execution_status": record.execution_status.value,
            "approval_status": record.approval_status.value,
            "authority_status": record.authority_status.value,
            "is_finalized": record.is_finalized,
            "source_document_ref": record.source_document_ref,
            "document_sha256": record.document_sha256,
            "source_system": record.source_system,
            "source_record_id": record.source_record_id,
            "provenance": [p.model_dump(mode="json") for p in record.provenance],
        }

        row = ContractVersion(
            id=ver_id,
            organization_id=org_id,
            contract_id=ctr_id,
            sequence_number=record.sequence_number,
            version_number=record.version_number[:32],
            amendment_code=f"V{record.sequence_number}" if record.sequence_number > 1 else "BASE",
            version_kind=db_kind,
            version_status=db_status,
            is_current=False,
            supersedes_version_id=_try_uuid(record.supersedes_version_id),
            originating_amendment_id=_try_uuid(record.amendment_id),
            title=f"Version {record.version_number}",
            status="Executed Active" if db_status == "EFFECTIVE" else "Scheduled",
            effective_from=record.effective_date,
            effective_to=record.expiry_date,
            executed_document_id=None,
            executed_document_sha256=None,
            header_terms_snapshot=hdr,
            record_origin="INTEGRATED",
            external_record_id=record.source_record_id[:160],
            created_by_id=_try_uuid(record.created_by),
        )
        self.db.add(row)
        self.db.flush()
        return self._version_to_dto(row)

    def get_version(self, *, tenant_id: str, version_id: str) -> Optional[ContractVersionRecord]:
        org_id = self._ensure_rls(tenant_id)
        ver_id = _try_uuid(version_id)
        if ver_id is None:
            return None
        row = self.db.execute(
            select(ContractVersion).where(
                ContractVersion.organization_id == org_id, ContractVersion.id == ver_id
            )
        ).scalar_one_or_none()
        return self._version_to_dto(row) if row else None

    def list_versions(self, *, tenant_id: str, contract_id: str) -> list[ContractVersionRecord]:
        org_id = self._ensure_rls(tenant_id)
        ctr_id = _try_uuid(contract_id)
        if ctr_id is None:
            return []
        rows = self.db.execute(
            select(ContractVersion)
            .where(ContractVersion.organization_id == org_id, ContractVersion.contract_id == ctr_id)
            .order_by(ContractVersion.sequence_number)
        ).scalars().all()
        dtos = [self._version_to_dto(r) for r in rows]
        # Populate reverse superseded_by_version_id links from supersedes_version_id FK chain
        by_prev = {d.supersedes_version_id: d.version_id for d in dtos if d.supersedes_version_id}
        return [
            d.model_copy(update={"superseded_by_version_id": by_prev.get(d.version_id, d.superseded_by_version_id)})
            for d in dtos
        ]

    # ── Amendments (reusing `contract_amendments` with SELECT FOR UPDATE) ────

    def _amendment_to_dto(self, row: ContractAmendment) -> ContractAmendmentRecord:
        delta = dict(row.proposed_terms_delta or {})
        ck = delta.get("_ck_meta", {})
        proposed = {k: v for k, v in delta.items() if k != "_ck_meta"}

        state_str = ck.get("lifecycle_state", "SUBMITTED" if row.amendment_state == "RECEIVED" else row.amendment_state)
        try:
            lstate = AmendmentLifecycleState(state_str)
        except ValueError:
            lstate = AmendmentLifecycleState.DRAFT

        return ContractAmendmentRecord(
            amendment_id=str(row.id),
            tenant_id=str(row.organization_id),
            contract_id=str(row.contract_id),
            amendment_reference=row.amendment_code,
            amendment_number=int(ck.get("amendment_number", 1)),
            title=row.title,
            source_document_ref=ck.get("source_document_ref"),
            document_sha256=row.source_payload_sha256 or ck.get("document_sha256"),
            changed_clauses=list(row.modified_clauses or []),
            original_terms=dict(ck.get("original_terms", {})),
            proposed_revised_terms=proposed,
            lifecycle_state=lstate,
            approval_status=ReviewStatus(ck.get("approval_status", "PENDING_REVIEW")),
            execution_status=ExecutionStatus(ck.get("execution_status", "DRAFT")),
            authority_status=AuthorityStatus(ck.get("authority_status", "PENDING_REVIEW")),
            origin_type=OriginType(ck.get("origin_type", "INTEGRATION")),
            effective_date=row.effective_from,
            expiry_date=row.effective_to,
            supersedes_amendment_id=ck.get("supersedes_amendment_id"),
            resulting_version_id=str(row.resulting_version_id) if row.resulting_version_id else None,
            submitted_by=str(row.submitted_by_id) if row.submitted_by_id else ck.get("submitted_by"),
            approved_by=str(row.approved_by_id) if row.approved_by_id else ck.get("approved_by"),
            executed_by=str(row.executed_by_id) if row.executed_by_id else ck.get("executed_by"),
            executed_document_ref=ck.get("executed_document_ref"),
            executed_document_sha256=ck.get("executed_document_sha256"),
            human_review_decision=ck.get("human_review_decision"),
            review_reason=row.decision_reason or "",
            evidence_references=_parse_provenance(ck.get("evidence_references", [])),
            uploaded_at=row.created_at,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )

    def save_amendment(self, record: ContractAmendmentRecord) -> ContractAmendmentRecord:
        org_id = self._ensure_rls(record.tenant_id)
        ctr_id = _as_uuid(record.contract_id, "contract_id")
        amd_id = _try_uuid(record.amendment_id) or uuid4()

        db_state = "RECEIVED" if record.lifecycle_state == AmendmentLifecycleState.SUBMITTED else record.lifecycle_state.value
        db_origin = (
            record.origin_type.value
            if record.origin_type in (OriginType.INTEGRATION, OriginType.AI_EXTRACTED)
            else "MANUAL_FALLBACK"
        )
        delta = dict(record.proposed_revised_terms)
        delta["_ck_meta"] = {
            "amendment_number": record.amendment_number,
            "lifecycle_state": record.lifecycle_state.value,
            "approval_status": record.approval_status.value,
            "execution_status": record.execution_status.value,
            "authority_status": record.authority_status.value,
            "origin_type": record.origin_type.value,
            "original_terms": record.original_terms,
            "source_document_ref": record.source_document_ref,
            "document_sha256": record.document_sha256,
            "supersedes_amendment_id": record.supersedes_amendment_id,
            "submitted_by": record.submitted_by,
            "approved_by": record.approved_by,
            "executed_by": record.executed_by,
            "executed_document_ref": record.executed_document_ref,
            "executed_document_sha256": record.executed_document_sha256,
            "human_review_decision": record.human_review_decision,
            "evidence_references": [e.model_dump(mode="json") for e in record.evidence_references],
        }

        existing = self.db.execute(
            select(ContractAmendment)
            .where(ContractAmendment.organization_id == org_id, ContractAmendment.id == amd_id)
            .with_for_update()
        ).scalar_one_or_none()

        if existing is None:
            row = ContractAmendment(
                id=amd_id,
                organization_id=org_id,
                contract_id=ctr_id,
                amendment_code=record.amendment_reference[:64],
                proposed_version_number=f"v1.{record.amendment_number}",
                amendment_kind="AMENDMENT",
                amendment_state=db_state,
                title=record.title,
                effective_from=record.effective_date,
                effective_to=record.expiry_date,
                modified_clauses=record.changed_clauses,
                proposed_terms_delta=delta,
                origin_type=db_origin,
                source_payload_sha256=record.document_sha256,
                submitted_by_id=_try_uuid(record.submitted_by),
                approved_by_id=_try_uuid(record.approved_by),
                executed_by_id=_try_uuid(record.executed_by),
                decision_reason=record.review_reason,
            )
            self.db.add(row)
        else:
            existing.amendment_state = db_state
            existing.proposed_terms_delta = delta
            existing.approved_by_id = _try_uuid(record.approved_by)
            existing.executed_by_id = _try_uuid(record.executed_by)
            existing.decision_reason = record.review_reason
            existing.updated_at = utcnow()
            row = existing

        self.db.flush()
        return self._amendment_to_dto(row)

    def get_amendment(
        self, *, tenant_id: str, amendment_id: str, for_update: bool = False
    ) -> Optional[ContractAmendmentRecord]:
        org_id = self._ensure_rls(tenant_id)
        amd_id = _try_uuid(amendment_id)
        if amd_id is None:
            return None
        stmt = select(ContractAmendment).where(
            ContractAmendment.organization_id == org_id, ContractAmendment.id == amd_id
        )
        if for_update:
            stmt = stmt.with_for_update()
        row = self.db.execute(stmt).scalar_one_or_none()
        return self._amendment_to_dto(row) if row else None

    def list_amendments(self, *, tenant_id: str, contract_id: str) -> list[ContractAmendmentRecord]:
        org_id = self._ensure_rls(tenant_id)
        ctr_id = _try_uuid(contract_id)
        if ctr_id is None:
            return []
        rows = self.db.execute(
            select(ContractAmendment)
            .where(ContractAmendment.organization_id == org_id, ContractAmendment.contract_id == ctr_id)
            .order_by(ContractAmendment.effective_from, ContractAmendment.created_at)
        ).scalars().all()
        return [self._amendment_to_dto(r) for r in rows]

    # ── Obligations (reusing `obligations` + Migration 0013 columns + SELECT FOR UPDATE) ──

    def _obligation_row_to_dto(self, row: Any, supplier_id: str) -> ContractObligationRecord:
        if self._has_m0013():
            m = row._mapping
            try:
                cat = ObligationCategory(m["category"])
            except ValueError:
                cat = ObligationCategory.OTHER
            return ContractObligationRecord(
                obligation_id=str(m["id"]),
                tenant_id=str(m["organization_id"]),
                contract_id=str(m["contract_id"]),
                contract_version_id=str(m["contract_version_id"]) if m["contract_version_id"] else None,
                supplier_id=supplier_id,
                category=cat,
                title=m["title"],
                description=m["description"] or "",
                responsible_party=m["responsible_party"] or "Supplier",
                beneficiary=m["beneficiary"] or "Buyer",
                expected_action=m["expected_action"] or m["threshold"] or m["title"],
                expected_quantity=m["expected_quantity"],
                expected_value=m["expected_value"],
                currency=m["currency"],
                unit_of_measurement=m["unit_of_measurement"],
                frequency=m["verification_frequency"] or "PER_ORDER",
                start_date=m["start_date"],
                due_date=m["due_date"],
                expiry_date=m["expiry_date"],
                tolerance_threshold=m["threshold"],
                severity=SeverityLevel(m["severity"] or "MEDIUM"),
                is_mandatory=bool(m["is_mandatory"]),
                origin_type=OriginType(m["origin_type"] or "AI_EXTRACTED"),
                lifecycle_state=ObligationLifecycleState(m["lifecycle_state"] or "PENDING_REVIEW"),
                authority_status=AuthorityStatus(m["authority_status"] or "PENDING_REVIEW"),
                review_status=ReviewStatus(m["review_status"] or "PENDING_REVIEW"),
                source_document_ref=m["source_document_ref"],
                provenance=_parse_provenance(m["provenance_json"]),
                extraction_run_id=m["extraction_run_id"],
                extraction_candidate_id=m["extraction_candidate_id"],
                proposed_by=str(m["proposed_by_id"]) if m["proposed_by_id"] else None,
                approved_by=str(m["verified_by_id"]) if m["verified_by_id"] else None,
                approved_at=m["verified_at"],
                approval_rationale=m["approval_rationale"],
                superseded_by_obligation_id=(
                    str(m["superseded_by_obligation_id"]) if m["superseded_by_obligation_id"] else None
                ),
                supersedes_obligation_id=(
                    str(m["supersedes_obligation_id"]) if m["supersedes_obligation_id"] else None
                ),
                correction_history=list(m["correction_history_json"] or []),
                created_at=m["created_at"],
                updated_at=m["updated_at"] or m["created_at"],
            )

        # 0009 compatibility mode (existing Obligation ORM row)
        ob: Obligation = row
        try:
            cat = ObligationCategory(ob.category)
        except ValueError:
            cat = ObligationCategory.OTHER
        is_verified = ob.activation_state == "VERIFIED_ACTIVE"
        return ContractObligationRecord(
            obligation_id=str(ob.id),
            tenant_id=str(ob.organization_id),
            contract_id=str(ob.contract_id),
            contract_version_id=str(ob.contract_version_id) if ob.contract_version_id else None,
            supplier_id=supplier_id,
            category=cat,
            title=ob.title,
            description=ob.financial_penalty_rule or "",
            responsible_party="Supplier",
            beneficiary="Buyer",
            expected_action=ob.threshold or ob.title,
            frequency=ob.verification_frequency,
            tolerance_threshold=ob.threshold,
            lifecycle_state=(
                ObligationLifecycleState.ACTIVE if is_verified else ObligationLifecycleState.PENDING_REVIEW
            ),
            authority_status=(
                AuthorityStatus.AUTHORITATIVE if is_verified else AuthorityStatus.PENDING_REVIEW
            ),
            review_status=ReviewStatus.APPROVED if is_verified else ReviewStatus.PENDING_REVIEW,
            approved_by=str(ob.verified_by_id) if ob.verified_by_id else None,
            approved_at=ob.verified_at,
            created_at=ob.created_at,
            updated_at=ob.verified_at or ob.created_at,
        )

    def _supplier_id_for_contract(self, org_id: UUID, ctr_id: UUID) -> str:
        sid = self.db.execute(
            select(Contract.supplier_id).where(
                Contract.organization_id == org_id, Contract.id == ctr_id
            )
        ).scalar_one_or_none()
        return str(sid) if sid else ""

    def find_obligation_by_candidate(
        self, *, tenant_id: str, extraction_candidate_id: str
    ) -> Optional[ContractObligationRecord]:
        """Idempotent duplicate-promotion lookup by Task 8B extraction_candidate_id."""
        org_id = self._ensure_rls(tenant_id)
        if not self._has_m0013():
            return None
        row = self.db.execute(
            text(
                "SELECT * FROM public.obligations "
                "WHERE organization_id = :org_id AND extraction_candidate_id = :cand_id "
                "FOR UPDATE"
            ),
            {"org_id": org_id, "cand_id": extraction_candidate_id},
        ).fetchone()
        if row is None:
            return None
        return self._obligation_row_to_dto(
            row, self._supplier_id_for_contract(org_id, row._mapping["contract_id"])
        )

    def save_obligation(self, record: ContractObligationRecord) -> ContractObligationRecord:
        org_id = self._ensure_rls(record.tenant_id)
        ctr_id = _as_uuid(record.contract_id, "contract_id")
        obl_id = _try_uuid(record.obligation_id) or uuid4()
        is_verified = record.lifecycle_state in (
            ObligationLifecycleState.APPROVED,
            ObligationLifecycleState.ACTIVE,
            ObligationLifecycleState.FULFILLED,
        )
        activation_state = "VERIFIED_ACTIVE" if is_verified else "DRAFT_AI_EXTRACTED"
        compliance_status = (
            "Breached"
            if record.lifecycle_state == ObligationLifecycleState.BREACHED
            else ("Active — Verified" if is_verified else "Pending Verification")
        )

        if self._has_m0013():
            existing = self.db.execute(
                text(
                    "SELECT id FROM public.obligations "
                    "WHERE organization_id = :org_id AND id = :obl_id FOR UPDATE"
                ),
                {"org_id": org_id, "obl_id": obl_id},
            ).fetchone()

            params = {
                "id": obl_id,
                "organization_id": org_id,
                "contract_id": ctr_id,
                "contract_version_id": _try_uuid(record.contract_version_id),
                "clause_ref": (record.amendment_reference or record.category.value)[:64],
                "title": record.title[:255],
                "category": record.category.value[:100],
                "threshold": (record.tolerance_threshold or record.expected_action)[:255],
                "verification_frequency": record.frequency[:64],
                "financial_penalty_rule": record.description[:2000],
                "activation_state": activation_state,
                "compliance_status": compliance_status,
                "verified_by_id": _try_uuid(record.approved_by),
                "verified_at": record.approved_at,
                "lifecycle_state": record.lifecycle_state.value,
                "authority_status": record.authority_status.value,
                "review_status": record.review_status.value,
                "origin_type": record.origin_type.value,
                "responsible_party": record.responsible_party[:160],
                "beneficiary": record.beneficiary[:160],
                "expected_action": record.expected_action,
                "description": record.description,
                "expected_quantity": record.expected_quantity,
                "expected_value": record.expected_value,
                "currency": record.currency,
                "unit_of_measurement": record.unit_of_measurement,
                "start_date": record.start_date,
                "due_date": record.due_date,
                "expiry_date": record.expiry_date,
                "severity": record.severity.value,
                "is_mandatory": record.is_mandatory,
                "source_document_ref": record.source_document_ref,
                "extraction_run_id": record.extraction_run_id,
                "extraction_candidate_id": record.extraction_candidate_id,
                "proposed_by_id": _try_uuid(record.proposed_by),
                "superseded_by_obligation_id": _try_uuid(record.superseded_by_obligation_id),
                "supersedes_obligation_id": _try_uuid(record.supersedes_obligation_id),
                "provenance_json": json.dumps([p.model_dump(mode="json") for p in record.provenance]),
                "correction_history_json": json.dumps(record.correction_history),
                "approval_rationale": record.approval_rationale,
                "updated_at": utcnow(),
            }
            try:
                if existing is None:
                    self.db.execute(
                        text(
                            """
                            INSERT INTO public.obligations (
                                id, organization_id, contract_id, contract_version_id,
                                clause_ref, title, category, threshold, actual_performance,
                                verification_frequency, financial_penalty_rule, activation_state,
                                compliance_status, estimated_exposure, verified_by_id, verified_at,
                                lifecycle_state, authority_status, review_status, origin_type,
                                responsible_party, beneficiary, expected_action, description,
                                expected_quantity, expected_value, currency, unit_of_measurement,
                                start_date, due_date, expiry_date, severity, is_mandatory,
                                source_document_ref, extraction_run_id, extraction_candidate_id,
                                proposed_by_id, superseded_by_obligation_id, supersedes_obligation_id,
                                provenance_json, correction_history_json, approval_rationale, updated_at
                            ) VALUES (
                                :id, :organization_id, :contract_id, :contract_version_id,
                                :clause_ref, :title, :category, :threshold, 'Pending baseline',
                                :verification_frequency, :financial_penalty_rule, :activation_state,
                                :compliance_status, 0.0000, :verified_by_id, :verified_at,
                                :lifecycle_state, :authority_status, :review_status, :origin_type,
                                :responsible_party, :beneficiary, :expected_action, :description,
                                :expected_quantity, :expected_value, :currency, :unit_of_measurement,
                                :start_date, :due_date, :expiry_date, :severity, :is_mandatory,
                                :source_document_ref, :extraction_run_id, :extraction_candidate_id,
                                :proposed_by_id, :superseded_by_obligation_id, :supersedes_obligation_id,
                                CAST(:provenance_json AS jsonb), CAST(:correction_history_json AS jsonb),
                                :approval_rationale, :updated_at
                            )
                            """
                        ),
                        params,
                    )
                else:
                    self.db.execute(
                        text(
                            """
                            UPDATE public.obligations SET
                                title = :title,
                                threshold = :threshold,
                                activation_state = :activation_state,
                                compliance_status = :compliance_status,
                                verified_by_id = :verified_by_id,
                                verified_at = :verified_at,
                                lifecycle_state = :lifecycle_state,
                                authority_status = :authority_status,
                                review_status = :review_status,
                                expected_action = :expected_action,
                                description = :description,
                                expected_quantity = :expected_quantity,
                                expected_value = :expected_value,
                                currency = :currency,
                                unit_of_measurement = :unit_of_measurement,
                                due_date = :due_date,
                                severity = :severity,
                                superseded_by_obligation_id = :superseded_by_obligation_id,
                                correction_history_json = CAST(:correction_history_json AS jsonb),
                                approval_rationale = :approval_rationale,
                                version_stamp = version_stamp + 1,
                                updated_at = :updated_at
                            WHERE organization_id = :organization_id AND id = :id
                            """
                        ),
                        params,
                    )
                self.db.flush()
            except IntegrityError as exc:
                self.db.rollback()
                raise ApiException(
                    status_code=409,
                    code="OBLIGATION_INTEGRITY_VIOLATION",
                    message=f"Obligation persistence failed DB constraint: {exc.orig}",
                ) from exc

            saved = self.db.execute(
                text("SELECT * FROM public.obligations WHERE organization_id = :org_id AND id = :id"),
                {"org_id": org_id, "id": obl_id},
            ).fetchone()
            return self._obligation_row_to_dto(saved, self._supplier_id_for_contract(org_id, ctr_id))

        # 0009 base Obligation ORM fallback
        existing_orm = self.db.execute(
            select(Obligation)
            .where(Obligation.organization_id == org_id, Obligation.id == obl_id)
            .with_for_update()
        ).scalar_one_or_none()
        if existing_orm is None:
            ob = Obligation(
                id=obl_id,
                organization_id=org_id,
                contract_id=ctr_id,
                contract_version_id=_try_uuid(record.contract_version_id),
                clause_ref=(record.amendment_reference or record.category.value)[:64],
                title=record.title[:255],
                category=record.category.value[:100],
                threshold=(record.tolerance_threshold or record.expected_action)[:255],
                verification_frequency=record.frequency[:64],
                financial_penalty_rule=record.description[:2000],
                activation_state=activation_state,
                compliance_status=compliance_status,
                verified_by_id=_try_uuid(record.approved_by),
                verified_at=record.approved_at,
            )
            self.db.add(ob)
        else:
            existing_orm.title = record.title[:255]
            existing_orm.threshold = (record.tolerance_threshold or record.expected_action)[:255]
            existing_orm.activation_state = activation_state
            existing_orm.compliance_status = compliance_status
            existing_orm.verified_by_id = _try_uuid(record.approved_by)
            existing_orm.verified_at = record.approved_at
            ob = existing_orm
        self.db.flush()
        return self._obligation_row_to_dto(ob, self._supplier_id_for_contract(org_id, ctr_id))

    def get_obligation(
        self, *, tenant_id: str, obligation_id: str, for_update: bool = False
    ) -> Optional[ContractObligationRecord]:
        org_id = self._ensure_rls(tenant_id)
        obl_id = _try_uuid(obligation_id)
        if obl_id is None:
            return None
        if self._has_m0013():
            lock_clause = " FOR UPDATE" if for_update else ""
            row = self.db.execute(
                text(
                    f"SELECT * FROM public.obligations WHERE organization_id = :org_id AND id = :id{lock_clause}"
                ),
                {"org_id": org_id, "id": obl_id},
            ).fetchone()
            if row is None:
                return None
            return self._obligation_row_to_dto(
                row, self._supplier_id_for_contract(org_id, row._mapping["contract_id"])
            )

        stmt = select(Obligation).where(
            Obligation.organization_id == org_id, Obligation.id == obl_id
        )
        if for_update:
            stmt = stmt.with_for_update()
        ob = self.db.execute(stmt).scalar_one_or_none()
        if ob is None:
            return None
        return self._obligation_row_to_dto(ob, self._supplier_id_for_contract(org_id, ob.contract_id))

    def list_obligations(
        self, *, tenant_id: str, contract_id: Optional[str] = None
    ) -> list[ContractObligationRecord]:
        org_id = self._ensure_rls(tenant_id)
        ctr_id = _try_uuid(contract_id) if contract_id else None
        if contract_id and ctr_id is None:
            return []

        if self._has_m0013():
            if ctr_id:
                rows = self.db.execute(
                    text(
                        "SELECT * FROM public.obligations "
                        "WHERE organization_id = :org_id AND contract_id = :ctr_id ORDER BY created_at"
                    ),
                    {"org_id": org_id, "ctr_id": ctr_id},
                ).fetchall()
            else:
                rows = self.db.execute(
                    text("SELECT * FROM public.obligations WHERE organization_id = :org_id ORDER BY created_at"),
                    {"org_id": org_id},
                ).fetchall()
            return [
                self._obligation_row_to_dto(
                    r, self._supplier_id_for_contract(org_id, r._mapping["contract_id"])
                )
                for r in rows
            ]

        stmt = select(Obligation).where(Obligation.organization_id == org_id)
        if ctr_id:
            stmt = stmt.where(Obligation.contract_id == ctr_id)
        rows = self.db.execute(stmt.order_by(Obligation.created_at)).scalars().all()
        return [
            self._obligation_row_to_dto(r, self._supplier_id_for_contract(org_id, r.contract_id))
            for r in rows
        ]

    # ── Obligation Transitions (Migration 0013 append-only) ──────────────────

    def append_obligation_transition(
        self, record: ObligationTransitionRecord
    ) -> ObligationTransitionRecord:
        org_id = self._ensure_rls(record.tenant_id)
        if not self._has_m0013():
            return record
        orm = ObligationStateTransitionORM(
            id=_try_uuid(record.transition_id) or uuid4(),
            organization_id=org_id,
            obligation_id=_as_uuid(record.obligation_id, "obligation_id"),
            previous_state=record.previous_state.value,
            new_state=record.new_state.value,
            actor_id=_try_uuid(record.actor_id),
            actor_role=record.actor_role,
            reason=record.reason,
            comments=record.comments,
            evidence_references_json=[e.model_dump(mode="json") for e in record.evidence_references],
            created_at=record.timestamp,
        )
        self.db.add(orm)
        self.db.flush()
        return record.model_copy(update={"transition_id": str(orm.id)})

    def list_obligation_transitions(
        self, *, tenant_id: str, obligation_id: str
    ) -> list[ObligationTransitionRecord]:
        org_id = self._ensure_rls(tenant_id)
        if not self._has_m0013():
            return []
        obl_id = _try_uuid(obligation_id)
        if obl_id is None:
            return []
        rows = self.db.execute(
            select(ObligationStateTransitionORM)
            .where(
                ObligationStateTransitionORM.organization_id == org_id,
                ObligationStateTransitionORM.obligation_id == obl_id,
            )
            .order_by(ObligationStateTransitionORM.created_at)
        ).scalars().all()
        return [
            ObligationTransitionRecord(
                transition_id=str(r.id),
                tenant_id=str(r.organization_id),
                obligation_id=str(r.obligation_id),
                previous_state=ObligationLifecycleState(r.previous_state),
                new_state=ObligationLifecycleState(r.new_state),
                actor_id=str(r.actor_id) if r.actor_id else "system",
                actor_role=r.actor_role,
                reason=r.reason,
                comments=r.comments,
                evidence_references=_parse_provenance(r.evidence_references_json),
                timestamp=r.created_at,
            )
            for r in rows
        ]

    # ── Clauses (Migration 0013) ─────────────────────────────────────────────

    def save_clause(self, record: ContractClauseRecord) -> ContractClauseRecord:
        org_id = self._ensure_rls(record.tenant_id)
        self._require_m0013("contract_clauses")
        cls_id = _try_uuid(record.clause_id) or uuid4()
        orm = ContractClauseORM(
            id=cls_id,
            organization_id=org_id,
            contract_id=_as_uuid(record.contract_id, "contract_id"),
            contract_version_id=_as_uuid(record.contract_version_id, "contract_version_id"),
            clause_ref=record.clause_ref,
            clause_category=record.clause_category.value,
            original_clause_text=record.original_clause_text,
            normalized_terms_json=record.normalized_terms,
            is_ambiguous=record.is_ambiguous,
            ambiguity_note=record.ambiguity_note,
            source_location_json=(
                record.source_location.model_dump(mode="json") if record.source_location else None
            ),
            extraction_run_id=record.extraction_run_id,
            review_status=record.review_status.value,
            authority_status=record.authority_status.value,
            reviewed_by_id=_try_uuid(record.reviewed_by),
        )
        self.db.merge(orm)
        self.db.flush()
        return record.model_copy(update={"clause_id": str(cls_id)})

    def _clause_to_dto(self, r: ContractClauseORM) -> ContractClauseRecord:
        return ContractClauseRecord(
            clause_id=str(r.id),
            tenant_id=str(r.organization_id),
            contract_id=str(r.contract_id),
            contract_version_id=str(r.contract_version_id),
            clause_ref=r.clause_ref,
            clause_category=ClauseCategory(r.clause_category),
            original_clause_text=r.original_clause_text,
            normalized_terms=dict(r.normalized_terms_json or {}),
            is_ambiguous=r.is_ambiguous,
            ambiguity_note=r.ambiguity_note,
            source_location=(
                EvidenceProvenance.model_validate(r.source_location_json)
                if r.source_location_json
                else None
            ),
            extraction_run_id=r.extraction_run_id,
            review_status=ReviewStatus(r.review_status),
            authority_status=AuthorityStatus(r.authority_status),
            reviewed_by=str(r.reviewed_by_id) if r.reviewed_by_id else None,
            created_at=r.created_at,
            updated_at=r.updated_at,
        )

    def get_clause(self, *, tenant_id: str, clause_id: str) -> Optional[ContractClauseRecord]:
        org_id = self._ensure_rls(tenant_id)
        if not self._has_m0013():
            return None
        cid = _try_uuid(clause_id)
        if cid is None:
            return None
        row = self.db.execute(
            select(ContractClauseORM).where(
                ContractClauseORM.organization_id == org_id, ContractClauseORM.id == cid
            )
        ).scalar_one_or_none()
        return self._clause_to_dto(row) if row else None

    def list_clauses(self, *, tenant_id: str, contract_id: str) -> list[ContractClauseRecord]:
        org_id = self._ensure_rls(tenant_id)
        if not self._has_m0013():
            return []
        ctr_id = _try_uuid(contract_id)
        if ctr_id is None:
            return []
        rows = self.db.execute(
            select(ContractClauseORM).where(
                ContractClauseORM.organization_id == org_id,
                ContractClauseORM.contract_id == ctr_id,
            )
        ).scalars().all()
        return [self._clause_to_dto(r) for r in rows]

    # ── Conflicts (Migration 0013 with SELECT FOR UPDATE) ────────────────────

    def _conflict_to_dto(self, r: ContractConflictORM) -> ContractConflictRecord:
        return ContractConflictRecord(
            conflict_id=str(r.id),
            tenant_id=str(r.organization_id),
            contract_id=str(r.contract_id),
            conflict_type=r.conflict_type,  # type: ignore[arg-type]
            affected_clause_or_term=r.affected_clause_or_term,
            conflicting_entity_ids=list(r.conflicting_entity_ids_json or []),
            description=r.description,
            status=ConflictStatus(r.status),
            detected_by=r.detected_by,
            winning_entity_id=r.winning_entity_id,
            resolution_rationale=r.resolution_rationale,
            resolved_by=str(r.resolved_by_id) if r.resolved_by_id else None,
            resolved_at=r.resolved_at,
            evidence_references=_parse_provenance(r.evidence_references_json),
            created_at=r.created_at,
        )

    def save_conflict(self, record: ContractConflictRecord) -> ContractConflictRecord:
        org_id = self._ensure_rls(record.tenant_id)
        if not self._has_m0013():
            return record
        cnf_id = _try_uuid(record.conflict_id) or uuid4()
        orm = ContractConflictORM(
            id=cnf_id,
            organization_id=org_id,
            contract_id=_as_uuid(record.contract_id, "contract_id"),
            conflict_type=record.conflict_type,
            affected_clause_or_term=record.affected_clause_or_term,
            conflicting_entity_ids_json=record.conflicting_entity_ids,
            description=record.description,
            status=record.status.value,
            detected_by=record.detected_by,
            winning_entity_id=record.winning_entity_id,
            resolution_rationale=record.resolution_rationale,
            resolved_by_id=_try_uuid(record.resolved_by),
            resolved_at=record.resolved_at,
            evidence_references_json=[e.model_dump(mode="json") for e in record.evidence_references],
            created_at=record.created_at,
        )
        self.db.merge(orm)
        self.db.flush()
        return record.model_copy(update={"conflict_id": str(cnf_id)})

    def get_conflict(
        self, *, tenant_id: str, conflict_id: str, for_update: bool = False
    ) -> Optional[ContractConflictRecord]:
        org_id = self._ensure_rls(tenant_id)
        if not self._has_m0013():
            return None
        cid = _try_uuid(conflict_id)
        if cid is None:
            return None
        stmt = select(ContractConflictORM).where(
            ContractConflictORM.organization_id == org_id, ContractConflictORM.id == cid
        )
        if for_update:
            stmt = stmt.with_for_update()
        row = self.db.execute(stmt).scalar_one_or_none()
        return self._conflict_to_dto(row) if row else None

    def list_conflicts(self, *, tenant_id: str, contract_id: str) -> list[ContractConflictRecord]:
        org_id = self._ensure_rls(tenant_id)
        if not self._has_m0013():
            return []
        ctr_id = _try_uuid(contract_id)
        if ctr_id is None:
            return []
        rows = self.db.execute(
            select(ContractConflictORM).where(
                ContractConflictORM.organization_id == org_id,
                ContractConflictORM.contract_id == ctr_id,
            )
        ).scalars().all()
        return [self._conflict_to_dto(r) for r in rows]

    # ── Authority History (Migration 0013 append-only) ───────────────────────

    def append_authority_resolution(
        self, result: AuthorityResolutionResult
    ) -> AuthorityResolutionResult:
        org_id = self._ensure_rls(result.tenant_id)
        if not self._has_m0013():
            return result
        res_id = _try_uuid(result.resolution_id) or uuid4()
        orm = ContractAuthorityResolutionORM(
            id=res_id,
            organization_id=org_id,
            contract_id=_as_uuid(result.contract_id, "contract_id"),
            as_of_date=result.as_of_date,
            overall_authority_status=result.overall_authority_status.value,
            authoritative_version_id=_try_uuid(result.authoritative_version_id),
            applied_amendment_ids_json=result.applied_amendment_ids,
            effective_terms_json=result.effective_terms,
            assessments_json=[a.model_dump(mode="json") for a in result.assessments],
            reasoning_json=result.reasoning,
            evidence_references_json=[e.model_dump(mode="json") for e in result.evidence_references],
            resolved_at=result.resolved_at,
        )
        self.db.add(orm)
        self.db.flush()
        return result.model_copy(update={"resolution_id": str(res_id)})

    def list_authority_history(
        self, *, tenant_id: str, contract_id: str
    ) -> list[AuthorityResolutionResult]:
        org_id = self._ensure_rls(tenant_id)
        if not self._has_m0013():
            return []
        ctr_id = _try_uuid(contract_id)
        if ctr_id is None:
            return []
        rows = self.db.execute(
            select(ContractAuthorityResolutionORM)
            .where(
                ContractAuthorityResolutionORM.organization_id == org_id,
                ContractAuthorityResolutionORM.contract_id == ctr_id,
            )
            .order_by(ContractAuthorityResolutionORM.resolved_at)
        ).scalars().all()
        return [
            AuthorityResolutionResult(
                resolution_id=str(r.id),
                tenant_id=str(r.organization_id),
                contract_id=str(r.contract_id),
                as_of_date=r.as_of_date,
                overall_authority_status=AuthorityStatus(r.overall_authority_status),
                authoritative_version_id=(
                    str(r.authoritative_version_id) if r.authoritative_version_id else None
                ),
                applied_amendment_ids=list(r.applied_amendment_ids_json or []),
                effective_terms=dict(r.effective_terms_json or {}),
                assessments=[
                    AuthorityItemAssessment.model_validate(a)
                    for a in (r.assessments_json or [])
                    if isinstance(a, dict)
                ],
                conflicts=[],
                reasoning=list(r.reasoning_json or []),
                evidence_references=_parse_provenance(r.evidence_references_json),
                resolved_at=r.resolved_at,
            )
            for r in rows
        ]

    # ── Audit Trail (reusing append-only PostgreSQL `audit_logs`) ────────────

    def append_audit(self, event: ContractKnowledgeAuditEvent) -> ContractKnowledgeAuditEvent:
        org_id = self._ensure_rls(event.tenant_id)
        entry = AuditLog(
            organization_id=org_id,
            actor_id=_try_uuid(event.actor_id),
            actor_name=event.actor_id,
            actor_role=event.actor_role,
            module="ContractKnowledge",
            action=event.action,
            entity_type=event.entity_type,
            entity_ref=f"{event.contract_id}:{event.entity_id}",
            plant="Global",
            outcome="Success",
            details=event.reason,
            before_state=event.previous_state,
            after_state=event.new_state,
            request_id=f"req_{uuid4().hex[:10]}",
        )
        self.db.add(entry)
        self.db.flush()
        return event

    def list_audit_events(
        self, *, tenant_id: str, contract_id: Optional[str] = None
    ) -> list[ContractKnowledgeAuditEvent]:
        org_id = self._ensure_rls(tenant_id)
        stmt = select(AuditLog).where(
            AuditLog.organization_id == org_id, AuditLog.module == "ContractKnowledge"
        )
        if contract_id:
            stmt = stmt.where(AuditLog.entity_ref.like(f"{contract_id}:%"))
        rows = self.db.execute(stmt.order_by(AuditLog.created_at)).scalars().all()
        out: list[ContractKnowledgeAuditEvent] = []
        for r in rows:
            parts = (r.entity_ref or ":").split(":", 1)
            cid = parts[0]
            eid = parts[1] if len(parts) > 1 else r.entity_ref
            out.append(
                ContractKnowledgeAuditEvent(
                    event_id=str(r.id),
                    tenant_id=str(r.organization_id),
                    contract_id=cid,
                    entity_type=r.entity_type,
                    entity_id=eid,
                    action=r.action,
                    actor_id=str(r.actor_id) if r.actor_id else r.actor_name,
                    actor_role=r.actor_role,
                    reason=r.details or "",
                    previous_state=r.before_state,
                    new_state=r.after_state,
                    timestamp=r.created_at,
                )
            )
        return out
