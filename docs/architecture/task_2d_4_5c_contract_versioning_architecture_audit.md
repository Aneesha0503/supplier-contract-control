# Task 2D.4.5C — Contract Versioning Architecture & Schema Audit

- **Product:** SCC — Supplier Contract Control (*Agentic Platform for Supplier Contract Compliance & Assurance*)
- **Repository:** `https://github.com/Aneesha0503/supplier-contract-control` (branch `main`, audited read-only at uncommitted working tree post-Task 2D.4.5B-R1)
- **Database State Verified:** `0006_supplier_foundation (head)` on `supplier_contract_control`
- **Mode:** Strictly Read-Only Architecture Audit & Blueprint for Future Migration `0007`
- **Date:** 2026-12-17

> **Legend Used Throughout This Audit**
> - **`VERIFIED CURRENT STATE`** — Observed directly in source files, Alembic migrations (`0001`–`0006`), or live `supplier_contract_control` PostgreSQL inspection.
> - **`PROPOSED DESIGN (MIGRATION 0007+)`** — Target design requiring user approval prior to implementation.

---

## 1. Executive Summary

Task 2D.4.2, Task 2D.4.4, and Migration `0006_supplier_foundation` established integration-first supplier master discovery, strict D-1 candidate quarantine, D-3 stale update protection, and D-6 field-level ERP ownership. By contrast, SCC's **contract and amendment subsystem remains manual-first, shallowly projected, and unprotected against historical term mutation**.

Direct repository and PostgreSQL inspection confirms six critical architectural findings:

1. **Contractual terms live on mutable header JSONB (`VERIFIED CURRENT STATE`):** `contracts.price_schedule` and `contracts.sla_terms` (`backend/app/models/entities.py:451-452`) are stored as mutable JSONB arrays on the `contracts` master row. `contract_versions` (`entities.py:465-500`) stores lightweight header metadata (`version_number`, `amendment_code`, `title`, `status`, `effective_from`, `effective_to`, `commercial_delta`, `clause_summary`) but holds **no snapshot of price schedules, SLA terms, currency, payment terms, total contract value, or executed document references**, and has **no PostgreSQL immutability trigger**.
2. **Existing baseline data has version gaps (`VERIFIED CURRENT STATE`):** Live inspection of `supplier_contract_control` at `0006_supplier_foundation` shows `4` rows in `contracts` and only `2` rows in `contract_versions`: `2` contracts (`SLA-2026-0118` and `AERO-MSA-9001` in `backend/app/seed.py:477-549`) have **zero** version rows.
3. **Assurance engines query `contract_versions` but evaluate against mutable header state (`VERIFIED CURRENT STATE`):** Both Goods `evidence_loader.py:53,88,260-267` and Services `services/evidence_loader.py:65,110,450-455` load `contract_versions` into memory, **never resolve the point-in-time version for a transaction/work-order date**, hash mutable `evidence.contract.price_schedule` into `evidence_fingerprint`, reconcile Goods prices (`price_reconciliation.py:61`) and Services fallback prices (`rate_reconciliation.py:357`) from `evidence.contract.price_schedule`, and save `AssuranceRun` (`entities.py:767-864`) with **no `contract_version_id` foreign key**.
4. **Zero `CONTRACT` or `CONTRACT_AMENDMENT` ingestion exists (`VERIFIED CURRENT STATE`):** `SUPPORTED_ENTITY_TYPES` (`backend/app/modules/integrations/schemas.py:16-39`) covers `SUPPLIER`, `MASTER_MAPPING`, procurement, quality, invoice, payment, email, document, and services operational entities, but has **no `CONTRACT` or `CONTRACT_AMENDMENT` ingestion handler**, **no amendment workflow table**, and **no source provenance columns** on `contracts` or `contract_versions`.
5. **Frontend DTO resilience was added in Task 2D.4.5B, but `contracts.py` still leaks legacy shapes (`VERIFIED CURRENT STATE`):** `src/features/contracts/ContractDetailPage.tsx:288-383` and `src/services/contractService.ts:52-72` now guard missing `modifiedClauses`, normalize `versionNumber ?? version` and `changeSummary ?? summary`, widen `Contract.currency` to `string`, and handle negative `commercialDeltaUsd` cleanly. However, `backend/app/api/v1/contracts.py:111-124,225,328-331,368-381` still serializes money fields using Python `float(...)`, hardcodes `currency="USD"` on `POST /contracts`, omits `modifiedClauses`/`legalApprover`, and lacks `/versions`, `/amendments`, `/effective`, and `PATCH /contracts/{id}` endpoints.
6. **Target Migration `0007` Blueprint (`PROPOSED DESIGN`):** Separate long-lived **Contract Identity & Current Projection** (`contracts`), **Amendment Workflow Lifecycle** (`contract_amendments` — staging AI-extracted, CLM-received, legal-review, scheduled, executed, rejected, and withdrawn changes), and **Immutable Contract Version Snapshots** (`contract_versions` — trigger-protected snapshots linked to `documents`, `obligations`, `service_rate_cards`, `service_sla_definitions`, and `assurance_runs.contract_version_id`).

---

## 2. Current-State Model Inventory (`VERIFIED CURRENT STATE`)

Verified live row counts in local development DB `supplier_contract_control` at `0006_supplier_foundation`:
`organizations: 2` | `contracts: 4` | `contract_versions: 2` | `contracts_without_versions: 2` | `obligations: 2` (`0` missing `contract_version_id`) | `contract_documents: 2` | `assurance_runs: 3` | `service_rate_cards: 2` | `service_sla_definitions: 2` | `external_master_mappings: 2`.

### 2.1 Existing Table Inventory

| Table & Source File | PK & Tenant Isolation | Foreign Keys | Unique & Check Constraints | Mutable Fields & Overwrite Risks |
|---|---|---|---|---|
| **`contracts`** (`entities.py:411-462`, `0001:215-250`) | PK: `id` (`Uuid`). RLS policy `tenant_isolation_contracts` (`0001:730-745`). Composite unique `uq_contracts_org_id (organization_id, id)`. | `organization_id -> organizations.id`; composite `fk_contracts_org_supplier (organization_id, supplier_id) -> suppliers(organization_id, id) ON DELETE RESTRICT`. | `uq_contracts_org_number (organization_id, contract_number)`; `ck_contracts_tcv_nonneg`; `ck_contracts_ytd_nonneg`. Indexes: `organization_id`, `supplier_id`. | **High risk:** `price_schedule`, `sla_terms`, `total_contract_value`, `effective_date`, `expiration_date`, `payment_terms`, `status`, `covered_plants`, `currency` can be overwritten without creating a `ContractVersion`. **Rigid NOT NULLs:** `expiration_date`, `contract_owner`, `legal_reviewer` block evergreen/ERP contracts. **Missing:** `legal_entity_id`, `parent_contract_id`, `current_version_id`, all D-3/D-6 provenance columns. |
| **`contract_versions`** (`entities.py:465-499`, `0001:252-276`) | PK: `id` (`Uuid`). RLS policy `tenant_isolation_contract_versions`. Composite unique `uq_contract_versions_org_id`. | `organization_id -> organizations.id`; composite `fk_contract_versions_org_contract -> contracts(organization_id, id) ON DELETE CASCADE`. | `uq_contract_versions_ver (organization_id, contract_id, version_number)`. Indexes: `organization_id`, `contract_id`. | **High risk:** No `BEFORE UPDATE OR DELETE` trigger; `ondelete="CASCADE"` from `contracts`; string-only `version_number` (`v10 < v2` lexicographically); **zero snapshot columns** for prices/SLAs/TCV/currency/payment terms; no `document_id`; no `effective_to >= effective_from` check constraint; no `status` check constraint; no single-current constraint. |
| **`obligations`** (`entities.py:502-558`) | PK: `id`. RLS policy `tenant_isolation_obligations`. | Composite `fk_obligations_org_contract` (`CASCADE`); **already has composite `fk_obligations_org_version (organization_id, contract_version_id) -> contract_versions(organization_id, id) ON DELETE RESTRICT`** (`512-517`); `fk_obligations_org_verifier` (`users`). | `uq_obligations_org_id`; `ck_obligations_exposure_nonneg`. | `activation_state` defaults to `'DRAFT_AI_EXTRACTED'` (`541`) and requires human `POST /contracts/{id}/obligations/{obl_id}/verify` (`contracts.py:435`) to enter `'VERIFIED_ACTIVE'`. Lacks `obligation_key` / supersession link across versions when an obligation is amended. |
| **`documents`** (`entities.py:560-713`, `0001`, `0002`, `0005`) | PK: `id`. RLS policy `tenant_isolation_documents`. | Composite `RESTRICT` FKs to `suppliers`, `contracts` (nullable), self (`superseded_by_id`), `source_systems`, and 9 operational entities (`purchase_order_id`, `goods_receipt_id`, `quality_inspection_id`, `invoice_id`, `email_message_id`, `work_order_id`, `service_entry_sheet_id`, `milestone_id`, `sla_measurement_id`). | `uq_documents_org_code`; partial unique `uq_documents_org_src_ext (org_id, source_system_id, external_record_id)`. | Has `sha256_digest`, `storage_provider`, `storage_bucket`, `storage_key`, `source_uri`, `superseded_by_id`, `verification_state`. **Gap:** No `contract_version_id` or `document_role` distinguishing executed contract vs signed amendment vs schedule vs supporting exhibit. |
| **`assurance_runs` & `assurance_checks`** (`entities.py:767-914`, `0004`, `0005`) | PK: `id`. RLS policies `tenant_isolation_assurance_runs`, `tenant_isolation_assurance_checks`. | Composite FKs to `suppliers`, `contracts` (nullable since `0004`), `purchase_orders`, `supplier_invoices`, `service_work_orders`, `service_entry_sheets`. Checks FK to `assurance_runs` (`CASCADE`) and `obligations` (`RESTRICT`). | `uq_assurance_runs_org_code`; `uq_assurance_runs_org_dedupe`; `ck_assurance_runs_scope`; index on `evidence_fingerprint`. | Stores `result_payload` JSONB snapshot (`862`), `evidence_fingerprint`, `rule_version`, `recommended_payable` (`NUMERIC(18,4)`), `recommended_hold` (`NUMERIC(18,4)`). **Gap:** **No `contract_version_id` column or FK.** |
| **`service_rate_cards` & `service_sla_definitions`** (`services.py:90-385`, `0005`) | PK: `id`. RLS policies `tenant_isolation_service_rate_cards`, `tenant_isolation_service_sla_definitions`. | Composite `RESTRICT` FKs to `contracts` and **already have nullable composite `fk_svc_*_org_contract_ver -> contract_versions(organization_id, id) ON DELETE RESTRICT`**; plus `source_systems`, `ingestion_events`, `users`. | `uq_service_rate_cards_org_ctr_code_eff`, `uq_service_sla_defs_org_ctr_code_eff`, `effective_to >= effective_from`, `iso_4217_check_sql("currency")`, `activation_state` check (`DRAFT_AI_EXTRACTED \| VERIFIED_ACTIVE \| SUPERSEDED \| INACTIVE`). | `services_normalizer.py` currently does not resolve/populate `contract_version_id`. Rate card fallback to `Contract.price_schedule` (`rate_reconciliation.py:356-394`) reads mutable header JSONB instead of resolved version snapshot. |
| **`external_master_mappings`** (`canonical.py:182-290`, `0002`, `0006`) | PK: `id`. RLS policy `tenant_isolation_external_master_mappings`. | Composite `RESTRICT` FKs to `source_systems`, `contracts`, `plants`, `legal_entities`, `users` (`verified_by_id`, `deactivated_by_id`). | `uq_ext_master_map_org_src_type_ext`; exclusive-arc check `ck_ext_master_map_target_arc`; `mapping_status` (`ACTIVE \| INACTIVE \| DEPRECATED \| MERGED`); `is_primary_source`. | Supports `entity_type = 'CONTRACT' -> contract_id` (plus `MAP_PENDING_REPLAY` contract creation via quarantine in `mapping_service.py`), audited and SoD-enforced. Preserved untouched under Decision D-2 (`0006`). |
| **`correlation_links`** (`canonical.py:1606-1709`, `0002`, `0005`) | PK: `id`. RLS policy `tenant_isolation_correlation_links`. | Composite `RESTRICT` FKs to `purchase_orders`, `contracts` (`anchor_contract_id`), `service_work_orders`, `users` (`verified_by_id`); `SET NULL` to `assurance_cases`. | `uq_corr_links_org_edge`, entity-type allowlist `ck_corr_links_entity_types`, relationship allowlist, `ck_corr_links_no_self_loop`. | Entity allowlist covers `CONTRACT`, `PO`, `WO`, etc., **not** `CONTRACT_VERSION` or `CONTRACT_AMENDMENT` yet. |
| **`ingestion_events` & `quarantined_records`** (`canonical.py:420-553`, `0002`, `0003`, `0006`) | PK: `id`. RLS enforced. | `quarantined_records` already has nullable `resolved_contract_id` composite FK to `contracts` (`503-508`). | `ingestion_events` protected by PostgreSQL trigger `trg_ingestion_events_immutable` (`0002:1577-1612`), plus `processing_outcome` check (`0006`). | `SUPPORTED_ENTITY_TYPES` (`schemas.py:16-39`) lacks `CONTRACT` and `CONTRACT_AMENDMENT`. |

