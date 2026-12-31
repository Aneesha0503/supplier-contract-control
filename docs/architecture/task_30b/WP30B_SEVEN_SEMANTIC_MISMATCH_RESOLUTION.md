# WP-30B — Seven Semantic Mismatch Resolution Specifications (`ODD-05`)

**Document ID:** `WP30B-SEM7`
**Governance Rule:** Every resolution preserves MockEnv's authoritative shared physical table verbatim without merging semantically distinct SCC concepts.

---

## 1. `document.document_assets` and `public.v4_document_versions`
- **Canonical Targets:** `document.document_assets` (logical document header/identity) AND `document.document_versions` (immutable versioned binary/checksum snapshots) — both adopted verbatim from MockEnv `002_supplier_document.sql`.
- **Existing SCC Sources:** `public.documents` (legacy), `public.v4_document_versions` (Wave 3).
- **Column & FK Mapping:** `public.documents.id` → `document.document_assets.id`; `v4_document_versions` rows (`document_id`, `version_number`, `sha256_checksum`, `storage_uri`) → `document.document_versions(tenant_id, document_asset_id, ...)`.
- **Application Changes:** Update `DocumentStorageService` (MinIO/ClamAV), `v4_contracts.py`, and `documents.py` to write logical header to `document.document_assets` and immutable file versions to `document.document_versions`.
- **Verification:** Upload → ClamAV scan → SHA-256 check → version 2 upload preserves version 1 immutability.

## 2. `document.document_classifications` and `public.document_extraction_runs`
- **Canonical Targets (STRICTLY SEPARATE):**
  - `document.document_classifications` (shared MockEnv physical table storing canonical 14-category document classification labels/confidence).
  - `obligation.document_extraction_runs` (SCC-owned Task 8B extraction-run ledger + `document_extracted_facts`, `document_obligation_candidates`, `document_fact_corrections`, `document_review_decisions`).
- **Rule Enforced (`ODD-05`):** NEVER merge extraction runs into `document.document_classifications`. Extraction runs reference `document.document_assets(tenant_id, id)` and optionally link `document.document_classifications(tenant_id, id)`.
- **Verification:** Task 8B human review, fact correction immutability, DB SoD, and obligation promotion tests pass unchanged.

## 3. `procurement.service_entry_lines`
- **Canonical Target:** `procurement.service_entry_lines` (adopted verbatim from MockEnv `004_procurement_quality_maintenance.sql` + `007` `service_entries.source_record_key`).
- **Existing SCC Source:** `public.service_entry_lines` (legacy Services Assurance).
- **Mapping & Migration:** Map `organization_id` → `tenant_id`, `service_entry_sheet_id` → `service_entry_id`, `quantity` / `unit_price` / `line_amount` (`NUMERIC(18,4)`) into MockEnv's exact columns; preserve legacy `public.service_entry_lines` during Wave 2 coexistence until Services Assurance cuts over.
- **Verification:** Existing Services Assurance pytest suite (`S07`) passes against `procurement.service_entry_lines`.

## 4. `quality.inspections`
- **Canonical Target:** `quality.inspections` (MockEnv `004_procurement_quality_maintenance.sql`).
- **Existing SCC Source:** `public.quality_inspections` (legacy QMS).
- **Mapping & Migration:** Map `organization_id` → `tenant_id`, `grn_id` → `goods_receipt_id`, `accepted_qty`/`rejected_qty`/`inspection_result` → MockEnv columns; composite FK `(tenant_id, goods_receipt_id)` → `procurement.goods_receipts(tenant_id, id)`.
- **Verification:** Goods Assurance quality-defect rules (`Q01`) & ApexQMS normalizer produce identical `Decimal` outcomes.

## 5. `quality.warranty_claims`
- **Canonical Target:** `quality.warranty_claims` (MockEnv `004_procurement_quality_maintenance.sql`).
- **Existing SCC Source:** `public.v4_warranty_claims` (Wave 5).
- **Mapping & Migration:** Adopt MockEnv's exact columns and composite FKs (`warranty_term_id`, `supplier_legal_entity_id`, `claimed_amount`, `currency_code`, `status`); update `backend/app/api/v1/v4_global_automotive.py` and `src/services/v4GlobalAutomotiveApi.ts`.
- **Verification:** `G02` duplicate-charge & warranty cost recovery scenario passes with exact `Decimal` precision.

## 6. `maintenance.work_orders`
- **Canonical Target:** `maintenance.work_orders` (MockEnv `004_procurement_quality_maintenance.sql` + `007` `idx_wo_source_record_key`).
- **Existing SCC Source:** `public.service_work_orders` (legacy Services Assurance) + `public.v4_work_order_task_results` (Wave 5).
- **Mapping & Migration:** Adopt `maintenance.work_orders` + `maintenance.work_order_task_results` verbatim; map `service_work_orders` records during Wave 2 coexistence and cut over Services Assurance EAM endpoints.
- **Verification:** `M01` / `S07` maintenance work-order technical vs. contractual acceptance tests pass.

## 7. `risk.risk_exposures`
- **Canonical Target:** `risk.risk_exposures` (MockEnv `005_finance_trade_risk_communication.sql`).
- **Existing SCC Source:** `public.v4_risk_exposure_snapshots` (Wave 5).
- **Mapping & Migration:** Adopt `risk.risk_exposures` verbatim for live exposure records; preserve historical snapshot semantics by retaining `analytics.metric_snapshots` / `risk.risk_assessments` for time-series history without altering MockEnv's `risk.risk_exposures` DDL.
- **Verification:** `E01` / `R02` sanctions & supplier risk exposure tests pass with `WP-27B` maker-checker SoD intact.
