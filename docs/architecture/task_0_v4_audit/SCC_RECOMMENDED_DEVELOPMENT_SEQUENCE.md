# SCC Recommended Development Sequence (Section 13 & 14)

**Audit Mode:** Strictly Read-Only  
**Governance Rule (Section 14):** Every task below explicitly references **SCC Schema v4**, **Global Automotive Reference Architecture v4**, **Core Capabilities (1–7)**, and **verified repository evidence**. No new database technology, microservice, or orchestration framework is introduced.

---

## 1. Strategic Sequencing Principle

Per **SCC v4 Design Package README** and **Reference Architecture v4 §12 (Sign-Off Gates A–H)**:
- Do **not** rebuild the 4 operational mock source systems (`sources/`).
- Do **not** attempt a big-bang 225-table rewrite before closing the 4 persistence/wiring blockers (`GAP-01` through `GAP-04`) that prevent a working end-to-end demonstration of **Scenario `C01` (Contract Price Amendment Mismatch)**.
- Preserve the existing hardened PostgreSQL architecture (composite tenant FKs, RLS `ENABLE`+`FORCE`, `db_privileges.py` fail-closed policy, `SECURITY DEFINER` contract version lifecycle, exact `Decimal` financial math).

---

## 2. First Five Implementation Tasks (Strict Dependency Order)

### Task 1 — Controlled Application of Migration `0012` to Development Database
- **Addresses:** `GAP-01`
- **Capability Alignment:** Capability 1 (Data Ingestion)
- **v4 Reference:** Schema v4 `integration` (`ingestion_jobs`, `ingestion_attempts`, `dead_letter_items`, `sync_cursors`); Ref Arch v4 §7 Step 2 & §9 (RLS + least-privilege)
- **Repository Evidence:** `backend/alembic/versions/0012_ingestion_orchestration.py` (5/5 disposable PG tests passed, 64/64 privilege parity verified), `supplier_contract_control` currently at `0011`.
- **Scope:** Backup `supplier_contract_control`, run `alembic upgrade head` as `postgres`, verify 64/64 `scc_app` grants & 62/64 RLS `ENABLE`+`FORCE`, restart backend, and smoke-test `/api/v1/integrations/ingestion/*`.
- **Estimated Effort:** **0.5 day**

### Task 2 — Migration `0013`: Cross-Source Correlation PostgreSQL Persistence
- **Addresses:** `GAP-02`
- **Capability Alignment:** Capability 3 (Compliance Engine) & Capability 1 (Data Ingestion)
- **v4 Reference:** Schema v4 `mapping.record_relationship_links`, `evidence.evidence_links`, `evidence.evidence_conflicts`, `evidence.evidence_provenance_events`; Ref Arch v4 §4 (Evidence & Assurance) & §7 Step 5
- **Repository Evidence:** `backend/app/api/v1/correlation.py` currently binds `default_correlation_repo` (`InMemoryCorrelationRepository`); existing `correlation_links` table (`0002`) can be extended or paired with immutable decision history.
- **Scope:** Implement `0013_cross_source_correlation.py` + `PostgresCorrelationRepository`, update `db_privileges.py`, wire `api/v1/correlation.py` via `Depends(get_db)`, verify restart survival & RLS on disposable PostgreSQL.
- **Estimated Effort:** **2–3 days**

### Task 3 — Migration `0014`: Unified Supplier Assurance Evaluation Persistence & Finding-to-Case Bridge
- **Addresses:** `GAP-03`, `GAP-04` (Case link), `GAP-05` (Temporal contract price link)
- **Capability Alignment:** Capability 3 (Compliance Engine) & Capability 4 (Contract Knowledge Model)
- **v4 Reference:** Schema v4 `assurance.evaluation_runs`, `evaluation_targets`, `evaluation_results`, `findings`, `finding_evidence_links`, `case_findings`; Ref Arch v4 §7 Steps 6–10
- **Repository Evidence:** `backend/app/api/v1/supplier_assurance_eval.py` binds `default_evaluation_repo` (`InMemoryAssuranceEvaluationRepository`); `assurance_cases` (`0001`) and `contract_authority_resolutions` (`0010`) are already persisted in PostgreSQL.
- **Scope:** Implement `0014_supplier_assurance_evaluations.py` + `PostgresAssuranceEvaluationRepository`, wire `api/v1/supplier_assurance_eval.py` via `Depends(get_db)`, resolve effective contractual price from `PostgresContractKnowledgeRepository` (`as_of_date`), and add Finding → `AssuranceCase` creation with `case_findings` lineage.
- **Estimated Effort:** **3 days**

