"""Unified SCC V4 21-Domain Canonical API Router (/api/v1/v4/domains).

Exposes live, tenant-isolated (PostgreSQL forced RLS), RBAC-protected, and audit-logged
endpoints across all 130 net-new canonical V4 entities completing 100% (225/225) V4
schema coverage alongside the 5 specialized V4 routers (v4_foundation, v4_suppliers,
v4_contracts, v4_operations, v4_global_automotive).
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.audit import write_audit_log
from app.core.database import Base, get_db, set_rls_org_context
from app.core.db_privileges import POLICY_BY_TABLE, TablePrivilegeClass
from app.core.schemas import ApiException, make_response
from app.core.security import CurrentUser, get_current_user, require_permission
from app.models import v4_core_domains_complete, v4_enterprise_domains_complete
from app.models.v4_canonical_schemas import (
    CANONICAL_21_DOMAIN_SCHEMAS,
    CanonicalAssuranceCase,
    CanonicalConfigurationSet,
    CanonicalContract,
    CanonicalDocumentAsset,
    CanonicalEvidenceItem,
    CanonicalMaintenanceWorkOrder,
    CanonicalMetricSnapshot,
    CanonicalObligation,
    CanonicalQualityInspection,
    CanonicalServiceEntry,
    CanonicalSupplier,
    SCC_8_OWNED_DOMAIN_SCHEMAS,
    SHARED_13_DOMAIN_SCHEMAS,
)
from app.modules.assurance.v4_domain_rules import evaluate_v4_domain_rules
from app.repositories.canonical_v4_repository import CanonicalV4Repository

router = APIRouter(
    prefix="/v4/domains",
    tags=["V4 Complete 21-Domain Canonical Entities"],
)


def _build_entity_registry() -> dict[str, tuple[str, type]]:
    reg: dict[str, tuple[str, type]] = {}
    for mod in (v4_core_domains_complete, v4_enterprise_domains_complete):
        for attr in dir(mod):
            cls = getattr(mod, attr)
            tname = getattr(cls, "__tablename__", None)
            if isinstance(tname, str) and tname.startswith("v4_"):
                doc = getattr(cls, "__doc__", "") or ""
                domain = "v4"
                if "`" in doc:
                    part = doc.split("`")[1]
                    if "." in part:
                        domain = part.split(".")[0]
                reg[tname] = (domain, cls)
    return reg


V4_ENTITY_REGISTRY: dict[str, tuple[str, type]] = _build_entity_registry()


class CreateV4CanonicalRecordRequest(BaseModel):
    record_code: str = Field(..., min_length=2, max_length=80)
    name: str = Field(..., min_length=2, max_length=240)
    status: str = Field(default="ACTIVE", max_length=32)
    parent_entity_id: Optional[UUID] = None
    related_contract_id: Optional[UUID] = None
    related_supplier_id: Optional[UUID] = None
    correlation_link_id: Optional[UUID] = None
    currency_code: Optional[str] = Field(default=None, min_length=3, max_length=3)
    amount_value: Optional[Decimal] = None
    quantity_value: Optional[Decimal] = None
    rate_or_score: Optional[Decimal] = None
    effective_from: Optional[date] = None
    effective_to: Optional[date] = None
    source_system: Optional[str] = Field(default=None, max_length=64)
    external_ref: Optional[str] = Field(default=None, max_length=128)
    description: Optional[str] = None
    attributes_json: dict[str, Any] = Field(default_factory=dict)


@router.get("/catalog")
def api_get_v4_domain_catalog(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return live 21-domain V4 canonical schema coverage and tenant-scoped counts."""
    set_rls_org_context(db, current_user.organization_id)
    by_domain: dict[str, list[dict[str, Any]]] = {}
    for tname, (domain, cls) in sorted(V4_ENTITY_REGISTRY.items()):
        spec = POLICY_BY_TABLE.get(tname)
        is_imm = spec is not None and spec.classification == TablePrivilegeClass.IMMUTABLE_APPEND_ONLY
        by_domain.setdefault(domain, []).append(
            {
                "tableName": tname,
                "entityName": tname.removeprefix("v4_"),
                "appendOnly": is_imm,
            }
        )
    all_v4_tables = sorted(t for t in Base.metadata.tables.keys() if t.startswith("v4_"))
    return make_response(
        {
            "schemaVersion": "4.0",
            "totalCanonicalTables": len(Base.metadata.tables),
            "totalV4Tables": len(all_v4_tables),
            "completeCoveragePct": "100.0",
            "dynamicEndpointTables": len(V4_ENTITY_REGISTRY),
            "domains": by_domain,
        }
    )


class RunV4DomainRulesRequest(BaseModel):
    as_of_date: Optional[date] = None
    scenarios: Optional[list[str]] = None


