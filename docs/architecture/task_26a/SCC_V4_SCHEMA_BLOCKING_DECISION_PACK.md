# SCC V4 Schema-Blocking Decision Pack (`D02`–`D12`, `D15-SCH`, `D16-REF`, `L-01`–`L-04`)

**Product:** SCC — Global Automotive Supplier Assurance Platform (*Supplier Contract Control*)  
**Repository:** `Aneesha0503/supplier-contract-control` (`main`)  
**Verified Starting Commit:** `dc422e87b095a0facb3a843ae8df983e01b20cc0` (Task 26)  
**Source Baseline:** `docs/architecture/task_26/SCC_V4_OPEN_DECISION_CONSOLIDATED_REGISTER.csv`  
**Date:** 2026-12-30  
**Governance Notice:** **All 13 decisions below remain formally `OPEN`.** Original decision IDs and wording are preserved verbatim; no decision is silently resolved.

---

## 1. Gate Classification Matrix (All 13 Schema-Blocking Decisions)

| Decision ID | Original Topic | Blocks Logical Schema Sign-Off? | Blocks Physical Schema Design? | Handled via Documented Policy? | Required Stakeholder Input | Target Wave | Current Status |
|---|---|:---:|:---:|:---:|---|---|---|
| **`D02`** | Canonical supplier identity resolution (`group` / `legal_entity` / `site`, jurisdictional IDs, human merge review) | **YES** | **YES** | NO (requires policy + FK model) | Procurement + MDM + Enterprise Architecture | Task 28 | `OPEN` |
| **`D03`** | Contract authority, precedence, signatory authority, amendment activation & disputes | **YES** | **YES** | NO (legal policy drives DoA tables) | Legal + Procurement | Task 30 | `OPEN` |
| **`D04`** | Goods, services & hybrid contract line model (`contract_lines`) | **YES** | **YES** | NO (structural schema choice; linked to `PO-04`) | Procurement + Operations + Enterprise Architecture | Task 30 | `OPEN` |
| **`D05`** | Amendment change representation (`amendment_changes` typed change set) | **YES** | **YES** | NO (typed DDL enum/schema) | Legal + CLM Owner + Enterprise Architecture | Task 30 | `OPEN` |
| **`D06`** | Global reference data governance (country, currency, UOM, commodity, tax, Incoterms, tariff, language) | **YES** | **YES** | PARTIAL (stewardship policy + ISO reference tables) | Enterprise Data Office + Finance + Procurement | Task 27 | `OPEN` |
| **`D11`** | Source integration event semantics (cursor, ordering, late-arriving data, tombstones, replay, reconciliation) | **YES** | **YES** | PARTIAL (connector contract + `source_events` DDL) | Enterprise Architecture + Integration Engineering + Security | Task 29 | `OPEN` |
| **`D12`** | Analytics spend grain & financial reconciliation policy | **YES** | **YES** | NO (primary grain defines `spend_facts` PK/measures) | Finance + Analytics + Enterprise Architecture | Task 36 | `OPEN` |
| **`D15-SCH`** | Contract party model (consortiums, subcontractor flow-downs, distributors, agents, guarantors, multi-party signatures) | **YES** | **YES** | NO (defines `contract_parties` role cardinality) | Legal + Procurement | Task 30 | `OPEN` |
| **`D16-REF`** | Customer-specific KPI, tolerance, escalation & approval matrices | NO *(logical domain clear)* | **YES** *(for `configuration` tables)* | **YES** *(configurable matrix schema policy)* | Procurement + Finance + Operations | Task 27 / 35 | `OPEN` |
| **`L-01`** | Polymorphic target enforcement strategy (V4 Rule 12 across 6 tables) | **YES** | **YES** | **YES** *(architectural DDL standard: exclusive-arc composite FKs)* | Enterprise Architecture + Security / DBA | Task 27 | `OPEN` |
| **`L-02`** | Contract-to-document version separation (`document_assets` vs immutable `document_versions`, `X12`) | **YES** | **YES** | **YES** *(additive child table + backfill standard)* | Enterprise Architecture + CLM Owner | Task 30 | `OPEN` |
| **`L-03`** | EAM/CMMS ownership boundary for maintenance assets, PM plans, work orders & task results (`S07`, `M01`) | **YES** | **YES** | NO (external system-of-record boundary) | Operations + Integration / Enterprise Architecture | Task 32 | `OPEN` |
| **`L-04`** | Effective-date interval convention: half-open `[valid_from, valid_to)` vs closed `[valid_from, valid_to]` | **YES** | **YES** | **YES** *(temporal DDL standard with `daterange` exclusion)* | Enterprise Architecture + Legal | Task 27 / 30 | `OPEN` |

---

## 2. Detailed Decision Briefs & Required Stakeholder Inputs

### 2.1 Structural Business-Policy Decisions (Require Legal, Procurement, Finance, MDM or Operations Sign-Off)

1. **`D02` — Supplier Identity Resolution (`supplier_groups` / `supplier_legal_entities` / `supplier_sites`):**
   - *V4 Recommendation:* 3-tier hierarchy; avoid assuming global tax-ID uniqueness; require human review for ambiguous merges (`X01`, `X07`, `Q02`).
   - *Required Input (MDM + Procurement):* Approve jurisdictional identifier rules, canonical survivorship policy, and 1:1 default backfill rules from existing flat `suppliers` for Task 28.
