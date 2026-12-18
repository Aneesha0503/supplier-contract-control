# Task 2D.4.5A — Contract Versioning & Amendment Intelligence Design Audit

- **Product:** SCC — Supplier Contract Control (*Agentic Platform for Supplier Contract Compliance & Assurance*)
- **Repository:** `https://github.com/Aneesha0503/supplier-contract-control` (branch `main`, audited against uncommitted working tree post-Task 2D.4.4)
- **Task Type:** Strictly READ-ONLY repository audit and architecture/migration design (`0007_contract_versioning.py` design only — zero code, model, migration, database, or frontend modifications)
- **Date:** 2026-12-17

> **Capability Classification Legend**
> - `IMPLEMENTED AND VERIFIED` — Live FastAPI + PostgreSQL implementation exercised and backed by verified automated tests.
> - `IMPLEMENTED BUT NOT INTEGRATED` — Data column, loader query, or UI contract exists in code, but is unwired or bypassed in live execution.
> - `PARTIALLY IMPLEMENTED` — Structural scaffolding exists, but key versioning, snapshot, ingestion, or immutability invariants are absent.
> - `NOT IMPLEMENTED` — Missing from schema, normalizer, assurance engines, APIs, and/or UI.

---

## 1. Executive Summary

While **suppliers** now have an integration-first foundation, provenance columns, D-1 candidate quarantine, D-3 stale handling, and D-6 field ownership (`0006_supplier_foundation` + Task 2D.4.4), **contracts remain manual-first, flat-projected records lacking immutable historical snapshots**.

Key audit conclusions:
1. **`contracts` + `contract_versions` scaffolding is only `PARTIALLY IMPLEMENTED`:** Both tables exist since Migration `0001`, and `POST /api/v1/contracts` auto-creates a `v1.0 BASE` row (`contracts.py:241-254`). However, `contracts.price_schedule` and `contracts.sla_terms` live as **mutable JSONB columns on the parent `contracts` table** (`entities.py:451-452`). Updating them in place silently erases historical terms.
2. **Assurance engines query versions but ignore them (`IMPLEMENTED BUT NOT INTEGRATED`):** Both Goods `evidence_loader.py:53,260-267` and Services `services/evidence_loader.py:65,450-455` load `contract_versions` into memory, **never resolve an effective version for the transaction date**, compute SHA-256 `evidence_fingerprint` from mutable `evidence.contract.price_schedule` (`88` / `110`), reconcile prices directly from `evidence.contract.price_schedule` (`price_reconciliation.py:61`, `rate_reconciliation.py:357`), and save `AssuranceRun` with **no `contract_version_id` FK**.
3. **Seeded baseline gap verified in `seed.py`:** `ctr_steel` (`MSA-2026-0041`) has one `ContractVersion` row (`ver_steel_v1`), whereas `ctr_maint` (`SLA-2026-0118`) and `ctr_aero` (`AERO-MSA-9001`) have **zero `ContractVersion` rows** (`seed.py:442-549`). Any Migration `0007` backfill must synthesize initial `v1.0 BASE` snapshots for contracts lacking version rows.
4. **No external `CONTRACT` or `CONTRACT_AMENDMENT` ingestion (`NOT IMPLEMENTED`):** `SUPPORTED_ENTITY_TYPES` (`schemas.py:16-39`) supports `MASTER_MAPPING (CONTRACT)` and `SUPPLIER`, but neither `CONTRACT` nor `CONTRACT_AMENDMENT`.
5. **Frontend DTO bugs verified (`PARTIALLY IMPLEMENTED`):** `ContractDetailPage.tsx:312-353` expects `versionNumber`, `changeSummary`, `modifiedClauses[]`, and `legalApprover`, which conflict with `contracts.py:368-381` (`version`, `summary`, omitted `modifiedClauses`, omitted `legalApprover`), creating a runtime crash risk on `row.original.modifiedClauses.map(...)` and misrendering negative amendment deltas as `'Terms Only ($0)'`.

**Design Goal for Migration `0007` (`PROPOSED DESIGN`):** Keep `contracts` as the fast current-effective projection while turning `contract_versions` into an **immutable, append-only ledger of effective-dated commercial/SLA/obligation snapshots** protected by PostgreSQL triggers (`trg_contract_versions_immutable`), integer `sequence_number` ordering, a partial unique `is_current` constraint, and `assurance_runs.contract_version_id` composite FK traceability.

---

## 2. Existing Contract Architecture

| Layer | Component | Current Behavior | Classification |
|---|---|---|---|
| **Master Entity** | `Contract` (`entities.py:390-463`) | Stores `contract_number`, `supplier_id`, `status`, `currency`, `total_contract_value`, `ytd_invoiced_spend`, `effective_date`, `expiration_date`, `payment_terms`, and mutable JSONB `price_schedule` & `sla_terms`. Missing `legal_entity_id`, `parent_contract_id`, `current_version_id`, and all source provenance/sync columns (`source_system_id`, `external_record_id`, `external_version`, `source_updated_at`, `last_synced_at`, `record_origin`, `sync_status`, `updated_at`). | `PARTIALLY IMPLEMENTED` |
| **Version History** | `ContractVersion` (`entities.py:465-500`) | Stores string `version_number`, `amendment_code`, `title`, `status`, `effective_from`, `effective_to`, signed `commercial_delta`, `clause_summary`. Missing `sequence_number`, `supersedes_version_id`, `is_current`, term/SLA JSONB snapshots, `modified_clauses`, `document_id`, `legal_approver`, provenance columns, and immutability trigger. | `PARTIALLY IMPLEMENTED` |
| **Obligations** | `Obligation` (`entities.py:502-558`) | Already has nullable `contract_version_id` composite FK (`ondelete="RESTRICT"`), `activation_state` (`DRAFT_AI_EXTRACTED` vs `VERIFIED_ACTIVE`), `verified_by_id`, `verified_at`, and `estimated_exposure`. | `IMPLEMENTED AND VERIFIED` (for manual/seeded verification; auto-extraction `NOT IMPLEMENTED`) |
| **Service Masters** | `ServiceRateCard` & `ServiceSlaDefinition` (`services.py:185,356`) | Both already carry nullable `contract_version_id` composite FKs (`ondelete="RESTRICT"`). Currently `services_normalizer.py` does not bind `contract_version_id` during ingestion. | `IMPLEMENTED BUT NOT INTEGRATED` |
| **External Mapping** | `ExternalMasterMapping` (`canonical.py:182-271`) | Enforces `entity_type = 'CONTRACT'` → `contract_id` via `ck_ext_master_map_target_arc`; Task 2D.4.4 added `PATCH /master-mappings/{id}` lifecycle + `MAP_PENDING_REPLAY` contract creation. Lacks `CONTRACT_AMENDMENT` / version provenance linkage. | `IMPLEMENTED AND VERIFIED` |
| **Assurance Persistence** | `AssuranceRun` (`entities.py:760+`) | Composite FK to `(organization_id, contract_id)` only (nullable since `0004`); snapshots full evaluation into `result_payload` JSONB, **no native `contract_version_id` column/FK**. | `PARTIALLY IMPLEMENTED` |
| **Ingestion Gateway** | `schemas.py` / `normalizer.py` | 19 `SUPPORTED_ENTITY_TYPES` (`SUPPLIER` + 18 previous). Zero `CONTRACT` or `CONTRACT_AMENDMENT` ingestion handlers. | `NOT IMPLEMENTED` |

