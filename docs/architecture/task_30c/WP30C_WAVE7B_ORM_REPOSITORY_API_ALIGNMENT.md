# WP-30C Wave 7B — ORM, Repository & API Alignment Report

**Work Package:** WP-30C — Wave 7B  
**Date:** 2026-12-31

---

## 1. `CanonicalV4Base` Models (`21` Verified Models)

| Schema | Model(s) Mapped in `backend/app/models/v4_canonical_schemas.py` |
|---|---|
| `organisation` | `CanonicalLegalEntity` (`legal_entities`), `CanonicalSite` (`sites`) |
| `supplier` | `CanonicalSupplier` (`suppliers`) |
| `document` | `CanonicalDocumentAsset` (`document_assets`) |
| `contract` | `CanonicalContract` (`contracts`), `CanonicalContractVersion` (`contract_versions`), `CanonicalContractAmendment` (`contract_amendments`) |
| `procurement` | `CanonicalPurchaseOrder` (`purchase_orders`), `CanonicalServiceEntry` (`service_entries`), `CanonicalServiceEntryLine` (`service_entry_lines`) |
| `quality` | `CanonicalQualityInspection` (`inspections`) |
| `maintenance` | `CanonicalMaintenanceWorkOrder` (`work_orders`) |
| `finance` | `CanonicalInvoice` (`invoices`) |
| `risk` | `CanonicalRiskExposure` (`risk_exposures`) |
| `obligation` | `CanonicalObligation` (`obligations`) |
| `evidence` | `CanonicalEvidenceItem` (`evidence_items`) |
| `assurance` | `CanonicalAssuranceCase` (`assurance_cases`), `CanonicalEvaluationResult` (`evaluation_results`), `CanonicalEvaluationRun` (`evaluation_runs`) |
| `configuration` | `CanonicalConfigurationSet` (`configuration_sets`) |
| `analytics` | `CanonicalMetricSnapshot` (`metric_snapshots`) |

## 2. Canonical API Endpoints Verified Live (`backend/app/api/v1/v4_domains.py`)

- `GET /api/v1/v4/domains/canonical/summary` — `200 OK`
- `GET /api/v1/v4/domains/canonical/workflows/overview` — `200 OK`
- `GET /api/v1/v4/domains/canonical/suppliers` — `200 OK`
- `GET /api/v1/v4/domains/canonical/contracts` — `200 OK`
- `GET / POST /api/v1/v4/domains/canonical/obligations` — `200 OK` / `201 Created` (audited to `public.audit_logs`)
- `GET / POST /api/v1/v4/domains/canonical/evidence` — `200 OK` / `201 Created` (audited to `public.audit_logs`)
- `GET / POST /api/v1/v4/domains/canonical/assurance/cases` — `200 OK` / `201 Created` (audited to `public.audit_logs`)
- `GET /api/v1/v4/domains/canonical/{schema_name}/{table_name}` — `200 OK` (and **`403 TENANT_ROOT_ACCESS_RESTRICTED`** on `platform/tenants`)
