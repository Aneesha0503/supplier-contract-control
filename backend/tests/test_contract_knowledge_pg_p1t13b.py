"""Phase 1 — Task 13B: Disposable PostgreSQL Persistence, Concurrency & Hardening Suite.

Spins up an isolated, ephemeral PostgreSQL database (`scc_t13b_disposable_<hex>`),
applies Migrations 0001–0009 via Alembic plus proposed Migration 0013 (staged in
`backend/alembic/proposed/0013_contract_knowledge_model.py`) ONLY inside the
disposable database, verifies all 18 database-level requirements under the
unprivileged `scc_app` runtime role, and drops the disposable database on teardown.

Development (`supplier_contract_control`) and shared test (`supplier_contract_control_test`)
databases are NEVER modified.
"""
from __future__ import annotations

import concurrent.futures
import hashlib
import importlib.util
import os
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.core.database import Base, clear_rls_context, get_db, set_rls_org_context
from app.core.schemas import ApiException
from app.core.security import CurrentUser, get_current_user
from app.main import create_app
from app.models.entities import Organization, Supplier, User
from app.modules.contracts.knowledge.postgres_repository import (
    PostgresContractKnowledgeRepository,
)
from app.modules.contracts.knowledge.schemas import (
    AmendmentLifecycleState,
    AuthorityStatus,
    ClauseCategory,
    ContractType,
    EvidenceProvenance,
    ExecutionStatus,
    ObligationCategory,
    ObligationLifecycleState,
    OriginType,
)
from app.modules.contracts.knowledge.service import ContractKnowledgeService
from app.modules.doc_intel.extraction_schemas import ContractAuthorityStatus
from app.modules.doc_intel.postgres_review_repository import (
    PostgresExtractionReviewRepository,
)
from app.modules.doc_intel.review_schemas import (
    ObligationReviewStatus,
    PersistedObligationCandidateDTO,
)
from tests.conftest import sync_test_runtime_privileges

BACKEND_DIR = Path(__file__).resolve().parent.parent

SHA_1 = hashlib.sha256(b"pg-doc-1").hexdigest()
SHA_2 = hashlib.sha256(b"pg-doc-2").hexdigest()
SHA_3 = hashlib.sha256(b"pg-doc-3").hexdigest()


