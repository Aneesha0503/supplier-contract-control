# SCC V4 Schema Open Design Decisions & Governance Reconciliation

**Project:** SCC — Global Automotive Supplier Assurance Platform  
**Baseline:** `main` @ `49f9a9aff26545ef2e1f471a0adaed2d8550ddc0` | Dev DB `0012_ingestion_orchestration`  
**Governance Rule:** No approved or pending Product Owner decision is altered, closed, or overridden by this document.  
**Date:** 2026-12-29

---

## 1. Product Owner Decision Register Reconciliation (`PO-01` – `PO-06`)

| ID | Decision Topic | Current Status (Unchanged) | Impact on V4 Schema Alignment |
|---|---|---|---|
| **PO-01** | Apply Migration `0012_ingestion_orchestration` to Dev DB (`supplier_contract_control`) | `APPROVED_EXECUTED (Task 17B)` | Closed `GAP-01`; `ingestion_jobs`, `ingestion_job_attempts`, `ingestion_dead_letters`, `ingestion_idempotency_receipts`, `source_retrieval_audit` are physically deployed on Dev DB (`R-01`/`R-03` hardening remains OPEN). |
| **PO-02** | Apply Migration `0013_correlation_persistence` to Dev DB (`supplier_contract_control`) — **Task 18C** | **`PENDING_PO_APPROVAL`** | Blocks Dev DB closure of `GAP-02` and subsequent wiring of `pipeline.py` (`F-03`). Migration `0013` passed disposable PostgreSQL verification and Task 18B Independent Review (`ACCEPT WITH CONDITIONS`). |
| **PO-03** | Retain `organization_id` as physical `tenant_id` for Release 1 | **`PENDING_PO_APPROVAL`** | Explicitly defers separating `platform.tenants` from `organisation.organisations` until Phase 2B, avoiding destructive RLS rewrite across 67 tables during Release 1. |
| **PO-04** | Retain split Goods/Services rate tables (`contracts.price_schedule` + `service_rate_cards`) for Release 1 | **`PENDING_PO_APPROVAL`** | Explicitly defers unified `contract.contract_lines` (`X03` hybrid contracts) until Phase 2B to preserve zero-regression Goods/Services assurance. |
| **PO-05** | Defer 39 specialized Global Automotive entities (`trade`, `risk`, `warranty`, `FX`, residency, global hierarchy) to Phase 2C | **`PENDING_PO_APPROVAL`** | Explicitly holds `G02`, `E03`, `E04`, `E01`, `R02` physical DDL until licensed providers and legal/privacy policies (`D01`, `D07`, `D08`, `D13`) are signed off. |
| **PO-06** | Standing GitHub (`origin/main`) commit & push for completed work & reports | `APPROVED` (within strict limits) | Authorizes syncing completed Task 21 reports to `origin/main` ONLY; **never** authorizes migrations, schema edits, live ingestion, or Azure pushes. |

---

## 2. V4 Architecture & Schema Decisions (`D01` – `D14`) — Logical vs Physical Resolution Timing

### A. Decisions Required Before Final V4 Logical Schema Sign-Off
| v4 ID | Decision Topic | Required Stakeholder Owner | Why Required Before Logical Sign-Off | Current Repo State |
|---|---|---|---|---|
| **D02** | Supplier identity resolution (`group` / `legal_entity` / `site`, jurisdictional IDs, human merge) | MDM + Procurement | Defines parent/child keys for `PO`, `Invoice`, `Contract`, `Site Approval`, and `Sanctions` (`X01`, `X02`, `X07`, `E01`). | Single-tier `suppliers` + `external_entity_mappings` (`OPEN`). |
| **D03** | Contract authority, precedence & signatory validation | Legal + Procurement | Defines enforceable term resolution (`C01`, `A03`, `X05`, `X06`). | Partially implemented (`0007/0008/0010` + `16B/16C`); legal policy sign-off `OPEN`. |
| **D04** | Goods/services/hybrid contract line model | Procurement + Operations | Defines `contract_lines` polymorphism vs typed fulfilment (`X03`, `S07`, `G02`). | Split goods/services (`PO-04`); unified logical model `OPEN`. |
| **D05** | Typed amendment change representation | Legal + CLM Owner | Defines `amendment_changes` schema & partial-change consolidation (`C01`, `A03`). | JSONB diff on `contract_amendments` (`OPEN`). |
| **D06** | Global reference data governance (country, currency, UOM, commodity, tax, Incoterms) | Enterprise Data Office | Prevents unvalidated string drift across all 21 domains. | String fields only (`OPEN`). |
| **D11** | Source event semantics (cursor, ordering, tombstones, replay, reconciliation) | Integration Architecture | Defines connector contract for real ERP/CLM/QMS/EAM systems (`X08`). | Pull cursors/idempotency implemented in `0012`; webhooks/tombstones `OPEN`. |
| **D12** | Analytics spend grain & reconciliation policy | Finance + Analytics | Prevents double-counting across PO, GRN, Invoice, Credit, Payment (`X15`, `A01`). | Not yet implemented (`GAP-08`, `OPEN`). |

