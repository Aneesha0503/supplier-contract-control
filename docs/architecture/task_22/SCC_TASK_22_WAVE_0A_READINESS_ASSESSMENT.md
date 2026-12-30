# SCC Task 22 — Wave 0A Readiness Assessment

**Project:** SCC — Global Automotive Supplier Assurance Platform (*Supplier Contract Control*)  
**Repository:** `Aneesha0503/supplier-contract-control`  
**Branch / Verified Starting Commit:** `main` @ `46e5cef18bfd6cfc2d5ae35378d42e0f3b824ad2` (`origin/main` exact match)  
**Verified Development DB Baseline:** `supplier_contract_control` @ `0012_ingestion_orchestration` (`65` public tables = `64` app tables + `alembic_version`; Migration `0013` **NOT APPLIED**)  
**Assessment Mode:** Strictly Read-Only Readiness & Architecture Assessment (zero code, ORM, migration, or DB modifications)  
**Date:** 2026-12-30  
**Overall Readiness Verdict:** **`PASS — TECHNICALLY READY TO IMPLEMENT ON MIGRATION 0012 (SUBJECT TO EXPLICIT PRODUCT OWNER GO-AHEAD)`**

---

## 1. Executive Summary

Wave 0A aims to deliver a usable, end-to-end **C01 Contract Price Amendment Assurance Workbench** plus closure of open ingestion hardening risks **`R-01`** and **`R-03`** strictly on the existing **`0012_ingestion_orchestration`** development database — requiring **zero schema migrations** and **zero dependencies on Migration `0013`** (`PO-02`).

Direct repository inspection proves that **~85% of the C01 vertical slice already exists in verified backend and frontend modules**:
- **Backend C01 Core (Operational on `0012`):** `C01CanonicalUpsertAdapter` (Task 16C), temporal point-in-time contract price resolution (`temporal_authority.py` + `price_reconciliation.py`, Task 16B/16C), 20-rule deterministic Goods Assurance engine (`backend/app/api/v1/assurance.py`), idempotent `escalate_check_to_case()` (`POST /api/v1/assurance/evaluations/{evaluation_id}/checks/{check_id}/escalate`), Contract Knowledge APIs (`backend/app/api/v1/contract_knowledge.py`), and Case Detail APIs (`backend/app/api/v1/cases.py`).
- **Missing Thin Glue (Wave 0A Implementation Scope):**
  1. Expose `C01CanonicalUpsertAdapter` via one RBAC-gated, idempotent, synthetic-allowlist-protected FastAPI endpoint (`POST /api/v1/integrations/c01/sync`).
  2. Wire the existing escalation endpoint (`POST /api/v1/assurance/evaluations/{evaluation_id}/checks/{check_id}/escalate`) into `src/services/goodsAssuranceApi.ts` (currently exposes 11 of 12 backend endpoints) and `GoodsAssurancePage` / `GoodsReconciliationWorkspace`.
  3. Add the C01 workbench trigger, temporal contract-version/amendment evidence callout, and deep-links between `GoodsAssurancePage`, `ContractDetailPage`, and `AssuranceCaseDetailPage`.
  4. Harden `R-01` (lease fencing token using existing `ingestion_jobs.attempt_count`) and `R-03` (wrapping failed-job + attempt + DLQ writes in existing `PostgresOrchestrationStore.atomic_batch()`) with **zero database schema changes**.

---

## 2. Verified Repository & Database Baseline

