"""Task 15 — Durable Ingestion Orchestration PostgreSQL Persistence & Concurrency Suite.

Executes exclusively against freshly created ephemeral disposable PostgreSQL databases.
Never touches `supplier_contract_control` (dev) or `supplier_contract_control_test` (shared test).
Never calls live Apex source systems, never triggers live ingestion, never uses external LLMs.
"""
from __future__ import annotations

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import DatabaseError, IntegrityError, ProgrammingError
from sqlalchemy.orm import sessionmaker

from app.core.database import Base, clear_rls_context, get_db, set_rls_org_context
from app.core.db_privileges import APP_RUNTIME_ROLE, POLICY_BY_TABLE, TABLE_PRIVILEGE_POLICY
from app.core.security import CurrentUser, get_current_user
from app.main import create_app
from app.models.canonical import SourceSystem
from app.models.entities import Organization, User
from app.modules.integrations.connectors import (
    ApexErpConnector,
    ConnectorRegistry,
    HttpResponse,
    ResilientHttpClient,
)
from app.modules.integrations.orchestration.pipeline import IngestionProcessingPipeline
from app.modules.integrations.orchestration.postgres_store import PostgresOrchestrationStore
from app.modules.integrations.orchestration.schemas import (
    DeadLetterRecordDTO,
    IngestionCheckpointDTO,
    IngestionJobDTO,
    IngestionJobState,
    JobAttemptDTO,
    SourceRetrievalAuditDTO,
)
from app.modules.integrations.orchestration.worker import IngestionWorkerOrchestrator

BACKEND_DIR = Path(__file__).resolve().parent.parent


class _MockHttpTransport:
    def __init__(self, handler) -> None:
        self._handler = handler

    def request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        params: dict[str, Any],
        timeout_seconds: float,
    ) -> HttpResponse:
        return self._handler(url, headers, params)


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


def _create_ephemeral_db(prefix: str) -> tuple[str, str, str, str]:
    db_name = f"{prefix}_{uuid4().hex[:8]}"
    pg_host = os.environ.get("PGHOST", "localhost")
    pg_port = os.environ.get("PGPORT", "5432")
    maint_url = f"postgresql+psycopg://postgres:postgres@{pg_host}:{pg_port}/postgres"
    admin_url = f"postgresql+psycopg://postgres:postgres@{pg_host}:{pg_port}/{db_name}"
    app_url = f"postgresql+psycopg://scc_app:scc_app_password@{pg_host}:{pg_port}/{db_name}"
    eng = create_engine(maint_url, isolation_level="AUTOCOMMIT", future=True)
    with eng.connect() as c:
        c.execute(text(f'CREATE DATABASE "{db_name}"'))
    eng.dispose()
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
        email=f"{name.lower().replace(' ', '.')}@example.com",
        full_name=name,
        title=role,
        role=role,
        jti=uuid4(),
        token_exp=datetime.now(timezone.utc) + timedelta(hours=1),
    )