def _run_alembic(admin_db_url: str, *args: str) -> subprocess.CompletedProcess[str]:
    alembic_exe = Path(sys.executable).parent / ("alembic.exe" if os.name == "nt" else "alembic")
    env = {**os.environ, "DATABASE_URL": admin_db_url}
    return subprocess.run(
        [str(alembic_exe), *args],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _make_user(user_id: UUID, org_id: UUID, role: str, name: str) -> CurrentUser:
    return CurrentUser(
        id=user_id,
        organization_id=org_id,
        home_organization_id=org_id,
        email=f"{role.lower()}_{user_id.hex[:6]}@scc.example",
        full_name=name,
        title=role,
        role=role,
        jti=uuid4(),
        token_exp=datetime.now(timezone.utc) + timedelta(hours=1),
    )


def _prov(doc_id: str, sha: str) -> EvidenceProvenance:
    return EvidenceProvenance(
        source_system="ApexDMS",
        source_record_id=f"dms-{doc_id}",
        document_id=doc_id,
        document_sha256=sha,
        page=2,
        paragraph="5.1",
        extraction_run_id="run_pg_001",
        excerpt="Authoritative clause excerpt.",
    )


@pytest.fixture(scope="module")
def disposable_pg():
    """Create ephemeral PostgreSQL DB, apply 0001–0009, verify 0009, apply 0010, yield, drop on exit."""
    db_name = f"scc_t13d_disposable_test_{uuid4().hex[:8]}"
    pg_host = os.environ.get("PGHOST", "localhost")
    pg_port = os.environ.get("PGPORT", "5432")
    admin_maint_url = f"postgresql+psycopg://postgres:postgres@{pg_host}:{pg_port}/postgres"
    admin_db_url = f"postgresql+psycopg://postgres:postgres@{pg_host}:{pg_port}/{db_name}"
    app_db_url = f"postgresql+psycopg://scc_app:scc_app_password@{pg_host}:{pg_port}/{db_name}"

    maint_eng = create_engine(admin_maint_url, isolation_level="AUTOCOMMIT", future=True)
    with maint_eng.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{db_name}"'))

    try:
        # 1. Initialize fresh disposable DB to 0009_document_extraction_history
        res_0009 = _run_alembic(admin_db_url, "upgrade", "0009_document_extraction_history")
        assert res_0009.returncode == 0, f"Alembic 0001-0009 failed:\n{res_0009.stdout}\n{res_0009.stderr}"

        adm_eng = create_engine(admin_db_url, future=True)
        with adm_eng.connect() as conn:
            cur_rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            assert cur_rev == "0009_document_extraction_history"

        # 2. Apply Migration 0010 via Alembic inside disposable DB ONLY
        res_0010 = _run_alembic(admin_db_url, "upgrade", "0010_contract_knowledge_model")
        assert res_0010.returncode == 0, f"Alembic 0010 failed:\n{res_0010.stdout}\n{res_0010.stderr}"

        with adm_eng.connect() as conn:
            cur_rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            assert cur_rev == "0010_contract_knowledge_model"

        # 3. Sync test runtime privileges (C2: must NOT restore revoked UPDATE/DELETE grants!)
        sync_test_runtime_privileges(adm_eng)

        # 4. Seed two isolated tenants (Org A & Org B), suppliers, and users
        org_a, org_b = uuid4(), uuid4()
        sup_a, sup_b = uuid4(), uuid4()
        lead_a_id, aud_a_id, vp_a_id, vp_b_id = uuid4(), uuid4(), uuid4(), uuid4()

        AdmSession = sessionmaker(bind=adm_eng, autocommit=False, autoflush=False)
        with AdmSession() as s:
            s.execute(text("SELECT set_config('app.rls_bypass', 'on', true)"))
            s.add_all(
                [
                    Organization(id=org_a, code="ORG-A", name="Tenant A Manufacturing"),
                    Organization(id=org_b, code="ORG-B", name="Tenant B Manufacturing"),
                ]
            )
            s.flush()
            s.add_all(
                [
                    Supplier(id=sup_a, organization_id=org_a, code="SUP-A", legal_name="Meridian Castings", country="US", category="Castings"),
                    Supplier(id=sup_b, organization_id=org_b, code="SUP-B", legal_name="Other Supplier", country="DE", category="Bearings"),
                    User(id=lead_a_id, organization_id=org_a, email="lead_a@scc.example", full_name="Lead A", title="Lead", role="PROCUREMENT_LEAD", password_hash="x"),
                    User(id=aud_a_id, organization_id=org_a, email="aud_a@scc.example", full_name="Auditor A", title="Auditor", role="COMPLIANCE_AUDITOR", password_hash="x"),
                    User(id=vp_a_id, organization_id=org_a, email="vp_a@scc.example", full_name="VP A", title="VP", role="VP_PROCUREMENT", password_hash="x"),
                    User(id=vp_b_id, organization_id=org_b, email="vp_b@scc.example", full_name="VP B", title="VP", role="VP_PROCUREMENT", password_hash="x"),
                ]
            )
            s.commit()

        adm_eng.dispose()
        yield {
            "db_name": db_name,
            "admin_url": admin_db_url,
            "app_url": app_db_url,
            "org_a": org_a,
            "org_b": org_b,
            "sup_a": sup_a,
            "sup_b": sup_b,
            "lead_a": _make_user(lead_a_id, org_a, "PROCUREMENT_LEAD", "Lead A"),
            "aud_a": _make_user(aud_a_id, org_a, "COMPLIANCE_AUDITOR", "Auditor A"),
            "vp_a": _make_user(vp_a_id, org_a, "VP_PROCUREMENT", "VP A"),
            "vp_b": _make_user(vp_b_id, org_b, "VP_PROCUREMENT", "VP B"),
        }
    finally:
        with maint_eng.connect() as conn:
            conn.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :d AND pid <> pg_backend_pid()"
                ),
                {"d": db_name},
            )
            conn.execute(text(f'DROP DATABASE IF EXISTS "{db_name}"'))
        maint_eng.dispose()