---

## 3. Existing Model and API Inventory

### 3.1 Database Tables & Foreign Keys Referencing `contracts` / `contract_versions`
Verified across `entities.py`, `canonical.py`, and `services.py`:
- **Tables with FK to `contracts` (16 tables):**
  - Core (`entities.py`): `ContractVersion` (`CASCADE`), `Obligation` (`CASCADE`), `Document` (`RESTRICT`), `Transaction`, `AssuranceRun` (`RESTRICT`, nullable), `AssuranceCase` (`RESTRICT`).
  - Procurement/Canonical (`canonical.py`): `ExternalMasterMapping` (`RESTRICT`), `QuarantinedRecord` (`RESTRICT`), `PurchaseOrder` (`RESTRICT`, nullable), `NonConformanceReport` (`RESTRICT`), `SupplierInvoice` (`RESTRICT`, nullable), `SupplierEmailMessage` (`RESTRICT`), `CorrelationLink` (`RESTRICT`).
  - Services (`services.py`): `ServiceRateCard`, `ServiceSlaDefinition`, `ServiceWorkOrder`, `ServiceMilestone`, `ServiceEntrySheet`, `ServiceTimesheet`, `ServiceIncident`, `ServiceSlaMeasurement`.
- **Tables with FK to `contract_versions` (3 tables today):**
  - `Obligation` (`entities.py:513-516`, `ondelete="RESTRICT"`)
  - `ServiceRateCard` (`services.py:110-112`)
  - `ServiceSlaDefinition` (`services.py:250-252`)
- **Existing Uniqueness & Check Constraints (`0001_milestone_1_foundation.py:238-274`):**
  - `contracts`: `uq_contracts_org_id (organization_id, id)`, `uq_contracts_org_number (organization_id, contract_number)` *(does not include `supplier_id` — cross-supplier duplicate contract numbers must be quarantined)*, `ck_contracts_tcv_nonneg`, `ck_contracts_ytd_nonneg`.
  - `contract_versions`: `uq_contract_versions_org_id (organization_id, id)`, `uq_contract_versions_ver (organization_id, contract_id, version_number)`. **Note:** `contract_versions` has NO `CHECK (effective_to IS NULL OR effective_to >= effective_from)` and NO status check constraint!
  - **Existing `NOT NULL` rigidity on `contracts`:** `title`, `contract_type`, `total_contract_value`, `effective_date`, `expiration_date`, `contract_owner`, `legal_reviewer` are all `NOT NULL` with no default — blocking evergreen CLM contracts (`expiration_date = NULL`) or partial ERP outline agreements (`OA-4600018291` missing legal reviewer).

### 3.2 Existing Backend Contract Endpoints (`backend/app/api/v1/contracts.py`)
1. `GET /api/v1/contracts` (`132`): Filters `search`, `status`, `contract_type`, `supplier_id`. Sorts by `contract_number`. **Gaps:** In-memory search loop (`155-162`), N+1 queries per contract in `serialize_contract()` (`80-129`), serializes `totalContractValueUsd`, `ytdInvoicedSpendUsd`, `identifiedExposureUsd`, `recoveredToDateUsd` as Python `float(...)` (`111-124`).
2. `POST /api/v1/contracts` (`167`): Manual-first creation (`contract:create` permission, `Idempotency-Key` supported). Requires `expiration_date > effective_date` (`174`). Hardcodes `currency="USD"` (`225`). Creates `v1.0 BASE` `ContractVersion` (`241-254`).
3. `GET /api/v1/contracts/{contract_id}` (`283`): Returns `contract`, `utilizationPct`, `daysUntilExpiration` (crashes if `expiration_date` becomes `None`!), `enrichedPriceSchedule` (downcast `Decimal` → `float` at `328-331`), `amendments` (sorted `effective_from.desc()` at `341`), empty stub arrays `exceptions`/`goodsReceipts`/`workOrders` (`382-384`), `assuranceCases`, `documents`.
4. `POST /api/v1/contracts/{contract_id}/obligations/{obligation_id}/verify` (`435`): `IMPLEMENTED AND VERIFIED` human verification gate (`obligation:verify_activate`).

*Missing endpoints (`NOT IMPLEMENTED`):* `PATCH /api/v1/contracts/{id}`, `GET /api/v1/contracts/{id}/versions`, `GET /api/v1/contracts/{id}/versions/{version_id}`, `GET /api/v1/contracts/{id}/versions/diff`, controlled fallback `POST /api/v1/contracts/{id}/versions`.

---

## 4. Contract Versioning Data Model Proposal (`PROPOSED DESIGN`)

**Architectural Principle:** `contracts` is the **current effective summary/projection** (preserving existing foreign keys from all 16 referencing tables and existing API compatibility), while `contract_versions` is the **immutable, chronological ledger of contractual truth**. A version's terms are frozen at execution/supersession and **never overwritten in place**.

### 4.1 Immutable `ContractVersion` Extended Schema
Keep all existing `contract_versions` columns and add:
- **Ordering & Lineage:**
  - `sequence_number` (`Integer NOT NULL`, unique per `(organization_id, contract_id)` via `uq_contract_versions_seq`) — guarantees exact deterministic chronology (`v10 > v2`).
  - `supersedes_version_id` (`Uuid NULL`, composite FK `(organization_id, supersedes_version_id)` → `contract_versions`, `ondelete="RESTRICT"`).
  - `is_current` (`Boolean NOT NULL DEFAULT FALSE`) enforced by **partial unique index** `uq_contract_versions_org_ctr_current ON (organization_id, contract_id) WHERE is_current = TRUE` — guarantees at most one active current projection per contract.
  - `version_kind` (`String(24) NOT NULL DEFAULT 'BASE'`, check `'BASE' | 'AMENDMENT' | 'RENEWAL' | 'TERMINATION' | 'CORRECTION'`).
- **Governance & Provenance:**
  - `approval_state` (`String(32) NOT NULL DEFAULT 'EXECUTED'`, check `'DRAFT' | 'PENDING_REVIEW' | 'APPROVED' | 'EXECUTED' | 'SUPERSEDED' | 'CANCELLED' | 'CONFLICT_REVIEW'`).
  - `legal_approver` (`String(200) NULL`).
  - `executed_at` (`DateTime(timezone=True) NULL`).
  - `document_id` (`Uuid NULL`, composite FK `(organization_id, document_id)` → `documents`, `ondelete="RESTRICT"`).
  - `modified_clauses` (`JSONB NOT NULL DEFAULT '[]'`).
  - Source provenance: `record_origin` (`MANUAL | INTEGRATED | SEED`), `source_system_id` (composite FK → `source_systems`), `external_record_id`, `external_version`, `source_updated_at`, `source_payload_sha256`, `ingested_event_id` (composite FK → `ingestion_events`).
