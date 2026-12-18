"""Dedicated 6-Point CorrelationLink Validation & Orphan Integrity Service (Task 2C.2).

Enforces the approved 6-point application integrity protocol for `correlation_links`:
  1. Static closed `CORRELATION_ENTITY_REGISTRY` allowlist (rejects unknown types with 422).
  2. Same-transaction tenant-scoped RLS existence proof for BOTH `from_entity` and `to_entity`
     (NEVER uses `rls_bypass`; missing or cross-tenant targets fail with 404).
  3. Anchor coherence check validating `anchor_po_id`, `anchor_contract_id`, and `assurance_case_id`
     consistency — while explicitly allowing `verification_status='DISPUTED'` to record legitimate
     cross-contract discrepancies!
  4. `AI_PROPOSED` verification gate: cannot be created as `VERIFIED`; promotion requires explicit
     human verification by an actor holding `case:verify_evidence`.
  5. Append-only `audit_logs` emitted on creation, verification, and dispute.
  6. Tenant-scoped orphan integrity check (`run_orphan_integrity_check`) executing strictly under
     normal tenant RLS (no `rls_bypass`) to detect any broken endpoint references.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import write_audit_log
from app.core.database import set_rls_org_context
from app.core.schemas import ApiException
from app.core.security import CurrentUser
from app.models.canonical import (
    CorrelationLink,
    GoodsReceipt,
    GoodsReceiptLine,
    NonConformanceReport,
    PaymentReference,
    PurchaseOrder,
    PurchaseOrderLine,
    QualityInspection,
    SupplierEmailMessage,
    SupplierInvoice,
    SupplierInvoiceLine,
)
from app.models.entities import AssuranceCase, Contract, Document, Obligation
from app.models.services import (
    ServiceEntryLine,
    ServiceEntrySheet,
    ServiceIncident,
    ServiceMilestone,
    ServiceRateCard,
    ServiceSlaDefinition,
    ServiceSlaMeasurement,
    ServiceTimesheet,
    ServiceWorkOrder,
)
from app.modules.integrations.schemas import (
    CorrelationLinkCreateRequest,
    CorrelationLinkDisputeRequest,
    CorrelationLinkVerifyRequest,
)

# Rule 1: Static closed registry mapping all 23 CORRELATION_ENTITY_TYPES to ORM models
CORRELATION_ENTITY_REGISTRY: dict[str, type[Any]] = {
    "CONTRACT": Contract,
    "OBLIGATION": Obligation,
    "PURCHASE_ORDER": PurchaseOrder,
    "PO_LINE": PurchaseOrderLine,
    "GOODS_RECEIPT": GoodsReceipt,
    "GRN_LINE": GoodsReceiptLine,
    "QUALITY_INSPECTION": QualityInspection,
    "NCR": NonConformanceReport,
    "SUPPLIER_INVOICE": SupplierInvoice,
    "INVOICE_LINE": SupplierInvoiceLine,
    "PAYMENT_REFERENCE": PaymentReference,
    "EMAIL_MESSAGE": SupplierEmailMessage,
    "DOCUMENT": Document,
    "ASSURANCE_CASE": AssuranceCase,
    # Task 2D.2a Services Assurance canonical entities
    "SERVICE_RATE_CARD": ServiceRateCard,
    "SERVICE_SLA_DEFINITION": ServiceSlaDefinition,
    "SERVICE_WORK_ORDER": ServiceWorkOrder,
    "SERVICE_ENTRY_SHEET": ServiceEntrySheet,
    "SERVICE_ENTRY_LINE": ServiceEntryLine,
    "SERVICE_MILESTONE": ServiceMilestone,
    "SERVICE_TIMESHEET": ServiceTimesheet,
    "SERVICE_INCIDENT": ServiceIncident,
    "SERVICE_SLA_MEASUREMENT": ServiceSlaMeasurement,
}


def _resolve_registered_entity(
    db: Session,
    *,
    organization_id: UUID,
    entity_type: str,
    entity_id: UUID,
    side_label: str,
) -> Any:
    """Rules 1 & 2: Validate entity_type in closed registry and prove existence under active tenant RLS."""
    etype = entity_type.strip().upper()
    model = CORRELATION_ENTITY_REGISTRY.get(etype)
    if model is None:
        raise ApiException(
            status_code=422,
            code="INVALID_CORRELATION_ENTITY_TYPE",
            message=(
                f"Unsupported {side_label} entity type '{entity_type}'. "
                f"Allowed types: {sorted(CORRELATION_ENTITY_REGISTRY.keys())}."
            ),
        )

    row = db.execute(
        select(model).where(
            model.organization_id == organization_id,
            model.id == entity_id,
        )
    ).scalar_one_or_none()
    if row is None:
        raise ApiException(
            status_code=404,
            code="CORRELATION_TARGET_NOT_FOUND",
            message=(
                f"Correlation {side_label} target {etype}:{entity_id} does not exist "
                "within the authenticated organization."
            ),
        )
    return row


def _extract_entity_contract_id(entity_type: str, entity: Any) -> Optional[UUID]:
    if entity_type == "CONTRACT":
        return entity.id
    return getattr(entity, "contract_id", None)


def _extract_entity_po_id(entity_type: str, entity: Any) -> Optional[UUID]:
    if entity_type == "PURCHASE_ORDER":
        return entity.id
    return getattr(entity, "purchase_order_id", None)


def _extract_entity_work_order_id(entity_type: str, entity: Any) -> Optional[UUID]:
    if entity_type == "SERVICE_WORK_ORDER":
        return entity.id
    return getattr(entity, "work_order_id", None)


def _validate_anchor_coherence(
    db: Session,
    *,
    organization_id: UUID,
    payload: CorrelationLinkCreateRequest,
    from_type: str,
    from_obj: Any,
    to_type: str,
    to_obj: Any,
) -> None:
    """Rule 3: Verify anchor PO, contract, work order, case, and endpoint coherence unless DISPUTED."""
    anchor_po: Optional[PurchaseOrder] = None
    anchor_contract: Optional[Contract] = None
    anchor_wo: Optional[ServiceWorkOrder] = None
    anchor_case: Optional[AssuranceCase] = None

    if payload.anchor_po_id is not None:
        anchor_po = db.execute(
            select(PurchaseOrder).where(
                PurchaseOrder.organization_id == organization_id,
                PurchaseOrder.id == payload.anchor_po_id,
            )
        ).scalar_one_or_none()
        if anchor_po is None:
            raise ApiException(
                status_code=404,
                code="CORRELATION_ANCHOR_NOT_FOUND",
                message=f"Anchor PurchaseOrder '{payload.anchor_po_id}' not found in organization.",
            )

    if payload.anchor_contract_id is not None:
        anchor_contract = db.execute(
            select(Contract).where(
                Contract.organization_id == organization_id,
                Contract.id == payload.anchor_contract_id,
            )
        ).scalar_one_or_none()
        if anchor_contract is None:
            raise ApiException(
                status_code=404,
                code="CORRELATION_ANCHOR_NOT_FOUND",
                message=f"Anchor Contract '{payload.anchor_contract_id}' not found in organization.",
            )

    if payload.anchor_work_order_id is not None:
        anchor_wo = db.execute(
            select(ServiceWorkOrder).where(
                ServiceWorkOrder.organization_id == organization_id,
                ServiceWorkOrder.id == payload.anchor_work_order_id,
            )
        ).scalar_one_or_none()
        if anchor_wo is None:
            raise ApiException(
                status_code=404,
                code="CORRELATION_ANCHOR_NOT_FOUND",
                message=f"Anchor ServiceWorkOrder '{payload.anchor_work_order_id}' not found in organization.",
            )

    if payload.assurance_case_id is not None:
        anchor_case = db.execute(
            select(AssuranceCase).where(
                AssuranceCase.organization_id == organization_id,
                AssuranceCase.id == payload.assurance_case_id,
            )
        ).scalar_one_or_none()
        if anchor_case is None:
            raise ApiException(
                status_code=404,
                code="CORRELATION_ANCHOR_NOT_FOUND",
                message=f"Anchor AssuranceCase '{payload.assurance_case_id}' not found in organization.",
            )

    # Disputed links explicitly represent investigated cross-contract or cross-PO/WO discrepancies
    if payload.verification_status == "DISPUTED":
        return

    if anchor_po is not None and anchor_contract is not None:
        if anchor_po.contract_id is not None and anchor_po.contract_id != anchor_contract.id:
            raise ApiException(
                status_code=422,
                code="CORRELATION_ANCHOR_INCOHERENT",
                message=(
                    "anchorPoId belongs to a different contract than anchorContractId. "
                    "Use verificationStatus='DISPUTED' to record a cross-contract discrepancy."
                ),
            )

    if anchor_wo is not None and anchor_contract is not None:
        if anchor_wo.contract_id is not None and anchor_wo.contract_id != anchor_contract.id:
            raise ApiException(
                status_code=422,
                code="CORRELATION_ANCHOR_INCOHERENT",
                message=(
                    "anchorWorkOrderId belongs to a different contract than anchorContractId. "
                    "Use verificationStatus='DISPUTED' to record a cross-contract discrepancy."
                ),
            )

    if anchor_wo is not None and anchor_po is not None:
        if anchor_wo.purchase_order_id is not None and anchor_wo.purchase_order_id != anchor_po.id:
            raise ApiException(
                status_code=422,
                code="CORRELATION_ANCHOR_INCOHERENT",
                message=(
                    "anchorWorkOrderId belongs to a different PurchaseOrder than anchorPoId. "
                    "Use verificationStatus='DISPUTED' to record a cross-PO discrepancy."
                ),
            )

    if anchor_case is not None and anchor_contract is not None:
        if anchor_case.contract_id != anchor_contract.id:
            raise ApiException(
                status_code=422,
                code="CORRELATION_ANCHOR_INCOHERENT",
                message=(
                    "assuranceCaseId belongs to a different contract than anchorContractId. "
                    "Use verificationStatus='DISPUTED' if documenting a discrepancy."
                ),
            )

    if anchor_case is not None and anchor_po is not None:
        if anchor_po.contract_id is not None and anchor_po.contract_id != anchor_case.contract_id:
            raise ApiException(
                status_code=422,
                code="CORRELATION_ANCHOR_INCOHERENT",
                message="anchorPoId contract does not match assuranceCaseId contract.",
            )

    if anchor_case is not None and anchor_wo is not None:
        if anchor_wo.contract_id is not None and anchor_wo.contract_id != anchor_case.contract_id:
            raise ApiException(
                status_code=422,
                code="CORRELATION_ANCHOR_INCOHERENT",
                message="anchorWorkOrderId contract does not match assuranceCaseId contract.",
            )

    # Validate endpoint PO/WO/contract alignment against explicit anchors when present
    if anchor_po is not None:
        for side_type, side_obj in ((from_type, from_obj), (to_type, to_obj)):
            ep_po_id = _extract_entity_po_id(side_type, side_obj)
            if ep_po_id is not None and ep_po_id != anchor_po.id:
                raise ApiException(
                    status_code=422,
                    code="CORRELATION_ANCHOR_INCOHERENT",
                    message=(
                        f"Endpoint {side_type} is linked to a different PurchaseOrder than anchorPoId. "
                        "Use verificationStatus='DISPUTED' if flagging a cross-PO discrepancy."
                    ),
                )

    if anchor_wo is not None:
        for side_type, side_obj in ((from_type, from_obj), (to_type, to_obj)):
            ep_wo_id = _extract_entity_work_order_id(side_type, side_obj)
            if ep_wo_id is not None and ep_wo_id != anchor_wo.id:
                raise ApiException(
                    status_code=422,
                    code="CORRELATION_ANCHOR_INCOHERENT",
                    message=(
                        f"Endpoint {side_type} is linked to a different ServiceWorkOrder than anchorWorkOrderId. "
                        "Use verificationStatus='DISPUTED' if flagging a cross-WO discrepancy."
                    ),
                )

    if anchor_contract is not None:
        for side_type, side_obj in ((from_type, from_obj), (to_type, to_obj)):
            ep_contract_id = _extract_entity_contract_id(side_type, side_obj)
            if ep_contract_id is not None and ep_contract_id != anchor_contract.id:
                raise ApiException(
                    status_code=422,
                    code="CORRELATION_ANCHOR_INCOHERENT",
                    message=(
                        f"Endpoint {side_type} belongs to a different Contract than anchorContractId. "
                        "Use verificationStatus='DISPUTED' if recording a cross-contract discrepancy."
                    ),
                )


def create_correlation_link(
    db: Session,
    *,
    organization_id: UUID,
    payload: CorrelationLinkCreateRequest,
    actor: CurrentUser,
) -> CorrelationLink:
    """Create a validated `correlation_links` edge enforcing all 6 protocol rules."""
    set_rls_org_context(db, organization_id)

    from_type = payload.from_entity_type.strip().upper()
    to_type = payload.to_entity_type.strip().upper()

    if from_type == to_type and payload.from_entity_id == payload.to_entity_id:
        raise ApiException(
            status_code=422,
            code="CORRELATION_SELF_LOOP",
            message="Correlation link cannot connect an entity to itself.",
        )

    # Rules 1 & 2: Closed allowlist + same-transaction RLS existence proof
    from_obj = _resolve_registered_entity(
        db,
        organization_id=organization_id,
        entity_type=from_type,
        entity_id=payload.from_entity_id,
        side_label="from",
    )
    to_obj = _resolve_registered_entity(
        db,
        organization_id=organization_id,
        entity_type=to_type,
        entity_id=payload.to_entity_id,
        side_label="to",
    )

    # Rule 3: Anchor coherence check (allowing DISPUTED discrepancies)
    _validate_anchor_coherence(
        db,
        organization_id=organization_id,
        payload=payload,
        from_type=from_type,
        from_obj=from_obj,
        to_type=to_type,
        to_obj=to_obj,
    )

    # Rule 4: AI_PROPOSED verification gate
    verification_status = payload.verification_status
    verified_by_id: Optional[UUID] = None
    verified_at: Optional[datetime] = None

    if payload.match_method == "AI_PROPOSED":
        if verification_status == "VERIFIED":
            raise ApiException(
                status_code=422,
                code="AI_PROPOSED_CANNOT_SELF_VERIFY",
                message=(
                    "AI_PROPOSED correlation links must be created as UNVERIFIED and promoted "
                    "only through human verification with 'case:verify_evidence' permission."
                ),
            )
        if verification_status != "DISPUTED":
            verification_status = "UNVERIFIED"
    elif verification_status == "VERIFIED":
        if not actor.has_permission("case:verify_evidence"):
            raise ApiException(
                status_code=403,
                code="FORBIDDEN_RBAC",
                message=(
                    f"Role '{actor.role_label}' lacks 'case:verify_evidence' permission "
                    "to create pre-verified correlation links."
                ),
            )
        verified_by_id = actor.id if not actor.is_cross_tenant_admin else None
        verified_at = datetime.now(timezone.utc)

    # Duplicate edge guard
    existing = db.execute(
        select(CorrelationLink).where(
            CorrelationLink.organization_id == organization_id,
            CorrelationLink.from_entity_type == from_type,
            CorrelationLink.from_entity_id == payload.from_entity_id,
            CorrelationLink.to_entity_type == to_type,
            CorrelationLink.to_entity_id == payload.to_entity_id,
            CorrelationLink.relationship_type == payload.relationship_type,
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise ApiException(
            status_code=409,
            code="CORRELATION_LINK_EXISTS",
            message="An identical correlation link already exists in your organization.",
        )

    link = CorrelationLink(
        organization_id=organization_id,
        anchor_po_id=payload.anchor_po_id,
        anchor_contract_id=payload.anchor_contract_id,
        anchor_work_order_id=payload.anchor_work_order_id,
        assurance_case_id=payload.assurance_case_id,
        from_entity_type=from_type,
        from_entity_id=payload.from_entity_id,
        to_entity_type=to_type,
        to_entity_id=payload.to_entity_id,
        relationship_type=payload.relationship_type,
        match_method=payload.match_method,
        confidence_score=payload.confidence_score,
        verification_status=verification_status,
        verified_by_id=verified_by_id,
        verified_at=verified_at,
        evidence_note=payload.evidence_note,
    )
    db.add(link)
    db.flush()

    # Rule 5: Append-only audit log
    write_audit_log(
        db,
        organization_id=organization_id,
        actor=actor,
        module="Evidence Correlation",
        action="CORRELATION_LINK_CREATED",
        entity_type="CorrelationLink",
        entity_ref=f"{from_type}:{payload.from_entity_id}->{to_type}:{payload.to_entity_id}",
        outcome="Success",
        details=(
            f"Created {payload.relationship_type} link via {payload.match_method} "
            f"(status={verification_status})."
        ),
        after_state={
            "id": str(link.id),
            "relationshipType": link.relationship_type,
            "matchMethod": link.match_method,
            "verificationStatus": link.verification_status,
        },
    )
    db.commit()
    set_rls_org_context(db, organization_id)
    db.refresh(link)
    return link


def verify_correlation_link(
    db: Session,
    *,
    organization_id: UUID,
    link_id: UUID,
    payload: CorrelationLinkVerifyRequest,
    actor: CurrentUser,
) -> CorrelationLink:
    """Rule 4 & 5: Promote an UNVERIFIED (including AI_PROPOSED) link to VERIFIED with RBAC & audit."""
    if not actor.has_permission("case:verify_evidence"):
        raise ApiException(
            status_code=403,
            code="FORBIDDEN_RBAC",
            message=(
                f"Role '{actor.role_label}' does not have permission 'case:verify_evidence' "
                "to verify correlation links."
            ),
        )

    set_rls_org_context(db, organization_id)
    link = db.execute(
        select(CorrelationLink).where(
            CorrelationLink.organization_id == organization_id,
            CorrelationLink.id == link_id,
        )
    ).scalar_one_or_none()
    if link is None:
        raise ApiException(
            status_code=404,
            code="CORRELATION_LINK_NOT_FOUND",
            message=f"Correlation link '{link_id}' was not found in your organization.",
        )

    # Re-prove endpoint existence before promotion
    _resolve_registered_entity(
        db,
        organization_id=organization_id,
        entity_type=link.from_entity_type,
        entity_id=link.from_entity_id,
        side_label="from",
    )
    _resolve_registered_entity(
        db,
        organization_id=organization_id,
        entity_type=link.to_entity_type,
        entity_id=link.to_entity_id,
        side_label="to",
    )

    before_state = {"verificationStatus": link.verification_status}
    now = datetime.now(timezone.utc)
    link.verification_status = "VERIFIED"
    link.verified_by_id = actor.id if not actor.is_cross_tenant_admin else None
    link.verified_at = now
    if payload.evidence_note:
        link.evidence_note = payload.evidence_note

    write_audit_log(
        db,
        organization_id=organization_id,
        actor=actor,
        module="Evidence Correlation",
        action="CORRELATION_LINK_VERIFIED",
        entity_type="CorrelationLink",
        entity_ref=str(link.id),
        outcome="Success",
        details=(
            f"Human verified {link.match_method} correlation link "
            f"{link.from_entity_type}->{link.to_entity_type} ({link.relationship_type})."
        ),
        before_state=before_state,
        after_state={"verificationStatus": "VERIFIED", "verifiedAt": now.isoformat()},
    )
    db.commit()
    set_rls_org_context(db, organization_id)
    db.refresh(link)
    return link


def dispute_correlation_link(
    db: Session,
    *,
    organization_id: UUID,
    link_id: UUID,
    payload: CorrelationLinkDisputeRequest,
    actor: CurrentUser,
) -> CorrelationLink:
    """Rule 5: Mark a correlation link as DISPUTED with mandatory reason and audit trail."""
    set_rls_org_context(db, organization_id)
    link = db.execute(
        select(CorrelationLink).where(
            CorrelationLink.organization_id == organization_id,
            CorrelationLink.id == link_id,
        )
    ).scalar_one_or_none()
    if link is None:
        raise ApiException(
            status_code=404,
            code="CORRELATION_LINK_NOT_FOUND",
            message=f"Correlation link '{link_id}' was not found in your organization.",
        )

    before_state = {"verificationStatus": link.verification_status}
    link.verification_status = "DISPUTED"
    link.evidence_note = payload.evidence_note.strip()

    write_audit_log(
        db,
        organization_id=organization_id,
        actor=actor,
        module="Evidence Correlation",
        action="CORRELATION_LINK_DISPUTED",
        entity_type="CorrelationLink",
        entity_ref=str(link.id),
        outcome="Flagged",
        details=f"Correlation link {link.id} marked DISPUTED: {link.evidence_note}",
        before_state=before_state,
        after_state={"verificationStatus": "DISPUTED", "evidenceNote": link.evidence_note},
    )
    db.commit()
    set_rls_org_context(db, organization_id)
    db.refresh(link)
    return link


def list_correlation_links(
    db: Session,
    *,
    organization_id: UUID,
    anchor_po_id: Optional[UUID] = None,
    anchor_contract_id: Optional[UUID] = None,
    anchor_work_order_id: Optional[UUID] = None,
    verification_status: Optional[str] = None,
    limit: int = 100,
) -> list[CorrelationLink]:
    set_rls_org_context(db, organization_id)
    stmt = (
        select(CorrelationLink)
        .where(CorrelationLink.organization_id == organization_id)
        .order_by(CorrelationLink.created_at.desc())
        .limit(limit)
    )
    if anchor_po_id is not None:
        stmt = stmt.where(CorrelationLink.anchor_po_id == anchor_po_id)
    if anchor_contract_id is not None:
        stmt = stmt.where(CorrelationLink.anchor_contract_id == anchor_contract_id)
    if anchor_work_order_id is not None:
        stmt = stmt.where(CorrelationLink.anchor_work_order_id == anchor_work_order_id)
    if verification_status and verification_status != "ALL":
        stmt = stmt.where(CorrelationLink.verification_status == verification_status)
    return list(db.execute(stmt).scalars().all())


def run_orphan_integrity_check(
    db: Session,
    *,
    organization_id: UUID,
) -> dict[str, Any]:
    """Rule 6: Tenant-scoped orphan integrity check under normal RLS (NEVER uses rls_bypass).

    Future periodic maintenance jobs execute this routine per organization inside a tenant-scoped
    session so cross-tenant data is never exposed during integrity verification.
    """
    set_rls_org_context(db, organization_id)
    links = list(
        db.execute(
            select(CorrelationLink).where(CorrelationLink.organization_id == organization_id)
        )
        .scalars()
        .all()
    )

    # Batch-fetch referenced IDs per entity_type strictly under tenant RLS
    ids_by_type: dict[str, set[UUID]] = {}
    for link in links:
        ids_by_type.setdefault(link.from_entity_type, set()).add(link.from_entity_id)
        ids_by_type.setdefault(link.to_entity_type, set()).add(link.to_entity_id)

    existing_by_type: dict[str, set[UUID]] = {}
    for etype, id_set in ids_by_type.items():
        model = CORRELATION_ENTITY_REGISTRY.get(etype)
        if model is None:
            existing_by_type[etype] = set()
            continue
        found = db.execute(
            select(model.id).where(
                model.organization_id == organization_id,
                model.id.in_(id_set),
            )
        ).scalars().all()
        existing_by_type[etype] = set(found)

    orphans: list[dict[str, Any]] = []
    for link in links:
        from_ok = link.from_entity_id in existing_by_type.get(link.from_entity_type, set())
        to_ok = link.to_entity_id in existing_by_type.get(link.to_entity_type, set())
        if not from_ok or not to_ok:
            orphans.append(
                {
                    "correlationLinkId": str(link.id),
                    "missingFromEndpoint": not from_ok,
                    "fromEntityType": link.from_entity_type,
                    "fromEntityId": str(link.from_entity_id),
                    "missingToEndpoint": not to_ok,
                    "toEntityType": link.to_entity_type,
                    "toEntityId": str(link.to_entity_id),
                    "relationshipType": link.relationship_type,
                }
            )

    return {
        "organizationId": str(organization_id),
        "checkedLinksCount": len(links),
        "orphanCount": len(orphans),
        "healthy": len(orphans) == 0,
        "orphans": orphans,
    }