def test_01_full_persistence_restart_recovery_and_fastapi_postgres(disposable_pg):
    """Covers requirements 1, 2, 3, 4, 5, 6, 7, 8, 18 (persistence, restart recovery, immutability, rollback)."""
    app_url = disposable_pg["app_url"]
    vp_a = disposable_pg["vp_a"]
    lead_a = disposable_pg["lead_a"]
    aud_a = disposable_pg["aud_a"]
    sup_a = str(disposable_pg["sup_a"])

    # ── Process 1: Create contract, version, amendments, conflict, clause, obligation & transitions ──
    eng1 = create_engine(app_url, future=True)
    Session1 = sessionmaker(bind=eng1, autocommit=False, autoflush=False)

    with Session1() as db:
        svc = ContractKnowledgeService(repository=PostgresContractKnowledgeRepository(db))
        ctr = svc.register_contract(
            actor=vp_a,
            supplier_id=sup_a,
            supplier_name="Meridian Castings",
            contract_reference="MSA-PG-001",
            title="PostgreSQL Durable Supply Agreement",
            contract_type=ContractType.MASTER_SERVICE_AGREEMENT,
            effective_date=date(2026, 1, 1),
            expiry_date=date(2027, 12, 31),
            execution_status=ExecutionStatus.EXECUTED,
            contract_value=Decimal("1500000.0000"),
            source_record_id="DMS-PG-001",
            initial_document_sha256=SHA_1,
            initial_terms_snapshot={"payment_terms": "Net 45", "unit_price": "412.0000"},
            provenance=[_prov("DOC-PG-001", SHA_1)],
        )
        v1 = svc.list_versions(actor=vp_a, contract_id=ctr.contract_id)[0]

        # Clause persistence (preserves original verbatim text)
        cls = svc.register_clause(
            actor=lead_a,
            contract_id=ctr.contract_id,
            contract_version_id=v1.version_id,
            clause_ref="Clause 5.1",
            clause_category=ClauseCategory.PAYMENT_TERMS,
            original_clause_text="Buyer shall remit undisputed invoices within 45 calendar days.",
            normalized_terms={"net_days": 45},
            source_location=_prov("DOC-PG-001", SHA_1),
        )

        # Two conflicting executed amendments on same effective_date -> persisted in contract_conflicts
        for idx, terms in enumerate([{"payment_terms": "Net 60"}, {"payment_terms": "Net 30"}], start=1):
            amd = svc.create_amendment(
                actor=lead_a,
                contract_id=ctr.contract_id,
                amendment_reference=f"AMD-PG-{idx}",
                amendment_number=idx,
                title=f"Payment Amendment {idx}",
                effective_date=date(2026, 5, 1),
                changed_clauses=["Clause 5.1"],
                original_terms={"payment_terms": "Net 45"},
                proposed_revised_terms=terms,
                evidence_references=[_prov(f"DOC-AMD-{idx}", SHA_2 if idx == 1 else SHA_3)],
            )
            svc.transition_amendment(actor=lead_a, contract_id=ctr.contract_id, amendment_id=amd.amendment_id, target_state=AmendmentLifecycleState.SUBMITTED)
            svc.transition_amendment(actor=aud_a, contract_id=ctr.contract_id, amendment_id=amd.amendment_id, target_state=AmendmentLifecycleState.UNDER_REVIEW)
            svc.transition_amendment(actor=aud_a, contract_id=ctr.contract_id, amendment_id=amd.amendment_id, target_state=AmendmentLifecycleState.APPROVED)
            svc.transition_amendment(
                actor=vp_a,
                contract_id=ctr.contract_id,
                amendment_id=amd.amendment_id,
                target_state=AmendmentLifecycleState.EXECUTED,
                executed_document_ref=f"DOC-AMD-{idx}-SIGNED",
                executed_document_sha256=SHA_2 if idx == 1 else SHA_3,
            )

        auth_res = svc.resolve_authority(actor=vp_a, contract_id=ctr.contract_id, as_of_date=date(2026, 6, 1))
        assert auth_res.overall_authority_status == AuthorityStatus.CONFLICTED
        assert len(auth_res.conflicts) == 1

        # Obligation lifecycle persistence + failed transition rollback check
        obl = svc.register_obligation(
            actor=lead_a,
            contract_id=ctr.contract_id,
            contract_version_id=v1.version_id,
            category=ObligationCategory.QUALITY,
            title="Zero-Defect Batch Cert",
            responsible_party="Meridian Castings",
            beneficiary="Tenant A Manufacturing",
            expected_action="Submit batch certificate.",
            provenance=[_prov("DOC-PG-001", SHA_1)],
        )
        # Failed transition (AI self-approval) must rollback cleanly with no state change
        with pytest.raises(ApiException) as ai_exc:
            svc.review_obligation(actor=vp_a, obligation_id=obl.obligation_id, decision="APPROVE", rationale="AI attempt", is_ai_actor=True)
        assert ai_exc.value.code == "AI_REVIEW_GATE_REQUIRED"
        assert svc.get_obligation(actor=vp_a, obligation_id=obl.obligation_id).lifecycle_state == ObligationLifecycleState.PENDING_REVIEW

        # Valid human approval
        svc.review_obligation(actor=aud_a, obligation_id=obl.obligation_id, decision="APPROVE", rationale="Verified clause 5.1")

        saved_ctr_id = ctr.contract_id
        saved_obl_id = obl.obligation_id
        saved_cls_id = cls.clause_id

    # Dispose Process 1 completely to simulate full application restart!
    eng1.dispose()

    # ── Process 2 (Fresh Engine + Fresh FastAPI App): Verify 100% Restart Recovery ──
    eng2 = create_engine(app_url, future=True)
    Session2 = sessionmaker(bind=eng2, autocommit=False, autoflush=False)

    app = create_app()

    def _override_db():
        s = Session2()
        try:
            yield s
        finally:
            clear_rls_context(s)
            s.close()

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_current_user] = lambda: vp_a

    with TestClient(app) as client:
        detail_res = client.get(f"/api/v1/contract-knowledge/contracts/{saved_ctr_id}?asOfDate=2026-06-01")
        assert detail_res.status_code == 200
        body = detail_res.json()["data"]
        assert body["contract"]["contract_reference"] == "MSA-PG-001"
        assert len(body["versions"]) == 1
        assert len(body["amendments"]) == 2
        assert len(body["clauses"]) == 1
        assert body["clauses"][0]["clause_id"] == saved_cls_id
        assert len(body["conflicts"]) == 1
        assert body["authority"]["overall_authority_status"] == "CONFLICTED"
        assert len(body["auditHistory"]) >= 5

        hist_res = client.get(f"/api/v1/contract-knowledge/contracts/{saved_ctr_id}/authority-history")
        assert hist_res.status_code == 200
        assert len(hist_res.json()["data"]) >= 1

        obl_hist_res = client.get(f"/api/v1/contract-knowledge/obligations/{saved_obl_id}/history")
        assert obl_hist_res.status_code == 200
        assert len(obl_hist_res.json()["data"]) == 2

    eng2.dispose()


