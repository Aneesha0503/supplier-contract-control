"""Phase 1 — Task 13: Contract Knowledge Model & Obligation Lifecycle Test Suite.

Covers all 20 backend verification requirements using controlled synthetic fixtures,
mocked dependencies, FastAPI TestClient, multi-threaded concurrency tests, and
PostgreSQL RLS verification on existing Migration 0001–0009 contract/obligation tables.
Zero live source calls, zero live ingestion, zero schema modifications.
"""
from __future__ import annotations

import concurrent.futures
import hashlib
import os
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.core.schemas import ApiException
from app.core.security import CurrentUser, ROLE_PERMISSIONS, get_current_user
from app.main import create_app
from app.modules.contracts.knowledge.schemas import (
    AmendmentLifecycleState,
    AuthorityStatus,
    ClauseCategory,
    ContractType,
    ContractingParty,
    EvidenceProvenance,
    ExecutionStatus,
    ObligationCategory,
    ObligationLifecycleState,
    OriginType,
    SeverityLevel,
    VersionKind,
)
from app.api.v1.contract_knowledge import get_contract_knowledge_service
from app.modules.contracts.knowledge.service import ContractKnowledgeService
from app.modules.doc_intel.extraction_schemas import ContractAuthorityStatus
from app.modules.doc_intel.review_schemas import (
    ObligationReviewStatus,
    PersistedObligationCandidateDTO,
)

SHA_A = hashlib.sha256(b"contract-doc-a").hexdigest()
SHA_B = hashlib.sha256(b"contract-doc-b").hexdigest()
SHA_C = hashlib.sha256(b"contract-doc-c").hexdigest()


def _make_user(role: str, org_id=None, name: str = "Test User") -> CurrentUser:
    oid = org_id or uuid4()
    return CurrentUser(
        id=uuid4(),
        organization_id=oid,
        home_organization_id=oid,
        email=f"{role.lower()}_{uuid4().hex[:6]}@scc.example",
        full_name=name,
        title=role,
        role=role,
        jti=uuid4(),
        token_exp=datetime.now(timezone.utc) + timedelta(hours=1),
    )


def _prov(doc_id: str, sha: str, page: int = 1, excerpt: str = "Clause excerpt") -> EvidenceProvenance:
    return EvidenceProvenance(
        source_system="ApexDMS",
        source_record_id=f"dms-{doc_id}",
        document_id=doc_id,
        document_sha256=sha,
        page=page,
        paragraph="4.2",
        table_ref="Schedule-A",
        cell_ref="R2C3",
        extraction_run_id="ext_run_001",
        excerpt=excerpt,
    )


def test_01_contract_creation_version_history_and_immutability():
    svc = ContractKnowledgeService()
    org = uuid4()
    vp = _make_user("VP_PROCUREMENT", org, "VP Reviewer")

    ctr = svc.register_contract(
        actor=vp,
        supplier_id="sup-101",
        supplier_name="Meridian Precision Castings Ltd.",
        contract_reference="MSA-2026-001",
        title="Master Supply Agreement — Turbine Housings",
        contract_type=ContractType.MASTER_SERVICE_AGREEMENT,
        effective_date=date(2026, 1, 1),
        expiry_date=date(2027, 12, 31),
        execution_status=ExecutionStatus.EXECUTED,
        governing_currency="USD",
        contract_value=Decimal("2500000.0000"),
        payment_terms="Net 45",
        delivery_terms="DDP Plant-01",
        source_record_id="DMS-CTR-001",
        original_document_refs=["DOC-MSA-001"],
        provenance=[_prov("DOC-MSA-001", SHA_A)],
        initial_document_sha256=SHA_A,
        initial_terms_snapshot={"unit_price_usd": "412.0000", "payment_terms": "Net 45"},
    )
    assert ctr.authority_status == AuthorityStatus.AUTHORITATIVE
    assert ctr.contract_value == Decimal("2500000.0000")

    versions = svc.list_versions(actor=vp, contract_id=ctr.contract_id)
    assert len(versions) == 1
    v1 = versions[0]
    assert v1.version_number == "v1.0"
    assert v1.is_finalized is True

    # Finalized version snapshot must be immutable
    with pytest.raises(ApiException) as exc:
        svc.repo.save_version(
            v1.model_copy(update={"terms_snapshot": {"unit_price_usd": "999.0000"}})
        )
    assert exc.value.code == "CONTRACT_VERSION_IMMUTABLE"

    # Adding v2.0 preserves v1.0 and links supersession
    v2 = svc.add_contract_version(
        actor=vp,
        contract_id=ctr.contract_id,
        version_number="v2.0",
        version_kind=VersionKind.RENEWAL,
        effective_date=date(2026, 6, 1),
        source_record_id="DMS-CTR-001-V2",
        execution_status=ExecutionStatus.EXECUTED,
        supersedes_version_id=v1.version_id,
        document_sha256=SHA_B,
        terms_snapshot={"unit_price_usd": "425.0000", "payment_terms": "Net 60"},
        provenance=[_prov("DOC-MSA-001-V2", SHA_B)],
    )
    all_versions = svc.list_versions(actor=vp, contract_id=ctr.contract_id)
    assert len(all_versions) == 2
    assert all_versions[0].superseded_by_version_id == v2.version_id
    assert all_versions[0].terms_snapshot["unit_price_usd"] == "412.0000"


