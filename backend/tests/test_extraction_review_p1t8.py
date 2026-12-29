"""Phase 1, Task 8 — Extraction Persistence & Human Review Foundation Test Suite.

Uses isolated synthetic fixtures and in-memory persistence (zero database changes,
zero Migration 0009 execution, zero source-system ingestion, zero external LLM calls).
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.v1.extraction_review import get_extraction_review_service
from app.core.schemas import ApiException
from app.core.security import CurrentUser, get_current_user
from app.main import create_app
from app.modules.doc_intel.extraction_engine import SemanticExtractionEngine
from app.modules.doc_intel.llm_provider import DeterministicMockLlmProvider
from app.modules.doc_intel.review_schemas import (
    CorrectionApprovalStatus,
    ObligationReviewStatus,
    ReviewDecisionStatus,
)
from app.modules.doc_intel.review_workflow import (
    ExtractionReviewService,
    InMemoryExtractionReviewStore,
)
from app.modules.doc_intel.schemas import (
    DocumentProvenance,
    ParsedBlock,
    ParsedDocumentResult,
    ParsedPage,
)

TENANT_A = uuid4()
TENANT_B = uuid4()


def _make_user(*, org_id, role: str, name: str, email: str) -> CurrentUser:
    return CurrentUser(
        id=uuid4(),
        organization_id=org_id,
        home_organization_id=org_id,
        email=email,
        full_name=name,
        title=role.replace("_", " ").title(),
        role=role,
        jti=uuid4(),
        token_exp=datetime.now(timezone.utc) + timedelta(hours=1),
    )


def _make_contract_parsed_doc(tenant_id: str, *, unsigned: bool = False) -> ParsedDocumentResult:
    doc_id = str(uuid4())
    status_line = "Status: UNSIGNED DRAFT — NOT EXECUTED" if unsigned else "Status: EXECUTED AGREEMENT"
    text = (
        "MASTER SUPPLY AGREEMENT MSA-2026-8801\n"
        f"{status_line}\n"
        "Buyer: Helios Industrial Manufacturing Inc.\n"
        "Supplier: Precision Forgings GmbH (SUP-PF-01)\n"
        "Effective Date: 2026-01-01\n"
        "Expiration Date: 2028-12-31\n"
        "Currency: USD\n"
        "Payment Terms: Net 45\n"
        "Unit Price: $412.00 per unit\n"
        "Clause 4.2 Delivery SLA: Supplier shall maintain >= 98.5% on-time delivery.\n"
        "Clause 6.1 Liquidated Damages: 1.5% per week of delayed shipment value.\n"
    )
    sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return ParsedDocumentResult(
        provenance=DocumentProvenance(
            tenant_id=tenant_id,
            document_id=doc_id,
            document_version="v1.0",
            storage_key=f"tenants/{tenant_id}/documents/{doc_id}/v1.0/secret-internal-key.pdf",
            sha256=sha,
            original_filename="MSA-2026-8801.pdf",
            mime_type="application/pdf",
            parser_name="pdfplumber",
            parser_version="0.11.0",
            ocr_engine=None,
            ocr_version=None,
            extracted_at=datetime.now(timezone.utc).isoformat(),
        ),
        pages=[
            ParsedPage(
                page_number=1,
                text_origin="NATIVE_TEXT",
                ocr_applied=False,
                blocks=[
                    ParsedBlock(
                        block_index=0,
                        text=text,
                        page_number=1,
                        paragraph_index=0,
                        text_origin="NATIVE_TEXT",
                    )
                ],
            )
        ],
    )


def _ev(parsed: ParsedDocumentResult, snippet: str, *, page: int = 1) -> dict:
    p = parsed.provenance
    return {
        "tenant_id": p.tenant_id,
        "document_id": p.document_id,
        "document_version": p.document_version,
        "sha256": p.sha256,
        "page_number": page,
        "original_text": snippet,
        "text_origin": "NATIVE_TEXT",
    }


def _ef(val, parsed: ParsedDocumentResult, snippet: str, dtype: str = "STRING", conf: float = 0.96) -> dict:
    return {
        "original_value": str(val),
        "normalized_value": val,
        "data_type": dtype,
        "confidence": conf,
        "evidence": _ev(parsed, snippet),
        "extraction_status": "EXTRACTED",
        "validation_status": "PENDING_REVIEW",
    }


def _seed_contract_run(
    service: ExtractionReviewService, tenant_id: str, *, unsigned: bool = False
):
    parsed = _make_contract_parsed_doc(tenant_id, unsigned=unsigned)

    def _handler(task: str, framed: str) -> dict:
        return {
            "authority_status": "UNSIGNED_DRAFT" if unsigned else "EXECUTED_AGREEMENT",
            "contract_number": _ef("MSA-2026-8801", parsed, "MSA-2026-8801"),
            "supplier_name": _ef("Precision Forgings GmbH", parsed, "Precision Forgings GmbH"),
            "effective_date": _ef("2026-01-01", parsed, "2026-01-01", "DATE"),
            "expiration_date": _ef("2028-12-31", parsed, "2028-12-31", "DATE"),
            "contract_currency": _ef("USD", parsed, "USD"),
            "payment_terms": _ef("Net 45", parsed, "Net 45"),
            "unit_pricing": _ef("412.00", parsed, "$412.00 per unit", "MONEY"),
            "obligations": [
                {
                    "obligation_id": f"ob_{uuid4().hex[:8]}",
                    "contract_reference": "MSA-2026-8801",
                    "supplier_reference": "SUP-PF-01",
                    "category": "DELIVERY",
                    "description": "Maintain >= 98.5% on-time delivery",
                    "required_action": "Deliver on schedule >= 98.5%",
                    "responsible_party": "SUPPLIER",
                    "value_numeric": "98.5",
                    "unit": "%",
                    "currency": "USD",
                    "effective_date": "2026-01-01",
                    "source_clause": "Clause 4.2",
                    "evidence": _ev(parsed, "Clause 4.2 Delivery SLA: Supplier shall maintain >= 98.5% on-time delivery."),
                    "confidence_score": 0.95,
                }
            ],
        }

    engine = SemanticExtractionEngine(llm_provider=DeterministicMockLlmProvider(handler=_handler))
    record = engine.extract(parsed)
    return service.persist_extraction_run(
        record,
        document_name="MSA-2026-8801.pdf",
        document_preview_excerpt=parsed.pages[0].blocks[0].text[:400],
    )


# ── Test 1: Serialization, Evidence Integrity & Zero Storage-Key Leakage ─────


def test_01_serialization_evidence_integrity_and_no_storage_key_leak():
    store = InMemoryExtractionReviewStore()
    service = ExtractionReviewService(store)
    detail = _seed_contract_run(service, str(TENANT_A))

    run_json = detail.run.model_dump(mode="json")
    assert "storage_key" not in run_json
    assert detail.run.tenant_id == str(TENANT_A)
    assert detail.run.review_status == ReviewDecisionStatus.PENDING_REVIEW
    assert len(detail.facts) > 0
    assert len(detail.obligations) > 0

    # Every extracted fact with evidence matches tenant, document, and SHA-256
    for fact in detail.facts:
        if fact.evidence is not None:
            assert fact.evidence.tenant_id == str(TENANT_A)
            assert fact.evidence.document_id == detail.run.document_id
            assert fact.evidence.sha256 == detail.run.document_checksum

    # Reject cross-tenant evidence injection during persistence
    parsed = _make_contract_parsed_doc(str(TENANT_A))
    engine = SemanticExtractionEngine(
        llm_provider=DeterministicMockLlmProvider(
            handler=lambda t, f: {
                "authority_status": "EXECUTED_AGREEMENT",
                "contract_number": _ef("MSA-2026-8801", parsed, "MSA-2026-8801"),
            }
        )
    )
    record = engine.extract(parsed)
    assert record.extracted_payload is not None
    record.extracted_payload["contract_number"]["evidence"]["tenant_id"] = str(TENANT_B)
    with pytest.raises(ApiException) as exc:
        service.persist_extraction_run(record, document_name="tampered.pdf")
    assert exc.value.code == "CROSS_TENANT_EVIDENCE_REJECTED"


# ── Test 2: Tenant Isolation & Unauthorized Reviewer RBAC ────────────────────


def test_02_tenant_isolation_and_unauthorized_reviewer_access():
    store = InMemoryExtractionReviewStore()
    service = ExtractionReviewService(store)
    detail = _seed_contract_run(service, str(TENANT_A))
    fact_id = detail.facts[0].fact_id
    ob_id = detail.obligations[0].candidate_id

    # Tenant B user cannot view or mutate Tenant A resources
    tenant_b_auditor = _make_user(
        org_id=TENANT_B, role="COMPLIANCE_AUDITOR", name="Bob B", email="bob@b.test"
    )
    assert service.list_pending_documents(actor=tenant_b_auditor) == []
    with pytest.raises(ApiException) as exc_run:
        service.get_run_detail(actor=tenant_b_auditor, run_id=detail.run.run_id)
    assert exc_run.value.status_code == 404

    with pytest.raises(ApiException) as exc_fact:
        service.approve_fact(actor=tenant_b_auditor, fact_id=fact_id, reason="Cross-tenant attempt")
    assert exc_fact.value.status_code == 404

    with pytest.raises(ApiException) as exc_ev:
        service.get_fact_evidence(actor=tenant_b_auditor, fact_id=fact_id)
    assert exc_ev.value.status_code == 404

    # Tenant A ORG_ADMIN can view extractions, but cannot approve facts, correct, or approve obligations
    org_admin = _make_user(
        org_id=TENANT_A, role="ORG_ADMIN", name="Admin A", email="admin@a.test"
    )
    assert len(service.list_pending_documents(actor=org_admin)) == 1
    with pytest.raises(ApiException) as exc_unauth_fact:
        service.approve_fact(actor=org_admin, fact_id=fact_id, reason="Unauthorized approve")
    assert exc_unauth_fact.value.status_code == 403

    with pytest.raises(ApiException) as exc_unauth_corr:
        service.submit_correction(
            actor=org_admin, fact_id=fact_id, corrected_value="X", reason="Unauthorized edit"
        )
    assert exc_unauth_corr.value.status_code == 403

    with pytest.raises(ApiException) as exc_unauth_ob:
        service.decide_obligation_candidate(
            actor=org_admin, obligation_id=ob_id, decision="APPROVE", reason="Unauthorized"
        )
    assert exc_unauth_ob.value.status_code == 403


# ── Test 3: Workflow FSM, Immutable Original Values, Corrections & SoD ───────


def test_03_review_fsm_immutable_original_values_corrections_and_sod():
    store = InMemoryExtractionReviewStore()
    service = ExtractionReviewService(store)
    detail = _seed_contract_run(service, str(TENANT_A))

    lead = _make_user(
        org_id=TENANT_A, role="PROCUREMENT_LEAD", name="Alice Lead", email="alice@a.test"
    )
    auditor = _make_user(
        org_id=TENANT_A, role="COMPLIANCE_AUDITOR", name="Clara Auditor", email="clara@a.test"
    )

    # Pick a populated fact with evidence
    target_fact = next(f for f in detail.facts if f.evidence is not None and f.original_extracted_value)
    orig_raw = target_fact.original_extracted_value
    orig_norm = target_fact.original_normalized_value

    # 1. PENDING_REVIEW -> NEEDS_CORRECTION
    f1 = service.request_fact_correction(
        actor=auditor, fact_id=target_fact.fact_id, reason="Clarify exact normalized term"
    )
    assert f1.reviewer_status == ReviewDecisionStatus.NEEDS_CORRECTION

    # 2. Submit correction: transitions NEEDS_CORRECTION -> PENDING_REVIEW
    corr = service.submit_correction(
        actor=lead,
        fact_id=target_fact.fact_id,
        corrected_value="MSA-2026-8801-REV1",
        reason="Matched signed header annex",
    )
    assert corr.approval_status == CorrectionApprovalStatus.PENDING_APPROVAL
    assert corr.original_value == (orig_norm if orig_norm is not None else orig_raw)

    # 3. SoD: lead cannot self-approve the fact or their own correction
    with pytest.raises(ApiException) as exc_self_fact:
        service.approve_fact(actor=lead, fact_id=target_fact.fact_id, reason="Self-approving")
    assert exc_self_fact.value.status_code == 403
    assert exc_self_fact.value.code == "SOD_VIOLATION"

    # Even if an auditor submits a correction, that same auditor cannot approve their own correction
    other_fact = next(
        f for f in detail.facts if f.fact_id != target_fact.fact_id and f.evidence is not None
    )
    auditor_corr = service.submit_correction(
        actor=auditor,
        fact_id=other_fact.fact_id,
        corrected_value="NET-60",
        reason="Check self-approval SoD",
    )
    with pytest.raises(ApiException) as exc_self_corr:
        service.decide_correction(
            actor=auditor,
            correction_id=auditor_corr.correction_id,
            decision="APPROVE",
            note="Self-approve attempt",
        )
    assert exc_self_corr.value.status_code == 403
    assert exc_self_corr.value.code == "SOD_VIOLATION"

    # 4. Independent auditor approves lead's correction
    decided = service.decide_correction(
        actor=auditor,
        correction_id=corr.correction_id,
        decision="APPROVE",
        note="Verified against executed PDF page 1",
    )
    assert decided.approval_status == CorrectionApprovalStatus.APPROVED

    # Original AI values remain 100% immutable; effective_value updated
    updated_fact = store.get_fact(tenant_id=str(TENANT_A), fact_id=target_fact.fact_id)
    assert updated_fact is not None
    assert updated_fact.original_extracted_value == orig_raw
    assert updated_fact.original_normalized_value == orig_norm
    assert updated_fact.effective_value == "MSA-2026-8801-REV1"
    assert updated_fact.reviewer_status == ReviewDecisionStatus.APPROVED

    # 5. Invalid transition from terminal APPROVED -> REJECTED blocked with 409
    with pytest.raises(ApiException) as exc_terminal:
        service.reject_fact(actor=auditor, fact_id=target_fact.fact_id, reason="Late reject")
    assert exc_terminal.value.status_code == 409
    assert exc_terminal.value.code == "INVALID_REVIEW_TRANSITION"

    # 6. Correction history & audit trail preserved
    history = service.list_correction_history(actor=auditor, fact_id=target_fact.fact_id)
    assert len(history) == 1
    assert history[0].audit_reference.startswith("aud_doc_")
    assert len(store.list_audits(tenant_id=str(TENANT_A))) >= 4


# ── Test 4: Contract Obligation Approval Gates & Escalation ──────────────────


def test_04_contract_obligation_approval_gates_and_escalation():
    store = InMemoryExtractionReviewStore()
    service = ExtractionReviewService(store)
    detail = _seed_contract_run(service, str(TENANT_A), unsigned=False)
    ob = detail.obligations[0]

    lead = _make_user(
        org_id=TENANT_A, role="PROCUREMENT_LEAD", name="Alice Lead", email="alice@a.test"
    )
    vp = _make_user(
        org_id=TENANT_A, role="VP_PROCUREMENT", name="Victor VP", email="vp@a.test"
    )

    # Cannot promote unreviewed obligation directly
    with pytest.raises(ApiException) as exc_unreviewed:
        service.decide_obligation_candidate(
            actor=vp, obligation_id=ob.candidate_id, decision="PROMOTE", reason="Skip review"
        )
    assert exc_unreviewed.value.status_code == 409
    assert exc_unreviewed.value.code == "OBLIGATION_APPROVAL_GATE_BLOCKED"

    # Approve candidate (by lead)
    approved_ob = service.decide_obligation_candidate(
        actor=lead,
        obligation_id=ob.candidate_id,
        decision="APPROVE",
        reason="Clause 4.2 verified",
    )
    assert approved_ob.review_status == ObligationReviewStatus.APPROVED_CANDIDATE
    assert approved_ob.promoted_obligation_id is None

    # SoD: lead cannot promote the same obligation they just approved
    with pytest.raises(ApiException) as exc_sod_promote:
        service.decide_obligation_candidate(
            actor=lead,
            obligation_id=ob.candidate_id,
            decision="PROMOTE",
            reason="Self-promote",
        )
    assert exc_sod_promote.value.status_code == 403
    assert exc_sod_promote.value.code == "SOD_VIOLATION"

    # Independent VP promotes approved obligation from EXECUTED_AGREEMENT
    promoted = service.decide_obligation_candidate(
        actor=vp,
        obligation_id=ob.candidate_id,
        decision="PROMOTE",
        reason="Authoritative activation approved by VP",
    )
    assert promoted.review_status == ObligationReviewStatus.PROMOTED_TO_OBLIGATION
    assert promoted.promoted_obligation_id is not None

    # Unsigned draft obligations can NEVER be promoted even after candidate approval
    draft_detail = _seed_contract_run(service, str(TENANT_A), unsigned=True)
    draft_ob = draft_detail.obligations[0]
    service.decide_obligation_candidate(
        actor=lead, obligation_id=draft_ob.candidate_id, decision="APPROVE", reason="Reviewed draft"
    )
    with pytest.raises(ApiException) as exc_draft:
        service.decide_obligation_candidate(
            actor=vp, obligation_id=draft_ob.candidate_id, decision="PROMOTE", reason="Promote draft"
        )
    assert exc_draft.value.status_code == 409
    assert exc_draft.value.code == "UNSIGNED_CONTRACT_OBLIGATION_BLOCKED"

    # Escalate ambiguous contractual interpretation on run
    escalated_run = service.escalate_run(
        actor=vp,
        run_id=draft_detail.run.run_id,
        reason="Conflicting draft signature block requires legal counsel review",
        clause_reference="Clause 4.2",
    )
    assert escalated_run.review_status == ReviewDecisionStatus.ESCALATED


# ── Test 5: FastAPI HTTP Endpoint Smoke & RBAC Verification ──────────────────


def test_05_fastapi_review_endpoints_end_to_end():
    store = InMemoryExtractionReviewStore()
    service = ExtractionReviewService(store)
    detail = _seed_contract_run(service, str(TENANT_A))
    fact_id = next(f.fact_id for f in detail.facts if f.evidence is not None)

    auditor = _make_user(
        org_id=TENANT_A, role="COMPLIANCE_AUDITOR", name="Clara Auditor", email="clara@a.test"
    )

    app = create_app()
    app.dependency_overrides[get_extraction_review_service] = lambda: service
    app.dependency_overrides[get_current_user] = lambda: auditor
    client = TestClient(app)

    r_pending = client.get("/api/v1/doc-intel/review/pending")
    assert r_pending.status_code == 200
    assert len(r_pending.json()["data"]) == 1

    r_detail = client.get(f"/api/v1/doc-intel/review/runs/{detail.run.run_id}")
    assert r_detail.status_code == 200
    assert "storage_key" not in r_detail.json()["data"]["run"]

    r_ev = client.get(f"/api/v1/doc-intel/review/facts/{fact_id}/evidence")
    assert r_ev.status_code == 200
    assert r_ev.json()["data"]["tenant_id"] == str(TENANT_A)

    r_approve = client.post(
        f"/api/v1/doc-intel/review/facts/{fact_id}/approve",
        json={"reason": "Verified via API against PDF page 1"},
    )
    assert r_approve.status_code == 200
    assert r_approve.json()["data"]["reviewer_status"] == "APPROVED"
