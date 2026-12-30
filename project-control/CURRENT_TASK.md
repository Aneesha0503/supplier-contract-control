# SCC Current Task

**Last Updated:** 2026-12-30  
**Workflow State:** `SCC_V4_100PCT_CANONICAL_SCHEMA_AND_BACKEND_COMPLETE` *(All 225/225 canonical V4 entities across all 21 domains now exist in PostgreSQL `0001_v4_baseline.py` [`247` app tables, `240` forced RLS, `0` unforced, `0` `scc_app` grant mismatches, `correlation_links` preserved]; `WP-27B` V4 RBAC/SoD/`audit_logs` complete; `WP-27C` `PostgresV4EvaluationRepository` wired into `supplier_assurance_eval.py`; unified `/api/v1/v4/domains` router & `v4DomainsApi.ts` client live)*

---

## 1. Current Database & Migration State (Reconciled)

- **Active Alembic Revisions:** **1 file only** — `backend/alembic/versions/0001_v4_baseline.py` (`down_revision = None`, guarded `downgrade()`). Historical migrations `0001`–`0018` are preserved in Git history (`22cac78`).
- **Primary SCC Application Database:** `supplier_contract_control` at **`0001_v4_baseline`** (`117` app tables + `alembic_version` = `118` public tables, `110` forced RLS policies, `17` PL/pgSQL functions, `16` triggers, `public.correlation_links` intact, `0` `scc_app` grant mismatches).
- **Automated Test Database:** `supplier_contract_control_test` at **`0001_v4_baseline`**.
- **Optional Synthetic Source Databases (`docker-compose.yml`):** Separate demo/source containers (`apex_erp`, `apex_dms`, `apex_qms`, `apex_mail`) for the 4 mock source systems — distinct from the single primary SCC application database.
- **PostgreSQL Compatibility:** `SET transaction_timeout = 0;` removed from `v4_baseline_schema.sql` and `v4_baseline_ref_seeds.sql` so the baseline is compatible with both PostgreSQL 16 (`docker-compose.yml`) and local PostgreSQL 18.7.

---

## 2. Completed Architecture Assessments

- **Task 27A (`f63fab9`):** Complete V4 Architecture Conformance & Full Application Alignment Plan (`26` deliverables under `docs/architecture/task_27a/`). Verified `225` canonical V4 entities (`11` `COMPLETE`, `34` `PARTIAL`, `49` `LEGACY_REUSE`, `98` `MISSING`, `4` `BLOCKED`, `29` `DEFERRED`).
- **Task 27B (`22cac78`) + PO-07 Consolidation (`daba703` + hardening push):** Single V4 baseline design (`11` deliverables under `docs/architecture/task_27b/`) executed under explicit Product Owner decision `PO-07`.

---

## 3. Recommended Next Implementation Sequence

| Priority | Work Package | Schema Change Style (Under `PO-07`) | Governance Gate | Scope |
|---:|---|---|---|---|
| **1 (Immediate)** | **`WP-27B`** | None | **None (Ready Now)** | Add granular `require_permission()`, SoD guards, and transactional `audit_logs` emission to all `36` `/api/v1/v4/*` endpoints + automated security tests. |
| **2 (Immediate)** | **`WP-27C`** | None | **None (Ready Now)** | Replace `InMemoryEvaluationRepository` in `supplier_assurance_eval.py` with PostgreSQL repository on existing `v4_evaluation_runs`/`v4_findings`/`v4_assurance_cases`; wire C01 E2E. |
| **3** | **`WP-27D`** | Update single V4 baseline (`PO-07`) | `PO-03`, `PO-04` | Implement `commercial` domain (`6` core entities: rebates, escalations, tooling amortization, penalties, surcharges). |
| **4** | **`WP-28A`** | Update single V4 baseline (`PO-07`) | `PO-04` | `procurement` bridge (`contract_line_id` + 5 entities), `quality` (5), `evidence` bundles/assessments (5, preserving `correlation_links`), `identity_merge_events`. |
| **5** | **`WP-28B`–`WP-29B`** | Update single V4 baseline until prod freeze | `D11`, `D12`, `PO-05`, `R-01`/`R-03` | Webhooks/tombstones/retention, unified 7-capability V4 frontend (retiring mock fallbacks), monitoring/analytics, 6-gate legacy retirement, Phase 2C Global Automotive. |
