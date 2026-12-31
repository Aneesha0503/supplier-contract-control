"""SCC Task 23B — Final Worker Persistence Boundary & Correlation Handoff Verification Suite.

Executes exclusively against a freshly created ephemeral disposable PostgreSQL database
at `0012_ingestion_orchestration` under least-privilege `scc_app` + RLS `ENABLE`+`FORCE`.
NEVER touches `supplier_contract_control` (dev DB) or `supplier_contract_control_test`.
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.core.database import set_rls_org_context
from app.models.canonical import SourceSystem
from app.models.entities import Organization
from app.modules.integrations.connectors.base import BaseSourceConnector, PageResult
from app.modules.integrations.connectors.cursor import IngestionCursor, SourceRecordEnvelope
from app.modules.integrations.connectors.registry import ConnectorRegistry
from app.modules.integrations.orchestration.pipeline import IngestionProcessingPipeline
from app.modules.integrations.orchestration.postgres_store import PostgresOrchestrationStore
from app.modules.integrations.orchestration.schemas import (
    IngestionJobDTO,
    IngestionJobState,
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
    db_name = f"scc_t23b_bound_{uuid4().hex[:8]}"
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


def _new_job(org_id: str) -> IngestionJobDTO:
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
        max_retries=3,
    )


def _expire_and_reclaim(Sess, org_id: str, job_id: str, new_worker_id: str) -> IngestionJobDTO:
    with Sess() as s_other:
        set_rls_org_context(s_other, UUID(org_id))
        s_other.execute(
            text(
                "UPDATE ingestion_jobs SET lease_expires_at = now() - interval '60 seconds' "
                "WHERE organization_id = :o AND id = :j"
            ),
            {"o": UUID(org_id), "j": UUID(job_id)},
        )
        s_other.commit()
        st_other = PostgresOrchestrationStore(s_other, tenant_id=org_id)
        st_other.recover_abandoned_jobs(tenant_id=org_id)
        claimed_b = st_other.claim_next_job(worker_id=new_worker_id, lease_seconds=60, tenant_id=org_id)
        assert claimed_b is not None and claimed_b.job_id == job_id and claimed_b.attempt_count == 2
        return claimed_b


class _SupplierPageConnector(BaseSourceConnector):
    connector_code = "APEX_ERP"

    def __init__(self, supplier_code: str = "SUP-23B-01") -> None:
        self._supplier_code = supplier_code

    def discover_capabilities(self) -> dict:
        return {}

    def fetch_page(self, *, entity_type, cursor, page_size=50, cancellation=None) -> PageResult:
        env = SourceRecordEnvelope(
            source_system="APEX_ERP",
            entity_type="SUPPLIER",
            source_record_id=self._supplier_code,
            source_record_version="v1",
            schema_version="1.0",
            payload={
                "supplier_id": self._supplier_code,
                "supplier_code": self._supplier_code,
                "legal_name": "Apex Precision Components Ltd",
                "country": "US",
                "status": "ACTIVE",
                "updated_at": _now_iso(),
            },
        )
        return PageResult(
            records=[env],
            files=[],
            next_cursor=IngestionCursor(cursor_token="done-23b", watermark_utc=_now_iso(), has_more=False),
        )


class _RecordingCorrelationEngine:
    """Simulates an injectable persistent correlation engine with optional callback/fault."""

    def __init__(self, *, on_correlate=None, fail_with: Exception | None = None) -> None:
        self.calls: list[dict] = []
        self._on_correlate = on_correlate
        self._fail_with = fail_with

    def correlate(self, *, tenant_id: str, normalized_records, actor_name: str, actor_role: str):
        self.calls.append(
            {
                "tenant_id": tenant_id,
                "record_count": len(normalized_records),
                "actor_name": actor_name,
            }
        )
        if self._on_correlate is not None:
            self._on_correlate()
        if self._fail_with is not None:
            raise self._fail_with
        return SimpleNamespace(created_count=len(normalized_records))


@pytest.fixture(scope="module")
def disposable_pg_0012():
    db_name, maint_url, admin_url, app_url = _create_ephemeral_db_at_0012()
    try:
        adm = create_engine(admin_url, future=True)
        AdmSess = sessionmaker(bind=adm, future=True)

        def _make_tenant(prefix: str) -> str:
            oid = uuid4()
            with AdmSess() as s:
                s.add(Organization(id=oid, name=f"Org {prefix}", code=f"{prefix}-{oid.hex[:6]}"))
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

        yield {"app_url": app_url, "make_tenant": _make_tenant}
        adm.dispose()
    finally:
        _drop_ephemeral_db(db_name, maint_url)


def test_01_stale_worker_loses_lease_before_correlation_handoff_blocked(disposable_pg_0012):
    """Covers scenarios 1, 3, 4, 5, 6: Worker A loses lease AFTER page batch commit and
    IMMEDIATELY BEFORE correlation handoff -> raises StaleWorkerLeaseError, correlation engine
    is NEVER invoked (0 calls), Worker B retains ownership and completes cleanly.
    """
    eng = create_engine(disposable_pg_0012["app_url"], pool_size=6, future=True)
    Sess = sessionmaker(bind=eng, future=True)
    org_a = disposable_pg_0012["make_tenant"]("23B-CORR")

    with Sess() as s_seed:
        job = PostgresOrchestrationStore(s_seed, tenant_id=org_a).create_job(_new_job(org_a))

    corr_a = _RecordingCorrelationEngine()
    with Sess() as s_a:
        st_a = PostgresOrchestrationStore(s_a, tenant_id=org_a)
        orig_atomic = st_a.atomic_batch
        batch_calls = {"n": 0}

        def _lose_lease_before_final_batch(*, tenant_id: str):
            batch_calls["n"] += 1
            if batch_calls["n"] == 2:
                # 2nd atomic_batch is the final correlation + COMPLETED boundary!
                # Expire worker-A's lease and let worker-B reclaim attempt 2 before entering it.
                _expire_and_reclaim(Sess, org_a, job.job_id, "worker-B")
            return orig_atomic(tenant_id=tenant_id)

        reg_a = ConnectorRegistry()
        reg_a.register(_SupplierPageConnector("SUP-23B-STALE"))
        pipe_a = IngestionProcessingPipeline(store=st_a, correlation_engine=corr_a)  # type: ignore[arg-type]
        orch_a = IngestionWorkerOrchestrator(
            worker_id="worker-A", store=st_a, connector_registry=reg_a, pipeline=pipe_a, lease_seconds=60
        )
        with patch.object(st_a, "atomic_batch", side_effect=_lose_lease_before_final_batch):
            with pytest.raises(StaleWorkerLeaseError):
                orch_a.run_once(tenant_id=org_a)

    # Stale worker-A NEVER invoked correlation handoff!
    assert corr_a.calls == [], f"Stale worker MUST NOT invoke correlation engine: {corr_a.calls}"

    # Worker-B retains ownership (attempt 2), zero stale DLQs, and completes cleanly with correlation
    corr_b = _RecordingCorrelationEngine()
    with Sess() as s_b:
        st_b = PostgresOrchestrationStore(s_b, tenant_id=org_a)
        cur = st_b.get_job(tenant_id=org_a, job_id=job.job_id)
        assert cur is not None and cur.claimed_by_worker_id == "worker-B" and cur.attempt_count == 2
        assert st_b.list_dead_letters(tenant_id=org_a, job_id=job.job_id) == []

        pipe_b = IngestionProcessingPipeline(store=st_b, correlation_engine=corr_b)  # type: ignore[arg-type]
        finished = pipe_b.execute_job(job=cur, connector=_SupplierPageConnector("SUP-23B-FRESH"))
        assert finished.state == IngestionJobState.COMPLETED
        assert len(corr_b.calls) == 1 and corr_b.calls[0]["actor_name"] == "worker-B"

    eng.dispose()


def test_02_held_for_update_lock_blocks_reclaim_during_correlation_and_rolls_back_on_error(disposable_pg_0012):
    """Covers scenarios 2, 4, 8:
    (A) While final_batch_ctx holds FOR UPDATE during correlation handoff, a concurrent session
        running recover_abandoned_jobs (FOR UPDATE SKIP LOCKED) CANNOT steal the job.
    (B) If correlation handoff raises an exception, final_batch_ctx rolls back so the job is NOT
        left in COMPLETED state.
    """
    eng = create_engine(disposable_pg_0012["app_url"], pool_size=6, future=True)
    Sess = sessionmaker(bind=eng, future=True)
    org_a = disposable_pg_0012["make_tenant"]("23B-LOCK")

    with Sess() as s_seed:
        job = PostgresOrchestrationStore(s_seed, tenant_id=org_a).create_job(_new_job(org_a))

    reclaimed_during_handoff: list[int] = []

    def _attempt_concurrent_reclaim_from_other_session():
        # Separate PG connection tries to reclaim with far-future timestamp while FOR UPDATE is held!
        with Sess() as s_other:
            st_other = PostgresOrchestrationStore(s_other, tenant_id=org_a)
            far_future = datetime(2099, 1, 1, tzinfo=timezone.utc)
            rec = st_other.recover_abandoned_jobs(now=far_future, tenant_id=org_a)
            reclaimed_during_handoff.append(len(rec))

    corr_fail = _RecordingCorrelationEngine(
        on_correlate=_attempt_concurrent_reclaim_from_other_session,
        fail_with=RuntimeError("Simulated persistent correlation DB failure"),
    )
    with Sess() as s_a:
        st_a = PostgresOrchestrationStore(s_a, tenant_id=org_a)
        reg_a = ConnectorRegistry()
        reg_a.register(_SupplierPageConnector("SUP-23B-LOCK"))
        pipe_a = IngestionProcessingPipeline(store=st_a, correlation_engine=corr_fail)  # type: ignore[arg-type]
        orch_a = IngestionWorkerOrchestrator(
            worker_id="worker-A", store=st_a, connector_registry=reg_a, pipeline=pipe_a, lease_seconds=60
        )
        with pytest.raises(RuntimeError, match="Simulated persistent correlation DB failure"):
            orch_a.run_once(tenant_id=org_a)

    # Concurrent recover_abandoned_jobs saw 0 rows because FOR UPDATE lock was held!
    assert reclaimed_during_handoff == [0]
    # Because correlation failed inside atomic_batch, job was NOT falsely marked COMPLETED!
    with Sess() as s_chk:
        st_chk = PostgresOrchestrationStore(s_chk, tenant_id=org_a)
        cur = st_chk.get_job(tenant_id=org_a, job_id=job.job_id)
        assert cur is not None and cur.state != IngestionJobState.COMPLETED

    eng.dispose()


def test_03_tenant_isolation_and_successful_fenced_execution_unchanged(disposable_pg_0012):
    """Covers scenarios 9 & 10: tenant isolation preserved and normal fenced worker execution
    completes cleanly with correlation handoff.
    """
    eng = create_engine(disposable_pg_0012["app_url"], pool_size=6, future=True)
    Sess = sessionmaker(bind=eng, future=True)
    org_a = disposable_pg_0012["make_tenant"]("23B-OK-A")
    org_b = disposable_pg_0012["make_tenant"]("23B-OK-B")

    corr = _RecordingCorrelationEngine()
    with Sess() as s:
        st = PostgresOrchestrationStore(s, tenant_id=org_a)
        job = st.create_job(_new_job(org_a))
        reg = ConnectorRegistry()
        reg.register(_SupplierPageConnector("SUP-23B-OK"))
        orch = IngestionWorkerOrchestrator(
            worker_id="worker-OK",
            store=st,
            connector_registry=reg,
            pipeline=IngestionProcessingPipeline(store=st, correlation_engine=corr),  # type: ignore[arg-type]
            lease_seconds=60,
        )
        finished = orch.run_once(tenant_id=org_a)
        assert finished is not None and finished.state == IngestionJobState.COMPLETED
        assert finished.correlations_created == 1
        assert len(corr.calls) == 1
        # Cross-tenant isolation: org_b cannot see org_a's job
        st_b = PostgresOrchestrationStore(s, tenant_id=org_b)
        assert st_b.get_job(tenant_id=org_b, job_id=job.job_id) is None

    eng.dispose()