| Component | Verified State | Evidence |
|---|---|---|
| **Git Branch & HEAD** | `main` @ `46e5cef18bfd6cfc2d5ae35378d42e0f3b824ad2` (`== origin/main`) | `git rev-parse HEAD` / `origin/main` |
| **Working Tree** | Clean except preserved untracked `docs/architecture/task_18/SCC_TASK_18B_INDEPENDENT_REVIEW.md` | `git status --short` |
| **Dev DB (`supplier_contract_control`)** | `0012_ingestion_orchestration` (`65` public tables = `64` app + `alembic_version`) | Read-only PostgreSQL check |
| **Migration `0013` Status** | Code & disposable PG verified (Task 18B); **NOT applied to Dev DB** (`PO-02` pending) | Read-only check (`0` `cross_source_correlation*` tables) |
| **Pending Governance Decisions** | `PO-02`, `PO-03`, `PO-04`, `PO-05` (`PENDING_PO_APPROVAL`); `R-01`, `R-03` (`OPEN`) | `project-control/DECISION_REGISTER.md`, `CURRENT_TASK.md` |

---

## 3. Existing Implementation Inventory & Frontend/Backend Gap Matrix

| C01 Journey Step | Backend Status (Verified) | Frontend Status (Verified) | Exact Gap for Wave 0A |
|---|---|---|---|
| **1. Workbench Entry** | Auth/JWT + RBAC (`investigation:run_on_demand`, `case:create`) operational | `GoodsAssurancePage.tsx` (474 lines) exists with history, workspace, and supplier-eval tabs | Add C01 scenario context header/entry controls without duplicating pages (`WP-01`) |
| **2. Controlled Synthetic C01 Sync** | `C01CanonicalUpsertAdapter` (`c01_canonical_upsert.py`) implemented & E2E-proven, **but NOT wired to any FastAPI route** | No C01 sync trigger in `goodsAssuranceApi.ts` or `GoodsAssurancePage.tsx` | Expose `POST /api/v1/integrations/c01/sync` (synthetic allowlist + RBAC + `Idempotency-Key`) and add sync action/status UI (`WP-02`) |
| **3. ApexERP & ApexDMS Evidence Sync** | Reuses existing `ApexERP:8101` & `ApexDMS:8102` with `X-API-Key` + `X-Tenant-ID`, quarantine, rollback & `0008` `SECURITY DEFINER` supersession | Sync status / quarantine / checkpoints visible in `IntegrationsPage` & `EventMonitoringPage` | Surface C01 sync result counts (suppliers, contracts, versions, amendments, POs, GRNs, invoices, quarantined) directly in workbench (`WP-02`) |
| **4. Temporal Contract & Amendment Resolution** | `temporal_authority.py` + `contract_knowledge.py` (`/versions`, `/amendments`, `/authoritative-terms`, `/authority-history`) operational on `0010/0012` | `ContractDetailPage.tsx` (692 lines) + `contractKnowledgeApi.ts` (265 lines) already display versions, amendments & authoritative terms | Display resolved `contractVersion`, `appliedAmendments`, `ignoredDraftAmendments` & deep-link to `ContractDetailPage` inside evaluation detail (`WP-03`) |
| **5–7. Price Comparison & Deterministic Exposure** | `backend/app/api/v1/assurance.py` (11 read/eval endpoints) computes exact `Decimal` expected vs observed price variance | `GoodsAssurancePage.tsx` + `GoodsReconciliationWorkspace` render lines, exposure, rules & trace using string-only Decimal formatting | Highlight C01 expected contractual unit price, observed ERP invoice unit price, exact variance, and temporal resolution rationale (`WP-04`) |
| **8–9. Durable Case Escalation** | `POST /api/v1/assurance/evaluations/{evaluation_id}/checks/{check_id}/escalate` (`assurance.py:267`, `case:create`, idempotent `escalate_check_to_case()`) **ALREADY OPERATIONAL** | **MISSING in `goodsAssuranceApi.ts`** (only 11 of 12 endpoints wired) and missing escalate button in `GoodsReconciliationWorkspace` | Add `escalateCheckToCase()` to `goodsAssuranceApi.ts` + RBAC-gated (`case:create`) escalate button with duplicate-escalation handling (`WP-05`) |
| **10. Case Detail, Evidence & Audit** | `backend/app/api/v1/cases.py` (`GET /assurance/cases/{case_id}`, transitions, evidence, settlement, CAPA) operational | `AssuranceCaseDetailPage.tsx` (694 lines) operational | Verify escalated C01 case deep-link, evidence items, `correlation_links`, contract link, and audit trail render cleanly (`WP-06`) |

