# SCC Task 27A — V4 Obligation Lifecycle Conformance Report

**Document ID:** `SCC-27A-OBL`
**Baseline Commit:** `c0e1108756bdd4a884f32ac02b56e7891fb59d21`
**Companion CSV:** [SCC_V4_OBLIGATION_DATA_SOURCE_MATRIX.csv](SCC_V4_OBLIGATION_DATA_SOURCE_MATRIX.csv) (`23` obligation lifecycle stages)

---

## 1. End-to-End 23-Stage Obligation Lifecycle Assessment

SCC's Obligation Lifecycle bridges **unstructured legal documents** (contracts, amendments, SOWs, emails, certificates) and **structured enterprise operational facts** (POs, GRNs, invoices, quality inspections, warranty claims, work orders).

Across the `23` canonical stages documented in [SCC_V4_OBLIGATION_DATA_SOURCE_MATRIX.csv](SCC_V4_OBLIGATION_DATA_SOURCE_MATRIX.csv):

| Lifecycle Phase | Stages | Current Maturity | Primary Data Source | Key Implemented Components | Key Remaining Gaps |
|---|---:|---|---|---|---|
| **Phase 1: Intake & Security** | 1–4 | **STRONG** | Unstructured (PDF/DOCX/EML/Scan) | MinIO (`DocumentStorageService`), ClamAV fail-closed quarantine, SHA-256 checksums, `documents` (`0006`–`0008`) | V4 `v4_document_blobs` / taxonomy unification |
| **Phase 2: Parse, OCR & AI Extract** | 5–7 | **STRONG** | Unstructured → Structured JSON | Task 6 parsers + OCR; Task 7 14-category classifier + semantic extractor; Task 8B `0009` immutable extraction history | Commercial term extractors (rebates, escalations, tooling) |
| **Phase 3: Human Review & Promotion** | 8–10 | **STRONG** | Human-in-the-Loop + Structured | Task 8B `document_review_decisions` (DB SoD), `document_fact_corrections`, promotion `document_obligation_candidates` → `obligations`; Task 13B/13D `0010` temporal contract authority | Promotion currently targets legacy `obligations`; needs dual/cutover bridge into `v4_obligations` |
| **Phase 4: Structured Evidence Binding** | 11–14 | **PARTIAL** | Structured ERP/QMS/EAM/Mail + Preserved `correlation_links` | `0012` durable ingestion, `0013` PG correlation (`correlation_records`, `correlation_evidence_refs`), preserved `correlation_links` | Missing `v4_evidence_bundles`, `v4_evidence_assessments`, `contract_line_id` FKs on PO/Invoice lines |
| **Phase 5: Compliance Evaluation & Breach Detection** | 15–18 | **PARTIAL** | Structured + Temporal Authority | C01 temporal price reconciliation (`Task 16B/16C`), Goods/Services Assurance rules, `0017` `v4_evaluation_runs`/`v4_findings` | `supplier_assurance_eval.py` still uses `InMemoryEvaluationRepository` (`WP-27C`); missing commercial/quality obligation evaluators |
| **Phase 6: Escalation, Communication & Remediation** | 19–21 | **PARTIAL / GAP** | Structured + Outbound Comms | `escalate_check_to_case()` (`assurance_cases`), `v4_assurance_cases`, `v4_comm_threads`, `v4_comm_messages` | Missing automated breach-to-case state machine, supplier SLA timers, recovery ledger posting |
| **Phase 7: Continuous Monitoring & Analytics** | 22–23 | **GAP** | Time-series + KPI Snapshots | `v4_monitoring_rules`, `v4_alert_events`, `v4_kpi_snapshots` tables exist (`0017`) | Missing scheduled deadline clocks, expiry calendars, automated compliance scorecards, executive rollups |

---

## 2. Unstructured vs. Structured Data Provenance Boundary

A core V4 invariant is **bi-directional provenance** between unstructured text and structured enforcement:
1. **Unstructured → Canonical Obligation:** Every promoted obligation MUST preserve `document_id`, `extraction_run_id`, `page_number`, `quote_excerpt`, `document_sha256`, and `reviewed_by_user_id` (already enforced by Migration `0009` + `0010`).
2. **Structured Operational Proof → Obligation Evaluation:** Every obligation check MUST link its operational evidence (PO line, GRN, invoice, inspection, warranty claim) via `0013` `correlation_evidence_refs` and permanently preserved `correlation_links` — never via unverified free-text joins.
3. **Human Override Preservation:** Original AI-extracted values remain immutable in `document_extracted_facts`; human edits append to `document_fact_corrections`; obligation state transitions append to contract-knowledge and `audit_logs` tables.

---

## 3. Priority Remediation Path for Full 23-Stage Conformance

1. **`WP-27B` (Zero Migration):** Enforce RBAC, SoD, and `audit_logs` on all `/api/v1/v4/*` obligation, assurance, and communication mutations.
2. **`WP-27C` (Zero Migration):** Wire `supplier_assurance_eval.py` onto `v4_evaluation_runs`/`v4_findings`/`v4_assurance_cases` so obligation breaches persist durably across restarts.
3. **`WP-27D` & `WP-28A`:** Add `commercial` obligation structures (rebates, escalations, tooling) and `evidence` bundles/assessments (`v4_evidence_assessments`) to close stages 11–18.
4. **`WP-28B` & `WP-28D`:** Implement deadline clocks, expiry monitoring, and obligation compliance analytics to close stages 19–23.
