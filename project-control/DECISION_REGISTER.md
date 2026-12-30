# SCC Decision Register

**Last Updated:** 2026-12-29  
**Governance:** No approved architecture or schema decision may be silently overridden. Items marked `PENDING_PO_APPROVAL` block execution of the dependent task.

---

## 1. Immediate Execution & Release-1 Decisions Requiring Product Owner Approval

| ID | Decision | Recommended Stance | Impact / Dependency | Owner | Status |
|---|---|---|---|---|---|
| **PO-01** | **Apply Migration `0012_ingestion_orchestration` to Dev DB (`supplier_contract_control`)** | Approve controlled application with pre-migration `pg_dump` backup & post-migration parity checks (dev DB only; test DB stays untouched). | Unblocks `GAP-01` and live `/api/v1/integrations/ingestion/*` routes (**Task 17B**). | Human Product Owner | `APPROVED_EXECUTED (Task 17B)` |
| **PO-02** | **Approve Controlled Application of Migration `0013_correlation_persistence` to Dev DB (`supplier_contract_control`) — Task 18C** | Migration `0013` code artifact & disposable-DB verification completed in Task 18B (`36/36` backend, `59/59` frontend). Separate PO approval required before applying to `supplier_contract_control`. | Closes `GAP-02` on Dev DB and unblocks Task 19 (`0014` Assurance Evaluation). | Human Product Owner + ChatGPT | `PENDING_PO_APPROVAL` |
| **PO-03** | **Retain `organization_id` as Physical `tenant_id` for Release 1** | Preserve `organization_id` across all 64 existing tables and 62 RLS policies for Release 1; add `corporate_organisations` & `business_units` additively in Phase 2B. | Explicit trade-off vs v4 Rule 1 (`platform.tenants` vs `organisation.organisations`); avoids destructive RLS rewrite. | Human Product Owner + ChatGPT | `PENDING_PO_APPROVAL` |
| **PO-04** | **Retain Split Goods/Services Rate Tables (`contract_price_schedules` + `service_rate_cards`) for Release 1** | Keep both existing tables operational to preserve zero-regression Goods/Services UIs; introduce unified v4 `contract_lines` in Phase 2B. | Explicit trade-off vs v4 `D04` (`contract_lines`); keeps `C01` fast and low-risk. | Human Product Owner + ChatGPT | `PENDING_PO_APPROVAL` |
| **PO-05** | **Defer 39 Specialized Global Automotive Entities (Trade, Risk/Sanctions, Warranty, FX, Residency) to Phase 2C** | Keep `trade` (8), `risk` (9), `warranty/replacement` (4), `FX` (2), and regional residency tables deferred until licensed providers & stakeholder decisions `D01/D07/D08` are finalized. | Prevents fabricating unsupported mock data for external feeds. | Human Product Owner + ChatGPT | `PENDING_PO_APPROVAL` |
| **PO-06** | **Default Git Commit & Push to GitHub (`origin/main`) After Every Task** | Standing approval granted by Product Owner (2026-12-29): automatically commit and push completed work, reports, and `project-control/` updates to `origin/main` (GitHub only — never `azure` unless separately requested) so ChatGPT stays synchronized. **Scope boundary:** Supersedes the earlier no-commit default ONLY; **never** authorizes database migrations, schema changes, live ingestion, external integrations, or other restricted actions. | Enables seamless Antigravity ↔ ChatGPT sync after every task without weakening DB/security gates. | Human Product Owner | `APPROVED` |
| **PO-07** | **Single-File V4 Database Baseline Workflow (Pre-Production Development Mode)** | Explicitly approved and executed by Product Owner (2026-12-30): remove the historical 18-file migration chain (`0001`–`0018`, preserved in Git history at `22cac78`) from `backend/alembic/versions/` and maintain ONE authoritative baseline (`0001_v4_baseline.py` + `backend/alembic/baseline/v4_baseline_schema.sql` + `v4_baseline_ref_seeds.sql`) plus `backend/scripts/reset_dev_db.py` for fast local/dev DB refresh and parity verification. Do NOT create incremental `0019+` migrations during pre-production development; freeze `0001_v4_baseline.py` and switch to incremental upgrades only upon production customer go-live. `public.correlation_links` remains permanently preserved. | Eliminates multi-file migration overhead during active V4 development while keeping 100% ORM/RLS/trigger/privilege parity. | Human Product Owner | `APPROVED_EXECUTED` |

