# SCC Product Capability Roadmap & Existing Table Reuse Strategy

**Project:** SCC — Global Automotive Supplier Assurance Platform  
**Baseline:** `main` @ `49f9a9aff26545ef2e1f471a0adaed2d8550ddc0` | Dev DB `0012_ingestion_orchestration`  
**Ordering Principle:** Ordered by business capability, C01 vertical-slice discipline, and safe existing-table reuse — **not** by migration numbers.  
**Date:** 2026-12-29

---

## 1. Refreshed Existing Table Reuse Assessment (vs `0012` Dev DB & Task 18B Code)

### A. Genuine No-Migration Product Delivery (Executable Immediately on `0012` Dev DB)
These capabilities require **zero** schema changes and deliver real product value using existing `0012` PostgreSQL tables:
1. **Live C01 End-to-End UI Workbench Wiring (Capabilities 1, 3, 4):** Expose `C01CanonicalUpsertAdapter` (Task 16C) and temporal point-in-time contract price resolution (Task 16B) through existing FastAPI endpoints and `GoodsAssurancePage` / `ContractDetailPage` / `AssuranceCaseDetailPage` so users can trigger controlled synthetic C01 syncs, inspect resolved historical contract versions (`v1.0` vs `v2.0` vs unsigned draft), and escalate discrepancies to durable cases from the UI.
2. **Ingestion Orchestration Hardening (`R-01` & `R-03`, Capability 1):** Implement worker lease fencing token checks and atomic failed-job/DLQ transaction boundaries in `backend/app/modules/ingestion_orchestration/` against already-deployed `0012` tables (`ingestion_jobs`, `ingestion_job_attempts`, `ingestion_dead_letters`).
3. **Document Intelligence Auto-Handoff for Ingested ApexDMS Files (Capability 2):** Wire ingested ApexDMS contract/amendment PDFs from `C01CanonicalUpsertAdapter` into existing `DocumentIntelligenceFoundationService` + `PostgresExtractionReviewRepository` (`0009`) + `contract_clauses`/`obligations` (`0010`) human promotion workflow.
4. **Services & Goods Assurance UI Depth (Capabilities 3, 5):** Surface existing `recovery_claims` (`ObligationsRecoveryPage`), `service_sla_measurements`, `service_milestones`, and `contract_authority_resolutions` provenance in live dashboards with explicit freshness/watermark indicators (`source_sync_checkpoints`).
5. **Task 18B Documentation & Hygiene Cleanup (`F-01`, `F-02`, `F-04`, `F-05`):** Align report snippets/counts, clear stale `reviewed_by_*` on `VERIFIED -> non-VERIFIED` re-evaluations, and expand `test_01` idempotency assertions.

### B. Safe Reuse of Existing Tables (Zero Temporary JSON Hacks)
- **`0001–0012` Durable Core (64 tables):** Safely supports C01 end-to-end (suppliers, contracts, immutable versions, amendments, authority resolutions, POs, GRNs, invoices, payments, service entries/SLAs, extraction runs/facts/corrections, obligations, assurance runs/checks/cases, recovery claims, ingestion jobs/attempts/DLQ/receipts/audit, append-only audit logs).
- **Explicit Anti-Pattern Guardrail:** Do **NOT** stuff normalized V4 entities (`credit_entitlements`, `maintenance_plans`, `work_order_task_results`, `warranty_claims`, `tariff_measures`, `fx_rate_sets`, `screening_matches`) into generic JSONB blobs on existing tables, and do **NOT** represent `InMemoryAssuranceEvaluationRepository` (`GAP-03`) or `pipeline.py`'s `InMemoryCorrelationRepository` fallback (`F-03`) as production-durable.

### C. Capabilities That Genuinely Require New Physical Persistence
| Capability / Scenario | Why Existing Tables Cannot Safely Support It | Required V4 Entities |
|---|---|---|
| **Durable Cross-Source Correlation (`GAP-02`, C01)** | `correlation_links` (`0002`) has UUID-only target IDs, 1 text note, and no immutable revoke/re-eval history. | Apply already-verified Migration `0013_correlation_persistence` (**Task 18C**, pending `PO-02`), then wire `pipeline.py` (`F-03`). |
| **Unified Multi-Target Assurance & M:N Case Grouping (`GAP-03`, All Scenarios)** | `assurance_runs` is 1-target-per-run; `assurance_checks` has no cross-run `finding_key` lifecycle; `assurance_cases.check_id` is 1:1. | `evaluation_targets`, `findings`, `finding_evidence_links`, `case_findings` (M:N), `case_events`. |
| **Continuous Monitoring & Outbound Supplier Communication (`GAP-06`, `GAP-07`, A01/L02)** | `0/7` monitoring tables exist; `supplier_email_messages` is inbound-only with no threads, templates, or delivery events. | `monitoring_subscriptions/profiles/events/impact_assessments/alerts`, `renewal_notice_calendars`, `obligation_deadline_instances`, `communication_threads/channels/templates/delivery_events`. |
| **Credit Entitlement & Recovery Ledger (`A01`, `X15`)** | `recovery_claims` lacks entitlement ledger, partial credit-note applications, and due-date clocks. | `credit_entitlements`, `credit_recovery_events`, `credit_note_applications`, `obligation_deadlines`. |
| **Preventive Maintenance Assurance (`S07`, `M01`)** | `service_work_orders` has no asset, PM plan, task checklist, or technical-vs-contractual acceptance separation. | `assets`, `functional_locations`, `maintenance_plans`, `maintenance_plan_tasks`, `work_order_operations`, `work_order_task_results`, `maintenance_acceptances`. |
| **Governed Analytics & Lineage (`GAP-08`, `D12`)** | Live operational queries lack reproducible period snapshots, reconciled spend grain, and data lineage. | `metric_snapshots`, `spend_facts`, `supplier_scorecards`, `report_definitions`, `report_runs`, `data_lineage_edges`. |
| **Global Automotive Enterprise Expansion (Phase 2B/2C: `G02`, `E03`, `E04`, `E01`, `A03`, `Q02`, `R02`)** | Single-tier supplier/tenant/contract-line models & deferred trade/risk/warranty/FX domains. | Requires `PO-03`, `PO-04`, `PO-05` & `D01`–`D14` sign-offs before DDL. |

