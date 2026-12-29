# Phase 1, Task 12 — Durable Data Ingestion Pipeline & Connector Orchestration Report

**Product:** SCC — Supplier Contract Control  
**Positioning:** Agentic Platform for Supplier Contract Compliance & Assurance  
**Status:** Infrastructure implemented and verified with mocked connector transports, controlled fixtures, and a disposable PostgreSQL database. **Zero live source ingestion occurred and zero database migrations were applied.** Note: Passing mocked connector tests validates the orchestration infrastructure, not production live-connector readiness.

---

## 1. Architecture Audit

Completed in [phase_1_task_12_ingestion_architecture_audit.md](file:///c:/Users/Uday/Desktop/POC_December/docs/architecture/phase_1_task_12_ingestion_architecture_audit.md). Reused existing `connection_crypto.py` (`HMAC-SHA256-CTR-ETM-V1`), `doc_intel/pipeline.py`, `normalization/`, `correlation/`, and PostgreSQL `FOR UPDATE SKIP LOCKED` worker patterns without duplicating functionality or introducing Redis/Kafka/Temporal.

---

## 2. Provider-Independent Connector Framework

Implemented under `backend/app/modules/integrations/connectors/`:
- [capabilities.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/connectors/capabilities.py) — `ConnectorKind`, `AuthScheme`, `ConnectorCapability`, `ConnectorCapabilityManifest`.
- [authentication.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/connectors/authentication.py) — `EncryptedCredentialRef` & `ConnectorAuthProvider` reusing tenant-bound `encrypt_secret`/`decrypt_secret` (no plaintext credentials stored or logged).
- [cursor.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/connectors/cursor.py) — `IngestionCursor`, `PageResult`, `SourceRecordEnvelope`, `SourceFileDescriptor`.
- [retry.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/connectors/retry.py) — `RetryPolicy` (exponential backoff + deterministic jitter + `Retry-After`), `CircuitBreaker` (`CLOSED`/`OPEN`/`HALF_OPEN`), `CancellationToken`, and structured `ConnectorError` hierarchy.
- [http_client.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/connectors/http_client.py) & [file_client.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/connectors/file_client.py) — injectable mockable `HttpTransport` & `FileTransport`, SHA-256 checksum verification, max file size enforcement, and path-traversal-safe `sanitize_filename()`.
- [base.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/connectors/base.py), [registry.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/connectors/registry.py), and 4 reference adapters: [erp.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/connectors/erp.py), [dms.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/connectors/dms.py), [qms.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/connectors/qms.py), [mail.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/connectors/mail.py).

---

## 3. Durable Ingestion Job Lifecycle & 10-Step Pipeline

Implemented under `backend/app/modules/integrations/orchestration/`:
- **12-State Job FSM ([job_fsm.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/orchestration/job_fsm.py)):** `CREATED`, `QUEUED`, `RUNNING`, `RETRIEVING`, `VALIDATING`, `NORMALIZING`, `PERSISTING`, `COMPLETED`, `COMPLETED_WITH_WARNINGS`, `FAILED`, `RETRY_PENDING`, `CANCELLED`.
- **10-Step Pipeline ([pipeline.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/orchestration/pipeline.py)):**
  - Structured records → Task 9 `NormalizationRegistry` → version-aware idempotency + out-of-order protection → Task 10 `CrossSourceCorrelationEngine` handoff (never sent to LLM; never creates assurance cases).
  - Unstructured files → `SecureFileClient` → Task 6 `DocumentIntelligenceFoundationService` (MIME validation, fail-closed ClamAV, encrypted storage, parsing/OCR; quarantined files strictly blocked).
  - Checkpoints advance only after committed page processing.

---

## 4. Worker Orchestration, Idempotency & Crash Recovery

- **Worker Orchestrator ([worker.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/orchestration/worker.py), [store.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/orchestration/store.py)):**
  - Multi-worker claiming with lease expiration, worker heartbeat, abandoned-lease recovery (`recover_abandoned_jobs`), per-tenant and per-connector concurrency quotas, retry scheduling, dead-letter queue, and cooperative cancellation.
  - Durable idempotency key: `SHA-256(tenant_id | source_system | entity_type | source_record_id | source_record_version | payload_sha256 | normalizer_version | pipeline_version)` distinguishing `NEW`, `DUPLICATE`, `VERSION_UPDATED`, and `OUT_OF_ORDER`.
- **Disposable PostgreSQL Crash-Recovery Verification (`test_05`):**
  - Verified two concurrent workers racing on a real PostgreSQL table using `SELECT ... FOR UPDATE SKIP LOCKED` → strictly 1 worker claims the job.
  - Worker 1 commits record 1 (`ON CONFLICT (idempotency_key) DO NOTHING` + atomic cursor/counter update), then crashes (lease expires).
  - Restarted Worker 2 reclaims the expired lease, replays record 1 (idempotently ignored with zero duplication), commits record 2, and finishes with `records_committed = 2, cursor_token = 'c2'`.

---

## 5. APIs & Integration Hub UI

- **FastAPI Router ([ingestion_orchestration.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/api/v1/ingestion_orchestration.py)):** 10 tenant-protected endpoints under `/api/v1/integrations/ingestion`:
  - `GET /capabilities`, `POST /jobs`, `GET /jobs`, `GET /jobs/{job_id}`, `GET /jobs/{job_id}/history`, `POST /jobs/{job_id}/cancel`, `POST /jobs/{job_id}/retry`, `GET /checkpoints`, `GET /errors`, `GET /audit`.
  - Enforces RBAC (`integrations:sync`), tenant isolation (`404` cross-tenant), audit logging, and zero credential/storage-path exposure.
- **Frontend Integration Hub:** Added [ingestionOrchestrationApi.ts](file:///c:/Users/Uday/Desktop/POC_December/src/services/ingestionOrchestrationApi.ts) and [IngestionOrchestrationPanel.tsx](file:///c:/Users/Uday/Desktop/POC_December/src/features/integrations/components/IngestionOrchestrationPanel.tsx) inside [IntegrationCatalogTab.tsx](file:///c:/Users/Uday/Desktop/POC_December/src/features/integrations/components/IntegrationCatalogTab.tsx) showing real persisted capabilities, checkpoints, job history, record/document/failure/quarantine counters, and Queue/Retry/Cancel controls (zero fabricated metrics).

---

## 6. Proposed Migration `0012_durable_ingestion_orchestration` (Awaiting Separate Approval)

As documented in the audit report, persisting the 12-state job table (`ingestion_jobs`), per-attempt history (`ingestion_job_attempts`), durable idempotency receipts (`ingestion_idempotency_receipts`), dead-letter records (`ingestion_dead_letters`), and retrieval audit (`source_retrieval_audit`) with composite FKs, PostgreSQL RLS, `FOR UPDATE SKIP LOCKED` indexes, and rollback requires explicit approval before creation or application. **No migration was created or applied in Task 12.**

---

## 7. Verification & Regression Results

- **Backend Pytest** (`cd backend; .\.venv\Scripts\pytest.exe tests/test_ingestion_orchestration_p1t12.py tests/test_supplier_assurance_eval_p1t11.py tests/test_evidence_correlation_p1t10.py tests/test_structured_normalization_p1t9.py tests/test_extraction_review_pg_p1t8b.py tests/test_extraction_review_p1t8.py tests/test_semantic_extraction_p1t7.py tests/test_doc_intel_foundation_p1t6.py tests/test_connection_management_p1t3.py -v --tb=short`):
  - **45 passed, 0 failed, 0 skipped** (`43.94s`)
  - Covers [test_ingestion_orchestration_p1t12.py](file:///c:/Users/Uday/Desktop/POC_December/backend/tests/test_ingestion_orchestration_p1t12.py) (6/6: all 4 connectors/encrypted auth/pagination/429 retry/circuit breaker, idempotency/versions/out-of-order/partial failures, file retrieval + fail-closed ClamAV quarantine, multi-worker concurrency/lease recovery/cancellation, disposable PostgreSQL `FOR UPDATE SKIP LOCKED` + worker crash-restart recovery, and FastAPI endpoints + tenant isolation) plus Tasks 11, 10, 9, 8B, 8, 7, 6, and 3 regressions (39/39).
- **Frontend Vitest & Build:** **11 test files, 55 passed, 0 failed** (`2.08s`); `tsc -b && vite build` passed with **0 errors** (`8.40s`).

---

## 8. Strict Boundary Confirmation

- **Zero live source ingestion:** Zero calls to ApexERP, ApexDMS, ApexQMS, or ApexMail; zero live document downloads; zero scheduled sync; zero processing of the 129-artifact dataset.
- **Zero database migrations:** Migrations `0001`–`0009` and the development database remain completely untouched.
- **Zero operational/AI actions:** Zero external LLM calls, zero assurance evaluations or supplier cases created, zero Git commit or push performed.