- **Immutable Term Snapshots (Zero reliance on mutable header JSONB for history!):**
  - `currency` (`String(8) NOT NULL DEFAULT 'USD'`).
  - `total_contract_value_snapshot` (`Numeric(18, 4) NOT NULL DEFAULT 0.0000`, `>= 0`).
  - `payment_terms_snapshot` (`String(64) NOT NULL DEFAULT 'Net 45'`).
  - `covered_plants_snapshot` (`JSONB NOT NULL DEFAULT '[]'`).
  - `price_schedule_snapshot` (`JSONB NOT NULL DEFAULT '[]'`) — authoritative SKU unit prices, UOM, max variance %, effective SKU pricing at that version.
  - `sla_terms_snapshot` (`JSONB NOT NULL DEFAULT '[]'`) — authoritative SLA metrics & credit rules at that version.
  - `header_terms_snapshot` (`JSONB NOT NULL DEFAULT '{}'`) — contract type, renewal terms, notice days, freight/incoterms, surcharge cap formulas, non-standard commercial metadata.
  - `obligations_snapshot` (`JSONB NOT NULL DEFAULT '[]'`) — lightweight snapshot of clause refs/thresholds bound to this version (`Obligation` rows also link natively via `Obligation.contract_version_id`).

### 4.2 Normalized `Contract` Parent Header Additions
Add to `contracts`:
- Hierarchy & current projection pointer: `legal_entity_id` (`Uuid NULL`, composite FK), `parent_contract_id` (`Uuid NULL`, composite self-FK for Master MSA → Child SOW/Addendum hierarchy), `current_version_id` (`Uuid NULL`, **DEFERRABLE INITIALLY DEFERRED** composite FK → `contract_versions`).
- Source provenance & freshness (mirroring `0006` supplier pattern): `record_origin` (`MANUAL | INTEGRATED | SEED`), `source_system_id`, `external_record_id`, `external_version`, `source_updated_at`, `last_synced_at`, `last_source_payload_sha256`, `sync_status`, `provenance_metadata`, `updated_at`.
- Relax `expiration_date`, `contract_owner`, `legal_reviewer` to `NULL` so evergreen or partial CLM/ERP outline agreements can ingest without invented placeholders.

### 4.3 Database Immutability Trigger (`trg_contract_versions_immutable`)
Enforce at PostgreSQL level (`BEFORE UPDATE OR DELETE`):
- `DELETE` on any non-`DRAFT` `ContractVersion` raises SQLSTATE `'55000'` (`contract_versions is immutable`).
- When `OLD.approval_state IN ('EXECUTED', 'SUPERSEDED', 'CANCELLED')`, **forbid updates** to all term snapshots, `version_number`, `sequence_number`, `amendment_code`, `effective_from`, `commercial_delta`, `currency`, `source_*`, `supersedes_version_id`, and `modified_clauses`.
- Permit **only** controlled state/projection transitions:
  - `is_current`: `TRUE -> FALSE` (when superseded or expired/terminated)
  - `approval_state`: `'EXECUTED' -> 'SUPERSEDED'` (or `'DRAFT'/'PENDING_REVIEW' -> 'EXECUTED'/'CANCELLED'`)
  - `effective_to`: closing an open-ended `NULL` effective end date when superseded
  - `document_id`: attaching the executed artifact when `OLD.document_id IS NULL`.

---

## 5. Amendment Lifecycle and Effective-Date Rules

### 5.1 Lifecycle States & Effective Window Mechanics

| Scenario | Behavior & Target Resolution |
|---|---|
| **1. Original Executed Contract** | Creates `Contract` + `ContractVersion` (`seq=1`, `version_number='v1.0'`, `amendment_code='BASE'`, `version_kind='BASE'`, `approval_state='EXECUTED'`, `is_current=TRUE`), populates all snapshots, sets `contracts.current_version_id`. |
| **2. Executed Amendment (Active Today)** | `effective_from <= evaluation_date` (or `today`). Acquires `pg_advisory_xact_lock`, validates predecessor, sets previous current version `is_current=FALSE` & `approval_state='SUPERSEDED'` & closes `prev.effective_to = min(prev.effective_to, new.effective_from - 1 day)` (if open/later), inserts `seq = prev + 1` with `supersedes_version_id = prev.id`, `is_current=TRUE`, projects new `price_schedule_snapshot`, `sla_terms_snapshot`, `total_contract_value_snapshot`, and `current_version_id` onto `contracts`. |
| **3. Future-Dated Amendment (`effective_from > today`)** | Persisted as `ContractVersion` with **`approval_state='APPROVED'` or `'EXECUTED'`, `is_current=FALSE`**! **MUST NOT overwrite `contracts.current_version_id` or `contracts.price_schedule` before `effective_from`.** Wait until a transaction date `>= effective_from` or scheduled effective-date rollforward promotes it. |
| **4. Amendment Superseding Earlier Amendment** | Sets `supersedes_version_id` to the exact predecessor version ID (explicit chain `v1.0 <- v2.0 <- v3.0`), preserving full lineage across partial/cumulative schedules. |
| **5. Cancelled / Withdrawn Amendment** | Recorded with `approval_state='CANCELLED'` and `is_current=FALSE`. Never promoted to current, never alters `contracts` projection or prior `EXECUTED`/`SUPERSEDED` versions. |
| **6. Backdated Amendment (`effective_from < current_version.effective_from` OR overlaps previously evaluated period)** | **Requires review (`approval_state='CONFLICT_REVIEW'` or quarantined `BACKDATED_AMENDMENT_REVIEW`)** rather than silently rewriting past terms. Existing `AssuranceRun`s remain untouched; operator/workflow must explicitly approve supersession and trigger version-tagged re-evaluation if retroactive settlement applies. |
| **7. Overlapping Effective Periods** | Two non-cancelled active versions with overlapping `[effective_from, effective_to]` ranges without explicit supersession are prevented by service invariant (closing predecessor `effective_to`) or quarantined as `OVERLAPPING_EFFECTIVE_WINDOW`. If an engine ever encounters >1 matching version for a `transaction_date`, it **MUST NOT guess** — emit `AMBIGUOUS_CONTRACT_VERSION` (`INSUFFICIENT_EVIDENCE` / `REVIEW_REQUIRED`). |
| **8. Conflicting Source Versions** | Same `(contract_id, version_number)` or `(contract_id, sequence_number)` with identical `source_payload_sha256` → idempotent `NO_OP` (`PROCESSED`); differing `source_payload_sha256` → quarantine `AMENDMENT_VERSION_CONFLICT` (`409` or `QUARANTINED`, never overwrite). |
| **9. Termination & Expiry** | Termination amendment (`version_kind='TERMINATION'`) sets `contracts.status='Terminated'`, closes `effective_to` on active version (non-destructive; never deletes `contracts` or open `AssuranceCase`s). Expiry beyond `expiration_date` surfaces expired status on post-expiry transactions via deterministic rule checks. |