### 2.2 Financial Precision, Currency & Audit Mechanisms (`VERIFIED CURRENT STATE`)

- **Database precision:** Authoritative financial columns on `contracts`, `contract_versions`, `obligations`, `assurance_runs`, `assurance_checks`, `service_rate_cards`, and `service_sla_definitions` use PostgreSQL `NUMERIC(18, 4)` and Python `Decimal`.
- **Serializer regression gap in `contracts.py`:** `serialize_obligation` (`contracts.py:72`), `serialize_contract` (`111-124`), and `get_contract_detail` (`328-331, 365, 376, 399-400`) explicitly convert `Decimal` to `float(...)`. `contracts.py:225` hardcodes `currency="USD"` on manual `POST /contracts`.
- **Currency policy (Decision D5):** `canonical.py` and `services.py` enforce active ISO-4217 membership via `iso_4217_check_sql(...)` while `money.py` / `governance.py` remain authoritative (`EUR`, `USD`, etc. allowed only within validated ISO-4217 policy; zero implicit FX conversion).
- **Audit trail:** `audit_logs` (`entities.py`, `0001:672-728`) is protected against `UPDATE` and `DELETE` by PostgreSQL trigger `trg_audit_logs_immutable` (`prevent_audit_log_mutation()`, `ERRCODE = '55000'`). `write_audit_log()` captures `organization_id`, `actor_id`, `actor_name`, `actor_role`, `module`, `action`, `entity_type`, `entity_ref`, `before_state`, `after_state`, `request_id`.

---

## 3. Existing Contract & Amendment Lifecycle (`VERIFIED CURRENT STATE`)

1. **Contract Creation (`contracts.py:167-280`):**
   - Strictly manual-first via `POST /api/v1/contracts` (requires `contract:create` permission, supports `Idempotency-Key`).
   - Validates `expiration_date > effective_date` (`174`), checks supplier existence in org, enforces unique `(organization_id, contract_number)` (`409` on conflict), creates `Contract` (`status="Active"`, `currency="USD"` hardcoded, empty `price_schedule=[]`, `sla_terms=[]`), and automatically creates one baseline `ContractVersion` (`version_number="v1.0"`, `amendment_code="BASE"`, `title="Executed Base Agreement"`, `status="Executed Active"`, `effective_from=contract.effective_date`, `effective_to=contract.expiration_date`, `commercial_delta=0`).
2. **Contract Detail & Amendments Read (`contracts.py:283-432`):**
   - `GET /api/v1/contracts/{id}` sorts `ContractVersion` rows by `effective_from.desc()` and emits them under the key `"amendments"` with fields `id`, `contractId`, `version`, `amendmentCode`, `title`, `effectiveDate`, `commercialDeltaUsd`, `status`, `summary` (`368-381`).
   - Returns empty stub arrays for `"exceptions"`, `"goodsReceipts"`, `"workOrders"` (`382-384`).
3. **Contract Mapping Ingestion Workaround (`mapping_service.py`):**
   - External CLM/ERP contract IDs can be mapped via `POST /api/v1/integrations/master-mappings` (`entity_type="CONTRACT"`) or created manually during quarantine triage (`MAP_PENDING_REPLAY`), **not** via automated `CONTRACT` or `CONTRACT_AMENDMENT` event ingestion.
4. **Frontend UI (`ContractsPage.tsx`, `ContractDetailPage.tsx` after Task 2D.4.5B):**
   - `ContractsPage.tsx` now frames Contract Intelligence across 6 tabs (`registry`, `discovered` [`PLANNED_FUTURE`], `master-mappings`, `exceptions`, `versions` [`PLANNED_FUTURE`], `intake`).
   - `ContractDetailPage.tsx` renders `Amendments & Versions` with an explicit `PLANNED_FUTURE` versioning banner, normalized `versionNumber`/`changeSummary`, array-guarded `modifiedClauses`, negative delta display, and nullable `legalApprover` (`src/services/contractService.ts:57-71`, `src/types/completeness.ts:79-95`).

---

## 4. Identified Architecture Gaps

| # | Gap Category | Verified Defect / Missing Capability | Operational Risk |
|---|---|---|---|
| **G-1** | **Mutable Terms Header** | `contracts.price_schedule` & `sla_terms` hold live commercial terms with zero versioned snapshots on `contract_versions`. | Updating terms silently erases historical pricing/SLAs used for past shipments. |
| **G-2** | **No Immutability Enforcement** | `contract_versions` lacks a `BEFORE UPDATE OR DELETE` PostgreSQL trigger and uses `ondelete="CASCADE"` from `contracts`. | DB/API edits or deletes can alter executed contract history retroactively. |
| **G-3** | **No Version Lineage or Order** | No integer `sequence_number`, `supersedes_version_id`, or partial unique `is_current` constraint; `version_number` is an unsorted string. | Ambiguous version order (`"v10.0" < "v2.0"`), race conditions on concurrent updates, multiple active versions possible. |
| **G-4** | **No Assurance Engine Resolution** | Goods & Services `evidence_loader`s ignore `contract_versions`; `assurance_runs` lacks `contract_version_id` FK; `result_payload` fingerprints mutable `contract.price_schedule`. | Old POs/work orders evaluated after an amendment get priced against the wrong version; historical reproducibility breaks. |
| **G-5** | **No Separate Amendment State Machine** | Draft/AI-extracted/review/rejected/future-dated/withdrawn amendment workflows have no dedicated table or state transitions. | AI extraction or pre-execution proposals risk either being lost or prematurely mutating active contract projections. |
| **G-6** | **No `CONTRACT` / `CONTRACT_AMENDMENT` Ingestion** | `SUPPORTED_ENTITY_TYPES` omits `CONTRACT` & `CONTRACT_AMENDMENT`; `contracts` has zero provenance columns (`source_system_id`, `external_record_id`, `sync_status`, `last_synced_at`, D-3/D-6 locks). | Contracts cannot auto-sync from CLM/ERP or guard stale/out-of-order amendments. |
| **G-7** | **Rigid Non-Nulls & USD Hardcode** | `contracts.expiration_date`, `contract_owner`, `legal_reviewer` are `NOT NULL`; `POST /contracts` hardcodes `"USD"`. | Evergreen contracts and ERP outline agreements without legal metadata fail ingestion. |
| **G-8** | **Float Serialization & Missing APIs** | `contracts.py` casts `Decimal` to `float` and lacks `/versions`, `/versions/{vid}`, `/amendments/*`, `/effective`, `/diff`, and `PATCH /contracts/{id}`. | Precision risk on API boundaries; UI `Version History` & `Discovered Contracts` remain `PLANNED_FUTURE`. |
| **G-9** | **Document Role & Version Binding** | `documents` has `contract_id` + text `version`, no `contract_version_id` FK or typed `document_role`. | Executed PDFs vs draft amendments vs supporting schedules cannot be unambiguously verified. |
| **G-10** | **Seeded Missing Baselines** | `SLA-2026-0118` and `AERO-MSA-9001` have `0` rows in `contract_versions`. | Direct version queries fail or fall back inconsistently unless `0007` backfills baseline snapshots. |