---

## 2. Approved Baseline Decisions (Locked)

| ID | Decision | Approved Stance | Source Reference | Status |
|---|---|---|---|---|
| **B-01** | **Reuse 4 Synthetic Source Systems + Lab** | Reuse `ApexERP:8101`, `ApexDMS:8102`, `ApexQMS:8103`, `ApexMail:8104`, and `Lab:8100` under `sources/`; do not rebuild. | Task 0 Audit B & Operating Rule 5 | `APPROVED` |
| **B-02** | **PostgreSQL Security Baseline** | Composite `(organization_id, id)` FKs, RLS `ENABLE`+`FORCE`, transaction-local `set_rls_org_context()`, `postgres` owner, least-privilege `scc_app` via `db_privileges.py`, append-only triggers. | Migrations `0008`, `0010`, `0011`, `0012` & v4 Rule 11 | `APPROVED` |
| **B-03** | **Exact Decimal Financial Precision** | All financial calculations use Python `Decimal` / PostgreSQL `NUMERIC` and string-only frontend formatting; never float/JS `Number()`. | Task 2C.3, 2D.3.7-R1/R2 & v4 Rule 9 | `APPROVED` |
| **B-04** | **AI Assists; Deterministic Rules Decide** | Never send raw structured financial records to an LLM; deterministic versioned rules compute compliance & financial outcomes; human review gates required for obligations & high-risk matches. | Ref Arch v4 §3 Principle 6 & v4 Rule 9 | `APPROVED` |
| **B-05** | **No Unjustified New Infrastructure** | Use PostgreSQL `FOR UPDATE SKIP LOCKED` + durable job tables for Release 1 rather than adding Redis, Kafka, or Temporal prematurely. | Task 0 Section 14 & v4 Decision `D14` | `APPROVED` |

---

## 3. Open v4 Architecture & Schema Decisions (From `SCC_v4_Scenario_Coverage_and_Decision_Register`)

Tracked for stakeholder workshop sign-off before Phase 2B/2C physical DDL expansion:

| v4 ID | Decision Topic | Recommended v4 Stance | Target Phase | Status |
|---|---|---|---|---|
| `D01` | Tenant deployment topology | Shared DB/RLS vs regional DB-per-tenant / hybrid | Phase 2C | `OPEN` |
| `D02` | Supplier identity resolution | Group + legal entity + site; jurisdictional IDs; human merge review | Phase 2B | `OPEN` |
| `D03` | Contract authority & precedence | Executed version + signatory authority + effective dates + disputes | Partially implemented (`0007/0008/0010`); legal policy sign-off `OPEN` | `OPEN` |
| `D04` | Goods/services/hybrid line model | Shared `contract_lines` with typed fulfilment submodels | Phase 2B | `OPEN` |
| `D05` | Amendment change representation | Immutable amendment + typed `amendment_changes` table | Phase 2B | `OPEN` |
| `D06` | Global reference data governance | Country, currency, UOM, commodity, tax, Incoterms, language | Phase 2B | `OPEN` |
| `D07` | FX / tariff / sanctions providers | Licensed external feeds with version & calculation provenance | Phase 2C | `OPEN` |
| `D08` | Beneficial ownership & privacy | Lawful basis, minimisation, regional access & retention | Phase 2C | `OPEN` |
| `D09` | Document / object storage | Region-aware S3/MinIO, KMS encryption, ClamAV, legal holds | Implemented locally (Task 6); prod KMS/region `OPEN` | `OPEN` |
| `D10` | AI & extraction governance | Provider allowlist, redaction, regional processing, review thresholds | Privacy gate implemented (Task 7); prod policy `OPEN` | `OPEN` |
| `D11` | Source event semantics | Cursor, ordering, tombstones, replay & reconciliation contract | Implemented in `0012` for pull; webhooks/tombstones `OPEN` | `OPEN` |
| `D12` | Analytics spend grain | Reconciled PO/GRN/Invoice/Credit/Payment facts (no double-counting) | Phase 2A | `OPEN` |
| `D13` | Retention & auditable disposal | Record-class retention policies & legal holds | Phase 2C | `OPEN` |
| `D14` | Long-running workflow engine | Baseline timer/retry/approval scale before adopting Temporal/etc. | Phase 2B/2C | `OPEN` |
