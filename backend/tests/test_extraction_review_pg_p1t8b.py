"""Phase 1, Task 8B — Durable PostgreSQL Persistence, RLS, Immutability & Concurrency Tests.

Runs against the dedicated PostgreSQL test database (`supplier_contract_control_test`)
using the non-superuser runtime role (`scc_app`) so PostgreSQL RLS policies, composite
foreign keys, immutability triggers, and DB-level SoD constraints are genuinely enforced.
"""
from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DatabaseError, IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import create_db_engine, set_rls_org_context
from app.core.schemas import ApiException
from app.core.security import CurrentUser, get_current_user
from app.models.doc_intel_persistence import (
    DocumentExtractedFact,
    DocumentExtractionRun,
    DocumentFactCorrection,
    DocumentObligationCandidate,
    DocumentReviewDecision,
)
from app.models.entities import Contract, Document, Obligation, Organization, User
from app.modules.doc_intel.extraction_engine import SemanticExtractionEngine
from app.modules.doc_intel.llm_provider import DeterministicMockLlmProvider
from app.modules.doc_intel.postgres_review_repository import PostgresExtractionReviewRepository
from app.modules.doc_intel.review_schemas import (
    CorrectionApprovalStatus,
    ObligationReviewStatus,
    ReviewDecisionStatus,
)
from app.modules.doc_intel.review_workflow import ExtractionReviewService
from app.modules.doc_intel.schemas import (
    DocumentProvenance,
    ParsedBlock,
    ParsedDocumentResult,
    ParsedPage,
)
from tests.conftest import TEST_DATABASE_URL


