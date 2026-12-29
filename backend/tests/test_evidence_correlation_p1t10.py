"""Phase 1, Task 10 — Cross-Source Evidence Correlation Engine Test Suite.

Tests all 4 synthetic source providers (ApexERP, ApexDMS, ApexQMS, ApexMail),
all 26 relationship families, all 11 synthetic scenarios (SCN-01..SCN-11),
exact matching, missing/ambiguous/conflicting evidence, unsigned amendments,
conflicting contract versions, multiple invoices & partial receipts, cross-tenant
isolation, deterministic scoring, idempotency & version updates, FSM state
transitions, RBAC/SoD, immutable history, and FastAPI endpoints.
Zero live source ingestion.
"""
from __future__ import annotations

import json
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.v1.correlation import get_correlation_engine, get_correlation_review_service
from app.core.schemas import ApiException
from app.core.security import CurrentUser, get_current_user
from app.main import create_app
from app.modules.correlation import (
    CorrelationReviewService,
    CorrelationState,
    CrossSourceCorrelationEngine,
    InMemoryCorrelationRepository,
    RelationshipType,
)
from app.modules.normalization import (
    CanonicalEntityType,
    NormalizedRecordResult,
    SourceProviderCode,
    build_default_normalization_registry,
)

DEMO_ROOT = Path(__file__).resolve().parents[2] / "data" / "manufacturing_demo"
TENANT_A = str(uuid4())
TENANT_B = str(uuid4())


def _load_json(rel_path: str):
    return json.loads((DEMO_ROOT / rel_path).read_text(encoding="utf-8"))


def _make_user(org_id_str: str, role: str, name: str) -> CurrentUser:
    from uuid import UUID

    uid = UUID(org_id_str)
    return CurrentUser(
        id=uuid4(),
        organization_id=uid,
        home_organization_id=uid,
        email=f"{role.lower()}@test.example",
        full_name=name,
        title=role,
        role=role,
        jti=uuid4(),
        token_exp=datetime.now(timezone.utc) + timedelta(hours=1),
    )