### 5.2 Deterministic Point-in-Time Version Resolution Rule
Given a canonical `contract_id` and transaction `reference_date` (e.g., Goods `PurchaseOrder.order_date`, Goods `SupplierInvoice.invoice_date` if unlinked to PO, Services `WorkOrder`/`ServiceEntrySheet` service period start):
1. Query all `ContractVersion` rows for `(organization_id, contract_id)` with `approval_state IN ('EXECUTED', 'SUPERSEDED')` where `effective_from <= reference_date AND (effective_to IS NULL OR reference_date <= effective_to)`.
2. **If 1 match:** Use that exact `ContractVersion` and its `price_schedule_snapshot`, `sla_terms_snapshot`, `payment_terms_snapshot`, and `total_contract_value_snapshot`. Persist its `id` on `AssuranceRun.contract_version_id`.
3. **If >1 matches (overlap):** Do **NOT** pick arbitrarily — flag `COND-AMBIGUOUS-CONTRACT-VERSION` (`blocks_payable=True`, `REVIEW_REQUIRED`, `contract_version_id = None` unless resolved).
4. **If 0 matches:** Do **NOT** silently fall back to `current_version` if `reference_date` falls outside all version windows — flag `COND-NO-CONTRACT-VERSION-FOR-DATE` (`INSUFFICIENT_EVIDENCE`, e.g., pre-effective-date PO or post-expiration spend).

---

## 6. Contract Ingestion Event Design (`PROPOSED DESIGN`)

Add **`CONTRACT`** and **`CONTRACT_AMENDMENT`** to `SUPPORTED_ENTITY_TYPES` (`schemas.py:16-39`).

### 6.1 `CONTRACT` Event Envelope
- **Authoritative Sources (`CON`):** `domain_type IN ('CLM', 'ERP')` or `source_systems.config_metadata.authoritativeFor` containing `'CONTRACT'`. Non-authoritative sources (QMS/Email) attempting to create a contract quarantine as `UNMAPPED_CONTRACT_NON_AUTHORITATIVE`.
- **Required `rawPayload` Fields:** `externalContractId` (fallback `event.externalRecordId`), `contractNumber`, `externalVendorId` (resolved strictly via Task 2D.4.2/2D.4.4 `resolve_supplier_id()` requiring **verified ACTIVE** `ExternalEntityMapping`!), `title`, `effectiveDate` (ISO date), `currency` (validated against existing `ISO_4217_CURRENCY_SET` / `governance.py` — no silent currency expansion!).
- **Optional Fields:** `contractType`, `totalContractValue`, `expirationDate` (nullable for evergreen), `paymentTerms`, `renewalNoticeDays`, `autoRenew`, `coveredPlants[]`, `contractOwner`, `legalReviewer`, `externalParentContractId`, `externalDocumentId`, `priceSchedule[]`, `slaTerms[]`, `obligations[]` (ingested as `DRAFT_AI_EXTRACTED` preserving Task 2D.4.2 human activation gate!), `summary`, `status`, `legalApprover`, `effectiveFrom`.
- **Resolution & Conflicts:**
  - Missing/unverified supplier → quarantine `UNMAPPED_PARENT_SUPPLIER` (auto-replayable once `SUPPLIER` arrives!).
  - `contractNumber` already exists under a **different supplier** (`uq_contracts_org_number`) → quarantine `CONFLICTING_CONTRACT_NUMBER` (never reassign across suppliers).
  - Existing mapped contract `(org, source_system_id, external_entity_id)` in `external_master_mappings (entity_type='CONTRACT')`:
    - Enforce D-3 staleness check (`compare_source_freshness()`): older update → `PROCESSED` + `STALE_UPDATE_IGNORED` + audit log; equal-timestamp conflict → quarantine `EQUAL_TIMESTAMP_CONFLICT`.
    - Enforce D-6 source ownership: metadata-only changes (`contractOwner`, `summary`, `renewalNoticeDays`) update `contracts` header **without creating a new version**; commercial/price/SLA changes on `CONTRACT` without an amendment bump must either follow explicit version change detection or quarantine `COMMERCIAL_CHANGE_REQUIRES_AMENDMENT`.
  - Concurrency: acquire `pg_advisory_xact_lock` scoped by `(organization_id, 'CONTRACT_INGEST')`.

### 6.2 `CONTRACT_AMENDMENT` Event Envelope
- **Required `rawPayload` Fields:** `externalContractId` (or `contractNumber`), `amendmentCode`, `versionNumber` (e.g., `"v2.0"`), `sequenceNumber` (or explicit `supersedesVersionNumber` / `supersedesExternalVersion`), `title`, `effectiveFrom`, `commercialDelta` (decimal string, signed allowed!), `changeSummary`.
- **Optional Snapshot Deltas / Full Snapshots:** `priceScheduleSnapshot[]` (or explicit SKU delta patch merged deterministically from predecessor snapshot into full self-contained snapshot!), `slaTermsSnapshot[]`, `totalContractValueSnapshot`, `paymentTermsSnapshot`, `modifiedClauses[]`, `legalApprover`, `approvalState` (`EXECUTED | APPROVED | CANCELLED`), `effectiveTo`, `externalDocumentId`.
- **Out-of-Order & Replay Behavior:**
  - Base contract not yet ingested → quarantine `MISSING_PARENT` (auto-replayable once `CONTRACT` arrives).
  - Declared `supersedesVersionNumber` (e.g. `v2.0`) not yet ingested (only `v1.0` exists) → quarantine `OUT_OF_ORDER_AMENDMENT` (auto-replayable once `v2.0` arrives!).
  - Same `versionNumber` with same `source_payload_sha256` → idempotent `NO_OP`; differing hash → quarantine `AMENDMENT_VERSION_CONFLICT`.

---

## 7. Supplier and Contract Identity Relationships

```mermaid
flowchart TD
    SUP["Supplier (record_origin, source_system_id, external_record_id)"]
    EMAP["external_entity_mappings (SUPPLIER -> ERP/QMS/CLM vendor IDs, verified+ACTIVE)"]
    MMAP["external_master_mappings (entity_type='CONTRACT' -> contract_id, exclusive arc)"]
    CTR["Contract (current projection, uq_contracts_org_number, supplier_id RESTRICT)"]
    CV1["ContractVersion v1.0 (seq=1, is_current=false, Superseded, frozen snapshots)"]
    CV2["ContractVersion v2.0 (seq=2, is_current=true, Executed Active, frozen snapshots)"]
    OBL["Obligation (contract_id + contract_version_id + activation_state)"]
    DOC["Document (contract_id + optional contract_version_id FK)"]

    SUP <-->|"1:N vendor identities"| EMAP
    SUP -->|"1:N (composite FK)"| CTR
    CTR <-->|"external CLM/ERP refs"| MMAP
    CTR -->|"current_version_id (deferrable FK)"| CV2
    CV2 -->|"supersedes_version_id"| CV1
    CV1 -->|"contract_version_id"| OBL
    CV2 -->|"contract_version_id"| OBL
    CV2 -->|"document_id"| DOC
```

**Preserved Identity Invariants:**
1. Preserves Task 2D.4.2 Decision **D-2** (two separate mapping tables: `external_entity_mappings` for suppliers, `external_master_mappings` for contracts/plants/SKUs/legal entities/services).
2. Contracts **cannot** auto-create missing or ambiguous suppliers (`UNMAPPED_PARENT_SUPPLIER` / `UNVERIFIED_SUPPLIER_MAPPING` quarantines until ERP supplier sync or verified mapping resolves).
3. `Contract.supplier_id` cannot be silently reassigned across suppliers when `contract_number` collides (`CONFLICTING_CONTRACT_NUMBER`).
4. Master MSA → Child SOW hierarchy uses nullable self-FK `contracts.parent_contract_id` within `(organization_id, id)` so a child SOW can never cross tenant boundaries.

---

## 8. Historical Assurance Traceability (`AssuranceRun` & Engines)