def test_02_rls_cross_tenant_fk_grants_and_append_only_triggers(disposable_pg):
    """Covers requirements 3, 9, 10, 11, 12 (RLS, cross-tenant FK rejection, grants, append-only triggers)."""
    app_url = disposable_pg["app_url"]
    admin_url = disposable_pg["admin_url"]
    org_a, org_b = disposable_pg["org_a"], disposable_pg["org_b"]
    vp_a, vp_b = disposable_pg["vp_a"], disposable_pg["vp_b"]

    eng = create_engine(app_url, future=True)
    AppSession = sessionmaker(bind=eng, autocommit=False, autoflush=False)

    # 1. Verify Tenant B sees ZERO records belonging to Tenant A under PostgreSQL RLS
    with AppSession() as db:
        svc = ContractKnowledgeService(repository=PostgresContractKnowledgeRepository(db))
        assert len(svc.list_contracts(actor=vp_a)) >= 1
        assert len(svc.list_contracts(actor=vp_b)) == 0
        ctr_a = svc.list_contracts(actor=vp_a)[0]
        with pytest.raises(ApiException) as iso_exc:
            svc.get_contract_detail(actor=vp_b, contract_id=ctr_a.contract_id)
        assert iso_exc.value.status_code == 404

    # 2. Verify cross-tenant composite FK rejects Org B inserting a clause pointing to Org A's contract
    with AppSession() as db:
        set_rls_org_context(db, org_b)
        with pytest.raises(IntegrityError):
            db.execute(
                text(
                    "INSERT INTO public.contract_clauses "
                    "(id, organization_id, contract_id, contract_version_id, clause_ref, clause_category, original_clause_text) "
                    "VALUES (:id, :org_b, :ctr_a, :ver_id, 'C1', 'PAYMENT_TERMS', 'Cross-tenant probe')"
                ),
                {
                    "id": uuid4(),
                    "org_b": org_b,
                    "ctr_a": UUID(ctr_a.contract_id),
                    "ver_id": uuid4(),
                },
            )
        db.rollback()

    # 3. Verify least-privilege grants & append-only immutability under scc_app
    with AppSession() as db:
        set_rls_org_context(db, org_a)
        for stmt in (
            "DELETE FROM public.contracts WHERE organization_id = :org",
            "DELETE FROM public.obligations WHERE organization_id = :org",
            "DELETE FROM public.contract_clauses WHERE organization_id = :org",
            "UPDATE public.audit_logs SET details = 'tampered' WHERE organization_id = :org",
            "DELETE FROM public.audit_logs WHERE organization_id = :org",
            "UPDATE public.obligation_state_transitions SET reason = 'tampered' WHERE organization_id = :org",
            "DELETE FROM public.obligation_state_transitions WHERE organization_id = :org",
            "UPDATE public.contract_authority_resolutions SET overall_authority_status = 'EXPIRED' WHERE organization_id = :org",
            "DELETE FROM public.contract_versions WHERE organization_id = :org",
        ):
            with pytest.raises(ProgrammingError):
                db.execute(text(stmt), {"org": org_a})
            db.rollback()
            set_rls_org_context(db, org_a)

    # 4. Verify RLS ENABLE + FORCE on all new Migration 0013 tables via postgres catalog
    adm_eng = create_engine(admin_url, future=True)
    with adm_eng.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class "
                "WHERE relname IN ('contract_clauses','obligation_state_transitions','contract_authority_resolutions','contract_conflicts') "
                "ORDER BY relname"
            )
        ).fetchall()
        assert len(rows) == 4
        for relname, rls_on, rls_force in rows:
            assert rls_on is True and rls_force is True, f"RLS not ENABLE+FORCE on {relname}"
    adm_eng.dispose()
    eng.dispose()