def test_02_amendment_lifecycle_unsigned_rejection_and_effective_date_precedence():
    svc = ContractKnowledgeService()
    org = uuid4()
    lead = _make_user("PROCUREMENT_LEAD", org, "Procurement Lead")
    auditor = _make_user("COMPLIANCE_AUDITOR", org, "Compliance Auditor")
    vp = _make_user("VP_PROCUREMENT", org, "VP Approver")

    ctr = svc.register_contract(
        actor=vp,
        supplier_id="sup-101",
        supplier_name="Meridian Precision",
        contract_reference="MSA-2026-002",
        title="Supply Agreement",
        contract_type=ContractType.PURCHASE_AGREEMENT,
        effective_date=date(2026, 1, 1),
        expiry_date=date(2026, 12, 31),
        execution_status=ExecutionStatus.EXECUTED,
        source_record_id="DMS-CTR-002",
        initial_document_sha256=SHA_A,
        initial_terms_snapshot={"unit_price_usd": "400.0000", "payment_terms": "Net 45"},
    )

    # Create amendment with EARLIER effective date but LATER upload timestamp to prove upload time is ignored
    amd_future = svc.create_amendment(
        actor=lead,
        contract_id=ctr.contract_id,
        amendment_reference="AMD-01",
        amendment_number=1,
        title="Q3 Price Adjustment",
        effective_date=date(2026, 7, 1),
        changed_clauses=["Clause 5.1"],
        original_terms={"unit_price_usd": "400.0000"},
        proposed_revised_terms={"unit_price_usd": "430.0000"},
        uploaded_at=datetime(2026, 1, 10, tzinfo=timezone.utc),
        evidence_references=[_prov("DOC-AMD-01", SHA_B)],
    )

    # Unsigned DRAFT cannot become EFFECTIVE directly
    with pytest.raises(ApiException) as exc:
        svc.transition_amendment(
            actor=vp,
            contract_id=ctr.contract_id,
            amendment_id=amd_future.amendment_id,
            target_state=AmendmentLifecycleState.EFFECTIVE,
        )
    assert exc.value.code == "UNSIGNED_AMENDMENT_CANNOT_BE_EFFECTIVE"

    # Walk valid lifecycle: DRAFT -> SUBMITTED -> UNDER_REVIEW -> APPROVED
    svc.transition_amendment(
        actor=lead,
        contract_id=ctr.contract_id,
        amendment_id=amd_future.amendment_id,
        target_state=AmendmentLifecycleState.SUBMITTED,
    )
    svc.transition_amendment(
        actor=auditor,
        contract_id=ctr.contract_id,
        amendment_id=amd_future.amendment_id,
        target_state=AmendmentLifecycleState.UNDER_REVIEW,
    )
    # SoD: lead (submitter) cannot approve own amendment
    with pytest.raises(ApiException) as sod_exc:
        svc.transition_amendment(
            actor=lead,
            contract_id=ctr.contract_id,
            amendment_id=amd_future.amendment_id,
            target_state=AmendmentLifecycleState.APPROVED,
        )
    assert sod_exc.value.code in ("FORBIDDEN_RBAC", "SOD_VIOLATION")

    approved = svc.transition_amendment(
        actor=auditor,
        contract_id=ctr.contract_id,
        amendment_id=amd_future.amendment_id,
        target_state=AmendmentLifecycleState.APPROVED,
    )
    # Approved-but-unsigned must remain PENDING_EXECUTION and not alter terms
    assert approved.authority_status == AuthorityStatus.PENDING_EXECUTION
    res_before_exec = svc.resolve_authority(
        actor=vp, contract_id=ctr.contract_id, as_of_date=date(2026, 8, 1)
    )
    assert res_before_exec.effective_terms["unit_price_usd"] == "400.0000"

    # Execute with signed document evidence
    svc.transition_amendment(
        actor=vp,
        contract_id=ctr.contract_id,
        amendment_id=amd_future.amendment_id,
        target_state=AmendmentLifecycleState.EXECUTED,
        executed_document_ref="DOC-AMD-01-SIGNED",
        executed_document_sha256=SHA_B,
    )

    # Before 2026-07-01: executed amendment is PENDING_EFFECTIVE_DATE, base terms still govern
    res_june = svc.resolve_authority(
        actor=vp, contract_id=ctr.contract_id, as_of_date=date(2026, 6, 15)
    )
    assert res_june.effective_terms["unit_price_usd"] == "400.0000"
    amd_assess_june = [a for a in res_june.assessments if a.entity_id == amd_future.amendment_id][0]
    assert amd_assess_june.authority_status == AuthorityStatus.PENDING_EFFECTIVE_DATE

    # On/after 2026-07-01: executed amendment is AUTHORITATIVE and updates terms
    res_july = svc.resolve_authority(
        actor=vp, contract_id=ctr.contract_id, as_of_date=date(2026, 7, 15)
    )
    assert res_july.effective_terms["unit_price_usd"] == "430.0000"
    assert amd_future.amendment_id in res_july.applied_amendment_ids

    # After 2026-12-31: expired
    res_expired = svc.resolve_authority(
        actor=vp, contract_id=ctr.contract_id, as_of_date=date(2027, 2, 1)
    )
    assert res_expired.overall_authority_status == AuthorityStatus.EXPIRED


