# Phase 1, Task 12 — Durable Ingestion Architecture & Schema Audit

**Product:** SCC — Supplier Contract Control  
**Positioning:** Agentic Platform for Supplier Contract Compliance & Assurance  
**Status:** Audit completed prior to implementation. **Zero migrations applied; migrations `0001`–`0009` preserved untouched.**

---

## 1. Existing Reusable Components

| Component | Location | Reuse in Task 12 |
|---|---|---|
| Tenant-bound Credential Encryption | `backend/app/modules/integrations/connection_crypto.py` | Reused directly by connector `AuthenticationProvider` (`decrypt_secret` / `encrypt_secret`, `HMAC-SHA256-CTR-ETM-V1`). |
| Connection Management & SSRF Guards | `backend/app/modules/integrations/connection_service.py` | Preserved for Integration Hub connection lifecycle; connectors read only decrypted credentials in memory. |
| Canonical Intake & Event Tables | `backend/app/models/canonical.py` (`SourceSystem`, `IngestionBatch`, `SourceSyncCheckpoint`, `IngestionEvent`, `QuarantinedRecord`) | Preserved intact; Task 12 durable repository models map cleanly onto these concepts and identify exact additive gaps. |
| Durable Worker (`FOR UPDATE SKIP LOCKED`) | `backend/app/modules/integrations/worker.py` | Existing event worker preserved; Task 12 adds a provider-independent job-level orchestrator using the same PostgreSQL `FOR UPDATE SKIP LOCKED` + lease-expiry pattern (zero Redis/Kafka/Temporal). |
| Document Intelligence Foundation | `backend/app/modules/doc_intel/pipeline.py` | Reused directly for unstructured file retrieval (MIME validation, fail-closed ClamAV malware scanning, encrypted S3/MinIO storage, parsing, OCR). |
| Structured Normalization Engine | `backend/app/modules/normalization/` | Reused directly for all 23 canonical entity families across ApexERP, ApexDMS, ApexQMS, and ApexMail. |
| Cross-Source Correlation Engine | `backend/app/modules/correlation/` | Eligible normalized records are handed off read-only without auto-promoting `AI_PROPOSED` links or creating assurance cases. |

---

## 2. Schema Gaps & Proposed Migration `0012_durable_ingestion_orchestration` (Awaiting Approval)

Existing migrations `0001`–`0009` do not yet include:
1. **12-State Ingestion Job Table (`ingestion_jobs`):** `ingestion_batches.status` is constrained to 6 states and lacks worker lease ownership (`claimed_by_worker_id`, `lease_expires_at`, `heartbeat_at`, `retry_count`, `max_retries`, `next_retry_at`, `cancellation_requested_at`, `documents_processed`, `quarantined_files`).
2. **Per-Attempt Execution History (`ingestion_job_attempts`):** Append-only record of each worker execution attempt (`attempt_number`, `worker_id`, `started_at`, `finished_at`, `outcome`, `error_code`, `error_detail`, `cursor_before`, `cursor_after`).
3. **Durable Idempotency Receipts (`ingestion_idempotency_receipts`):** Tenant-scoped unique constraint `(organization_id, source_system_code, entity_type, source_record_id, source_record_version, payload_sha256, normalizer_version, pipeline_version)` replacing `InMemoryIdempotencyLedger` in production.
4. **Dead-Letter & Retrieval Audit Tables (`ingestion_dead_letters`, `source_retrieval_audit`):** Append-only forensic audit of connector retrievals and exhausted-retry dead letters.

**Migration Gate:** Per Section 12, Migration `0012_durable_ingestion_orchestration` (with composite FKs, PostgreSQL RLS `ENABLE` + `FORCE`, `FOR UPDATE SKIP LOCKED` indexes, immutability triggers, and rollback) is proposed for separate approval and **NOT created or applied in Task 12**.

---

## 3. Target Data Flow

1. **Connector Retrieval** (`BaseSourceConnector` via `ResilientHttpClient` / `SecureFileClient` with cursor, pagination, rate-limit, retry+jitter, timeout, and circuit breaker).
2. **Validation & Hashing** (tenant/source identity, auth, schema version, original payload preservation, SHA-256 checksum).
3. **Branch by Content Class:**
   - **Structured records** → Task 9 `NormalizationRegistry` → Durable Idempotency Receipt → Task 10 `CrossSourceCorrelationEngine` handoff (never sent to LLM).
   - **Unstructured files** → Task 6 `DocumentIntelligenceFoundationService` (MIME + fail-closed ClamAV + encrypted storage + parsing/OCR; quarantined files strictly blocked; human extraction review preserved).
4. **Atomic Checkpoint & Job Completion** (checkpoints advance only after committed processing; worker crash/restart recovers cleanly via lease expiry).