def test_03_concurrent_multi_session_approvals_and_amendment_transitions(disposable_pg):
    """Covers requirements 13 & 14: concurrent approval & amendment transitions across separate DB sessions."""
    app_url = disposable_pg["app_url"]
    vp_a = disposable_pg["vp_a"]
    lead_a = disposable_pg["lead_a"]
    aud_a = disposable_pg["aud_a"]

    eng = create_engine(app_url, future=True, pool_size=6)
    SessionFactory = sessionmaker(bind=eng, autocommit=False, autoflush=False)

    with SessionFactory() as db:
        svc = ContractKnowledgeService(repository=PostgresContractKnowledgeRepository(db))
        ctr = svc.list_contracts(actor=vp_a)[0]
        v1 = svc.list_versions(actor=vp_a, contract_id=ctr.contract_id)[0]
        obl = svc.register_obligation(
            actor=lead_a,
            contract_id=ctr.contract_id,
            contract_version_id=v1.version_id,
            category=ObligationCategory.DELIVERY,
            title="Concurrent Approval Target",
            responsible_party="Meridian Castings",
            beneficiary="Tenant A Manufacturing",
            expected_action="Deliver within 10 business days.",
        )
        amd = svc.create_amendment(
            actor=lead_a,
            contract_id=ctr.contract_id,
            amendment_reference="AMD-CONC-01",
            amendment_number=9,
            title="Concurrent Transition Target",
            effective_date=date(2026, 9, 1),
            changed_clauses=["Clause 2.1"],
            original_terms={"lead_time": 14},
            proposed_revised_terms={"lead_time": 10},
        )
        svc.transition_amendment(actor=lead_a, contract_id=ctr.contract_id, amendment_id=amd.amendment_id, target_state=AmendmentLifecycleState.SUBMITTED)
        svc.transition_amendment(actor=aud_a, contract_id=ctr.contract_id, amendment_id=amd.amendment_id, target_state=AmendmentLifecycleState.UNDER_REVIEW)
        ctr_id, obl_id, amd_id = ctr.contract_id, obl.obligation_id, amd.amendment_id

    # Two independent PostgreSQL sessions attempt to approve the exact same obligation concurrently
    def _approve_obl(actor: CurrentUser):
        with SessionFactory() as s:
            svc = ContractKnowledgeService(repository=PostgresContractKnowledgeRepository(s))
            return svc.review_obligation(
                actor=actor, obligation_id=obl_id, decision="APPROVE", rationale="Multi-session concurrent approval"
            )

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_approve_obl, vp_a)
        f2 = pool.submit(_approve_obl, aud_a)
        ok, err = [], []
        for f in (f1, f2):
            try:
                ok.append(f.result())
            except ApiException as exc:
                err.append(exc)
    assert len(ok) == 1
    assert len(err) == 1
    assert err[0].code == "INVALID_OBLIGATION_TRANSITION"

    # Two independent PostgreSQL sessions attempt to approve the exact same amendment concurrently
    def _approve_amd(actor: CurrentUser):
        with SessionFactory() as s:
            svc = ContractKnowledgeService(repository=PostgresContractKnowledgeRepository(s))
            return svc.transition_amendment(
                actor=actor, contract_id=ctr_id, amendment_id=amd_id, target_state=AmendmentLifecycleState.APPROVED
            )

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_approve_amd, vp_a)
        f2 = pool.submit(_approve_amd, aud_a)
        ok2, err2 = [], []
        for f in (f1, f2):
            try:
                ok2.append(f.result())
            except ApiException as exc:
                err2.append(exc)
    assert len(ok2) == 1
    assert len(err2) == 1
    assert err2[0].code == "INVALID_AMENDMENT_TRANSITION"

    eng.dispose()