def test_03_conflicting_amendments_detected_and_human_resolved():
    svc = ContractKnowledgeService()
    org = uuid4()
    lead = _make_user("PROCUREMENT_LEAD", org)
    auditor = _make_user("COMPLIANCE_AUDITOR", org)
    vp = _make_user("VP_PROCUREMENT", org)

    ctr = svc.register_contract(
        actor=vp,
        supplier_id="sup-102",
        supplier_name="Apex Forgings",
        contract_reference="MSA-2026-003",
        title="Forgings Agreement",
        contract_type=ContractType.PURCHASE_AGREEMENT,
        effective_date=date(2026, 1, 1),
        execution_status=ExecutionStatus.EXECUTED,
        source_record_id="DMS-CTR-003",
        initial_document_sha256=SHA_A,
        initial_terms_snapshot={"payment_terms": "Net 45"},
    )

    # Two executed amendments on the SAME effective_date modifying the SAME clause/term without supersession
    amds = []
    for idx, terms in enumerate([{"payment_terms": "Net 60"}, {"payment_terms": "Net 30"}], start=1):
        a = svc.create_amendment(
            actor=lead,
            contract_id=ctr.contract_id,
            amendment_reference=f"AMD-CONFLICT-{idx}",
            amendment_number=idx,
            title=f"Payment Terms Change {idx}",
            effective_date=date(2026, 4, 1),
            changed_clauses=["Clause 7.1 Payment Terms"],
            original_terms={"payment_terms": "Net 45"},
            proposed_revised_terms=terms,
            evidence_references=[_prov(f"DOC-CNF-{idx}", SHA_B if idx == 1 else SHA_C)],
        )
        svc.transition_amendment(actor=lead, contract_id=ctr.contract_id, amendment_id=a.amendment_id, target_state=AmendmentLifecycleState.SUBMITTED)
        svc.transition_amendment(actor=auditor, contract_id=ctr.contract_id, amendment_id=a.amendment_id, target_state=AmendmentLifecycleState.UNDER_REVIEW)
        svc.transition_amendment(actor=auditor, contract_id=ctr.contract_id, amendment_id=a.amendment_id, target_state=AmendmentLifecycleState.APPROVED)
        svc.transition_amendment(
            actor=vp,
            contract_id=ctr.contract_id,
            amendment_id=a.amendment_id,
            target_state=AmendmentLifecycleState.EXECUTED,
            executed_document_ref=f"DOC-CNF-{idx}-SIGNED",
            executed_document_sha256=SHA_B if idx == 1 else SHA_C,
        )
        amds.append(a)

    res = svc.resolve_authority(actor=vp, contract_id=ctr.contract_id, as_of_date=date(2026, 5, 1))
    assert res.overall_authority_status == AuthorityStatus.CONFLICTED
    assert len(res.conflicts) == 1
    conflict = res.conflicts[0]
    # Engine must NOT silently auto-resolve
    assert res.effective_terms["payment_terms"] == "Net 45"

    # Human resolves conflict in favor of AMD-CONFLICT-1 (Net 60)
    resolved_cnf = svc.resolve_conflict(
        actor=auditor,
        contract_id=ctr.contract_id,
        conflict_id=conflict.conflict_id,
        winning_entity_id=amds[0].amendment_id,
        resolution_rationale="Legal confirmed AMD-CONFLICT-1 supersedes AMD-CONFLICT-2.",
    )
    assert resolved_cnf.winning_entity_id == amds[0].amendment_id

    res_after = svc.resolve_authority(actor=vp, contract_id=ctr.contract_id, as_of_date=date(2026, 5, 1))
    assert res_after.overall_authority_status == AuthorityStatus.AUTHORITATIVE
    assert res_after.effective_terms["payment_terms"] == "Net 60"


