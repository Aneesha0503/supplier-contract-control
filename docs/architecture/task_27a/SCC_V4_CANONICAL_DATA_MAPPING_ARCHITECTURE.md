# SCC Task 27A — V4 Canonical Data Mapping & Integration Architecture

**Document ID:** `SCC-27A-MAP`
**Baseline Commit:** `c0e1108756bdd4a884f32ac02b56e7891fb59d21`
**Companion CSVs:** [SCC_V4_INTEGRATION_CONFORMANCE_MATRIX.csv](SCC_V4_INTEGRATION_CONFORMANCE_MATRIX.csv), [SCC_V4_SOURCE_TO_CANONICAL_CROSSWALK.csv](SCC_V4_SOURCE_TO_CANONICAL_CROSSWALK.csv)

---

## 1. Enterprise Source-System Portfolio (11 Families)

SCC is an integration-first platform. The four existing synthetic providers (`ApexERP`, `ApexDMS`, `ApexQMS`, `ApexMail`) serve as reference implementations for `4` of the `11` enterprise source-system families required by Global Automotive Reference Architecture v4:

| # | Source Family | Reference / Target System | Current Status | Primary V4 Target Domains |
|---|---|---|---|---|
| 1 | ERP / Procure-to-Pay | ApexERP (SAP / Dynamics) | `LEGACY_REUSE` (`0012` + normalizer) | `supplier`, `procurement`, `finance`, `organisation` |
| 2 | CLM / Document Mgmt | ApexDMS (SharePoint / Icertis) | `LEGACY_REUSE` (`0012` + Doc Intel) | `contract`, `document`, `obligation`, `commercial` |
| 3 | QMS | ApexQMS (ETQ / TrackWise) | `LEGACY_REUSE` (`0012` + normalizer) | `quality`, `evidence`, `assurance` |
| 4 | Enterprise Email | ApexMail (M365 / Outlook) | `LEGACY_REUSE` (`0012` + parser) | `communication`, `document`, `evidence` |
| 5 | EAM / CMMS | Maximo / SAP PM | `MISSING` (target tables in `0018`) | `maintenance`, `procurement` |
| 6 | Global Trade / TMS | SAP GTS / Descartes | `MISSING` (partial table in `0018`) | `trade`, `procurement` |
| 7 | Sanctions / Risk Feeds | Dow Jones / Refinitiv / D&B | `MISSING` (target tables in `0018`) | `risk`, `supplier` |
| 8 | EDI / Supplier Portal | ANSI X12 / EDIFACT ASNs | `MISSING` | `procurement`, `quality` |
| 9 | PLM / Engineering | Teamcenter / Windchill | `MISSING` | `quality`, `contract`, `commercial` |
| 10 | Spend / Treasury / FX | ECB / Bloomberg / Treasury | `MISSING` | `finance`, `commercial`, `analytics` |
| 11 | Identity / Approvals | Azure AD / ServiceNow | `MISSING` | `platform`, `organisation`, `configuration` |

*Governance Note:* **MockEnv V4** (`Aneesha0503/MockEnv_SCC`) is referenced strictly as external source-system payload evidence and integration contract reference — never as SCC's canonical database schema.

---

## 2. Canonical Ingestion & Mapping Pipeline

```mermaid
flowchart LR
    SRC["11 Enterprise Source Families<br/>(Pull REST/OData + Future Webhooks)"] --> ORCH["0012 Durable Ingestion Queue<br/>R-01 Lease Fencing + R-03 Atomic DLQ"]
    ORCH --> NORM["Deterministic Normalizer<br/>Schema Validation + Decimal/ISO Normalization"]
    NORM --> ID["Identity Resolution (mapping)<br/>v4_ref_* + v4_identity_merge_candidates"]
    ID --> UPSERT["Canonical V4 Upsert<br/>Source Lineage + Checksum Idempotency"]
    UPSERT --> CORR["0013 Cross-Source Correlation<br/>Preserved correlation_links + Evidence Refs"]
    CORR --> EVAL["Assurance & Obligation Engine<br/>v4_evaluation_runs + v4_findings"]
```

---

## 3. Verified Mapping Gaps & Required Controls

1. **Missing `contract_line_id` Attribution on ERP Ingestion:** `ApexERP` PO lines and invoice lines normalize into legacy `purchase_order_lines` / `invoices`, but do not yet resolve and store `v4_contract_lines.id` + `v4_price_schedules.id` at ingest time (`WP-28A`).
2. **Deletion Tombstones (`D11`):** Today's incremental sync handles creates and updates via `source_sync_checkpoints`, but cannot record upstream soft/hard deletions without either mutating historical evidence or silently ignoring deletes. `WP-28B` introduces append-only `v4_source_deletion_tombstones`.
3. **Webhook & Event-Driven Intake:** Current `0012` connectors are poll-only. `WP-28B` adds HMAC-verified `v4_webhook_endpoints` and `v4_webhook_deliveries` that enqueue directly into `ingestion_jobs` with `ingestion_idempotency_receipts`.
4. **Immutable Identity Merge Ledger:** `v4_identity_merge_candidates` supports candidate proposals, but needs an append-only `identity_merge_events` table (`WP-28A`) and SoD enforcement (`WP-27B`) so golden-record supplier merges are reversible and auditable.
5. **Unstructured-to-Structured Bridge:** Documents ingested from ApexDMS and ApexMail pass through Task 6 (MinIO + ClamAV + OCR) → Task 7 (AI classification/extraction) → Task 8B (human review & promotion). Extracted facts MUST remain provenance-linked (`document_id`, `page_number`, `bounding_box`, `checksum`) when promoted into `v4_contract_lines` or `v4_obligations`.

---

## 4. Idempotency, Lineage & Tenant Isolation Guarantees

- **Idempotency:** Every ingested record is keyed by `(organization_id, source_system_id, external_entity_type, external_id, payload_sha256)` via `ingestion_idempotency_receipts`.
- **Lineage:** Original source payloads are never destructively overwritten; canonical rows carry `source_system_id`, `external_id`, `source_updated_at`, and `ingestion_job_id`.
- **No Live Ingestion in Task 27A:** Zero live source-system API calls or dataset ingestions were performed during this audit. Live ingestion remains gated behind formal `R-01`/`R-03` risk closure and explicit PO authorization.