---

## 5. Proposed Entity Relationship Diagram (`PROPOSED DESIGN — MIGRATION 0007`)

Design principle:
- **Contract Identity & Current Projection (`contracts`):** Long-lived master entity holding supplier FK, parent MSA self-FK (`parent_contract_id`), source provenance, non-commercial SCC governance annotations, and `current_version_id` (updated **only** when an authoritative version becomes effective on/before current effective date).
- **Amendment Workflow (`contract_amendments`):** Proposed, ingested, AI-extracted, or pending-review changes (`DRAFT` through `EXECUTED` / `REJECTED` / `WITHDRAWN`). Creating or AI-extracting an amendment **never** mutates `contracts` or mints a `ContractVersion` until execution & verification gates are satisfied.
- **Immutable Contract Version (`contract_versions`):** Append-only chronological snapshot (`sequence_number = 1..N`) frozen by PostgreSQL trigger `trg_contract_versions_immutable`, carrying full `price_schedule_snapshot`, `sla_terms_snapshot`, `header_terms_snapshot`, `total_contract_value_snapshot`, `currency`, and `payment_terms_snapshot`.

```mermaid
erDiagram
    ORGANIZATIONS ||--o{ SUPPLIERS : "tenant scope"
    SUPPLIERS ||--o{ CONTRACTS : "fk_contracts_org_supplier"
    LEGAL_ENTITIES ||--o{ CONTRACTS : "fk_contracts_org_legal_entity (optional)"
    SOURCE_SYSTEMS ||--o{ CONTRACTS : "fk_contracts_org_source_sys"
    CONTRACTS ||--o{ CONTRACTS : "parent_contract_id (MSA -> SOW)"
    CONTRACTS ||--o{ EXTERNAL_MASTER_MAPPINGS : "entity_type = CONTRACT"

    CONTRACTS ||--o{ CONTRACT_AMENDMENTS : "proposed & executed amendments"
    CONTRACT_VERSIONS ||--o{ CONTRACT_AMENDMENTS : "target_base_version_id / resulting_version_id"
    DOCUMENTS ||--o{ CONTRACT_AMENDMENTS : "source_document_id / executed_document_id"
    INGESTION_EVENTS ||--o{ CONTRACT_AMENDMENTS : "ingested_event_id"

    CONTRACTS ||--o{ CONTRACT_VERSIONS : "immutable ledger (seq 1..N)"
    CONTRACT_VERSIONS ||--o| CONTRACTS : "current_version_id (deferrable FK)"
    CONTRACT_VERSIONS ||--o| CONTRACT_VERSIONS : "supersedes_version_id"
    CONTRACT_AMENDMENTS ||--o| CONTRACT_VERSIONS : "originating_amendment_id"
    DOCUMENTS ||--o{ CONTRACT_VERSIONS : "executed_document_id"
    INGESTION_EVENTS ||--o{ CONTRACT_VERSIONS : "ingested_event_id"

    CONTRACT_VERSIONS ||--o{ OBLIGATIONS : "contract_version_id (RESTRICT)"
    CONTRACT_VERSIONS ||--o{ SERVICE_RATE_CARDS : "contract_version_id (RESTRICT)"
    CONTRACT_VERSIONS ||--o{ SERVICE_SLA_DEFINITIONS : "contract_version_id (RESTRICT)"
    CONTRACT_VERSIONS ||--o{ ASSURANCE_RUNS : "contract_version_id (RESTRICT)"
    CONTRACT_VERSIONS ||--o{ DOCUMENTS : "contract_version_id (RESTRICT)"
```

---

## 6. Proposed Versioning Lifecycle Diagram (`PROPOSED DESIGN`)

```mermaid
flowchart TD
    SRC["CLM / ERP / DMS Source or Authorized Fallback"] --> GATE{"CONTRACT or CONTRACT_AMENDMENT?"}
    GATE -->|"CONTRACT (New)"| SUP{"Verified ACTIVE Supplier Mapping?"}
    SUP -->|"No"| Q1["Quarantine: UNMAPPED_PARENT_SUPPLIER / UNVERIFIED_SUPPLIER_MAPPING"]
    SUP -->|"Yes"| C_INS["Tx + pg_advisory_xact_lock: Insert Contract + ContractVersion seq=1 (EXECUTED, is_current based on effective_from <= today)"]

    GATE -->|"CONTRACT_AMENDMENT"| PAR{"Base Contract & Predecessor Version Present?"}
    PAR -->|"Missing Contract"| Q2["Quarantine: MISSING_PARENT"]
    PAR -->|"Missing Predecessor Version"| Q3["Quarantine: OUT_OF_ORDER_AMENDMENT"]
    PAR -->|"Duplicate Hash"| NOOP["PROCESSED (DUPLICATE_IGNORED / STALE_UPDATE_IGNORED)"]
    PAR -->|"Hash Conflict on Existing Amendment/Version"| Q4["Quarantine: AMENDMENT_VERSION_CONFLICT"]
    PAR -->|"Valid Change"| AMD["Upsert ContractAmendment (RECEIVED / UNDER_REVIEW / APPROVED / EXECUTED / REJECTED / WITHDRAWN)"]

    AMD -->|"Missing Executed Document or Unverified AI Extraction"| HOLD["Hold on Amendment Ledger ONLY (Zero Version Minted, Zero Projection Change)"]
    AMD -->|"Authoritative Execution Verified + Backdated Conflict?"| BK{"Overlaps Prior Evaluated Period / Backdated?"}
    BK -->|"Yes"| REV["CONFLICT_REVIEW / Human Override Gate -> Optional Explicit Re-Evaluation"]
    BK -->|"No"| VER["Mint Immutable ContractVersion (seq = max+1, Frozen Snapshots)"]

    VER --> WIN{"effective_from <= evaluation_date?"}
    WIN -->|"Future (effective_from > today)"| FUT["Version State = SCHEDULED (is_current=FALSE; contracts projection UNCHANGED)"]
    WIN -->|"Active (effective_from <= today)"| ACT["Close prior effective_to, set prior is_current=FALSE & status=SUPERSEDED, set new is_current=TRUE & EFFECTIVE, project to contracts.current_version_id"]
```

---

## 7. Amendment State Machine (`PROPOSED DESIGN`)

### 7.1 Dual Separation: `ContractAmendment` Lifecycle vs `ContractVersion` State

To prevent draft proposals, AI-extracted clauses, and rejected redlines from polluting immutable executed history:

1. **`contract_amendments.amendment_state` (10 states covering Section 6 requirements):**
   - `DRAFT` — Internally drafted amendment / redline before formal submission or execution (manual fallback only).
   - `RECEIVED` — Ingested from CLM/ERP/DMS or uploaded document awaiting validation/verification.
   - `UNDER_REVIEW` — AI terms extracted or mapped; awaiting human legal/procurement review (or flagged for backdated/overlapping-date review).
   - `APPROVED` — Commercial & legal approvals recorded in CLM or SCC approval workflow, awaiting final signature/execution evidence.
   - `EXECUTED` — Signed/executed authoritative amendment verified (mints an immutable `ContractVersion` inside the same database transaction!).
   - `SCHEDULED` — Executed amendment minted into a `ContractVersion` whose `effective_from > CURRENT_DATE`; not yet the current projection.
   - `EFFECTIVE` — Executed amendment currently active (`effective_from <= CURRENT_DATE <= effective_to`).
   - `SUPERSEDED` — Previously `EFFECTIVE` amendment replaced by a newer executed amendment (`superseded_by_version_id`).
   - `REJECTED` — Rejected during review/conflict resolution; never mints a `ContractVersion`.
   - `WITHDRAWN` — Withdrawn by supplier, buyer, or source CLM prior to execution; never mints a `ContractVersion`.

2. **`contract_versions.version_status` (4 strictly execution-grade immutable ledger states):**
   - `SCHEDULED` — Executed & frozen snapshot, `effective_from > CURRENT_DATE`, `is_current = FALSE`.
   - `EFFECTIVE` — Executed & frozen snapshot currently in force (`is_current = TRUE` when latest active).
   - `SUPERSEDED` — Executed & frozen historical snapshot replaced by a successor version (`is_current = FALSE`, closed `effective_to`).
   - `TERMINATED` — Executed termination / expired version (`is_current = FALSE`, contract `status = 'Terminated'`).

### 7.2 Permitted `ContractAmendment` State Transitions

