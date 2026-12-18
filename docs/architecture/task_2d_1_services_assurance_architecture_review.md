# SCC — Task 2D.1: Services Assurance Canonical Data Model & Architecture Design Review

| Field | Value |
|---|---|
| **Product** | **SCC — Supplier Contract Control** (*Agentic Platform for Supplier Contract Compliance & Assurance*) |
| **Document Type** | Read-Only Repository Audit, Canonical Data Model & Architecture Specification |
| **Task Identifier** | Task 2D.1 — Services Assurance Architecture & Schema Design |
| **Design Status** | **Proposed Architecture — Pending Review & Approval Prior to Task 2D.2** |
| **Target Migration (Future)** | `backend/alembic/versions/0005_services_assurance_canonical.py` *(specification only — NOT created or applied)* |
| **Primary Product Benchmark** | [Sirion.ai Platform](https://www.sirion.ai/platform/) (adapted for manufacturing supplier assurance) |
| **Audit Basis** | Verified directly against `backend/app/models/entities.py`, `backend/app/models/canonical.py`, Migrations `0001`–`0004`, `backend/app/modules/integrations/*`, `backend/app/modules/assurance/*`, `backend/app/modules/cases/fsm.py`, `backend/app/core/*`, `backend/app/api/v1/*`, `backend/app/seed.py`, `src/features/services-assurance/*`, `src/types/*`, `src/components/layout/navigation.ts`, and `docs/architecture/task_2a_canonical_schema_design_review.md`. |
| **Execution Boundary** | Strictly **READ-ONLY**. Zero application code, frontend code, backend modules, migrations, database records, dependencies, or git state modified. |

---

## 1. Executive Summary

Supplier Contract Control (SCC) currently operates a production-grade, tenant-isolated backend for **Goods Assurance** consisting of **40 PostgreSQL 16 tables** (38 with `ENABLE` + `FORCE ROW LEVEL SECURITY`), **4 Alembic migrations** (`0001`–`0004`), an idempotent integration runtime (`Task 2C.2`), a deterministic Python `Decimal` financial assurance engine with 20 versioned rules (`Task 2C.3`), and a 10-state governance-enforced Case FSM (`Milestone 1`).

Manufacturing enterprises, however, typically spend 25%–45% of direct and indirect supplier spend on **supplier-provided services** — equipment maintenance (CNC/robotics), preventive maintenance and Annual Maintenance Contracts (AMCs), facility management, industrial cleaning, plant security, IT managed services, equipment installation and commissioning, engineering consulting, transportation/logistics, and contract manpower. Unlike goods, services cannot be verified via warehouse Goods Receipt Notes (GRNs) or physical lot-based QMS inspections; they require verifying **scope, rate cards, schedules, work orders, technician timesheets, completion certificates, service entry sheets, formal plant/manager acceptance, milestones, incidents/downtime, and contractual SLA compliance**.

### Core Architectural Recommendation

1. **Adopt Option C — Hybrid Unification Architecture:**
   - **Reuse unchanged** all shared enterprise masters, commercial agreements, financial ledgers, documents, communications, ingestion control plane, correlation graph, assurance persistence, Case FSM, approvals, and append-only audit trail.
   - **Reuse with minimal additive extensions** `purchase_orders`, `purchase_order_lines`, `supplier_invoices`, `supplier_invoice_lines`, `documents`, `evidence_items`, `supplier_email_messages`, `source_systems`, `external_master_mappings`, `correlation_links`, and `assurance_runs` — enabling mixed Goods+Services POs and invoices cleanly without breaking any Goods table or Task 2C.3 test.
   - **Introduce 9 tightly normalized, tenant-isolated Services canonical tables** (bringing the catalog from 40 to **49 tables**, 47 RLS-enforced) organized into 3 bounded groups:
     - **Contractual Service Terms (2):** `service_rate_cards`, `service_sla_definitions`
     - **Service Operational Execution & Acceptance (5):** `service_work_orders`, `service_entry_sheets`, `service_entry_lines`, `service_milestones`, `service_timesheets`
     - **SLA Performance & Incidents (2):** `service_incidents`, `service_sla_measurements`
2. **Parallel Deterministic Services Verification Engine:** Extend `backend/app/modules/assurance/` with a dedicated Services sub-pipeline sharing `money.py`, `financial_calculator.py`, `payment_reconciliation.py`, `result_repository.py`, and `AssuranceRun`/`AssuranceCheck` persistence, enforcing the same **zero-double-counting disjoint waterfall** and **missing-evidence-is-never-a-breach** governance invariant.
3. **Zero Breaking Changes:** All 22 Milestone 1 tables, 18 Task 2B tables, 20 Task 2C.3 Goods rules, existing 26 backend pytest tests, and 20 frontend Vitest tests remain 100% backward-compatible.

---

## 2. Current-State Repository Audit

All findings below were verified directly against repository source files on disk.

### 2.1 Database & Migration Inventory (40 Tables / 4 Migrations)

| Migration | Revision ID | Scope Verified |
|---|---|---|
| `0001_milestone_1_foundation.py` | `0001_milestone_1` | 22 foundation tables: `organizations`, `legal_entities`, `plants`, `users`, `revoked_tokens`, `login_attempts`, `organization_settings`, `suppliers`, `external_entity_mappings`, `contracts`, `contract_versions`, `obligations`, `documents`, `transactions` *(deprecated stub)*, `assurance_runs`, `assurance_checks`, `assurance_cases`, `evidence_items`, `recovery_claims`, `approval_workflows`, `audit_logs`, `idempotency_keys`. Composite `(organization_id, id)` FKs, 20 RLS policies (`organizations` and `login_attempts` excluded by design), append-only `trg_audit_logs_immutable` trigger. |
| `0002_canonical_enterprise_transactions.py` | `0002_canonical_transactions` | 18 canonical tables across 6 groups (all 18 RLS-enabled & forced): Control Plane (`source_systems`, `external_master_mappings`, `ingestion_batches`, `source_sync_checkpoints`, `ingestion_events`, `quarantined_records`), Procurement (`purchase_orders`, `purchase_order_lines`, `goods_receipts`, `goods_receipt_lines`), Quality (`quality_inspections`, `non_conformance_reports`), Finance (`supplier_invoices`, `supplier_invoice_lines`, `payment_references`), Communications (`supplier_email_messages`, `email_attachments`), Correlation (`correlation_links`). Additive native composite FKs on `documents`, `evidence_items`, `external_entity_mappings`. Trigger `trg_ingestion_events_immutable`. ISO-4217 CHECK constraints. Decision D4 explicitly deferred Services tables to Task 2D. |
| `0003_integration_runtime.py` | `0003_integration_runtime` | Additive runtime columns: `ingestion_events.envelope_schema_version`, `ingestion_events.trace_id`, `quarantined_records.resolution_note`, `source_systems.last_error_code`, and `PROCESSING` status on `ingestion_events`. |
| `0004_financial_assurance.py` | `0004_financial_assurance` | Made `assurance_runs.contract_id` nullable; added `purchase_order_id`, `invoice_id`, `evaluation_scope`, `rule_version`, `evidence_fingerprint`, `currency`, `recommended_payable`, `recommended_hold`, `evidence_completeness_pct`, `result_payload` on `assurance_runs`; added `rule_version`, `severity`, `explanation`, `evidence_refs` on `assurance_checks`. |

### 2.2 Backend Modules & API Routers Verified

| Layer | Path | Confirmed Status |
|---|---|---|
| **FastAPI App** | `backend/app/main.py` | Registers 10 routers under `/api/v1`: `health`, `auth`, `suppliers`, `contracts`, `documents`, `cases`, `workflows`, `governance`, `integrations`, `assurance`. |
| **Security & Multi-Tenancy** | `backend/app/core/security.py`, `backend/app/core/database.py` | JWT + `jti` revocation (`revoked_tokens`), bcrypt hashing, brute-force rate limiting (`login_attempts`), 6 RBAC roles (`VP_PROCUREMENT`, `PROCUREMENT_LEAD`, `COMPLIANCE_AUDITOR`, `FINANCE_CONTROLLER`, `ORG_ADMIN`, `PLATFORM_ADMIN`), explicit audited Platform Admin cross-tenant header (`X-Target-Organization-Id` + `X-Cross-Tenant-Reason`), session-bound PostgreSQL RLS (`set_rls_org_context`). |
| **Financial Policy** | `backend/app/core/money.py` | `Decimal` only, `NUMERIC(18,4)` ledger quant (`0.0001`), `ROUND_HALF_UP`, `SUPPORTED_CURRENCIES = {"USD", "EUR", "GBP"}` in app settlement policy vs full `ISO_4217_CURRENCY_SET` in `canonical.py` DB constraints. |
| **Case FSM** | `backend/app/modules/cases/fsm.py` | Centralized 10-state FSM (`POTENTIAL_EXCEPTION` → `UNDER_INVESTIGATION` / `EVIDENCE_INSUFFICIENT` / `SUPPLIER_CLARIFICATION` → `CONFIRMED_NON_COMPLIANCE` → `RECOVERY_PENDING_APPROVAL` → `RECOVERY_APPROVED` → `RESOLVED` → `CLOSED` / `DISMISSED`). Hard invariant blocks `EVIDENCE_INSUFFICIENT` from jumping to `CONFIRMED_NON_COMPLIANCE` or `RECOVERY_*`. Enforces RBAC, SoD (`decided_by_id <> submitted_by_id`), and 4 Verified Closure Gates. |
| **Integration Runtime** | `backend/app/modules/integrations/*` | `SourceAdapter` protocol (`adapter.py`), `MockFixtureSourceAdapter`, `intake.py` (envelope validation, payload SHA-256 conflict detection `409`), `worker.py` (tenant-scoped `FOR UPDATE SKIP LOCKED` claiming), `identity.py`, `normalizer.py` (10 `SUPPORTED_ENTITY_TYPES`, UN/ECE Rec 20 `UOM_SYNONYM_MAP` already includes `HR`), `quarantine.py` (resolve + replay), `correlation.py` (6-point protocol across 14 `CORRELATION_ENTITY_TYPES`). |
| **Goods Assurance Engine** | `backend/app/modules/assurance/*` | 11 modules: `evidence_loader.py`, `evidence_validator.py`, `quantity_reconciliation.py`, `price_reconciliation.py`, `invoice_reconciliation.py`, `payment_reconciliation.py`, `financial_calculator.py`, `rules.py` (20 rules across 5 families, `RULE_ENGINE_VERSION = "2c3.v1"`), `models.py`, `result_repository.py`, `engine.py`. Deterministic SHA-256 `evidence_fingerprint` repeatability. |
| **Seed Data** | `backend/app/seed.py` | Already seeds one services supplier (`SUP-1002` — Precision Robotics & CNC Maintenance Ltd., mapped to `IBM Maximo CMMS` vendor `MX-VEND-8821`) and one services contract (`SLA-2026-0118` — 5-Axis CNC Preventative & Emergency Maintenance SLA, `$1.85M`, with untyped `sla_terms` JSONB). Zero canonical services operational records exist yet. |
| **Test Suites** | `backend/tests/*` | 4 backend test files (`test_milestone_1.py`, `test_canonical_schema_2b.py`, `test_integration_runtime_2c2.py`, `test_financial_assurance_2c3.py` — 26 passing tests) + 3 frontend Vitest suites (20 passing tests). |

### 2.3 Frontend Audit for Services Assurance

| Component / File | Confirmed Current State |
|---|---|
| `src/features/services-assurance/ServicesAssurancePage.tsx` | **Implemented UI shell (currently empty in Live Mode):** 2 tabs — *Service Reconciliation Workspace* and *Work Orders Ledger* (`MaintenanceWorkOrder` table with SLA response hours, contracted vs billed hourly rate, plant engineer sign-off, variance, status filter). Calls `GET /assurance/services` (returns `404` -> clean empty state via `emptyOnNotFound`). |
| `src/features/services-assurance/components/ServicesReconciliationWorkspace.tsx` | **Implemented 3-stage reconciliation workspace (empty in Live Mode):** Displays *Contracted vs Performed*, *Performed vs Accepted*, and *Accepted vs Invoiced* checks with `ReconciliationChainDialog` drill-down. Calls `GET /reconciliation/services` (returns `404` -> clean empty state). |
| `src/types/assurance.ts` & `src/types/extensions.ts` | Defines `MaintenanceWorkOrder` and `ServiceReconciliationRow` (currently tailored narrowly to hourly maintenance work orders with `assetTag`, `slaTargetHours`, `contractedHourlyRateUsd`; does not yet represent milestones, fixed-fee retainers, timesheets, multi-line SES, or general service categories). |
| `src/components/layout/navigation.ts` | **Already contains** `Services Assurance` (`/services-assurance`) under `Operations` directly alongside `Goods Assurance` (`/goods-assurance`). No duplicate top-level nav module needed. |
| `src/simulators/*` | 4 independent frontend simulators exist (`erpStore.ts`, `emailStore.ts`, `qmsStore.ts`, `documentStore.ts`) — **none** simulate a CMMS/EAM/ITSM or Services Entry Sheet system yet. |

---

## 3. Reusable Existing Components

To prevent duplication and preserve stability, the following existing SCC components are reused for Services Assurance:

| Existing Component | Reuse Level | Notes for Services Assurance |
|---|---|---|
| `organizations`, `legal_entities`, `plants`, `users`, `organization_settings` | **100% Unchanged** | Multi-plant scoping, functional currencies, and dual-approval/escalation thresholds apply identically to services. |
| `suppliers`, `external_entity_mappings` | **100% Unchanged** | Already maps service vendors (`MX-VEND-8821` in `IBM Maximo CMMS`). |
| `contracts`, `contract_versions`, `obligations` | **100% Unchanged** | Already supports `contract_type` (e.g., `Equipment Maintenance SLA`, `Annual Maintenance Contract`, `Facility Services MSA`), version history, and human-verified obligation activation (`DRAFT_AI_EXTRACTED` → `VERIFIED_ACTIVE`). |
| `purchase_orders`, `purchase_order_lines` | **Reused + Minor Additive Columns** | Supports Service POs and Mixed Goods+Services POs via `order_category` and `line_type` without breaking existing Goods POs. |
| `supplier_invoices`, `supplier_invoice_lines`, `payment_references` | **Reused + Minor Additive Columns** | Unified `INVOICE`/`CREDIT_NOTE`/`DEBIT_NOTE` sign semantics, `charge_type='SERVICE'` (already present!), nullable `purchase_order_id` (already supports non-PO recurring AMC/retainer invoices!), duplicate fingerprinting, and payment tracking. |
| `documents`, `supplier_email_messages`, `email_attachments` | **Reused + Additive Native FKs** | Stores signed completion certificates, timesheet PDFs, SLA reports, SOWs, and supplier dispute emails with SHA-256 provenance and zero polymorphic columns. |
| `source_systems`, `external_master_mappings`, `ingestion_batches`, `source_sync_checkpoints`, `ingestion_events`, `quarantined_records` | **Reused + Enum Extensions** | Identical event envelope (`1.0`), `trg_ingestion_events_immutable`, idempotency, conflict `409`, quarantine & replay, and tenant-scoped worker claiming. |
| `correlation_links` + `correlation.py` | **Reused + Allowlist Extension** | Same 6-point protocol, tenant RLS proof, anchor coherence, `AI_PROPOSED` verification gate, and orphan integrity scanner. |
| `assurance_runs`, `assurance_checks`, `financial_calculator.py`, `payment_reconciliation.py`, `result_repository.py` | **Reused + Additive Scope/FKs** | Shared deterministic trace collector, fingerprint idempotency, Decimal rounding, payment reconciliation, and run/check persistence. |
| `assurance_cases`, `evidence_items`, `recovery_claims`, `approval_workflows`, `audit_logs`, `fsm.py` | **Reused + Additive Evidence FKs** | Single 10-state Case FSM, single SoD approval workflow, `recovery_claims` (already supports `SLA Service Credit`), and immutable audit trail. |

---

## 4. Services Domain & Terminology

### 4.1 Target Manufacturing Enterprise Service Scenarios

The canonical model must faithfully represent all 10 realistic manufacturing service categories without hardcoding maintenance-only assumptions:

| Service Category | Typical Contract / Billing Model | Primary Source Systems | Authoritative Proof of Performance | Key Assurance Risks |
|---|---|---|---|---|
| **1. Equipment & Preventive Maintenance (CNC, Robotics, HVAC)** | T&M Rate Card + Emergency SLA, or Fixed Monthly PM | CMMS/EAM (SAP PM, IBM Maximo, Infor EAM), ERP AP | Completed Work Order, Technician Timesheet, Plant Engineer Sign-off / SES, Incident Timestamps | Unapproved overtime rates, missed P1 response SLA credits, missing sign-off, repeat failures billed as new WOs |
| **2. Annual Maintenance Contracts (AMC)** | Recurring Fixed Fee (Monthly/Quarterly) + Covered Spares/Visits | CLM, CMMS, ERP AP | Preventive Visit Completion Rate (PM %), Asset Availability %, Periodic SES | Full retainer billed despite skipped PM visits or unexcused uptime breach; out-of-scope double-billing for covered tasks |
| **3. Facility Management** | Fixed Monthly Fee + Variable Ad-Hoc Work Orders | IWMS/CMMS (Planon, Archibus, ServiceNow), ERP | Monthly Service Entry Sheet, KPI/SLA Scorecard, Ad-Hoc WO Sign-offs | Double-billing included tasks as ad-hoc extras; uncredited KPI shortfalls |
| **4. Industrial Cleaning & Waste Disposal** | Fixed Schedule / Per-Zone / Per-Haul Unit Rate | CMMS/Facility Portal, DMS (Manifests), ERP | Completed Schedule Logs, Signed Service Entry Sheet, Regulatory Disposal Manifests | Skipped shifts billed at 100%; missing hazardous-waste manifest compliance evidence |
| **5. Plant Security Services** | Per-Post / Per-Guard-Hour Rate Card | Workforce Management (WFM), Access Logs, ERP | Verified Shift Timesheets / Guard Rosters, Site Supervisor Acceptance | Ghost hours, unfilled post coverage SLA breaches, unauthorized holiday/overtime multipliers |
| **6. IT Infrastructure & Managed Services (OT/IT)** | Monthly Managed Retainer + Tiered SLA Credits | ITSM (ServiceNow, Jira SM), Monitoring Tools, ERP | Ticket Resolution Logs, Uptime/Availability Telemetry, Monthly SLA Report & SES | P1/P2 resolution SLA breaches without automatic credit note; seat-count drift |
| **7. Equipment Installation & Commissioning** | Milestone / Deliverable Fixed Price (e.g., 30/40/30%) | ERP Project Systems, DMS, Engineering Sign-off | Signed Factory Acceptance Test (FAT) / Site Acceptance Test (SAT) Certificates, Milestone Acceptance | Premature milestone invoicing prior to signed SAT; unapproved change orders |
| **8. Engineering & Technical Consulting** | Time & Materials (Role-Tier Rate Card) with NTE Cap | PSA/Timesheet System, ERP, DMS | Approved Consultant Timesheets, Deliverable Sign-off, SES | Senior-rate billing for junior personnel (role substitution), exceeding Not-to-Exceed (NTE) cap, unapproved expenses |
| **9. Transportation & Logistics Services** | Per-Lane / Per-Load / Per-Ton-Km Rate Card + Accessorials | TMS (SAP TM, Oracle OTM), WMS, ERP AP | Proof of Delivery (POD), Freight Audit / SES, On-Time Arrival Logs | Uncontracted detention/demurrage/fuel surcharges, duplicate freight bills, missed OTIF SLA |
| **10. Contract Workforce & Manpower** | Hourly/Daily Role Rate Card + Statutory Compliance | VMS/WFM (SAP Fieldglass, Beeline), ERP | Approved Worker Timesheets / Badge Logs, Shift Manager SES | Exceeding contracted markup/rate, overlapping shift double-billing, unapproved overtime |

### 4.2 Canonical Services Terminology

- **Service Rate Card (`service_rate_cards`):** Contractual unit/hourly/daily/fixed pricing schedule tied to a contract version, role/skill tier or service code, billing unit, overtime multiplier, and effective window.
- **Service Work Order (`service_work_orders`):** Operational authorization to perform a discrete or recurring service at a plant/asset/location. May reference a Service PO or stand under a recurring AMC/retainer contract.
- **Service Entry Sheet (`service_entry_sheets` + `service_entry_lines`):** The services equivalent of a verified receipt/acceptance — formally records performed service quantities, accepted vs. rejected portions, completion certificate reference, and buyer/engineer sign-off (mirrors SAP ML81N SES / Oracle Receipt for Services).
- **Service Milestone (`service_milestones`):** Contractual deliverable gate (e.g., FAT, Installation Complete, SAT) authorizing fixed-fee or percentage-of-contract billing only upon formal acceptance.
- **Service Timesheet (`service_timesheets`):** Granular labor/workforce time log supporting T&M, security, consulting, and maintenance billing.
- **Service Incident (`service_incidents`):** Time-stamped operational outage, breakdown, or service failure event tracking response, resolution, downtime, attribution, and repeat-failure lineage.
- **SLA Definition (`service_sla_definitions`) & SLA Measurement (`service_sla_measurements`):** Separation of contractual SLA rules/credit formulas from observed period/incident performance metrics.

---

## 5. Candidate Canonical Entity Inventory

### 5.1 Evaluation of All 17 Prompt Candidate Concepts

| # | Candidate Concept | Decision | Architectural Disposition |
|---|---|---|---|
| 1 | Service contracts & obligations | **REUSE EXISTING** | Existing `contracts`, `contract_versions`, `obligations` already model service contracts (`SLA-2026-0118`). Augment with typed `service_rate_cards` and `service_sla_definitions`. |
| 2 | Service purchase orders & lines | **REUSE + EXTEND** | Extend existing `purchase_orders` (`order_category`) and `purchase_order_lines` (`line_type`, `billing_model`, `service_code`). Supports mixed Goods+Services POs natively. |
| 3 | Service rate cards | **NEW TABLE (`service_rate_cards`)** | Required for deterministic Decimal rate-card, role-tier, overtime, and NTE verification (replaces untyped JSONB/free-text summaries). |
| 4 | Service-level agreements (SLAs) | **NEW TABLE (`service_sla_definitions`)** | Required for typed target operators, measurement windows, credit formulas, and caps. |
| 5 | Service schedules & work orders | **NEW TABLE (`service_work_orders`)** | Core operational unit linking contract/PO/plant/asset, scheduled vs. actual dates, billing model, and repeat-visit parent lineage. |
| 6 | Service visits & execution records | **FOLDED** | Represented by `service_work_orders` (with `parent_work_order_id` for repeat visits/rework) + `service_timesheets` (daily visit/shift logs). Avoids redundant table. |
| 7 | Service entry sheets | **NEW TABLES (`service_entry_sheets`, `service_entry_lines`)** | Authoritative ERP/CMMS service delivery & acceptance ledger with line-level performed/accepted/rejected quantities and revision lineage (`supersedes_ses_id`). |
| 8 | Service completion certificates | **REUSE `documents` + FK** | Stored in `documents` (`category='Service Completion Certificate'`) with SHA-256 digest and referenced by `service_entry_sheets.completion_certificate_doc_id`. |
| 9 | Service acceptance & rejection records | **FOLDED INTO SES & MILESTONES** | Modeled directly on `service_entry_sheets`, `service_entry_lines`, and `service_milestones` with `accepted_by_name`, `accepted_at`, `rejection_reason`, and supersession lineage — identical to `quality_inspections`. |
| 10 | Service milestones & deliverables | **NEW TABLE (`service_milestones`)** | Required for installation/commissioning/consulting deliverable gating and percentage/fixed-price billing verification. |
| 11 | Timesheets & workforce records | **NEW TABLE (`service_timesheets`)** | Required for T&M, maintenance, security, consulting, and manpower hours/overtime/overlap validation. |
| 12 | Service incidents & downtime | **NEW TABLE (`service_incidents`)** | Required for response/resolution SLA clocks, excused vs. supplier-attributable downtime, and repeat-incident detection. |
| 13 | SLA measurement periods & performance records | **NEW TABLE (`service_sla_measurements`)** | Required to record period-level (monthly/quarterly) or incident-level measured SLA values against `service_sla_definitions` with dispute/waiver/supersession support. |
| 14 | Maintenance records | **FOLDED** | Covered by `service_work_orders` (`asset_tag`, `work_order_type`) + `service_incidents` + attached `documents`. |
| 15 | Service invoices & lines | **REUSE + EXTEND** | Existing `supplier_invoices` + `supplier_invoice_lines` (already has `charge_type='SERVICE'` and nullable `purchase_order_id`). Add nullable composite FKs to `service_work_orders`, `service_entry_sheets`, `service_entry_lines`, `service_milestones`, `service_rate_cards`. |
| 16 | Service credits, penalties & debit/credit notes | **REUSE EXISTING** | Actual vendor credit/debit notes live in `supplier_invoices` (`CREDIT_NOTE`/`DEBIT_NOTE`); calculated SLA credit recommendations live in `assurance_runs`/`assurance_checks`; approved claims live in `recovery_claims` (`mechanism='SLA Service Credit'`). |
| 17 | Service payments & supporting documents | **REUSE EXISTING** | `payment_references` (payments), `documents` (certificates/manifests/SOWs), `supplier_email_messages` (communications). |

### 5.2 Detailed Specification of the 9 New Canonical Tables

All 9 tables enforce:
- `id UUID PRIMARY KEY DEFAULT gen_random_uuid()`
- `organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT`
- `UNIQUE (organization_id, id)` to enable composite tenant-scoped FKs from child tables
- PostgreSQL `ENABLE ROW LEVEL SECURITY` + `FORCE ROW LEVEL SECURITY` using the exact existing `tenant_isolation_policy` (`app.rls_bypass = 'on' OR organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid`)
- `NUMERIC(18, 4)` for all monetary and quantity fields, `NUMERIC(18, 6)` for UOM conversion factors, and `ISO_4217_CURRENCY_CODES` CHECK on every `currency` column.

#### Table 1: `service_rate_cards`
1. **Business Purpose:** Authoritative structured pricing schedule for contracted services (hourly/daily role rates, per-visit/per-zone/per-load unit rates, fixed monthly retainers, overtime multipliers, and NTE caps).
2. **Primary Key & Tenant Ownership:** `id UUID PK`, `organization_id UUID NOT NULL` (RLS-enforced).
3. **Relationships & Cardinality:** Many-to-1 with `contracts` (`NOT NULL`), Many-to-1 with `contract_versions` (`NULLABLE`), Many-to-1 with `source_systems` (`NULLABLE` — CLM/ERP synced or verified from contract extraction). Referenced by `service_entry_lines.rate_card_id` and `supplier_invoice_lines.rate_card_id`.
4. **Source-System Ownership:** CLM / ERP Contract Master (authoritative); verified in SCC against executed contract document.
5. **Authority Classification:** **Authoritative** contractual pricing baseline once `activation_state = 'VERIFIED_ACTIVE'`.
6. **Exact Proposed Fields:**
   - `id`, `organization_id`, `contract_id` (NOT NULL), `contract_version_id` (NULL), `source_system_id` (NULL), `external_record_id` (VARCHAR 160 NULL)
   - `rate_card_code` (VARCHAR 64 NOT NULL), `service_code` (VARCHAR 100 NOT NULL), `service_category` (VARCHAR 64 NOT NULL), `description` (VARCHAR 255 NOT NULL)
   - `role_or_skill_tier` (VARCHAR 100 NULL), `billing_unit` (VARCHAR 32 NOT NULL — e.g., `HR`, `DAY`, `VISIT`, `MONTH`, `MILESTONE`, `LOAD`, `SQM`)
   - `source_currency` (VARCHAR 8 NOT NULL), `currency` (VARCHAR 8 NOT NULL, ISO-4217 CHECK)
   - `contracted_rate` (NUMERIC(18,4) NOT NULL, `>= 0`), `overtime_multiplier` (NUMERIC(8,4) NOT NULL DEFAULT `1.0000`, `>= 1`), `weekend_holiday_multiplier` (NUMERIC(8,4) NOT NULL DEFAULT `1.0000`, `>= 1`)
   - `max_tolerance_pct` (NUMERIC(7,4) NOT NULL DEFAULT `0.0000`, `>= 0 AND <= 100`), `nte_cap_amount` (NUMERIC(18,4) NULL, `>= 0`)
   - `effective_from` (DATE NOT NULL), `effective_to` (DATE NULL, CHECK `effective_to IS NULL OR effective_to >= effective_from`)
   - `activation_state` (VARCHAR 32 NOT NULL DEFAULT `'DRAFT_AI_EXTRACTED'`, CHECK IN `('DRAFT_AI_EXTRACTED', 'VERIFIED_ACTIVE', 'SUPERSEDED', 'INACTIVE')`)
   - `verified_by_id` (UUID NULL composite FK -> `users`), `verified_at` (TIMESTAMPTZ NULL), `raw_metadata` (JSONB NOT NULL DEFAULT `'{}'`), `created_at`, `updated_at`
7. **Constraints, Indexes & Uniqueness:**
   - `UNIQUE (organization_id, id)`
   - `UNIQUE (organization_id, contract_id, rate_card_code, effective_from)`
   - Partial unique `UNIQUE (organization_id, source_system_id, external_record_id) WHERE source_system_id IS NOT NULL AND external_record_id IS NOT NULL`
   - Index `ix_svc_rate_cards_org_contract_code (organization_id, contract_id, service_code, effective_from)`

#### Table 2: `service_sla_definitions`
1. **Business Purpose:** Typed, machine-evaluable SLA thresholds and contractual service credit formulas governing a service contract.
2. **Primary Key & Tenant Ownership:** `id UUID PK`, `organization_id UUID NOT NULL` (RLS-enforced).
3. **Relationships & Cardinality:** Many-to-1 with `contracts` (`NOT NULL`), Many-to-1 with `contract_versions` (`NULLABLE`), Many-to-1 with `obligations` (`NULLABLE`). Referenced by `service_sla_measurements.sla_definition_id`.
4. **Source-System Ownership:** CLM / Contract Master (authoritative); verified in SCC.
5. **Authority Classification:** **Authoritative** contractual SLA baseline once `activation_state = 'VERIFIED_ACTIVE'`.
6. **Exact Proposed Fields:**
   - `id`, `organization_id`, `contract_id` (NOT NULL), `contract_version_id` (NULL), `obligation_id` (NULL)
   - `sla_code` (VARCHAR 64 NOT NULL), `metric_name` (VARCHAR 200 NOT NULL)
   - `metric_type` (VARCHAR 48 NOT NULL, CHECK IN `('RESPONSE_TIME_HOURS', 'RESOLUTION_TIME_HOURS', 'AVAILABILITY_PCT', 'PM_COMPLETION_PCT', 'ON_TIME_ARRIVAL_PCT', 'DEFECT_REWORK_RATE_PCT', 'HEADCOUNT_FILL_PCT', 'MILESTONE_ON_TIME')`)
   - `severity_scope` (VARCHAR 24 NOT NULL DEFAULT `'ALL'`, CHECK IN `('ALL', 'P1_CRITICAL', 'P2_HIGH', 'P3_MEDIUM', 'P4_LOW')`)
   - `comparison_operator` (VARCHAR 8 NOT NULL, CHECK IN `('LTE', 'GTE', 'LT', 'GT', 'EQ')`)
   - `target_value` (NUMERIC(18,4) NOT NULL), `measurement_unit` (VARCHAR 32 NOT NULL — `HOURS`, `MINUTES`, `PCT`, `COUNT`, `DAYS`)
   - `measurement_window` (VARCHAR 24 NOT NULL, CHECK IN `('PER_INCIDENT', 'PER_WORK_ORDER', 'MONTHLY', 'QUARTERLY', 'ANNUAL')`)
   - `penalty_model` (VARCHAR 32 NOT NULL DEFAULT `'NONE'`, CHECK IN `('NONE', 'FIXED_AMOUNT', 'PCT_OF_PERIOD_FEE', 'PCT_OF_WORK_ORDER', 'TIERED_SCHEDULE')`)
   - `credit_rate_pct` (NUMERIC(7,4) NULL, `>= 0 AND <= 100`), `fixed_credit_amount` (NUMERIC(18,4) NULL, `>= 0`), `currency` (VARCHAR 8 NOT NULL DEFAULT `'USD'`, ISO-4217 CHECK)
   - `max_credit_cap_pct` (NUMERIC(7,4) NULL, `>= 0 AND <= 100`), `grace_breaches_allowed` (INTEGER NOT NULL DEFAULT `0`, `>= 0`)
   - `tiered_credit_schedule` (JSONB NOT NULL DEFAULT `'[]'`) *(deterministic ordered threshold bands validated as Decimal strings in Python)*
   - `effective_from` (DATE NOT NULL), `effective_to` (DATE NULL), `activation_state` (VARCHAR 32 NOT NULL DEFAULT `'DRAFT_AI_EXTRACTED'`), `verified_by_id` (UUID NULL), `verified_at` (TIMESTAMPTZ NULL), `created_at`, `updated_at`
7. **Constraints, Indexes & Uniqueness:**
   - `UNIQUE (organization_id, id)`, `UNIQUE (organization_id, contract_id, sla_code, effective_from)`
   - Index `ix_svc_sla_defs_org_contract (organization_id, contract_id, activation_state)`

#### Table 3: `service_work_orders`
1. **Business Purpose:** Canonical operational service order/ticket representing scheduled or reactive service work across CMMS, EAM, ITSM, IWMS, TMS, or ERP.
2. **Primary Key & Tenant Ownership:** `id UUID PK`, `organization_id UUID NOT NULL` (RLS-enforced).
3. **Relationships & Cardinality:** Many-to-1 with `suppliers` (`NOT NULL`), `source_systems` (`NOT NULL`), `contracts` (`NULLABLE`), `purchase_orders` (`NULLABLE` — supports non-PO recurring AMC/retainer WOs), `purchase_order_lines` (`NULLABLE`), `plants` (`NULLABLE`), `ingestion_events` (`NULLABLE`), and self-FK `parent_work_order_id` (`NULLABLE`, `parent_work_order_id <> id`) for repeat visits/rework.
4. **Source-System Ownership:** CMMS / EAM / ITSM / ERP (authoritative). SCC stores normalized read-only replica + provenance.
5. **Authority Classification:** **Authoritative (Source-Owned)** operational execution record.
6. **Exact Proposed Fields:**
   - `id`, `organization_id`, `supplier_id` (NOT NULL), `contract_id` (NULL), `purchase_order_id` (NULL), `purchase_order_line_id` (NULL), `plant_id` (NULL), `parent_work_order_id` (NULL), `source_system_id` (NOT NULL), `ingested_event_id` (NULL)
   - `external_record_id` (VARCHAR 160 NOT NULL), `external_version` (VARCHAR 64 NULL), `work_order_number` (VARCHAR 100 NOT NULL)
   - `service_category` (VARCHAR 64 NOT NULL — e.g., `EQUIPMENT_MAINTENANCE`, `FACILITY_MANAGEMENT`, `INDUSTRIAL_CLEANING`, `SECURITY`, `IT_MANAGED`, `INSTALLATION_COMMISSIONING`, `ENGINEERING_CONSULTING`, `LOGISTICS`, `AMC`, `MANPOWER`)
   - `work_order_type` (VARCHAR 32 NOT NULL, CHECK IN `('PREVENTIVE', 'CORRECTIVE', 'EMERGENCY', 'INSTALLATION', 'MANAGED_RECURRING', 'MILESTONE_PROJECT', 'MANPOWER', 'LOGISTICS')`)
   - `billing_model` (VARCHAR 32 NOT NULL, CHECK IN `('FIXED_FEE', 'TIME_AND_MATERIALS', 'MILESTONE', 'RECURRING_AMC', 'UNIT_RATE')`)
   - `priority` (VARCHAR 24 NOT NULL DEFAULT `'P3_MEDIUM'`, CHECK IN `('P1_CRITICAL', 'P2_HIGH', 'P3_MEDIUM', 'P4_LOW')`)
   - `asset_tag` (VARCHAR 120 NULL), `service_location` (VARCHAR 200 NULL), `service_scope` (TEXT NOT NULL)
   - `scheduled_start_at` (TIMESTAMPTZ NULL), `scheduled_end_at` (TIMESTAMPTZ NULL), `actual_start_at` (TIMESTAMPTZ NULL), `actual_completed_at` (TIMESTAMPTZ NULL)
   - `source_currency` (VARCHAR 8 NOT NULL DEFAULT `'USD'`), `currency` (VARCHAR 8 NOT NULL DEFAULT `'USD'`, ISO-4217 CHECK)
   - `estimated_amount` (NUMERIC(18,4) NULL, `>= 0`), `is_rework` (BOOLEAN NOT NULL DEFAULT `false`), `work_order_status` (VARCHAR 32 NOT NULL, CHECK IN `('SCHEDULED', 'DISPATCHED', 'IN_PROGRESS', 'PARTIALLY_COMPLETED', 'COMPLETED', 'ACCEPTED', 'REJECTED', 'CANCELLED')`)
   - `source_updated_at`, `first_seen_at`, `last_synced_at`, `raw_metadata`
7. **Constraints, Indexes & Uniqueness:**
   - `UNIQUE (organization_id, id)`, `UNIQUE (organization_id, source_system_id, external_record_id)`, `UNIQUE (organization_id, work_order_number)`
   - `CHECK (parent_work_order_id IS NULL OR parent_work_order_id <> id)`
   - Indexes: `ix_svc_wo_org_supplier_status`, `ix_svc_wo_org_contract`, `ix_svc_wo_org_po`, `ix_svc_wo_org_asset (organization_id, asset_tag)`

#### Table 4: `service_entry_sheets`
1. **Business Purpose:** Canonical Service Entry Sheet / Service Completion & Acceptance header (SAP SES / Oracle Service Receipt / CMMS Sign-Off). Acts as the authoritative buyer acceptance gate prior to invoice payment.
2. **Primary Key & Tenant Ownership:** `id UUID PK`, `organization_id UUID NOT NULL` (RLS-enforced).
3. **Relationships & Cardinality:** Many-to-1 with `suppliers` (`NOT NULL`), `source_systems` (`NOT NULL`), `contracts` (`NULLABLE`), `purchase_orders` (`NULLABLE`), `service_work_orders` (`NULLABLE`), `plants` (`NULLABLE`), `documents` (`completion_certificate_doc_id` NULLABLE), self-FK `supersedes_ses_id` (`NULLABLE`), `ingestion_events` (`NULLABLE`). 1-to-Many with `service_entry_lines`.
4. **Source-System Ownership:** ERP / CMMS / Procurement Portal (authoritative).
5. **Authority Classification:** **Authoritative (Source-Owned)** service acceptance record.
6. **Exact Proposed Fields:**
   - `id`, `organization_id`, `supplier_id` (NOT NULL), `contract_id` (NULL), `purchase_order_id` (NULL), `work_order_id` (NULL), `plant_id` (NULL), `completion_certificate_doc_id` (NULL), `supersedes_ses_id` (NULL), `source_system_id` (NOT NULL), `ingested_event_id` (NULL)
   - `external_record_id` (VARCHAR 160 NOT NULL), `external_version` (VARCHAR 64 NULL), `ses_number` (VARCHAR 100 NOT NULL)
   - `service_period_start` (DATE NOT NULL), `service_period_end` (DATE NOT NULL, CHECK `service_period_end >= service_period_start`)
   - `acceptance_status` (VARCHAR 32 NOT NULL, CHECK IN `('SUBMITTED', 'PENDING_ACCEPTANCE', 'PARTIALLY_ACCEPTED', 'ACCEPTED', 'REJECTED', 'REVERSED', 'SUPERSEDED')`)
   - `source_currency` (VARCHAR 8 NOT NULL DEFAULT `'USD'`), `currency` (VARCHAR 8 NOT NULL DEFAULT `'USD'`, ISO-4217 CHECK)
   - `source_performed_amount` (NUMERIC(18,4) NOT NULL, `>= 0`), `source_accepted_amount` (NUMERIC(18,4) NOT NULL DEFAULT `0.0000`, `>= 0`), `source_rejected_amount` (NUMERIC(18,4) NOT NULL DEFAULT `0.0000`, `>= 0`)
   - `accepted_by_name` (VARCHAR 200 NULL), `accepted_at` (TIMESTAMPTZ NULL), `rejection_reason` (TEXT NULL), `is_latest` (BOOLEAN NOT NULL DEFAULT `true`)
   - `source_updated_at`, `first_seen_at`, `last_synced_at`, `raw_metadata`
7. **Constraints, Indexes & Uniqueness:**
   - `UNIQUE (organization_id, id)`, `UNIQUE (organization_id, source_system_id, external_record_id)`, `UNIQUE (organization_id, ses_number)`
   - `CHECK (supersedes_ses_id IS NULL OR supersedes_ses_id <> id)`
   - `CHECK (acceptance_status <> 'ACCEPTED' OR accepted_at IS NOT NULL)` *(enforces signed acceptance timestamp on accepted SES)*
   - Indexes: `ix_svc_ses_org_wo (organization_id, work_order_id, is_latest)`, `ix_svc_ses_org_po (organization_id, purchase_order_id, is_latest)`, `ix_svc_ses_org_contract_period (organization_id, contract_id, service_period_start, service_period_end)`

#### Table 5: `service_entry_lines`
1. **Business Purpose:** Line-item granularity for `service_entry_sheets`, enabling exact unit/rate/accepted-quantity/rejected-quantity matching per role tier, service code, or milestone (eliminates header-level allocation ambiguity).
2. **Primary Key & Tenant Ownership:** `id UUID PK`, `organization_id UUID NOT NULL` (RLS-enforced).
3. **Relationships & Cardinality:** Many-to-1 with `service_entry_sheets` (`NOT NULL`, `ON DELETE CASCADE`), `purchase_order_lines` (`NULLABLE`), `service_rate_cards` (`NULLABLE`), `service_milestones` (`NULLABLE`).
4. **Source-System Ownership:** ERP / CMMS (authoritative).
5. **Authority Classification:** **Authoritative (Source-Owned)**.
6. **Exact Proposed Fields:**
   - `id`, `organization_id`, `service_entry_sheet_id` (NOT NULL), `purchase_order_line_id` (NULL), `rate_card_id` (NULL), `milestone_id` (NULL)
   - `line_number` (INTEGER NOT NULL), `external_line_id` (VARCHAR 120 NULL), `service_code` (VARCHAR 100 NOT NULL), `role_or_skill_tier` (VARCHAR 100 NULL), `description` (VARCHAR 255 NOT NULL)
   - `source_uom` (VARCHAR 32 NOT NULL DEFAULT `'HR'`), `uom` (VARCHAR 32 NOT NULL DEFAULT `'HR'`), `uom_conversion_factor` (NUMERIC(18,6) NOT NULL DEFAULT `1.000000`, `> 0`)
   - `performed_qty` (NUMERIC(18,4) NOT NULL, `> 0`), `accepted_qty` (NUMERIC(18,4) NOT NULL DEFAULT `0.0000`, `>= 0`), `rejected_qty` (NUMERIC(18,4) NOT NULL DEFAULT `0.0000`, `>= 0`)
   - `source_unit_rate` (NUMERIC(18,4) NOT NULL, `>= 0`), `source_line_amount` (NUMERIC(18,4) NOT NULL, `>= 0`), `currency` (VARCHAR 8 NOT NULL DEFAULT `'USD'`, ISO-4217 CHECK), `raw_metadata`
7. **Constraints, Indexes & Uniqueness:**
   - `UNIQUE (organization_id, id)`, `UNIQUE (organization_id, service_entry_sheet_id, line_number)`
   - `CHECK (accepted_qty + rejected_qty <= performed_qty)` *(strict disjoint bound matching `quality_inspections`)*
   - Index `ix_svc_ses_lines_org_po_line`, `ix_svc_ses_lines_org_milestone`

#### Table 6: `service_milestones`
1. **Business Purpose:** Tracks contractual deliverable milestones (FAT, Installation, SAT, Go-Live, Phase Sign-off) for fixed-price installation, commissioning, and engineering consulting engagements.
2. **Primary Key & Tenant Ownership:** `id UUID PK`, `organization_id UUID NOT NULL` (RLS-enforced).
3. **Relationships & Cardinality:** Many-to-1 with `suppliers` (`NOT NULL`), `contracts` (`NOT NULL`), `source_systems` (`NOT NULL`), `purchase_orders` (`NULLABLE`), `purchase_order_lines` (`NULLABLE`), `service_work_orders` (`NULLABLE`), `documents` (`deliverable_doc_id` NULLABLE), `ingestion_events` (`NULLABLE`).
4. **Source-System Ownership:** ERP Project Systems / CLM / Engineering Portal (authoritative).
5. **Authority Classification:** **Authoritative (Source-Owned)** deliverable gate.
6. **Exact Proposed Fields:**
   - `id`, `organization_id`, `supplier_id` (NOT NULL), `contract_id` (NOT NULL), `purchase_order_id` (NULL), `purchase_order_line_id` (NULL), `work_order_id` (NULL), `deliverable_doc_id` (NULL), `source_system_id` (NOT NULL), `ingested_event_id` (NULL)
   - `external_record_id` (VARCHAR 160 NOT NULL), `external_version` (VARCHAR 64 NULL), `milestone_code` (VARCHAR 64 NOT NULL), `title` (VARCHAR 255 NOT NULL), `sequence_order` (INTEGER NOT NULL DEFAULT `1`)
   - `planned_due_date` (DATE NOT NULL), `actual_delivered_date` (DATE NULL), `weight_pct` (NUMERIC(7,4) NULL, `>= 0 AND <= 100`)
   - `source_currency` (VARCHAR 8 NOT NULL DEFAULT `'USD'`), `currency` (VARCHAR 8 NOT NULL DEFAULT `'USD'`, ISO-4217 CHECK), `planned_amount` (NUMERIC(18,4) NOT NULL, `>= 0`)
   - `milestone_status` (VARCHAR 32 NOT NULL, CHECK IN `('PLANNED', 'IN_PROGRESS', 'SUBMITTED', 'ACCEPTED', 'REJECTED', 'DELAYED', 'WAIVED')`)
   - `accepted_by_name` (VARCHAR 200 NULL), `accepted_at` (TIMESTAMPTZ NULL), `rejection_reason` (TEXT NULL)
   - `source_updated_at`, `first_seen_at`, `last_synced_at`, `raw_metadata`
7. **Constraints, Indexes & Uniqueness:**
   - `UNIQUE (organization_id, id)`, `UNIQUE (organization_id, source_system_id, external_record_id)`, `UNIQUE (organization_id, contract_id, milestone_code)`
   - Index `ix_svc_milestones_org_contract_status`

#### Table 7: `service_timesheets`
1. **Business Purpose:** Granular workforce, technician, guard, or consultant time logs enabling deterministic verification of billable vs. approved hours, overtime multipliers, role-tier alignment, and duplicate overlapping shift claims.
2. **Primary Key & Tenant Ownership:** `id UUID PK`, `organization_id UUID NOT NULL` (RLS-enforced).
3. **Relationships & Cardinality:** Many-to-1 with `suppliers` (`NOT NULL`), `source_systems` (`NOT NULL`), `contracts` (`NULLABLE`), `purchase_orders` (`NULLABLE`), `service_work_orders` (`NULLABLE`), `service_entry_sheets` (`NULLABLE`), `plants` (`NULLABLE`), `ingestion_events` (`NULLABLE`).
4. **Source-System Ownership:** WFM / VMS / CMMS / PSA Timesheet System (authoritative).
5. **Authority Classification:** **Evidence & Operational Source** (verified approved hours feed deterministic T&M reconciliation).
6. **Exact Proposed Fields:**
   - `id`, `organization_id`, `supplier_id` (NOT NULL), `contract_id` (NULL), `purchase_order_id` (NULL), `work_order_id` (NULL), `service_entry_sheet_id` (NULL), `plant_id` (NULL), `source_system_id` (NOT NULL), `ingested_event_id` (NULL)
   - `external_record_id` (VARCHAR 160 NOT NULL), `external_version` (VARCHAR 64 NULL), `timesheet_ref` (VARCHAR 100 NOT NULL)
   - `worker_external_id` (VARCHAR 100 NOT NULL), `worker_role_tier` (VARCHAR 100 NOT NULL), `work_date` (DATE NOT NULL)
   - `shift_start_at` (TIMESTAMPTZ NULL), `shift_end_at` (TIMESTAMPTZ NULL)
   - `regular_hours` (NUMERIC(10,4) NOT NULL DEFAULT `0.0000`, `>= 0`), `overtime_hours` (NUMERIC(10,4) NOT NULL DEFAULT `0.0000`, `>= 0`), `holiday_hours` (NUMERIC(10,4) NOT NULL DEFAULT `0.0000`, `>= 0`), `approved_hours` (NUMERIC(10,4) NOT NULL DEFAULT `0.0000`, `>= 0`)
   - `approval_status` (VARCHAR 32 NOT NULL, CHECK IN `('SUBMITTED', 'APPROVED', 'REJECTED', 'DISPUTED', 'SUPERSEDED')`)
   - `approved_by_name` (VARCHAR 200 NULL), `approved_at` (TIMESTAMPTZ NULL), `attendance_evidence_verified` (BOOLEAN NOT NULL DEFAULT `false`)
   - `source_updated_at`, `first_seen_at`, `last_synced_at`, `raw_metadata`
7. **Constraints, Indexes & Uniqueness:**
   - `UNIQUE (organization_id, id)`, `UNIQUE (organization_id, source_system_id, external_record_id)`
   - `CHECK (approved_hours <= (regular_hours + overtime_hours + holiday_hours))`
   - `CHECK ((regular_hours + overtime_hours + holiday_hours) <= 24.0000)` *(single daily shift sanity bound)*
   - Index `ix_svc_ts_org_worker_date (organization_id, supplier_id, worker_external_id, work_date)` *(fast overlap/duplicate-shift detection)*, `ix_svc_ts_org_wo`, `ix_svc_ts_org_ses`

#### Table 8: `service_incidents`
1. **Business Purpose:** Canonical outage, equipment breakdown, or service failure event recording SLA response/resolution timestamps, total vs. excused downtime, attribution, and repeat-incident chains.
2. **Primary Key & Tenant Ownership:** `id UUID PK`, `organization_id UUID NOT NULL` (RLS-enforced).
3. **Relationships & Cardinality:** Many-to-1 with `suppliers` (`NOT NULL`), `source_systems` (`NOT NULL`), `contracts` (`NULLABLE`), `service_work_orders` (`NULLABLE`), `plants` (`NULLABLE`), self-FK `repeat_of_incident_id` (`NULLABLE`), `ingestion_events` (`NULLABLE`).
4. **Source-System Ownership:** ITSM / CMMS / SCADA-EAM (authoritative).
5. **Authority Classification:** **Authoritative (Source-Owned)** operational event evidence.
6. **Exact Proposed Fields:**
   - `id`, `organization_id`, `supplier_id` (NOT NULL), `contract_id` (NULL), `work_order_id` (NULL), `plant_id` (NULL), `repeat_of_incident_id` (NULL), `source_system_id` (NOT NULL), `ingested_event_id` (NULL)
   - `external_record_id` (VARCHAR 160 NOT NULL), `external_version` (VARCHAR 64 NULL), `incident_number` (VARCHAR 100 NOT NULL)
   - `asset_tag` (VARCHAR 120 NULL), `severity` (VARCHAR 24 NOT NULL, CHECK IN `('P1_CRITICAL', 'P2_HIGH', 'P3_MEDIUM', 'P4_LOW')`)
   - `reported_at` (TIMESTAMPTZ NOT NULL), `acknowledged_at` (TIMESTAMPTZ NULL), `responded_at` (TIMESTAMPTZ NULL), `resolved_at` (TIMESTAMPTZ NULL)
   - `downtime_minutes` (NUMERIC(14,4) NOT NULL DEFAULT `0.0000`, `>= 0`), `excused_downtime_minutes` (NUMERIC(14,4) NOT NULL DEFAULT `0.0000`, `>= 0`)
   - `fault_attribution` (VARCHAR 32 NOT NULL DEFAULT `'UNASSIGNED'`, CHECK IN `('SUPPLIER_ATTRIBUTABLE', 'CUSTOMER_ATTRIBUTABLE', 'THIRD_PARTY', 'FORCE_MAJEURE', 'UNASSIGNED')`)
   - `incident_status` (VARCHAR 32 NOT NULL, CHECK IN `('OPEN', 'RESPONDED', 'RESOLVED', 'CLOSED', 'CANCELLED')`)
   - `root_cause_summary` (TEXT NOT NULL DEFAULT `''`), `source_updated_at`, `first_seen_at`, `last_synced_at`, `raw_metadata`
7. **Constraints, Indexes & Uniqueness:**
   - `UNIQUE (organization_id, id)`, `UNIQUE (organization_id, source_system_id, external_record_id)`, `UNIQUE (organization_id, incident_number)`
   - `CHECK (excused_downtime_minutes <= downtime_minutes)`
   - `CHECK (repeat_of_incident_id IS NULL OR repeat_of_incident_id <> id)`
   - Indexes: `ix_svc_inc_org_contract_reported`, `ix_svc_inc_org_wo`, `ix_svc_inc_org_asset (organization_id, asset_tag, reported_at)`

#### Table 9: `service_sla_measurements`
1. **Business Purpose:** Period-scoped or incident-scoped observed SLA metric record evaluated deterministically against `service_sla_definitions`.
2. **Primary Key & Tenant Ownership:** `id UUID PK`, `organization_id UUID NOT NULL` (RLS-enforced).
3. **Relationships & Cardinality:** Many-to-1 with `suppliers` (`NOT NULL`), `contracts` (`NOT NULL`), `service_sla_definitions` (`NOT NULL`), `source_systems` (`NOT NULL`), `service_work_orders` (`NULLABLE`), `service_incidents` (`NULLABLE`), `plants` (`NULLABLE`), `documents` (`evidence_doc_id` NULLABLE), self-FK `supersedes_measurement_id` (`NULLABLE`), `ingestion_events` (`NULLABLE`).
4. **Source-System Ownership:** CMMS / ITSM / Monitoring Platform (when ingested) or Derived/Verified Snapshot in SCC with explicit `measurement_source` provenance.
5. **Authority Classification:** **Authoritative Observation** (subject to `measurement_status`: `EXCUSED`/`WAIVED`/`DISPUTED` never trigger automatic credit liability).
6. **Exact Proposed Fields:**
   - `id`, `organization_id`, `supplier_id` (NOT NULL), `contract_id` (NOT NULL), `sla_definition_id` (NOT NULL), `work_order_id` (NULL), `incident_id` (NULL), `plant_id` (NULL), `evidence_doc_id` (NULL), `supersedes_measurement_id` (NULL), `source_system_id` (NOT NULL), `ingested_event_id` (NULL)
   - `external_record_id` (VARCHAR 160 NOT NULL), `external_version` (VARCHAR 64 NULL), `measurement_code` (VARCHAR 100 NOT NULL)
   - `period_start` (DATE NOT NULL), `period_end` (DATE NOT NULL, CHECK `period_end >= period_start`)
   - `measured_value` (NUMERIC(18,4) NOT NULL), `measurement_unit` (VARCHAR 32 NOT NULL), `sample_size` (INTEGER NOT NULL DEFAULT `1`, `>= 0`)
   - `measurement_status` (VARCHAR 32 NOT NULL, CHECK IN `('MEASURED', 'DISPUTED', 'EXCUSED', 'WAIVED', 'SUPERSEDED')`)
   - `is_latest` (BOOLEAN NOT NULL DEFAULT `true`), `waiver_or_excuse_note` (TEXT NULL)
   - `source_updated_at`, `first_seen_at`, `last_synced_at`, `raw_metadata`
7. **Constraints, Indexes & Uniqueness:**
   - `UNIQUE (organization_id, id)`, `UNIQUE (organization_id, source_system_id, external_record_id)`
   - `CHECK (supersedes_measurement_id IS NULL OR supersedes_measurement_id <> id)`
   - Index `ix_svc_sla_meas_org_contract_period (organization_id, contract_id, sla_definition_id, period_start, period_end, is_latest)`

### 5.3 Additive Modifications to Existing Tables (Zero Breaking Changes)

| Existing Table | Exact Proposed Additive Fields / Constraint Updates | RLS / Migration Safety |
|---|---|---|
| `source_systems` | Update `ck_source_systems_domain_type` to `('ERP', 'QMS', 'EMAIL', 'DMS', 'CLM', 'WMS', 'CMMS', 'ITSM', 'EAM', 'WFM', 'TMS')`. | Existing RLS unchanged; backward-compatible widening. |
| `external_master_mappings` | Add `internal_service_code VARCHAR(100) NULL`; widen `ck_ext_master_map_entity_type` & `ck_ext_master_map_target_arc` to include `'SERVICE_CODE'`. | Existing RLS & arc integrity preserved. |
| `purchase_orders` | Add `order_category VARCHAR(16) NOT NULL DEFAULT 'GOODS'` with CHECK IN `('GOODS', 'SERVICE', 'MIXED')`. | Zero-downtime additive column with default `'GOODS'`. |
| `purchase_order_lines` | Add `line_type VARCHAR(16) NOT NULL DEFAULT 'GOODS'` (`'GOODS'`, `'SERVICE'`), `billing_model VARCHAR(32) NULL`, `service_code VARCHAR(100) NULL`. Keep `material_sku` intact (`NOT NULL`) so existing Goods code never breaks (for service lines, `material_sku` holds service catalog/activity code or mirrored `service_code`). | Zero regression to Goods POs/lines. |
| `supplier_invoices` | Add `invoice_domain VARCHAR(16) NOT NULL DEFAULT 'GOODS'` (`'GOODS'`, `'SERVICE'`, `'MIXED'`), `work_order_id UUID NULL`, `service_entry_sheet_id UUID NULL`, `service_period_start DATE NULL`, `service_period_end DATE NULL` + composite FKs to `service_work_orders` and `service_entry_sheets` (`ON DELETE RESTRICT`). | Nullable columns + default `'GOODS'`; preserves all Task 2C.3 Goods invoices. |
| `supplier_invoice_lines` | Add `service_entry_line_id UUID NULL`, `milestone_id UUID NULL`, `rate_card_id UUID NULL` + composite FKs (`ON DELETE RESTRICT`). *(Note: `charge_type = 'SERVICE'` ALREADY exists!)* | Nullable columns; zero impact on Goods invoice lines. |
| `documents` | Add nullable composite FKs: `work_order_id`, `service_entry_sheet_id`, `milestone_id`, `sla_measurement_id`. | Preserves zero-polymorphic native FK policy from Task 2A.1. |
| `supplier_email_messages` | Add nullable composite FK `work_order_id` -> `service_work_orders`. | Enables native email-to-WO correlation. |
| `evidence_items` | Add nullable composite FKs: `work_order_id`, `service_entry_sheet_id`, `service_entry_line_id`, `milestone_id`, `timesheet_id`, `incident_id`, `sla_measurement_id` + extend `ck_evidence_single_canonical_target` `num_nonnulls(...) <= 1`. | Preserves single-target arc integrity. |
| `correlation_links` | Add `anchor_work_order_id UUID NULL` (composite FK -> `service_work_orders`); widen `ck_corr_links_entity_types` (14 → 23 types), `ck_corr_links_relationship_type` (+`EXECUTES`, `CERTIFIES`, `ACCEPTS`, `MEASURES`, `LOGS_TIME`, `REPORTS_INCIDENT`, `TRIGGERS_CREDIT`), `ck_corr_links_match_method` (+`WO_NUMBER_MATCH`, `SES_NUMBER_MATCH`). | Existing 6-point validation protocol extended cleanly. |
| `assurance_runs` | Add `work_order_id UUID NULL`, `service_entry_sheet_id UUID NULL` (composite FKs); widen `ck_assurance_runs_scope` to include `'SERVICE_WORK_ORDER'`, `'SERVICE_ENTRY_SHEET'`, `'SERVICE_PERIOD'`, `'SERVICE_INVOICE'`. | Preserves all Goods `evaluation_scope` runs untouched. |

---

## 6. Recommended Goods & Services Architecture

### 6.1 Architectural Options Evaluation

| Dimension | Option A — Separate Goods & Services Domains | Option B — Fully Unified Universal Model | **Option C — Hybrid Architecture (RECOMMENDED)** |
|---|---|---|---|
| **Masters, Contracts, Invoices, Payments** | Duplicated across Goods & Services (`service_invoices`, `service_payments`, etc.) | Shared | **Shared** (`suppliers`, `contracts`, `purchase_orders`, `supplier_invoices`, `payment_references`, `documents`, `supplier_email_messages`) |
| **Operational Fulfillment Records** | Separate | Forced into generic `fulfillment_events` / `acceptance_records` | **Separate** — Goods keeps `goods_receipts` & `quality_inspections`; Services gets `service_work_orders`, `service_entry_sheets`, `service_milestones`, `service_timesheets`, `service_incidents`, `service_sla_measurements` |
| **Mixed Goods + Services POs & Invoices** | Broken — requires splitting one real ERP PO/invoice across two tables | Supported but requires complex sparse polymorphic tables | **Natively Supported** — one ERP PO/Invoice can carry `line_type='GOODS'` + `line_type='SERVICE'` lines cleanly |
| **Risk to Existing Goods Engine (Task 2C.3)** | Low, but doubles maintenance and breaks unified supplier/AP exposure views | **High** — forces rewriting working Goods tables and migrations | **Near Zero** — zero modification to Goods tables or Goods reconciliation logic |
| **Financial & Case Governance** | Fragmented AP/Recovery reporting | Complex conditional joins | **Unified** — single `assurance_runs`, `assurance_checks`, `assurance_cases`, `recovery_claims`, `approval_workflows`, `audit_logs` |

### 6.2 Decision Rationale

**Option C (Hybrid Architecture)** is unequivocally recommended because:
1. It mirrors how real manufacturing ERPs (SAP S/4HANA, Oracle Fusion, Coupa) structure procurement: **unified Supplier/Contract/PO/Invoice/Payment masters**, with **domain-distinct fulfillment systems** (WMS/QMS for Goods vs. CMMS/EAM/ITSM/WFM/SES for Services).
2. It honors Task 2A/2B's already-prepared hooks (`SourceSystem.domain_type` includes `'CMMS'`, `SupplierInvoiceLine.charge_type` includes `'SERVICE'`, `SupplierInvoice.purchase_order_id` is nullable, `AssuranceRun.business_module` and `AssuranceCase.business_module` already separate Goods vs. Services).
3. It prevents semantic corruption (never shoehorning a 6.5-hour P1 CNC response SLA breach into `goods_receipts` or `quality_inspections`) while avoiding a complex universal EAV/polymorphic schema.

---

## 7. Mermaid Entity-Relationship Diagram

```mermaid
erDiagram
    ORGANIZATIONS ||--o{ SUPPLIERS : "owns"
    ORGANIZATIONS ||--o{ CONTRACTS : "owns"
    ORGANIZATIONS ||--o{ SOURCE_SYSTEMS : "configures"
    SUPPLIERS ||--o{ CONTRACTS : "governs"
    CONTRACTS ||--o{ CONTRACT_VERSIONS : "versions"
    CONTRACTS ||--o{ OBLIGATIONS : "defines"

    CONTRACTS ||--o{ SERVICE_RATE_CARDS : "prices"
    CONTRACT_VERSIONS ||--o{ SERVICE_RATE_CARDS : "scopes"
    CONTRACTS ||--o{ SERVICE_SLA_DEFINITIONS : "specifies"
    OBLIGATIONS ||--o{ SERVICE_SLA_DEFINITIONS : "codifies"

    CONTRACTS ||--o{ PURCHASE_ORDERS : "authorizes"
    PURCHASE_ORDERS ||--o{ PURCHASE_ORDER_LINES : "contains"

    CONTRACTS ||--o{ SERVICE_WORK_ORDERS : "governs"
    PURCHASE_ORDERS ||--o{ SERVICE_WORK_ORDERS : "optional_funding"
    SERVICE_WORK_ORDERS ||--o{ SERVICE_WORK_ORDERS : "repeat_rework"

    SERVICE_WORK_ORDERS ||--o{ SERVICE_ENTRY_SHEETS : "verified_by"
    PURCHASE_ORDERS ||--o{ SERVICE_ENTRY_SHEETS : "optional_po_link"
    SERVICE_ENTRY_SHEETS ||--o{ SERVICE_ENTRY_LINES : "details"
    SERVICE_ENTRY_SHEETS ||--o{ SERVICE_ENTRY_SHEETS : "supersedes"
    SERVICE_RATE_CARDS ||--o{ SERVICE_ENTRY_LINES : "rates"
    SERVICE_MILESTONES ||--o{ SERVICE_ENTRY_LINES : "certifies"

    CONTRACTS ||--o{ SERVICE_MILESTONES : "schedules"
    SERVICE_WORK_ORDERS ||--o{ SERVICE_MILESTONES : "executes"

    SERVICE_WORK_ORDERS ||--o{ SERVICE_TIMESHEETS : "logs_time"
    SERVICE_ENTRY_SHEETS ||--o{ SERVICE_TIMESHEETS : "supports"

    SERVICE_WORK_ORDERS ||--o{ SERVICE_INCIDENTS : "remediates"
    SERVICE_INCIDENTS ||--o{ SERVICE_INCIDENTS : "repeat_of"
    SERVICE_SLA_DEFINITIONS ||--o{ SERVICE_SLA_MEASUREMENTS : "evaluates"
    SERVICE_WORK_ORDERS ||--o{ SERVICE_SLA_MEASUREMENTS : "measured_on"
    SERVICE_INCIDENTS ||--o{ SERVICE_SLA_MEASUREMENTS : "measured_on"

    PURCHASE_ORDERS ||--o{ SUPPLIER_INVOICES : "optional_po"
    SERVICE_WORK_ORDERS ||--o{ SUPPLIER_INVOICES : "optional_wo"
    SERVICE_ENTRY_SHEETS ||--o{ SUPPLIER_INVOICES : "optional_ses"
    SUPPLIER_INVOICES ||--o{ SUPPLIER_INVOICE_LINES : "contains"
    SERVICE_ENTRY_LINES ||--o{ SUPPLIER_INVOICE_LINES : "billed_by"
    SERVICE_MILESTONES ||--o{ SUPPLIER_INVOICE_LINES : "billed_by"
    SUPPLIER_INVOICES ||--o{ PAYMENT_REFERENCES : "settled_by"

    ASSURANCE_RUNS ||--o{ ASSURANCE_CHECKS : "emits"
    ASSURANCE_CHECKS ||--o{ ASSURANCE_CASES : "escalates_to"
    ASSURANCE_CASES ||--o{ EVIDENCE_ITEMS : "backed_by"
    ASSURANCE_CASES ||--o{ RECOVERY_CLAIMS : "claims"
    ASSURANCE_CASES ||--o{ APPROVAL_WORKFLOWS : "governed_by"
```

---

## 8. Mermaid Component Architecture

```mermaid
flowchart LR
    subgraph Sources["Independent Enterprise Source Systems (Authoritative Owners)"]
        ERP["ERP / Procurement\n(SAP S/4HANA, Oracle)"]
        CMMS["CMMS / EAM\n(IBM Maximo, SAP PM)"]
        ITSM["ITSM / IWMS\n(ServiceNow, Planon)"]
        WFM["WFM / Timesheets\n(Fieldglass, Kronos)"]
        QMS["QMS\n(Goods Inspections)"]
        CLM["CLM / DMS / Email\n(Contracts, Certs, Mail)"]
    end

    subgraph Gateway["SCC Integration Runtime (Task 2C.2 + 2D.2 Extension)"]
        ADAPT["SourceAdapter Protocol\n(Versioned Envelopes v1.0)"]
        INTAKE["Idempotent Intake\n(ingestion_events + SHA-256)"]
        NORM["Deterministic Normalizer\n(Goods + Services + ISO-4217 + UOM)"]
        QUAR["Quarantine & Replay\n(quarantined_records)"]
        CORR["6-Point Correlation Service\n(correlation_links)"]
    end

    subgraph Storage["PostgreSQL 16 (49 Tables / 47 RLS Enforced)"]
        SHARED["Shared Canonical Core\n(Suppliers, Contracts, POs,\nInvoices, Payments, Docs, Email)"]
        GOODS_DB["Goods Operational\n(GRNs, QMS, NCRs)"]
        SVC_DB["Services Operational\n(Rate Cards, SLAs, WOs, SES,\nMilestones, Timesheets, Incidents)"]
        GOV_DB["Assurance & Governance\n(Runs, Checks, Cases, Approvals, Audit)"]
    end

    subgraph Engines["Deterministic Assurance Engines (Python Decimal)"]
        G_ENG["Goods Assurance Engine\n(Task 2C.3 — 20 Rules, Unchanged)"]
        S_ENG["Services Assurance Engine\n(Task 2D.2 — Delivery, Timesheet,\nSLA, Rate & Invoice Reconciliation)"]
        SHARED_CALC["Shared Financial Calculator,\nPayment Reconciliation & Rule Registry"]
    end

    subgraph Governance["Governance & UI"]
        FSM["10-State Case FSM\n+ SoD Approvals"]
        API["FastAPI v1 Routers\n(JWT + RBAC + RLS)"]
        UI["SCC Unified React UI\n(Goods + Services + Cases)"]
    end

    ERP & CMMS & ITSM & WFM & QMS & CLM --> ADAPT --> INTAKE --> NORM
    NORM -->|Unresolved / Missing Parent| QUAR
    NORM --> SHARED & GOODS_DB & SVC_DB
    NORM --> CORR --> SHARED
    SHARED & GOODS_DB --> G_ENG --> SHARED_CALC --> GOV_DB
    SHARED & SVC_DB --> S_ENG --> SHARED_CALC
    GOV_DB --> FSM --> API --> UI
```

---

## 9. Services Assurance Lifecycle

Services assurance converges cleanly into the same two-entry-point, one-assurance-engine lifecycle established for SCC:

1. **Entry Point A (Continuous Monitoring):** Ingested CMMS Work Order completion, ERP Service Entry Sheet posting, WFM timesheet approval, ITSM incident closure, monthly SLA measurement, or AP service invoice triggers deterministic correlation and evaluation.
2. **Entry Point B (On-Demand Investigation):** Auditor or Procurement Lead selects Supplier + Service Contract + Period/Work Order/Invoice + optional uploaded Completion Certificate/Timesheet PDF and runs deterministic services assurance.
3. **Deterministic Evaluation (`assurance_runs` / `assurance_checks`):**
   - Loads tenant-scoped canonical evidence (Contract, Rate Cards, SLA Definitions, PO, Work Order, SES/Lines, Milestones, Timesheets, Incidents, SLA Measurements, Invoices, Credit/Debit Notes, Payments, Correlation Links).
   - Validates completeness, currency consistency, UOM compatibility, and approval/sign-off presence.
   - Classifies outcome as `COMPLIANT`, `INSUFFICIENT_EVIDENCE`, `REVIEW_REQUIRED`, or `POTENTIAL_DISCREPANCY` (**never** automatically declares `CONFIRMED_NON_COMPLIANCE`).
4. **Investigation, Clarification & Human Verification:** Only when an analyst opens or links an `AssuranceCase` do human reviewers verify evidence, contact the supplier via clarification workflow, confirm non-compliance, or dismiss excused/waived variances.
5. **Approval-Controlled Commercial Action & Verified Closure:** Any invoice hold, service credit claim, debit memo request, or recovery settlement requires SoD-enforced approval (`approval_workflows`) and satisfies all 4 Verified Closure Gates before closing.

---

## 10. Evidence Correlation Model

### 10.1 Full Services Evidence Chain

```
Service Contract (contracts)
  ├─► Service Obligation (obligations) ─► SLA Definition (service_sla_definitions)
  ├─► Service Rate Card (service_rate_cards)
  ├─► Service Purchase Order / Line (purchase_orders / purchase_order_lines) [optional for recurring AMC]
  │     └─► Service Work Order (service_work_orders) [supports repeat visits via parent_work_order_id]
  │           ├─► Service Timesheets (service_timesheets) [multi-worker, multi-day]
  │           ├─► Service Milestones (service_milestones) [deliverable doc_id]
  │           ├─► Service Incidents (service_incidents) [downtime, attribution, repeat_of]
  │           │     └─► SLA Measurements (service_sla_measurements)
  │           └─► Service Entry Sheet / Lines (service_entry_sheets / service_entry_lines) [completion cert doc_id]
  ├─► Supplier Emails & Documents (supplier_email_messages / documents)
  └─► Service Invoice / Lines (supplier_invoices / supplier_invoice_lines)
        ├─► Credit / Debit Notes (supplier_invoices.related_invoice_id)
        └─► Payments (payment_references)
              └─► Assurance Run / Checks (assurance_runs / assurance_checks)
                    └─► Assurance Case ─► Investigation ─► CAPA ─► Approval ─► Recovery Claim ─► Verified Closure
```

### 10.2 Preservation of the 6-Point `correlation_links` Validation Protocol

The existing protocol in `backend/app/modules/integrations/correlation.py` is preserved **verbatim** and extended cleanly:
1. **Closed Static Allowlist (`CORRELATION_ENTITY_REGISTRY`):** Expands from 14 to **23** registered ORM models (adding the 9 new services tables). Unknown entity types continue to fail with HTTP `422`.
2. **Same-Transaction Tenant RLS Existence Proof:** Both `from_entity_id` and `to_entity_id` must exist in the caller's `organization_id` under normal RLS (never `rls_bypass`); missing/cross-tenant targets fail with HTTP `404`.
3. **Anchor Coherence Check:** Extends `_validate_anchor_coherence` to support `anchor_work_order_id` alongside `anchor_po_id`, `anchor_contract_id`, and `assurance_case_id` — while preserving `verification_status='DISPUTED'` to explicitly record cross-contract or misattributed-work-order discrepancies.
4. **`AI_PROPOSED` Verification Gate:** AI-suggested links (e.g., matching a supplier email to a work order or matching an unreferenced invoice to a monthly AMC period) **cannot** be created as `VERIFIED` and are **excluded** from authoritative financial calculations until promoted by a human with `case:verify_evidence`.
5. **Append-Only Audit Trail:** Every creation, human verification, and dispute emits an immutable `audit_logs` entry.
6. **Tenant-Scoped Orphan Integrity Check:** `run_orphan_integrity_check` automatically scans all 23 registered models strictly under tenant RLS.

### 10.3 Partial Completion, Repeat Visits, Multi-Location & Multi-Invoice Support

- **Partial Completion:** One `service_work_orders` row supports `0..N` `service_entry_sheets` (e.g., monthly progress SES on a 90-day installation). Running bucket tracking across multiple SES/invoices prevents double-paying already-billed accepted quantities.
- **Repeated Service Visits & Rework:** Linked via `service_work_orders.parent_work_order_id` + `is_rework = true` and `service_incidents.repeat_of_incident_id`. Deterministic warranty/rework rules flag billed rework visits within the contractual warranty window for review.
- **Multiple Locations:** Each `service_work_orders`, `service_entry_sheets`, `service_timesheets`, `service_incidents`, and `service_sla_measurements` carries its own `plant_id` composite FK + `service_location` text, enabling multi-plant AMC contracts (such as seeded `SLA-2026-0118` spanning Detroit & Stuttgart) to aggregate and isolate performance per plant.
- **Multiple Invoices:** Multiple `supplier_invoices` can reference the same `purchase_order_id`, `work_order_id`, or `contract_id` + billing period; line-level allocation (`service_entry_line_id`, `milestone_id`) and chronological bucket depletion prevent double-claiming accepted service value.

---

## 11. Deterministic Services Verification Rules

### 11.1 Responsibility Matrix Across All 17 Service Verification Categories

| # | Verification Category | Deterministic Verification | Evidence Validation | AI-Assisted Interpretation *(Future)* | Human Approval Required | Insufficient Evidence Handling |
|---|---|---|---|---|---|---|
| 1 | **Contractual Service Scope** | Match `service_code` / `service_category` against active `service_rate_cards` & `contracts` | Verify contract active on service date & `activation_state='VERIFIED_ACTIVE'` | Interpret unstructured SOW scope inclusions/exclusions from PDFs | Approve scope exceptions / out-of-scope change orders | Missing rate card -> `REVIEW_REQUIRED` (`COND-SVC-NO-RATE-CARD`) |
| 2 | **Service Quantity & Billing Units** | Validate `billed_qty` vs `accepted_qty` in normalized `uom` (`HR`, `DAY`, `VISIT`, `MONTH`, `LOAD`) | Validate UOM synonym/conversion factor (`INVALID_UOM` quarantined) | Flag unit-description mismatch in free text | Approve UOM override | Unconvertible UOM -> `DATA_QUALITY_ISSUE` |
| 3 | **Scheduled vs Actual Delivery** | Compare `actual_completed_at` vs `scheduled_end_at`; compute PM completion ratio | Verify WO not `CANCELLED`; check rescheduled approvals | Summarize supplier delay explanations in emails | Waive customer-caused reschedule | Missing completion date on open WO -> `INSUFFICIENT_EVIDENCE` |
| 4 | **Service Completion & Acceptance** | Require `service_entry_sheets.acceptance_status='ACCEPTED'` (or `PARTIALLY_ACCEPTED`) & `accepted_at` | Verify `completion_certificate_doc_id` when required by contract | Check PDF signature/stamp presence (advisory) | Plant engineer/manager sign-off | `PENDING_ACCEPTANCE` -> `acceptance_pending_value` (never breach!) |
| 5 | **Partial Service Delivery** | Compute `accepted_qty`, `rejected_qty`, `acceptance_pending_qty`, `unperformed_qty` disjointly | Verify line-level SES allocation across multiple partial SES rows | Explain partial progress context | Approve partial release | Partial unaccepted portion held as pending |
| 6 | **Milestone Completion** | Require `service_milestones.milestone_status='ACCEPTED'` before `planned_amount` is payable | Verify `deliverable_doc_id` (SAT/FAT) & `accepted_at` | Review deliverable completeness notes | Engineering / PM milestone sign-off | `SUBMITTED` milestone -> `acceptance_pending_value` |
| 7 | **SLA Compliance** | Evaluate `measured_value` vs `target_value` using `comparison_operator` & `grace_breaches_allowed` | Verify `measurement_status='MEASURED'` & `is_latest=true` | Correlate SLA narrative reports with raw tickets | Confirm breach or grant waiver | Missing period measurement -> `INSUFFICIENT_EVIDENCE` |
| 8 | **Availability & Uptime** | `(total_window_mins - supplier_unexcused_downtime) / total_window_mins * 100` vs `AVAILABILITY_PCT` | Exclude `excused_downtime_minutes` & `CUSTOMER_ATTRIBUTABLE`/`FORCE_MAJEURE` | Analyze root cause notes for attribution ambiguity | Confirm fault attribution if `UNASSIGNED` | `fault_attribution='UNASSIGNED'` -> `REVIEW_REQUIRED` |
| 9 | **Response & Resolution Times** | `(responded_at - reported_at)` and `(resolved_at - reported_at)` in `Decimal` hours vs target | Verify incident timestamps monotonically valid | Summarize escalation thread in emails | Approve P1 breach SLA credit | Missing `responded_at` on open incident -> `INSUFFICIENT_EVIDENCE` |
| 10 | **Service Downtime** | Aggregate `downtime_minutes - excused_downtime_minutes` by plant/asset/period | Enforce `excused_downtime_minutes <= downtime_minutes` | Compare SCADA logs vs supplier report | Approve excused maintenance window | Unattributed downtime -> `REVIEW_REQUIRED` |
| 11 | **Repeated Service Visits** | Detect `is_rework=true` or repeat WOs on same `asset_tag` within warranty window | Check `parent_work_order_id` & warranty terms | Identify probable repeat failure from text | Confirm non-billable warranty rework | Potential repeat without parent link -> `REVIEW_REQUIRED` |
| 12 | **Rejected / Incomplete Services** | Exclude `rejected_qty` & `REJECTED` SES/milestones from `supported_payable` | Require `rejection_reason` & latest revision (`is_latest=true`) | Draft vendor rejection notice | Approve rework or credit | Superseded SES excluded automatically |
| 13 | **Duplicate Service Claims** | Duplicate invoice fingerprint + overlapping billing period/WO/milestone already billed | Compare `service_period_start/end`, `work_order_id`, `milestone_id`, `duplicate_fingerprint` | Highlight near-duplicate descriptions | Confirm duplicate & reject/hold | Exact duplicate -> 100% hold (`RULE-SVC-DUP-01`) |
| 14 | **Timesheet Validation** | Sum `approved_hours` by `worker_role_tier`; detect `billed_hours > approved_hours`, overlapping shifts, unauthorized overtime | Verify `approval_status='APPROVED'` & `attendance_evidence_verified` | Explain shift anomalies | Approve retroactive overtime | Unapproved timesheets -> `acceptance_pending_value` |
| 15 | **Invoice-to-Service Reconciliation** | Disjoint line-level waterfall: `supported_payable + total_recommended_hold == billed_base` | Verify currency match, line allocation (`service_entry_line_id`/`milestone_id`), tax separation | Produce plain-language variance breakdown | Approve payment release or hold | Unallocated service line -> `REVIEW_REQUIRED` |
| 16 | **Service Credits & Penalties** | Apply `penalty_model` (`FIXED_AMOUNT`, `PCT_OF_PERIOD_FEE`, `TIERED_SCHEDULE`) capped at `max_credit_cap_pct` | Check whether vendor already issued `CREDIT_NOTE` for same period/SLA | Explain credit clause calculation | **Mandatory Finance/VP approval** before issuing claim | Disputed/waived SLA -> `$0.00` liability until resolved |
| 17 | **Payments & Financial Exposure** | Reuse `payment_reconciliation.py`: `paid_amount` vs `supported_payable` -> `potential_recovery_amount` | Exclude `CANCELLED`/`REVERSED` payments; detect duplicate payment refs | Summarize net cash exposure | Approve recovery claim & settlement | Unallocated payment -> `REVIEW_REQUIRED` |

### 11.2 Versioned Services Rule Registry Proposal (`RULE_ENGINE_VERSION = "2d2.v1"`)

All 20 existing Goods rules (`2c3.v1`) remain untouched. Task 2D.2 adds 16 deterministic Services rules across 5 service rule families:

| Rule ID | Family | Default Severity | Trigger Condition |
|---|---|---|---|
| `RULE-SVC-DELIV-UNACCEPTED-01` | `SERVICE_DELIVERY` | `MEDIUM` | Billed service work lacks `ACCEPTED` SES / milestone / engineer sign-off (`INSUFFICIENT_EVIDENCE` / `OPERATIONAL_DELAY` — never auto-breach). |
| `RULE-SVC-DELIV-REJECTED-02` | `SERVICE_DELIVERY` | `HIGH` | Supplier invoiced quantities/milestones formally marked `REJECTED`. |
| `RULE-SVC-DELIV-OVERBILL-QTY-03` | `SERVICE_DELIVERY` | `HIGH` | Invoiced service units/hours exceed verified accepted quantity across linked SES/timesheets. |
| `RULE-SVC-DELIV-REWORK-04` | `SERVICE_DELIVERY` | `MEDIUM` | Billed work order flagged `is_rework=true` or repeat asset failure within warranty window (`REVIEW_REQUIRED`). |
| `RULE-SVC-DELIV-MILESTONE-GATE-05` | `SERVICE_DELIVERY` | `HIGH` | Milestone invoice billed prior to `milestone_status='ACCEPTED'` or missing deliverable document. |
| `RULE-SVC-TIME-UNAPPROVED-01` | `TIMESHEET` | `MEDIUM` | Billed labor hours rely on `SUBMITTED` (unapproved) timesheets (`INSUFFICIENT_EVIDENCE`). |
| `RULE-SVC-TIME-OVERLAP-02` | `TIMESHEET` | `HIGH` | Same `worker_external_id` logged overlapping shifts or `> 24h/day` across work orders. |
| `RULE-SVC-TIME-OT-UNAUTH-03` | `TIMESHEET` | `MEDIUM` | Overtime/holiday multiplier billed exceeds contracted `service_rate_cards` multiplier. |
| `RULE-SVC-RATE-VARIANCE-01` | `SERVICE_RATE` | `HIGH` | Billed unit/hourly rate exceeds `service_rate_cards.contracted_rate` beyond `max_tolerance_pct`. |
| `RULE-SVC-RATE-ROLE-MISMATCH-02` | `SERVICE_RATE` | `HIGH` | Invoice billed higher role/skill tier than logged in approved `service_timesheets`. |
| `RULE-SVC-RATE-NTE-EXCEEDED-03` | `SERVICE_RATE` | `CRITICAL` | Cumulative accepted + billed spend on contract/PO/WO exceeds `nte_cap_amount`. |
| `RULE-SVC-SLA-BREACH-01` | `SLA` | `HIGH` | Latest verified `service_sla_measurements` violates `service_sla_definitions` target beyond `grace_breaches_allowed` with supplier attribution. |
| `RULE-SVC-SLA-CREDIT-UNAPPLIED-02` | `SLA` | `HIGH` | Deterministic SLA credit entitlement `> 0` and no offsetting `CREDIT_NOTE` posted for the billing period. |
| `RULE-SVC-SLA-ATTRIBUTION-PENDING-03` | `SLA` | `MEDIUM` | Incident downtime or SLA miss has `fault_attribution='UNASSIGNED'` or `measurement_status='DISPUTED'` (`REVIEW_REQUIRED`). |
| `RULE-SVC-INV-DUP-PERIOD-01` | `SERVICE_INVOICE` | `CRITICAL` | Duplicate service invoice or overlapping recurring AMC/retainer billing period already invoiced for same contract/plant. |
| `RULE-SVC-EVID-MISSING-CERT-01` | `SERVICE_EVIDENCE` | `MEDIUM` | Completion certificate / manifest / SAT deliverable document required by contract is absent (`INSUFFICIENT_EVIDENCE`). |

---

## 12. Financial Reconciliation Design

### 12.1 Preserved Financial Integrity Invariants

1. **Zero Floating-Point Authority:** All backend calculations use Python `Decimal`, `app.core.money.quantize_ledger` (`0.0001`), `quantize_display` (`0.01`), `quantize_pct` (`0.01`), and `ROUND_HALF_UP`.
2. **Zero Automatic FX Conversion:** If `supplier_invoices.currency != contracts.currency` (or `service_rate_cards.currency`), payable is **blocked** (`COND-SVC-FX-MISMATCH`, `REVIEW_REQUIRED`); SCC never applies guessed FX rates.
3. **Disjoint Waterfall Guarantee (Zero Double Counting):**
   For every primary active service invoice line (and summed across the invoice):
   - Let `billed_base` = `signed_line_subtotal` (tax tracked explicitly in `tax_amount`, never commingled into rate variance).
   - Partition `billed_qty` disjointly into:
     1. `accepted_billable_qty` = `min(billed_qty, remaining_accepted_qty)` (from `ACCEPTED` SES lines, `ACCEPTED` milestones, or `APPROVED` timesheets)
     2. `acceptance_pending_qty` = `min(billed_qty - accepted_billable_qty, remaining_performed_unaccepted_qty)`
     3. `rejected_billed_qty` = `min(remaining_unallocated_billed_qty, remaining_rejected_qty)`
     4. `excess_unperformed_qty` = `billed_qty - accepted_billable_qty - acceptance_pending_qty - rejected_billed_qty`
   - Financial buckets (strictly additive, zero overlap):
     - `supported_payable` = `accepted_billable_qty * authoritative_rate` *(clamped `<= billed_base`, and `0` if blocked by missing contract, currency mismatch, or NTE cap breach)*
     - `rate_variance_hold` = `max(0, billed_unit_rate - authoritative_rate) * accepted_billable_qty` *(computed ONLY on accepted units so unaccepted units are never double-counted in both rate variance and unaccepted hold!)*
     - `acceptance_pending_hold` = `acceptance_pending_qty * billed_unit_rate`
     - `rejected_service_hold` = `rejected_billed_qty * billed_unit_rate`
     - `unperformed_overbill_hold` = `excess_unperformed_qty * billed_unit_rate`
     - `duplicate_claim_hold` = `100%` of duplicate invoice/period `billed_base` (with `supported_payable = 0`)
     - **Invariant:** `supported_payable + rate_variance_hold + acceptance_pending_hold + rejected_service_hold + unperformed_overbill_hold + duplicate_claim_hold + nte_cap_hold == billed_base` (exact `Decimal` equality verified by unit tests!).
4. **SLA Credit Separation (Zero Double Counting):**
   - `calculated_sla_credit_entitlement` is computed separately from verified `service_sla_measurements` and `service_sla_definitions`, minus any already-posted `CREDIT_NOTE` referencing the period/contract.
   - It is emitted as `recommended_sla_credit_offset` (advisory recommendation requiring approval), **NOT** silently double-subtracted from `supported_payable` if a `CREDIT_NOTE` already reduced `net_invoiced_amount`.
5. **Payment Reconciliation:** Reuses `payment_reconciliation.py` unchanged: `potential_recovery_amount = max(0, total_paid_amount - supported_payable)` plus any unapplied approved SLA credits after payment.

### 12.2 Assessment of Existing Finance Tables for Services Invoices

| Existing Table | Fit for Services | Genuine Gaps Identified |
|---|---|---|
| `supplier_invoices` | **Strong:** Already supports `INVOICE`/`CREDIT_NOTE`/`DEBIT_NOTE`, nullable `purchase_order_id` (critical for non-PO AMCs/retainers), `source_*` vs `signed_*` amounts, `duplicate_fingerprint`, and `related_invoice_id`. | **3 genuine gaps:** (1) Lacks `invoice_domain` (`GOODS`/`SERVICE`/`MIXED`), (2) lacks nullable composite FKs `work_order_id` and `service_entry_sheet_id`, (3) lacks `service_period_start`/`service_period_end` needed for duplicate recurring-period billing detection. |
| `supplier_invoice_lines` | **Strong:** Already has `charge_type='SERVICE'`, UOM conversion factor, tax separation, and signed line balance CHECK. | **1 genuine gap:** Lacks nullable composite FKs `service_entry_line_id`, `milestone_id`, and `rate_card_id` (currently only has `purchase_order_line_id` and `goods_receipt_line_id`). |
| `payment_references` | **100% Sufficient** | Zero schema gaps — links cleanly via `invoice_id` and `supplier_id`. |

---

## 13. Integration & Ingestion Design

### 13.1 Source-System Ownership Boundaries

| Enterprise Source System | `domain_type` | Authoritative Records Owned | SCC Responsibility |
|---|---|---|---|
| **ERP / Procurement** (SAP S/4HANA, Oracle, Coupa) | `ERP` | Suppliers, Service POs, Service Entry Sheets (`ML81N`), Service Invoices, Credit/Debit Notes, Payments | Ingest, normalize, correlate, verify financials |
| **CMMS / EAM** (IBM Maximo, SAP PM, Infor EAM) | `CMMS`, `EAM` | Maintenance Work Orders, PM Schedules, Asset Tags, Breakdown Incidents, Engineer Sign-Offs | Ingest, normalize, evaluate PM/response SLAs |
| **ITSM / IWMS** (ServiceNow, Jira SM, Planon) | `ITSM` | IT/Facility Tickets, Outage Incidents, SLA Clocks, Period SLA Scorecards | Ingest, correlate against SLA definitions |
| **Workforce / Timesheet** (SAP Fieldglass, Kronos, Beeline) | `WFM` | Worker Timesheets, Shift Attendance, Role Tiers, Supervisor Approvals | Ingest, validate hours/overtime/overlaps |
| **Transportation Management** (SAP TM, Oracle OTM) | `TMS` | Freight Service Orders, PODs, On-Time Arrival Measurements | Ingest, verify lane rates & accessorials |
| **CLM / DMS / Email** (SharePoint, SAP Ariba, Outlook) | `CLM`, `DMS`, `EMAIL` | Service Contracts, SOWs, Rate Cards, Completion Certificates, SAT/FAT Docs, Supplier Emails | Preserve provenance, link as verified evidence |

### 13.2 Ingestion Runtime Extensions (Task 2C.2 Preserved Intact)

- **Envelope Version:** Remains `envelope_schema_version = "1.0"` with `MAX_EVENT_PAYLOAD_BYTES = 2 MB`, SHA-256 payload conflict check (`409`), and `trg_ingestion_events_immutable`.
- **`SUPPORTED_ENTITY_TYPES` Expansion (10 → 19):** Add `SERVICE_RATE_CARD`, `SERVICE_SLA_DEFINITION`, `SERVICE_WORK_ORDER`, `SERVICE_ENTRY_SHEET`, `SERVICE_MILESTONE`, `SERVICE_TIMESHEET`, `SERVICE_INCIDENT`, `SERVICE_SLA_MEASUREMENT`, plus `SERVICE_PURCHASE_ORDER` (or route via existing `PURCHASE_ORDER` with `orderCategory: "SERVICE" | "MIXED"` — **recommended** to avoid duplicating PO normalizers!).
- **UOM Expansion (`normalizer.py`):** Extend `UOM_SYNONYM_MAP` with services UN/ECE Rec 20 units: `DAY` (`DAY`, `DAYS`), `MON` (`MONTH`, `MO`, `MON`), `WK` (`WEEK`, `WK`), `VISIT` (`VISIT`, `CALL`, `DISPATCH`), `JOB` (`JOB`, `LOT`, `LUMP`), `LOAD` (`LOAD`, `TRIP`, `SHIPMENT`), `SQM` (`SQM`, `M2`), `MIN` (`MIN`, `MINUTE`, `MINUTES`) — plus exact time conversion `("MIN", "HR"): 0.016667` / `("HR", "MIN"): 60.000000` (never guessing `DAY -> HR` since shift lengths vary 8h vs 10h vs 12h!).
- **Out-of-Order Quarantine & Replay:**
  - `SERVICE_ENTRY_SHEET` referencing an uningested `work_order_number` or `po_number` -> quarantine (`MISSING_PARENT_WORK_ORDER` / `MISSING_PARENT_PO`), auto-unblocked for replay once parent arrives.
  - `SERVICE_SLA_MEASUREMENT` referencing an unknown `sla_code` or unmapped `contract_ref` -> quarantine (`MISSING_SLA_DEFINITION` / `UNMAPPED_CONTRACT`).
  - `SERVICE_TIMESHEET` referencing an unknown `work_order_number` (when WO-scoped) -> quarantine (`MISSING_PARENT_WORK_ORDER`).
- **MockFixtureSourceAdapter Extension (Task 2D.2):** Add deterministic manufacturing services fixture scenarios (CNC Maintenance SLA breach + rate card overbill + missing sign-off; Multi-month AMC partial PM completion; Milestone installation SAT gate) while keeping real ERP/CMMS/ITSM/n8n/MCP integrations strictly deferred.

---

## 14. Case-Management Integration

Services Assurance **reuses the existing 10-state `AssuranceCase` FSM (`backend/app/modules/cases/fsm.py`) without creating a second case system**:

- **`AssuranceCase.business_module`:** Uses `'Services Assurance'` (already supported by `VARCHAR(64)` column and frontend `Services` domain filter).
- **Traceability Link:** `AssuranceCase.check_id` links directly to the triggering Services `AssuranceCheck` (composite FK already exists!).
- **Native Evidence Linkage:** `EvidenceItem` links directly via the additive native composite FKs (`work_order_id`, `service_entry_sheet_id`, `service_entry_line_id`, `milestone_id`, `timesheet_id`, `incident_id`, `sla_measurement_id`) with single-target arc enforcement — zero polymorphic drift.
- **State Machine Invariants Preserved for Services:**
  - Missing plant engineer sign-off (`PENDING_ACCEPTANCE`), unapproved timesheets, missing SAT certificate, or `UNASSIGNED` incident attribution **must** route to `EVIDENCE_INSUFFICIENT` (or stay `POTENTIAL_EXCEPTION`), NEVER `CONFIRMED_NON_COMPLIANCE`.
  - Returning `EVIDENCE_INSUFFICIENT -> UNDER_INVESTIGATION` requires newly linked, human-verified evidence (e.g., signed completion certificate or verified CMMS incident log).
  - SLA credit / rate-overbill recovery requires `CONFIRMED_NON_COMPLIANCE -> RECOVERY_PENDING_APPROVAL -> RECOVERY_APPROVED` with strict **Segregation of Duties** (`decided_by_id <> submitted_by_id`) and `FINANCE_CONTROLLER` / `VP_PROCUREMENT` authorization.
  - `RecoveryClaim.mechanism` already supports `'SLA Service Credit'`, `'Credit Note'`, and `'Invoice Offset'`.
  - `CLOSED` enforces all 4 Verified Closure Gates (verified evidence, approved workflow, CAPA completed, settled recovery).

---

## 15. API Design Proposal (Task 2D.2)

All proposed endpoints follow existing FastAPI conventions (`ApiModel` camelCase JSON, `make_response(...)`, JWT + RBAC + RLS, `Idempotency-Key` on mutations, zero client overrides of financial outputs):

### 15.1 Services Canonical Read & Governance Endpoints (`/api/v1/services/*`)

| Method & Path | Permission | Purpose |
|---|---|---|
| `GET /api/v1/services/work-orders` | Authenticated | Filterable list of canonical `service_work_orders` (by supplier, contract, plant, status, category, billing model). Powers `/services-assurance` Work Orders Ledger. |
| `GET /api/v1/services/work-orders/{work_order_id}` | Authenticated | Full WO detail including linked SES, timesheets, milestones, incidents, invoices, documents, and correlation links. |
| `GET /api/v1/services/entry-sheets` | Authenticated | List `service_entry_sheets` with line summaries and acceptance status. |
| `GET /api/v1/services/milestones` | Authenticated | List `service_milestones` by contract/PO/status. |
| `GET /api/v1/services/sla-measurements` | Authenticated | List `service_sla_measurements` paired with `service_sla_definitions` targets and breach flags. |
| `GET /api/v1/contracts/{contract_id}/rate-cards` | Authenticated | List `service_rate_cards` for a contract. |
| `POST /api/v1/contracts/{contract_id}/rate-cards/{rate_card_id}/verify` | `obligation:verify_activate` | Human verification activating a rate card (`DRAFT_AI_EXTRACTED -> VERIFIED_ACTIVE`) + audit log. |
| `GET /api/v1/contracts/{contract_id}/sla-definitions` | Authenticated | List `service_sla_definitions` for a contract. |
| `POST /api/v1/contracts/{contract_id}/sla-definitions/{sla_id}/verify` | `obligation:verify_activate` | Human verification activating an SLA definition + audit log. |

### 15.2 Services Deterministic Assurance Endpoints (`/api/v1/assurance/*` & `/api/v1/reconciliation/*`)

| Method & Path | Permission | Purpose |
|---|---|---|
| `POST /api/v1/assurance/evaluate/work-orders/{work_order_id}` | `investigation:run_on_demand` | Run deterministic services assurance on a Work Order (delivery, timesheets, rate card, SLA, invoices, payments); persists to `assurance_runs`/`assurance_checks`. |
| `POST /api/v1/assurance/evaluate/service-invoices/{invoice_id}` | `investigation:run_on_demand` | Run deterministic services assurance anchored on a Service Invoice (supports both WO-backed and non-PO recurring AMC invoices). |
| `POST /api/v1/assurance/evaluate/contracts/{contract_id}/service-period` | `investigation:run_on_demand` | Period-level AMC/retainer & monthly SLA compliance + credit calculation for `[periodStart, periodEnd]`. |
| `GET /api/v1/reconciliation/services` | Authenticated | Returns live `ServiceReconciliationRow[]` projections powering existing `ServicesReconciliationWorkspace.tsx` (eliminating the current unbacked `404`!). |
| `GET /api/v1/assurance/services` | Authenticated | Returns live `MaintenanceWorkOrder` / service ledger summary powering existing `ServicesAssurancePage.tsx` (eliminating the current unbacked `404`!). |
| `GET /api/v1/assurance/rules?domain=ALL\|GOODS\|SERVICES` | Authenticated | Extends existing `/api/v1/assurance/rules` with optional `domain` filter returning both Goods (`2c3.v1`) and Services (`2d2.v1`) deterministic rules. |

---

## 16. Frontend Integration Proposal & Sirion Benchmark

### 16.1 Sirion.ai Benchmark Mapping (Honest Capability Matrix)

Using [Sirion.ai](https://www.sirion.ai/platform/) as the enterprise UX and capability maturity reference (adapted to manufacturing supplier assurance without cloning):

| Sirion Benchmark Capability | SCC Current Status | SCC Services Adaptation & Gap |
|---|---|---|
| **Contract Intelligence & Clause/Obligation Extraction** | **Partially Implemented** (`contracts`, `obligations` with human activation gate; no live OCR/LLM extractor yet) | Add structured `service_rate_cards` and `service_sla_definitions` verification views on `ContractDetailPage`. |
| **Obligation & SLA Performance Monitoring** | **Partially Implemented** (backend `obligations` + frontend `ServicesAssurancePage` shell; no live SLA measurement persistence yet) | Connect `service_sla_measurements` + `service_incidents` to live SLA Scorecard tab inside `/services-assurance` and `ContractDetailPage`. |
| **Invoice Auditing & Financial Reconciliation** | **Implemented for Goods (Task 2C.3)**; **Proposed for Services (Task 2D)** | Mirror Goods' exact line-level disjoint payable/hold waterfall for Service Invoices, SES, Timesheets, Milestones, and SLA Credits. |
| **Source-Linked Evidence & Correlation Graph** | **Implemented for Goods (Task 2C.2)**; **Proposed for Services** | Extend `EvidenceCorrelationPage` and `SourceEvidenceDrawer` to inspect CMMS WOs, SES, Timesheets, Incidents, and SLA Measurements alongside ERP/QMS/Email/DMS. |
| **Governance, RBAC, SoD & Approval Workflows** | **Fully Implemented** (`Milestone 1` — 10-state FSM, SoD DB constraint, append-only audit) | Reuse identically for Service recovery claims & SLA credit approvals. |
| **Conversational AI & Specialized Agents** | **UI Shell Only in Live Mode** (legacy mock engine disconnected; real LLM/MCP agents deferred) | **Future milestone (Post-2D):** Specialized *Services SLA & Invoice Auditor Agent* reading deterministic Python evaluation outputs (never computing liability itself). |
| **Live Enterprise Connectors & Workflow Orchestration** | **Simulated / Fixture Runtime Only** (`MockFixtureSourceAdapter` implemented; real SAP/Maximo/ServiceNow connectors & n8n deferred) | **Future milestone (Post-2D):** Real CMMS/ITSM/WFM connectors and n8n orchestration over the `SourceAdapter` boundary. |

### 16.2 Frontend Reuse vs. Incremental Additions (Zero Redesign)

| Existing Screen / Component | Reuse / Extension Strategy |
|---|---|
| `DashboardPage.tsx` (`/`) | **Reuse + Additive Filter:** Add compact `Domain: All | Goods | Services` toggle on KPI summary and Supplier Risk exposure breakdown; no layout redesign. |
| `ServicesAssurancePage.tsx` (`/services-assurance`) | **Reuse & Connect Live:** Wire existing *Service Reconciliation Workspace* (`GET /reconciliation/services`) and *Work Orders Ledger* (`GET /assurance/services`) to live Task 2D.2 APIs; add 2 focused sub-tabs: **SLA & Incidents Scorecard** (`service_sla_measurements` + `service_incidents`) and **Milestones & Timesheets** (`service_milestones` + `service_timesheets`). |
| `SupplierDetailPage.tsx` (`/suppliers/:id`) | **Reuse:** Consolidated 360° supplier view already aggregates across contracts and cases; add a Goods vs. Services spend/exposure breakdown bar. |
| `ContractDetailPage.tsx` (`/contracts/:id`) | **Reuse + Tabs:** Render live `service_rate_cards` and `service_sla_definitions` with `Verify & Activate` actions for service/hybrid contracts. |
| `EvidenceCorrelationPage.tsx` (`/evidence-correlation`) | **Reuse:** Extend badge/icon mapping for the 9 new `CORRELATION_ENTITY_TYPES` and display `evaluationScope` for service evaluations. |
| `AssuranceCasesPage.tsx` & `AssuranceCaseDetailPage.tsx` | **Reuse Unchanged:** Already supports `Services Assurance` domain, `EvidenceItem` provenance, and `SLA Service Credit` settlements. |
| `SettingsPage.tsx` (`?tab=rules`, `?tab=integrations`) | **Reuse Unchanged:** `/assurance/rules` and `/integrations/sources` automatically render Services rules and CMMS/ITSM/WFM connectors once persisted. |
| Independent Simulators (`src/simulators/*`) | **Optional Future Dev Tool:** Add an independent `CmmsSimulatorPage` (`/cmms-simulator`) in a later UI phase strictly behind the `SourceAdapter` boundary — NOT inside SCC core modules. |

---

## 17. Security & Authorization Requirements

All existing security controls are preserved without weakening:
1. **PostgreSQL RLS:** All 9 new tables have `ENABLE ROW LEVEL SECURITY` + `FORCE ROW LEVEL SECURITY` with `tenant_isolation_policy` (total: **47 RLS-enforced tables** out of 49; only `organizations` and `login_attempts` remain non-RLS by design).
2. **Composite Foreign Keys:** Every tenant-scoped relationship uses `(organization_id, <fk_col>)` composite FKs referencing `(organization_id, id)` unique constraints — making cross-tenant joins impossible at the database engine level.
3. **RBAC & Segregation of Duties:**
   - Existing permissions cover almost all Services workflows cleanly:
     - `obligation:verify_activate` -> verifying & activating `service_rate_cards` and `service_sla_definitions`
     - `investigation:run_on_demand` -> executing Services assurance evaluations
     - `case:verify_evidence` -> verifying `correlation_links` and `evidence_items`
     - `workflow:approve_recovery` -> approving SLA credit / rate-overbill recoveries (with DB-enforced SoD `decided_by_id <> submitted_by_id`)
     - `integrations:configure` / `integrations:sync` -> managing CMMS/ITSM/WFM `source_systems`
   - **One Services-Specific Authorization Consideration (see Open Decision D-2D-3):** Should plant/operations engineers who sign off service completion inside CMMS/ERP require a dedicated SCC role (`OPERATIONS_ENGINEER` / `service:waive_sla`), or remain external source-system approvers while SCC limits SLA waiver/excusal confirmation to `VP_PROCUREMENT` / `PROCUREMENT_LEAD` / `ORG_ADMIN`? **Recommended:** Keep external acceptance authoritative in CMMS/ERP, and require `obligation:verify_activate` (or a new permission `service:manage_sla_waiver` granted to `VP_PROCUREMENT` and `PLATFORM_ADMIN`) to record an SLA waiver inside SCC, always audited in `audit_logs`.
4. **Immutable Provenance:** Raw ingested CMMS/ITSM/WFM/ERP payloads stay frozen in `ingestion_events` via `trg_ingestion_events_immutable`. No UI or API endpoint may mutate source-owned operational records directly.
5. **PII Minimization in `service_timesheets`:** Store opaque `worker_external_id` and `worker_role_tier` (NOT personal phone numbers, SSNs, or home addresses) to minimize GDPR/privacy exposure across EU plants (`LE-DE-02` Stuttgart).

---

## 18. Migration Strategy (`0005_services_assurance_canonical.py` — Specification Only)

- **Revision Chain:** `revision = "0005_services_assurance"`, `down_revision = "0004_financial_assurance"`.
- **Zero-Breakage Creation Order (No Circular FKs):**
  1. Widen CHECK constraints on `source_systems` (`domain_type`), `external_master_mappings` (`entity_type` + arc), and add additive columns on `purchase_orders` (`order_category`) and `purchase_order_lines` (`line_type`, `billing_model`, `service_code`).
  2. Create Group A tables: `service_rate_cards`, `service_sla_definitions`.
  3. Create Group B tables in dependency order: `service_work_orders` → `service_milestones` → `service_entry_sheets` → `service_entry_lines` → `service_timesheets`.
  4. Create Group C tables: `service_incidents` → `service_sla_measurements`.
  5. Apply `ENABLE ROW LEVEL SECURITY`, `FORCE ROW LEVEL SECURITY`, and `tenant_isolation_policy` to all 9 new tables.
  6. Add additive nullable columns & composite FKs on `supplier_invoices`, `supplier_invoice_lines`, `documents`, `supplier_email_messages`, `evidence_items` (updating `ck_evidence_single_canonical_target`), `correlation_links` (updating allowlist/relationship/match-method CHECKs + `anchor_work_order_id`), and `assurance_runs` (updating `ck_assurance_runs_scope` + `work_order_id`, `service_entry_sheet_id`).
- **Clean Downgrade (`downgrade()`):** Drops additive columns/FKs and restores original `0004` CHECK constraints first (deleting any services-scoped `assurance_runs` / `correlation_links` rows only in test/rollback), then drops the 9 new tables in reverse dependency order.
- **Metadata Parity Guard:** Existing `test_canonical_schema_2b.py` metadata-vs-database parity check must be updated to include the 9 new tables in `NEW_TENANT_SCOPED_TABLES` / `SERVICES_TENANT_SCOPED_TABLES` and verify 49 tables / 47 RLS policies.

---

## 19. Test & Verification Strategy (Proposed for Task 2D.2)

*(None of the mutating database or test commands below were executed during read-only Task 2D.1.)*

| Suite | Target Coverage |
|---|---|
| **S1 — Schema, Composite FKs & Migration Round-Trip** | `alembic upgrade head -> downgrade 0004_financial_assurance -> upgrade head` in isolated test DB; metadata/DB parity (49 tables / 47 RLS policies); cross-tenant composite FK rejection on all 9 new tables; ISO-4217 & quantity bound CHECK verification. |
| **S2 — Cross-Tenant PostgreSQL RLS Isolation** | Non-superuser `scc_app` role verifies Tenant A cannot read, update, or correlate any of Tenant B's `service_rate_cards`, `service_sla_definitions`, `service_work_orders`, `service_entry_sheets`, `service_entry_lines`, `service_milestones`, `service_timesheets`, `service_incidents`, or `service_sla_measurements`. |
| **S3 — Integration Runtime & Quarantine Replay** | Out-of-order SES before Work Order (`MISSING_PARENT_WORK_ORDER` -> auto-replay); invalid currency/UOM quarantine; payload SHA-256 conflict `409`; idempotent duplicate replay; 6-point `correlation_links` validation across new services entity types + `AI_PROPOSED` verification block. |
| **S4 — Deterministic Services Financial Math & Zero Double Counting** | Exact `Decimal` verification across: (a) CNC Maintenance WO with P1 SLA breach (6.5h vs 4.0h) + rate card overbill (`$195/hr` vs `$165/hr`) + unapproved hours, (b) Missing plant engineer sign-off (`acceptance_pending_value`, classified `INSUFFICIENT_EVIDENCE`, NEVER breach), (c) Milestone invoice billed before SAT acceptance, (d) Repeat rework WO inside warranty window, (e) Duplicate recurring AMC billing period, (f) Currency mismatch blocking payable without FX conversion, (g) Exact waterfall identity `supported_payable + all_holds == billed_base`, (h) Fingerprint repeatability (re-running unchanged evidence reuses run). |
| **S5 — Case FSM & Regression** | Escalating a Services `AssuranceCheck` into `AssuranceCase`, verifying `EVIDENCE_INSUFFICIENT` guard, SoD approval on `SLA Service Credit`, and full regression of existing **26 backend pytest** (Milestone 1 + 2B + 2C.2 + 2C.3) and **20 frontend Vitest** tests. |

---

## 20. Risks & Unresolved Decisions

### 20.1 Technical & Domain Risks

| ID | Risk | Severity | Mitigation |
|---|---|---|---|
| **R-2D-1** | **Double-Counting SLA Credits & Rate Holds** when a supplier already issued a partial `CREDIT_NOTE` for an SLA miss. | High | Track `calculated_sla_credit_entitlement` separately from invoice line holds, subtract verified linked `CREDIT_NOTE`s for the same period/SLA, and require human approval before recovery claim issuance. |
| **R-2D-2** | **Non-PO Recurring Services (AMC / Retainers)** lacking a `purchase_order_id` or discrete `work_order_id`. | High | Keep `purchase_order_id` and `work_order_id` nullable on `service_entry_sheets`, `supplier_invoices`, and `assurance_runs`; support `evaluation_scope='SERVICE_PERIOD'` anchored on `(contract_id, period_start, period_end)`. |
| **R-2D-3** | **Mixed Goods + Services POs/Invoices** (e.g., spare parts + installation labor on one invoice). | Medium | `purchase_order_lines.line_type` and `supplier_invoice_lines.charge_type` cleanly partition lines so Goods engine evaluates `'GOODS'` lines and Services engine evaluates `'SERVICE'` lines without colliding on shared header totals. |
| **R-2D-4** | **Unstructured Legacy `contracts.sla_terms` / `contracts.price_schedule` JSONB** vs. typed `service_sla_definitions` / `service_rate_cards`. | Medium | Keep legacy JSONB columns intact for Milestone 1 API backward compatibility; Services engine reads strictly from verified `service_rate_cards` and `service_sla_definitions` (falling back to `COND-SVC-NO-RATE-CARD` / `REVIEW_REQUIRED` when absent — never parsing free text!). |
| **R-2D-5** | **Customer-Caused Downtime & Excused Delays** falsely flagged as supplier SLA breaches. | High | Require `fault_attribution='SUPPLIER_ATTRIBUTABLE'` and `measurement_status='MEASURED'` before computing credit entitlement; `UNASSIGNED` or `DISPUTED` routes to `REVIEW_REQUIRED`. |

### 20.2 Open Decisions Requiring Review Before Task 2D.2

| Decision ID | Question | Recommended Default |
|---|---|---|
| **D-2D-1** | **Scope of Task 2D.2:** Should Task 2D.2 implement all 9 Services canonical tables + Migration `0005` + Integration Normalizer + Deterministic Services Assurance Engine in one milestone, or split into **2D.2a (Schema + Migration `0005` + Normalizer + Fixtures)** and **2D.2b (Deterministic Services Assurance Engine + Live APIs)**? | **Split into 2D.2a (Schema + Ingestion Runtime) and 2D.2b (Services Assurance Engine + APIs)** — mirrors the proven Task 2B → 2C.2 → 2C.3 incremental review cadence. |
| **D-2D-2** | **Mixed Goods + Services Invoice Evaluation:** When a single `supplier_invoices` row contains both `GOODS` and `SERVICE` lines (`invoice_domain='MIXED'`), should Task 2D.2b evaluate them via two domain-specific runs or one composite orchestrator run? | **Start with domain-specific runs (`GOODS` lines via Goods engine, `SERVICE` lines via Services engine)** referencing the same `invoice_id`, and defer a unified cross-domain composite invoice rollup to a follow-up task. |
| **D-2D-3** | **SLA Waiver Authorization:** Should recording an SLA waiver/excusal inside SCC reuse `obligation:verify_activate` or introduce a new RBAC permission `service:manage_sla_waiver` (granted to `VP_PROCUREMENT` and `PLATFORM_ADMIN`)? | **Introduce `service:manage_sla_waiver`** (explicit least-privilege governance for waiving financial SLA credits). |
| **D-2D-4** | **Currency Policy Expansion:** Keep `money.py` (`USD`/`EUR`/`GBP`) and `governance.py` (`USD`/`EUR`) unchanged while canonical Services tables validate full ISO-4217 (matching Task 2B Decision D5)? | **Yes — preserve Decision D5** so zero existing Milestone 1 / 2B contracts change unexpectedly. |

---

## 21. Task 2D.2 Implementation Sequence (Post-Approval)

1. **Task 2D.2a — Canonical Services Schema & Integration Ingestion:**
   1. Add 9 SQLAlchemy 2.0 models in `backend/app/models/services.py` (imported into `models/__init__.py`) and additive columns/FKs in `canonical.py` and `entities.py`.
   2. Author `backend/alembic/versions/0005_services_assurance_canonical.py` with full composite FKs, CHECKs, indexes, and RLS policies on all 9 new tables.
   3. Update `backend/app/modules/integrations/` (`schemas.py`, `normalizer.py`, `correlation.py`, `mock_fixture_adapter.py`, plus `fixtures/services_scenarios.json`).
   4. Seed verified `service_rate_cards` and `service_sla_definitions` for existing seeded contract `SLA-2026-0118` in `seed.py` (idempotently).
   5. Add and run `backend/tests/test_services_schema_and_ingestion_2d2a.py` (migration round-trip, RLS isolation, composite FK, quarantine replay, 6-point correlation).
2. **Task 2D.2b — Deterministic Services Assurance Engine & Live APIs:**
   1. Implement modular deterministic engine under `backend/app/modules/assurance/services/` (`loader.py`, `validator.py`, `delivery_reconciliation.py`, `timesheet_reconciliation.py`, `sla_evaluator.py`, `rate_reconciliation.py`, `invoice_reconciliation.py`, `rules.py`, `engine.py`).
   2. Add thin FastAPI routers for `/api/v1/services/*`, `/api/v1/assurance/evaluate/work-orders/*`, `/api/v1/assurance/evaluate/service-invoices/*`, `/api/v1/assurance/evaluate/contracts/*/service-period`, `/api/v1/reconciliation/services`, and `/api/v1/assurance/services`.
   3. Add and run `backend/tests/test_services_assurance_2d2b.py` + full regression of all 26 existing backend tests.
3. **Task 2D.3 — Frontend Live Services Assurance Wiring (Separate Follow-Up):**
   1. Connect `ServicesAssurancePage.tsx`, `ServicesReconciliationWorkspace.tsx`, `ContractDetailPage.tsx` (Rate Cards & SLA Definitions tabs), `EvidenceCorrelationPage.tsx`, and `DashboardPage.tsx` (Goods/Services filter) to live Task 2D.2b endpoints.

---

## 22. Explicit List of Deferred Capabilities (Out of Scope for Task 2D.1 & 2D.2)

- Real external CMMS/EAM/ITSM/WFM/ERP live connectors (IBM Maximo, SAP PM/MM, ServiceNow, Fieldglass, Oracle OTM).
- n8n workflow orchestration server, queues, or webhook bridges.
- MCP (Model Context Protocol) servers/clients for agent tool execution.
- LangGraph / LLM conversational AI runtime, automated PDF/SOW clause extraction (Docling/OCR), or `pgvector` embeddings.
- Redis, Celery, or external message brokers (tenant-scoped PostgreSQL worker pattern remains sufficient).
- Automatic multi-currency FX conversion or treasury rate feeds.
- Automatic ERP payment release, automatic debit-note issuance, or direct write-back into customer source systems.
- Frontend UI screen modifications or new CMMS simulator UI (deferred until backend Task 2D.2 approval).