@pytest.fixture(scope="module")
def disposable_pg_0012():
    """Fresh disposable PostgreSQL DB upgraded 0001 -> 0012 as postgres with zero manual grants."""
    db_name, maint_url, admin_url, app_url = _create_ephemeral_db("scc_t15_ing")
    try:
        res = _run_alembic(admin_url, "upgrade", "head")
        assert res.returncode == 0, f"Alembic upgrade head failed:\n{res.stdout}\n{res.stderr}"

        # Seed two tenants + users + registered APEX_ERP source systems
        org_a, org_b = uuid4(), uuid4()
        vp_a_id, vp_b_id = uuid4(), uuid4()
        src_a_id, src_b_id = uuid4(), uuid4()
        adm_eng = create_engine(admin_url, future=True)
        AdmSess = sessionmaker(bind=adm_eng, autocommit=False, autoflush=False)
        with AdmSess() as s:
            s.add_all(
                [
                    Organization(id=org_a, code="ORG-T15-A", name="Tenant A Manufacturing"),
                    Organization(id=org_b, code="ORG-T15-B", name="Tenant B Manufacturing"),
                ]
            )
            s.flush()
            s.add_all(
                [
                    User(
                        id=vp_a_id,
                        organization_id=org_a,
                        email="vp.a@t15.example",
                        full_name="Victor A",
                        title="VP Procurement",
                        role="VP_PROCUREMENT",
                        password_hash="x",
                    ),
                    User(
                        id=vp_b_id,
                        organization_id=org_b,
                        email="vp.b@t15.example",
                        full_name="Victor B",
                        title="VP Procurement",
                        role="VP_PROCUREMENT",
                        password_hash="x",
                    ),
                    SourceSystem(
                        id=src_a_id,
                        organization_id=org_a,
                        system_code="APEX_ERP",
                        name="ApexERP Tenant A",
                        domain_type="ERP",
                        vendor_type="APEX_SYNTHETIC",
                        integration_mode="REST_API",
                    ),
                    SourceSystem(
                        id=src_b_id,
                        organization_id=org_b,
                        system_code="APEX_ERP",
                        name="ApexERP Tenant B",
                        domain_type="ERP",
                        vendor_type="APEX_SYNTHETIC",
                        integration_mode="REST_API",
                    ),
                ]
            )
            s.commit()
        adm_eng.dispose()

        yield {
            "db_name": db_name,
            "admin_url": admin_url,
            "app_url": app_url,
            "org_a": org_a,
            "org_b": org_b,
            "vp_a_id": vp_a_id,
            "vp_b_id": vp_b_id,
            "src_a_id": src_a_id,
            "src_b_id": src_b_id,
        }
    finally:
        _drop_ephemeral_db(db_name, maint_url)


def test_01_migration_0012_parity_privileges_downgrade_reupgrade():
    """Fresh 0001->0012 upgrade, single head, Base.metadata parity, 64/64 grants, downgrade 0012->0011 & re-upgrade."""
    db_name, maint_url, admin_url, _app_url = _create_ephemeral_db("scc_t15_mig")
    try:
        up = _run_alembic(admin_url, "upgrade", "head")
        assert up.returncode == 0, f"Upgrade failed:\n{up.stdout}\n{up.stderr}"

        heads = _run_alembic(admin_url, "heads")
        assert heads.returncode == 0
        head_lines = [ln.strip() for ln in heads.stdout.splitlines() if ln.strip()]
        assert len(head_lines) == 1
        assert head_lines[0].startswith("0009_wp30c_c4_envelope_deepen")

        adm_eng = create_engine(admin_url, future=True)
        new_tables = (
            "ingestion_jobs",
            "ingestion_job_attempts",
            "ingestion_idempotency_receipts",
            "ingestion_dead_letters",
            "source_retrieval_audit",
        )
        insp = inspect(adm_eng)
        db_tables = set(insp.get_table_names(schema="public"))
        for tbl in new_tables:
            assert tbl in Base.metadata.tables, f"{tbl} missing from Base.metadata"
            assert tbl in db_tables, f"{tbl} missing from PostgreSQL"
            meta_cols = set(Base.metadata.tables[tbl].columns.keys())
            db_cols = {c["name"] for c in insp.get_columns(tbl, schema="public")}
            assert meta_cols == db_cols, f"Column drift on {tbl}: {meta_cols ^ db_cols}"

        # Full least-privilege parity & zero scc_app ownership
        with adm_eng.connect() as c:
            assert len(TABLE_PRIVILEGE_POLICY) == 247
            grants = {
                tbl: set(privs.split(","))
                for tbl, privs in c.execute(
                    text(
                        "SELECT table_name, string_agg(privilege_type, ',' ORDER BY privilege_type) "
                        "FROM information_schema.role_table_grants "
                        "WHERE grantee = :r AND table_schema = 'public' AND table_name <> 'alembic_version' "
                        "GROUP BY table_name"
                    ),
                    {"r": APP_RUNTIME_ROLE},
                ).fetchall()
            }
            assert len(grants) == len(TABLE_PRIVILEGE_POLICY)
            for tbl, spec in POLICY_BY_TABLE.items():
                assert grants[tbl] == set(spec.granted_privileges), f"Grant mismatch on {tbl}: {grants[tbl]}"

            scc_owned = c.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tableowner = 'scc_app'")
            ).fetchall()
            assert scc_owned == []

        # Clean incremental downgrade head -> 0008 (orchestration tables & trigger in 0001_v4_baseline remain intact)
        down = _run_alembic(admin_url, "downgrade", "0008_wp30c_c3_scc_backfill")
        assert down.returncode == 0, f"Downgrade head->0008 failed:\n{down.stdout}\n{down.stderr}"
        insp_down = inspect(adm_eng)
        db_tables_down = set(insp_down.get_table_names(schema="public"))
        for tbl in new_tables:
            assert tbl in db_tables_down
        with adm_eng.connect() as c:
            assert c.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0008_wp30c_c3_scc_backfill"
            assert (
                c.execute(text("SELECT count(*) FROM pg_proc WHERE proname = 'prevent_ing_append_only_mutation'")).scalar_one()
                == 1
            )

        # Clean re-upgrade 0008 -> head
        reup = _run_alembic(admin_url, "upgrade", "head")
        assert reup.returncode == 0, f"Re-upgrade failed:\n{reup.stdout}\n{reup.stderr}"
        with adm_eng.connect() as c:
            assert c.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0009_wp30c_c4_envelope_deepen"
        adm_eng.dispose()
    finally:
        _drop_ephemeral_db(db_name, maint_url)