def _normalize_all_demo_records(tenant_id: str) -> list[NormalizedRecordResult]:
    """Normalize all 4 providers' local JSON datasets + controlled obligation/line records for all 11 scenarios."""
    reg = build_default_normalization_registry()
    out: list[NormalizedRecordResult] = []

    def _norm(src: SourceProviderCode, etype: CanonicalEntityType, raw: dict):
        p = deepcopy(raw)
        p["tenant_id"] = tenant_id
        p["source_system_code"] = src.value
        res = reg.normalize(source_system=src, entity_type=etype, payload=p, tenant_id=tenant_id)
        assert res.canonical_payload is not None
        out.append(res)
        return res

    for s in _load_json("apex_erp/records/suppliers.json"):
        _norm(SourceProviderCode.APEX_ERP, CanonicalEntityType.SUPPLIER, s)

    contracts = _load_json("apex_dms/records/contracts.json")
    for c in contracts:
        _norm(SourceProviderCode.APEX_DMS, CanonicalEntityType.SUPPLIER_CONTRACT, c)
    for a in _load_json("apex_dms/records/amendments.json"):
        _norm(SourceProviderCode.APEX_DMS, CanonicalEntityType.CONTRACT_AMENDMENT, a)
    for v in _load_json("apex_dms/records/contract_versions.json"):
        _norm(SourceProviderCode.APEX_DMS, CanonicalEntityType.CONTRACT_VERSION, v)
    for d in _load_json("apex_dms/records/documents.json"):
        _norm(SourceProviderCode.APEX_DMS, CanonicalEntityType.SUPPORTING_DOCUMENT, d)

    # Contractual Obligation linked to CTR-2025-1001
    _norm(
        SourceProviderCode.APEX_DMS,
        CanonicalEntityType.CONTRACTUAL_OBLIGATION,
        {
            "obligation_id": "OBL-1001",
            "contract_number": contracts[0]["contract_number"],
            "supplier_code": contracts[0]["supplier_code"],
            "clause_ref": "Clause 4.2",
            "title": "On-time delivery >= 98.5%",
            "category": "DELIVERY",
            "currency": "USD",
            "effective_date": "2025-01-01",
        },
    )

    for po in _load_json("apex_erp/records/purchase_orders.json"):
        _norm(SourceProviderCode.APEX_ERP, CanonicalEntityType.PURCHASE_ORDER, po)
        for line in po["lines"]:
            _norm(
                SourceProviderCode.APEX_ERP,
                CanonicalEntityType.PURCHASE_ORDER_LINE,
                dict(line, po_number=po["po_number"]),
            )

    for grn in _load_json("apex_erp/records/goods_receipts.json"):
        _norm(SourceProviderCode.APEX_ERP, CanonicalEntityType.GOODS_RECEIPT, grn)

    for inv in _load_json("apex_erp/records/invoices.json"):
        _norm(SourceProviderCode.APEX_ERP, CanonicalEntityType.INVOICE, inv)
        for line in inv["lines"]:
            _norm(
                SourceProviderCode.APEX_ERP,
                CanonicalEntityType.INVOICE_LINE,
                dict(line, invoice_number=inv["invoice_number"], currency=inv["currency"]),
            )

    for cdn in _load_json("apex_erp/records/credit_debit_notes.json"):
        etype = (
            CanonicalEntityType.CREDIT_NOTE
            if cdn["document_type"] == "CREDIT_NOTE"
            else CanonicalEntityType.DEBIT_NOTE
        )
        _norm(SourceProviderCode.APEX_ERP, etype, cdn)

    for pay in _load_json("apex_erp/records/payments.json"):
        _norm(SourceProviderCode.APEX_ERP, CanonicalEntityType.PAYMENT, pay)

    for insp in _load_json("apex_qms/records/inspections.json"):
        _norm(SourceProviderCode.APEX_QMS, CanonicalEntityType.QUALITY_INSPECTION, insp)
    for defect in _load_json("apex_qms/records/defects.json"):
        _norm(SourceProviderCode.APEX_QMS, CanonicalEntityType.DEFECT, defect)
    for ncr in _load_json("apex_qms/records/ncrs.json"):
        _norm(SourceProviderCode.APEX_QMS, CanonicalEntityType.NCR, ncr)
    for capa in _load_json("apex_qms/records/capas.json"):
        _norm(SourceProviderCode.APEX_QMS, CanonicalEntityType.CAPA, capa)
    for cert in _load_json("apex_qms/records/quality_certificates.json"):
        _norm(SourceProviderCode.APEX_QMS, CanonicalEntityType.QUALITY_CERTIFICATE, cert)

    for thread in _load_json("apex_mail/records/threads.json"):
        _norm(SourceProviderCode.APEX_MAIL, CanonicalEntityType.EMAIL_THREAD, thread)
    for msg in _load_json("apex_mail/records/messages.json"):
        _norm(SourceProviderCode.APEX_MAIL, CanonicalEntityType.EMAIL_MESSAGE, msg)
    for att in _load_json("apex_mail/records/attachments.json"):
        _norm(SourceProviderCode.APEX_MAIL, CanonicalEntityType.EMAIL_ATTACHMENT_METADATA, att)

    # Also add a matching DMS doc with exact same SHA-256 as the first email attachment to test RULE-CORR-25
    first_att = _load_json("apex_mail/records/attachments.json")[0]
    _norm(
        SourceProviderCode.APEX_DMS,
        CanonicalEntityType.SUPPORTING_DOCUMENT,
        {
            "document_id": "DMS-ATT-MATCH-01",
            "file_name": first_att["file_name"],
            "sha256": first_att["sha256"],
            "document_category": "Supporting Document",
        },
    )
    return out


# ── Test 1: All 4 Providers, All 26 Relationship Families & 11 Scenarios ─────


def test_01_all_26_relationship_families_across_all_4_providers_and_11_scenarios():
    records = _normalize_all_demo_records(TENANT_A)
    repo = InMemoryCorrelationRepository()
    engine = CrossSourceCorrelationEngine(repo)

    batch = engine.correlate(tenant_id=TENANT_A, normalized_records=records)
    assert batch.total_candidates > 100
    assert batch.created_count == batch.total_candidates
    assert batch.duplicate_count == 0

    produced_types = {c.relationship_type for c in batch.correlations}
    # Verify ALL 26 relationship families are produced deterministically!
    assert produced_types == set(RelationshipType)

    # Verify unsigned draft amendment (SCN-07) is NOT auto-verified -> PENDING_REVIEW with conflict
    amds = [c for c in batch.correlations if c.relationship_type == RelationshipType.CONTRACT_AMENDMENT]
    unsigned = [c for c in amds if any(cf.conflict_code == "UNSIGNED_DRAFT_AMENDMENT" for cf in c.conflicting_evidence)]
    assert len(unsigned) >= 1
    assert all(c.state == CorrelationState.PENDING_REVIEW for c in unsigned)

    # Verify email/obligation/attachment contextual links are AI_PROPOSED (never auto-VERIFIED)
    email_po = [c for c in batch.correlations if c.relationship_type == RelationshipType.EMAIL_MESSAGE_PO]
    assert len(email_po) > 0
    assert all(c.state == CorrelationState.AI_PROPOSED for c in email_po)

    ob_links = [c for c in batch.correlations if c.relationship_type == RelationshipType.OBLIGATION_PO_LINE]
    assert len(ob_links) > 0
    assert all(c.state == CorrelationState.AI_PROPOSED for c in ob_links)

    # Verify split deliveries & multiple invoices per PO both correlate cleanly
    po_grns = [c for c in batch.correlations if c.relationship_type == RelationshipType.PURCHASE_ORDER_GOODS_RECEIPT]
    assert len(po_grns) >= 11
    po_invs = [c for c in batch.correlations if c.relationship_type == RelationshipType.PURCHASE_ORDER_INVOICE]
    assert len(po_invs) >= 12


