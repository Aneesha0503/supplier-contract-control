# SCC Seven Core Capability Coverage Matrix (Audit F)

**Audit Mode:** Strictly Read-Only  
**Reference:** SCC Global Automotive Reference Architecture v4.0, SCC Canonical Data Schema v4.0, and Repository `main @ ad71a97`

---

## Summary Scorecard Across the 7 Core Product Capabilities

| # | Core Product Capability | Current Maturity | Durable PG Persistence | Schema v4 Alignment | Primary Gaps |
|---|---|---|---|---|---|
| 1 | **Data Ingestion** | **High (80%)** | `0012` ready (pending dev apply) | 9/13 `integration` entities (`EXISTING`/`PARTIAL`) | Apply `0012` to dev; add canonical DB upsert writer from pipeline; live source sync disabled |
| 2 | **Obligation Extraction** | **High (85%)** | **Yes** (`0009` + `0010`) | 5/9 `document` + 2/11 `obligation` entities | Structured `document_sections`, `obligation_triggers/deadlines/evidence_requirements` |
| 3 | **Compliance Engine** | **Medium-High (70%)** | Goods (`0004`) & Services (`0005`) Yes; **Unified Task 11 In-Memory** | 6/16 `assurance` + 2/7 `evidence` entities | Persist Task 10 Correlation (`0013`) & Task 11 Eval (`0014`); link findings -> `AssuranceCase`; Trade/FX/Warranty/Risk deferred |
| 4 | **Contract Knowledge Model** | **High (75%)** | **Yes** (`0007`, `0008`, `0010`) | 8/23 `contract` entities | Multi-party `contract_parties`, unified `contract_lines` (goods+services+hybrid), typed `amendment_changes`, `contract_scopes` |
| 5 | **Reports & Analytics Dashboard** | **Medium (45%)** | Live operational queries only | **0/6** `analytics` entities (`metric_snapshots`, `spend_facts`, `supplier_scorecards`, `data_lineage_edges`) | Governed snapshot tables, spend-fact deduplication (v4 D12), supplier scorecards, data lineage |
| 6 | **Supplier Communication** | **Low (25%)** | Inbound email schema only (`0002`) | 2/7 `communication` entities | Outbound clarification send, `communication_threads`, templates, case-linked supplier responses, delivery events |
| 7 | **Continuous Monitoring** | **Missing (5%)** | **None** | **0/7** `monitoring` entities | Expiry/renewal notice calendars, obligation deadline clocks, certification expiry alerts, change-impact fan-out, scheduled re-evaluation |

---

## Detailed Capability Breakdown

### 1. Data Ingestion
- **Existing Implementation:**
  - Connector Registry + 4 typed reference connectors (`ApexErpConnector`, `ApexDmsConnector`, `ApexQmsConnector`, `ApexMailConnector`) with retry, backoff, circuit breaker, rate limiting, and cursor pagination (`backend/app/modules/integrations/connectors/`).
  - Encrypted credential storage + SSRF guard + live `Test Connection` (`backend/app/modules/integrations/connection_service.py`).
  - Durable orchestration store (`PostgresOrchestrationStore` with `FOR UPDATE SKIP LOCKED LIMIT 1`, lease recovery, `ON CONFLICT DO NOTHING` idempotency, atomic batch rollback, `source_sync_checkpoints` reuse).
  - Deterministic structured normalizer (`backend/app/modules/normalization/`, 23 entity families).
- **Missing Dependencies:** Controlled application of `0012` to dev DB; canonical PostgreSQL upsert writer (persisting `NormalizedRecordResult` into `suppliers`, `contracts`, `purchase_orders`, `goods_receipts`, `supplier_invoices`, `quality_inspections`, `supplier_email_messages`); webhook inbox adapter for push events.
- **Test Coverage:** Strong — 6 unit/pipeline tests (`test_ingestion_orchestration_p1t12.py`), 5 disposable-PG concurrency/crash-recovery tests (`test_ingestion_orchestration_pg_p1t15.py`), 5 normalization tests (`test_structured_normalization_p1t9.py`), 4 connection tests (`test_connection_management_p1t3.py`).
- **v4 Alignment:** Reuses `source_systems` and `source_sync_checkpoints`; `0012` aligns closely with v4 `ingestion_jobs`, `ingestion_attempts`, `dead_letter_items`. Missing v4 `source_objects`, `source_record_versions`, `connector_mappings`, `data_quality_issues`.

### 2. Obligation Extraction
- **Existing Implementation:**
  - Task 6 Document Intelligence Foundation (`storage.py`, `validation.py`, `malware.py` fail-closed ClamAV, `parsers.py`, `ocr.py` hybrid OCR).
  - Task 7 Classification (14 document categories) & Semantic Extraction with page/span provenance and privacy gate (`classifier.py`, `extractor.py`).
  - Task 8B PostgreSQL persistence (`0009` — 5 tables) + SoD-enforced human review + unified obligation promotion into Contract Knowledge (`0010`).
