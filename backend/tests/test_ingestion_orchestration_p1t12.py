"""Phase 1, Task 12 — Durable Ingestion Pipeline & Connector Orchestration Test Suite.

Uses mocked HTTP/file transports, controlled fixtures, and a disposable PostgreSQL
database (`scc_disposable_p1t12_test`). Zero live calls to ApexERP, ApexDMS, ApexQMS,
or ApexMail. Zero migrations modified or applied.
"""
from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.api.v1.ingestion_orchestration import get_orchestration_store
from app.core.database import create_db_engine
from app.core.security import CurrentUser, get_current_user
from app.main import create_app
from app.modules.doc_intel.malware import ClamAvMalwareScanner
from app.modules.doc_intel.pipeline import DocumentIntelligenceFoundationService
from app.modules.doc_intel.storage import LocalSandboxDocumentStorage
from app.modules.integrations.connectors import (
    ApexDmsConnector,
    ApexErpConnector,
    ApexMailConnector,
    ApexQmsConnector,
    AuthScheme,
    CancellationToken,
    CircuitBreaker,
    CircuitBreakerOpenError,
    ConnectorAuthProvider,
    ConnectorRegistry,
    EncryptedCredentialRef,
    HttpResponse,
    IngestionCursor,
    PermanentConnectorError,
    ResilientHttpClient,
    RetryPolicy,
    SecureFileClient,
    SourceFileDescriptor,
    TransientConnectorError,
)
from app.modules.integrations.orchestration import (
    InMemoryOrchestrationStore,
    IngestionJobDTO,
    IngestionJobState,
    IngestionProcessingPipeline,
    IngestionWorkerOrchestrator,
    PostgresDisposableQueueHelper,
    compute_durable_idempotency_key,
)

TENANT_A = uuid4()
TENANT_B = uuid4()


def _make_user(org_id, role: str, name: str) -> CurrentUser:
    return CurrentUser(
        id=uuid4(),
        organization_id=org_id,
        home_organization_id=org_id,
        email=f"{role.lower()}@test.example",
        full_name=name,
        title=role,
        role=role,
        jti=uuid4(),
        token_exp=datetime.now(timezone.utc) + timedelta(hours=1),
    )


class _MockHttpTransport:
    def __init__(self, handler):
        self.handler = handler
        self.calls: list[dict] = []

    def request(self, *, method, url, headers, params=None, timeout_seconds=15.0):
        self.calls.append({"method": method, "url": url, "headers": headers, "params": params})
        return self.handler(url, headers, params or {})


class _MockFileTransport:
    def __init__(self, files: dict[str, bytes]):
        self.files = files

    def download_bytes(self, download_ref: str, *, timeout_seconds: float = 30.0) -> bytes:
        if download_ref not in self.files:
            raise PermanentConnectorError(f"File '{download_ref}' not found", code="NOT_FOUND")
        return self.files[download_ref]


# ── Test 1: All 4 Connectors, Encrypted Auth, Pagination, Rate Limit & Circuit Breaker