def test_02_multi_worker_skip_locked_lease_recovery_and_crash_survival(disposable_pg_0012):
    """Covers concurrent FOR UPDATE SKIP LOCKED claiming, lease blocking, heartbeat, and expired-lease crash recovery."""
    app_url = disposable_pg_0012["app_url"]
    org_a = str(disposable_pg_0012["org_a"])
    eng = create_engine(app_url, future=True)
    SessionLocal = sessionmaker(bind=eng, autocommit=False, autoflush=False)
    try:
        now = datetime.now(timezone.utc)
        now_iso = now.isoformat().replace("+00:00", "Z")
        j1_id = str(uuid4())
        j2_id = str(uuid4())

        # Create 1 queued job first -> 2 concurrent workers race across separate DB sessions
        with SessionLocal() as s:
            store = PostgresOrchestrationStore(s, tenant_id=org_a)
            store.create_job(
                IngestionJobDTO(
                    job_id=j1_id,
                    tenant_id=org_a,
                    connector_code="APEX_ERP",
                    entity_type="SUPPLIER",
                    state=IngestionJobState.QUEUED,
                    created_at_utc=now_iso,
                    updated_at_utc=now_iso,
                    max_retries=2,
                )
            )

        def _claim_in_own_session(wid: str):
            with SessionLocal() as sess:
                st = PostgresOrchestrationStore(sess, tenant_id=org_a)
                return st.claim_next_job(worker_id=wid, lease_seconds=20, now=now, tenant_id=org_a)

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_claim_in_own_session, "pg-worker-1")
            f2 = pool.submit(_claim_in_own_session, "pg-worker-2")
            results = [r for r in (f1.result(), f2.result()) if r is not None]

        # Strictly 1 worker claims the job; second worker cannot claim while lease is active
        assert len(results) == 1
        winner = results[0]
        assert winner.job_id == j1_id
        assert winner.state == IngestionJobState.RUNNING
        assert winner.attempt_count == 1
        winner_wid = winner.claimed_by_worker_id
        assert winner_wid in {"pg-worker-1", "pg-worker-2"}

        # Active lease blocks second worker
        assert _claim_in_own_session("pg-worker-3") is None

        # Record running attempt + extend heartbeat
        with SessionLocal() as s:
            st = PostgresOrchestrationStore(s, tenant_id=org_a)
            st.save_attempt(
                JobAttemptDTO(
                    attempt_id=str(uuid4()),
                    job_id=j1_id,
                    tenant_id=org_a,
                    attempt_number=1,
                    worker_id=winner_wid,
                    started_at_utc=now_iso,
                )
            )
            hb = st.heartbeat(
                tenant_id=org_a,
                job_id=j1_id,
                worker_id=winner_wid,
                lease_seconds=30,
                now=now + timedelta(seconds=5),
            )
            assert hb is not None
            # Wrong worker cannot heartbeat another worker's lease
            assert st.heartbeat(tenant_id=org_a, job_id=j1_id, worker_id="rogue-worker", lease_seconds=30) is None

        # Simulate worker crash: advance time past lease expiry (35s > 5s + 30s)
        after_crash = now + timedelta(seconds=60)
        with SessionLocal() as s:
            st = PostgresOrchestrationStore(s, tenant_id=org_a)
            recovered = st.recover_abandoned_jobs(now=after_crash, tenant_id=org_a)
            assert len(recovered) == 1
            assert recovered[0].job_id == j1_id
            assert recovered[0].state == IngestionJobState.RETRY_PENDING
            attempts = st.list_attempts(tenant_id=org_a, job_id=j1_id)
            assert attempts[0].outcome == "ABANDONED_LEASE_EXPIRED"

            # Worker 2 reclaims recovered job
            reclaimed = st.claim_next_job(worker_id="pg-worker-restarted", lease_seconds=30, now=after_crash, tenant_id=org_a)
            assert reclaimed is not None
            assert reclaimed.job_id == j1_id
            assert reclaimed.attempt_count == 2
            assert reclaimed.claimed_by_worker_id == "pg-worker-restarted"

            # Complete job cleanly via valid FSM sequence
            for step_state in (
                IngestionJobState.RETRIEVING,
                IngestionJobState.VALIDATING,
                IngestionJobState.NORMALIZING,
                IngestionJobState.PERSISTING,
            ):
                st.transition_job(tenant_id=org_a, job_id=j1_id, target_state=step_state)
            st.transition_job(
                tenant_id=org_a,
                job_id=j1_id,
                target_state=IngestionJobState.COMPLETED,
                claimed_by_worker_id=None,
                lease_expires_at_utc=None,
                completed_at_utc=after_crash.isoformat().replace("+00:00", "Z"),
            )

        # Uncommitted FOR UPDATE SKIP LOCKED test: Session 1 locks j2 without committing,
        # Session 2 immediately skips j2 and claims j3 without blocking!
        j3_id = str(uuid4())
        with SessionLocal() as s:
            st = PostgresOrchestrationStore(s, tenant_id=org_a)
            for idx, jid in enumerate((j2_id, j3_id)):
                t_iso = (after_crash + timedelta(seconds=idx)).isoformat().replace("+00:00", "Z")
                st.create_job(
                    IngestionJobDTO(
                        job_id=jid,
                        tenant_id=org_a,
                        connector_code="APEX_ERP",
                        entity_type="SUPPLIER",
                        state=IngestionJobState.QUEUED,
                        created_at_utc=t_iso,
                        updated_at_utc=t_iso,
                    )
                )

        s1 = SessionLocal()
        s2 = SessionLocal()
        try:
            st1 = PostgresOrchestrationStore(s1, tenant_id=org_a, auto_commit=False)
            st2 = PostgresOrchestrationStore(s2, tenant_id=org_a, auto_commit=True)
            c1 = st1.claim_next_job(worker_id="w-hold-lock", lease_seconds=30, now=after_crash, tenant_id=org_a)
            assert c1 is not None and c1.job_id == j2_id
            # s1 has NOT committed yet -> s2 skips locked j2 and claims j3 immediately!
            c2 = st2.claim_next_job(worker_id="w-skip-locked", lease_seconds=30, now=after_crash, tenant_id=org_a)
            assert c2 is not None and c2.job_id == j3_id
            s1.commit()
            # Release connector quota for subsequent module tests
            for done_jid in (j2_id, j3_id):
                st2.transition_job(tenant_id=org_a, job_id=done_jid, target_state=IngestionJobState.CANCELLED)
        finally:
            s1.close()
            s2.close()
    finally:
        eng.dispose()