| From State | Permitted To States | Required Authoritative Evidence & Guard |
|---|---|---|
| `DRAFT` | `UNDER_REVIEW`, `WITHDRAWN` | Submitted by `PROCUREMENT_LEAD` / `ORG_ADMIN` with payload diff & source ref. |
| `RECEIVED` | `UNDER_REVIEW`, `EXECUTED`, `REJECTED`, `WITHDRAWN` | Direct transition `RECEIVED -> EXECUTED` permitted **ONLY** when ingested from an authoritative `CLM`/`ERP` source **and** payload affirms executed signature + `executed_document_id` (or source checksum + execution timestamp). AI-extracted payloads **cannot** enter `EXECUTED` directly; they enter `UNDER_REVIEW`. |
| `UNDER_REVIEW` | `APPROVED`, `REJECTED`, `WITHDRAWN` | Human legal/procurement review; backdated/overlap conflicts must resolve explicitly. |
| `APPROVED` | `EXECUTED`, `WITHDRAWN`, `REJECTED` | Execution gate (`SoD` checked: approver != executor where workflow-enforced in SCC, plus executed signature/document evidence). |
| `EXECUTED` | `SCHEDULED`, `EFFECTIVE` | Automatically assigned inside same transaction: `SCHEDULED` if `effective_from > CURRENT_DATE`, else `EFFECTIVE` (creating `resulting_version_id`). |
| `SCHEDULED` | `EFFECTIVE`, `SUPERSEDED`, `WITHDRAWN` | `SCHEDULED -> EFFECTIVE` when `CURRENT_DATE >= effective_from` (projection promotion); `WITHDRAWN` permitted only before `effective_from` if source CLM rescinds prior to active date (marks scheduled version `TERMINATED`/`CANCELLED` via audited correction). |
| `EFFECTIVE` | `SUPERSEDED` | Triggered only when a successor `EXECUTED` version becomes `EFFECTIVE` with `seq > prior.seq`. |
| `SUPERSEDED`, `REJECTED`, `WITHDRAWN` | *(Terminal)* | **No outbound transitions.** Raises HTTP `409 INVALID_AMENDMENT_TRANSITION`. |

**Critical Invariant:** An AI extraction run (`DRAFT_AI_EXTRACTED` obligations/terms) **always** stops at `UNDER_REVIEW`. Producing an executed `ContractVersion` strictly requires either:
1. Authoritative source-system assertion (`source_system.domain_type IN ('CLM', 'ERP')` explicitly marking execution metadata + `source_executed_at` + non-empty checksum / document ref), OR
2. Authorized human execution verification (`contract:verify_version` permission + SoD against AI/submitter + linked `executed_document_id` with SHA-256 checksum).

---

## 8. Deterministic Effective-Date Resolution Algorithm (`PROPOSED DESIGN`)

### 8.1 Boundary & Normalization Semantics

- **Canonical Date Basis:** Contract effective boundaries (`effective_from`, `effective_to`) are calendar `DATE`s evaluated against the business transaction's local **Plant timezone** (`Plant.timezone`), falling back to **Organization default timezone** (`Organization.default_timezone`, matching `services/evidence_loader.py:101-103`), normalized from UTC timestamps via `timestamp.astimezone(ZoneInfo(tz)).date()`.
- **Inclusive Window `[effective_from, effective_to]`:** Both start and end dates are inclusive (`effective_from <= reference_date AND (effective_to IS NULL OR reference_date <= effective_to)`), preventing midnight off-by-one gaps. When version `N+1` takes effect on `D`, predecessor version `N` closes at `effective_to = D - 1 day`.
- **Transaction Date Anchors (`D-CV-3` decision pending approval):**
  - **Goods Purchase Order / PO Invoices:** `PurchaseOrder.order_date` (commercial commitment price lock); unlinked `SupplierInvoice.invoice_date` if `purchase_order_id IS NULL`.
  - **Services Work Order:** `ServiceWorkOrder.scheduled_start_at` (localized date) or `created_at` date; **Entry Sheet / Standalone Invoice:** `ServiceEntrySheet.service_period_start` / `SupplierInvoice.invoice_date`.
- **Ambiguity / Gap Policy (Zero Silent Guesswork):**
  - `0` matching versions (`reference_date < first.effective_from`, gap between versions, terminated contract, or post-`effective_to`) -> flag `COND-NO-CONTRACT-VERSION-FOR-DATE` (`blocks_payable = True`, classification `INSUFFICIENT_EVIDENCE` or `REVIEW_REQUIRED`). **Never** silently use `contracts.current_version_id`!
  - `>= 2` matching non-superseded versions (overlapping `[effective_from, effective_to]`) -> flag `COND-AMBIGUOUS-CONTRACT-VERSION` (`blocks_payable = True`, classification `REVIEW_REQUIRED`). **Never** pick arbitrarily (`latest` or `first`).

### 8.2 Deterministic Resolution Pseudocode

```python
def resolve_contract_version_for_date(
    db: Session,
    *,
    organization_id: UUID,
    contract_id: UUID,
    reference_date: date,
) -> VersionResolutionResult:
    set_rls_org_context(db, organization_id)

    # Consider all execution-grade snapshots (historical SUPERSEDED, EFFECTIVE, or SCHEDULED
    # whose contractual effective window spans reference_date; EXCLUDE DRAFT/REJECTED/WITHDRAWN).
    candidates = db.execute(
        select(ContractVersion)
        .where(
            ContractVersion.organization_id == organization_id,
            ContractVersion.contract_id == contract_id,
            ContractVersion.version_status.in_(["EFFECTIVE", "SUPERSEDED", "SCHEDULED"]),
            ContractVersion.effective_from <= reference_date,
            or_(
                ContractVersion.effective_to.is_(None),
                ContractVersion.effective_to >= reference_date,
            ),
        )
        .order_by(ContractVersion.sequence_number.asc(), ContractVersion.id.asc())
    ).scalars().all()

    if len(candidates) == 1:
        version = candidates[0]
        # Guard: if version is TERMINATED on reference_date or contract terminated before reference_date,
        # resolve returns version alongside termination flag for deterministic compliance check.
        return VersionResolutionResult(
            status="RESOLVED",
            contract_version=version,
            blocks_payable=False,
            condition=None,
        )

    if len(candidates) > 1:
        # Overlapping effective windows detected -> NEVER guess; block affected payable calculations.
        return VersionResolutionResult(
            status="AMBIGUOUS_OVERLAP",
            contract_version=None,
            blocks_payable=True,
            condition=UnresolvedCondition(
                code="COND-AMBIGUOUS-CONTRACT-VERSION",
                category="CONTRACT",
                severity="CRITICAL",
                classification="REVIEW_REQUIRED",
                message=(
                    f"{len(candidates)} contract versions overlap on {reference_date.isoformat()}: "
                    f"{[c.version_number for c in candidates]}."
                ),
                blocks_payable=True,
            ),
        )

    # 0 matches: check if contract exists to distinguish PRE_EFFECTIVE / GAP / EXPIRED_OR_TERMINATED
    return VersionResolutionResult(
        status="NO_VERSION_FOR_DATE",
        contract_version=None,
        blocks_payable=True,
        condition=UnresolvedCondition(
            code="COND-NO-CONTRACT-VERSION-FOR-DATE",
            category="CONTRACT",
            severity="HIGH",
            classification="INSUFFICIENT_EVIDENCE",
            message=f"No executed contract version covers transaction date {reference_date.isoformat()}.",
            blocks_payable=True,
        ),
    )
```

---

## 9. Goods & Services Assurance Engine Integration (`PROPOSED DESIGN`)

Existing deterministic financial formulas in `backend/app/core/money.py`, Goods 20-rule `rules.py` / `financial_calculator.py`, and Services `service_calculator.py` / `sla_calculator.py` remain **unchanged**. Integration wires point-in-time `ContractVersion` resolution cleanly into evidence loading, reconciliation fallbacks, fingerprinting, and `AssuranceRun` persistence:

1. **Goods Assurance (`backend/app/modules/assurance/`):**
   - `evidence_loader.py`: `LoadedAssuranceEvidence` gains `resolved_contract_version: Optional[ContractVersion]` and `version_resolution_condition: Optional[UnresolvedCondition]`. Anchor date comes from `purchase_order.order_date` (or `target_invoice.invoice_date` if unlinked).
   - `compute_evidence_fingerprint()` (`evidence_loader.py:77-92`): Replace mutable `evidence.contract.price_schedule` (`L88`) with `resolvedContractVersionId`, `resolvedVersionSeq`, `resolvedPriceScheduleSnapshot`, and `resolvedCurrency`.
   - `price_reconciliation.py` (`L61`): Read SKU schedules from `resolved_contract_version.price_schedule_snapshot` when `resolved_contract_version is not None` (falling back to `contract.price_schedule` only for legacy compatibility if snapshot is missing). If `version_resolution_condition` has `blocks_payable=True`, propagate it into `PriceReconciliationOutput.unresolved_conditions` so duplicate/conflicting/missing version windows **block authoritative payable** cleanly.
   - `quantity_reconciliation.py`, `invoice_reconciliation.py`, `payment_reconciliation.py`: Continue using existing deterministic formulas against accepted quantities, credit/debit memos, and payments, anchored to the version's tolerance & currency snapshot (`header_terms_snapshot`, `currency`, `payment_terms_snapshot`).
   - `result_repository.py` (`save_evaluation_run`, `L75-103`): Populate `AssuranceRun.contract_version_id = result.contract_version_id` and serialize `contractVersionId` + `contractVersionNumber` inside `result_payload` and `_ser_run_summary` (`api/v1/assurance.py:35-56`).

2. **Services Assurance (`backend/app/modules/assurance/services/`):**
   - `services/evidence_loader.py`: Resolve `resolved_contract_version` for the target `ServiceWorkOrder`, `ServiceEntrySheet`, or `SupplierInvoice` date; filter `rate_cards` and `sla_definitions` preferentially by `contract_version_id == resolved.id` (including legacy `contract_version_id IS NULL` rows whose `[effective_from, effective_to]` overlaps cleanly).
   - `compute_service_evidence_fingerprint()` (`L93-114`): Hash `resolvedContractVersionId`, `resolvedPriceScheduleSnapshot`, `resolvedSlaTermsSnapshot`, plus filtered `rateCards` and `slaDefs`.
   - `rate_reconciliation.py` (`L356-394`): When no `ServiceRateCard` matches and fallback triggers, read `resolved_contract_version.price_schedule_snapshot` instead of mutable `evidence.contract.price_schedule`.
   - `sla_calculator.py`: Evaluate SLA response/resolution targets and credit rules from `ServiceSlaDefinition` (bound to `contract_version_id`) or `resolved_contract_version.sla_terms_snapshot`.
   - `services/result_repository.py` (`L55-84`): Persist `AssuranceRun.contract_version_id = result.contract_version_id`.