def test_04_obligation_lifecycle_ai_gate_supersession_and_clauses():
    svc = ContractKnowledgeService()
    org = uuid4()
    lead = _make_user("PROCUREMENT_LEAD", org)
    auditor = _make_user("COMPLIANCE_AUDITOR", org)
    vp = _make_user("VP_PROCUREMENT", org)

    ctr = svc.register_contract(
        actor=vp,
        supplier_id="sup-103",
        supplier_name="Nordic Bearings AB",
        contract_reference="MSA-2026-004",
        title="Bearings Quality & Delivery Agreement",
        contract_type=ContractType.QUALITY_AGREEMENT,
        effective_date=date(2026, 1, 1),
        execution_status=ExecutionStatus.EXECUTED,
        source_record_id="DMS-CTR-004",
        initial_document_sha256=SHA_A,
    )
    v1 = svc.list_versions(actor=vp, contract_id=ctr.contract_id)[0]

    # Ambiguous clause must preserve original text and NOT auto-convert to deterministic rules
    amb_clause = svc.register_clause(
        actor=lead,
        contract_id=ctr.contract_id,
        contract_version_id=v1.version_id,
        clause_ref="Clause 9.4",
        clause_category=ClauseCategory.DELIVERY_SCHEDULE,
        original_clause_text="Supplier shall use commercially reasonable efforts to deliver promptly.",
        normalized_terms={"lead_time_days": 5},
        is_ambiguous=True,
        ambiguity_note="No numeric lead time specified.",
        source_location=_prov("DOC-004", SHA_A, page=6),
    )
    assert amb_clause.original_clause_text.startswith("Supplier shall use")
    assert amb_clause.normalized_terms == {}

    # Register AI-extracted obligation
    obl = svc.register_obligation(
        actor=lead,
        contract_id=ctr.contract_id,
        contract_version_id=v1.version_id,
        category=ObligationCategory.QUALITY,
        title="ISO 9001 Certificate per Shipment",
        responsible_party="Nordic Bearings AB",
        beneficiary="SCC Manufacturing Corp",
        expected_action="Provide batch inspection certificate with < 1.5% defect rate.",
        expected_value=Decimal("1.5000"),
        unit_of_measurement="PERCENT",
        severity=SeverityLevel.HIGH,
        origin_type=OriginType.AI_EXTRACTED,
        provenance=[_prov("DOC-004", SHA_A, page=4)],
    )
    assert obl.lifecycle_state == ObligationLifecycleState.PENDING_REVIEW

    # AI cannot approve its own extracted obligation
    with pytest.raises(ApiException) as ai_exc:
        svc.review_obligation(
            actor=vp,
            obligation_id=obl.obligation_id,
            decision="APPROVE",
            rationale="Auto-approve attempt",
            is_ai_actor=True,
        )
    assert ai_exc.value.code == "AI_REVIEW_GATE_REQUIRED"

    # Generic correction cannot bypass FSM to mutate lifecycle_state
    with pytest.raises(ApiException) as bypass_exc:
        svc.correct_obligation(
            actor=auditor,
            obligation_id=obl.obligation_id,
            corrections={"lifecycle_state": "ACTIVE"},
            reason="Illegal bypass",
        )
    assert bypass_exc.value.code == "ARBITRARY_STATE_CHANGE_FORBIDDEN"

    # SoD: proposer (lead) cannot approve own obligation
    with pytest.raises(ApiException) as sod_exc:
        svc.review_obligation(
            actor=lead,
            obligation_id=obl.obligation_id,
            decision="APPROVE",
            rationale="Self-approval attempt",
        )
    assert sod_exc.value.code == "SOD_VIOLATION"

    # Independent human approval -> ACTIVE -> BREACHED
    svc.review_obligation(
        actor=auditor,
        obligation_id=obl.obligation_id,
        decision="APPROVE",
        rationale="Verified against Clause 4.2.",
    )
    active = svc.transition_obligation(
        actor=vp,
        obligation_id=obl.obligation_id,
        target_state=ObligationLifecycleState.ACTIVE,
        reason="Contract is authoritative and effective.",
        as_of_date=date(2026, 2, 1),
    )
    assert active.lifecycle_state == ObligationLifecycleState.ACTIVE
    assert active.authority_status == AuthorityStatus.AUTHORITATIVE

    breached = svc.transition_obligation(
        actor=vp,
        obligation_id=obl.obligation_id,
        target_state=ObligationLifecycleState.BREACHED,
        reason="QMS reported 3.2% defect rate.",
    )
    assert breached.lifecycle_state == ObligationLifecycleState.BREACHED

    # BREACHED must NEVER silently transition to FULFILLED
    with pytest.raises(ApiException) as breach_exc:
        svc.transition_obligation(
            actor=vp,
            obligation_id=obl.obligation_id,
            target_state=ObligationLifecycleState.FULFILLED,
            reason="Attempting silent overwrite",
        )
    assert breach_exc.value.code == "BREACHED_OBLIGATION_CANNOT_BECOME_FULFILLED"

    # Supersession must retain replacement link
    obl2 = svc.register_obligation(
        actor=lead,
        contract_id=ctr.contract_id,
        contract_version_id=v1.version_id,
        category=ObligationCategory.QUALITY,
        title="Revised ISO 9001 Certificate (0.5% cap)",
        responsible_party="Nordic Bearings AB",
        beneficiary="SCC Manufacturing Corp",
        expected_action="Tightened defect cap under CAPA.",
        supersedes_obligation_id=obl.obligation_id,
    )
    superseded = svc.transition_obligation(
        actor=vp,
        obligation_id=obl.obligation_id,
        target_state=ObligationLifecycleState.SUPERSEDED,
        reason="Replaced by tightened quality obligation.",
        superseded_by_obligation_id=obl2.obligation_id,
    )
    assert superseded.superseded_by_obligation_id == obl2.obligation_id
    history = svc.list_obligation_history(actor=vp, obligation_id=obl.obligation_id)
    assert len(history) == 5

    # Task 8/8B ExtractionReview candidate promotion gate: unreviewed candidate blocked
    unreviewed_cand = PersistedObligationCandidateDTO(
        candidate_id="cand_001",
        run_id="run_001",
        tenant_id=str(org),
        document_id="DOC-004",
        authority_status=ContractAuthorityStatus.EXECUTED_AGREEMENT,
        category="DELIVERY",
        clause_reference="Clause 6.1",
        summary="Supplier must meet 98% On-Time Delivery.",
        responsible_party="Nordic Bearings AB",
        threshold_or_target=">= 98% OTD",
        confidence=0.94,
        review_status=ObligationReviewStatus.PENDING_REVIEW,
    )
    with pytest.raises(ApiException) as gate_exc:
        svc.promote_from_extraction_candidate(
            actor=vp,
            contract_id=ctr.contract_id,
            candidate=unreviewed_cand,
            category=ObligationCategory.DELIVERY,
            responsible_party="Nordic Bearings AB",
            beneficiary="SCC Manufacturing Corp",
            expected_action="Maintain 98% OTD.",
        )
    assert gate_exc.value.code == "AI_REVIEW_GATE_REQUIRED"

    # Approved candidate from EXECUTED agreement promotes cleanly with independent reviewer
    approved_cand = unreviewed_cand.model_copy(
        update={
            "review_status": ObligationReviewStatus.APPROVED_CANDIDATE,
            "reviewed_by_id": str(auditor.id),
        }
    )
    promoted = svc.promote_from_extraction_candidate(
        actor=vp,
        contract_id=ctr.contract_id,
        candidate=approved_cand,
        category=ObligationCategory.DELIVERY,
        responsible_party="Nordic Bearings AB",
        beneficiary="SCC Manufacturing Corp",
        expected_action="Maintain 98% OTD.",
    )
    assert promoted.lifecycle_state == ObligationLifecycleState.APPROVED
    assert promoted.extraction_candidate_id == "cand_001"