- **Gap Found Today (`evidence_loader.py` & `result_repository.py`):**
  - `AssuranceRun` stores `contract_id` + `result_payload` JSONB, **no `contract_version_id`** (`entities.py:760+`).
  - `LoadedAssuranceEvidence` and `LoadedServiceEvidence` already fetch `contract_versions`, yet `compute_evidence_fingerprint()` (`88` / `110`) hashes `evidence.contract.price_schedule` instead of the resolved version's `id` and `price_schedule_snapshot`!
  - If a contract amendment changes a price from `\$412.00` to `\$430.00` on `contracts.price_schedule`, evaluating an old PO from before the amendment date today **wrongly compares against `\$430.00`**, and existing `evidence_fingerprint` calculations shift if re-evaluated!
- **Target Traceability Design:**
  1. Add nullable `contract_version_id` (`Uuid NULL`) + composite FK `(organization_id, contract_version_id)` → `contract_versions` (`ondelete="RESTRICT"`) on `assurance_runs`.
  2. Resolve the governing `ContractVersion` inside Goods/Services `evidence_loader` using deterministic transaction date (`PurchaseOrder.order_date`, `SupplierInvoice.invoice_date`, `ServiceWorkOrder.scheduled_start_at`/`created_at`, or `ServiceEntrySheet.service_period_start`) + explicit `effective_from..effective_to` range check.
  3. Include `contractVersionId`, `contractVersionNumber`, `priceScheduleSnapshot`, and `slaTermsSnapshot` in `compute_evidence_fingerprint()` and `result_payload` snapshot!
  4. **Never mutate existing `AssuranceRun` or `AssuranceCheck` rows:** Legacy pre-0007 runs preserve `contract_version_id = NULL` (or optional backfill only where a contract had a single unambiguous version) and their original frozen `result_payload`; new amendments never rewrite prior runs; explicit re-evaluation after a backdated amendment inserts a **new** `AssuranceRun` referencing the newly used `contract_version_id`.
  5. **Ambiguity / Missingness Rule:** When 0 or >1 versions match the transaction date, surface `COND-NO-CONTRACT-VERSION-FOR-DATE` or `COND-AMBIGUOUS-CONTRACT-VERSION` cleanly — **never guess**.

---

## 9. Financial Integrity Assessment

1. **Preserve `Decimal` Everywhere (No `float`):**
   - **Existing violation found (`contracts.py`):** While `Contract.total_contract_value`, `Contract.ytd_invoiced_spend`, and `ContractVersion.commercial_delta` use PostgreSQL `NUMERIC(18, 4)`, `contracts.py:111-124, 328-331, 376, 399-400` converts every amount with Python `float(...)`!
   - **Design requirement:** Any new/updated contract & version endpoints in Migration `0007` task (especially `GET /contracts/{id}/versions`) MUST serialize monetary amounts as **decimal-safe strings** (matching Goods/Services APIs and Task 2D.3.7-R1/R2), while preserving existing legacy `float` keys on `/contracts` only if existing Milestone 1 tests depend on them until frontend migration.
2. **Signed `commercial_delta` Support:** `ContractVersion.commercial_delta` has NO `>= 0` check (`entities.py:490-492`) — intentionally allowing negative deltas for price reductions/rebate addenda. All snapshot and UI code must preserve negative signs.
3. **Price Schedule & Rate Card Reconciliation:** Goods `price_reconciliation.py` and Services `rate_reconciliation.py` fallback (`evidence.contract.price_schedule`) must read `resolved_contract_version.price_schedule_snapshot` when a `ContractVersion` resolves (falling back to `contract.price_schedule` only if `contract_version` is absent during transitional compatibility), still using pure `Decimal` (`money.py`) and never mutating `RULE-*` formulas.
4. **Currency Policy Preservation:** Enforce Task 2B Decision D5 (`ISO_4217_CURRENCY_SET` / `governance.py`); do **not** hardcode `currency="USD"` (`contracts.py:225`) for ingested contracts, and do not silently expand org currency policies or perform implicit FX conversions.
5. **Payment Terms, Tolerances & Penalties:** Future versions changing `payment_terms_snapshot` or tolerance percentages inside `header_terms_snapshot` only govern transactions dated inside that version's `[effective_from, effective_to]` window.

---

## 10. Frontend DTO and UX Gap Analysis

*(Inspected in `ContractsPage.tsx`, `ContractDetailPage.tsx`, `src/types/contract.ts`, `src/types/completeness.ts`, `src/services/contractService.ts`.)*

### 10.1 Verified Immediate DTO Mismatches in `ContractDetailPage.tsx` (`312-375`) vs `contracts.py` (`368-381`)

| Field / Behavior | Backend (`contracts.py:368-381`) | Frontend (`ContractDetailPage.tsx:312-375` / `completeness.ts:79-90`) | Impact |
|---|---|---|---|
| **Version string key** | `"version": v.version_number` | `row.original.versionNumber` (`L319`) | Renders blank cell for live backend contracts |
| **Summary key** | `"summary": v.clause_summary` | `row.original.changeSummary` (`L330`) | Renders blank summary in live mode |
| **Modified clauses array** | *Omitted completely* | `row.original.modifiedClauses.map(...)` (`L332`) | **Runtime `TypeError: Cannot read properties of undefined (reading 'map')` crash risk!** |
| **Legal approver** | *Omitted completely* | `row.original.legalApprover` (`L367`) | Renders blank column |
| **Negative `commercialDeltaUsd`** | Signed decimal (`float(v.commercial_delta)`) | `commercialDeltaUsd > 0 ? ... : 'Terms Only ($0)'` (`L349-351`) | Mislabels negative price-reduction amendments as `$0`! |
| **Currency type** | `String(8)` ISO-4217 | `'USD' \| 'EUR'` (`src/types/contract.ts:72`) | Blocks valid GBP/INR/JPY contracts |

### 10.2 Integration-First & Versioning UX Requirements (Deferred to Implementation)
1. **Demote Manual Registration (`ContractsPage.tsx:171`):** Replace primary `Register Contract` CTA with integration sync/quarantine status strip + subtle secondary `+ Manual Contract (Fallback)`. Add `Source`, `Current Version`, `Last Synced`, and `Parent MSA` columns.
2. **Version Timeline & Point-in-Time Snapshot Inspector (`ContractDetailPage.tsx`):**
   - Show explicit `Current Active Version` badge (`isCurrent`), `Scheduled Future Amendment` badge (`effectiveFrom > today`), `Superseded` badge, `supersedesVersionId` chain, and linked executed `Document` (`documentId`).
   - Provide a read-only **Version Snapshot Drawer** (compare `v1.0` vs `v2.0` price schedule, SLA terms, commercial delta, and obligations filtered by `contractVersionId`).
   - Show provenance & field-ownership notice (`CLM/ERP Master — read-only in SCC`).

---

## 11. Migration 0007 Detailed Schema Proposal (`0007_contract_versioning.py`)

- **Revision ID:** `0007_contract_versioning` (`24` chars <= `VARCHAR(32)` limit), `down_revision = "0006_supplier_foundation"`.
- **Preserves `0001`–`0006` completely; 0 new tables needed (`49` tables preserved, or optional `0` new tables since `contract_versions` already exists!).**

