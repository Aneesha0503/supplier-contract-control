# SCC Task 23B — Correlation Handoff & Dependency-Injection Verification

**Project:** SCC — Global Automotive Supplier Assurance Platform (*Supplier Contract Control*)  
**Starting Commit:** `0ac48c3b375bb0bf41ad157d6a6254ac34d450d9` (Task 23A)  
**Database Baseline:** `supplier_contract_control` @ `0012_ingestion_orchestration` (**ZERO migrations or schema changes**)  
**Date:** 2026-12-30

---

## 1. Dependency-Injection & Runtime Reachability Findings (WP-23B-01)

Direct source inspection across `backend/app/` established:

1. **Default Runtime Configuration:** `IngestionProcessingPipeline.__init__()` (`backend/app/modules/integrations/orchestration/pipeline.py:59–61`) defaults to `CrossSourceCorrelationEngine(InMemoryCorrelationRepository())` when `correlation_engine` is omitted. No FastAPI startup event or background worker daemon currently constructs `IngestionWorkerOrchestrator` with `PostgresCorrelationRepository`.
2. **Injectable Persistent Configuration (Reachable):** `IngestionProcessingPipeline.__init__(..., correlation_engine: Optional[CrossSourceCorrelationEngine] = None)` explicitly accepts any `CrossSourceCorrelationEngine`, including one backed by `PostgresCorrelationRepository(db, auto_commit=False)` (Migration `0013` code) or any custom persistent `CorrelationRepository`.
3. **TOCTOU Gap Identified & Remediated (`F-23B-01`):**
   - Prior to Task 23B, `pipeline.py` invoked `self.correlation_engine.correlate(...)` **outside** any fenced lock/transaction and **before** the final fenced `transition_job(COMPLETED)`. A stale worker losing its lease before handoff would have invoked `correlate()` on any injected persistent repository before failing on the final transition.
   - **Zero-Migration Remediation Implemented:**
     - Added public `assert_active_lease(tenant_id, job_id, expected_worker_id, expected_attempt_count)` to `PostgresOrchestrationStore` (acquiring `SELECT ... FOR UPDATE` on `ingestion_jobs` and validating active ownership + DB `clock_timestamp()` lease expiry) and `InMemoryOrchestrationStore`.
     - Wrapped correlation handoff + final `transition_job(COMPLETED / COMPLETED_WITH_WARNINGS)` in a single `with final_batch_ctx:` (`atomic_batch`) whose first statement is `self.store.assert_active_lease(...)`.
4. **Resulting Concurrency & Atomicity Guarantees:**
   - A worker that lost its lease before correlation handoff raises `StaleWorkerLeaseError` **before** `self.correlation_engine.correlate(...)` is ever invoked (`0` calls).
   - While `final_batch_ctx` executes `correlate()` and `transition_job(COMPLETED)`, the held PostgreSQL `SELECT ... FOR UPDATE` row lock prevents `recover_abandoned_jobs()` (`FOR UPDATE SKIP LOCKED`) from reclaiming or transferring the job mid-handoff.
   - If `correlation_engine.repo` shares the same SQLAlchemy session with `auto_commit=False`, correlation writes and `COMPLETED` transition commit or roll back atomically in one PostgreSQL transaction.
   - If `correlate()` raises an exception, `final_batch_ctx` rolls back and the job is never marked `COMPLETED`.
   - *Explicit Limitation:* If a caller injects a persistent correlation repository bound to a **separate** independent SQLAlchemy session with `auto_commit=True`, commits on that separate session cannot be rolled back by `final_batch_ctx` (though `assert_active_lease()` + held `FOR UPDATE` still prevent stale-worker entry and mid-handoff reclaim). Best practice when wiring Task 18C (`F-03`) is to share the worker's SQLAlchemy session with `auto_commit=False`.