2. **`D03` — Contract Authority & Precedence:**
   - *V4 Recommendation:* Executed version + valid signatory authority + effective dates + precedence + dispute status drive resolved terms (`C01`, `A03`, `X05`, `X06`).
   - *Required Input (Legal + Procurement):* Sign off legal precedence hierarchy, delegation-of-authority (DoA) signatory rules (`A03`), and dispute-freeze rules before Task 30.
3. **`D04` — Goods, Services & Hybrid Line Model (linked to `PO-04`):**
   - *V4 Recommendation:* Shared `contract_lines` with typed fulfilment submodels (`X03`, `S07`, `G02`).
   - *Required Input (Procurement + Operations):* Approve canonical line types (goods, recurring services, milestone services, subscriptions, capacity, hybrid bundles) for Task 30.
4. **`D05` — Typed Amendment Change Representation:**
   - *V4 Recommendation:* Immutable amendment header + typed `amendment_changes` table; never overwrite prior terms (`C01`, `A03`).
   - *Required Input (Legal + CLM Owner):* Approve change-type taxonomy (price, scope, term, SLA, party, termination) and partial-amendment consolidation rules for Task 30.
5. **`D06` — Global Reference Data Governance:**
   - *V4 Recommendation:* Governed tables for country, currency, UOM, commodity, tax, Incoterms, tariff, and language.
   - *Required Input (Enterprise Data Office + Finance + Procurement):* Assign steward and approve ISO-standard seed sets (ISO-3166, ISO-4217, UNECE UOM, Incoterms 2020) for Task 27.
6. **`D11` — Source Integration Event Semantics:**
   - *V4 Recommendation:* Versioned connector contract for cursor, ordering, late-arriving data, tombstones, replay, and reconciliation (`X08`).
   - *Required Input (Integration Architecture + Security):* Approve push webhook envelope, tombstone retention/soft-delete semantics, and late-event reconciliation SLA for Task 29.
7. **`D12` — Analytics Spend Grain & Financial Reconciliation:**
   - *V4 Recommendation:* Reconciled PO/GRN/Invoice/Credit/Payment fact grains preventing double-counting (`X15`, `A01`).
   - *Required Input (Finance + Analytics):* Approve primary spend grain, accrual vs posted-invoice basis, and FX translation date convention before Task 36.
8. **`D15-SCH` — Contract Party Model (Schema v4 §13 #3):**
   - *V4 Recommendation:* Explicit multi-party `contract_parties` roles beyond binary buyer-supplier (consortiums, subcontractor flow-downs, distributors, agents, guarantors).
   - *Required Input (Legal + Procurement):* Confirm which multi-party roles are mandatory in Task 30 vs deferred.
9. **`L-03` — EAM/CMMS Ownership Boundary (`S07`, `M01`):**
   - *V4 Recommendation:* EAM/CMMS owns assets, PM plans, work orders, and task results; SCC ingests & evaluates without becoming a CMMS.
   - *Required Input (Operations + Integration Architecture):* Confirm whether MockEnv V4 EAM endpoints or a dedicated synthetic EAM provider supplies `S07`/`M01` data before Task 32.

### 2.2 Technical / Policy-Standardizable Decisions (Can Be Approved via Documented Architecture Policy)

10. **`D16-REF` — Customer-Specific KPI, Tolerance, Escalation & Approval Matrices (Ref Arch v4 §11 #10):**
    - *Proposed Implementation Policy:* Externalize all customer-specific tolerances, KPI thresholds, escalation routes, and approval matrices into tenant-scoped versioned `configuration` tables (`tolerance_profiles`, `approval_matrices`) rather than hardcoded engine constants or untyped JSON blobs.
    - *Required Sign-Off:* Procurement + Finance + Operations + Enterprise Architecture.
11. **`L-01` — Polymorphic Target Enforcement (V4 Rule 12):**
    - *Proposed Implementation Policy:* Mandate **typed exclusive-arc nullable composite foreign keys** `(organization_id/tenant_id, target_*_id)` paired with PostgreSQL `CHECK` constraints enforcing that **exactly one** typed target column is non-null on all 6 polymorphic tables (`role_bindings`, `contract_scopes`, `obligation_scopes`, `evaluation_targets`, `evidence_links`, `monitoring_subscriptions`), preserving DB-level referential integrity and tenant isolation without untyped dangling UUIDs.
    - *Required Sign-Off:* Enterprise Architecture + Security / DBA.
12. **`L-02` — Document Asset vs Immutable Version Separation (`X12`):**
    - *Proposed Implementation Policy:* Introduce additive immutable `document_versions` child table under existing `documents` (acting as logical `document_assets`), backfill existing rows 1:1 as version `1`, and point all new `contract_versions` and `evidence_items` links to `document_version_id`.
    - *Required Sign-Off:* Enterprise Architecture + CLM Owner.
13. **`L-04` — Effective-Date Interval Convention (Schema v4 §8):**
    - *Proposed Implementation Policy:* Standardize all new V4 temporal tables on **half-open `[valid_from, valid_to)`** intervals backed by PostgreSQL `daterange` / `tstzrange` exclusion constraints (`EXCLUDE USING gist`), while retaining deterministic adapter compatibility with existing `0007` inclusive dates.
    - *Required Sign-Off:* Enterprise Architecture + Legal.