def test_05_concurrent_approval_tenant_isolation_audit_immutability_and_api():
    svc = ContractKnowledgeService()
    org_a = uuid4()
    org_b = uuid4()
    lead_a = _make_user("PROCUREMENT_LEAD", org_a, "Lead A")
    vp_a = _make_user("VP_PROCUREMENT", org_a, "VP A")
    aud_a = _make_user("COMPLIANCE_AUDITOR", org_a, "Auditor A")
    vp_b = _make_user("VP_PROCUREMENT", org_b, "VP B")

    ctr = svc.register_contract(
        actor=vp_a,
        supplier_id="sup-200",
        supplier_name="Tenant A Supplier",
        contract_reference="MSA-A-001",
        title="Tenant A Contract",
        contract_type=ContractType.SUPPLIER_CONTRACT,
        effective_date=date(2026, 1, 1),
        execution_status=ExecutionStatus.EXECUTED,
        source_record_id="DMS-A-001",
        initial_document_sha256=SHA_A,
    )
    obl = svc.register_obligation(
        actor=lead_a,
        contract_id=ctr.contract_id,
        category=ObligationCategory.PRICING,
        title="Fixed Unit Pricing",
        responsible_party="Tenant A Supplier",
        beneficiary="Org A",
        expected_action="Invoice at contracted unit price.",
    )

    # Concurrent approval attempts: only ONE must succeed, the other must fail cleanly
    def _attempt_approve(u: CurrentUser):
        return svc.review_obligation(
            actor=u,
            obligation_id=obl.obligation_id,
            decision="APPROVE",
            rationale="Concurrent approval check.",
        )

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_attempt_approve, vp_a)
        f2 = pool.submit(_attempt_approve, aud_a)
        results = []
        errors = []
        for f in (f1, f2):
            try:
                results.append(f.result())
            except ApiException as exc:
                errors.append(exc)
    assert len(results) == 1
    assert len(errors) == 1
    assert errors[0].code == "INVALID_OBLIGATION_TRANSITION"

    # Tenant isolation: Org B cannot read Org A's contract, obligations, or evidence
    with pytest.raises(ApiException) as iso_exc:
        svc.get_contract_detail(actor=vp_b, contract_id=ctr.contract_id)
    assert iso_exc.value.status_code == 404

    with pytest.raises(ApiException) as iso_obl:
        svc.get_obligation(actor=vp_b, obligation_id=obl.obligation_id)
    assert iso_obl.value.status_code == 404

    # Audit immutability
    events = svc.repo.list_audit_events(tenant_id=str(org_a), contract_id=ctr.contract_id)
    assert len(events) >= 2
    with pytest.raises(ApiException) as aud_exc:
        svc.repo.mutate_audit_event(events[0].event_id)
    assert aud_exc.value.code == "AUDIT_LOG_IMMUTABLE"
    with pytest.raises(ApiException) as aud_del:
        svc.repo.delete_audit_event(events[0].event_id)
    assert aud_del.value.code == "AUDIT_LOG_IMMUTABLE"

    # FastAPI HTTP API verification (RBAC, detail, authority, evidence)
    app = create_app()
    app.dependency_overrides[get_contract_knowledge_service] = lambda: svc
    app.dependency_overrides[get_current_user] = lambda: vp_a
    client = TestClient(app)

    list_res = client.get("/api/v1/contract-knowledge/contracts")
    assert list_res.status_code == 200
    assert len(list_res.json()["data"]) == 1

    auth_res = client.get(f"/api/v1/contract-knowledge/contracts/{ctr.contract_id}/authoritative-terms")
    assert auth_res.status_code == 200
    assert auth_res.json()["data"]["overall_authority_status"] == "AUTHORITATIVE"

    ev_res = client.get(f"/api/v1/contract-knowledge/contracts/{ctr.contract_id}/evidence")
    assert ev_res.status_code == 200
    assert ev_res.json()["data"]["contractReference"] == "MSA-A-001"

    # Switch to Tenant B via override -> 404 isolated
    app.dependency_overrides[get_current_user] = lambda: vp_b
    iso_http = client.get(f"/api/v1/contract-knowledge/contracts/{ctr.contract_id}")
    assert iso_http.status_code == 404


