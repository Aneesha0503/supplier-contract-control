# WP-30C Wave 7C — Complete `DEF-C5-02` Dependency Migration Matrix (Deliverable 3)

**Work Package:** WP-30C — Wave 7C Assessment  
**Source Evidence:** Live AST/import scan of `backend/app/api/v1/` and `backend/app/{modules,services,core}/` (`ade1cdf2a6ad5bd37084f75785f5991a86cf5fd9`)  
**Date:** 2026-12-31

---

## 1. Legacy-ORM API Routers (`15` Routers + `1` Hybrid `v4_domains.py`)

| # | Router File | Routes | Legacy `public.*` Tables Used | Canonical V4 Target Schema(s) | Wave 7C Target | API Compatibility / Audit / RLS Impact |
|---:|---|---:|---|---|---|---|
| 1 | `app/api/v1/v4_foundation.py` | 7 | `v4_tenants`, `v4_corporate_organisations`, `v4_business_units`, `v4_site_calendars`, `v4_tolerance_profiles`, `v4_approval_matrices`, `v4_ref_*` | `organisation.*`, `configuration.*`, `platform.*` (reference) | **7C-1** | Preserve JSON DTOs; `platform.tenants` NEVER queried directly by `scc_app`; `public.audit_logs` preserved |
| 2 | `app/api/v1/v4_suppliers.py` | 7 | `v4_supplier_groups`, `v4_supplier_legal_entities`, `v4_supplier_sites`, `v4_supplier_site_approvals`, `v4_identity_merge_candidates` | `supplier.*`, `mapping.*` | **7C-1** | Preserve `/v4/suppliers/*` DTOs; `app.current_tenant_id` forced RLS; `public.audit_logs` preserved |
| 3 | `app/api/v1/v4_contracts.py` | 8 | `v4_contract_parties`, `v4_contract_lines`, `v4_contract_pricing_terms`, `v4_amendment_changes`, `v4_amendment_signatories`, `v4_document_versions` | `contract.*`, `commercial.*`, `document.*` | **7C-1** | Preserve temporal pricing & amendment DTOs; `public.audit_logs` preserved |
| 4 | `app/api/v1/v4_operations.py` | 8 | `v4_evaluation_runs`, `v4_findings`, `v4_case_findings`, `v4_credit_entitlements`, `v4_credit_applications`, `v4_communication_*`, `v4_monitoring_*`, `v4_spend_facts` | `assurance.*`, `communication.*`, `monitoring.*`, `analytics.*` | **7C-1** | Preserve `/v4/operations/summary` DTOs used by frontend; `public.audit_logs` preserved |
| 5 | `app/api/v1/v4_global_automotive.py` | 6 | `v4_fx_rate_sets`, `v4_tariff_measures`, `v4_sanctions_screenings`, `v4_maintenance_assets`, `audit_logs` | `finance.*`, `trade.*`, `risk.*`, `maintenance.*` | **7C-1** | Keep `public.audit_logs` untouched (`ODD-04`) |
| 6 | `app/api/v1/suppliers.py` | 7 | `suppliers`, `contracts`, `assurance_cases`, `recovery_claims`, `external_entity_mappings`, `source_systems` | `supplier.*`, `contract.*`, `assurance.*`, `mapping.*` | **7C-2** | Preserve frontend `Supplier` DTO; read-only source provenance preserved |
| 7 | `app/api/v1/contracts.py` | 4 | `contracts`, `contract_versions`, `obligations`, `documents`, `assurance_cases`, `recovery_claims`, `suppliers` | `contract.*`, `obligation.*`, `document.*`, `assurance.*`, `supplier.*` | **7C-2** | Preserve frontend `Contract` DTO + temporal version views |
| 8 | `app/api/v1/documents.py` | 3 | `documents`, `contracts`, `suppliers` | `document.*`, `contract.*`, `supplier.*` | **7C-2** | Preserve `/documents` upload metadata & idempotency |
| 9 | `app/api/v1/cases.py` | 8 | `assurance_cases`, `evidence_items`, `approval_workflows`, `recovery_claims`, `contracts`, `suppliers` | `assurance.*`, `evidence.*`, `contract.*`, `supplier.*` | **7C-2** | Preserve SoD & `public.audit_logs` immutability |
| 10 | `app/api/v1/workflows.py` | 4 | `approval_workflows`, `assurance_cases` | `assurance.*`, `configuration.*` | **7C-2** | Preserve human-in-the-loop approval & SoD checks |
| 11 | `app/api/v1/governance.py` | 4 | `audit_logs`, `approval_workflows`, `assurance_cases`, `contracts`, `organization_settings`, `recovery_claims`, `suppliers` | `configuration.*`, `assurance.*` (keep `public.audit_logs` protected!) | **7C-2** | **`public.audit_logs` remains permanently in `public`** |
| 12 | `app/api/v1/assurance.py` | 12 | `assurance_runs` (+ engine services) | `assurance.*`, `procurement.*`, `quality.*`, `finance.*` | **7C-3** | Preserve Goods Assurance deterministic outcomes |
| 13 | `app/api/v1/services_assurance.py` | 11 | `assurance_runs` (+ service engine) | `assurance.*`, `procurement.*`, `maintenance.*` | **7C-3** | Preserve Services Assurance deterministic outcomes |
| 14 | `app/api/v1/integrations.py` | 35 | `source_systems`, `ingestion_batches`, `ingestion_events`, `quarantined_records`, `source_sync_checkpoints`, `external_master_mappings`, `correlation_links` | `integration.*`, `mapping.*` (**keep `public.correlation_links` protected!**) | **7C-4 (R-01/R-03 Gated)** | **Gated by R-01/R-03 verification; never alter `public.correlation_links`** |
| 15 | `app/api/v1/auth.py` | 4 | `organizations`, `users`, `revoked_tokens`, `legal_entities`, `plants` | **PROTECTED COEXISTENCE** (`platform.resolve_*` + `public.users`/`revoked_tokens`/`organizations`) | **RETAIN (NO DROP)** | Modified Option A already 100% live (`TSEC-01`..`15` passing) |