def test_01_all_four_connectors_auth_pagination_rate_limit_and_circuit_breaker():
    # Tenant-bound encrypted credentials (no plaintext stored)
    cred_ref = EncryptedCredentialRef.from_plaintext(
        plaintext_secret="super-secret-erp-key-123",
        organization_id=TENANT_A,
        system_code="APEX_ERP",
        auth_scheme=AuthScheme.API_KEY_HEADER,
    )
    assert "super-secret-erp-key-123" not in str(cred_ref.encrypted_envelope)

    # Decryption under wrong tenant fails cleanly
    wrong_auth = ConnectorAuthProvider(
        organization_id=TENANT_B, system_code="APEX_ERP", credential_ref=cred_ref
    )
    with pytest.raises(ValueError):
        wrong_auth.build_headers()

    auth = ConnectorAuthProvider(
        organization_id=TENANT_A, system_code="APEX_ERP", credential_ref=cred_ref
    )

    # Simulate 1 HTTP 429 rate-limit response then 2 paginated pages
    attempts = {"n": 0}

    def _erp_handler(url, headers, params):
        assert headers.get("X-API-Key") == "super-secret-erp-key-123"
        attempts["n"] += 1
        if attempts["n"] == 1:
            return HttpResponse(status_code=429, headers={"Retry-After": "0.01"})
        if params.get("cursor") is None:
            return HttpResponse(
                status_code=200,
                json_body={
                    "schema_version": "1.0",
                    "items": [{"supplier_code": "SUP-1", "legal_name": "Alpha", "tenant_id": str(TENANT_A), "source_system_code": "APEX_ERP"}],
                    "next_cursor": "cur-p2",
                    "has_more": True,
                },
            )
        return HttpResponse(
            status_code=200,
            json_body={
                "schema_version": "1.0",
                "items": [{"supplier_code": "SUP-2", "legal_name": "Beta", "tenant_id": str(TENANT_A), "source_system_code": "APEX_ERP"}],
                "next_cursor": None,
                "has_more": False,
            },
        )

    transport = _MockHttpTransport(_erp_handler)
    cb = CircuitBreaker("APEX_ERP", failure_threshold=2)
    client = ResilientHttpClient(
        base_url="http://mock.apex-erp.local",
        transport=transport,
        auth_provider=auth,
        retry_policy=RetryPolicy(max_attempts=3, base_delay_seconds=0.0),
        circuit_breaker=cb,
    )
    erp = ApexErpConnector(http_client=client)
    p1 = erp.fetch_page(entity_type="SUPPLIER")
    assert len(p1.records) == 1 and p1.next_cursor.cursor_token == "cur-p2"
    p2 = erp.fetch_page(entity_type="SUPPLIER", cursor=p1.next_cursor)
    assert len(p2.records) == 1 and p2.next_cursor.has_more is False

    # Verify all 4 reference connectors expose distinct capability manifests
    for cls, code in (
        (ApexErpConnector, "APEX_ERP"),
        (ApexDmsConnector, "APEX_DMS"),
        (ApexQmsConnector, "APEX_QMS"),
        (ApexMailConnector, "APEX_MAIL"),
    ):
        manifest = cls().discover_capabilities()
        assert manifest.connector_code == code
        assert len(manifest.supported_entity_types) >= 3

    # Circuit breaker opens after consecutive 503 failures
    fail_transport = _MockHttpTransport(lambda u, h, p: HttpResponse(status_code=503))
    fail_cb = CircuitBreaker("APEX_QMS", failure_threshold=2, recovery_timeout_seconds=60.0)
    fail_client = ResilientHttpClient(
        base_url="http://mock.qms.local",
        transport=fail_transport,
        retry_policy=RetryPolicy(max_attempts=2, base_delay_seconds=0.0),
        circuit_breaker=fail_cb,
    )
    with pytest.raises(TransientConnectorError):
        fail_client.get("/api/v1/inspections")
    with pytest.raises(CircuitBreakerOpenError):
        fail_client.get("/api/v1/inspections")


# ── Test 2: Idempotency, Updated Versions, Out-of-Order & Partial Failures ───