def test_06_postgres_rls_on_existing_contracts_and_obligations_tables(pg_engine):
    """Verify PostgreSQL RLS isolation on existing contracts & obligations tables."""
    with pg_engine.connect() as conn:
        # Verify RLS is ENABLED and FORCED on contracts, contract_versions, contract_amendments, obligations
        rows = conn.execute(
            text(
                "SELECT relname, relrowsecurity, relforcerowsecurity "
                "FROM pg_class "
                "WHERE relname IN ('contracts', 'contract_versions', 'contract_amendments', 'obligations') "
                "ORDER BY relname"
            )
        ).fetchall()
        assert len(rows) == 4
        for relname, rls_enabled, rls_forced in rows:
            assert rls_enabled is True, f"RLS not enabled on {relname}"
            assert rls_forced is True, f"RLS not forced on {relname}"

        # With random non-existent org context under scc_app, zero rows are visible
        random_org = str(uuid4())
        conn.execute(text("SELECT set_config('app.current_org_id', :org, true)"), {"org": random_org})
        ctr_cnt = conn.execute(text("SELECT count(*) FROM contracts")).scalar_one()
        obl_cnt = conn.execute(text("SELECT count(*) FROM obligations")).scalar_one()
        assert ctr_cnt == 0
        assert obl_cnt == 0
        conn.rollback()