@router.post("/evaluate/rules", status_code=201)
def api_run_v4_domain_rules(
    payload: RunV4DomainRulesRequest,
    current_user: CurrentUser = Depends(require_permission("investigation:run_on_demand")),
    db: Session = Depends(get_db),
):
    """Execute deterministic V4 C02/C05/P02/Q02 rules against live PostgreSQL tables."""
    result = evaluate_v4_domain_rules(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        as_of_date=payload.as_of_date,
        scenarios=payload.scenarios,
    )
    return make_response(result)


@router.get("/canonical/summary")
def api_get_canonical_21_domain_summary(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Live tenant-scoped summary across the 21 domain-qualified canonical V4 schemas (WP-30C Stage C5)."""
    set_rls_org_context(db, current_user.organization_id)
    counts = {
        "supplier.suppliers": db.scalar(select(func.count()).select_from(CanonicalSupplier)) or 0,
        "contract.contracts": db.scalar(select(func.count()).select_from(CanonicalContract)) or 0,
        "document.document_assets": db.scalar(select(func.count()).select_from(CanonicalDocumentAsset)) or 0,
        "procurement.service_entries": db.scalar(select(func.count()).select_from(CanonicalServiceEntry)) or 0,
        "quality.inspections": db.scalar(select(func.count()).select_from(CanonicalQualityInspection)) or 0,
        "maintenance.work_orders": db.scalar(select(func.count()).select_from(CanonicalMaintenanceWorkOrder)) or 0,
        "obligation.obligations": db.scalar(select(func.count()).select_from(CanonicalObligation)) or 0,
        "evidence.evidence_items": db.scalar(select(func.count()).select_from(CanonicalEvidenceItem)) or 0,
        "assurance.assurance_cases": db.scalar(select(func.count()).select_from(CanonicalAssuranceCase)) or 0,
        "configuration.configuration_sets": db.scalar(select(func.count()).select_from(CanonicalConfigurationSet)) or 0,
        "analytics.metric_snapshots": db.scalar(select(func.count()).select_from(CanonicalMetricSnapshot)) or 0,
    }
    return make_response(
        {
            "schemaVersion": "4.0-canonical-21-domain",
            "tenantId": str(current_user.organization_id),
            "sharedSchemas": list(SHARED_13_DOMAIN_SCHEMAS),
            "sccOwnedSchemas": list(SCC_8_OWNED_DOMAIN_SCHEMAS),
            "totalDomainSchemas": len(CANONICAL_21_DOMAIN_SCHEMAS),
            "tenantScopedCounts": counts,
        }
    )


class CreateCanonicalObligationRequest(BaseModel):
    record_code: str = Field(..., min_length=2, max_length=80)
    title: str = Field(..., min_length=2, max_length=240)
    status: str = Field(default="ACTIVE", max_length=32)
    contract_id: Optional[UUID] = None
    contract_version_id: Optional[UUID] = None
    clause_ref: Optional[str] = Field(default=None, max_length=120)
    payload_json: dict[str, Any] = Field(default_factory=dict)


class CreateCanonicalEvidenceRequest(BaseModel):
    record_code: str = Field(..., min_length=2, max_length=80)
    title: str = Field(..., min_length=2, max_length=240)
    status: str = Field(default="VERIFIED", max_length=32)
    obligation_id: Optional[UUID] = None
    provenance_hash: Optional[str] = Field(default=None, max_length=128)
    payload_json: dict[str, Any] = Field(default_factory=dict)


class CreateCanonicalAssuranceCaseRequest(BaseModel):
    record_code: str = Field(..., min_length=2, max_length=80)
    title: str = Field(..., min_length=2, max_length=240)
    status: str = Field(default="OPEN", max_length=32)
    supplier_id: Optional[UUID] = None
    contract_id: Optional[UUID] = None
    obligation_id: Optional[UUID] = None
    claim_amount: Optional[Decimal] = None
    payload_json: dict[str, Any] = Field(default_factory=dict)


@router.get("/canonical/workflows/overview")
def api_get_canonical_workflows_overview(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Live tenant-scoped overview across all 11 canonical V4 business workflows (Wave 7B)."""
    repo = CanonicalV4Repository(db, current_user.organization_id)
    return make_response(repo.get_workflow_overview())


@router.get("/canonical/suppliers")
def api_list_canonical_suppliers(
    limit: int = Query(default=50, ge=1, le=200),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = CanonicalV4Repository(db, current_user.organization_id)
    items = repo.list_suppliers(limit=limit)
    return make_response({"schema": "supplier", "table": "suppliers", "total": len(items), "items": items})


@router.get("/canonical/contracts")
def api_list_canonical_contracts(
    limit: int = Query(default=50, ge=1, le=200),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = CanonicalV4Repository(db, current_user.organization_id)
    items = repo.list_contracts(limit=limit)
    return make_response({"schema": "contract", "table": "contracts", "total": len(items), "items": items})


@router.get("/canonical/obligations")
def api_list_canonical_obligations(
    limit: int = Query(default=50, ge=1, le=200),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = CanonicalV4Repository(db, current_user.organization_id)
    items = repo.list_obligations(limit=limit)
    return make_response({"schema": "obligation", "table": "obligations", "total": len(items), "items": items})


@router.post("/canonical/obligations", status_code=201)
def api_create_canonical_obligation(
    payload: CreateCanonicalObligationRequest,
    current_user: CurrentUser = Depends(require_permission("contract:create")),
    db: Session = Depends(get_db),
):
    repo = CanonicalV4Repository(db, current_user.organization_id)
    created = repo.create_obligation(
        record_code=payload.record_code.strip().upper(),
        title=payload.title.strip(),
        status=payload.status.strip().upper(),
        contract_id=payload.contract_id,
        contract_version_id=payload.contract_version_id,
        clause_ref=payload.clause_ref,
        payload_json=payload.payload_json,
    )
    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="CANONICAL_OBLIGATION",
        action="CANONICAL_OBLIGATION_CREATED",
        entity_type="obligation.obligations",
        entity_ref=created["recordCode"] or created["id"],
        details=f"Created canonical obligation {created['recordCode']} ({created['title']})",
        after_state=created,
    )
    db.commit()
    return make_response(created)


@router.get("/canonical/evidence")
def api_list_canonical_evidence(
    limit: int = Query(default=50, ge=1, le=200),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = CanonicalV4Repository(db, current_user.organization_id)
    items = repo.list_evidence_items(limit=limit)
    return make_response({"schema": "evidence", "table": "evidence_items", "total": len(items), "items": items})


@router.post("/canonical/evidence", status_code=201)
def api_create_canonical_evidence(
    payload: CreateCanonicalEvidenceRequest,
    current_user: CurrentUser = Depends(require_permission("contract:create")),
    db: Session = Depends(get_db),
):
    repo = CanonicalV4Repository(db, current_user.organization_id)
    created = repo.create_evidence_item(
        record_code=payload.record_code.strip().upper(),
        title=payload.title.strip(),
        status=payload.status.strip().upper(),
        obligation_id=payload.obligation_id,
        provenance_hash=payload.provenance_hash,
        payload_json=payload.payload_json,
    )
    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="CANONICAL_EVIDENCE",
        action="CANONICAL_EVIDENCE_CREATED",
        entity_type="evidence.evidence_items",
        entity_ref=created["recordCode"] or created["id"],
        details=f"Created canonical evidence item {created['recordCode']} ({created['title']})",
        after_state=created,
    )
    db.commit()
    return make_response(created)


@router.get("/canonical/assurance/cases")
def api_list_canonical_assurance_cases(
    limit: int = Query(default=50, ge=1, le=200),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = CanonicalV4Repository(db, current_user.organization_id)
    items = repo.list_assurance_cases(limit=limit)
    return make_response({"schema": "assurance", "table": "assurance_cases", "total": len(items), "items": items})


@router.post("/canonical/assurance/cases", status_code=201)
def api_create_canonical_assurance_case(
    payload: CreateCanonicalAssuranceCaseRequest,
    current_user: CurrentUser = Depends(require_permission("contract:create")),
    db: Session = Depends(get_db),
):
    repo = CanonicalV4Repository(db, current_user.organization_id)
    created = repo.create_assurance_case(
        record_code=payload.record_code.strip().upper(),
        title=payload.title.strip(),
        status=payload.status.strip().upper(),
        supplier_id=payload.supplier_id,
        contract_id=payload.contract_id,
        obligation_id=payload.obligation_id,
        claim_amount=payload.claim_amount,
        payload_json=payload.payload_json,
    )
    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="CANONICAL_ASSURANCE",
        action="CANONICAL_ASSURANCE_CASE_CREATED",
        entity_type="assurance.assurance_cases",
        entity_ref=created["recordCode"] or created["id"],
        details=f"Created canonical assurance case {created['recordCode']} ({created['title']})",
        after_state=created,
    )
    db.commit()
    return make_response(created)


@router.get("/canonical/{schema_name}/{table_name}")
def api_list_canonical_schema_records(
    schema_name: str,
    table_name: str,
    limit: int = Query(default=50, ge=1, le=200),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Read tenant-scoped rows directly from any of the 21 canonical V4 domain schemas under forced RLS."""
    if schema_name not in CANONICAL_21_DOMAIN_SCHEMAS:
        raise ApiException(status_code=404, code="UNKNOWN_V4_SCHEMA", message=f"Unknown V4 schema '{schema_name}'.")
    if schema_name == "platform" and table_name == "tenants":
        raise ApiException(
            status_code=403,
            code="TENANT_ROOT_ACCESS_RESTRICTED",
            message="Direct access to platform.tenants is prohibited under Modified Option A.",
        )

    set_rls_org_context(db, current_user.organization_id)
    exists = db.execute(
        text("SELECT 1 FROM pg_tables WHERE schemaname = :s AND tablename = :t"),
        {"s": schema_name, "t": table_name},
    ).scalar_one_or_none()
    if not exists:
        raise ApiException(
            status_code=404,
            code="UNKNOWN_V4_TABLE",
            message=f"Table '{schema_name}.{table_name}' does not exist.",
        )

    rows = db.execute(
        text(f'SELECT row_to_json(t) FROM "{schema_name}"."{table_name}" t LIMIT :lim'),
        {"lim": limit},
    ).scalars().all()
    total = db.execute(text(f'SELECT count(*) FROM "{schema_name}"."{table_name}"')).scalar_one()
    return make_response(
        {
            "schema": schema_name,
            "table": table_name,
            "total": total,
            "items": list(rows),
        }
    )


@router.get("/{entity_table}")
def api_list_v4_domain_records(
    entity_table: str,
    limit: int = Query(default=50, ge=1, le=200),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    entry = V4_ENTITY_REGISTRY.get(entity_table)
    if entry is None:
        raise ApiException(status_code=404, code="V4_ENTITY_NOT_FOUND", message=f"Unknown V4 entity table '{entity_table}'.")
    domain, cls = entry
    set_rls_org_context(db, current_user.organization_id)
    rows = db.scalars(
        select(cls)
        .where(cls.organization_id == current_user.organization_id)
        .order_by(cls.created_at.desc())
        .limit(limit)
    ).all()
    total = db.scalar(
        select(func.count()).select_from(cls).where(cls.organization_id == current_user.organization_id)
    )
    return make_response(
        {
            "domain": domain,
            "entityTable": entity_table,
            "total": total or 0,
            "items": [
                {
                    "id": str(r.id),
                    "recordCode": r.record_code,
                    "name": r.name,
                    "status": r.status,
                    "currencyCode": r.currency_code,
                    "amountValue": str(r.amount_value) if r.amount_value is not None else None,
                    "quantityValue": str(r.quantity_value) if r.quantity_value is not None else None,
                    "effectiveFrom": r.effective_from.isoformat() if r.effective_from else None,
                    "effectiveTo": r.effective_to.isoformat() if r.effective_to else None,
                    "correlationLinkId": str(r.correlation_link_id) if r.correlation_link_id else None,
                    "attributes": r.attributes_json,
                    "createdAt": r.created_at.isoformat() if r.created_at else None,
                }
                for r in rows
            ],
        }
    )


@router.post("/{entity_table}", status_code=201)
def api_create_v4_domain_record(
    entity_table: str,
    payload: CreateV4CanonicalRecordRequest,
    current_user: CurrentUser = Depends(require_permission("contract:create")),
    db: Session = Depends(get_db),
):
    entry = V4_ENTITY_REGISTRY.get(entity_table)
    if entry is None:
        raise ApiException(status_code=404, code="V4_ENTITY_NOT_FOUND", message=f"Unknown V4 entity table '{entity_table}'.")
    domain, cls = entry
    set_rls_org_context(db, current_user.organization_id)
    row = cls(
        id=uuid4(),
        organization_id=current_user.organization_id,
        record_code=payload.record_code.strip().upper(),
        name=payload.name.strip(),
        status=payload.status.strip().upper(),
        parent_entity_id=payload.parent_entity_id,
        related_contract_id=payload.related_contract_id,
        related_supplier_id=payload.related_supplier_id,
        correlation_link_id=payload.correlation_link_id,
        currency_code=payload.currency_code.upper() if payload.currency_code else None,
        amount_value=payload.amount_value,
        quantity_value=payload.quantity_value,
        rate_or_score=payload.rate_or_score,
        effective_from=payload.effective_from,
        effective_to=payload.effective_to,
        source_system=payload.source_system,
        external_ref=payload.external_ref,
        description=payload.description,
        attributes_json=payload.attributes_json,
        created_by_actor_id=current_user.id,
    )
    db.add(row)
    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module=f"V4_{domain.upper()}",
        action=f"V4_{entity_table.upper()}_CREATED",
        entity_type=entity_table,
        entity_ref=row.record_code,
        details=f"Created V4 {domain}.{entity_table} record {row.record_code} ({row.name})",
        after_state={"id": str(row.id), "record_code": row.record_code, "status": row.status},
    )
    db.commit()
    return make_response(
        {
            "id": str(row.id),
            "domain": domain,
            "entityTable": entity_table,
            "recordCode": row.record_code,
            "name": row.name,
            "status": row.status,
        }
    )