### Task 4 — Canonical Upsert Writer & Controlled End-to-End Vertical Slice (`C01`)
- **Addresses:** `GAP-04`
- **Capability Alignment:** Capabilities 1, 2, 3, 4 (Complete Vertical Slice)
- **v4 Reference:** Scenario `C01` (Contract price amendment mismatch), `X05`, `X06`, `X08`; Ref Arch v4 §7 Steps 1–10
- **Repository Evidence:** `ApexDMS` (`8102`) and `ApexERP` (`8101`) already serve `CTR-2025-1002`, `AMD-2026-001` (executed), `AMD-2026-DRAFT-004` (unsigned), POs, GRNs, and Invoices; `IngestionProcessingPipeline` currently stops at `NormalizedRecordResult` without persisting to canonical tables.
- **Scope:** Add tenant-scoped idempotent canonical upsert writers in `IngestionProcessingPipeline` for `suppliers`, `contracts`, `contract_versions`, `contract_amendments`, `purchase_orders`, `goods_receipts`, `supplier_invoices`, and `documents`; run a controlled synthetic vertical-slice E2E test proving Steps 1–10 of `C01` from ApexDMS/ApexERP through PostgreSQL to the React frontend.
- **Estimated Effort:** **3–4 days**

### Task 5 — Continuous Monitoring & Outbound Supplier Communication MVP (Migration `0015`)
- **Addresses:** `GAP-06`, `GAP-07`
- **Capability Alignment:** Capability 6 (Supplier Communication) & Capability 7 (Continuous Monitoring)
- **v4 Reference:** Schema v4 `communication` (`communication_threads`, `communication_templates`, `communication_delivery_events`), `assurance.supplier_responses`, `monitoring` (`monitoring_subscriptions`, `monitoring_alerts`, `renewal_notice_calendars`, `obligation_deadline_instances`); Ref Arch v4 §4 & §7 Step 11
- **Repository Evidence:** `supplier_email_messages` (`0002`) handles inbound emails only; `EventMonitoringPage.tsx` has no backend monitoring engine; `ApexMail` (`8104`) can add a simple mock outbound inbox endpoint for PoC verification.
- **Scope:** Implement Migration `0015` (monitoring + communication tables), contract expiry/renewal & certification expiry monitor (`Q02`), and case-linked supplier clarification request/response workflow in backend + UI.
- **Estimated Effort:** **4–5 days**

---

## 3. Post-Task-5 Roadmap (v4 Global Automotive Expansion)

Only **after** stakeholder sign-off on v4 Decisions `D01`–`D14` (Ref Arch v4 §11–12):
- **Phase 2A (Capability 5 — Governed Analytics):** `metric_snapshots`, `spend_facts`, `supplier_scorecards`, `data_lineage_edges` + dashboard freshness watermarks (~3–4 days).
- **Phase 2B (v4 Core Automotive Model Expansion):** `supplier_legal_entities`, `supplier_sites`, generalized `sites` + `site_calendars`, `contract_parties`, `contract_scopes`, unified `contract_lines`, typed `amendment_changes` (~6–8 days).
- **Phase 2C (Deferred Specialized Automotive Domains — 39 Entities):** Maintenance/EAM PM (`S07`/`M01`), Warranty/Replacement (`G02`), Trade/Tariff (`E03`), FX (`E04`), Sanctions/Risk (`E01`/`R02`) — each behind dedicated connector adapters per Ref Arch v4 §5.

---

## 4. Explicit Architectural Conflicts & Trade-Offs (Section 14)

| # | Conflict Between Current Repo & v4 | Recommended Trade-Off |
|---|---|---|
| 1 | **Single-table `organizations` acts as both tenant (`tenant_id`) and corporate root**, whereas v4 Rule 1 separates `platform.tenants` from `organisation.organisations`. | Keep `organization_id` as the physical `tenant_id` key across existing 64 tables for Release 1 (avoiding a destructive rewrite of 62 RLS policies), and introduce `corporate_organisations` + `business_units` additively in Phase 2B. |
| 2 | **Goods (`contract_price_schedules`) vs Services (`service_rate_cards`) are split**, whereas v4 `D04` prescribes unified `contract_lines`. | Keep both existing tables intact for Release 1 so working Goods/Services engines and UIs stay zero-regression; introduce unified `contract_lines` in Phase 2B as a parent abstraction. |
| 3 | **39 v4 entities (`trade`, `risk`, `warranty`, `FX`, `residency`) have no current connector or data provider.** | Explicitly mark as `DEFERRED` until stakeholder sign-off on Decisions `D01`, `D07`, `D08` (licensed tariff/FX/sanctions feeds) rather than fabricating unsupported mock tables. |
| 4 | **No external workflow engine (Temporal/Camunda) is installed**, whereas Ref Arch v4 §8 notes a workflow orchestration engine for long-running timers. | Continue using PostgreSQL `FOR UPDATE SKIP LOCKED` + durable job/deadline tables for Release 1 (zero new infrastructure sprawl per Section 14), and evaluate dedicated workflow engines only after Decision `D14` workload baselining. |