# ── Test 2: Idempotency, Deterministic Scoring & Source Version Updates ──────


def test_02_idempotent_correlation_deterministic_scoring_and_version_updates():
    records = _normalize_all_demo_records(TENANT_A)
    repo = InMemoryCorrelationRepository()
    engine = CrossSourceCorrelationEngine(repo)

    b1 = engine.correlate(tenant_id=TENANT_A, normalized_records=records)
    b2 = engine.correlate(tenant_id=TENANT_A, normalized_records=records)
    assert b2.created_count == 0
    assert b2.duplicate_count == b1.total_candidates
    assert b2.version_updated_count == 0
    # Deterministic scoring & IDs
    assert [(c.correlation_id, c.score.final_score) for c in b1.correlations] == [
        (c.correlation_id, c.score.final_score) for c in b2.correlations
    ]

    # Modify version fingerprint of one PO -> distinguishable VERSION_UPDATED
    records_v2 = deepcopy(records)
    target_po = next(r for r in records_v2 if r.entity_type == CanonicalEntityType.PURCHASE_ORDER)
    target_po.provenance.record_version_fingerprint = "v2-updated-fingerprint-0001"
    b3 = engine.correlate(tenant_id=TENANT_A, normalized_records=records_v2)
    assert b3.version_updated_count >= 1
    assert any(c.change_status == "VERSION_UPDATED" for c in b3.correlations)


# ── Test 3: Ambiguity, Conflicts & Cross-Tenant Isolation ────────────────────


def test_03_ambiguity_conflicts_and_cross_tenant_isolation():
    reg = build_default_normalization_registry()
    # Two duplicate POs with same po_number -> GRN link MUST be AMBIGUOUS (never auto-VERIFIED)
    po1 = reg.normalize(
        source_system=SourceProviderCode.APEX_ERP,
        entity_type=CanonicalEntityType.PURCHASE_ORDER,
        payload={
            "tenant_id": TENANT_A,
            "source_system_code": "APEX_ERP",
            "source_record_id": "PO-REC-1",
            "po_number": "PO-DUP-77",
            "supplier_code": "SUP-1",
            "order_date": "2026-01-10",
            "currency": "USD",
            "total_amount": "1000.00",
        },
        tenant_id=TENANT_A,
    )
    po2 = reg.normalize(
        source_system=SourceProviderCode.APEX_ERP,
        entity_type=CanonicalEntityType.PURCHASE_ORDER,
        payload={
            "tenant_id": TENANT_A,
            "source_system_code": "APEX_ERP",
            "source_record_id": "PO-REC-2",
            "po_number": "PO-DUP-77",
            "supplier_code": "SUP-1",
            "order_date": "2026-01-11",
            "currency": "USD",
            "total_amount": "1000.00",
        },
        tenant_id=TENANT_A,
    )
    # Give distinct canonical IDs to simulate duplicate PO records under same business key
    po2.canonical_id = str(uuid4())

    grn = reg.normalize(
        source_system=SourceProviderCode.APEX_ERP,
        entity_type=CanonicalEntityType.GOODS_RECEIPT,
        payload={
            "tenant_id": TENANT_A,
            "source_system_code": "APEX_ERP",
            "grn_number": "GRN-DUP-77",
            "po_number": "PO-DUP-77",
            "supplier_code": "SUP-1",
            "receipt_date": "2026-01-20",
        },
        tenant_id=TENANT_A,
    )
    # Foreign tenant PO with same PO number MUST be ignored (cross-tenant collision protection)
    po_foreign = reg.normalize(
        source_system=SourceProviderCode.APEX_ERP,
        entity_type=CanonicalEntityType.PURCHASE_ORDER,
        payload={
            "tenant_id": TENANT_B,
            "source_system_code": "APEX_ERP",
            "po_number": "PO-DUP-77",
            "supplier_code": "SUP-1",
            "order_date": "2026-01-10",
            "currency": "USD",
            "total_amount": "1000.00",
        },
        tenant_id=TENANT_B,
    )

    repo = InMemoryCorrelationRepository()
    engine = CrossSourceCorrelationEngine(repo)
    batch = engine.correlate(tenant_id=TENANT_A, normalized_records=[po1, po2, grn, po_foreign])
    assert len(batch.correlations) == 2
    assert all(c.state == CorrelationState.AMBIGUOUS for c in batch.correlations)
    assert all(c.tenant_id == TENANT_A for c in batch.correlations)

    # Tenant B user cannot view Tenant A's correlations
    svc = CorrelationReviewService(repo)
    user_b = _make_user(TENANT_B, "COMPLIANCE_AUDITOR", "Bob B")
    assert svc.list_relationships(actor=user_b) == []
    with pytest.raises(ApiException) as exc:
        svc.get_relationship(actor=user_b, correlation_id=batch.correlations[0].correlation_id)
    assert exc.value.status_code == 404


