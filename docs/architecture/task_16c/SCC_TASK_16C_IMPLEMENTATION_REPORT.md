# SCC Task 16C — Canonical Upsert Adapter & Controlled C01 End-to-End Implementation Report

**Project:** SCC — Global Automotive Supplier Assurance Platform (*Supplier Contract Control*)  
**Task:** Task 16C — Canonical Upsert Adapter & Controlled C01 End-to-End Demonstration  
**Repository:** `https://github.com/Aneesha0503/supplier-contract-control.git` (`origin/main`)  
**Verified Starting Commit:** `491a5f21139e6494a76b2613a20d972d3dc7b7f2`  
**Target Schema Revision:** `0011_scc_app_privilege_parity` (**ZERO new migrations, ZERO schema alterations**)  
**Date:** 2026-12-29  
**Aligned Capabilities:** Capability 1 (Data Ingestion), Capability 2 (Obligation Extraction / Document Provenance), Capability 3 (Compliance Engine), Capability 4 (Contract Knowledge Model)  
**Aligned v4 Domains:** `integration`, `mapping`, `contract`, `procurement`, `finance`, `assurance`  
**Blocker Closed:** `GAP-04A` (Controlled canonical upsert from real ApexDMS & ApexERP APIs into existing `0011` PostgreSQL tables)

---

## 1. Executive Summary

Task 16C implements a controlled, tenant-scoped, idempotent canonical upsert adapter (`backend/app/modules/integrations/c01_canonical_upsert.py`) that reads **real records from the existing mock ApexDMS and ApexERP FastAPI applications** (`sources/apex_dms/` and `sources/apex_erp/`, seeded from `data/manufacturing_demo/` with zero modifications to those assets) and persists them atomically into SCC's existing PostgreSQL schema strictly at migration **`0011_scc_app_privilege_parity`** under the least-privilege **`scc_app`** runtime role with PostgreSQL RLS `ENABLE`+`FORCE`.

It also adds a 10-line historical-window enhancement to `backend/app/modules/assurance/temporal_authority.py` so that when a multi-version contract has a newer version effective in the future (`v2.0` / `v3.0`), evaluating a historical PO dated prior to the newer version's effective date (`PO-2026-1003` on `2026-01-23`) deterministically resolves the historically active executed version (`v1.0`).

Together with Task 16B, the complete synthetic **C01 (Contract Price Amendment Mismatch)** vertical slice is now proven end-to-end on `0011`:
**ApexDMS + ApexERP HTTP APIs → SCC Canonical Persistence (`0011`) → Temporal Contract Authority Resolution → Deterministic `Decimal` Financial Evaluation → Idempotent Case Escalation → Full Restart Recovery → Existing UI/API Visibility → Cross-Tenant RLS Isolation.**

---

## 2. Reused Mock Source Systems & Verified API Contracts

Zero changes were made to `sources/`, `applications/synthetic-data-factory/`, or `data/manufacturing_demo/`.

| Source System | Auth Headers | Verified Read-Only Endpoints Consumed | Verified Serializer Fields Used |
|---|---|---|---|
| **ApexERP** (`sources/apex_erp/app/main.py`) | `X-API-Key`, `X-Tenant-ID: org-helios-mfg-001` | `GET /api/v1/suppliers`, `GET /api/v1/purchase-orders`, `GET /api/v1/goods-receipts`, `GET /api/v1/invoices`, `GET /api/v1/sync/events?cursor=...` | `supplierCode`, `legalName`, `poNumber`, `contractNumber`, `orderDate`, `lines[].ordered_qty/unit_price`, `grnNumber`, `receiptDate`, `invoiceNumber`, `documentType`, `lines[].invoiced_qty/unit_price/line_amount`, `sync.nextCursor` |
| **ApexDMS** (`sources/apex_dms/app/main.py`) | `X-API-Key`, `X-Tenant-ID: org-helios-mfg-001` | `GET /api/v1/contracts`, `GET /api/v1/contracts/{id}/versions`, `GET /api/v1/amendments`, `GET /api/v1/documents`, `GET /api/v1/sync/events?cursor=...` | `contractNumber`, `annualCeilingAmount`, `priceTolerancePct`, `commercialSchedule`, `versionLabel`, `versionStatus`, `sequenceNumber`, `executedDocumentId`, `amendmentNumber`, `status`, `skuCode`, `newUnitPrice`, `signedByBuyer`, `signedBySupplier`, `documentId`, `sha256`, `sync.nextCursor` |

---

## 3. Source-to-Canonical Mapping Matrix (`0011` Tables Only)