3. **Historical Reproducibility Guarantee:**
   - Because `contract_versions` snapshots are immutable and `AssuranceRun` persists `contract_version_id` + `evidence_fingerprint` + `result_payload`, a later amendment `v2.0` (`\$430/unit`) will **never** mutate `v1.0` (`\$412/unit`) or alter past `AssuranceRun` results. Re-evaluating an old PO still resolves `v1.0` and reproduces the exact historical payable and hold figures.
   - If a **retroactive amendment** explicitly supersedes a previously evaluated window after review, existing `AssuranceRun` rows remain frozen as audit evidence, and a new operator/scheduled run creates a **new** `AssuranceRun` row linked to the newly effective `contract_version_id`.

---

## 10. Document & Evidence Provenance Model (`PROPOSED DESIGN`)

### 10.1 Schema & Role Additions on `documents`
Extend existing `documents` (`entities.py:560-713`) additively with:
- `contract_version_id` (`Uuid NULL`, composite FK `(organization_id, contract_version_id) -> contract_versions(organization_id, id) ON DELETE RESTRICT`).
- `contract_amendment_id` (`Uuid NULL`, composite FK `(organization_id, contract_amendment_id) -> contract_amendments(organization_id, id) ON DELETE RESTRICT`).
- `document_role` (`String(32) NOT NULL DEFAULT 'SUPPORTING_EVIDENCE'`): check constraint allowing:
  - `'EXECUTED_CONTRACT'` (original executed MSA/contract PDF)
  - `'EXECUTED_AMENDMENT'` (countersigned amendment PDF)
  - `'PROPOSED_AMENDMENT'` (draft/redline awaiting execution)
  - `'COMMERCIAL_SCHEDULE'` (rate card / price addendum exhibit)
  - `'SIGNATURE_CERTIFICATE'` (DocuSign/Adobe Sign audit certificate)
  - `'SUPPORTING_EVIDENCE'` (COR/COA/POD/correspondence)
- `extraction_provenance` (`String(32) NOT NULL DEFAULT 'UNEXTRACTED'`): `'UNEXTRACTED' | 'AI_EXTRACTED_UNVERIFIED' | 'HUMAN_VERIFIED' | 'SOURCE_STRUCTURED'`.

### 10.2 Separation of AI Extraction vs Authoritative Execution
- AI-extracted obligations (`Obligation.activation_state = 'DRAFT_AI_EXTRACTED'`) and AI-extracted amendment diffs (`ContractAmendment.amendment_state = 'UNDER_REVIEW'`) are **advisory evidence only**.
- Existing `documents.sha256_digest`, `storage_provider`, `storage_bucket`, `storage_key`, `source_uri`, `external_record_id`, `external_version`, `superseded_by_id` remain preserved.
- Trigger `trg_contract_versions_immutable` blocks replacing `executed_document_id` once populated (`OLD.executed_document_id IS NOT NULL`), ensuring an executed version's signed binary reference can never be silently swapped.
- *Deferred beyond Migration `0007`:* Physical S3/MinIO object upload streaming, OCR workers, and pgvector embeddings remain separated from `0007` DB schema scope (matching Phase 0 / Task 2D.4.5B `PLANNED_FUTURE` boundaries).

---

## 11. Integration Gateway & Source Ownership Design (`PROPOSED DESIGN`)

Add **`CONTRACT`** and **`CONTRACT_AMENDMENT`** to `SUPPORTED_ENTITY_TYPES` (`backend/app/modules/integrations/schemas.py:16-39`) following the exact Task 2D.4.2 / Task 2D.4.4 patterns (`supplier_foundation.py`, `supplier_ingestion.py`):

| Event / Condition | Expected Handling & Quarantine Code |
|---|---|
| **Authoritative source check** | Default authoritative `domain_type IN ('CLM', 'ERP')` or explicit `config_metadata.authoritativeFor` containing `'CONTRACT'`. Non-authoritative sources (Email/QMS) quarantine as `UNMAPPED_CONTRACT_NON_AUTHORITATIVE`. |
| **New `CONTRACT` (missing/unverified supplier)** | Resolves `supplier_id` via `resolve_supplier_id()` requiring **verified ACTIVE** `ExternalEntityMapping`. Unresolved supplier quarantines `UNMAPPED_PARENT_SUPPLIER` / `UNVERIFIED_SUPPLIER_MAPPING` (auto-replayable when ERP `SUPPLIER` sync completes). |
| **Cross-supplier `contractNumber` collision** | If `uq_contracts_org_number` matches a `Contract` owned by a **different** `supplier_id`, quarantine `CONFLICTING_CONTRACT_NUMBER` (never auto-reassign supplier). |
| **Source metadata update (`CONTRACT`)** | Enforce D-3 `compare_source_freshness()` (`STALE_UPDATE_IGNORED` -> `PROCESSED` + audit log; equal-timestamp diff -> quarantine `EQUAL_TIMESTAMP_CONFLICT`). Enforce D-6 ownership: non-commercial metadata (`contractOwner`, `summary`) updates `contracts` without minting a version; commercial changes on `CONTRACT` without an explicit amendment bump quarantine as `COMMERCIAL_CHANGE_REQUIRES_AMENDMENT`. |
| **Duplicate `CONTRACT_AMENDMENT`** | Same `(source_system_id, external_event_id)` -> `DUPLICATE_IGNORED` at intake. Same `(contract_id, amendment_code / version_number)` with identical `source_payload_sha256` -> `PROCESSED` (`DUPLICATE_IGNORED`). Differing checksum -> quarantine `AMENDMENT_VERSION_CONFLICT`. |
| **Out-of-order `CONTRACT_AMENDMENT`** | Missing base contract -> quarantine `MISSING_PARENT`. Missing declared predecessor `supersedesExternalVersion` / `supersedesVersionNumber` -> quarantine `OUT_OF_ORDER_AMENDMENT` (auto-replayable when predecessor arrives!). |
| **Missing executed document (`CONTRACT_AMENDMENT`)** | If amendment claims `EXECUTED` status without `externalDocumentId` / checksum when policy requires executed document -> route amendment to `UNDER_REVIEW` (or quarantine `MISSING_EXECUTED_DOCUMENT`) instead of minting an unbacked version. |
| **Source document replacement** | Changing document hash for an already `EXECUTED` version is blocked by `trg_contract_versions_immutable`; source CLM must emit a `CORRECTION` amendment event or supersede via a new version. |
| **Manual SCC edits (`PATCH /contracts/{id}`)** | Preserves D-5/D-6: no `forceOverride`; CLM/ERP-owned commercial/date/status fields lock (`409 SOURCE_OWNED_FIELD_LOCKED`) on `INTEGRATED` contracts; only SCC governance fields (`monitoringEnabled`, `contractOwner` override notes, `complianceScorePct`) may be edited with audit logging. |
| **Webhook security & secret hygiene** | Preserves HMAC-SHA256 webhook verification (when webhooks are wired) and forbids secrets/credentials in `ingestion_events.raw_payload`, `audit_logs`, or application logs. |

---

## 12. Proposed Migration `0007` Schema (`0007_contract_versioning.py` — DESIGN ONLY)

- **Revision:** `0007_contract_versioning` (`24` chars <= `VARCHAR(32)`), `down_revision = "0006_supplier_foundation"`.
- **New table count:** `1` (`contract_amendments`, raising total tables from `49` to `50`). Preserves `0001`–`0006` completely untouched.

### 12.1 New Table: `contract_amendments` (`TENANT_SCOPED`, RLS Enforced)