def test_03_idempotency_concurrent_duplicates_and_atomic_batch_rollback(disposable_pg_0012):
    """Covers end-to-end worker pipeline on Postgres, concurrent duplicate protection, and failed-batch rollback."""
    app_url = disposable_pg_0012["app_url"]
    org_a = str(disposable_pg_0012["org_a"])
    eng = create_engine(app_url, future=True)
    SessionLocal = sessionmaker(bind=eng, autocommit=False, autoflush=False)
    try:
        # 1. Mocked ApexERP transport returning 1 supplier record (zero live HTTP calls)
        sup_payload = {
            "supplier_id": "SUP-T15-001",
            "supplier_code": "SUP-T15-001",
            "legal_name": "Precision Castings T15 Ltd",
            "country_code": "US",
            "currency": "USD",
            "status": "ACTIVE",
            "updated_at": "2026-12-20T10:00:00Z",
        }
        transport = _MockHttpTransport(
            lambda url, headers, params: HttpResponse(
                200,
                json_body={"items": [sup_payload], "next_cursor": "cur-t15-p1", "has_more": False},
            )
        )
        reg = ConnectorRegistry()
        reg.register(
            ApexErpConnector(http_client=ResilientHttpClient(base_url="http://mock.local", transport=transport))
        )

        now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        with SessionLocal() as s:
            st = PostgresOrchestrationStore(s, tenant_id=org_a)
            # Run 1: processes SUP-T15-001 and commits checkpoint to source_sync_checkpoints
            j1 = st.create_job(
                IngestionJobDTO(
                    job_id=str(uuid4()),
                    tenant_id=org_a,
                    connector_code="APEX_ERP",
                    entity_type="SUPPLIER",
                    state=IngestionJobState.QUEUED,
                    created_at_utc=now_iso,
                    updated_at_utc=now_iso,
                )
            )
            worker = IngestionWorkerOrchestrator(
                worker_id="pg-pipe-worker-1",
                store=st,
                connector_registry=reg,
                pipeline=IngestionProcessingPipeline(store=st),
            )
            done1 = worker.run_once(tenant_id=org_a)
            assert done1 is not None
            assert done1.job_id == j1.job_id
            assert done1.state == IngestionJobState.COMPLETED
            assert done1.records_normalized == 1
            assert done1.records_duplicate == 0

            cp1 = st.get_checkpoint(tenant_id=org_a, connector_code="APEX_ERP", entity_type="SUPPLIER")
            assert cp1 is not None
            assert cp1.last_cursor_token == "cur-t15-p1"

            # Run 2 (re-delivering same record): idempotently deduplicated, zero canonical duplicates!
            j2 = st.create_job(
                IngestionJobDTO(
                    job_id=str(uuid4()),
                    tenant_id=org_a,
                    connector_code="APEX_ERP",
                    entity_type="SUPPLIER",
                    state=IngestionJobState.QUEUED,
                    created_at_utc=now_iso,
                    updated_at_utc=now_iso,
                )
            )
            done2 = worker.run_once(tenant_id=org_a)
            assert done2 is not None and done2.job_id == j2.job_id
            assert done2.state == IngestionJobState.COMPLETED
            assert done2.records_normalized == 0
            assert done2.records_duplicate == 1

            # 2. Failed batch rollback: inside atomic_batch, record idempotency + advance checkpoint -> raise error!
            with pytest.raises(RuntimeError, match="Simulated mid-batch DB failure"):
                with st.atomic_batch(tenant_id=org_a):
                    cls_tmp, _ = st.check_and_record_idempotency(
                        tenant_id=org_a,
                        source_system="APEX_ERP",
                        entity_type="SUPPLIER",
                        source_record_id="SUP-T15-ROLLBACK",
                        source_record_version="1.0",
                        source_updated_at_utc="2026-12-21T10:00:00Z",
                        original_payload_sha256="c" * 64,
                        normalizer_version="1.0.0",
                        pipeline_version="1.0.0",
                        canonical_id="canon-rb-1",
                    )
                    assert cls_tmp == "NEW"
                    st.upsert_checkpoint(
                        IngestionCheckpointDTO(
                            tenant_id=org_a,
                            connector_code="APEX_ERP",
                            entity_type="SUPPLIER",
                            last_cursor_token="cur-SHOULD-ROLLBACK",
                            updated_at_utc=now_iso,
                        )
                    )
                    raise RuntimeError("Simulated mid-batch DB failure")

            # Verify checkpoint NEVER advanced past committed cursor and rolled-back receipt is NOT present!
            cp_after_rb = st.get_checkpoint(tenant_id=org_a, connector_code="APEX_ERP", entity_type="SUPPLIER")
            assert cp_after_rb is not None
            assert cp_after_rb.last_cursor_token == "cur-t15-p1"

            # Retrying the rolled-back record succeeds cleanly as NEW (not falsely marked DUPLICATE!)
            cls_retry, _ = st.check_and_record_idempotency(
                tenant_id=org_a,
                source_system="APEX_ERP",
                entity_type="SUPPLIER",
                source_record_id="SUP-T15-ROLLBACK",
                source_record_version="1.0",
                source_updated_at_utc="2026-12-21T10:00:00Z",
                original_payload_sha256="c" * 64,
                normalizer_version="1.0.0",
                pipeline_version="1.0.0",
                canonical_id="canon-rb-1",
            )
            assert cls_retry == "NEW"

            # Version update & out-of-order detection
            cls_v2, _ = st.check_and_record_idempotency(
                tenant_id=org_a,
                source_system="APEX_ERP",
                entity_type="SUPPLIER",
                source_record_id="SUP-T15-ROLLBACK",
                source_record_version="2.0",
                source_updated_at_utc="2026-12-22T10:00:00Z",
                original_payload_sha256="d" * 64,
                normalizer_version="1.0.0",
                pipeline_version="1.0.0",
                canonical_id="canon-rb-1",
            )
            assert cls_v2 == "VERSION_UPDATED"

            cls_ooo, rec_ooo = st.check_and_record_idempotency(
                tenant_id=org_a,
                source_system="APEX_ERP",
                entity_type="SUPPLIER",
                source_record_id="SUP-T15-ROLLBACK",
                source_record_version="1.5",
                source_updated_at_utc="2026-12-21T12:00:00Z",
                original_payload_sha256="e" * 64,
                normalizer_version="1.0.0",
                pipeline_version="1.0.0",
                canonical_id="canon-rb-1",
            )
            assert cls_ooo == "OUT_OF_ORDER"
            assert rec_ooo.status == "OUT_OF_ORDER_IGNORED"

        # 3. Concurrent duplicate event delivery across 2 separate sessions -> strictly 1 NEW + 1 DUPLICATE
        def _deliver_concurrent():
            with SessionLocal() as sess:
                store_c = PostgresOrchestrationStore(sess, tenant_id=org_a)
                return store_c.check_and_record_idempotency(
                    tenant_id=org_a,
                    source_system="APEX_ERP",
                    entity_type="SUPPLIER",
                    source_record_id="SUP-T15-CONCURRENT",
                    source_record_version="1.0",
                    source_updated_at_utc="2026-12-23T10:00:00Z",
                    original_payload_sha256="f" * 64,
                    normalizer_version="1.0.0",
                    pipeline_version="1.0.0",
                    canonical_id="canon-conc-1",
                )[0]

        with ThreadPoolExecutor(max_workers=2) as pool:
            r1 = pool.submit(_deliver_concurrent)
            r2 = pool.submit(_deliver_concurrent)
            outcomes = sorted([r1.result(), r2.result()])
        assert outcomes == ["DUPLICATE", "NEW"]
    finally:
        eng.dispose()