| Upstream Source Entity | Target SCC `0011` Table(s) | Idempotency Key / Upsert Rule | Immutability / Security Control |
|---|---|---|---|
| Source Provider Registration | `source_systems` | `(organization_id, system_code)` (`APEX_ERP`, `APEX_DMS`) | `external_tenant_ref` verified against mapped tenant |
| Sync Batch & Events | `ingestion_batches`, `ingestion_events` | `uq_ingestion_events_org_src_evt` (`organization_id`, `source_system_id`, `external_event_id`) + `payload_sha256` | Immutable forensic log (`trg_ingestion_events_immutable`) |
| Cursor Checkpoint | `source_sync_checkpoints` | `(organization_id, source_system_id, source_entity_type='SYNC_EVENTS')` | Advanced **ONLY** after full atomic batch commit succeeds |
| Invalid / Unmapped Record | `quarantined_records` | New `OPEN` row per unmapped supplier/contract/PO | Secrets redacted; never guesses parent entities |
| ApexERP Supplier | `suppliers`, `external_entity_mappings` | `(organization_id, code)` & `(organization_id, source_system, external_vendor_id)` | `record_origin='INTEGRATED'`, `sync_status='SYNCED'` |
| ApexDMS Document | `documents` | `(organization_id, document_code)` | Preserves SHA-256 digest & `document_role` (`EXECUTED_CONTRACT`, `EXECUTED_AMENDMENT`, `PROPOSED_AMENDMENT`) |
| ApexDMS Contract | `contracts`, `external_master_mappings` | `(organization_id, contract_number)` & `entity_type='CONTRACT'` | Updates mutable metadata (`title`, `total_contract_value`, `price_schedule`, `current_version_id`) |
| ApexDMS Contract Version | `contract_versions` | `(organization_id, contract_id, version_number)` | **NEVER direct `UPDATE`** on `contract_versions` under `scc_app`; existing versions skipped immutably; new superseding versions close prior version via `0008` `SECURITY DEFINER` `public.scc_supersede_contract_version` preserving immutable `effective_to` |
| ApexDMS Amendment | `contract_amendments` | `(organization_id, contract_id, amendment_code)` | Executed (`signedByBuyer` & `signedBySupplier`) → `EXECUTED` + `executed_document_id`; unsigned draft → `DRAFT` (non-binding evidence only) |
| ApexERP Purchase Order | `purchase_orders`, `purchase_order_lines` | `(organization_id, po_number)` & `(purchase_order_id, line_number)` | Exact `Decimal` (`quantize_ledger`); quarantines if supplier/contract unmapped |
| ApexERP Goods Receipt | `goods_receipts`, `goods_receipt_lines` | `(organization_id, grn_number)` & `(goods_receipt_id, line_number)` | Quarantines if parent PO missing (Decision D2) |
| ApexERP Invoice | `supplier_invoices`, `supplier_invoice_lines` | `(organization_id, source_system_id, external_record_id)` | Exact `Decimal` signed convention (`INVOICE`/`DEBIT_NOTE` ≥ 0, `CREDIT_NOTE` ≤ 0) |
| Cross-Source Edges | `correlation_links` | `uq_corr_links_org_edge` | `CONTRACT->DOCUMENT (REFERENCES)`, `CONTRACT->PO (GOVERNS)`, `PO->GRN (FULFILLS)`, `PO->INVOICE (BILLS/CREDITS)` |

---

## 4. Security, Tenant Mapping, Transaction Atomicity & Secret Redaction

1. **Fail-Closed Tenant Mapping:** `C01UpsertConfig.resolve_organization_id()` requires an explicit `tenant_mapping: dict[str, UUID]` mapping (`"org-helios-mfg-001" -> org_id`). Any unmapped `source_tenant_id` or response `meta.tenantId` mismatch raises `SourceTenantMappingError` immediately before touching the database.
2. **PostgreSQL RLS & Least-Privilege `scc_app`:** Every database query/write runs under `scc_app` with `set_rls_org_context(db, organization_id)` and PostgreSQL RLS `ENABLE`+`FORCE`. Cross-tenant access from Tenant B returns `[]` or `404`.
3. **Atomic Batch Rollback & Safe Checkpoints:** All upserts execute inside `db.begin_nested()` and commit only at the end. Any mid-batch failure rolls back all canonical writes atomically and leaves `source_sync_checkpoints` unadvanced.
4. **Secret Redaction:** `_redact_secrets()` strips configured `X-API-Key` / `Authorization` values from all raised errors and `quarantined_records.reason_detail`.

---

## 5. Controlled C01 Calculation Evidence (Real `data/manufacturing_demo/` Records)

All three real linked scenarios were fetched from real `ApexDMS` and `ApexERP` FastAPI apps and evaluated on disposable `0011` PostgreSQL under `scc_app`:

| Scenario | Source Records | `as_of_date` (`PO.order_date`) | Resolved Version & Amendments | Financial Result (`Decimal`) | Outcome |
|---|---|---|---|---|---|
| **`SCN-03`** (Price Overcharge vs Executed Base) | `CTR-2025-1002`, `PO-2026-1003` (`50 MT` `SKU-AL-7075` @ `$3,840.00/MT`), `GRN-2026-1003` (`50 MT`), `INV-2026-1003` (`50 MT` @ `$4,032.00/MT`) | `2026-01-23` | Historical `v1.0` (`2025-09-01`..`2026-03-01`); `v2.0`/`AMD-2026-001` (`2026-03-01`) & `v3.0` (`2027-09-01`) not yet effective | `supportedPayable = 192000.0000`, `netInvoicedBaseAmount = 201600.0000`, **`priceVarianceHold = 9600.0000`** (`+5.0%` unauthorized surcharge) | `RULE-PRICE-INV-VAR-02` **FAIL** → Escalated idempotently to `AssuranceCase` (`claimAmount = 9600.0000 USD`, `linkedCorrelationCount = 9`) |
| **`SCN-08`** (Executed Amendment Applied Post-Effective-Date) | `CTR-2025-1002`, `AMD-2026-001` (executed `2026-03-01`, `SKU-SS-316L = $2,810.00/MT`), `PO-2026-1008` (`40 MT` @ `$2,810.00/MT`), `GRN-2026-1008`, `INV-2026-1008` | `2026-03-10` | `v2.0` + executed `AMD-2026-001` (ignoring future `v3.0` effective `2027-09-01`) | `supportedPayable = 112400.0000`, **`priceVarianceHold = 0.0000`** | Price rules **PASS** (`COMPLIANT`) |
| **`SCN-07`** (Unsigned Draft Amendment Non-Binding) | `CTR-2023-1004`, unsigned `AMD-2026-DRAFT-004`, `PO-2026-1007`, `GRN-2026-1007`, `INV-2026-1007` | `2026-02-15` | `AMD-2026-DRAFT-004` preserved in `temporalAuthority.nonBindingAmendments` | Unsigned draft never alters binding contract price | Non-binding draft isolated cleanly |

---

## 6. Verification & Test Results

| Command | Scope | Result |
|---|---|---|
| `.\backend\.venv\Scripts\python.exe -m pytest backend/tests/test_c01_canonical_upsert_e2e_16c.py -v` | Task 16C disposable `0011` PG E2E + security/quarantine/rollback/restart/RLS | **2 / 2 PASSED** (21.43s) |
| `.\backend\.venv\Scripts\python.exe -m pytest backend/tests/test_c01_canonical_upsert_e2e_16c.py backend/tests/test_c01_temporal_price_and_case_escalation_16b.py backend/tests/test_contract_knowledge_p1t13.py backend/tests/test_contract_knowledge_pg_p1t13b.py -v` | Task 16C + Task 16B + Contract Knowledge (unit + PG) regression | **15 / 15 PASSED** (62.71s) |
| `npm test -- --run` | Frontend Vitest suite | **59 / 59 PASSED** (12 / 12 files, 3.15s) |
| `npm run build` (`tsc -b && vite build`) | TypeScript + Vite production build | **PASSED** (10.47s) |

### Environment & Guardrail Verification
- `supplier_contract_control` (dev DB): verified untouched at **`0011_scc_app_privilege_parity`**.
- `supplier_contract_control_test` (shared test DB): verified at **`0012_ingestion_orchestration`** (pytest `conftest.py` session head; Task 16C tests ran exclusively on disposable `0011` DBs).
- Ephemeral disposable DBs: **0 leftover `scc_t16c_*` databases**.
- `sources/`, `applications/synthetic-data-factory/`, `data/manufacturing_demo/`, `backend/alembic/versions/`: **0 files modified**.

---

## 7. Known Limitations & Next Migration-Gated Milestones

1. **ERP-Only Scope (No ApexQMS in Task 16C):** Because ApexQMS is intentionally excluded from Task 16C, `C01UpsertConfig.default_inspection_required` defaults to `False` (setting `GoodsReceipt.source_inspection_status="NOT_REQUIRED"`) rather than fabricating QMS inspections. When ApexQMS ingestion is added, `default_inspection_required=True` will enforce full QMS lot acceptance.
2. **Single-Worker Controlled Sync (`0011`):** Multi-worker lease-based job claiming, retry backoffs, and dead-letter queues remain gated on applying Migration **`0012_ingestion_orchestration`** (`GAP-01`, Task 17).
3. **Unified Correlation & Unified Assurance Eval Endpoints:** Still use in-memory repositories in production DI until Migrations **`0013`** (`GAP-02`, Task 18) and **`0014`** (`GAP-03`, Task 19) are approved.
4. **Continuous Monitoring & Outbound Supplier Communications:** Gated on Migration **`0015`** (`GAP-06`, `GAP-07`, Task 20).