```sql
CREATE TABLE contract_amendments (
    id UUID PRIMARY KEY,
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    contract_id UUID NOT NULL,
    target_base_version_id UUID NULL,
    resulting_version_id UUID NULL,
    amendment_code VARCHAR(64) NOT NULL,
    proposed_version_number VARCHAR(32) NOT NULL,
    amendment_kind VARCHAR(24) NOT NULL DEFAULT 'AMENDMENT', -- AMENDMENT|RENEWAL|TERMINATION|CORRECTION
    amendment_state VARCHAR(32) NOT NULL DEFAULT 'RECEIVED', -- 10-state FSM
    title VARCHAR(255) NOT NULL,
    change_summary TEXT NOT NULL DEFAULT '',
    effective_from DATE NOT NULL,
    effective_to DATE NULL,
    commercial_delta NUMERIC(18, 4) NOT NULL DEFAULT 0.0000,
    currency VARCHAR(8) NOT NULL DEFAULT 'USD',
    modified_clauses JSONB NOT NULL DEFAULT '[]'::jsonb,
    proposed_terms_delta JSONB NOT NULL DEFAULT '{}'::jsonb, -- SKU/SLA deltas or full proposed snapshot
    origin_type VARCHAR(24) NOT NULL DEFAULT 'INTEGRATION', -- INTEGRATION|AI_EXTRACTED|MANUAL_FALLBACK
    source_system_id UUID NULL,
    external_record_id VARCHAR(160) NULL,
    external_version VARCHAR(64) NULL,
    source_updated_at TIMESTAMPTZ NULL,
    source_payload_sha256 VARCHAR(64) NULL,
    ingested_event_id UUID NULL,
    source_document_id UUID NULL,
    executed_document_id UUID NULL,
    submitted_by_id UUID NULL,
    reviewed_by_id UUID NULL,
    approved_by_id UUID NULL,
    executed_by_id UUID NULL,
    legal_approver VARCHAR(200) NULL,
    reviewed_at TIMESTAMPTZ NULL,
    approved_at TIMESTAMPTZ NULL,
    executed_at TIMESTAMPTZ NULL,
    decision_reason TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_contract_amendments_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_contract_amendments_org_ctr_code UNIQUE (organization_id, contract_id, amendment_code),
    CONSTRAINT fk_amd_org_contract FOREIGN KEY (organization_id, contract_id)
        REFERENCES contracts(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_amd_org_base_ver FOREIGN KEY (organization_id, target_base_version_id)
        REFERENCES contract_versions(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_amd_org_res_ver FOREIGN KEY (organization_id, resulting_version_id)
        REFERENCES contract_versions(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_amd_org_src_sys FOREIGN KEY (organization_id, source_system_id)
        REFERENCES source_systems(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_amd_org_ing_evt FOREIGN KEY (organization_id, ingested_event_id)
        REFERENCES ingestion_events(organization_id, id) ON DELETE SET NULL,
    CONSTRAINT fk_amd_org_src_doc FOREIGN KEY (organization_id, source_document_id)
        REFERENCES documents(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_amd_org_exec_doc FOREIGN KEY (organization_id, executed_document_id)
        REFERENCES documents(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT ck_amd_state CHECK (amendment_state IN (
        'DRAFT','RECEIVED','UNDER_REVIEW','APPROVED','EXECUTED',
        'SCHEDULED','EFFECTIVE','SUPERSEDED','REJECTED','WITHDRAWN'
    )),
    CONSTRAINT ck_amd_dates CHECK (effective_to IS NULL OR effective_to >= effective_from),
    CONSTRAINT ck_amd_sod_review_exec CHECK (
        executed_by_id IS NULL OR submitted_by_id IS NULL OR origin_type <> 'MANUAL_FALLBACK'
        OR executed_by_id <> submitted_by_id
    )
);
CREATE UNIQUE INDEX uq_contract_amendments_org_src_ext
    ON contract_amendments (organization_id, source_system_id, external_record_id)
    WHERE source_system_id IS NOT NULL AND external_record_id IS NOT NULL;
```

### 12.2 Additive Changes to `contract_versions` (Immutable Snapshot Ledger)

Add columns to `contract_versions`:
- **Sequence, status & lineage:** `sequence_number` (`Integer NOT NULL`), `version_kind` (`String(24) NOT NULL DEFAULT 'BASE'`, check `'BASE' | 'AMENDMENT' | 'RENEWAL' | 'TERMINATION' | 'CORRECTION'`), `version_status` (`String(24) NOT NULL DEFAULT 'EFFECTIVE'`, check `'SCHEDULED' | 'EFFECTIVE' | 'SUPERSEDED' | 'TERMINATED'`), `is_current` (`Boolean NOT NULL DEFAULT FALSE`), `supersedes_version_id` (`Uuid NULL`), `originating_amendment_id` (`Uuid NULL`).
- **Execution & Document provenance:** `executed_document_id` (`Uuid NULL`), `executed_document_sha256` (`String(64) NULL`), `legal_approver` (`String(200) NULL`), `executed_at` (`DateTime(tz) NULL`), `modified_clauses` (`JSONB NOT NULL DEFAULT '[]'`).
- **Immutable Contractual Term Snapshots:** `currency` (`String(8) NOT NULL DEFAULT 'USD'`, ISO-4217 check), `total_contract_value_snapshot` (`Numeric(18, 4) NOT NULL DEFAULT 0.0000`, `>= 0`), `payment_terms_snapshot` (`String(64) NOT NULL DEFAULT 'Net 45'`), `covered_plants_snapshot` (`JSONB NOT NULL DEFAULT '[]'`), `price_schedule_snapshot` (`JSONB NOT NULL DEFAULT '[]'`), `sla_terms_snapshot` (`JSONB NOT NULL DEFAULT '[]'`), `header_terms_snapshot` (`JSONB NOT NULL DEFAULT '{}'`), `obligations_snapshot` (`JSONB NOT NULL DEFAULT '[]'`).
- **Integration provenance:** `record_origin` (`MANUAL | INTEGRATED | SEED`), `source_system_id` (`Uuid NULL`), `external_record_id` (`String(160) NULL`), `external_version` (`String(64) NULL`), `source_updated_at` (`DateTime(tz) NULL`), `source_payload_sha256` (`String(64) NULL`), `ingested_event_id` (`Uuid NULL`), `created_by_id` (`Uuid NULL`).
- **Key Constraints & Indexes:**
  - `uq_contract_versions_seq (organization_id, contract_id, sequence_number)`
  - Partial unique `uq_contract_versions_org_ctr_current ON contract_versions (organization_id, contract_id) WHERE is_current = TRUE`
  - Change `fk_contract_versions_org_contract` from `ON DELETE CASCADE` -> `ON DELETE RESTRICT`!
  - Composite `RESTRICT` FKs for `supersedes_version_id`, `originating_amendment_id`, `executed_document_id`, `source_system_id`, `created_by_id`, and `SET NULL` for `ingested_event_id`.
  - `ck_contract_versions_dates CHECK (effective_to IS NULL OR effective_to >= effective_from)` and `ck_contract_versions_seq_pos CHECK (sequence_number >= 1)`.

### 12.3 PostgreSQL Trigger `trg_contract_versions_immutable`

```sql
CREATE OR REPLACE FUNCTION prevent_contract_version_mutation()
RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'contract_versions is immutable: DELETE operations are prohibited'
            USING ERRCODE = '55000';
    END IF;

    -- Historical/executed terms, sequence numbers, snapshots, and provenance are NEVER mutable
    IF (
        NEW.id IS DISTINCT FROM OLD.id OR
        NEW.organization_id IS DISTINCT FROM OLD.organization_id OR
        NEW.contract_id IS DISTINCT FROM OLD.contract_id OR
        NEW.sequence_number IS DISTINCT FROM OLD.sequence_number OR
        NEW.version_number IS DISTINCT FROM OLD.version_number OR
        NEW.amendment_code IS DISTINCT FROM OLD.amendment_code OR
        NEW.version_kind IS DISTINCT FROM OLD.version_kind OR
        NEW.supersedes_version_id IS DISTINCT FROM OLD.supersedes_version_id OR
        NEW.originating_amendment_id IS DISTINCT FROM OLD.originating_amendment_id OR
        NEW.title IS DISTINCT FROM OLD.title OR
        NEW.effective_from IS DISTINCT FROM OLD.effective_from OR
        NEW.commercial_delta IS DISTINCT FROM OLD.commercial_delta OR
        NEW.currency IS DISTINCT FROM OLD.currency OR
        NEW.total_contract_value_snapshot IS DISTINCT FROM OLD.total_contract_value_snapshot OR
        NEW.payment_terms_snapshot IS DISTINCT FROM OLD.payment_terms_snapshot OR
        NEW.covered_plants_snapshot IS DISTINCT FROM OLD.covered_plants_snapshot OR
        NEW.price_schedule_snapshot IS DISTINCT FROM OLD.price_schedule_snapshot OR
        NEW.sla_terms_snapshot IS DISTINCT FROM OLD.sla_terms_snapshot OR
        NEW.header_terms_snapshot IS DISTINCT FROM OLD.header_terms_snapshot OR
        NEW.obligations_snapshot IS DISTINCT FROM OLD.obligations_snapshot OR
        NEW.modified_clauses IS DISTINCT FROM OLD.modified_clauses OR
        NEW.clause_summary IS DISTINCT FROM OLD.clause_summary OR
        NEW.source_payload_sha256 IS DISTINCT FROM OLD.source_payload_sha256 OR
        NEW.created_at IS DISTINCT FROM OLD.created_at
    ) THEN
        RAISE EXCEPTION 'contract_versions snapshot terms and identity fields are immutable'
            USING ERRCODE = '55000';
    END IF;

    -- Prevent replacing an already linked executed document or reopening closed effective_to
    IF OLD.executed_document_id IS NOT NULL AND NEW.executed_document_id IS DISTINCT FROM OLD.executed_document_id THEN
        RAISE EXCEPTION 'executed_document_id on contract_versions cannot be replaced once set'
            USING ERRCODE = '55000';
    END IF;
    IF OLD.effective_to IS NOT NULL AND NEW.effective_to IS DISTINCT FROM OLD.effective_to THEN
        RAISE EXCEPTION 'closed effective_to on contract_versions is immutable (create a new version)'
            USING ERRCODE = '55000';
    END IF;
    -- Permit ONLY controlled projection/window transitions:
    -- is_current toggle, SCHEDULED->EFFECTIVE->SUPERSEDED->TERMINATED, NULL->closed effective_to, NULL->executed_document_id
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
```

### 12.4 Additive Changes to `contracts`, `assurance_runs`, and `documents`

- **`contracts`:** Add `legal_entity_id`, `parent_contract_id` (self-FK), `current_version_id` (**`DEFERRABLE INITIALLY DEFERRED`** composite FK -> `contract_versions`), provenance/sync columns (`record_origin`, `source_system_id`, `external_record_id`, `external_version`, `source_updated_at`, `last_synced_at`, `last_source_payload_sha256`, `sync_status`, `provenance_metadata`, `updated_at`), and relax `expiration_date`, `contract_owner`, `legal_reviewer` to nullable. Add partial unique index `uq_contracts_org_src_ext_rec`.
- **`assurance_runs`:** Add **nullable** `contract_version_id` (`Uuid NULL`) with composite FK `fk_assurance_runs_org_contract_version (organization_id, contract_version_id) -> contract_versions(organization_id, id) ON DELETE RESTRICT` + index `ix_assurance_runs_org_ctr_ver`. Keeping it nullable is mandatory so existing pre-0007 runs and POs/invoices without a governing contract (`contract_id IS NULL`) continue persisting cleanly.
- **`documents`:** Add nullable `contract_version_id`, nullable `contract_amendment_id`, `document_role`, and `extraction_provenance` with composite `RESTRICT` FKs.
- **Locking & Ordering:** Create `contract_amendments` first (`NULL` `resulting_version_id`), extend `contract_versions` & backfill data, add `contracts.current_version_id` deferrable FK last, install `trg_contract_versions_immutable` **after** backfill, and enable RLS + `FORCE ROW LEVEL SECURITY` on `contract_amendments`.