---

## 2. Dependency-Ordered Product Capability Roadmap

### Wave 0 — Immediate Governance & Hardening (No New Schema Design Needed)
- **A. Logical Design:** Sign off `PO-02` (Task 18C Dev DB apply of `0013`) and confirm `PO-03`/`PO-04`/`PO-05` Release-1 guardrails.
- **B. Application-Layer (No Migration):** Close `R-01` (lease fencing) & `R-03` (atomic DLQ commit) on deployed `0012` tables; fix Task 18B `F-04`/`F-05` hygiene items.
- **C. Product Workflow:** Wire C01 controlled sync + temporal contract resolution + case escalation into live SCC UI (`GoodsAssurancePage`, `ContractDetailPage`, `AssuranceCaseDetailPage`) + ApexDMS -> Document Intelligence extraction handoff.
- **D. Physical Persistence (Pending `PO-02`):** Execute **Task 18C** (controlled application of Migration `0013_correlation_persistence` to `supplier_contract_control` with `pg_dump` backup), then wire `pipeline.py` (`F-03`) to `PostgresCorrelationRepository`.

### Wave 1 — Complete C01 Vertical Slice & Unified Assurance Durability (Capabilities 1–4)
- **A. Logical Design:** Finalize typed polymorphic strategy for `evaluation_targets` and M:N `case_findings` / `finding_evidence_links` (V4 Rule 12).
- **B/C. Application & Product Workflow:** Replace `InMemoryAssuranceEvaluationRepository` (`GAP-03`) in `/api/v1/assurance-eval/*`; enable multi-finding case grouping and full reproducible evaluation replay in `AssuranceCasesPage`.
- **D. Physical Persistence:** Introduce unified assurance persistence (`evaluation_targets`, `findings`, `finding_evidence_links`, `case_findings`) — **Task 19** (after separate PO approval).

### Wave 2 — Proactive Assurance: Credit Recovery (`A01`), Monitoring & Outbound Communication (Capabilities 5–7)
- **A. Logical Design:** Finalize `D12` (analytics spend grain) and `D14` (durable timer/workflow engine baseline) + `A01`/`X15` partial credit balance semantics.
- **B/C. Application & Product Workflow:** Outbound supplier clarification threads/templates linked to `assurance_cases`; renewal/expiry/credit-deadline alert center; governed executive scorecards & spend facts with watermark lineage.
- **D. Physical Persistence:** `monitoring.*` + `communication.*` (`GAP-06`, `GAP-07` — **Task 20**), followed by `credit_entitlements`/`credit_recovery_events`/`credit_note_applications` (`A01`) and `analytics.*` (`GAP-08`).

### Wave 3 — Operational Depth: Maintenance (`S07`/`M01`), Unauthorised Amendments (`A03`), & Enterprise Hierarchy (Phase 2B)
- **A. Logical Design & Governance:** Resolve `PO-03` (`tenants` vs `organisations`), `PO-04` (unified `contract_lines`), `D02` (3-tier supplier group/entity/site), `D03`/`D05` (typed `amendment_changes`, `amendment_parties`, `approval_matrices`), `D06` (commercial catalog/UOM).
- **B/C/D. Delivery:** EAM/CMMS adapter + `maintenance.*` tables (`S07`/`M01`); multi-party contracts + signatory authority checks (`A03`); 3-tier supplier/site approvals + `quality_certificates` (`Q02`).

### Wave 4 — Global Automotive Specialized Compliance: Warranty (`G02`), Tariff (`E03`), FX (`E04`), Sanctions (`E01`/`R02`) (Phase 2C)
- **E. Mandatory Governance & Provider Gates:** Lift `PO-05` selectively per domain after selecting licensed providers (`D07`: tariff, FX, sanctions/adverse-media), legal/privacy lawful basis (`D08`: beneficial ownership), and residency/retention policy (`D01`, `D13`).
- **D. Physical Persistence:** `quality.warranty_*` (`G02`), `finance.fx_*` (`E04`), `trade.*` (`E03`), `risk.*` (`E01`/`R02`).