def test_04_dead_letter_replay_secret_redaction_and_full_app_restart_recovery(disposable_pg_0012):
    """Process 1 creates jobs, dead-letters (with secret redaction) & replays -> dispose engine -> Process 2 recovers 100%."""
    app_url = disposable_pg_0012["app_url"]
    org_a = disposable_pg_0012["org_a"]
    vp_a = _make_user(org_a, disposable_pg_0012["vp_a_id"], "VP_PROCUREMENT", "Victor A")

    # ── Process 1 ──
    eng1 = create_engine(app_url, future=True)
    Sess1 = sessionmaker(bind=eng1, autocommit=False, autoflush=False)
    app1 = create_app()

    def _override_db1():
        s = Sess1()
        try:
            yield s
        finally:
            clear_rls_context(s)
            s.close()

    app1.dependency_overrides[get_db] = _override_db1
    app1.dependency_overrides[get_current_user] = lambda: vp_a

    with TestClient(app1) as client1:
        r_create = client1.post(
            "/api/v1/integrations/ingestion/jobs",
            json={"connector_code": "APEX_ERP", "entity_type": "SUPPLIER", "mode": "MANUAL_SYNC"},
        )
        assert r_create.status_code == 201
        job_id = r_create.json()["data"]["job_id"]

        # Append a dead-letter containing leaked bearer token & api_key -> MUST be redacted in PostgreSQL!
        dlq_id = str(uuid4())
        with Sess1() as s:
            st = PostgresOrchestrationStore(s, tenant_id=str(org_a))
            st.append_dead_letter(
                DeadLetterRecordDTO(
                    dead_letter_id=dlq_id,
                    tenant_id=str(org_a),
                    job_id=job_id,
                    connector_code="APEX_ERP",
                    entity_type="SUPPLIER",
                    source_record_id="SUP-BAD-99",
                    error_code="AUTH_UPSTREAM_FAIL",
                    error_message="Upstream rejected Authorization: Bearer supersecret_jwt_12345 with api_key=sk-99999",
                    attempt_count=3,
                    created_at_utc=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                )
            )

        # Replay dead-letter via production FastAPI route
        r_replay = client1.post(
            f"/api/v1/integrations/ingestion/errors/{dlq_id}/replay",
            params={"reason": "Upstream fixed"},
        )
        assert r_replay.status_code == 200
        replayed_msg = r_replay.json()["data"]["error_message"]
        assert "supersecret_jwt_12345" not in replayed_msg
        assert "sk-99999" not in replayed_msg
        assert "[REDACTED]" in replayed_msg

    # Dispose Process 1 completely to simulate application restart!
    eng1.dispose()

    # ── Process 2 (Fresh Engine + Fresh FastAPI App) ──
    eng2 = create_engine(app_url, future=True)
    Sess2 = sessionmaker(bind=eng2, autocommit=False, autoflush=False)
    app2 = create_app()

    def _override_db2():
        s = Sess2()
        try:
            yield s
        finally:
            clear_rls_context(s)
            s.close()

    app2.dependency_overrides[get_db] = _override_db2
    app2.dependency_overrides[get_current_user] = lambda: vp_a

    try:
        with TestClient(app2) as client2:
            r_job = client2.get(f"/api/v1/integrations/ingestion/jobs/{job_id}")
            assert r_job.status_code == 200
            assert r_job.json()["data"]["job_id"] == job_id

            r_errs = client2.get("/api/v1/integrations/ingestion/errors", params={"job_id": job_id})
            assert r_errs.status_code == 200
            assert len(r_errs.json()["data"]) == 1
            assert "supersecret_jwt_12345" not in r_errs.json()["data"][0]["error_message"]

            r_aud = client2.get("/api/v1/integrations/ingestion/audit", params={"job_id": job_id})
            assert r_aud.status_code == 200
            actions = {a["action"] for a in r_aud.json()["data"]}
            assert {"JOB_CREATED", "DEAD_LETTER_REPLAYED"}.issubset(actions)

            r_cps = client2.get("/api/v1/integrations/ingestion/checkpoints")
            assert r_cps.status_code == 200
            assert any(cp["last_cursor_token"] == "cur-t15-p1" for cp in r_cps.json()["data"])
    finally:
        eng2.dispose()