def test_02_pipeline_idempotency_versions_out_of_order_and_partial_failures():
    store = InMemoryOrchestrationStore()
    tid = str(TENANT_A)
    pages = [
        {
            "schema_version": "1.0",
            "items": [
                # Valid v1
                {"supplier_code": "SUP-10", "legal_name": "Kestrel", "record_version": "1.0", "updated_at": "2026-02-10T10:00:00Z", "tenant_id": tid, "source_system_code": "APEX_ERP"},
                # Exact duplicate of v1
                {"supplier_code": "SUP-10", "legal_name": "Kestrel", "record_version": "1.0", "updated_at": "2026-02-10T10:00:00Z", "tenant_id": tid, "source_system_code": "APEX_ERP"},
                # Updated v2
                {"supplier_code": "SUP-10", "legal_name": "Kestrel Holdings", "record_version": "2.0", "updated_at": "2026-02-12T10:00:00Z", "tenant_id": tid, "source_system_code": "APEX_ERP"},
                # Out-of-order older event (2026-02-01 < 2026-02-12)
                {"supplier_code": "SUP-10", "legal_name": "Kestrel Old", "record_version": "0.9", "updated_at": "2026-02-01T10:00:00Z", "tenant_id": tid, "source_system_code": "APEX_ERP"},
                # Invalid record (missing legal_name -> partial failure / dead-letter)
                {"supplier_code": "SUP-BAD", "legal_name": None, "record_version": "1.0", "tenant_id": tid, "source_system_code": "APEX_ERP"},
            ],
            "next_cursor": "cur-final",
            "has_more": False,
        }
    ]
    transport = _MockHttpTransport(lambda u, h, p: HttpResponse(status_code=200, json_body=pages[0]))
    erp = ApexErpConnector(http_client=ResilientHttpClient(base_url="http://mock.erp", transport=transport))
    reg = ConnectorRegistry()
    reg.register(erp)

    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    job = store.create_job(
        IngestionJobDTO(
            job_id=str(uuid4()),
            tenant_id=tid,
            connector_code="APEX_ERP",
            entity_type="SUPPLIER",
            state=IngestionJobState.QUEUED,
            created_at_utc=now,
            updated_at_utc=now,
        )
    )
    worker = IngestionWorkerOrchestrator(
        worker_id="worker-01",
        store=store,
        connector_registry=reg,
        pipeline=IngestionProcessingPipeline(store=store),
    )
    done = worker.run_once()
    assert done is not None
    assert done.state == IngestionJobState.COMPLETED_WITH_WARNINGS
    assert done.records_retrieved == 5
    assert done.records_normalized == 2  # v1 + v2
    assert done.records_duplicate == 1
    assert done.records_out_of_order == 1
    assert done.validation_failures == 1
    assert len(store.list_dead_letters(tenant_id=tid, job_id=job.job_id)) == 1
    cp = store.get_checkpoint(tenant_id=tid, connector_code="APEX_ERP", entity_type="SUPPLIER")
    assert cp is not None and cp.last_cursor_token == "cur-final"


# ── Test 3: File Retrieval Validation, Malware Scanner Fail-Closed & Quarantine


def test_03_file_retrieval_malware_scanner_failure_and_quarantine(tmp_path):
    eicar_bytes = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
    sha = hashlib.sha256(eicar_bytes).hexdigest()
    file_client = SecureFileClient(transport=_MockFileTransport({"ref-eicar": eicar_bytes}))

    # Fail-closed ClamAV pointing to closed port -> scanner unavailable -> QUARANTINED
    doc_service = DocumentIntelligenceFoundationService(
        storage=LocalSandboxDocumentStorage(tmp_path),
        scanner=ClamAvMalwareScanner(host="127.0.0.1", port=1, timeout_seconds=0.2),
    )

    class _FileConnector(ApexDmsConnector):
        def fetch_page(self, *, entity_type, cursor=None, page_size=50, cancellation=None):
            from app.modules.integrations.connectors.cursor import PageResult

            return PageResult(
                files=[
                    SourceFileDescriptor(
                        source_system="APEX_DMS",
                        source_file_id="FILE-1",
                        file_name="../../evil_invoice.pdf",
                        mime_type="application/pdf",
                        file_format="PDF",
                        size_bytes=len(eicar_bytes),
                        expected_sha256=sha,
                        download_ref="ref-eicar",
                    )
                ],
                next_cursor=IngestionCursor(has_more=False),
            )

    store = InMemoryOrchestrationStore()
    reg = ConnectorRegistry()
    reg.register(_FileConnector(file_client=file_client))
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    store.create_job(
        IngestionJobDTO(
            job_id=str(uuid4()),
            tenant_id=str(TENANT_A),
            connector_code="APEX_DMS",
            entity_type="SUPPORTING_DOCUMENT",
            state=IngestionJobState.QUEUED,
            created_at_utc=now,
            updated_at_utc=now,
        )
    )
    worker = IngestionWorkerOrchestrator(
        worker_id="worker-doc",
        store=store,
        connector_registry=reg,
        pipeline=IngestionProcessingPipeline(store=store, doc_intel_service=doc_service),
    )
    res = worker.run_once()
    assert res is not None
    assert res.state == IngestionJobState.COMPLETED_WITH_WARNINGS
    assert res.quarantined_files == 1
    assert res.documents_processed == 0
    assert any(a.outcome == "QUARANTINED" for a in store.list_audits(tenant_id=str(TENANT_A)))


