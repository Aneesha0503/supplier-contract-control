# WP-30C Stage C2 — Seven Semantic Mismatch Entity-Level Migration Report

**Project:** Supplier Contract Control (SCC) — Global Automotive Supplier Assurance Platform  
**Work Package:** WP-30C — Stage C2 (Wave 4: Seven Semantic Mismatch Migrations)  
**Migration Created:** `backend/alembic/versions/0006_wp30c_c2_semantic_backfill.py` (`revision = "0006_wp30c_c2_semantic_backfill"`, `31` chars ≤ `32`, `down_revision = "0005_wp30c_c1_shared_backfill"`)  
**Authorization:** `GATE-30C-06C2 = APPROVED WITH CONDITIONS` (2026-12-30)  
**Date:** 2026-12-30

---

## 1. Seven Entity-Level Semantic Migration Reports & Live Reconciliation (`scc_v4_wp30c_sandbox`)

| # | Semantic Area | Source Table(s) (`public.*`, Preserved Untouched) | Target Canonical Table(s) | Exact Mapping, Null/Duplicate Handling & Provenance | Source Rows | Target Rows | Orphans / Dups | Status |
|---:|---|---|---|---|---:|---:|---:|---|
| **1** | **Document assets & versions** | `public.documents` + `public.v4_document_versions` | `document.document_assets` | Unified `(organization_id, document_code, version)` → `(tenant_id, logical_document_key, version_key)` preserving exact UUID, `storage_uri`/`storage_key`, `sha256_checksum`/`sha256_digest`, `mime_type`, `authority_status`, and `source_system_key = 'SCC_LEGACY_BACKFILL'` | `3` | `3` | `0 / 0` | **100% MATCH** |
| **2** | **Document classifications & extraction runs** | `public.document_extraction_runs` | `document.document_classifications` + `document.document_extraction_runs` | Deterministic split: classification attributes (`classification_category`, `classification_confidence`) → `document.document_classifications`; execution provenance (`parser_version`, `document_checksum`, `ROW_NUMBER()` `run_no`) → `document.document_extraction_runs` | `0` | `0` / `0` | `0 / 0` | **100% MATCH** |
| **3** | **Procurement service entry lines** | `public.purchase_orders`, `purchase_order_lines`, `service_entry_sheets`, `service_entry_lines` | `procurement.purchase_orders`, `purchase_order_lines`, `service_entries`, `service_entry_lines` | Preserved exact UUIDs, quantities (`accepted_qty`/`submitted_qty`), milestone refs, and acceptance statuses; resolved historical NULL `purchase_order_id`/`purchase_order_line_id` via deterministic `SCC_LEGACY_BACKFILL` parent PO/PO-lines (zero silent drops!) | `2` SES / `2` lines | `2` SES / `2` lines | `0 / 0` | **100% MATCH** |
| **4** | **Quality inspections** | `public.quality_inspections` | `quality.inspections` | Preserved BOTH multi-version historical rows (`LOT-2026-90001` `v1` `SUPERSEDED` and `v2` latest) via `<lot>-<version>` `inspection_no` disambiguation; resolved NULL `plant_id` via tenant default `organisation.sites` + 1:1 `supplier.supplier_sites`; mapped `disposition` to MockEnv CHECK enum | `2` | `2` | `0 / 0` | **100% MATCH** |
| **5** | **Quality warranty claims** | `public.v4_warranty_claims` | `quality.warranty_claims` | Mapped `(id, organization_id, claim_code, supplier_legal_entity_id, created_at::date, status)` with `source_system_key = 'SCC_LEGACY_BACKFILL'` | `0` | `0` | `0 / 0` | **100% MATCH** |
| **6** | **Maintenance work orders** | `public.service_work_orders` | `maintenance.assets` + `maintenance.work_orders` | Deterministically seeded `maintenance.assets` per distinct `(organization_id, asset_tag)` resolving NULL `plant_id` via tenant default `organisation.sites`; backfilled all work orders preserving `work_order_number`, `external_record_id`, `work_order_type`, `work_order_status`, `scheduled_start_at::date`, and `contract_id` | `3` | `3` | `0 / 0` | **100% MATCH** |
| **7** | **Risk exposures** | `public.v4_risk_indicators` + `v4_risk_exposure_snapshots` | `risk.risk_indicators` + `risk.risk_exposures` | Deterministic tenant-scoped mapping joining parent `risk.risk_assessments` (`evidence_ref = 'SCC_LEGACY_BACKFILL'`); zero unmapped/conflicting records | `0` | `0` | `0 / 0` | **100% MATCH** |

---

## 2. Legacy Coexistence Confirmation (`ODD-03`)

- Zero legacy `public.*` tables were dropped, renamed, or truncated.
- All `7` source tables remain intact and queryable alongside the newly populated canonical shared-domain tables.
