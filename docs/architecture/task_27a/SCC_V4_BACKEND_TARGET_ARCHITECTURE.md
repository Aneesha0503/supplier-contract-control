# SCC Task 27A — V4 Backend Target Architecture

**Document ID:** `SCC-27A-BE`
**Baseline Commit:** `c0e1108756bdd4a884f32ac02b56e7891fb59d21`
**Companion CSVs:** [SCC_V4_BACKEND_CONFORMANCE_MATRIX.csv](SCC_V4_BACKEND_CONFORMANCE_MATRIX.csv) (`22` routers), [SCC_V4_API_CONTRACT_CROSSWALK.csv](SCC_V4_API_CONTRACT_CROSSWALK.csv) (`207` endpoints)

---

## 1. Verified Current Backend Inventory

The FastAPI application (`backend/app/main.py`) currently mounts **`22` routers exposing `207` HTTP endpoints**:
- **Legacy Routers (`17` routers / `171` endpoints):** Auth, Organizations, Suppliers, Contracts, Contract Knowledge, Documents, Extraction Review, Ingestion Orchestration, Integrations, Correlation (`0013` PG), Goods Assurance, Services Assurance, Supplier Assurance Evaluation (`InMemoryEvaluationRepository`), Cases/Disputes, Communications, Monitoring, Analytics/Health.
- **V4 Routers (`5` routers / `36` endpoints under `/api/v1/v4/*`):**
  1. `v4_platform_org.py` (Platform, Tenants, Legal Entities, Plants, Ref Data)
  2. `v4_suppliers_contracts.py` (V4 Suppliers, Sites, Contacts, Contract Lines, Price Schedules, Identity Merges)
  3. `v4_finance_assurance.py` (V4 Invoices, Payments, Evaluation Runs, Findings, Assurance Cases, Obligations)
  4. `v4_comm_monitoring.py` (V4 Communications, Alerts, Monitoring Rules, Rule Packs, KPI Snapshots)
  5. `v4_global_auto.py` (V4 EAM Assets, Work Orders, Warranty Claims, Customs Declarations, Sanctions Screenings)

---

## 2. Critical Backend Architecture & Security Findings

### Finding 1 (CRITICAL — Immediate `WP-27B`): Missing Granular RBAC on All 36 V4 Endpoints
- **Evidence:** Every endpoint in the `5` `/api/v1/v4/*` routers depends on `get_current_user` only; none invoke `require_permission(...)` or role-scoped checks.
- **Risk:** Any authenticated user within a tenant (including read-only viewers) can mutate V4 suppliers, contract lines, identity merges, sanctions screenings, and assurance cases.
- **Remediation (`WP-27B` — Zero Migrations):** Bind every V4 endpoint to explicit canonical permissions (`v4.platform.*`, `v4.supplier.*`, `v4.contract.*`, `v4.assurance.*`, `v4.risk.*`, `v4.eam.*`) seeded in the existing RBAC registry.

### Finding 2 (CRITICAL — Immediate `WP-27B`): Missing SoD Enforcement on High-Risk V4 Mutations
- **Evidence:** Approval endpoints for `v4_identity_merge_candidates`, `v4_sanctions_screenings` overrides, and `v4_assurance_cases` resolution do not verify `actor_id != created_by` / maker-checker separation.
- **Remediation (`WP-27B`):** Reuse the existing Separation-of-Duties guard pattern from Task 8B (`document_review_decisions`) and Task 13B (`contract_amendments`).

### Finding 3 (HIGH — Immediate `WP-27B`): Missing Immutable `audit_logs` Emission on V4 Writes
- **Evidence:** Mutations across the `5` V4 routers commit directly to `v4_*` tables without appending structured before/after event records to `public.audit_logs`.
- **Remediation (`WP-27B`):** Inject the existing transactional audit logger into every V4 `POST`/`PUT`/`PATCH`/`DELETE` handler inside the same SQLAlchemy transaction.

### Finding 4 (HIGH — Immediate `WP-27C`): Residual `InMemoryEvaluationRepository` in Production DI
- **Evidence:** `backend/app/api/v1/supplier_assurance_eval.py` still wires `InMemoryEvaluationRepository` in production dependency injection, causing evaluation runs and findings to vanish on process restart — even though Migration `0017` already created `v4_evaluation_runs`, `v4_findings`, and `v4_assurance_cases`.
- **Remediation (`WP-27C` — Zero Migrations):** Implement `PostgresV4AssuranceEvaluationRepository` backed by `0017` tables, replace the in-memory DI binding, and connect C01 temporal contract authority + deterministic Decimal calculations directly to `v4_evaluation_runs` / `v4_findings`.

### Finding 5 (MEDIUM — `WP-28C`): Dual API Surface & Contract Drift
- **Evidence:** Legacy endpoints (`/api/v1/contracts`, `/api/v1/suppliers`, `/api/v1/assurance/*`) and V4 endpoints (`/api/v1/v4/*`) return incompatible schemas, pagination shapes, and error envelopes.
- **Remediation:** Standardize all V4 endpoints on a single envelope (`items`, `total`, `limit`, `offset`, `request_id`, `schema_version: "4.0"`), add read-through V4 adapters for legacy consumers, and mark legacy endpoints `Deprecation: true` only after UI cutover.

---

## 3. Target V4 Backend Layered Architecture

```mermaid
flowchart TD
    UI["Unified V4 Frontend / External Clients"] --> API["FastAPI V4 Router Layer (/api/v1/v4/*)<br/>RBAC + SoD + Tenant Context + OpenAPI v4"]
    API --> SVC["Domain Service Layer<br/>Contract Authority | Commercial | Assurance | Evidence | Integration"]
    SVC --> AUD["Transactional Audit Emitter (audit_logs)"]
    SVC --> REPO["PostgreSQL SQLAlchemy 2.0 Repositories<br/>Same-Session Unit of Work + RLS (scc_app)"]
    REPO --> DB[("PostgreSQL 16 (supplier_contract_control)<br/>v4_* Canonical Tables + Preserved correlation_links")]
    WRK["Durable Ingestion Workers (0012)<br/>R-01 Lease Fencing + R-03 Atomic DLQ"] --> SVC
```

### Mandatory Backend Standards for All Future Work Packages
1. **Zero In-Memory Production Repositories:** Every repository wired into FastAPI DI must be PostgreSQL-backed (with `InMemory*` restricted strictly to unit test doubles).
2. **Same-Session Atomicity:** Multi-table workflows (correlation + completion, evaluation + finding + case escalation + audit log) MUST execute within a single SQLAlchemy transaction (`auto_commit=False` on sub-repositories, proven in Task 23B-R).
3. **Deterministic Financial Math:** All price, variance, rebate, and penalty calculations MUST use `decimal.Decimal` with explicit rounding rules (`ROUND_HALF_UP`).
4. **Tenant Context Fail-Closed:** Every request and worker job MUST set `SET LOCAL app.current_tenant_id = :org_id` under `scc_app` before any query.