---

## 13. Proposed Backend API Contracts (`PROPOSED DESIGN — DO NOT IMPLEMENT YET`)

All endpoints enforce JWT Bearer auth, transaction-local `set_rls_org_context`, `Decimal`-string financial serialization (zero `float` on new/versioned responses), and append-only `audit_logs`.

| Method & Path | Class | RBAC / SoD | Purpose |
|---|---|---|---|
| `GET /api/v1/contracts/{id}/versions` | Read | Any authenticated org user | Ordered chronological list (`sequence_number DESC`) with version status, effective window, `isCurrent`, `commercialDelta`, and document link. |
| `GET /api/v1/contracts/{id}/versions/{version_id}` | Read | Any authenticated org user | Full immutable version detail including `priceScheduleSnapshot`, `slaTermsSnapshot`, `headerTermsSnapshot`, `obligationsSnapshot`, `executedDocument`. |
| `GET /api/v1/contracts/{id}/effective?as_of=YYYY-MM-DD` | Read | Any authenticated org user | Executes point-in-time deterministic resolution; returns `{ status: "RESOLVED" \| "NO_VERSION_FOR_DATE" \| "AMBIGUOUS_OVERLAP", version, condition }`. |
| `GET /api/v1/contracts/{id}/versions/compare?base_id=...&target_id=...` | Read | Any authenticated org user | Deterministic structural diff of SKU prices, SLA thresholds, TCV, payment terms, and clause modifications between two snapshots. |
| `PATCH /api/v1/contracts/{id}` | Mutation | `contract:update` | D-6 governance metadata update ONLY (`monitoringEnabled`, `contractOwner`, governance notes); returns `409 SOURCE_OWNED_FIELD_LOCKED` on CLM/ERP-owned commercial/date fields. |
| `GET /api/v1/contracts/{id}/amendments` | Read | Any authenticated org user | Lists all proposed/reviewed/executed/rejected/withdrawn amendments for the contract. |
| `POST /api/v1/contracts/{id}/amendments` | Mutation | `contract:create_amendment` | Manual fallback amendment draft/submission (never auto-executed without verification + execution evidence; `Idempotency-Key`). |
| `POST /api/v1/contracts/{id}/amendments/{amd_id}/review` | Mutation | `contract:review_amendment` | Transitions `RECEIVED -> UNDER_REVIEW \| APPROVED \| REJECTED` with legal comments. |
| `POST /api/v1/contracts/{id}/amendments/{amd_id}/execute` | Mutation | `contract:verify_version` + **SoD** (`executor != submitter` / `!= reviewer`) | Authoritative human execution gate (`executed_document_id` required), minting the immutable `ContractVersion` + emitting audit event (`409` on invalid state or duplicate). |
| `POST /api/v1/contracts/{id}/amendments/{amd_id}/withdraw` | Mutation | `contract:review_amendment` | Transitions `DRAFT \| RECEIVED \| UNDER_REVIEW \| APPROVED \| SCHEDULED (before effective_from) -> WITHDRAWN`. |

**Sample Response — `GET /api/v1/contracts/{id}/versions/{version_id}`:**
```json
{
  "data": {
    "id": "ver-uuid-v2",
    "contractId": "ctr-uuid",
    "sequenceNumber": 2,
    "versionNumber": "v2.0",
    "amendmentCode": "AMD-2026-01",
    "versionKind": "AMENDMENT",
    "versionStatus": "EFFECTIVE",
    "isCurrent": true,
    "supersedesVersionId": "ver-uuid-v1",
    "originatingAmendmentId": "amd-uuid-1",
    "effectiveFrom": "2026-07-01",
    "effectiveTo": null,
    "currency": "USD",
    "totalContractValueSnapshot": "4430000.0000",
    "commercialDelta": "180000.0000",
    "paymentTermsSnapshot": "Net 45",
    "modifiedClauses": ["§4.2 Indexed Alloy Price Cap"],
    "priceScheduleSnapshot": [
      {
        "skuCode": "ALLOY-4140-BIL",
        "uom": "EA",
        "contractedUnitPrice": "149.5000",
        "maxAllowedVariancePct": "1.50"
      }
    ],
    "slaTermsSnapshot": [],
    "executedDocument": {
      "id": "doc-uuid-amd1",
      "documentCode": "DOC-MSA-2026-0041-AMD1",
      "sha256Digest": "9f86d081884c...",
      "documentRole": "EXECUTED_AMENDMENT"
    },
    "provenance": {
      "recordOrigin": "INTEGRATED",
      "sourceSystemId": "src-clm-uuid",
      "externalRecordId": "CLM-AMD-8821",
      "externalVersion": "2",
      "sourcePayloadSha256": "3b7c...",
      "executedAt": "2026-06-28T16:15:00Z"
    }
  }
}
```

---

## 14. Frontend Architecture Impact (`PROPOSED DESIGN — DO NOT MODIFY NOW`)

Inspected against existing Task 2D.4.5B Contract Intelligence components:

| Component / File | Required Future Update (Post-0007 Backend) |
|---|---|
| `src/types/contract.ts` & `src/types/completeness.ts` | Add typed DTOs for `ContractVersionDetail`, `ContractVersionDiff`, `ContractAmendmentWorkflow` (10 states), `EffectiveVersionLookupResult`, provenance metadata, and string monetary snapshot fields. |
| `src/services/contractService.ts` | Add `listVersions()`, `getVersionDetail()`, `getEffectiveVersion(contractId, asOf)`, `compareVersions()`, `updateGovernance()` (`PATCH /contracts/{id}`), and amendment lifecycle actions (`review`, `execute`, `withdraw`). |
| `src/features/contracts/ContractsPage.tsx` | Replace `PLANNED_FUTURE` banners on `Discovered Contracts` and `Version History` tabs with live data from `GET /contracts` (`recordOrigin`, `currentVersionNumber`, `lastSyncedAt`) and `GET /integrations/events` / `/contracts/{id}/versions`; keep `External Master Mappings` and `Mapping Exceptions`. |
| `src/features/contracts/ContractDetailPage.tsx` | Replace `PLANNED_FUTURE` banner on `Amendments & Versions` with: (1) **Effective Terms** header & point-in-time `As Of` date lookup selector, (2) **Amendment Timeline** (workflow queue from `RECEIVED`/`UNDER_REVIEW`/`SCHEDULED` to `EFFECTIVE`/`SUPERSEDED`), (3) **Version Diff & Snapshot Drawer** showing commercial (`priceScheduleSnapshot`), SLA (`slaTermsSnapshot`), obligation, and executed document changes, and (4) **Version Provenance** + D-6 governance editor (`PATCH /contracts/{id}`). |
| Goods & Services Workbenches (`GoodsAssurancePage.tsx`, `ServicesAssurancePage.tsx`) | Display `contractVersionNumber` / link to `/contracts/:id?version=:verId` on every persisted evaluation run and surface `COND-NO-CONTRACT-VERSION-FOR-DATE` / `COND-AMBIGUOUS-CONTRACT-VERSION` banners prominently. |

---

## 15. Security, RLS, Audit & Concurrency Design

1. **Tenant Isolation & Composite FKs:** Every FK in `contract_amendments`, `contract_versions`, `contracts`, `documents`, and `assurance_runs` includes `organization_id` (`ON DELETE RESTRICT` or `SET NULL` for optional event refs). PostgreSQL RLS (`FORCE ROW LEVEL SECURITY`) covers `contract_amendments` matching `0001`/`0002` policies (`current_setting('app.rls_bypass', true) = 'on' OR organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid`).
2. **RBAC & Separation of Duties:** Add `contract:update`, `contract:create_amendment`, `contract:review_amendment`, `contract:verify_version` in `backend/app/core/security.py` and `src/domain/permissions.ts`. Enforce SoD both in service layer (`409 CONFLICT_SOD`) and DB check constraints on `contract_amendments` (`executed_by_id <> submitted_by_id` on manual fallback).
3. **Immutable Auditing:** Every version creation, projection promotion (`is_current`), scheduled rollforward, stale-ignored event, and amendment state change writes an immutable `audit_logs` record (`before_state`, `after_state`, `request_id`).
4. **Concurrency, Ordering & Idempotency:**
   - All contract creation and amendment execution/ingestion transactions acquire a transaction-scoped lock via `acquire_advisory_lock(db, organization_id=org_id, scope=f"CONTRACT:{contract_key}")` (`pg_advisory_xact_lock`, already used in `supplier_foundation.py`).
   - Guarantees serialized `sequence_number` allocation (`max(seq) + 1`), atomic predecessor `is_current = FALSE` + successor `is_current = TRUE` swap (never violating partial unique `uq_contract_versions_org_ctr_current`), and conflict-free handling of duplicate concurrent ingestion events.
   - All write endpoints accept `Idempotency-Key` (`idempotency_keys` table), and event intake rejects differing payloads for existing `(source_system_id, external_event_id)` (`409`).

---

## 16. Data Backfill & Downgrade Strategy (`0007` Blueprint)