| Table | Proposed Additive Changes | Constraints / Indexes / Triggers |
|---|---|---|
| `contract_versions` | Add `sequence_number` (`Integer NOT NULL`), `version_kind` (`String(24)`), `approval_state` (`String(32)`), `is_current` (`Boolean NOT NULL DEFAULT FALSE`), `supersedes_version_id` (`Uuid NULL`), `document_id` (`Uuid NULL`), `legal_approver` (`String(200) NULL`), `executed_at` (`DateTime(tz) NULL`), `currency` (`String(8)`), `total_contract_value_snapshot` (`Numeric(18,4)`), `payment_terms_snapshot` (`String(64)`), `covered_plants_snapshot` (`JSONB`), `price_schedule_snapshot` (`JSONB`), `sla_terms_snapshot` (`JSONB`), `header_terms_snapshot` (`JSONB`), `modified_clauses` (`JSONB`), `obligations_snapshot` (`JSONB`), `record_origin` (`String(16)`), `source_system_id` (`Uuid NULL`), `external_record_id` (`String(160) NULL`), `external_version` (`String(64) NULL`), `source_updated_at` (`DateTime(tz) NULL`), `source_payload_sha256` (`String(64) NULL`), `ingested_event_id` (`Uuid NULL`), `updated_at` (`DateTime(tz)`). | - `uq_contract_versions_seq (organization_id, contract_id, sequence_number)`<br>- Partial unique `uq_contract_versions_org_ctr_current (organization_id, contract_id) WHERE is_current = TRUE`<br>- Composite FKs to `contract_versions` (`supersedes_version_id`), `documents`, `source_systems`, `ingestion_events`<br>- Checks: `effective_to IS NULL OR effective_to >= effective_from`, `sequence_number >= 1`, `total_contract_value_snapshot >= 0`, `version_kind IN (...)`, `approval_state IN (...)`<br>- **Trigger `trg_contract_versions_immutable`** |
| `contracts` | Add `legal_entity_id` (`Uuid NULL`), `parent_contract_id` (`Uuid NULL`), `current_version_id` (`Uuid NULL`), `record_origin` (`String(16) DEFAULT 'MANUAL'`), `source_system_id` (`Uuid NULL`), `external_record_id` (`String(160) NULL`), `external_version` (`String(64) NULL`), `source_updated_at` (`DateTime(tz) NULL`), `last_synced_at` (`DateTime(tz) NULL`), `last_source_payload_sha256` (`String(64) NULL`), `sync_status` (`String(24) DEFAULT 'UNSYNCED'`), `provenance_metadata` (`JSONB DEFAULT '{}'`), `updated_at` (`DateTime(tz)`). Alter `expiration_date`, `contract_owner`, `legal_reviewer` to nullable. | - Composite FKs to `legal_entities`, `contracts` (`parent_contract_id`), `source_systems`, and **deferrable composite FK** `fk_contracts_org_current_version (organization_id, current_version_id) -> contract_versions(organization_id, id) DEFERRABLE INITIALLY DEFERRED`<br>- Partial unique `uq_contracts_org_src_ext_rec (organization_id, source_system_id, external_record_id) WHERE source_system_id IS NOT NULL AND external_record_id IS NOT NULL`<br>- Check constraints on `record_origin`, `sync_status` |
| `assurance_runs` | Add `contract_version_id` (`Uuid NULL`). | - Composite FK `fk_assurance_runs_org_contract_version (organization_id, contract_version_id) -> contract_versions(organization_id, id) ON DELETE RESTRICT`<br>- Index `ix_assurance_runs_org_ctr_ver (organization_id, contract_version_id)` |
| `obligations` | *(No new column needed — `contract_version_id` composite FK already exists!)* | Optional non-unique index `ix_obligations_org_ctr_ver (organization_id, contract_version_id)` |

---

## 12. Existing-Data Backfill Strategy

Must execute cleanly on `alembic upgrade` under transaction-local `SELECT set_config('app.rls_bypass', 'on', true)` before NOT NULL constraints are finalized:
1. **Synthesize missing baseline `ContractVersion` rows:** For any row in `contracts` having **0** rows in `contract_versions` (such as seeded `SLA-2026-0118` and `AERO-MSA-9001`), insert a baseline `v1.0` (`amendment_code='BASE'`, `sequence_number=1`, `version_kind='BASE'`, `approval_state='EXECUTED'`, `is_current=TRUE`, `effective_from=c.effective_date`, `effective_to=c.expiration_date`, copying `c.price_schedule`, `c.sla_terms`, `c.currency`, `c.total_contract_value`, `c.payment_terms`, `c.covered_plants`).
2. **Backfill existing `contract_versions` rows:** Set `sequence_number` deterministically per `(organization_id, contract_id)` via `ROW_NUMBER() OVER (PARTITION BY organization_id, contract_id ORDER BY effective_from ASC, created_at ASC, id ASC)`. Populate `price_schedule_snapshot`, `sla_terms_snapshot`, `total_contract_value_snapshot`, `currency`, `payment_terms_snapshot`, `approval_state` mapped from existing `status` (`Executed Active -> EXECUTED`, `Superseded -> SUPERSEDED`), and set `is_current = TRUE` on the highest `sequence_number` non-superseded executed version (marking older versions `SUPERSEDED` if needed so at most one `is_current = TRUE` exists).
3. **Wire `contracts.current_version_id`:** Set `contracts.current_version_id = cv.id` where `cv.is_current = TRUE`.
4. **Preserve `assurance_runs`:** Leave existing `assurance_runs.contract_version_id = NULL` on upgrade (or backfill only where `contract_id` is set and the contract has exactly 1 version; safest rule is leave `NULL` unless verified unambiguous, preserving original `result_payload` untouched).
5. **Reversible `downgrade()`:** Drop trigger `trg_contract_versions_immutable`, drop `assurance_runs.contract_version_id`, drop `contracts.current_version_id` & provenance FKs/cols, coalesce NULLs in `expiration_date` (`effective_date + 365 days`) & `contract_owner`/`legal_reviewer` (`''`) before restoring `NOT NULL` if any evergreen rows were inserted, delete synthesized columns from `contract_versions` **without deleting existing `v1.0` version rows** that pre-dated 0007 (or preserving baseline integrity cleanly).

---

## 13. RLS and Security Design

- Both `contracts` and `contract_versions` are already in `0001_milestone_1_foundation.py`'s PostgreSQL RLS policy list (`0001:27, 253, 768`), inheriting task 2D.3.4's transaction-local `app.current_org_id` isolation and pooled connection reset.
- Every new foreign key in `0007` (`supersedes_version_id`, `document_id`, `source_system_id`, `ingested_event_id`, `current_version_id`, `parent_contract_id`, `legal_entity_id`, `assurance_runs.contract_version_id`) MUST be a **composite FK anchored by `organization_id`** (`ON DELETE RESTRICT` or explicitly justified `SET NULL`) so cross-tenant references are physically impossible even under `app.rls_bypass = 'on'`.
- `pg_advisory_xact_lock` protects concurrent `CONTRACT` creation, `CONTRACT_AMENDMENT` `sequence_number` allocation, and `is_current` swap.
- D-5/D-6 source ownership: contracts ingested from authoritative CLM/ERP lock source-owned commercial/date/status fields against manual `PATCH /contracts/{id}` mutation (`409 SOURCE_OWNED_FIELD_LOCKED`), permitting only SCC governance annotations (`contractOwner`, `monitoringEnabled`, `summary` notes) without unrestricted overrides.
- Trigger `trg_contract_versions_immutable` guarantees post-execution tamper resistance matching `trg_audit_logs_immutable` and `trg_ingestion_events_immutable`.

