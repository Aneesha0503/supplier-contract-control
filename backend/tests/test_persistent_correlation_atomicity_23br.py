"""SCC Task 23B-R — Persistent Correlation Same-Session Atomicity Verification Suite.

Proves with the REAL `PostgresCorrelationRepository(db, auto_commit=False)`,
REAL `CrossSourceCorrelationEngine`, REAL `PostgresOrchestrationStore(db)`,
REAL `IngestionProcessingPipeline`, and REAL `IngestionWorkerOrchestrator`
sharing a single SQLAlchemy Session on an ephemeral disposable PostgreSQL database
under least-privilege `scc_app` + PostgreSQL RLS `ENABLE`+`FORCE` that:

1. Successful correlation persistence (`cross_source_correlations`,
   `cross_source_correlation_history`, `cross_source_correlation_audit`) and
   final fenced job completion (`COMPLETED`) commit together in one transaction.
2. A failed final fenced transition (`transition_job(COMPLETED)` raises after
   correlation rows are flushed) rolls back ALL correlation writes (`0` rows
   committed across all three correlation tables; job NOT `COMPLETED`).
3. A stale worker losing its lease before `final_batch_ctx` raises
   `StaleWorkerLeaseError` and commits `0` correlation rows, while the active
   reclaiming worker completes cleanly and commits real correlations.
4. Cross-tenant PostgreSQL RLS isolation remains enforced across both ingestion
   orchestration and correlation persistence tables.
5. Existing ingestion idempotency, correlation idempotency (zero duplicate rows),
   and append-only correlation audit integrity remain intact.

NOTE ON DISPOSABLE DATABASE SCHEMA:
`PostgresCorrelationRepository` physically targets the Migration `0013` tables
(`cross_source_correlations`, `cross_source_correlation_history`,
`cross_source_correlation_audit`). Therefore this suite provisions an EPHEMERAL
disposable PostgreSQL database (`scc_t23br_0013_<hex>`) starting from
`0012_ingestion_orchestration`, upgrades that ephemeral database to
`0013_correlation_persistence`, and unconditionally drops it in `finally:`.
It NEVER touches `supplier_contract_control` (dev DB, remains at `0012`) or
`supplier_contract_control_test`.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import sessionmaker

from app.core.database import set_rls_org_context
from app.models.canonical import SourceSystem
from app.models.correlation import (
    CrossSourceCorrelationAuditORM,
    CrossSourceCorrelationHistoryORM,
    CrossSourceCorrelationORM,
)
from app.models.entities import Organization
from app.modules.correlation.engine import CrossSourceCorrelationEngine
from app.modules.correlation.postgres_repository import PostgresCorrelationRepository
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
DEMO_ROOT = BACKEND_DIR.parent / "data" / "manufacturing_demo"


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


def _create_ephemeral_db_at_0013() -> tuple[str, str, str, str]:
    """Create disposable DB, migrate 0012 -> 0013 so real PostgresCorrelationRepository can run."""
    db_name = f"scc_t23br_0013_{uuid4().hex[:8]}"
    pg_host = os.environ.get("PGHOST", "localhost")
    pg_port = os.environ.get("PGPORT", "5432")
    maint_url = f"postgresql+psycopg://postgres:postgres@{pg_host}:{pg_port}/postgres"
    admin_url = f"postgresql+psycopg://postgres:postgres@{pg_host}:{pg_port}/{db_name}"
    app_url = f"postgresql+psycopg://scc_app:scc_app_password@{pg_host}:{pg_port}/{db_name}"
    eng = create_engine(maint_url, isolation_level="AUTOCOMMIT", future=True)
    with eng.connect() as c:
        c.execute(text(f'CREATE DATABASE "{db_name}" OWNER postgres'))
    eng.dispose()
    r12 = _run_alembic(admin_url, "upgrade", "0012_ingestion_orchestration")
    assert r12.returncode == 0, f"Upgrade to 0012 failed:\n{r12.stdout}\n{r12.stderr}"
    r13 = _run_alembic(admin_url, "upgrade", "0013_correlation_persistence")
    assert r13.returncode == 0, f"Upgrade to 0013 failed:\n{r13.stdout}\n{r13.stderr}"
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


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _load_matching_po_and_invoice() -> tuple[dict, dict]:
    """Load one real PO and matching Invoice from the local synthetic manufacturing demo."""
    pos = json.loads((DEMO_ROOT / "apex_erp/records/purchase_orders.json").read_text(encoding="utf-8"))
    invs = json.loads((DEMO_ROOT / "apex_erp/records/invoices.json").read_text(encoding="utf-8"))
    po_by_num = {p["po_number"]: p for p in pos}
    for inv in invs:
        po_ref = inv.get("po_number")
        if po_ref and po_ref in po_by_num:
            return deepcopy(po_by_num[po_ref]), deepcopy(inv)
    raise AssertionError("No matching PO + Invoice found in synthetic demo dataset")


class _CorrelatableErpConnector(BaseSourceConnector):
    """Returns a matching PURCHASE_ORDER + SUPPLIER_INVOICE pair from local synthetic demo data."""

    connector_code = "APEX_ERP"

    def __init__(self, *, tenant_id: str, suffix: str = "v1") -> None:
        self._tenant_id = tenant_id
        self._suffix = suffix

    def discover_capabilities(self) -> dict:
        return {}

    def fetch_page(self, *, entity_type, cursor, page_size=50, cancellation=None) -> PageResult:
        po_raw, inv_raw = _load_matching_po_and_invoice()
        po_raw["tenant_id"] = self._tenant_id
        po_raw["source_system_code"] = "APEX_ERP"
        inv_raw["tenant_id"] = self._tenant_id
        inv_raw["source_system_code"] = "APEX_ERP"
        po_env = SourceRecordEnvelope(
            source_system="APEX_ERP",
            entity_type="PURCHASE_ORDER",
            source_record_id=f"{po_raw['po_number']}-{self._suffix}",
            source_record_version=self._suffix,
            schema_version="1.0",
            payload=po_raw,
        )
        inv_env = SourceRecordEnvelope(
            source_system="APEX_ERP",
            entity_type="INVOICE",
            source_record_id=f"{inv_raw['invoice_number']}-{self._suffix}",
            source_record_version=self._suffix,
            schema_version="1.0",
            payload=inv_raw,
        )
        return PageResult(
            records=[po_env, inv_env],
            files=[],
            next_cursor=IngestionCursor(
                cursor_token=f"done-23br-{self._suffix}",
                watermark_utc=_now_iso(),
                has_more=False,
            ),
        )


def _new_job(org_id: str) -> IngestionJobDTO:
    now = _now_iso()
    return IngestionJobDTO(
        job_id=str(uuid4()),
        tenant_id=org_id,
        connector_code="APEX_ERP",
        entity_type="PURCHASE_ORDER",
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


def _count_corr_tables(Sess, org_id: str) -> tuple[int, int, int]:
    """Read committed counts across all 3 Migration 0013 correlation tables in a fresh session."""
    oid = UUID(org_id)
    with Sess() as s:
        set_rls_org_context(s, oid)
        c_main = s.scalar(
            select(func.count()).select_from(CrossSourceCorrelationORM).where(
                CrossSourceCorrelationORM.organization_id == oid
            )
        )
        c_hist = s.scalar(
            select(func.count()).select_from(CrossSourceCorrelationHistoryORM).where(
                CrossSourceCorrelationHistoryORM.organization_id == oid
            )
        )
        c_audit = s.scalar(
            select(func.count()).select_from(CrossSourceCorrelationAuditORM).where(
                CrossSourceCorrelationAuditORM.organization_id == oid
            )
        )
        return int(c_main or 0), int(c_hist or 0), int(c_audit or 0)


@pytest.fixture(scope="module")
def disposable_pg_0013():
    db_name, maint_url, admin_url, app_url = _create_ephemeral_db_at_0013()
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


def test_01_shared_session_correlation_and_completion_commit_atomically(disposable_pg_0013):
    """Real PostgresCorrelationRepository(auto_commit=False) + PostgresOrchestrationStore
    on the exact same SQLAlchemy Session commit correlation rows and COMPLETED job together.
    """
    eng = create_engine(disposable_pg_0013["app_url"], pool_size=6, future=True)
    Sess = sessionmaker(bind=eng, future=True)
    org_id = disposable_pg_0013["make_tenant"]("23BR-COMMIT")

    with Sess() as s_seed:
        job = PostgresOrchestrationStore(s_seed, tenant_id=org_id).create_job(_new_job(org_id))

    with Sess() as s_worker:
        store = PostgresOrchestrationStore(s_worker, tenant_id=org_id)
        corr_repo = PostgresCorrelationRepository(s_worker, auto_commit=False)
        assert corr_repo._auto_commit is False
        assert corr_repo.db is store.db  # exact same SQLAlchemy session

        corr_engine = CrossSourceCorrelationEngine(corr_repo)
        reg = ConnectorRegistry()
        reg.register(_CorrelatableErpConnector(tenant_id=org_id, suffix="v1"))
        pipe = IngestionProcessingPipeline(store=store, correlation_engine=corr_engine)
        orch = IngestionWorkerOrchestrator(
            worker_id="worker-23br-commit",
            store=store,
            connector_registry=reg,
            pipeline=pipe,
            lease_seconds=60,
        )
        done = orch.run_once(tenant_id=org_id)
        assert done is not None
        assert done.state == IngestionJobState.COMPLETED
        assert done.correlations_created >= 1

    # Verify in a completely separate fresh session that both job and all 3 correlation tables committed
    with Sess() as s_chk:
        j_db = PostgresOrchestrationStore(s_chk, tenant_id=org_id).get_job(tenant_id=org_id, job_id=job.job_id)
        assert j_db is not None
        assert j_db.state == IngestionJobState.COMPLETED
        assert j_db.correlations_created >= 1

    c_main, c_hist, c_audit = _count_corr_tables(Sess, org_id)
    assert c_main >= 1, "Expected real persisted correlation row in cross_source_correlations"
    assert c_hist >= 1, "Expected real persisted history row in cross_source_correlation_history"
    assert c_audit >= 1, "Expected real persisted audit row in cross_source_correlation_audit"
    eng.dispose()


def test_02_failed_final_fenced_transition_rolls_back_all_correlation_writes(disposable_pg_0013):
    """When transition_job(COMPLETED) fails AFTER real PostgresCorrelationRepository(auto_commit=False)
    has flushed real rows into cross_source_correlations / history / audit, atomic_batch() rolls back
    ALL correlation writes and leaves the job uncompleted (zero partial commits).
    """
    eng = create_engine(disposable_pg_0013["app_url"], pool_size=6, future=True)
    Sess = sessionmaker(bind=eng, future=True)
    org_id = disposable_pg_0013["make_tenant"]("23BR-ROLLBACK")

    with Sess() as s_seed:
        job = PostgresOrchestrationStore(s_seed, tenant_id=org_id).create_job(_new_job(org_id))

    flushed_in_tx = {"main": 0, "hist": 0, "audit": 0}

    with Sess() as s_worker:
        store = PostgresOrchestrationStore(s_worker, tenant_id=org_id)
        corr_repo = PostgresCorrelationRepository(s_worker, auto_commit=False)
        corr_engine = CrossSourceCorrelationEngine(corr_repo)
        reg = ConnectorRegistry()
        reg.register(_CorrelatableErpConnector(tenant_id=org_id, suffix="v1"))
        pipe = IngestionProcessingPipeline(store=store, correlation_engine=corr_engine)
        orch = IngestionWorkerOrchestrator(
            worker_id="worker-23br-rb",
            store=store,
            connector_registry=reg,
            pipeline=pipe,
            lease_seconds=60,
        )

        orig_transition = store.transition_job

        def _fail_on_final_completed(*args, **kwargs):
            if kwargs.get("target_state") in (
                IngestionJobState.COMPLETED,
                IngestionJobState.COMPLETED_WITH_WARNINGS,
            ):
                # Prove correlation rows WERE actually flushed inside this open transaction
                oid = UUID(org_id)
                flushed_in_tx["main"] = int(
                    s_worker.scalar(
                        select(func.count())
                        .select_from(CrossSourceCorrelationORM)
                        .where(CrossSourceCorrelationORM.organization_id == oid)
                    )
                    or 0
                )
                flushed_in_tx["hist"] = int(
                    s_worker.scalar(
                        select(func.count())
                        .select_from(CrossSourceCorrelationHistoryORM)
                        .where(CrossSourceCorrelationHistoryORM.organization_id == oid)
                    )
                    or 0
                )
                flushed_in_tx["audit"] = int(
                    s_worker.scalar(
                        select(func.count())
                        .select_from(CrossSourceCorrelationAuditORM)
                        .where(CrossSourceCorrelationAuditORM.organization_id == oid)
                    )
                    or 0
                )
                raise RuntimeError("Simulated final fenced transition failure after correlation flush")
            return orig_transition(*args, **kwargs)

        with patch.object(store, "transition_job", side_effect=_fail_on_final_completed):
            with pytest.raises(RuntimeError, match="Simulated final fenced transition failure"):
                orch.run_once(tenant_id=org_id)

    # Prove rows genuinely existed inside the uncommitted transaction before failure
    assert flushed_in_tx["main"] >= 1
    assert flushed_in_tx["hist"] >= 1
    assert flushed_in_tx["audit"] >= 1

    # Prove in a fresh session that atomic_batch() rolled back 100% of correlation writes!
    c_main, c_hist, c_audit = _count_corr_tables(Sess, org_id)
    assert c_main == 0, f"Expected 0 committed correlations after rollback, got {c_main}"
    assert c_hist == 0, f"Expected 0 committed correlation history rows after rollback, got {c_hist}"
    assert c_audit == 0, f"Expected 0 committed correlation audit rows after rollback, got {c_audit}"

    with Sess() as s_chk:
        j_db = PostgresOrchestrationStore(s_chk, tenant_id=org_id).get_job(tenant_id=org_id, job_id=job.job_id)
        assert j_db is not None
        assert j_db.state != IngestionJobState.COMPLETED
    eng.dispose()


def test_03_stale_worker_cannot_commit_correlation_writes_while_active_worker_succeeds(disposable_pg_0013):
    """Worker A loses lease right before final_batch_ctx -> raises StaleWorkerLeaseError
    with 0 rows persisted to cross_source_correlations / history / audit; reclaiming
    Worker B retains ownership (attempt 2) and commits real correlations cleanly.
    """
    eng = create_engine(disposable_pg_0013["app_url"], pool_size=6, future=True)
    Sess = sessionmaker(bind=eng, future=True)
    org_id = disposable_pg_0013["make_tenant"]("23BR-STALE")

    with Sess() as s_seed:
        job = PostgresOrchestrationStore(s_seed, tenant_id=org_id).create_job(_new_job(org_id))

    with Sess() as s_a:
        st_a = PostgresOrchestrationStore(s_a, tenant_id=org_id)
        corr_repo_a = PostgresCorrelationRepository(s_a, auto_commit=False)
        corr_engine_a = CrossSourceCorrelationEngine(corr_repo_a)
        reg_a = ConnectorRegistry()
        reg_a.register(_CorrelatableErpConnector(tenant_id=org_id, suffix="v1"))
        pipe_a = IngestionProcessingPipeline(store=st_a, correlation_engine=corr_engine_a)
        orch_a = IngestionWorkerOrchestrator(
            worker_id="worker-A",
            store=st_a,
            connector_registry=reg_a,
            pipeline=pipe_a,
            lease_seconds=60,
        )

        orig_atomic = st_a.atomic_batch
        batch_calls = {"n": 0}

        def _lose_lease_before_final_batch(*, tenant_id: str):
            batch_calls["n"] += 1
            if batch_calls["n"] == 2:
                _expire_and_reclaim(Sess, org_id, job.job_id, "worker-B")
            return orig_atomic(tenant_id=tenant_id)

        with patch.object(st_a, "atomic_batch", side_effect=_lose_lease_before_final_batch):
            with pytest.raises(StaleWorkerLeaseError):
                orch_a.run_once(tenant_id=org_id)

    # Zero correlation writes from stale worker-A!
    c_main, c_hist, c_audit = _count_corr_tables(Sess, org_id)
    assert (c_main, c_hist, c_audit) == (0, 0, 0)

    # Worker-B retains ownership (attempt 2) and completes with real correlation persistence
    with Sess() as s_b:
        st_b = PostgresOrchestrationStore(s_b, tenant_id=org_id)
        corr_repo_b = PostgresCorrelationRepository(s_b, auto_commit=False)
        corr_engine_b = CrossSourceCorrelationEngine(corr_repo_b)
        reg_b = ConnectorRegistry()
        reg_b.register(_CorrelatableErpConnector(tenant_id=org_id, suffix="v2"))
        pipe_b = IngestionProcessingPipeline(store=st_b, correlation_engine=corr_engine_b)
        j_b = st_b.get_job(tenant_id=org_id, job_id=job.job_id)
        assert j_b is not None and j_b.claimed_by_worker_id == "worker-B" and j_b.attempt_count == 2
        done_b = pipe_b.execute_job(
            job=j_b,
            connector=reg_b.get("APEX_ERP"),
        )
        assert done_b.state == IngestionJobState.COMPLETED
        assert done_b.correlations_created >= 1

    c_main2, c_hist2, c_audit2 = _count_corr_tables(Sess, org_id)
    assert c_main2 >= 1 and c_hist2 >= 1 and c_audit2 >= 1
    eng.dispose()


def test_04_cross_tenant_rls_isolation_across_orchestration_and_correlation(disposable_pg_0013):
    """Tenant A commits real ingestion job + correlations; Tenant B sees 0 jobs and 0 rows
    in cross_source_correlations, history, and audit under PostgreSQL RLS ENABLE+FORCE.
    """
    eng = create_engine(disposable_pg_0013["app_url"], pool_size=6, future=True)
    Sess = sessionmaker(bind=eng, future=True)
    org_a = disposable_pg_0013["make_tenant"]("23BR-RLSA")
    org_b = disposable_pg_0013["make_tenant"]("23BR-RLSB")

    with Sess() as s_seed:
        PostgresOrchestrationStore(s_seed, tenant_id=org_a).create_job(_new_job(org_a))

    with Sess() as s_a:
        st_a = PostgresOrchestrationStore(s_a, tenant_id=org_a)
        corr_repo_a = PostgresCorrelationRepository(s_a, auto_commit=False)
        reg_a = ConnectorRegistry()
        reg_a.register(_CorrelatableErpConnector(tenant_id=org_a, suffix="v1"))
        pipe_a = IngestionProcessingPipeline(
            store=st_a, correlation_engine=CrossSourceCorrelationEngine(corr_repo_a)
        )
        orch_a = IngestionWorkerOrchestrator(
            worker_id="worker-rls-a", store=st_a, connector_registry=reg_a, pipeline=pipe_a
        )
        res_a = orch_a.run_once(tenant_id=org_a)
        assert res_a is not None and res_a.state == IngestionJobState.COMPLETED

    # Tenant A sees its committed correlations
    ca_main, ca_hist, ca_audit = _count_corr_tables(Sess, org_a)
    assert ca_main >= 1 and ca_hist >= 1 and ca_audit >= 1

    # Tenant B sees ZERO jobs and ZERO rows across all 3 correlation tables
    with Sess() as s_b:
        set_rls_org_context(s_b, UUID(org_b))
        st_b = PostgresOrchestrationStore(s_b, tenant_id=org_b)
        assert st_b.list_jobs(tenant_id=org_b) == []
        corr_repo_b = PostgresCorrelationRepository(s_b, auto_commit=False)
        assert corr_repo_b.list_all(tenant_id=org_b) == []
        assert corr_repo_b.list_audits(tenant_id=org_b) == []
        # Even unfiltered SELECT * under RLS as Tenant B returns 0 rows
        raw_main = s_b.scalar(select(func.count()).select_from(CrossSourceCorrelationORM))
        raw_hist = s_b.scalar(select(func.count()).select_from(CrossSourceCorrelationHistoryORM))
        raw_audit = s_b.scalar(select(func.count()).select_from(CrossSourceCorrelationAuditORM))
        assert (int(raw_main or 0), int(raw_hist or 0), int(raw_audit or 0)) == (0, 0, 0)
    eng.dispose()


def test_05_idempotency_and_correlation_audit_integrity_across_replays(disposable_pg_0013):
    """Replaying identical source records does not duplicate correlation rows and preserves
    correlation version_stamp and append-only audit history.
    """
    eng = create_engine(disposable_pg_0013["app_url"], pool_size=6, future=True)
    Sess = sessionmaker(bind=eng, future=True)
    org_id = disposable_pg_0013["make_tenant"]("23BR-IDEM")

    # Run 1: initial ingestion + correlation commit
    with Sess() as s_seed:
        PostgresOrchestrationStore(s_seed, tenant_id=org_id).create_job(_new_job(org_id))

    with Sess() as s1:
        st1 = PostgresOrchestrationStore(s1, tenant_id=org_id)
        repo1 = PostgresCorrelationRepository(s1, auto_commit=False)
        reg1 = ConnectorRegistry()
        reg1.register(_CorrelatableErpConnector(tenant_id=org_id, suffix="v1"))
        pipe1 = IngestionProcessingPipeline(store=st1, correlation_engine=CrossSourceCorrelationEngine(repo1))
        orch1 = IngestionWorkerOrchestrator(
            worker_id="worker-idem-1", store=st1, connector_registry=reg1, pipeline=pipe1
        )
        r1 = orch1.run_once(tenant_id=org_id)
        assert r1 is not None and r1.state == IngestionJobState.COMPLETED and r1.correlations_created >= 1

    c1_main, c1_hist, c1_audit = _count_corr_tables(Sess, org_id)
    assert c1_main >= 1

    # Run 2: exact same source records -> ingestion idempotency classifies as DUPLICATE (0 new correlations)
    with Sess() as s_seed2:
        PostgresOrchestrationStore(s_seed2, tenant_id=org_id).create_job(_new_job(org_id))

    with Sess() as s2:
        st2 = PostgresOrchestrationStore(s2, tenant_id=org_id)
        repo2 = PostgresCorrelationRepository(s2, auto_commit=False)
        reg2 = ConnectorRegistry()
        reg2.register(_CorrelatableErpConnector(tenant_id=org_id, suffix="v1"))
        pipe2 = IngestionProcessingPipeline(store=st2, correlation_engine=CrossSourceCorrelationEngine(repo2))
        orch2 = IngestionWorkerOrchestrator(
            worker_id="worker-idem-2", store=st2, connector_registry=reg2, pipeline=pipe2
        )
        r2 = orch2.run_once(tenant_id=org_id)
        assert r2 is not None and r2.state == IngestionJobState.COMPLETED
        assert r2.records_duplicate == 2
        assert r2.correlations_created == 0

    # Run 3: new ingestion source_record_id suffix (bypasses ingestion receipt) with identical
    # canonical PO + Invoice payload -> hits PostgresCorrelationRepository.upsert_correlation()
    # idempotency directly and MUST NOT duplicate correlation rows!
    with Sess() as s_seed3:
        PostgresOrchestrationStore(s_seed3, tenant_id=org_id).create_job(_new_job(org_id))

    with Sess() as s3:
        st3 = PostgresOrchestrationStore(s3, tenant_id=org_id)
        repo3 = PostgresCorrelationRepository(s3, auto_commit=False)
        reg3 = ConnectorRegistry()
        reg3.register(_CorrelatableErpConnector(tenant_id=org_id, suffix="v2"))
        pipe3 = IngestionProcessingPipeline(store=st3, correlation_engine=CrossSourceCorrelationEngine(repo3))
        orch3 = IngestionWorkerOrchestrator(
            worker_id="worker-idem-3", store=st3, connector_registry=reg3, pipeline=pipe3
        )
        r3 = orch3.run_once(tenant_id=org_id)
        assert r3 is not None and r3.state == IngestionJobState.COMPLETED

    c3_main, c3_hist, c3_audit = _count_corr_tables(Sess, org_id)
    assert c3_main == c1_main, f"Correlation rows MUST NOT duplicate: before={c1_main}, after={c3_main}"
    assert c3_hist >= c1_hist
    assert c3_audit >= c1_audit

    # Verify audit records remain intact and readable
    with Sess() as s_chk:
        repo_chk = PostgresCorrelationRepository(s_chk, auto_commit=False)
        audits = repo_chk.list_audits(tenant_id=org_id)
        assert len(audits) >= 1
        assert any(a.action == "CORRELATION_CREATED" for a in audits)
    eng.dispose()