---

## 4. Database & Migration Dependency Assessment

- **Required Tables (All 100% Deployed on `supplier_contract_control` @ `0012`):**
  `source_systems`, `source_sync_checkpoints`, `ingestion_batches`, `ingestion_events`, `quarantined_records`, `suppliers`, `external_entity_mappings`, `external_master_mappings`, `documents`, `contracts`, `contract_versions` (`0007/0008`), `contract_amendments`, `contract_authority_resolutions` (`0010`), `contract_conflicts`, `obligations`, `purchase_orders`, `purchase_order_lines`, `goods_receipts`, `goods_receipt_lines`, `supplier_invoices`, `supplier_invoice_lines`, `correlation_links` (`0002`), `assurance_runs`, `assurance_checks`, `assurance_cases`, `evidence_items`, `audit_logs`, plus `0012` tables (`ingestion_jobs`, `ingestion_job_attempts`, `ingestion_dead_letters`, `ingestion_idempotency_receipts`, `source_retrieval_audit`) for `R-01`/`R-03`.
- **Migration `0013` Dependency:** **NONE.** Wave 0A does **NOT** require `cross_source_correlations` (`0013`). Existing `correlation_links` (`0002`) already persists canonical C01 PO/GRN/Invoice/Contract/Case links as proven in Task 16C E2E tests. Applying `0013` remains cleanly separated under **Task 18C (`PO-02`)**.
- **Schema Changes Required for `R-01` & `R-03`:** **NONE.** Both risks close cleanly at the application/repository layer using existing `0012` columns (`ingestion_jobs.attempt_count`, `claimed_by_worker_id`, `lease_expires_at`, and `PostgresOrchestrationStore.atomic_batch()`).

---

## 5. Security & Permissions Assessment

| Security Dimension | Current Control | Wave 0A Mandatory Requirement |
|---|---|---|
| **Authentication & Tenant Isolation** | JWT Bearer (`get_current_user`) + `set_rls_org_context(db, current_user.organization_id)` + RLS `ENABLE`+`FORCE` on all 64 tables | New `POST /api/v1/integrations/c01/sync` MUST derive `organization_id` exclusively from `current_user.organization_id` (never trust body tenant ID). |
| **Synthetic Source Allowlist (SSRF / Live-Ingestion Guard)** | `C01CanonicalUpsertAdapter` accepts base URLs | New sync route MUST restrict targets strictly to configured local synthetic ApexDMS/ApexERP endpoints (`is_simulated=True` / localhost allowlist) so it can **never** trigger live customer integrations or SSRF. |
| **RBAC & Case Escalation** | `investigation:run_on_demand` for evaluations; `case:create` for `POST .../escalate` (`assurance.py:271`) | Sync endpoint MUST require explicit permission (`integration:sync` or `investigation:run_on_demand`); UI MUST hide/disable escalate button when `!can('case:create')` and handle HTTP `403` cleanly. |
| **Secret Redaction & Error Safety** | `redact_sensitive_text()` in orchestration + `C01CanonicalUpsertAdapter` | Sync responses and error payloads MUST never return `X-API-Key`, bearer tokens, or raw stack traces. |
| **Audit-Log Integrity** | Append-only `audit_logs` (`0001/0011`) | Sync execution and case escalation MUST emit append-only `audit_logs` entries with actor, tenant, outcome, and reference IDs. |

---

## 6. Readiness Verdict

**Wave 0A is technically ready to implement on Migration `0012` with ZERO schema changes and ZERO blocking migration dependencies, strictly subject to explicit Product Owner go-ahead.**