- **Missing Dependencies:** Direct link from ingested ApexDMS files -> Document Intelligence -> Extraction Review queue in automated pipeline; v4 `document_sections`, `obligation_versions`, `obligation_triggers`, `obligation_deadlines`, `obligation_evidence_requirements`.
- **Test Coverage:** Strong — 5 foundation tests (`p1t6`), 5 extraction tests (`p1t7`), 5 review unit tests (`p1t8`), 6 PostgreSQL persistence & SoD tests (`p1t8b`).

### 3. Compliance Engine
- **Existing Implementation:**
  - **Goods Assurance Engine (`0004`):** 20 deterministic rules, exact `Decimal` financial reconciliation, persisted runs/results/findings, live frontend UI.
  - **Services Assurance Engine (`0005`):** Work orders, SES, milestones, timesheets, SLA measurements, live frontend UI.
  - **Cross-Source Correlation Engine (Task 10):** 26 relationship families across all 4 source providers — **currently IN-MEMORY in production API (`api/v1/correlation.py`)**.
  - **Unified Supplier Assurance Evaluation Engine (Task 11):** Deterministic evaluation across all 11 synthetic scenarios — **currently IN-MEMORY in production API (`api/v1/supplier_assurance_eval.py`)**.
- **Missing Dependencies:** Migration `0013` (Correlation PG persistence), Migration `0014` (Unified Evaluation PG persistence), automated Finding -> `AssuranceCase` creation, v4 `evidence_versions/assessments/conflicts`, and post-MVP domains (Trade/Tariff `E03`, FX `E04`, Sanctions `E01`, Warranty `G02`, EAM/PM Maintenance `S07/M01`).
- **Test Coverage:** Strong unit/service tests (Goods, Services, Task 10 `5/5`, Task 11 `4/4`), but **zero** PostgreSQL persistence tests for Tasks 10 & 11 because persistence does not exist yet.

### 4. Contract Knowledge Model
- **Existing Implementation:**
  - Immutable `contract_versions` + `SECURITY DEFINER` lifecycle procedures (`0007`, `0008`).
  - `contract_amendments` lifecycle (`DRAFT` -> `SUBMITTED` -> `UNDER_REVIEW` -> `APPROVED` -> `EXECUTED`; unsigned drafts rejected as binding).
  - `contract_clauses`, `obligations`, `obligation_state_transitions`, `contract_authority_resolutions`, `contract_conflicts` persisted in PostgreSQL (`0010`, `PostgresContractKnowledgeRepository`).
  - Frontend `ContractKnowledgeWorkspace.tsx` wired to live API.
- **Missing Dependencies (vs v4):** Multi-party `contract_parties`, multi-site/entity `contract_scopes`, unified `contract_lines` (goods + services + hybrid on one contract), typed `amendment_changes` & `amendment_parties` (currently JSONB), `contract_renewal_options`, `contract_relationships` (MSA/SOW/call-off).
- **Test Coverage:** Strong — 6 unit tests (`p1t13`), 5 disposable-PG persistence/concurrency/restart tests (`p1t13b`), 13 lifecycle security tests (`0008`), 4 frontend tests.

### 5. Reports & Analytics Dashboard
- **Existing Implementation:** Live `DashboardPage.tsx` querying real FastAPI endpoints (`assurance`, `contracts`, `suppliers`, `cases`) with zero dummy data; exact string-only decimal exposure formatting (`formatRunExposure`).
- **Missing Dependencies:** All 6 v4 `analytics` entities (`metric_snapshots`, `spend_facts`, `supplier_scorecards`, `report_definitions`, `report_runs`, `data_lineage_edges`), data freshness/watermark badges on dashboards (Ref Arch §10), and financial spend-grain reconciliation (Decision `D12`).
- **Test Coverage:** Frontend exposure display tests (`assuranceEngineService.test.ts`), no backend analytics snapshot tests.

### 6. Supplier Communication
- **Existing Implementation:** `supplier_email_messages` & `email_attachments` PostgreSQL tables (`0002`), `ApexMailConnector` (read-only retrieval of threads/messages/attachments), and `ApexMail` synthetic provider (`21` messages across `11` threads).
- **Missing Dependencies:** `communication_channels`, `communication_threads`, `communication_templates`, `communication_delivery_events`, `supplier_responses`, outbound clarification request API & UI from `AssuranceCase`, inbound reply-to-case correlation, and outbound endpoint on `ApexMail` for PoC testing.
- **Test Coverage:** Connector & normalization tests only; zero end-to-end case-communication workflow tests.

### 7. Continuous Monitoring
- **Existing Implementation:** Frontend `EventMonitoringPage.tsx` displays integration events only; no proactive monitoring engine exists in the backend.
- **Missing Dependencies:** All 7 v4 `monitoring` entities (`monitoring_subscriptions`, `monitoring_profiles`, `monitoring_events`, `impact_assessments`, `monitoring_alerts`, `renewal_notice_calendars`, `obligation_deadline_instances`), scheduled deadline/expiry evaluator, certification expiry monitor (`Q02`), and automatic re-evaluation triggers on amendment execution or supplier status change.
- **Test Coverage:** Missing (`0` tests).
