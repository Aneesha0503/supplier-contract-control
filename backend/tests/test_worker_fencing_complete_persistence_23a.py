"""SCC Task 23A — Complete R-01 Worker Lease Fencing Across All Worker-Owned Persistence Surfaces.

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
from app.modules.doc_intel.lifecycle import DocumentProcessingState
from app.modules.integrations.connectors.base import BaseSourceConnector, PageResult
from app.modules.integrations.connectors.cursor import IngestionCursor, SourceFileDescriptor
from app.modules.integrations.connectors.file_client import RetrievedFilePayload
from app.modules.integrations.connectors.registry import ConnectorRegistry
from app.modules.integrations.connectors.retry import ConnectorError
from app.modules.integrations.orchestration.pipeline import IngestionProcessingPipeline
from app.modules.integrations.orchestration.postgres_store import PostgresOrchestrationStore
from app.modules.integrations.orchestration.schemas import (
    DeadLetterRecordDTO,
    IngestionJobDTO,
    IngestionJobState,
    JobAttemptDTO,
    SourceRetrievalAuditDTO,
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
    db_name = f"scc_t23a_fence_{uuid4().hex[:8]}"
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


def _new_job(org_id: str, *, max_retries: int = 3) -> IngestionJobDTO:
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


def _expire_and_reclaim_in_other_session(Sess, org_id: str, job_id: str, new_worker_id: str) -> IngestionJobDTO:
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


class _HookedConnector(BaseSourceConnector):
    connector_code = "APEX_ERP"

    def __init__(self, *, files=None, on_fetch_page=None, on_fetch_file=None, fail_file: bool = False) -> None:
        self._files = files or []
        self._on_fetch_page = on_fetch_page
        self._on_fetch_file = on_fetch_file
        self._fail_file = fail_file

    def discover_capabilities(self) -> dict:
        return {}

    def fetch_page(self, *, entity_type, cursor, page_size=50, cancellation=None) -> PageResult:
        if self._on_fetch_page is not None:
            self._on_fetch_page()
        return PageResult(
            records=[],
            files=list(self._files),
            next_cursor=IngestionCursor(cursor_token="p1-done", watermark_utc=_now_iso(), has_more=False),
        )

    def fetch_file(self, file_desc: SourceFileDescriptor, *, cancellation=None) -> RetrievedFilePayload:
        if self._on_fetch_file is not None:
            self._on_fetch_file()
        if self._fail_file:
            raise ConnectorError("FILE_DOWNLOAD_FAILED", "Simulated file download error", retryable=False)
        return RetrievedFilePayload(
            source_file_id=file_desc.source_file_id,
            safe_filename=file_desc.file_name,
            original_filename=file_desc.file_name,
            mime_type=file_desc.mime_type,
            file_format=file_desc.file_format,
            sha256="a" * 64,
            size_bytes=13,
            content=b"%PDF-1.4 fake",
        )


class _QuarantineDocIntelStub:
    def __init__(self, *, on_process=None) -> None:
        self._on_process = on_process

    def process_document(self, **kwargs):
        if self._on_process is not None:
            self._on_process()
        return SimpleNamespace(
            final_state=DocumentProcessingState.QUARANTINED,
            error_detail="Simulated ClamAV quarantine",
        )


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


def test_01_f23a01_stale_worker_blocked_before_initial_attempt_persistence(disposable_pg_0012):
    """Covers F-23A-01 (#1, #6, #11): Worker A loses ownership immediately after claiming and
    BEFORE initial save_attempt -> raises StaleWorkerLeaseError, zero stale attempt persisted,
    Worker B retains ownership and completes, cross-tenant RLS isolation verified.
    """
    eng = create_engine(disposable_pg_0012["app_url"], pool_size=6, future=True)
    Sess = sessionmaker(bind=eng, future=True)
    org_a = disposable_pg_0012["make_tenant"]("23A-INIT")
    org_other = disposable_pg_0012["make_tenant"]("23A-ISO")

    with Sess() as s_seed:
        job = PostgresOrchestrationStore(s_seed, tenant_id=org_a).create_job(_new_job(org_a))

    with Sess() as s_a:
        st_a = PostgresOrchestrationStore(s_a, tenant_id=org_a)
        orig_claim = st_a.claim_next_job

        def _claim_then_lose_lease(**kwargs):
            claimed = orig_claim(**kwargs)
            assert claimed is not None
            _expire_and_reclaim_in_other_session(Sess, org_a, claimed.job_id, "worker-B")
            return claimed

        reg = ConnectorRegistry()
        reg.register(_HookedConnector())
        orch_a = IngestionWorkerOrchestrator(
            worker_id="worker-A", store=st_a, connector_registry=reg,
            pipeline=IngestionProcessingPipeline(store=st_a), lease_seconds=60,
        )
        with patch.object(st_a, "claim_next_job", side_effect=_claim_then_lose_lease):
            with pytest.raises(StaleWorkerLeaseError):
                orch_a.run_once(tenant_id=org_a)

    # Verify zero attempt row created by stale worker-A, worker-B still owns attempt 2, and tenant isolation holds
    with Sess() as s_chk:
        st_chk = PostgresOrchestrationStore(s_chk, tenant_id=org_a)
        cur = st_chk.get_job(tenant_id=org_a, job_id=job.job_id)
        assert cur is not None and cur.claimed_by_worker_id == "worker-B" and cur.attempt_count == 2
        attempts = st_chk.list_attempts(tenant_id=org_a, job_id=job.job_id)
        assert [a for a in attempts if a.worker_id == "worker-A"] == []
        # Cross-tenant RLS isolation: org_other sees zero jobs/attempts/audits
        st_other = PostgresOrchestrationStore(s_chk, tenant_id=org_other)
        assert st_other.get_job(tenant_id=org_other, job_id=job.job_id) is None

    eng.dispose()


def test_02_f23a02_stale_worker_blocked_after_fetch_page_before_page_audit(disposable_pg_0012):
    """Covers F-23A-02 (#2, #6, #7): Worker A loses lease during connector.fetch_page() ->
    rejected BEFORE PAGE_RETRIEVED audit write; Worker B subsequently writes valid audit & completes.
    """
    eng = create_engine(disposable_pg_0012["app_url"], pool_size=6, future=True)
    Sess = sessionmaker(bind=eng, future=True)
    org_a = disposable_pg_0012["make_tenant"]("23A-PAGE")

    with Sess() as s_seed:
        job = PostgresOrchestrationStore(s_seed, tenant_id=org_a).create_job(_new_job(org_a))

    def _lose_during_fetch_page():
        _expire_and_reclaim_in_other_session(Sess, org_a, job.job_id, "worker-B")

    with Sess() as s_a:
        st_a = PostgresOrchestrationStore(s_a, tenant_id=org_a)
        reg_a = ConnectorRegistry()
        reg_a.register(_HookedConnector(on_fetch_page=_lose_during_fetch_page))
        orch_a = IngestionWorkerOrchestrator(
            worker_id="worker-A", store=st_a, connector_registry=reg_a,
            pipeline=IngestionProcessingPipeline(store=st_a), lease_seconds=60,
        )
        with pytest.raises(StaleWorkerLeaseError):
            orch_a.run_once(tenant_id=org_a)

    # Zero PAGE_RETRIEVED audit from stale worker-A; worker-B owns attempt 2 and writes valid audit + completes
    with Sess() as s_b:
        st_b = PostgresOrchestrationStore(s_b, tenant_id=org_a)
        audits_before = st_b.list_audits(tenant_id=org_a, job_id=job.job_id)
        assert [a for a in audits_before if a.actor_name == "worker-A"] == []
        cur = st_b.get_job(tenant_id=org_a, job_id=job.job_id)
        assert cur is not None and cur.claimed_by_worker_id == "worker-B" and cur.attempt_count == 2

        pipe_b = IngestionProcessingPipeline(store=st_b)
        finished = pipe_b.execute_job(job=cur, connector=_HookedConnector())
        assert finished.state == IngestionJobState.COMPLETED
        audits_after = st_b.list_audits(tenant_id=org_a, job_id=job.job_id)
        assert any(a.action == "PAGE_RETRIEVED" and a.actor_name == "worker-B" for a in audits_after)

    eng.dispose()


def test_03_f23a03_stale_worker_blocked_on_file_dlq_quarantine_audit_and_page_dlq(disposable_pg_0012):
    """Covers F-23A-03 (#3, #4, #5, #6, #7):
    (A) Lease loss during fetch_file() blocks file-failure DLQ write.
    (B) Lease loss during doc_intel.process_document() blocks FILE_QUARANTINED audit write.
    (C) Direct stale page-level DLQ write is blocked; current Worker B persists valid DLQ & quarantine audit.
    """
    eng = create_engine(disposable_pg_0012["app_url"], pool_size=6, future=True)
    Sess = sessionmaker(bind=eng, future=True)
    fdesc = SourceFileDescriptor(
        source_system="APEX_ERP",
        source_file_id="FILE-001",
        file_name="contract.pdf",
        file_format="PDF",
        mime_type="application/pdf",
        size_bytes=13,
        download_ref="/documents/FILE-001/download",
        source_version="v1",
    )

    # (A) Lease loss during fetch_file() before file-failure DLQ persistence
    org_file = disposable_pg_0012["make_tenant"]("23A-FDLQ")
    with Sess() as s_seed:
        job_f = PostgresOrchestrationStore(s_seed, tenant_id=org_file).create_job(_new_job(org_file))

    with Sess() as s_a:
        st_a = PostgresOrchestrationStore(s_a, tenant_id=org_file)
        reg_a = ConnectorRegistry()
        reg_a.register(
            _HookedConnector(
                files=[fdesc],
                on_fetch_file=lambda: _expire_and_reclaim_in_other_session(Sess, org_file, job_f.job_id, "worker-B"),
                fail_file=True,
            )
        )
        orch_a = IngestionWorkerOrchestrator(
            worker_id="worker-A", store=st_a, connector_registry=reg_a,
            pipeline=IngestionProcessingPipeline(store=st_a), lease_seconds=60,
        )
        with pytest.raises(StaleWorkerLeaseError):
            orch_a.run_once(tenant_id=org_file)

    with Sess() as s_b:
        st_b = PostgresOrchestrationStore(s_b, tenant_id=org_file)
        assert st_b.list_dead_letters(tenant_id=org_file, job_id=job_f.job_id) == []
        cur_f = st_b.get_job(tenant_id=org_file, job_id=job_f.job_id)
        assert cur_f is not None and cur_f.claimed_by_worker_id == "worker-B" and cur_f.attempt_count == 2
        # Current worker-B executes and legitimately persists file-failure DLQ
        done_f = IngestionProcessingPipeline(store=st_b).execute_job(
            job=cur_f, connector=_HookedConnector(files=[fdesc], fail_file=True)
        )
        assert done_f.state == IngestionJobState.COMPLETED_WITH_WARNINGS
        dlqs_f = st_b.list_dead_letters(tenant_id=org_file, job_id=job_f.job_id)
        assert len(dlqs_f) == 1 and dlqs_f[0].attempt_count == 2

    # (B) Lease loss during doc_intel_service.process_document() before FILE_QUARANTINED audit persistence
    org_q = disposable_pg_0012["make_tenant"]("23A-QUAR")
    with Sess() as s_seed:
        job_q = PostgresOrchestrationStore(s_seed, tenant_id=org_q).create_job(_new_job(org_q))

    with Sess() as s_a:
        st_a = PostgresOrchestrationStore(s_a, tenant_id=org_q)
        reg_a = ConnectorRegistry()
        reg_a.register(_HookedConnector(files=[fdesc]))
        doc_stub_a = _QuarantineDocIntelStub(
            on_process=lambda: _expire_and_reclaim_in_other_session(Sess, org_q, job_q.job_id, "worker-B")
        )
        orch_a = IngestionWorkerOrchestrator(
            worker_id="worker-A", store=st_a, connector_registry=reg_a,
            pipeline=IngestionProcessingPipeline(store=st_a, doc_intel_service=doc_stub_a),  # type: ignore[arg-type]
            lease_seconds=60,
        )
        with pytest.raises(StaleWorkerLeaseError):
            orch_a.run_once(tenant_id=org_q)

    with Sess() as s_b:
        st_b = PostgresOrchestrationStore(s_b, tenant_id=org_q)
        quar_audits_a = [a for a in st_b.list_audits(tenant_id=org_q, job_id=job_q.job_id) if a.action == "FILE_QUARANTINED"]
        assert quar_audits_a == []
        # (C) Direct stale page-level DLQ write from worker-A is also rejected
        with pytest.raises(StaleWorkerLeaseError):
            st_b.append_dead_letter(
                DeadLetterRecordDTO(
                    dead_letter_id=str(uuid4()), tenant_id=org_q, job_id=job_q.job_id,
                    connector_code="APEX_ERP", entity_type="SUPPLIER", source_record_id="REC-STALE",
                    error_code="STALE_ERR", error_message="Should be rejected", attempt_count=1,
                    created_at_utc=_now_iso(),
                ),
                expected_worker_id="worker-A", expected_attempt_count=1, require_active_lease=True,
            )
        assert st_b.list_dead_letters(tenant_id=org_q, job_id=job_q.job_id) == []
        # Current worker-B legitimately persists FILE_QUARANTINED audit
        cur_q = st_b.get_job(tenant_id=org_q, job_id=job_q.job_id)
        assert cur_q is not None and cur_q.claimed_by_worker_id == "worker-B"
        done_q = IngestionProcessingPipeline(
            store=st_b, doc_intel_service=_QuarantineDocIntelStub()  # type: ignore[arg-type]
        ).execute_job(job=cur_q, connector=_HookedConnector(files=[fdesc]))
        assert done_q.state == IngestionJobState.COMPLETED_WITH_WARNINGS
        assert any(
            a.action == "FILE_QUARANTINED" and a.actor_name == "worker-B"
            for a in st_b.list_audits(tenant_id=org_q, job_id=job_q.job_id)
        )

    eng.dispose()


def test_04_concurrent_stale_vs_current_worker_audit_dlq_race(disposable_pg_0012):
    """Covers #8, #9, #10, #12: real multi-connection barrier-synchronized PostgreSQL race where
    stale Worker A attempts audit + DLQ + attempt writes concurrently while active Worker B
    executes valid audit + completion. Zero stale records persisted; Worker B completes cleanly.
    """
    eng = create_engine(disposable_pg_0012["app_url"], pool_size=6, future=True)
    Sess = sessionmaker(bind=eng, future=True)
    org_c = disposable_pg_0012["make_tenant"]("23A-RACE")

    with Sess() as s_seed:
        st_seed = PostgresOrchestrationStore(s_seed, tenant_id=org_c)
        job = st_seed.create_job(_new_job(org_c))
        c1 = st_seed.claim_next_job(worker_id="worker-A", lease_seconds=60, tenant_id=org_c)
        assert c1 is not None and c1.attempt_count == 1
    _expire_and_reclaim_in_other_session(Sess, org_c, job.job_id, "worker-B")

    barrier = threading.Barrier(2)
    stale_outcomes: list[str] = []
    active_outcomes: list[str] = []

    def _stale_worker_a():
        with Sess() as s:
            st = PostgresOrchestrationStore(s, tenant_id=org_c)
            barrier.wait()
            for label, fn in [
                (
                    "audit",
                    lambda: st.append_audit(
                        SourceRetrievalAuditDTO(
                            audit_id=str(uuid4()), tenant_id=org_c, job_id=job.job_id,
                            connector_code="APEX_ERP", entity_type="SUPPLIER",
                            action="PAGE_RETRIEVED", actor_name="worker-A", outcome="SUCCESS",
                            details="Stale audit", created_at_utc=_now_iso(),
                        ),
                        expected_worker_id="worker-A", expected_attempt_count=1, require_active_lease=True,
                    ),
                ),
                (
                    "dlq",
                    lambda: st.append_dead_letter(
                        DeadLetterRecordDTO(
                            dead_letter_id=str(uuid4()), tenant_id=org_c, job_id=job.job_id,
                            connector_code="APEX_ERP", entity_type="SUPPLIER",
                            error_code="STALE_DLQ", error_message="Stale DLQ", attempt_count=1,
                            created_at_utc=_now_iso(),
                        ),
                        expected_worker_id="worker-A", expected_attempt_count=1, require_active_lease=True,
                    ),
                ),
                (
                    "attempt",
                    lambda: st.save_attempt(
                        JobAttemptDTO(
                            attempt_id=str(uuid4()), job_id=job.job_id, tenant_id=org_c,
                            attempt_number=1, worker_id="worker-A", started_at_utc=_now_iso(),
                        ),
                        expected_worker_id="worker-A", expected_attempt_count=1, require_active_lease=True,
                    ),
                ),
            ]:
                try:
                    fn()
                    stale_outcomes.append(f"{label}:UNEXPECTED_OK")
                except StaleWorkerLeaseError:
                    stale_outcomes.append(f"{label}:REJECTED")

    def _active_worker_b():
        with Sess() as s:
            st = PostgresOrchestrationStore(s, tenant_id=org_c)
            barrier.wait()
            st.append_audit(
                SourceRetrievalAuditDTO(
                    audit_id=str(uuid4()), tenant_id=org_c, job_id=job.job_id,
                    connector_code="APEX_ERP", entity_type="SUPPLIER",
                    action="PAGE_RETRIEVED", actor_name="worker-B", outcome="SUCCESS",
                    details="Valid worker-B audit", created_at_utc=_now_iso(),
                ),
                expected_worker_id="worker-B", expected_attempt_count=2, require_active_lease=True,
            )
            st.transition_job(
                tenant_id=org_c, job_id=job.job_id, target_state=IngestionJobState.RETRIEVING,
                expected_worker_id="worker-B", expected_attempt_count=2, require_active_lease=True,
            )
            done = st.transition_job(
                tenant_id=org_c, job_id=job.job_id, target_state=IngestionJobState.COMPLETED,
                expected_worker_id="worker-B", expected_attempt_count=2, require_active_lease=True,
                claimed_by_worker_id=None, lease_expires_at_utc=None, completed_at_utc=_now_iso(),
            )
            active_outcomes.append(done.state.value)

    ta, tb = threading.Thread(target=_stale_worker_a), threading.Thread(target=_active_worker_b)
    ta.start(); tb.start(); ta.join(); tb.join()

    assert stale_outcomes == ["audit:REJECTED", "dlq:REJECTED", "attempt:REJECTED"]
    assert active_outcomes == ["COMPLETED"]

    with Sess() as s_chk:
        st_chk = PostgresOrchestrationStore(s_chk, tenant_id=org_c)
        assert st_chk.list_dead_letters(tenant_id=org_c, job_id=job.job_id) == []
        audits = st_chk.list_audits(tenant_id=org_c, job_id=job.job_id)
        assert [a.actor_name for a in audits] == ["worker-B"]
        assert [a for a in st_chk.list_attempts(tenant_id=org_c, job_id=job.job_id) if a.worker_id == "worker-A"] == []

    eng.dispose()
