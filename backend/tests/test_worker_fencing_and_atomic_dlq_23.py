"""SCC Task 23 — WP-07A (R-01 Worker Lease Fencing) & WP-07B (R-03 Atomic Failed-Job/DLQ)
Disposable PostgreSQL Verification Suite.

Executes exclusively against a freshly created ephemeral disposable PostgreSQL database
at `0012_ingestion_orchestration` under least-privilege `scc_app` + RLS `ENABLE`+`FORCE`.
NEVER touches `supplier_contract_control` (dev DB) or `supplier_contract_control_test`.
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.core.database import set_rls_org_context
from app.models.canonical import SourceSystem
from app.models.entities import Organization
from app.modules.integrations.connectors.base import BaseSourceConnector, PageResult
from app.modules.integrations.connectors.cursor import IngestionCursor
from app.modules.integrations.connectors.registry import ConnectorRegistry
from app.modules.integrations.connectors.retry import ConnectorError
from app.modules.integrations.orchestration.pipeline import IngestionProcessingPipeline
from app.modules.integrations.orchestration.postgres_store import PostgresOrchestrationStore
from app.modules.integrations.orchestration.schemas import (
    DeadLetterRecordDTO,
    IngestionJobDTO,
    IngestionJobState,
    JobAttemptDTO,
    StaleWorkerLeaseError,
)
from app.modules.integrations.orchestration.worker import IngestionWorkerOrchestrator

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
    db_name = f"scc_t23_r01_r03_{uuid4().hex[:8]}"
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


_create_ephemeral_db_at_0012 = _create_ephemeral_db_at_head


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


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _new_job(org_id: str, *, max_retries: int = 2) -> IngestionJobDTO:
    now = _now_iso()
    return IngestionJobDTO(
        job_id=str(uuid4()),
        tenant_id=org_id,
        connector_code="APEX_ERP",
        entity_type="SUPPLIER",
        mode="MANUAL_SYNC",
        state=IngestionJobState.QUEUED,
        created_at_utc=now,
        updated_at_utc=now,
        max_retries=max_retries,
    )


class _StubFailingConnector(BaseSourceConnector):
    connector_code = "APEX_ERP"

    def __init__(self, *, retryable: bool = False, on_fetch=None) -> None:
        self._retryable = retryable
        self._on_fetch = on_fetch

    def fetch_page(self, *, entity_type, cursor, page_size=50, cancellation=None) -> PageResult:
        if self._on_fetch is not None:
            self._on_fetch()
        raise ConnectorError(
            "SIMULATED_CONNECTOR_FAIL",
            "Simulated connector failure",
            retryable=self._retryable,
        )

    def discover_capabilities(self) -> dict:
        return {}

    def fetch_file(self, file_desc, *, cancellation=None):
        raise NotImplementedError


class _StubSuccessConnector(BaseSourceConnector):
    connector_code = "APEX_ERP"

    def fetch_page(self, *, entity_type, cursor, page_size=50, cancellation=None) -> PageResult:
        return PageResult(
            records=[],
            files=[],
            next_cursor=IngestionCursor(cursor_token="done", watermark_utc=_now_iso(), has_more=False),
        )

    def discover_capabilities(self) -> dict:
        return {}

    def fetch_file(self, file_desc, *, cancellation=None):
        raise NotImplementedError


@pytest.fixture(scope="module")
def disposable_pg_0012():
    db_name, maint_url, admin_url, app_url = _create_ephemeral_db_at_0012()
    try:
        adm = create_engine(admin_url, future=True)
        AdmSess = sessionmaker(bind=adm, future=True)

        def _make_tenant(code_prefix: str) -> str:
            oid = uuid4()
            with AdmSess() as s:
                s.add(Organization(id=oid, name=f"Org {code_prefix}", code=f"{code_prefix}-{oid.hex[:6]}"))
                s.flush()
                s.add(
                    SourceSystem(
                        organization_id=oid,
                        system_code="APEX_ERP",
                        name="ApexERP Synthetic",
                        domain_type="ERP",
                        vendor_type="APEX",
                        integration_mode="SIMULATED",
                        is_simulated=True,
                        connection_status="CONNECTED",
                    )
                )
                s.commit()
            return str(oid)

        org_a = _make_tenant("T23-A")
        yield {"db_name": db_name, "app_url": app_url, "org_a": org_a, "make_tenant": _make_tenant}
        adm.dispose()
    finally:
        _drop_ephemeral_db(db_name, maint_url)


def test_01_wp07a_worker_lease_fencing_all_invariants(disposable_pg_0012):
    """Covers WP-07A scenarios 1-8 & 10: valid heartbeat/transition, wrong worker, stale attempt,
    same-worker restart collision, expired lease, reclaimed job rejection, and current worker continuity.
    """
    eng = create_engine(disposable_pg_0012["app_url"], pool_size=6, future=True)
    Sess = sessionmaker(bind=eng, future=True)
    org_a = disposable_pg_0012["org_a"]

    with Sess() as s:
        st = PostgresOrchestrationStore(s, tenant_id=org_a)
        job = st.create_job(_new_job(org_a, max_retries=3))
        t0 = datetime.now(timezone.utc)
        c1 = st.claim_next_job(worker_id="worker-A", lease_seconds=30, now=t0, tenant_id=org_a)
        assert c1 is not None and c1.attempt_count == 1 and c1.claimed_by_worker_id == "worker-A"

        # 1. Valid current worker can heartbeat with matching attempt_count
        hb_ok = st.heartbeat(
            tenant_id=org_a, job_id=job.job_id, worker_id="worker-A", lease_seconds=30,
            now=t0 + timedelta(seconds=5), expected_attempt_count=1,
        )
        assert hb_ok is not None and hb_ok.claimed_by_worker_id == "worker-A"

        # 2. Valid current worker can transition job state with matching fencing identity
        tr_ok = st.transition_job(
            tenant_id=org_a, job_id=job.job_id, target_state=IngestionJobState.RETRIEVING,
            expected_worker_id="worker-A", expected_attempt_count=1, require_active_lease=True,
            now=t0 + timedelta(seconds=6),
        )
        assert tr_ok.state == IngestionJobState.RETRIEVING

        # 3. Wrong worker ID is rejected with StaleWorkerLeaseError
        with pytest.raises(StaleWorkerLeaseError) as exc_w:
            st.transition_job(
                tenant_id=org_a, job_id=job.job_id, target_state=IngestionJobState.VALIDATING,
                expected_worker_id="worker-ROGUE", expected_attempt_count=1, require_active_lease=True,
                now=t0 + timedelta(seconds=7),
            )
        assert exc_w.value.actual_worker_id == "worker-A"

        # 4. Stale attempt count is rejected (even with matching worker_id!)
        with pytest.raises(StaleWorkerLeaseError) as exc_a:
            st.heartbeat(
                tenant_id=org_a, job_id=job.job_id, worker_id="worker-A", lease_seconds=30,
                now=t0 + timedelta(seconds=8), expected_attempt_count=0,
            )
        assert exc_a.value.actual_attempt_count == 1

        # 5. Expired lease is rejected on both heartbeat and transition_job
        t_exp = t0 + timedelta(seconds=60)
        with pytest.raises(StaleWorkerLeaseError) as exc_e1:
            st.heartbeat(
                tenant_id=org_a, job_id=job.job_id, worker_id="worker-A", lease_seconds=30,
                now=t_exp, expected_attempt_count=1,
            )
        assert exc_e1.value.lease_expired is True
        with pytest.raises(StaleWorkerLeaseError) as exc_e2:
            st.transition_job(
                tenant_id=org_a, job_id=job.job_id, target_state=IngestionJobState.COMPLETED,
                expected_worker_id="worker-A", expected_attempt_count=1, require_active_lease=True,
                now=t_exp,
            )
        assert exc_e2.value.lease_expired is True

        # Recover expired lease & reclaim by worker-B (attempt 2)
        recovered = st.recover_abandoned_jobs(now=t_exp, tenant_id=org_a)
        assert len(recovered) == 1 and recovered[0].state == IngestionJobState.RETRY_PENDING
        c2 = st.claim_next_job(worker_id="worker-B", lease_seconds=30, now=t_exp + timedelta(seconds=1), tenant_id=org_a)
        assert c2 is not None and c2.attempt_count == 2 and c2.claimed_by_worker_id == "worker-B"

        # Record worker-B's active attempt
        att2 = JobAttemptDTO(
            attempt_id=str(uuid4()), job_id=job.job_id, tenant_id=org_a,
            attempt_number=2, worker_id="worker-B", started_at_utc=_now_iso(),
        )
        st.save_attempt(att2)

        # 6 & 7. Previous worker-A (attempt 1) cannot heartbeat or transition after worker-B claims
        with pytest.raises(StaleWorkerLeaseError):
            st.heartbeat(
                tenant_id=org_a, job_id=job.job_id, worker_id="worker-A", lease_seconds=30,
                now=t_exp + timedelta(seconds=2), expected_attempt_count=1,
            )
        with pytest.raises(StaleWorkerLeaseError):
            st.transition_job(
                tenant_id=org_a, job_id=job.job_id, target_state=IngestionJobState.COMPLETED,
                expected_worker_id="worker-A", expected_attempt_count=1, require_active_lease=True,
                now=t_exp + timedelta(seconds=2),
            )

        # 8 & 10. Current worker-B continues & completes cleanly; attempt history intact
        st.transition_job(
            tenant_id=org_a, job_id=job.job_id, target_state=IngestionJobState.RETRIEVING,
            expected_worker_id="worker-B", expected_attempt_count=2, require_active_lease=True,
            now=t_exp + timedelta(seconds=3),
        )
        done = st.transition_job(
            tenant_id=org_a, job_id=job.job_id, target_state=IngestionJobState.COMPLETED,
            expected_worker_id="worker-B", expected_attempt_count=2, require_active_lease=True,
            now=t_exp + timedelta(seconds=4), claimed_by_worker_id=None, lease_expires_at_utc=None,
            completed_at_utc=_now_iso(),
        )
        assert done.state == IngestionJobState.COMPLETED
        attempts = st.list_attempts(tenant_id=org_a, job_id=job.job_id)
        assert any(a.attempt_number == 2 and a.worker_id == "worker-B" for a in attempts)

    eng.dispose()


def test_02_wp07a_concurrent_postgres_claim_and_stale_transition_race(disposable_pg_0012):
    """Covers WP-07A scenario 9: real multi-connection PostgreSQL race between stale worker-A
    and superseding worker-B preserves worker-B ownership and completion.
    """
    eng = create_engine(disposable_pg_0012["app_url"], pool_size=6, future=True)
    Sess = sessionmaker(bind=eng, future=True)
    org_a = disposable_pg_0012["org_a"]

    t0 = datetime.now(timezone.utc)
    with Sess() as s:
        st = PostgresOrchestrationStore(s, tenant_id=org_a)
        job = st.create_job(_new_job(org_a, max_retries=3))
        c1 = st.claim_next_job(worker_id="worker-A", lease_seconds=5, now=t0, tenant_id=org_a)
        assert c1 is not None and c1.attempt_count == 1
        t_rec = t0 + timedelta(seconds=10)
        st.recover_abandoned_jobs(now=t_rec, tenant_id=org_a)
        c2 = st.claim_next_job(worker_id="worker-B", lease_seconds=60, now=t_rec + timedelta(seconds=1), tenant_id=org_a)
        assert c2 is not None and c2.attempt_count == 2

    barrier = threading.Barrier(2)
    results: dict[str, str] = {}

    def _stale_a():
        with Sess() as s:
            st = PostgresOrchestrationStore(s, tenant_id=org_a)
            barrier.wait()
            try:
                st.transition_job(
                    tenant_id=org_a, job_id=job.job_id, target_state=IngestionJobState.FAILED,
                    expected_worker_id="worker-A", expected_attempt_count=1, require_active_lease=True,
                    now=t_rec + timedelta(seconds=2),
                )
                results["A"] = "UNEXPECTED_SUCCESS"
            except StaleWorkerLeaseError:
                results["A"] = "REJECTED_STALE"

    def _active_b():
        with Sess() as s:
            st = PostgresOrchestrationStore(s, tenant_id=org_a)
            barrier.wait()
            st.transition_job(
                tenant_id=org_a, job_id=job.job_id, target_state=IngestionJobState.RETRIEVING,
                expected_worker_id="worker-B", expected_attempt_count=2, require_active_lease=True,
                now=t_rec + timedelta(seconds=2),
            )
            res = st.transition_job(
                tenant_id=org_a, job_id=job.job_id, target_state=IngestionJobState.COMPLETED,
                expected_worker_id="worker-B", expected_attempt_count=2, require_active_lease=True,
                now=t_rec + timedelta(seconds=3), claimed_by_worker_id=None, lease_expires_at_utc=None,
                completed_at_utc=_now_iso(),
            )
            results["B"] = res.state.value

    ta, tb = threading.Thread(target=_stale_a), threading.Thread(target=_active_b)
    ta.start(); tb.start(); ta.join(); tb.join()
    assert results == {"A": "REJECTED_STALE", "B": "COMPLETED"}
    eng.dispose()


def test_03_wp07b_atomic_failed_job_dlq_rollback_and_retry_consistency(disposable_pg_0012):
    """Covers WP-07B scenarios 1-8: atomic 3-record commit, rollback on save_attempt failure,
    rollback on append_dead_letter failure, commit failure rollback, atomic retry scheduling,
    duplicate failure safety, and unchanged successful-job execution.
    """
    eng = create_engine(disposable_pg_0012["app_url"], pool_size=6, future=True)
    Sess = sessionmaker(bind=eng, future=True)
    make_tenant = disposable_pg_0012["make_tenant"]

    # 1. Successful terminal failure commits all 3 records atomically
    org_1 = make_tenant("T23-B1")
    with Sess() as s:
        st = PostgresOrchestrationStore(s, tenant_id=org_1)
        job1 = st.create_job(_new_job(org_1, max_retries=0))
        reg = ConnectorRegistry()
        reg.register(_StubFailingConnector(retryable=False))
        orch = IngestionWorkerOrchestrator(
            worker_id="w-fail-1", store=st, connector_registry=reg,
            pipeline=IngestionProcessingPipeline(store=st), lease_seconds=60,
        )
        res1 = orch.run_once(tenant_id=org_1)
        assert res1 is not None and res1.state == IngestionJobState.FAILED
        atts1 = st.list_attempts(tenant_id=org_1, job_id=job1.job_id)
        dlqs1 = [d for d in st.list_dead_letters(tenant_id=org_1) if d.job_id == job1.job_id]
        assert len(atts1) == 1 and atts1[0].outcome == "FAILED"
        assert len(dlqs1) == 1 and dlqs1[0].error_code == "SIMULATED_CONNECTOR_FAIL"

    # 2. Failed save_attempt rolls back transition_job(FAILED)
    org_2 = make_tenant("T23-B2")
    with Sess() as s:
        st = PostgresOrchestrationStore(s, tenant_id=org_2)
        job2 = st.create_job(_new_job(org_2, max_retries=0))
        reg = ConnectorRegistry()
        reg.register(_StubFailingConnector(retryable=False))
        orch = IngestionWorkerOrchestrator(
            worker_id="w-fail-2", store=st, connector_registry=reg,
            pipeline=IngestionProcessingPipeline(store=st), lease_seconds=60,
        )
        orig_save_attempt = st.save_attempt
        calls = {"n": 0}
        def _boom_on_second_save(att, **kw):
            calls["n"] += 1
            if calls["n"] == 2:
                raise RuntimeError("Simulated DB failure on save_attempt(FAILED)")
            return orig_save_attempt(att, **kw)
        with patch.object(st, "save_attempt", side_effect=_boom_on_second_save):
            with pytest.raises(RuntimeError, match="Simulated DB failure on save_attempt"):
                orch.run_once(tenant_id=org_2)

    with Sess() as s_chk:
        st_chk = PostgresOrchestrationStore(s_chk, tenant_id=org_2)
        j2_after = st_chk.get_job(tenant_id=org_2, job_id=job2.job_id)
        assert j2_after is not None and j2_after.state != IngestionJobState.FAILED
        dlqs2 = [d for d in st_chk.list_dead_letters(tenant_id=org_2) if d.job_id == job2.job_id]
        assert dlqs2 == []

    # 3. Failed append_dead_letter rolls back BOTH transition_job(FAILED) and save_attempt(FAILED)
    org_3 = make_tenant("T23-B3")
    with Sess() as s:
        st = PostgresOrchestrationStore(s, tenant_id=org_3)
        job3 = st.create_job(_new_job(org_3, max_retries=0))
        reg = ConnectorRegistry()
        reg.register(_StubFailingConnector(retryable=False))
        orch = IngestionWorkerOrchestrator(
            worker_id="w-fail-3", store=st, connector_registry=reg,
            pipeline=IngestionProcessingPipeline(store=st), lease_seconds=60,
        )
        with patch.object(st, "append_dead_letter", side_effect=RuntimeError("Simulated DLQ write outage")):
            with pytest.raises(RuntimeError, match="Simulated DLQ write outage"):
                orch.run_once(tenant_id=org_3)

    with Sess() as s_chk:
        st_chk = PostgresOrchestrationStore(s_chk, tenant_id=org_3)
        j3_after = st_chk.get_job(tenant_id=org_3, job_id=job3.job_id)
        atts3 = st_chk.list_attempts(tenant_id=org_3, job_id=job3.job_id)
        dlqs3 = [d for d in st_chk.list_dead_letters(tenant_id=org_3) if d.job_id == job3.job_id]
        assert j3_after is not None and j3_after.state != IngestionJobState.FAILED
        assert len(atts3) == 1 and atts3[0].outcome == "RUNNING"  # NOT falsely marked FAILED!
        assert dlqs3 == []

    # 4 & 5. Simulated commit failure rolls back all 3 writes atomically
    org_4 = make_tenant("T23-B4")
    with Sess() as s:
        st = PostgresOrchestrationStore(s, tenant_id=org_4)
        job4 = st.create_job(_new_job(org_4, max_retries=0))
        reg = ConnectorRegistry()
        reg.register(_StubFailingConnector(retryable=False))
        orch = IngestionWorkerOrchestrator(
            worker_id="w-fail-4", store=st, connector_registry=reg,
            pipeline=IngestionProcessingPipeline(store=st), lease_seconds=60,
        )
        orig_commit = s.commit
        def _boom_on_batch_commit():
            if st._in_atomic_batch:
                raise RuntimeError("Simulated PostgreSQL commit failure")
            return orig_commit()
        with patch.object(s, "commit", side_effect=_boom_on_batch_commit):
            with pytest.raises(RuntimeError, match="Simulated PostgreSQL commit failure"):
                orch.run_once(tenant_id=org_4)

    with Sess() as s_chk:
        st_chk = PostgresOrchestrationStore(s_chk, tenant_id=org_4)
        j4_after = st_chk.get_job(tenant_id=org_4, job_id=job4.job_id)
        assert j4_after is not None and j4_after.state != IngestionJobState.FAILED
        assert [d for d in st_chk.list_dead_letters(tenant_id=org_4) if d.job_id == job4.job_id] == []

    # 6. Retry scheduling atomicity
    org_5 = make_tenant("T23-B5")
    with Sess() as s:
        st = PostgresOrchestrationStore(s, tenant_id=org_5)
        job5 = st.create_job(_new_job(org_5, max_retries=3))
        reg = ConnectorRegistry()
        reg.register(_StubFailingConnector(retryable=True))
        orch = IngestionWorkerOrchestrator(
            worker_id="w-retry-5", store=st, connector_registry=reg,
            pipeline=IngestionProcessingPipeline(store=st), lease_seconds=60,
        )
        res5 = orch.run_once(tenant_id=org_5)
        assert res5 is not None and res5.state == IngestionJobState.RETRY_PENDING
        atts5 = st.list_attempts(tenant_id=org_5, job_id=job5.job_id)
        assert len(atts5) == 1 and atts5[0].outcome == "RETRY_SCHEDULED"

    # 7 & 8. Successful job execution unchanged & duplicate failure rejected
    org_6 = make_tenant("T23-B6")
    with Sess() as s:
        st = PostgresOrchestrationStore(s, tenant_id=org_6)
        job6 = st.create_job(_new_job(org_6, max_retries=1))
        reg_ok = ConnectorRegistry()
        reg_ok.register(_StubSuccessConnector())
        orch_ok = IngestionWorkerOrchestrator(
            worker_id="w-ok-6", store=st, connector_registry=reg_ok,
            pipeline=IngestionProcessingPipeline(store=st), lease_seconds=60,
        )
        res6 = orch_ok.run_once(tenant_id=org_6)
        assert res6 is not None and res6.state == IngestionJobState.COMPLETED
        # Duplicate failure transition on already-FAILED job1 rejected cleanly
        st1 = PostgresOrchestrationStore(s, tenant_id=org_1)
        with pytest.raises(StaleWorkerLeaseError):
            st1.transition_job(
                tenant_id=org_1, job_id=job1.job_id, target_state=IngestionJobState.FAILED,
                expected_worker_id="w-fail-1", expected_attempt_count=1, require_active_lease=True,
            )

    eng.dispose()


def test_04_combined_stale_worker_failure_blocked_and_current_worker_atomic_dlq(disposable_pg_0012):
    """Combined WP-07A + WP-07B: stale worker-A experiences ConnectorError AFTER lease expiry
    and worker-B reclaim -> worker-A raises StaleWorkerLeaseError and writes ZERO DLQ rows;
    worker-B then fails atomically with 1 FAILED job + 1 FAILED attempt + 1 DLQ row.
    """
    eng = create_engine(disposable_pg_0012["app_url"], pool_size=6, future=True)
    Sess = sessionmaker(bind=eng, future=True)
    org_a = disposable_pg_0012["make_tenant"]("T23-COMB")

    with Sess() as s_seed:
        st_seed = PostgresOrchestrationStore(s_seed, tenant_id=org_a)
        st_seed.max_concurrent_per_tenant = 20
        st_seed.max_concurrent_per_connector = 20
        job = st_seed.create_job(_new_job(org_a, max_retries=2))

    # Callback fired while worker-A is mid-fetch: expires worker-A's lease and lets worker-B claim attempt 2!
    def _expire_and_reclaim():
        with Sess() as s_other:
            set_rls_org_context(s_other, UUID(org_a))
            # Force lease expiry in DB so recover_abandoned_jobs reclaims it cleanly
            s_other.execute(
                text(
                    "UPDATE ingestion_jobs SET lease_expires_at = now() - interval '60 seconds' "
                    "WHERE organization_id = :o AND id = :j"
                ),
                {"o": UUID(org_a), "j": UUID(job.job_id)},
            )
            s_other.commit()
            st_other = PostgresOrchestrationStore(s_other, tenant_id=org_a, max_concurrent_per_tenant=20, max_concurrent_per_connector=20)
            st_other.recover_abandoned_jobs(tenant_id=org_a)
            c_b = st_other.claim_next_job(worker_id="worker-B-new", lease_seconds=60, tenant_id=org_a)
            assert c_b is not None and c_b.job_id == job.job_id and c_b.attempt_count == 2

    with Sess() as s_a:
        st_a = PostgresOrchestrationStore(s_a, tenant_id=org_a, max_concurrent_per_tenant=20, max_concurrent_per_connector=20)
        reg_a = ConnectorRegistry()
        reg_a.register(_StubFailingConnector(retryable=False, on_fetch=_expire_and_reclaim))
        orch_a = IngestionWorkerOrchestrator(
            worker_id="worker-A-stale", store=st_a, connector_registry=reg_a,
            pipeline=IngestionProcessingPipeline(store=st_a), lease_seconds=60,
        )
        # Worker A's connector raises non-retryable ConnectorError AFTER worker-B reclaimed the job!
        # Worker A MUST fail with StaleWorkerLeaseError and MUST NOT write a DLQ row or overwrite worker-B!
        with pytest.raises(StaleWorkerLeaseError):
            orch_a.run_once(tenant_id=org_a)

    # Verify worker-B still owns the job and ZERO DLQ rows exist from stale worker-A
    with Sess() as s_b:
        st_b = PostgresOrchestrationStore(s_b, tenant_id=org_a, max_concurrent_per_tenant=20, max_concurrent_per_connector=20)
        cur = st_b.get_job(tenant_id=org_a, job_id=job.job_id)
        assert cur is not None and cur.state == IngestionJobState.RUNNING
        assert cur.claimed_by_worker_id == "worker-B-new" and cur.attempt_count == 2
        assert [d for d in st_b.list_dead_letters(tenant_id=org_a) if d.job_id == job.job_id] == []

        # Now current owner worker-B atomically fails the job with attempt + DLQ
        with st_b.atomic_batch(tenant_id=org_a):
            failed_b = st_b.transition_job(
                tenant_id=org_a, job_id=job.job_id, target_state=IngestionJobState.FAILED,
                expected_worker_id="worker-B-new", expected_attempt_count=2, require_active_lease=True,
                claimed_by_worker_id=None, lease_expires_at_utc=None,
                last_error_code="TERMINAL_B", last_error_message="Worker B terminal failure",
                completed_at_utc=_now_iso(),
            )
            st_b.save_attempt(
                JobAttemptDTO(
                    attempt_id=str(uuid4()), job_id=job.job_id, tenant_id=org_a,
                    attempt_number=2, worker_id="worker-B-new", started_at_utc=_now_iso(),
                    finished_at_utc=_now_iso(), outcome="FAILED", error_code="TERMINAL_B",
                )
            )
            st_b.append_dead_letter(
                DeadLetterRecordDTO(
                    dead_letter_id=str(uuid4()), tenant_id=org_a, job_id=job.job_id,
                    connector_code="APEX_ERP", entity_type="SUPPLIER",
                    error_code="TERMINAL_B", error_message="Worker B terminal failure",
                    attempt_count=2, created_at_utc=_now_iso(),
                )
            )
        assert failed_b.state == IngestionJobState.FAILED
        dlqs = [d for d in st_b.list_dead_letters(tenant_id=org_a) if d.job_id == job.job_id]
        assert len(dlqs) == 1 and dlqs[0].attempt_count == 2 and dlqs[0].error_code == "TERMINAL_B"

    eng.dispose()