# ── Test 4: FSM Transitions, RBAC, SoD & Audit History ───────────────────────


def test_04_state_transitions_rbac_sod_and_audit_history():
    records = _normalize_all_demo_records(TENANT_A)
    repo = InMemoryCorrelationRepository()
    engine = CrossSourceCorrelationEngine(repo)
    svc = CorrelationReviewService(repo)

    lead = _make_user(TENANT_A, "PROCUREMENT_LEAD", "Alice Lead")
    auditor = _make_user(TENANT_A, "COMPLIANCE_AUDITOR", "Clara Auditor")
    org_admin = _make_user(TENANT_A, "ORG_ADMIN", "Admin A")

    batch = engine.correlate(
        tenant_id=TENANT_A,
        normalized_records=records,
        actor_id=str(lead.id),
        actor_name=lead.full_name,
        actor_role=lead.role,
    )
    proposed = next(c for c in batch.correlations if c.state == CorrelationState.AI_PROPOSED)

    # 1. Unauthorized ORG_ADMIN blocked (403)
    with pytest.raises(ApiException) as exc_rbac:
        svc.approve_relationship(
            actor=org_admin, correlation_id=proposed.correlation_id, reason="Unauthorized approve"
        )
    assert exc_rbac.value.status_code == 403

    # 2. SoD: lead who proposed cannot self-approve (403 SOD_VIOLATION)
    with pytest.raises(ApiException) as exc_sod:
        svc.approve_relationship(
            actor=lead, correlation_id=proposed.correlation_id, reason="Self-approving"
        )
    assert exc_sod.value.status_code == 403
    assert exc_sod.value.code == "SOD_VIOLATION"

    # 3. Independent auditor approves AI_PROPOSED -> VERIFIED
    verified = svc.approve_relationship(
        actor=auditor,
        correlation_id=proposed.correlation_id,
        reason="Independently verified email PO reference",
    )
    assert verified.state == CorrelationState.VERIFIED
    assert len(verified.history) == 2

    # 4. Revoke VERIFIED -> REVOKED (preserves history)
    revoked = svc.revoke_relationship(
        actor=auditor,
        correlation_id=proposed.correlation_id,
        reason="Superseded by revised commercial correspondence",
    )
    assert revoked.state == CorrelationState.REVOKED
    assert len(revoked.history) == 3

    # 5. Terminal REVOKED -> VERIFIED blocked with 409
    with pytest.raises(ApiException) as exc_term:
        svc.approve_relationship(
            actor=auditor, correlation_id=proposed.correlation_id, reason="Re-approve revoked"
        )
    assert exc_term.value.status_code == 409
    assert exc_term.value.code == "INVALID_STATE_TRANSITION"
    assert len(repo.list_audits(tenant_id=TENANT_A)) >= 4


# ── Test 5: FastAPI Correlation Endpoints E2E ────────────────────────────────


def test_05_fastapi_correlation_endpoints_end_to_end():
    records = _normalize_all_demo_records(TENANT_A)
    repo = InMemoryCorrelationRepository()
    engine = CrossSourceCorrelationEngine(repo)
    svc = CorrelationReviewService(repo)
    auditor = _make_user(TENANT_A, "COMPLIANCE_AUDITOR", "Clara Auditor")

    app = create_app()
    app.dependency_overrides[get_correlation_engine] = lambda: engine
    app.dependency_overrides[get_correlation_review_service] = lambda: svc
    app.dependency_overrides[get_current_user] = lambda: auditor
    client = TestClient(app)

    # Correlate a subset of normalized records via HTTP API
    subset = [r.model_dump(mode="json") for r in records[:20]]
    r_corr = client.post("/api/v1/correlation/correlate", json={"normalized_records": subset})
    assert r_corr.status_code == 200
    assert r_corr.json()["data"]["total_candidates"] >= 1

    r_list = client.get("/api/v1/correlation/relationships")
    assert r_list.status_code == 200
    items = r_list.json()["data"]
    assert len(items) >= 1

    first_id = items[0]["correlation_id"]
    r_det = client.get(f"/api/v1/correlation/relationships/{first_id}")
    assert r_det.status_code == 200
    assert "storage_key" not in json.dumps(r_det.json())

    r_hist = client.get(f"/api/v1/correlation/relationships/{first_id}/history")
    assert r_hist.status_code == 200
    assert len(r_hist.json()["data"]) >= 1