---

## 14. Test Strategy (`PROPOSED DESIGN`)

1. **Migration `0007` & Trigger Suite (`test_contract_versioning_0007`):**
   - `0006 -> 0007 -> 0006 -> 0007` round-trip on `supplier_contract_control_test`; metadata/DB parity check across all 49 tables; backfill verification on `SLA-2026-0118` & `AERO-MSA-9001`; `trg_contract_versions_immutable` rejects snapshot/price updates and deletes on `EXECUTED`/`SUPERSEDED` versions while allowing `is_current` flip and `document_id` attach; partial unique index blocks two `is_current = TRUE` rows per contract.
2. **Amendment Lifecycle & Point-in-Time Engine Traceability (`test_contract_amendment_lifecycle`):**
   - Base contract creation; sequential amendment supersession; future-dated amendment (`effective_from > today`) stays `is_current = FALSE` and does NOT alter `contracts.price_schedule`; cancelled amendment stays inert; backdated amendment routes to review; overlapping window raises `AMBIGUOUS_CONTRACT_VERSION` instead of guessing.
   - Goods PO dated before amendment resolves `v1.0` price (`\$412.00`), Goods PO/Invoice dated after amendment resolves `v2.0` price (`\$430.00`); Services WorkOrder resolves `v1.0`/`v2.0` rate card / SLA snapshot; existing `AssuranceRun` retains `v1.0` `contract_version_id` and frozen `result_payload` even after `v2.0` arrives!
3. **Contract Ingestion & Quarantine (`test_contract_ingestion`):**
   - Authoritative CLM/ERP `CONTRACT` & `CONTRACT_AMENDMENT`; contract arriving before supplier (`UNMAPPED_PARENT_SUPPLIER` → replay); out-of-order `v3.0` arriving before `v2.0` (`OUT_OF_ORDER_AMENDMENT` → replay); cross-supplier `contract_number` collision (`CONFLICTING_CONTRACT_NUMBER`); D-3 `STALE_UPDATE_IGNORED` and `EQUAL_TIMESTAMP_CONFLICT`; non-authoritative source block (`UNMAPPED_CONTRACT_NON_AUTHORITATIVE`).
4. **Security, Financial & Frontend DTO Tests:**
   - Cross-tenant RLS & composite FK tests on `contracts`, `contract_versions`, `assurance_runs.contract_version_id`.
   - Zero `float` regressions on version API responses (signed decimal strings including negative `commercialDelta`).
   - Frontend Vitest coverage for all 4 `ContractDetailPage.tsx` DTO bugs (`versionNumber`/`version`, `changeSummary`/`summary`, missing `modifiedClauses`, negative delta).

---

## 15. Risks and Unresolved Decisions

### Key Risks
1. **Backwards compatibility with Milestone 1 `POST /contracts` & `GET /contracts/{id}` tests:** Changing `POST /contracts` defaults or removing `float` keys on `/contracts` could break existing Milestone 1 assertions unless done additively (`versionNumber` + `version`, decimal strings alongside/cleanly migrated).
2. **Circular FK between `contracts.current_version_id` and `contract_versions.contract_id`:** Must use `DEFERRABLE INITIALLY DEFERRED` in Migration `0007` and insert `Contract(current_version_id=None)` → insert `ContractVersion` → update `Contract.current_version_id` within the transaction.
3. **Runtime crash in existing UI (`ContractDetailPage.tsx:332`):** Because `contracts.py:368-381` currently omits `modifiedClauses`, clicking the `Amendments & Versions` tab on any seeded contract can throw a React render `TypeError` today until fixed.
4. **Evidence Fingerprint Evolution (`compute_evidence_fingerprint`):** Switching fingerprint inputs from `contract.price_schedule` to `contract_version.price_schedule_snapshot` + `contract_version_id` will generate a new `evidence_fingerprint` when evaluating against newly versioned evidence (desirable for historical correctness, since historical `AssuranceRun`s remain untouched!).

### Open Decisions Requiring Approval Before Implementation
1. **D-CV-1 — Amendment Payload Format (`Full Snapshot` vs `Delta Patch`):** When external CLM/ERP systems send `CONTRACT_AMENDMENT`, should SCC require full `priceScheduleSnapshot`/`slaTermsSnapshot` on the amendment event, or support partial SKU/SLA patches merged deterministically from the predecessor version? *(Recommended: support full snapshot **and** explicit SKU-keyed patch operations, always materializing a complete frozen snapshot on `contract_versions`.)*
2. **D-CV-2 — Goods PO Evaluation Date Anchor (`order_date` vs `invoice_date` vs `receipt_date`):** Should Goods Assurance select the governing `ContractVersion` strictly by `PurchaseOrder.order_date` (commercial commitment date), falling back to `SupplierInvoice.invoice_date` only when `po` is absent? *(Recommended: **`PurchaseOrder.order_date`**, matching procurement commercial law — rate locks at PO issuance unless contract specifies delivery-date pricing.)*
3. **D-CV-3 — Services SLA / Rate Card Version Anchor:** Confirm whether `ServiceRateCard` and `ServiceSlaDefinition` should bind explicitly to `contract_version_id` (already supported in schema!) and whether work orders without an explicit `contract_version_id` resolve version by `scheduled_start_at` / `service_period_start` / `created_at`.
4. **D-CV-4 — Future-Dated Amendment Auto-Promotion:** Confirm how a scheduled amendment (`effective_from > created_at`) transitions `is_current = TRUE` when `current_date >= effective_from`: dynamically during `GET`/loader evaluation, via a safe idempotent worker rollforward task, or both. *(Recommended: **worker rollforward sweep + date-window resolver in loaders** so evaluations never depend on a cron having run first!)*
5. **D-CV-5 — Legacy `/contracts/{id}` Response Compatibility:** Confirm fixing `contracts.py:368-381` immediately (`versionNumber`, `changeSummary`, `modifiedClauses: []`, `legalApprover`, string deltas) + adding `GET /contracts/{id}/versions`, vs fixing `ContractDetailPage.tsx` tolerances simultaneously. *(Recommended: align both API and UI in tandem during 2D.4.5b / 2D.4.7.)*

---

## 16. Implementation Sequence (`PROPOSED DESIGN`)

