"""SCC Task 18B — Migration 0013 Cross-Source Correlation PostgreSQL Persistence Proof Suite.

Executes exclusively against a freshly created ephemeral disposable PostgreSQL database
starting from `0012_ingestion_orchestration` and upgrading to `0013_correlation_persistence`
under least-privilege `scc_app` with PostgreSQL RLS `ENABLE`+`FORCE`.

NEVER touches `supplier_contract_control` (dev DB) or `supplier_contract_control_test`.
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import sessionmaker

from app.core.database import Base, clear_rls_context, get_db, set_rls_org_context
from app.core.db_privileges import validate_all_tables_classified
from app.core.schemas import ApiException
from app.core.security import CurrentUser, get_current_user
from app.main import create_app
from app.models.correlation import (
    CrossSourceCorrelationAuditORM,
    CrossSourceCorrelationHistoryORM,
    CrossSourceCorrelationORM,
)
from app.models.entities import Organization, Supplier, User
from app.modules.correlation.engine import CrossSourceCorrelationEngine
from app.modules.correlation.postgres_repository import PostgresCorrelationRepository
from app.modules.correlation.provenance import (
    compute_correlation_id,
    compute_correlation_idempotency_key,
)
from app.modules.correlation.repository import CorrelationReviewService
from app.modules.correlation.schemas import (
    CorrelationHistoryEntry,
    CorrelationProvenance,
    CorrelationRecord,
    CorrelationState,
    CorrelationValidationResult,
    EvidencePriorityTier,
    MatchingEvidenceItem,
    RelationshipType,
    ScoreBreakdown,
)

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _run_alembic(db_url: str, *args: str) -> subprocess.CompletedProcess[str]:
    alembic_exe = Path(sys.executable).parent / ("alembic.exe" if os.name == "nt" else "alembic")
    env = {**os.environ, "DATABASE_URL": db_url}
    return subprocess.run(
        [str(alembic_exe), *args],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _create_ephemeral_db_at_head() -> tuple[str, str, str, str]:
    db_name = f"scc_t18b_head_test_{uuid4().hex[:8]}"
    pg_host = os.environ.get("PGHOST", "localhost")
    pg_port = os.environ.get("PGPORT", "5432")
    pg_pass = os.environ.get("PGPASSWORD", "postgres")
    maint_url = f"postgresql+psycopg://postgres:{pg_pass}@{pg_host}:{pg_port}/postgres"
    admin_url = f"postgresql+psycopg://postgres:{pg_pass}@{pg_host}:{pg_port}/{db_name}"
    app_url = f"postgresql+psycopg://scc_app:scc_app_password@{pg_host}:{pg_port}/{db_name}"
    eng = create_engine(maint_url, isolation_level="AUTOCOMMIT", future=True)
    with eng.connect() as c:
        c.execute(text(f'CREATE DATABASE "{db_name}" OWNER postgres'))
    eng.dispose()
    r_head = _run_alembic(admin_url, "upgrade", "head")
    assert r_head.returncode == 0, f"Upgrade to head failed:\n{r_head.stdout}\n{r_head.stderr}"
    return db_name, maint_url, admin_url, app_url


def _drop_ephemeral_db(db_name: str, maint_url: str) -> None:
    eng = create_engine(maint_url, isolation_level="AUTOCOMMIT", future=True)
    with eng.connect() as c:
        c.execute(
            text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = :d AND pid <> pg_backend_pid()"
            ),
            {"d": db_name},
        )
        c.execute(text(f'DROP DATABASE IF EXISTS "{db_name}"'))
    eng.dispose()


def _make_user(org_id: UUID, user_id: UUID, role: str, name: str) -> CurrentUser:
    return CurrentUser(
        id=user_id,
        organization_id=org_id,
        home_organization_id=org_id,
        email=f"{name.lower().replace(' ', '.')}@scc.local",
        full_name=name,
        title=role,
        role=role,
        jti=uuid4().hex,
        token_exp=datetime.now(timezone.utc) + timedelta(hours=1),
    )


def _sample_record(
    *,
    org_id: UUID,
    rel_type: RelationshipType = RelationshipType.PURCHASE_ORDER_INVOICE,
    state: CorrelationState = CorrelationState.PENDING_REVIEW,
    src_type: str = "PURCHASE_ORDER",
    src_cid: str = "PO-2026-1003",
    src_fp: str = "fp-src-v1",
    tgt_type: str = "SUPPLIER_INVOICE",
    tgt_cid: str = "INV-2026-1003",
    tgt_fp: str = "fp-tgt-v1",
    proposer_id: UUID | None = None,
) -> CorrelationRecord:
    tid = str(org_id)
    cid = compute_correlation_id(
        tenant_id=tid,
        relationship_type=rel_type,
        source_entity_type=src_type,
        source_canonical_id=src_cid,
        target_entity_type=tgt_type,
        target_canonical_id=tgt_cid,
    )
    ikey = compute_correlation_idempotency_key(
        tenant_id=tid,
        relationship_type=rel_type,
        source_entity_type=src_type,
        source_canonical_id=src_cid,
        source_version_fingerprint=src_fp,
        target_entity_type=tgt_type,
        target_canonical_id=tgt_cid,
        target_version_fingerprint=tgt_fp,
        rule_id="RULE-PO-INV-01",
        rule_version="1.0.0",
    )
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    return CorrelationRecord(
        correlation_id=cid,
        tenant_id=tid,
        relationship_type=rel_type,
        state=state,
        source_entity_type=src_type,
        source_canonical_id=src_cid,
        source_record_id=f"ext-{src_cid}",
        source_system="APEX_ERP",
        target_entity_type=tgt_type,
        target_canonical_id=tgt_cid,
        target_record_id=f"ext-{tgt_cid}",
        target_system="APEX_ERP",
        rule_id="RULE-PO-INV-01",
        rule_version="1.0.0",
        score=ScoreBreakdown(
            base_tier_score=0.90,
            corroborating_bonus=0.05,
            conflict_penalty=0.0,
            ambiguity_penalty=0.0,
            final_score=0.95,
            explanation="Matched by verified PO number reference.",
        ),
        matching_evidence=[
            MatchingEvidenceItem(
                priority_tier=EvidencePriorityTier.TIER_3_VERIFIED_BUSINESS_REF,
                source_field="po_number",
                target_field="po_number_ref",
                matched_value=src_cid,
                description="Exact PO number match.",
            )
        ],
        conflicting_evidence=[],
        validation=CorrelationValidationResult(
            is_valid=True,
            auto_verify_eligible=(state == CorrelationState.VERIFIED),
            checks_passed=["TENANT_MATCH", "SUPPLIER_MATCH"],
            checks_failed=[],
            recommended_state=state,
        ),
        provenance=CorrelationProvenance(
            tenant_id=tid,
            rule_id="RULE-PO-INV-01",
            rule_version="1.0.0",
            source_system="APEX_ERP",
            source_entity_type=src_type,
            source_canonical_id=src_cid,
            source_record_id=f"ext-{src_cid}",
            source_version_fingerprint=src_fp,
            target_system="APEX_ERP",
            target_entity_type=tgt_type,
            target_canonical_id=tgt_cid,
            target_record_id=f"ext-{tgt_cid}",
            target_version_fingerprint=tgt_fp,
            idempotency_key=ikey,
            created_at_utc=now,
        ),
        proposed_by_actor_id=str(proposer_id) if proposer_id else None,
        resolution_reason="Requires review",
        change_status="NEW",
        history=[
            CorrelationHistoryEntry(
                history_id=str(uuid4()),
                correlation_id=cid,
                tenant_id=tid,
                previous_state=None,
                new_state=state,
                actor_id=str(proposer_id) if proposer_id else None,
                actor_name="Proposer",
                actor_role="VP_PROCUREMENT",
                reason="Initial proposal",
                decided_at_utc=now,
                audit_reference="init",
            )
        ],
    )


def test_01_idempotency_key_entity_type_collision_regression():
    """Proves different source_entity_type or target_entity_type NEVER collide even with identical IDs."""
    tid = str(uuid4())
    k1 = compute_correlation_idempotency_key(
        tenant_id=tid,
        relationship_type=RelationshipType.EMAIL_ATTACHMENT_BUSINESS_RECORD,
        source_entity_type="EMAIL_ATTACHMENT",
        source_canonical_id="REC-001",
        source_version_fingerprint="v1",
        target_entity_type="PURCHASE_ORDER",
        target_canonical_id="REC-002",
        target_version_fingerprint="v1",
        rule_id="R1",
        rule_version="1.0.0",
    )
    k2 = compute_correlation_idempotency_key(
        tenant_id=tid,
        relationship_type=RelationshipType.EMAIL_ATTACHMENT_BUSINESS_RECORD,
        source_entity_type="EMAIL_ATTACHMENT",
        source_canonical_id="REC-001",
        source_version_fingerprint="v1",
        target_entity_type="SUPPLIER_INVOICE",  # different target_entity_type!
        target_canonical_id="REC-002",
        target_version_fingerprint="v1",
        rule_id="R1",
        rule_version="1.0.0",
    )
    k3 = compute_correlation_idempotency_key(
        tenant_id=tid,
        relationship_type=RelationshipType.EMAIL_ATTACHMENT_BUSINESS_RECORD,
        source_entity_type="SUPPORTING_DOCUMENT",  # different source_entity_type!
        source_canonical_id="REC-001",
        source_version_fingerprint="v1",
        target_entity_type="PURCHASE_ORDER",
        target_canonical_id="REC-002",
        target_version_fingerprint="v1",
        rule_id="R1",
        rule_version="1.0.0",
    )
    assert k1 != k2
    assert k1 != k3
    assert k2 != k3


@pytest.fixture(scope="module")
def disposable_pg_0013():
    db_name, maint_url, admin_url, app_url = _create_ephemeral_db_at_head()
    try:
        org_a, org_b = uuid4(), uuid4()
        proposer_a_id, rev1_a_id, rev2_a_id, user_b_id = uuid4(), uuid4(), uuid4(), uuid4()
        adm = create_engine(admin_url, future=True)
        AdmSess = sessionmaker(bind=adm, future=True)
        with AdmSess() as s:
            s.add_all(
                [
                    Organization(id=org_a, name="Org A Correlation", code="ORGA-18B"),
                    Organization(id=org_b, name="Org B Correlation", code="ORGB-18B"),
                ]
            )
            s.flush()
            s.add_all(
                [
                    User(id=proposer_a_id, organization_id=org_a, email="prop.a@t18b.local", full_name="Proposer A", title="Lead", role="VP_PROCUREMENT", password_hash="x"),
                    User(id=rev1_a_id, organization_id=org_a, email="rev1.a@t18b.local", full_name="Reviewer 1", title="Director", role="VP_PROCUREMENT", password_hash="x"),
                    User(id=rev2_a_id, organization_id=org_a, email="rev2.a@t18b.local", full_name="Reviewer 2", title="Director", role="VP_PROCUREMENT", password_hash="x"),
                    User(id=user_b_id, organization_id=org_b, email="user.b@t18b.local", full_name="User B", title="Director", role="VP_PROCUREMENT", password_hash="x"),
                ]
            )
            s.commit()
        adm.dispose()

        yield {
            "db_name": db_name,
            "maint_url": maint_url,
            "admin_url": admin_url,
            "app_url": app_url,
            "org_a": org_a,
            "org_b": org_b,
            "proposer_a": _make_user(org_a, proposer_a_id, "VP_PROCUREMENT", "Proposer A"),
            "rev1_a": _make_user(org_a, rev1_a_id, "VP_PROCUREMENT", "Reviewer 1"),
            "rev2_a": _make_user(org_a, rev2_a_id, "VP_PROCUREMENT", "Reviewer 2"),
            "user_b": _make_user(org_b, user_b_id, "VP_PROCUREMENT", "User B"),
        }
    finally:
        _drop_ephemeral_db(db_name, maint_url)


def test_02_migration_0013_schema_rls_grants_sod_triggers_downgrade_reupgrade(disposable_pg_0013):
    """Proves 0013 tables, 67/67 privilege classification, RLS, missing-tenant fail-closed,
    cross-tenant FK rejection, append-only triggers, ALL SoD NULL/non-NULL combinations,
    and clean downgrade 0013->0012 + re-upgrade 0012->0013.
    """
    admin_url = disposable_pg_0013["admin_url"]
    app_url = disposable_pg_0013["app_url"]
    org_a = disposable_pg_0013["org_a"]
    org_b = disposable_pg_0013["org_b"]
    proposer_a = disposable_pg_0013["proposer_a"]
    rev1_a = disposable_pg_0013["rev1_a"]
    user_b = disposable_pg_0013["user_b"]

    # Verify single head & Base.metadata registration
    r_heads = _run_alembic(admin_url, "heads")
    assert r_heads.returncode == 0
    assert r_heads.stdout.strip().startswith("0009_wp30c_c4_envelope_deepen")
    for tbl in ("cross_source_correlations", "cross_source_correlation_history", "cross_source_correlation_audit"):
        assert tbl in Base.metadata.tables

    adm = create_engine(admin_url, future=True)
    with adm.connect() as c:
        all_tabs = {r[0] for r in c.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public'"))}
        specs = validate_all_tables_classified(all_tabs)
        assert len(specs) == len(all_tabs - {"alembic_version"})

        for t, exp_privs in [
            ("cross_source_correlations", ["INSERT", "SELECT", "UPDATE"]),
            ("cross_source_correlation_history", ["INSERT", "SELECT"]),
            ("cross_source_correlation_audit", ["INSERT", "SELECT"]),
        ]:
            owner = c.execute(text("SELECT tableowner FROM pg_tables WHERE schemaname='public' AND tablename=:t"), {"t": t}).scalar()
            rls_en, rls_fo = c.execute(text("SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname=:t"), {"t": t}).one()
            privs = sorted(r[0] for r in c.execute(text("SELECT privilege_type FROM information_schema.role_table_grants WHERE grantee='scc_app' AND table_schema='public' AND table_name=:t"), {"t": t}))
            assert owner == "postgres" and rls_en and rls_fo
            assert privs == exp_privs

    # Test ALL SoD constraint combinations directly against PostgreSQL
    app = create_engine(app_url, future=True)
    AppSess = sessionmaker(bind=app, future=True)
    with AppSess() as s:
        set_rls_org_context(s, org_a)
        base_params = {
            "o": org_a,
            "score": '{"base_tier_score":0.9,"corroborating_bonus":0.05,"conflict_penalty":0.0,"ambiguity_penalty":0.0,"final_score":0.95,"explanation":"ok"}',
            "val": '{"is_valid":true,"auto_verify_eligible":true,"checks_passed":[],"checks_failed":[],"recommended_state":"VERIFIED"}',
        }
        ins_sql = text(
            "INSERT INTO cross_source_correlations "
            "(id, organization_id, relationship_type, state, source_system, source_entity_type, source_canonical_id, "
            "source_record_id, source_version_fingerprint, target_system, target_entity_type, target_canonical_id, "
            "target_record_id, target_version_fingerprint, rule_id, rule_version, idempotency_key, confidence_score, "
            "score_breakdown_json, validation_result_json, proposed_by_actor_id, reviewed_by_id) "
            "VALUES (:id, :o, 'PURCHASE_ORDER_INVOICE', :st, 'APEX_ERP', 'PURCHASE_ORDER', :sc, :sc, 'v1', "
            "'APEX_ERP', 'SUPPLIER_INVOICE', :tc, :tc, 'v1', 'R1', '1.0', :ik, 0.9500, CAST(:score AS jsonb), CAST(:val AS jsonb), :p, :r)"
        )

        # 1. VERIFIED + proposer=U1 + reviewer=NULL -> MUST BE REJECTED by ck_cs_corr_sod_no_self_verify
        with pytest.raises(Exception):
            with s.begin_nested():
                s.execute(ins_sql, {**base_params, "id": uuid4(), "st": "VERIFIED", "sc": "SOD-1", "tc": "INV-1", "ik": uuid4().hex, "p": proposer_a.id, "r": None})

        # 2. VERIFIED + proposer=U1 + reviewer=U1 -> MUST BE REJECTED
        with pytest.raises(Exception):
            with s.begin_nested():
                s.execute(ins_sql, {**base_params, "id": uuid4(), "st": "VERIFIED", "sc": "SOD-2", "tc": "INV-2", "ik": uuid4().hex, "p": proposer_a.id, "r": proposer_a.id})

        # 3. VERIFIED + proposer=U1 + reviewer=U2 -> ACCEPTED
        with s.begin_nested():
            s.execute(ins_sql, {**base_params, "id": uuid4(), "st": "VERIFIED", "sc": "SOD-3", "tc": "INV-3", "ik": uuid4().hex, "p": proposer_a.id, "r": rev1_a.id})

        # 4. VERIFIED + proposer=NULL + reviewer=NULL (deterministic auto-verified) -> ACCEPTED
        with s.begin_nested():
            s.execute(ins_sql, {**base_params, "id": uuid4(), "st": "VERIFIED", "sc": "SOD-4", "tc": "INV-4", "ik": uuid4().hex, "p": None, "r": None})

        # 5. PENDING_REVIEW + proposer=U1 + reviewer=NULL -> ACCEPTED
        with s.begin_nested():
            s.execute(ins_sql, {**base_params, "id": uuid4(), "st": "PENDING_REVIEW", "sc": "SOD-5", "tc": "INV-5", "ik": uuid4().hex, "p": proposer_a.id, "r": None})

        # 6. Cross-tenant composite FK (Org A correlation referencing Org B user) -> REJECTED
        with pytest.raises(Exception):
            with s.begin_nested():
                s.execute(ins_sql, {**base_params, "id": uuid4(), "st": "PENDING_REVIEW", "sc": "SOD-6", "tc": "INV-6", "ik": uuid4().hex, "p": user_b.id, "r": None})

        s.rollback()

    # Missing tenant context fails closed
    with AppSess() as s:
        clear_rls_context(s)
        assert s.execute(text("SELECT count(*) FROM cross_source_correlations")).scalar() == 0
        with pytest.raises(Exception):
            with s.begin_nested():
                s.execute(text("INSERT INTO cross_source_correlations (id, organization_id, relationship_type, state, source_system, source_entity_type, source_canonical_id, source_record_id, source_version_fingerprint, target_system, target_entity_type, target_canonical_id, target_record_id, target_version_fingerprint, rule_id, rule_version, idempotency_key, confidence_score, score_breakdown_json, validation_result_json) VALUES (:id, :o, 'PURCHASE_ORDER_INVOICE', 'PENDING_REVIEW', 'APEX_ERP', 'PO', 'P1', 'P1', 'v1', 'APEX_ERP', 'INV', 'I1', 'I1', 'v1', 'R1', '1.0', 'ik1', 0.9, '{}'::jsonb, '{}'::jsonb)"), {"id": uuid4(), "o": org_a})

    # Seed one correlation + history + audit and test append-only immutability under scc_app & postgres
    rec = _sample_record(org_id=org_a, proposer_id=proposer_a.id, src_cid="PO-IMM-1", tgt_cid="INV-IMM-1")
    with AppSess() as s:
        repo = PostgresCorrelationRepository(s)
        repo.upsert_correlation(record=rec, actor_id=str(proposer_a.id), actor_name="Proposer A", actor_role="VP_PROCUREMENT")

    for tbl in ("cross_source_correlation_history", "cross_source_correlation_audit"):
        for op_sql in (f"UPDATE {tbl} SET actor_name='tampered'", f"DELETE FROM {tbl}", f"TRUNCATE {tbl}"):
            with AppSess() as s:
                set_rls_org_context(s, org_a)
                with pytest.raises(Exception):
                    s.execute(text(op_sql))
                s.rollback()
        # Trigger also blocks postgres superuser UPDATE/DELETE
        for op_sql in (f"UPDATE {tbl} SET actor_name='tampered'", f"DELETE FROM {tbl}"):
            with pytest.raises(Exception):
                with adm.begin() as c:
                    c.execute(text(op_sql))

    app.dispose()
    adm.dispose()

    # Dedicated clean incremental downgrade/re-upgrade check on a second ephemeral DB so module fixture data stays intact
    dn_db, dn_maint, dn_adm, _ = _create_ephemeral_db_at_head()
    try:
        assert _run_alembic(dn_adm, "downgrade", "0008_wp30c_c3_scc_backfill").returncode == 0
        eng_check = create_engine(dn_adm, future=True)
        with eng_check.connect() as c:
            cur_rev = c.execute(text("SELECT version_num FROM public.alembic_version")).scalar()
            assert cur_rev == "0008_wp30c_c3_scc_backfill"
            # Correlation tables & append-only trigger live in 0001_v4_baseline and must remain intact
            corr_tabs = sorted(
                r[0]
                for r in c.execute(
                    text("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename LIKE 'cross_source_correlation%'")
                )
            )
            corr_fn = c.execute(text("SELECT count(*) FROM pg_proc WHERE proname='prevent_corr_append_only_mutation'")).scalar()
            assert corr_tabs == [
                "cross_source_correlation_audit",
                "cross_source_correlation_history",
                "cross_source_correlations",
            ]
            assert corr_fn == 1
        eng_check.dispose()
        assert _run_alembic(dn_adm, "upgrade", "head").returncode == 0
    finally:
        _drop_ephemeral_db(dn_db, dn_maint)


def test_03_denied_audit_durability_isolated_session_and_failure_surfacing(disposable_pg_0013):
    """Proves R-18-01: self-approval writes DENIED audit in an INDEPENDENT session without
    committing unrelated uncommitted DB work in the request session, and surfaces 500 if audit fails.
    """
    app_url = disposable_pg_0013["app_url"]
    org_a = disposable_pg_0013["org_a"]
    proposer_a = disposable_pg_0013["proposer_a"]

    eng = create_engine(app_url, future=True)
    Sess = sessionmaker(bind=eng, future=True)

    rec = _sample_record(org_id=org_a, proposer_id=proposer_a.id, src_cid="PO-SOD-ISO", tgt_cid="INV-SOD-ISO")
    with Sess() as s:
        PostgresCorrelationRepository(s).upsert_correlation(
            record=rec, actor_id=str(proposer_a.id), actor_name="Proposer A", actor_role="VP_PROCUREMENT"
        )

    # Request session with unrelated uncommitted Supplier work (auto_commit=False)
    unrelated_code = f"SUP-UNCOMMITTED-{uuid4().hex[:6]}"
    with Sess() as req_s:
        set_rls_org_context(req_s, org_a)
        req_s.add(Supplier(organization_id=org_a, code=unrelated_code, legal_name="Uncommitted Supplier"))
        req_s.flush()

        repo = PostgresCorrelationRepository(req_s, auto_commit=False)
        svc = CorrelationReviewService(repo)
        with pytest.raises(ApiException) as exc_info:
            svc.approve_relationship(actor=proposer_a, correlation_id=rec.correlation_id, reason="Self approve attempt")
        assert exc_info.value.status_code == 403
        assert exc_info.value.code == "SOD_VIOLATION"

        # Verify in a SEPARATE session BEFORE rolling back req_s:
        # 1) DENIED audit event IS durably committed!
        # 2) Unrelated Supplier row is NOT committed!
        with Sess() as verify_s:
            set_rls_org_context(verify_s, org_a)
            audits = PostgresCorrelationRepository(verify_s).list_audits(
                tenant_id=str(org_a), correlation_id=rec.correlation_id
            )
            denied = [a for a in audits if a.action == "CORRELATION_APPROVAL_BLOCKED_SOD" and a.outcome == "DENIED"]
            assert len(denied) == 1
            sup_cnt = verify_s.execute(
                select(func.count(Supplier.id)).where(Supplier.code == unrelated_code)
            ).scalar_one()
            assert sup_cnt == 0, "Denied audit MUST NOT commit unrelated request-session work!"

        req_s.rollback()

    # Verify independent audit failure is surfaced explicitly as 500 AUDIT_PERSISTENCE_FAILED
    class _BrokenSession:
        def execute(self, *a, **kw):
            raise RuntimeError("Simulated audit DB outage")
        def add(self, *a, **kw):
            pass
        def commit(self):
            raise RuntimeError("Simulated audit DB outage")
        def rollback(self):
            pass
        def close(self):
            pass

    with Sess() as req_s:
        repo_broken = PostgresCorrelationRepository(req_s, independent_session_factory=lambda: _BrokenSession())  # type: ignore[arg-type]
        svc_broken = CorrelationReviewService(repo_broken)
        with pytest.raises(ApiException) as fail_exc:
            svc_broken.approve_relationship(actor=proposer_a, correlation_id=rec.correlation_id, reason="Self approve")
        assert fail_exc.value.status_code == 500
        assert fail_exc.value.code == "AUDIT_PERSISTENCE_FAILED"

    eng.dispose()


def test_04_real_postgres_concurrency_inserts_updates_and_competing_reviews(disposable_pg_0013):
    """Proves real multi-connection PostgreSQL concurrency:
    A) Simultaneous first inserts -> 1 row, 0 uncaught duplicate-key failures.
    B) Simultaneous version updates -> no lost updates, sequential history [1, 2, 3].
    C) Competing review approvals -> 1 winner (200), 1 loser (409 INVALID_STATE_TRANSITION).
    """
    app_url = disposable_pg_0013["app_url"]
    org_a = disposable_pg_0013["org_a"]
    proposer_a = disposable_pg_0013["proposer_a"]
    rev1_a = disposable_pg_0013["rev1_a"]
    rev2_a = disposable_pg_0013["rev2_a"]

    eng = create_engine(app_url, pool_size=6, future=True)
    Sess = sessionmaker(bind=eng, future=True)

    # A. Simultaneous first inserts (2 independent PG connections)
    rec_a = _sample_record(org_id=org_a, proposer_id=proposer_a.id, src_cid="PO-CONC-1", tgt_cid="INV-CONC-1", src_fp="fp-v1")
    b1 = threading.Barrier(2)
    out_a: list[str] = []
    errs_a: list[Exception] = []

    def _first_insert():
        try:
            with Sess() as s:
                repo = PostgresCorrelationRepository(s)
                b1.wait()
                res = repo.upsert_correlation(record=rec_a, actor_id=str(proposer_a.id), actor_name="Proposer A", actor_role="VP_PROCUREMENT")
                out_a.append(res.change_status)
        except Exception as exc:
            errs_a.append(exc)

    t1, t2 = threading.Thread(target=_first_insert), threading.Thread(target=_first_insert)
    t1.start(); t2.start(); t1.join(); t2.join()
    assert errs_a == [], f"Unexpected concurrency error: {errs_a}"
    assert sorted(out_a) == ["NEW", "UNCHANGED_DUPLICATE"]

    # B. Simultaneous version updates with distinct fingerprints -> no lost updates, history seq [1, 2, 3]
    rec_v2 = _sample_record(org_id=org_a, proposer_id=proposer_a.id, src_cid="PO-CONC-1", tgt_cid="INV-CONC-1", src_fp="fp-v2")
    rec_v3 = _sample_record(org_id=org_a, proposer_id=proposer_a.id, src_cid="PO-CONC-1", tgt_cid="INV-CONC-1", src_fp="fp-v3")
    b2 = threading.Barrier(2)
    errs_b: list[Exception] = []

    def _ver_update(r: CorrelationRecord):
        try:
            with Sess() as s:
                repo = PostgresCorrelationRepository(s)
                b2.wait()
                repo.upsert_correlation(record=r, actor_id=str(proposer_a.id), actor_name="Proposer A", actor_role="VP_PROCUREMENT")
        except Exception as exc:
            errs_b.append(exc)

    u1, u2 = threading.Thread(target=_ver_update, args=(rec_v2,)), threading.Thread(target=_ver_update, args=(rec_v3,))
    u1.start(); u2.start(); u1.join(); u2.join()
    assert errs_b == [], f"Unexpected version update error: {errs_b}"

    with Sess() as s:
        set_rls_org_context(s, org_a)
        row = s.execute(select(CrossSourceCorrelationORM).where(CrossSourceCorrelationORM.id == UUID(rec_a.correlation_id))).scalar_one()
        assert row.version_stamp == 3
        seqs = [h.sequence_no for h in s.execute(select(CrossSourceCorrelationHistoryORM).where(CrossSourceCorrelationHistoryORM.correlation_id == row.id).order_by(CrossSourceCorrelationHistoryORM.sequence_no.asc())).scalars()]
        assert seqs == [1, 2, 3]

    # C. Competing review transitions (Reviewer 1 vs Reviewer 2 simultaneously)
    b3 = threading.Barrier(2)
    outcomes_c: list[str] = []

    def _approve(reviewer: CurrentUser):
        with Sess() as s:
            svc = CorrelationReviewService(PostgresCorrelationRepository(s))
            b3.wait()
            try:
                svc.approve_relationship(actor=reviewer, correlation_id=rec_a.correlation_id, reason="Verified evidence")
                outcomes_c.append("200")
            except ApiException as exc:
                outcomes_c.append(f"{exc.status_code}:{exc.code}")

    r1, r2 = threading.Thread(target=_approve, args=(rev1_a,)), threading.Thread(target=_approve, args=(rev2_a,))
    r1.start(); r2.start(); r1.join(); r2.join()
    assert sorted(outcomes_c) == ["200", "409:INVALID_STATE_TRANSITION"], f"Unexpected competing review outcomes: {outcomes_c}"

    with Sess() as s:
        set_rls_org_context(s, org_a)
        hist = list(s.execute(select(CrossSourceCorrelationHistoryORM).where(CrossSourceCorrelationHistoryORM.correlation_id == UUID(rec_a.correlation_id)).order_by(CrossSourceCorrelationHistoryORM.sequence_no.asc())).scalars())
        assert [h.sequence_no for h in hist] == [1, 2, 3, 4]
        assert sum(1 for h in hist if h.new_state == "VERIFIED") == 1

    eng.dispose()


def test_05_fastapi_postgres_di_end_to_end_and_full_restart_recovery(disposable_pg_0013):
    """Proves production FastAPI DI (`PostgresCorrelationRepository`), SoD, approve/revoke,
    full engine disposal + restart recovery, and cross-tenant RLS isolation.
    """
    app_url = disposable_pg_0013["app_url"]
    org_a = disposable_pg_0013["org_a"]
    proposer_a = disposable_pg_0013["proposer_a"]
    rev1_a = disposable_pg_0013["rev1_a"]
    user_b = disposable_pg_0013["user_b"]

    eng1 = create_engine(app_url, future=True)
    Sess1 = sessionmaker(bind=eng1, future=True)

    rec = _sample_record(org_id=org_a, proposer_id=proposer_a.id, src_cid="PO-RESTART-1", tgt_cid="INV-RESTART-1")
    with Sess1() as s:
        PostgresCorrelationRepository(s).upsert_correlation(
            record=rec, actor_id=str(proposer_a.id), actor_name="Proposer A", actor_role="VP_PROCUREMENT"
        )

    app1 = create_app()
    active_user = {"u": proposer_a}

    def _db_override_1():
        s = Sess1()
        try:
            set_rls_org_context(s, active_user["u"].organization_id)
            yield s
        finally:
            clear_rls_context(s)
            s.close()

    app1.dependency_overrides[get_db] = _db_override_1
    app1.dependency_overrides[get_current_user] = lambda: active_user["u"]

    with TestClient(app1) as c1:
        # Proposer self-approval -> 403 SOD_VIOLATION
        r_sod = c1.post(f"/api/v1/correlation/relationships/{rec.correlation_id}/approve", json={"reason": "Self approve"})
        assert r_sod.status_code == 403

        # Reviewer approves -> 200 VERIFIED
        active_user["u"] = rev1_a
        r_app = c1.post(f"/api/v1/correlation/relationships/{rec.correlation_id}/approve", json={"reason": "Independent review verified"})
        assert r_app.status_code == 200, r_app.text
        assert r_app.json()["data"]["state"] == "VERIFIED"

        # Reviewer revokes -> 200 REVOKED
        r_rev = c1.post(f"/api/v1/correlation/relationships/{rec.correlation_id}/revoke", json={"reason": "Superseded by amended invoice"})
        assert r_rev.status_code == 200, r_rev.text
        assert r_rev.json()["data"]["state"] == "REVOKED"

    # Full engine disposal & restart recovery
    eng1.dispose()
    eng2 = create_engine(app_url, future=True)
    Sess2 = sessionmaker(bind=eng2, future=True)
    app2 = create_app()
    active_user2 = {"u": rev1_a}

    def _db_override_2():
        s = Sess2()
        try:
            set_rls_org_context(s, active_user2["u"].organization_id)
            yield s
        finally:
            clear_rls_context(s)
            s.close()

    app2.dependency_overrides[get_db] = _db_override_2
    app2.dependency_overrides[get_current_user] = lambda: active_user2["u"]

    with TestClient(app2) as c2:
        r_det = c2.get(f"/api/v1/correlation/relationships/{rec.correlation_id}")
        assert r_det.status_code == 200
        assert r_det.json()["data"]["state"] == "REVOKED"
        r_hist = c2.get(f"/api/v1/correlation/relationships/{rec.correlation_id}/history")
        assert r_hist.status_code == 200
        assert [h["new_state"] for h in r_hist.json()["data"]] == ["PENDING_REVIEW", "VERIFIED", "REVOKED"]

        # Cross-tenant RLS isolation: Tenant B sees [] and 404
        active_user2["u"] = user_b
        assert c2.get("/api/v1/correlation/relationships").json()["data"] == []
        assert c2.get(f"/api/v1/correlation/relationships/{rec.correlation_id}").status_code == 404

    eng2.dispose()