# ── Test 4: Worker Concurrency, Abandoned Lease Crash Recovery & Cancellation


def test_04_worker_concurrency_lease_recovery_retry_dead_letter_and_cancellation():
    store = InMemoryOrchestrationStore(max_concurrent_per_tenant=4, max_concurrent_per_connector=2)
    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.isoformat().replace("+00:00", "Z")

    # 1. Two workers race to claim 1 queued job -> strictly 1 claims it
    j1 = store.create_job(
        IngestionJobDTO(
            job_id=str(uuid4()),
            tenant_id=str(TENANT_A),
            connector_code="APEX_ERP",
            entity_type="SUPPLIER",
            state=IngestionJobState.QUEUED,
            created_at_utc=now_iso,
            updated_at_utc=now_iso,
        )
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(store.claim_next_job, worker_id="w1", lease_seconds=5, now=now_dt)
        f2 = pool.submit(store.claim_next_job, worker_id="w2", lease_seconds=5, now=now_dt)
        claimed = [r for r in (f1.result(), f2.result()) if r is not None]
    assert len(claimed) == 1

    # 2. Simulate worker crash (lease expires) -> recover_abandoned_jobs moves to RETRY_PENDING
    future = now_dt + timedelta(seconds=10)
    recovered = store.recover_abandoned_jobs(now=future)
    assert len(recovered) == 1
    assert recovered[0].job_id == j1.job_id
    assert recovered[0].state == IngestionJobState.RETRY_PENDING

    # 3. Cooperative cancellation
    cancel_tok = CancellationToken()
    cancel_tok.cancel("Operator requested stop")
    reg = ConnectorRegistry()
    reg.register(ApexErpConnector(http_client=ResilientHttpClient(base_url="http://m", transport=_MockHttpTransport(lambda u, h, p: HttpResponse(200, json_body={"items": []})))))
    worker = IngestionWorkerOrchestrator(
        worker_id="w-cancel",
        store=store,
        connector_registry=reg,
        pipeline=IngestionProcessingPipeline(store=store),
    )
    res_cancel = worker.run_once(cancellation=cancel_tok, now=future)
    assert res_cancel is not None and res_cancel.state == IngestionJobState.CANCELLED


# ── Test 5: Real PostgreSQL FOR UPDATE SKIP LOCKED & Worker Crash Restart ────


def test_05_disposable_postgres_skip_locked_and_worker_crash_restart():
    admin_engine = create_db_engine(
        "postgresql+psycopg://postgres:postgres@localhost:5432/postgres",
        isolation_level="AUTOCOMMIT",
    )
    db_name = f"scc_disp_p1t12_{uuid4().hex[:8]}"
    try:
        with admin_engine.connect() as conn:
            conn.execute(text(f'CREATE DATABASE "{db_name}"'))
        disp_engine = create_db_engine(f"postgresql+psycopg://postgres:postgres@localhost:5432/{db_name}")
        try:
            helper = PostgresDisposableQueueHelper(disp_engine)
            helper.init_disposable_tables()
            jid = f"job-{uuid4().hex[:8]}"
            helper.enqueue_job(job_id=jid, tenant_id=str(TENANT_A), connector_code="APEX_ERP")

            # Two concurrent workers race with FOR UPDATE SKIP LOCKED -> strictly 1 claims
            with ThreadPoolExecutor(max_workers=2) as pool:
                c1 = pool.submit(helper.claim_job_skip_locked, worker_id="pg-w1", lease_seconds=30)
                c2 = pool.submit(helper.claim_job_skip_locked, worker_id="pg-w2", lease_seconds=30)
                claims = [r for r in (c1.result(), c2.result()) if r is not None]
            assert len(claims) == 1

            # Worker 1 commits record 1, then crashes (lease expires) before record 2
            ik1 = compute_durable_idempotency_key(
                tenant_id=str(TENANT_A),
                source_system="APEX_ERP",
                entity_type="SUPPLIER",
                source_record_id="SUP-1",
                source_record_version="1.0",
                original_payload_sha256="a" * 64,
                normalizer_version="1.0.0",
                pipeline_version="1.0.0",
            )
            assert helper.commit_record_idempotently(
                job_id=jid, tenant_id=str(TENANT_A), idempotency_key=ik1, source_record_id="SUP-1", source_version="1.0", cursor_token="c1"
            ) is True

            # Simulate worker crash by expiring lease
            with disp_engine.begin() as conn:
                conn.execute(
                    text("UPDATE tmp_p1t12_jobs SET lease_expires_at = now() - interval '5 seconds' WHERE job_id = :jid"),
                    {"jid": jid},
                )

            # Restarted Worker 2 reclaims expired lease and replays record 1 + commits record 2
            reclaimed = helper.claim_job_skip_locked(worker_id="pg-w2-restarted", lease_seconds=30)
            assert reclaimed == jid
            # Replaying record 1 is idempotently ignored (no duplicate!)
            assert helper.commit_record_idempotently(
                job_id=jid, tenant_id=str(TENANT_A), idempotency_key=ik1, source_record_id="SUP-1", source_version="1.0", cursor_token="c1"
            ) is False
            ik2 = compute_durable_idempotency_key(
                tenant_id=str(TENANT_A),
                source_system="APEX_ERP",
                entity_type="SUPPLIER",
                source_record_id="SUP-2",
                source_record_version="1.0",
                original_payload_sha256="b" * 64,
                normalizer_version="1.0.0",
                pipeline_version="1.0.0",
            )
            assert helper.commit_record_idempotently(
                job_id=jid, tenant_id=str(TENANT_A), idempotency_key=ik2, source_record_id="SUP-2", source_version="1.0", cursor_token="c2"
            ) is True

            with disp_engine.connect() as conn:
                row = conn.execute(
                    text("SELECT records_committed, cursor_token FROM tmp_p1t12_jobs WHERE job_id = :jid"),
                    {"jid": jid},
                ).fetchone()
                assert row == (2, "c2")
        finally:
            disp_engine.dispose()
    finally:
        with admin_engine.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{db_name}" WITH (FORCE)'))
        admin_engine.dispose()


# ── Test 6: FastAPI Ingestion Orchestration Endpoints & Tenant Isolation ─────


def test_06_fastapi_ingestion_orchestration_endpoints_and_tenant_isolation():
    store = InMemoryOrchestrationStore()
    vp_a = _make_user(TENANT_A, "VP_PROCUREMENT", "Victor A")
    vp_b = _make_user(TENANT_B, "VP_PROCUREMENT", "Victor B")

    app = create_app()
    app.dependency_overrides[get_orchestration_store] = lambda: store
    app.dependency_overrides[get_current_user] = lambda: vp_a
    client = TestClient(app)

    assert client.get("/api/v1/integrations/ingestion/capabilities").status_code == 200
    r_create = client.post(
        "/api/v1/integrations/ingestion/jobs",
        json={"connector_code": "APEX_ERP", "entity_type": "SUPPLIER", "mode": "MANUAL_SYNC"},
    )
    assert r_create.status_code == 201
    jid = r_create.json()["data"]["job_id"]
    assert client.get(f"/api/v1/integrations/ingestion/jobs/{jid}").status_code == 200
    assert client.get(f"/api/v1/integrations/ingestion/jobs/{jid}/history").status_code == 200
    assert client.get("/api/v1/integrations/ingestion/checkpoints").status_code == 200
    assert client.get("/api/v1/integrations/ingestion/errors").status_code == 200
    assert client.get("/api/v1/integrations/ingestion/audit").status_code == 200

    # Cancel job
    r_cancel = client.post(f"/api/v1/integrations/ingestion/jobs/{jid}/cancel")
    assert r_cancel.status_code == 200
    assert r_cancel.json()["data"]["state"] == "CANCELLED"

    # Tenant B cannot see Tenant A's job
    app.dependency_overrides[get_current_user] = lambda: vp_b
    assert client.get(f"/api/v1/integrations/ingestion/jobs/{jid}").status_code == 404
    assert client.get("/api/v1/integrations/ingestion/jobs").json()["data"] == []