### 16.1 Upgrade Backfill Order (`alembic upgrade` under `app.rls_bypass = 'on'`)
1. Add nullable columns first (avoid full-table rewrite locks where defaults are constant).
2. **Synthesize missing baseline versions:** For any `Contract` with `0` rows in `contract_versions` (including `SLA-2026-0118` and `AERO-MSA-9001`), insert `v1.0` (`sequence_number=1`, `amendment_code='BASE'`, `version_kind='BASE'`, `version_status='EFFECTIVE'`, `is_current=TRUE`, snapshots copied from `contracts.*`).
3. **Backfill existing `contract_versions`:** Assign deterministic `sequence_number` via `ROW_NUMBER() OVER (PARTITION BY organization_id, contract_id ORDER BY effective_from ASC, created_at ASC, id ASC)`, populate snapshot columns from parent `contracts` (for single-version contracts, exact match; for multi-version legacy rows, copy baseline terms and set `modified_clauses = []`), map `status` to `version_status`, mark the highest active sequence `is_current = TRUE` (and earlier rows `SUPERSEDED`).
4. **Populate `contracts.current_version_id`** from `contract_versions WHERE is_current = TRUE`.
5. **Leave `assurance_runs.contract_version_id = NULL`** for pre-0007 runs (never fabricate version links retrospectively; `result_payload` preserves original outputs).
6. Apply `NOT NULL`, `CHECK`, partial unique indexes, deferrable FK, RLS policies, and install `trg_contract_versions_immutable` **last**.

### 16.2 Reversible `downgrade()` & Limitations
- Drop `trg_contract_versions_immutable`, `contract_amendments`, `assurance_runs.contract_version_id`, `documents.contract_version_id`, `contracts.current_version_id` & provenance columns, and new `contract_versions` snapshot/sequence columns.
- Coalesce nullable `contracts.expiration_date` (`effective_date + 365 days`), `contract_owner` (`''`), `legal_reviewer` (`''`) before restoring `NOT NULL`.
- Restore `fk_contract_versions_org_contract` `ON DELETE CASCADE` (`0001` parity).
- **Downgrade limitation:** Any multi-version snapshot history (`price_schedule_snapshot`, `sla_terms_snapshot`) and `contract_amendments` review audit trail introduced after `0007` upgrade will be dropped cleanly on downgrade, so PostgreSQL backup (`pg_dump`) is mandatory before production upgrade/downgrade.

---

## 17. Architecture Decisions Requiring Explicit User Approval

| Decision ID | Topic | Recommended Option | Alternative Options | Advantages & Trade-Offs |
|---|---|---|---|---|
| **D-CV-1** | **Version Identity & Sequence** | UUID `id` + monotonic integer `sequence_number` (`>= 1`, unique per `(org, contract)`) + display `version_number` string | String-only `version_number` sorting; semantic version parser | **Advantage:** Advisory-locked integer guarantees unambiguous ordering (`v10 > v2`) and DB uniqueness. **Risk:** Out-of-order amendments must quarantine until predecessor sequence resolves. |
| **D-CV-2** | **Amendment-to-Version Relationship** | **Dedicated `contract_amendments` workflow table + append-only `contract_versions` snapshot ledger (`0..1` executed -> version)** | Single overloaded `contract_versions` table holding `DRAFT`/`REJECTED`/`AI_EXTRACTED` rows | **Advantage:** Keeps `contract_versions` purely execution-grade and strongly immutable; keeps drafts/rejections/AI diffs cleanly isolated. **Consequence:** Adds `1` new RLS table (`50` tables total). |
| **D-CV-3** | **Current Contract Projection (`contracts`)** | Update `contracts.current_version_id` + summary fields only when an executed version has `effective_from <= CURRENT_DATE` (enforced via partial unique `is_current = TRUE`) | Recompute `contracts` dynamically on every read with no `current_version_id` | **Advantage:** Fast list/join queries & full backward compatibility with existing 16 FK tables. **Consequence:** Requires idempotent date-rollforward promotion when a `SCHEDULED` future version reaches `effective_from`. |
| **D-CV-4** | **Goods & Services Date Anchor** | Goods: **`PurchaseOrder.order_date`** (fallback `SupplierInvoice.invoice_date` if unlinked); Services: **`ServiceWorkOrder.scheduled_start_at` / `created_at`** (fallback `ServiceEntrySheet.service_period_start` / `invoice_date`), localized to Plant/Org TZ | Invoice date or Goods Receipt date for all domains | **Advantage:** Aligns with procurement contract law (unit price locks at PO / Work Order issuance unless explicitly indexed). **Consequence:** Blanket/indexed pricing on delivery date would require future contract clause flag (`pricing_anchor`). |
| **D-CV-5** | **Future-Dated Amendments** | Mint `ContractVersion` with `version_status='SCHEDULED'`, `is_current=FALSE`; **never** touch `contracts` current projection before `effective_from`; evaluate dynamically in `evidence_loader` + rollforward job | Hold future amendments out of `contract_versions` until effective date | **Advantage:** Future terms are immutable & inspectable early without corrupting current assurance runs. **Risk:** Requires clear UI `SCHEDULED` badge so users don't mistake future prices for active prices. |
| **D-CV-6** | **Retroactive / Backdated Amendments** | Route backdated amendments (`effective_from < current.effective_from`) to `UNDER_REVIEW` (conflict review); require authorized override + **never** auto-mutate old `AssuranceRun`s | Auto-overwrite effective windows and delete historical runs | **Advantage:** Protects financial audit integrity; creates new explicitly version-linked re-evaluation runs when approved. |
| **D-CV-7** | **Overlapping Effective Periods** | Prevent in write/ingestion path; if encountered in resolver, emit **`COND-AMBIGUOUS-CONTRACT-VERSION`** and **block payable calculations** | Pick latest `sequence_number` or lowest unit price automatically | **Advantage:** Zero silent guesswork on conflicting contracts. **Consequence:** Affected PO/invoice holds payment until legal resolves overlap. |
| **D-CV-8** | **Snapshot Representation** | Hybrid: self-contained JSONB snapshots (`price_schedule_snapshot`, `sla_terms_snapshot`, `header_terms_snapshot`) on `contract_versions` + normalized child links (`Obligation.contract_version_id`, `ServiceRateCard.contract_version_id`, `ServiceSlaDefinition.contract_version_id`) | Fully normalized new child tables duplicating `ServiceRateCard`/`ServiceSlaDefinition` | **Advantage:** Reuses existing normalized child FKs (zero duplication!) while capturing complete Goods price schedules and commercial metadata immutably per version. |
| **D-CV-9** | **Historical `AssuranceRun` Backfill** | Keep pre-0007 `assurance_runs.contract_version_id = NULL` (or populate only where unambiguous, preserving frozen `result_payload`) | Force synthetic re-run or fail migration on NULL | **Advantage:** 100% preserves historical evaluation fidelity & audit immutability. |
| **D-CV-10** | **Database Immutability Strategy** | PostgreSQL trigger `trg_contract_versions_immutable` allowing only controlled state/end-date/`document_id` transitions and blocking all `DELETE` / term-snapshot updates (`SQLSTATE 55000`) | Application-layer ORM checks only | **Advantage:** Defense-in-depth consistent with `trg_audit_logs_immutable` & `trg_ingestion_events_immutable`. |

---

## 18. Risk & Unresolved Question Register

1. **SKU Delta Patch vs Full Snapshot from CLM (`D-CV-1`):** Confirm whether real/simulated CLM amendment events supply full replacement `priceScheduleSnapshot` arrays, or SKU-level add/update/remove patch operations merged onto the predecessor version snapshot (recommended: support both, materializing a full snapshot on `contract_versions`).
2. **Legacy `/contracts` `float` Compatibility (`contracts.py`):** Confirm whether Milestone 1 frontend consumers/tests allow migrating `/contracts` list/detail numeric fields to decimal strings immediately alongside `0007`, or keeping legacy `float` aliases temporarily while new `/versions` & `/amendments` endpoints are strictly `Decimal`-string.
3. **Price Schedule Versioning on Goods vs Services (`rate_reconciliation.py`):** Confirm whether a `ServiceRateCard` without explicit `contract_version_id` remains eligible across versions if its `[effective_from, effective_to]` overlaps, or whether `0007` should require explicit `contract_version_id` binding for newly ingested rate cards/SLAs.
4. **Evidence Fingerprint Evolution:** Switching Goods & Services `compute_*_evidence_fingerprint()` from `contract.price_schedule` to `resolved_contract_version` means new runs produce new versioned fingerprints while legacy `AssuranceRun`s remain intact.

---

## 19. Implementation Roadmap (Post-Approval Sequence)

1. **Step 1 — Migration `0007` & Core Versioning Models:** Implement `0007_contract_versioning.py` (`contract_amendments`, immutable `contract_versions`, `contracts` projection/provenance, `assurance_runs.contract_version_id`, `documents.contract_version_id`, `trg_contract_versions_immutable`, backfill), update ORM models, run round-trip & trigger security tests on `supplier_contract_control_test`.
2. **Step 2 — Versioning Services, State Machine & Ingestion:** Implement `contract_versioning.py` (FSM + advisory-locked sequence allocator + scheduled rollforward), `contract_ingestion.py` (`CONTRACT` & `CONTRACT_AMENDMENT` handlers with D-3/D-6 & out-of-order replay), and `/contracts/{id}/versions`, `/amendments/*`, `/effective`, `/diff`, `PATCH /contracts/{id}` APIs.
3. **Step 3 — Assurance Engine Traceability Wiring:** Wire deterministic `resolve_contract_version_for_date()` into Goods & Services `evidence_loader`, `price_reconciliation`, `rate_reconciliation`, `compute_*_evidence_fingerprint`, and `save_*_evaluation_run` (`AssuranceRun.contract_version_id`).
4. **Step 4 — Frontend Contract Intelligence Versioning UI:** Connect `ContractsPage`, `ContractDetailPage`, and Goods/Services workbenches to live `/versions`, `/amendments`, `/effective`, `/diff`, and provenance badges; remove remaining `PLANNED_FUTURE` version banners.

---

*Verified Strictly Read-Only: No code, migrations, database records, dependencies, services, or Git state were altered during this audit.*