---

## 2. Legacy-ORM Services, Modules & Core Files (`32` Files)

| Sub-Wave | Files (`32` total) | Canonical Target / Disposition |
|---|---|---|
| **7C-1 (`2` files)** | `modules/assurance/v4_domain_rules.py`, `modules/assurance/evaluation/postgres_repository.py` | Cut over `public.v4_*` reads/writes to `assurance.*`, `commercial.*`, `procurement.*`, `quality.*`, `evidence.*` (keep `public.audit_logs`). |
| **7C-2 (`5` files)** | `modules/contracts/knowledge/postgres_repository.py`, `modules/contracts/schemas.py`, `modules/contracts/versioning_service.py`, `modules/doc_intel/postgres_review_repository.py`, `modules/cases/escalation.py` | Cut over to `contract.*`, `obligation.*`, `document.*`, `evidence.*`, `assurance.*`; keep `public.correlation_links` & `public.audit_logs` untouched. |
| **7C-3 (`7` files)** | `modules/assurance/evidence_loader.py`, `modules/assurance/result_repository.py`, `modules/assurance/temporal_authority.py`, `modules/assurance/services/evidence_loader.py`, `modules/assurance/services/rate_reconciliation.py`, `modules/assurance/services/result_repository.py`, `modules/assurance/services/sla_calculator.py` | Cut over to `procurement.*`, `quality.*`, `maintenance.*`, `finance.*`, `commercial.*`, `monitoring.*`, `assurance.*`; preserve `public.correlation_links` reads. |
| **7C-4 (`15` files — R-01/R-03 Gated)** | `modules/integrations/orchestration/postgres_store.py`, `modules/integrations/worker.py`, `modules/correlation/postgres_repository.py`, `modules/integrations/correlation.py`, `modules/integrations/c01_canonical_upsert.py`, `modules/integrations/connection_service.py`, `modules/integrations/identity.py`, `modules/integrations/intake.py`, `modules/integrations/mapping_service.py`, `modules/integrations/normalizer.py`, `modules/integrations/quarantine.py`, `modules/integrations/registry.py`, `modules/integrations/services_normalizer.py`, `modules/integrations/supplier_foundation.py`, `modules/integrations/supplier_ingestion.py` | Cut over to `integration.*` & `mapping.*` **ONLY AFTER** R-01/R-03/TSEC-11 pass `100%` against `integration.*` on disposable PG `18.7` & `16.16`. **`public.correlation_links` remains permanently untouched.** |
| **Protected Core (`3` files — RETAIN)** | `core/audit.py`, `core/database.py`, `core/security.py` | **PERMANENTLY PRESERVED** (`public.audit_logs` `ODD-04`, `app.current_tenant_id` `ODD-01`, `platform.resolve_*` Modified Option A, `public.organizations` FK parent of `public.correlation_links`). |