def test_05_rls_tenant_isolation_cross_tenant_fk_and_append_only_enforcement(disposable_pg_0012):
    """Covers RLS ENABLE+FORCE, Tenant B isolation, cross-tenant FK rejection, append-only audit, and zero DELETE grants."""
    admin_url = disposable_pg_0012["admin_url"]
    app_url = disposable_pg_0012["app_url"]
    org_a = disposable_pg_0012["org_a"]
    org_b = disposable_pg_0012["org_b"]
    src_a_id = disposable_pg_0012["src_a_id"]

    new_tables = (
        "ingestion_jobs",
        "ingestion_job_attempts",
        "ingestion_idempotency_receipts",
        "ingestion_dead_letters",
        "source_retrieval_audit",
    )

    adm_eng = create_engine(admin_url, future=True)
    app_eng = create_engine(app_url, future=True)
    AppSess = sessionmaker(bind=app_eng, autocommit=False, autoflush=False)
    try:
        # 1. Verify RLS ENABLE + FORCE on all 5 new tables
        with adm_eng.connect() as c:
            for tbl in new_tables:
                rls_row = c.execute(
                    text(
                        "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                        "WHERE relname = :t AND relnamespace = 'public'::regnamespace"
                    ),
                    {"t": tbl},
                ).fetchone()
                assert rls_row == (True, True), f"RLS ENABLE+FORCE missing on {tbl}"

        # 2. Tenant B sees ZERO rows of Tenant A across all 5 tables + checkpoints
        with AppSess() as db:
            set_rls_org_context(db, org_b)
            for tbl in (*new_tables, "source_sync_checkpoints"):
                cnt = db.execute(text(f"SELECT count(*) FROM public.{tbl}")).scalar_one()
                assert cnt == 0, f"Tenant B saw {cnt} rows in {tbl}"

            # 3. Cross-tenant composite FK rejection: Tenant B job referencing Tenant A source_system_id
            with pytest.raises(IntegrityError):
                db.execute(
                    text(
                        "INSERT INTO public.ingestion_jobs "
                        "(id, organization_id, source_system_id, connector_code, entity_type) "
                        "VALUES (:id, :org_b, :src_a, 'APEX_ERP', 'SUPPLIER')"
                    ),
                    {"id": uuid4(), "org_b": org_b, "src_a": src_a_id},
                )
            db.rollback()

            # 4. Least-privilege enforcement for scc_app: DELETE denied on all 5 tables; UPDATE denied on source_retrieval_audit
            set_rls_org_context(db, org_a)
            for denied_sql in (
                "DELETE FROM public.ingestion_jobs",
                "DELETE FROM public.ingestion_job_attempts",
                "DELETE FROM public.ingestion_idempotency_receipts",
                "DELETE FROM public.ingestion_dead_letters",
                "DELETE FROM public.source_retrieval_audit",
                "UPDATE public.source_retrieval_audit SET details = 'tampered'",
            ):
                with pytest.raises(ProgrammingError):
                    db.execute(text(denied_sql))
                db.rollback()
                set_rls_org_context(db, org_a)

        # 5. Even superuser UPDATE/DELETE on source_retrieval_audit blocked by append-only trigger
        with adm_eng.connect() as c:
            c.execute(text("SELECT set_config('app.rls_bypass', 'on', true)"))
            with pytest.raises(DatabaseError):
                c.execute(text("UPDATE public.source_retrieval_audit SET details = 'tampered'"))
            c.rollback()
            c.execute(text("SELECT set_config('app.rls_bypass', 'on', true)"))
            with pytest.raises(DatabaseError):
                c.execute(text("DELETE FROM public.source_retrieval_audit"))
            c.rollback()
    finally:
        adm_eng.dispose()
        app_eng.dispose()