def test_04_unified_task8b_and_task13_obligation_promotion_and_duplicate_prevention(disposable_pg):
    """Covers requirements 15, 16, 17: Task 8B & Task 13 shared PostgreSQL obligation + duplicate prevention."""
    app_url = disposable_pg["app_url"]
    org_a = disposable_pg["org_a"]
    vp_a = disposable_pg["vp_a"]
    aud_a = disposable_pg["aud_a"]

    eng = create_engine(app_url, future=True)
    SessionFactory = sessionmaker(bind=eng, autocommit=False, autoflush=False)

    with SessionFactory() as db:
        set_rls_org_context(db, org_a)
        ck_svc = ContractKnowledgeService(repository=PostgresContractKnowledgeRepository(db))
        ctr = ck_svc.list_contracts(actor=vp_a)[0]
        v1 = ck_svc.list_versions(actor=vp_a, contract_id=ctr.contract_id)[0]

        candidate = PersistedObligationCandidateDTO(
            candidate_id=f"cand_shared_{uuid4().hex[:8]}",
            run_id=str(uuid4()),
            tenant_id=str(org_a),
            document_id="DOC-PG-001",
            authority_status=ContractAuthorityStatus.EXECUTED_AGREEMENT,
            category="CERTIFICATION",
            clause_reference="Clause 8.2",
            summary="Maintain AS9100 aerospace quality certification.",
            responsible_party="Meridian Castings",
            threshold_or_target="Valid annual certificate",
            confidence=0.96,
            review_status=ObligationReviewStatus.APPROVED_CANDIDATE,
            reviewed_by_id=str(aud_a.id),
        )

        # Promote via Task 8B PostgresExtractionReviewRepository
        review_repo = PostgresExtractionReviewRepository(db)
        promoted_id = review_repo.create_promoted_obligation(
            tenant_id=str(org_a),
            candidate=candidate,
            actor=vp_a,
            contract_id=ctr.contract_id,
            contract_version_id=v1.version_id,
        )
        db.commit()

        # Verify Task 13 ContractKnowledgeService immediately sees the EXACT same PostgreSQL obligation & transition
        loaded = ck_svc.get_obligation(actor=vp_a, obligation_id=promoted_id)
        assert loaded.extraction_candidate_id == candidate.candidate_id
        assert loaded.lifecycle_state == ObligationLifecycleState.APPROVED
        transitions = ck_svc.list_obligation_history(actor=vp_a, obligation_id=promoted_id)
        assert len(transitions) == 1
        assert transitions[0].new_state == ObligationLifecycleState.APPROVED

        # Attempting to promote the SAME candidate via Task 13 must be blocked (duplicate prevention)
        with pytest.raises(ApiException) as dup_13:
            ck_svc.promote_from_extraction_candidate(
                actor=vp_a,
                contract_id=ctr.contract_id,
                candidate=candidate,
                category=ObligationCategory.CERTIFICATION,
                responsible_party="Meridian Castings",
                beneficiary="Tenant A Manufacturing",
                expected_action="Maintain AS9100 certification.",
                contract_version_id=v1.version_id,
            )
        assert dup_13.value.code == "DUPLICATE_OBLIGATION_PROMOTION"

        # Attempting to promote the SAME candidate again via Task 8B must also be blocked
        with pytest.raises(ApiException) as dup_8b:
            review_repo.create_promoted_obligation(
                tenant_id=str(org_a),
                candidate=candidate,
                actor=vp_a,
                contract_id=ctr.contract_id,
                contract_version_id=v1.version_id,
            )
        assert dup_8b.value.code == "DUPLICATE_OBLIGATION_PROMOTION"

    eng.dispose()