1. **Task 2D.4.5b — Migration `0007` & Immutable Contract Versioning Foundation:** Implement `0007_contract_versioning.py`, SQLAlchemy model additions (`Contract`, `ContractVersion`, `AssuranceRun.contract_version_id`), `trg_contract_versions_immutable`, seed backfill (`SLA-2026-0118`, `AERO-MSA-9001`), round-trip tests, and RBAC `contract:update` / `contract:verify_version`.
2. **Task 2D.4.5c — `CONTRACT` & `CONTRACT_AMENDMENT` Ingestion + Version Resolver + Traceability Wiring:** Add `CONTRACT` and `CONTRACT_AMENDMENT` to `SUPPORTED_ENTITY_TYPES`, implement `contract_ingestion.py` (D-3 staleness, D-6 source ownership, out-of-order amendment quarantine, future-dated staging, advisory locks), wire point-in-time `ContractVersion` resolution & `AssuranceRun.contract_version_id` into Goods & Services `evidence_loader`/`result_repository`, add `PATCH /contracts/{id}` and `GET /contracts/{id}/versions`, and fix `contracts.py` serialization gaps.
3. **Task 2D.4.6 — Webhooks, Bulk CSV/XLSX & Simulator Bridge:** Connect ERP/QMS/Email/DMS simulators to push `SUPPLIER`, `CONTRACT`, `CONTRACT_AMENDMENT`, and transaction envelopes cleanly through FastAPI.
4. **Task 2D.4.7 — Frontend Contract Versioning & Integration-First UI:** Fix the 4 `ContractDetailPage.tsx` DTO bugs, add Version Lineage / Snapshot Diff drawer, Obligation version filter, and integration provenance badges on `/suppliers` & `/contracts`.

---

## 17. Exact File-Level Evidence

- **ORM Models & FKs:** [entities.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/models/entities.py#L390-L625) (`Contract`, `ContractVersion`, `Obligation`, `Document`), [entities.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/models/entities.py#L760-L855) (`AssuranceRun`), [canonical.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/models/canonical.py#L565-L605) (`PurchaseOrder` contract FK), `backend/app/models/services.py:110-112, 250-252, 356` (`ServiceRateCard` & `ServiceSlaDefinition` `contract_version_id`).
- **Migrations & Seed:** [0001_milestone_1_foundation.py](file:///c:/Users/Uday/Desktop/POC_December/backend/alembic/versions/0001_milestone_1_foundation.py#L230-L285), `0005_services_assurance_canonical.py:193,325`, [seed.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/seed.py#L440-L585) (`ctr_maint` and `ctr_aero` lack `ContractVersion` rows).
- **Contract APIs:** [contracts.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/api/v1/contracts.py#L1-L487) (manual creation `L167`, `currency="USD"` hardcode `L225`, `float` downcasts `L111-124, 328-331, 376, 399-400`, mismatched `amendments` serialization `L368-381`, `v1.0` creation `L241-254`).
- **Integration Schemas & Normalizer:** [schemas.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/schemas.py#L16-L39) (missing `CONTRACT` & `CONTRACT_AMENDMENT`), [normalizer.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/normalizer.py#L245-L360).
- **Assurance Loaders, Pricing & Repositories:** [evidence_loader.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/assurance/evidence_loader.py#L47-L267), [price_reconciliation.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/assurance/price_reconciliation.py#L1-L95), [result_repository.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/assurance/result_repository.py#L53-L105), [services/evidence_loader.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/assurance/services/evidence_loader.py#L57-L115), `services/rate_reconciliation.py:355-405`, [services/result_repository.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/assurance/services/result_repository.py#L33-L86).
- **Frontend Contracts UI & Types:** [ContractsPage.tsx](file:///c:/Users/Uday/Desktop/POC_December/src/features/contracts/ContractsPage.tsx#L95-L210), [ContractDetailPage.tsx](file:///c:/Users/Uday/Desktop/POC_December/src/features/contracts/ContractDetailPage.tsx#L260-L650), [completeness.ts](file:///c:/Users/Uday/Desktop/POC_December/src/types/completeness.ts#L76-L90), [contract.ts](file:///c:/Users/Uday/Desktop/POC_December/src/types/contract.ts#L63-L91), [contractService.ts](file:///c:/Users/Uday/Desktop/POC_December/src/services/contractService.ts#L38-L71).

---

## 18. Mermaid Diagrams

### 18.1 Amendment Lifecycle & Effective-Date State Flow

```mermaid
flowchart TD
    IN["Incoming CONTRACT / CONTRACT_AMENDMENT Event"] --> SUP{"Verified Supplier Mapping?"}
    SUP -->|"No"| Q_SUP["Quarantine: UNMAPPED_PARENT_SUPPLIER"]
    SUP -->|"Yes"| PRE{"Predecessor Version Present?"}
    PRE -->|"Missing base or parent version"| Q_ORD["Quarantine: OUT_OF_ORDER_AMENDMENT / MISSING_PARENT"]
    PRE -->|"Yes"| CON{"Version / Effective Window Conflict?"}
    CON -->|"Same version + diff SHA-256"| Q_CONF["Quarantine: AMENDMENT_VERSION_CONFLICT"]
    CON -->|"Backdated < current effective_from"| Q_BACK["CONFLICT_REVIEW: Backdated Amendment"]
    CON -->|"Cancelled status"| CAN["Persist CANCELLED Version (is_current=false)"]
    CON -->|"Valid new amendment"| EFF{"effective_from <= current_date?"}
    EFF -->|"Future dated"| FUT["Persist EXECUTED/APPROVED (is_current=false, Keep Current Projection)"]
    EFF -->|"Active today"| ACT["Flip Prior is_current=false & SUPERSEDED -> Insert EXECUTED is_current=true -> Project to contracts"]
```

### 18.2 Immutable Versioning & ER Lineage (`0007` Design)

```mermaid
erDiagram
    SUPPLIERS ||--o{ CONTRACTS : "composite FK (org_id, supplier_id)"
    CONTRACTS ||--o{ CONTRACT_VERSIONS : "immutable versions (seq 1..N)"
    CONTRACT_VERSIONS ||--o| CONTRACTS : "current_version_id (deferrable)"
    CONTRACT_VERSIONS ||--o| CONTRACT_VERSIONS : "supersedes_version_id"
    DOCUMENTS ||--o{ CONTRACT_VERSIONS : "document_id (executed PDF)"
    CONTRACT_VERSIONS ||--o{ OBLIGATIONS : "contract_version_id"
    CONTRACT_VERSIONS ||--o{ SERVICE_RATE_CARDS : "contract_version_id"
    CONTRACT_VERSIONS ||--o{ SERVICE_SLA_DEFINITIONS : "contract_version_id"
    CONTRACT_VERSIONS ||--o{ ASSURANCE_RUNS : "contract_version_id (historical trace)"
```

### 18.3 Historical Assurance Traceability Flow

```mermaid
flowchart LR
    TXN["PO (order_date) / Invoice (invoice_date) / Service WO"] --> RES{"Resolve Versions where effective_from <= date <= effective_to"}
    RES -->|"0 Matches"| UNRES0["Flag COND-NO-CONTRACT-VERSION-FOR-DATE (No Guesswork)"]
    RES -->|"2+ Overlapping Matches"| UNRES2["Flag AMBIGUOUS_CONTRACT_VERSION (Review Required)"]
    RES -->|"1 Exact Match (e.g. v1.0)"| SNAP["Read Frozen price_schedule_snapshot & sla_terms_snapshot"]
    SNAP --> FP["Hash contract_version_id + snapshot into evidence_fingerprint"]
    FP --> CALC["Run Deterministic Decimal Engine (Goods 20 / Services 61)"]
    CALC --> RUN["Persist Immutable AssuranceRun (contract_version_id = v1.0)"]
    AMEND["Later Amendment v2.0 Arrives"] -.->|"Never alters historical v1.0 snapshot or RUN"| RUN
```