def _current_user_from_orm(user: User) -> CurrentUser:
    return CurrentUser(
        id=user.id,
        organization_id=user.organization_id,
        home_organization_id=user.organization_id,
        email=user.email,
        full_name=user.full_name,
        title=user.title,
        role=user.role,
        jti=uuid4(),
        token_exp=datetime.now(timezone.utc) + timedelta(hours=1),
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


def _persist_sample_contract_run(db: Session, *, org_id, doc: Document):
    text_body = (
        f"MASTER SUPPLY AGREEMENT {doc.document_code}\n"
        "Status: EXECUTED AGREEMENT\n"
        "Supplier: Precision Forgings GmbH\n"
        "Effective Date: 2026-01-01\n"
        "Expiration Date: 2028-12-31\n"
        "Currency: USD\n"
        "Unit Price: $412.00 per unit\n"
        "Clause 4.2 Delivery SLA: Supplier shall maintain >= 98.5% on-time delivery.\n"
    )
    sha = hashlib.sha256(text_body.encode("utf-8")).hexdigest()
    parsed = ParsedDocumentResult(
        provenance=DocumentProvenance(
            tenant_id=str(org_id),
            document_id=str(doc.id),
            document_version=doc.version,
            storage_key=f"tenants/{org_id}/documents/{doc.id}/{doc.version}/internal-secret.pdf",
            sha256=sha,
            original_filename=doc.file_name,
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
                        text=text_body,
                        page_number=1,
                        paragraph_index=0,
                        text_origin="NATIVE_TEXT",
                    )
                ],
            )
        ],
    )

    def _handler(task: str, framed: str) -> dict:
        return {
            "authority_status": "EXECUTED_AGREEMENT",
            "contract_number": _ef(doc.document_code, parsed, doc.document_code),
            "supplier_name": _ef("Precision Forgings GmbH", parsed, "Precision Forgings GmbH"),
            "effective_date": _ef("2026-01-01", parsed, "2026-01-01", "DATE"),
            "expiration_date": _ef("2028-12-31", parsed, "2028-12-31", "DATE"),
            "contract_currency": _ef("USD", parsed, "USD"),
            "unit_pricing": _ef("412.00", parsed, "$412.00 per unit", "MONEY"),
            "obligations": [
                {
                    "obligation_id": str(uuid4()),
                    "contract_reference": doc.document_code,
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
    service = ExtractionReviewService(PostgresExtractionReviewRepository(db))
    detail = service.persist_extraction_run(
        record,
        document_name=doc.file_name,
        document_preview_excerpt=text_body[:300],
    )
    db.commit()
    return detail


def _get_seeded_context(db: Session):
    orgs = db.execute(select(Organization).order_by(Organization.name.asc())).scalars().all()
    assert len(orgs) >= 2

    # Pick the primary seeded org that has full RBAC roles (VP_PROCUREMENT, COMPLIANCE_AUDITOR, ORG_ADMIN, etc.)
    org_a = None
    org_b = None
    by_role_a: dict[str, CurrentUser] = {}
    for candidate_org in orgs:
        set_rls_org_context(db, candidate_org.id)
        users = db.execute(select(User).where(User.organization_id == candidate_org.id)).scalars().all()
        role_map = {u.role: _current_user_from_orm(u) for u in users}
        if {"COMPLIANCE_AUDITOR", "PROCUREMENT_LEAD", "VP_PROCUREMENT", "ORG_ADMIN"}.issubset(role_map.keys()):
            org_a = candidate_org
            by_role_a = role_map
        else:
            org_b = candidate_org

    assert org_a is not None and org_b is not None

    set_rls_org_context(db, org_a.id)
    doc_a = db.execute(select(Document).where(Document.organization_id == org_a.id)).scalars().first()
    ctr_a = db.execute(select(Contract).where(Contract.organization_id == org_a.id)).scalars().first()
    assert doc_a is not None and ctr_a is not None

    set_rls_org_context(db, org_b.id)
    users_b = db.execute(select(User).where(User.organization_id == org_b.id)).scalars().all()
    actor_b = _current_user_from_orm(users_b[0])

    set_rls_org_context(db, org_a.id)
    return org_a, org_b, doc_a, ctr_a, by_role_a, actor_b


# ── Test 1: Durable PostgreSQL Persistence & Restart Survival ────────────────


def test_01_postgres_persistence_and_application_restart_survival(db_session: Session):
    org_a, _, doc_a, _, by_role_a, _ = _get_seeded_context(db_session)
    auditor = by_role_a["COMPLIANCE_AUDITOR"]

    detail = _persist_sample_contract_run(db_session, org_id=org_a.id, doc=doc_a)
    run_id = detail.run.run_id
    target_fact = next(f for f in detail.facts if f.evidence is not None and f.original_extracted_value)

    service = ExtractionReviewService(PostgresExtractionReviewRepository(db_session))
    service.approve_fact(actor=auditor, fact_id=target_fact.fact_id, reason="Verified on page 1")
    db_session.commit()

    # Simulate full application restart with a brand new SQLAlchemy engine & session
    fresh_engine = create_db_engine(TEST_DATABASE_URL)
    try:
        FreshSession = sessionmaker(autocommit=False, autoflush=False, bind=fresh_engine)
        with FreshSession() as fresh_db:
            set_rls_org_context(fresh_db, org_a.id)
            fresh_svc = ExtractionReviewService(PostgresExtractionReviewRepository(fresh_db))
            reloaded = fresh_svc.get_run_detail(actor=auditor, run_id=run_id)
            assert reloaded.run.run_id == run_id
            assert "storage_key" not in reloaded.run.model_dump(mode="json")
            reloaded_fact = next(f for f in reloaded.facts if f.fact_id == target_fact.fact_id)
            assert reloaded_fact.reviewer_status == ReviewDecisionStatus.APPROVED
            assert reloaded_fact.original_extracted_value == target_fact.original_extracted_value
            assert len(reloaded.review_history) == 1
            assert len(fresh_svc.repo.list_audits(tenant_id=str(org_a.id))) >= 1
    finally:
        fresh_engine.dispose()


# ── Test 2: PostgreSQL RLS Tenant Isolation (Non-Superuser scc_app) ──────────


def test_02_postgres_rls_enforces_strict_tenant_isolation(db_session: Session):
    org_a, org_b, doc_a, _, _, actor_b = _get_seeded_context(db_session)
    detail = _persist_sample_contract_run(db_session, org_id=org_a.id, doc=doc_a)

    # Switch transaction-local RLS context to Tenant B
    set_rls_org_context(db_session, org_b.id)
    assert db_session.execute(select(DocumentExtractionRun)).scalars().all() == []
    assert db_session.execute(select(DocumentExtractedFact)).scalars().all() == []
    assert db_session.execute(select(DocumentObligationCandidate)).scalars().all() == []

    svc_b = ExtractionReviewService(PostgresExtractionReviewRepository(db_session))
    assert svc_b.list_pending_documents(actor=actor_b) == []
    with pytest.raises(ApiException) as exc:
        svc_b.get_run_detail(actor=actor_b, run_id=detail.run.run_id)
    assert exc.value.status_code == 404


# ── Test 3: Database Immutability Triggers & DB-Level SoD Constraint ─────────


def test_03_database_immutability_triggers_and_sod_constraint(db_session: Session):
    org_a, _, doc_a, _, by_role_a, _ = _get_seeded_context(db_session)
    lead = by_role_a["PROCUREMENT_LEAD"]
    auditor = by_role_a["COMPLIANCE_AUDITOR"]

    detail = _persist_sample_contract_run(db_session, org_id=org_a.id, doc=doc_a)
    fact = next(f for f in detail.facts if f.evidence is not None and f.original_extracted_value)

    # 1. Direct SQL mutation of original_extracted_value must be blocked by PostgreSQL trigger
    with pytest.raises(DatabaseError) as exc_mut:
        db_session.execute(
            text(
                "UPDATE document_extracted_facts "
                "SET original_extracted_value = 'TAMPERED' "
                "WHERE id = :fid"
            ),
            {"fid": fact.fact_id},
        )
    assert "immutable" in str(exc_mut.value).lower()
    db_session.rollback()
    set_rls_org_context(db_session, org_a.id)

    # 2. Submit correction, then verify direct SQL self-approval is blocked by DB CHECK constraint
    svc = ExtractionReviewService(PostgresExtractionReviewRepository(db_session))
    corr = svc.submit_correction(
        actor=lead,
        fact_id=fact.fact_id,
        corrected_value="415.00",
        reason="Matched annex table",
    )
    db_session.commit()
    set_rls_org_context(db_session, org_a.id)

    with pytest.raises(IntegrityError) as exc_sod:
        db_session.execute(
            text(
                "UPDATE document_fact_corrections "
                "SET approval_status = 'APPROVED', approved_by_id = reviewer_id "
                "WHERE id = :cid"
            ),
            {"cid": corr.correction_id},
        )
    assert "ck_doc_fact_corr_sod_approver" in str(exc_sod.value)
    db_session.rollback()
    set_rls_org_context(db_session, org_a.id)

    # 3. Approve via independent auditor, then verify document_review_decisions blocks DELETE
    svc.decide_correction(
        actor=auditor,
        correction_id=corr.correction_id,
        decision="APPROVE",
        note="Independently verified",
    )
    db_session.commit()
    set_rls_org_context(db_session, org_a.id)

    with pytest.raises(DatabaseError) as exc_del:
        db_session.execute(text("DELETE FROM document_review_decisions"))
    assert "append-only" in str(exc_del.value).lower() or "permission denied" in str(exc_del.value).lower()
    db_session.rollback()


# ── Test 4: RBAC, SoD & Authoritative Obligation Promotion in PostgreSQL ─────


def test_04_rbac_sod_and_authoritative_obligation_promotion_in_postgres(db_session: Session):
    org_a, _, doc_a, ctr_a, by_role_a, _ = _get_seeded_context(db_session)
    org_admin = by_role_a["ORG_ADMIN"]
    lead = by_role_a["PROCUREMENT_LEAD"]
    vp = by_role_a["VP_PROCUREMENT"]

    detail = _persist_sample_contract_run(db_session, org_id=org_a.id, doc=doc_a)
    ob = detail.obligations[0]
    svc = ExtractionReviewService(PostgresExtractionReviewRepository(db_session))

    # Unauthorized ORG_ADMIN blocked
    with pytest.raises(ApiException) as exc_rbac:
        svc.decide_obligation_candidate(
            actor=org_admin, obligation_id=ob.candidate_id, decision="APPROVE", reason="No perm"
        )
    assert exc_rbac.value.status_code == 403

    # Lead approves candidate
    approved = svc.decide_obligation_candidate(
        actor=lead,
        obligation_id=ob.candidate_id,
        decision="APPROVE",
        reason="Clause 4.2 confirmed",
        contract_id=str(ctr_a.id),
    )
    db_session.commit()
    set_rls_org_context(db_session, org_a.id)
    assert approved.review_status == ObligationReviewStatus.APPROVED_CANDIDATE

    # Independent VP promotes candidate -> real row created in authoritative `obligations` table
    promoted = svc.decide_obligation_candidate(
        actor=vp,
        obligation_id=ob.candidate_id,
        decision="PROMOTE",
        reason="Authoritative activation",
        contract_id=str(ctr_a.id),
    )
    db_session.commit()
    set_rls_org_context(db_session, org_a.id)
    assert promoted.review_status == ObligationReviewStatus.PROMOTED_TO_OBLIGATION
    assert promoted.promoted_obligation_id is not None

    auth_ob = db_session.execute(
        select(Obligation).where(Obligation.id == promoted.promoted_obligation_id)
    ).scalar_one_or_none()
    assert auth_ob is not None
    assert auth_ob.activation_state == "VERIFIED_ACTIVE"
    assert auth_ob.verified_by_id == vp.id


# ── Test 5: Concurrent Review Requests Prevent Duplicate Decisions ───────────


def test_05_concurrent_review_decisions_prevent_duplicates(db_session: Session):
    org_a, _, doc_a, _, by_role_a, _ = _get_seeded_context(db_session)
    auditor = by_role_a["COMPLIANCE_AUDITOR"]
    vp = by_role_a["VP_PROCUREMENT"]

    org_a_id = org_a.id
    detail = _persist_sample_contract_run(db_session, org_id=org_a_id, doc=doc_a)
    fact = next(f for f in detail.facts if f.evidence is not None and f.original_extracted_value)
    fact_id = fact.fact_id

    conc_engine = create_db_engine(TEST_DATABASE_URL)
    ConcSession = sessionmaker(autocommit=False, autoflush=False, bind=conc_engine)

    def _approve_worker(actor: CurrentUser) -> str:
        with ConcSession() as s:
            set_rls_org_context(s, org_a_id)
            worker_svc = ExtractionReviewService(PostgresExtractionReviewRepository(s))
            try:
                worker_svc.approve_fact(actor=actor, fact_id=fact_id, reason="Concurrent review")
                s.commit()
                return "APPROVED"
            except ApiException as exc:
                s.rollback()
                return exc.code

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_approve_worker, auditor)
            f2 = pool.submit(_approve_worker, vp)
            outcomes = sorted([f1.result(), f2.result()])

        assert outcomes == ["APPROVED", "INVALID_REVIEW_TRANSITION"]

        # Verify strictly ONE decision row exists in document_review_decisions for this fact
        set_rls_org_context(db_session, org_a.id)
        decisions = (
            db_session.execute(
                select(DocumentReviewDecision).where(
                    DocumentReviewDecision.target_type == "EXTRACTED_FACT",
                    DocumentReviewDecision.target_id == fact.fact_id,
                )
            )
            .scalars()
            .all()
        )
        assert len(decisions) == 1
    finally:
        conc_engine.dispose()


# ── Test 6: End-to-End FastAPI HTTP Endpoints Backed by PostgreSQL ───────────


def test_06_fastapi_endpoints_backed_by_postgres(client, db_session: Session):
    from fastapi import Depends
    from app.core.database import get_db

    org_a, _, doc_a, _, by_role_a, _ = _get_seeded_context(db_session)
    auditor = by_role_a["COMPLIANCE_AUDITOR"]
    detail = _persist_sample_contract_run(db_session, org_id=org_a.id, doc=doc_a)
    fact = next(f for f in detail.facts if f.evidence is not None)

    def _override_user(db: Session = Depends(get_db)) -> CurrentUser:
        set_rls_org_context(db, auditor.organization_id)
        return auditor

    client.app.dependency_overrides[get_current_user] = _override_user
    try:
        r_pending = client.get("/api/v1/doc-intel/review/pending")
        assert r_pending.status_code == 200
        assert any(r["run_id"] == detail.run.run_id for r in r_pending.json()["data"])

        r_detail = client.get(f"/api/v1/doc-intel/review/runs/{detail.run.run_id}")
        assert r_detail.status_code == 200
        assert "storage_key" not in r_detail.json()["data"]["run"]

        r_approve = client.post(
            f"/api/v1/doc-intel/review/facts/{fact.fact_id}/approve",
            json={"reason": "Approved via PostgreSQL-backed FastAPI"},
        )
        assert r_approve.status_code == 200
        assert r_approve.json()["data"]["reviewer_status"] == "APPROVED"

        r_escalate = client.post(
            f"/api/v1/doc-intel/review/runs/{detail.run.run_id}/escalate",
            json={"reason": "Escalate ambiguous penalty cap to legal", "clause_reference": "Clause 6.1"},
        )
        assert r_escalate.status_code == 200
        assert r_escalate.json()["data"]["review_status"] == "ESCALATED"
    finally:
        client.app.dependency_overrides.pop(get_current_user, None)