### B. Decisions That Can Remain Deferred Until Physical / Phase 2B–2C Deployment
| v4 ID | Decision Topic | Required Stakeholder Owner | Why Safely Deferrable Past Release 1 | Current Repo State |
|---|---|---|---|---|
| **D01** | Tenant deployment topology (shared RLS vs regional DB-per-tenant / hybrid) | Enterprise Security + Architecture | Logical schema stays tenant-neutral; Release 1 uses shared DB + strict RLS (`PO-03`). | Shared DB + RLS `ENABLE`+`FORCE` (`OPEN`). |
| **D07** | Licensed FX, tariff, sanctions & adverse-media providers | Finance + Trade Compliance | Required only when lifting `PO-05` for `E03`, `E04`, `E01` (Phase 2C). | Deferred (`PO-05`, `OPEN`). |
| **D08** | Beneficial ownership & supplier-contact privacy lawful basis | Legal + Privacy | Required before storing personal contact consents or beneficial ownership (`E01`, `R02`). | Deferred (`PO-05`, `OPEN`). |
| **D09** | Production object storage, KMS key ownership & legal hold | Security + Infrastructure | Local MinIO + ClamAV + SHA-256 abstraction implemented (Task 6); prod KMS/region pending. | Local foundation complete; prod policy `OPEN`. |
| **D10** | AI provider allowlist, regional processing, redaction & review thresholds | AI Governance + Security | Privacy gate & human extraction review implemented (`0009`); prod provider contract pending. | Local foundation complete; prod policy `OPEN`. |
| **D13** | Record-class retention, legal holds & auditable disposal | Legal + Records Management | Required before production data lifecycle enforcement (Phase 2C). | Deferred (`PO-05`, `OPEN`). |
| **D14** | Long-running workflow engine (PostgreSQL vs Temporal/etc.) | Platform Architecture | PostgreSQL `FOR UPDATE SKIP LOCKED` + durable job tables approved for Release 1 (`B-05`). | PG queue baseline (`B-05`); scale review `OPEN`. |

---

## 3. Unresolved Logical Model Gaps Identified in Task 21

1. **Polymorphic Target Enforcement Strategy (V4 Rule 12):** Six upcoming V4 tables (`role_bindings`, `contract_scopes`, `obligation_scopes`, `evaluation_targets`, `evidence_links`, `monitoring_subscriptions`) use `*_type` + `*_id` references; logical sign-off must mandate typed exclusive-arc composite FKs or domain-specific link tables before DDL generation.
2. **Contract-to-Document Version Separation (`X12`):** `documents` currently merges logical document identity and file version; splitting `documents` + `document_versions` must be finalized before linking `contract_versions.document_version_id` and `evidence_items.document_version_id`.
3. **EAM/CMMS Ownership Boundary (`S07`, `M01`):** Per Ref Arch v4 §5, maintenance assets, PM plans, and work-order task results originate in EAM/CMMS (not ApexERP/ApexQMS). A dedicated EAM connector contract (or synthetic EAM source) must be agreed before implementing `S07`.
4. **Effective-Date Interval Semantics (Schema v4 §8):** Half-open `[valid_from, valid_to)` vs closed `[valid_from, valid_to]` interval convention must be locked consistently across `contract_versions`, `contract_pricing_terms`, `supplier_site_approvals`, and `fx_rate_sets` (current `0007` uses inclusive dates; `temporal_authority.py` resolves half-open/historical windows deterministically).

---

## 4. V4 Logical Schema Sign-Off Exit Criteria Checklist

- [x] Complete 21-domain / 225-entity canonical inventory audited against actual code & Dev DB (`SCC_V4_CANONICAL_SCHEMA_ALIGNMENT.csv`).
- [x] All 7 critical scenarios (`C01`, `G02`, `S07`, `A01`, `E03`, `E04`, `E01`) traced end-to-end (`SCC_SEVEN_CRITICAL_SCENARIO_TRACEABILITY.csv`), with the other 7 scenarios (`G03`, `S03`, `Q02`, `L02`, `M01`, `A03`, `R02`) and `X01`–`X15` preserved.
- [ ] Formal Product Owner sign-off on `PO-02`, `PO-03`, `PO-04`, `PO-05`.
- [ ] Stakeholder sign-off on `D02`, `D03`, `D04`, `D05`, `D06`, `D11`, `D12` before Phase 2B physical DDL generation.
- [ ] Typed polymorphic enforcement policy (V4 Rule 12) approved for all upcoming Phase 2A/2B tables.