def test_05_metadata_parity_trigger_isolation_downgrade_reupgrade_and_single_head(disposable_pg):
    """Covers Task 13D Sections 3, 4, 5, 7, 8:
    - Single-head Alembic graph verification (`0010_contract_knowledge_model`)
    - Unified `Base.metadata` parity against live disposable PostgreSQL schema
    - Scoped trigger function `prevent_ck_append_only_mutation()`
    - `sync_test_runtime_privileges()` regression check (never restores revoked UPDATE/DELETE)
    - Safe `downgrade` 0010 -> 0009 removing ONLY 0010 objects while preserving 0008/0009 & existing records
    - Clean re-upgrade 0009 -> 0010
    """
    admin_url = disposable_pg["admin_url"]
    adm_eng = create_engine(admin_url, future=True)

    # 1. Verify Alembic single-head status
    heads_res = _run_alembic(admin_url, "heads")
    assert heads_res.returncode == 0
    head_lines = [ln.strip() for ln in heads_res.stdout.splitlines() if ln.strip()]
    assert len(head_lines) == 1
    assert head_lines[0].startswith("0013_correlation_persistence")

    # 2. Verify SQLAlchemy Base.metadata parity for all 4 new tables & additive obligations columns
    expected_tables = {
        "contract_clauses",
        "obligation_state_transitions",
        "contract_authority_resolutions",
        "contract_conflicts",
    }
    assert expected_tables.issubset(set(Base.metadata.tables.keys()))

    insp = inspect(adm_eng)
    db_tables = set(insp.get_table_names(schema="public"))
    assert expected_tables.issubset(db_tables)

    obl_meta_cols = set(Base.metadata.tables["obligations"].columns.keys())
    obl_db_cols = {c["name"] for c in insp.get_columns("obligations", schema="public")}
    assert obl_meta_cols == obl_db_cols

    for tbl in expected_tables:
        meta_cols = set(Base.metadata.tables[tbl].columns.keys())
        db_cols = {c["name"] for c in insp.get_columns(tbl, schema="public")}
        assert meta_cols == db_cols, f"Column mismatch on {tbl}: meta={meta_cols ^ db_cols}"

    # 3. Verify scoped trigger function `prevent_ck_append_only_mutation` exists (not generic name)
    with adm_eng.connect() as conn:
        funcs = {
            r[0]
            for r in conn.execute(
                text(
                    "SELECT proname FROM pg_proc WHERE proname IN "
                    "('prevent_ck_append_only_mutation', 'prevent_append_only_mutation')"
                )
            ).fetchall()
        }
        assert "prevent_ck_append_only_mutation" in funcs
        assert "prevent_append_only_mutation" not in funcs

        # 4. Re-run sync_test_runtime_privileges() and prove revoked privileges are NOT restored
        sync_test_runtime_privileges(adm_eng)
        grants = {
            row[0]: set(row[1].split(", "))
            for row in conn.execute(
                text(
                    "SELECT table_name, string_agg(privilege_type, ', ' ORDER BY privilege_type) "
                    "FROM information_schema.role_table_grants "
                    "WHERE grantee = 'scc_app' AND table_name IN ("
                    "'contract_versions','audit_logs','obligation_state_transitions',"
                    "'contract_authority_resolutions','contracts','contract_amendments',"
                    "'obligations','document_obligation_candidates','contract_clauses','contract_conflicts') "
                    "GROUP BY table_name"
                )
            ).fetchall()
        }
        for append_tbl in (
            "contract_versions",
            "audit_logs",
            "obligation_state_transitions",
            "contract_authority_resolutions",
        ):
            assert grants[append_tbl] == {"INSERT", "SELECT"}, f"Unexpected grants on {append_tbl}: {grants[append_tbl]}"
        for prot_tbl in (
            "contracts",
            "contract_amendments",
            "obligations",
            "document_obligation_candidates",
            "contract_clauses",
            "contract_conflicts",
        ):
            assert "DELETE" not in grants[prot_tbl], f"DELETE leaked onto {prot_tbl}"

        # Record existing contract count before downgrade
        pre_ctr_count = conn.execute(text("SELECT count(*) FROM public.contracts")).scalar_one()
        assert pre_ctr_count >= 1

    # 5. Downgrade 0010 -> 0009 and verify ONLY 0010 objects are removed while 0008/0009 & data remain intact
    down_res = _run_alembic(admin_url, "downgrade", "0009_document_extraction_history")
    assert down_res.returncode == 0, f"Downgrade failed:\n{down_res.stdout}\n{down_res.stderr}"

    insp_after_down = inspect(adm_eng)
    db_tables_down = set(insp_after_down.get_table_names(schema="public"))
    for tbl in expected_tables:
        assert tbl not in db_tables_down, f"{tbl} still present after downgrade"
    with adm_eng.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0009_document_extraction_history"
        assert conn.execute(text("SELECT count(*) FROM public.contracts")).scalar_one() == pre_ctr_count
        # 0008 and 0009 triggers must remain untouched
        preserved_triggers = {
            r[0]
            for r in conn.execute(
                text(
                    "SELECT tgname FROM pg_trigger WHERE NOT tgisinternal AND tgname IN "
                    "('trg_contract_versions_immutable','trg_doc_review_decisions_append_only','trg_audit_logs_immutable')"
                )
            ).fetchall()
        }
        assert preserved_triggers == {
            "trg_contract_versions_immutable",
            "trg_doc_review_decisions_append_only",
            "trg_audit_logs_immutable",
        }
        # Scoped 0010 function must be cleanly dropped
        assert (
            conn.execute(
                text("SELECT count(*) FROM pg_proc WHERE proname = 'prevent_ck_append_only_mutation'")
            ).scalar_one()
            == 0
        )

    # 6. Re-upgrade 0009 -> 0010 and confirm clean single head
    reup_res = _run_alembic(admin_url, "upgrade", "0010_contract_knowledge_model")
    assert reup_res.returncode == 0, f"Re-upgrade failed:\n{reup_res.stdout}\n{reup_res.stderr}"
    with adm_eng.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0010_contract_knowledge_model"
        assert conn.execute(text("SELECT count(*) FROM public.contracts")).scalar_one() == pre_ctr_count
    adm_eng.dispose()
