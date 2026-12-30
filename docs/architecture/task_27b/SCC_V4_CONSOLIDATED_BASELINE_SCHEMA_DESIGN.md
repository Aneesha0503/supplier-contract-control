# SCC Task 27B — Consolidated V4 Baseline Schema Design

**Document ID:** `SCC-27B-BASE`
**Baseline Commit:** `f63fab93c7af879b149109c5a6cf942f026e2919`
**Target Baseline Revision (Proposed — NOT Created Yet):** `0001_v4_baseline` (`backend/alembic/versions/0001_v4_baseline.py`)

---

## 1. Design Goal: One Deterministic, Complete, Reproducible V4 Baseline

For **Path A (Fresh V4 Installation)**, a new SCC PostgreSQL database will execute **one single baseline migration** (`0001_v4_baseline.py`, `down_revision = None`) instead of replaying `18` historical scripts (`0001`–`0018`).

Crucially, `0001_v4_baseline.py` is **NOT** a mechanical concatenation of `0001`–`0018` and **NOT** a `Base.metadata.create_all()` shortcut. It is an explicit, deterministic Alembic migration reconciled against:
- All `117` SQLAlchemy ORM tables (`Base.metadata`)
- All `117` privilege classifications (`backend/app/core/db_privileges.py`)
- All `110` forced RLS policies
- All `17` public PL/pgSQL functions and `16` triggers
- All canonical reference seed records (`v4_ref_*`)
- Permanent preservation of **`public.correlation_links`** and **`public.audit_logs`**

---

## 2. Exact Contents of `0001_v4_baseline.py` (Layered Execution Order)

| Step | Layer | Exact Scope | Determinism & Safety Guarantee |
|---:|---|---|---|
| **1** | **Extensions & Schema Guard** | Ensure `plpgsql` extension; verify `current_user` is DBA migration role (`postgres`), NOT `scc_app`; revoke `CREATE` on `public` from `PUBLIC` and `scc_app`. | Prevents accidental runtime-role DDL execution (`MIG-R06`). |
| **2** | **Core Reference & Platform Tables** | Create `organizations`, `login_attempts`, `v4_ref_countries`, `v4_ref_currencies`, `v4_ref_incoterms`, `v4_ref_languages`, `v4_ref_units_of_measure`, `v4_tenants`, `v4_users`, `v4_roles`, `v4_permissions` (`8` non-RLS + platform roots). | Dependency-ordered parents first. |
| **3** | **Canonical Legacy-Retained + V4 Domain Tables (`117` total)** | Create all `67` active foundation/legacy tables (explicitly including **`public.correlation_links`** and **`public.audit_logs`** verbatim with all constraints/indexes) + all `50` `v4_*` tables (`0014`–`0018`), with final reconciled columns (eliminating intermediate `ALTER TABLE` churn from `0003`/`0004`/`0006`/`0008`). | 100% column, type, nullability, PK, composite tenant FK, unique, check, and index parity with `0018`. |
| **4** | **PostgreSQL Functions (`17`) & Triggers (`16`)** | Install all `17` verified PL/pgSQL functions (`prevent_audit_log_mutation`, `prevent_ck_append_only_mutation`, `prevent_contract_version_mutation`, `prevent_corr_append_only_mutation`, `prevent_doc_correction_mutation`, `prevent_doc_fact_original_mutation`, `prevent_doc_review_decision_mutation`, `prevent_ing_append_only_mutation`, `prevent_ingestion_event_mutation`, `prevent_v4_version_mutation`, `_scc_assert_lifecycle_tenant_context`, `_scc_validate_executed_document`, `scc_activate_scheduled_contract_version`, `scc_attach_contract_version_document`, `scc_supersede_contract_version`, `scc_terminate_contract_version`, `validate_contract_version_insert`) and attach all `16` triggers across `15` tables. | Preserves every immutability, SoD, and contract lifecycle database invariant. |
| **5** | **Row-Level Security (`110` tables)** | Apply `ALTER TABLE ... ENABLE ROW LEVEL SECURITY`, `FORCE ROW LEVEL SECURITY`, and fail-closed tenant isolation policies (`organization_id = current_setting('app.current_tenant_id', true)::uuid`) on all `110` tenant-scoped tables. | `0` unforced RLS tables; fail-closed when tenant context unset. |
| **6** | **Centralized Least-Privilege Grants (`scc_app`)** | Invoke `sync_scc_app_privileges()` from `backend/app/core/db_privileges.py` across all `117` tables and sequences; enforce `postgres` ownership on all tables, functions, and `alembic_version`. | Single source of truth; eliminates `0011` historical remediation debt. |
| **7** | **Idempotent Reference Data Seeding** | Seed canonical ISO reference data (`v4_ref_countries`, `v4_ref_currencies`, `v4_ref_incoterms`, `v4_ref_languages`, `v4_ref_units_of_measure`) using `INSERT ... ON CONFLICT DO NOTHING`. | Safe, repeatable fresh installation without separate ad-hoc SQL scripts. |
| **8** | **Baseline Metadata Verification** | Alembic records `0001_v4_baseline` in `public.alembic_version`. Post-install hook runs catalog fingerprint check. | Guarantees verifiable V4 baseline readiness. |

---

## 3. Downgrade Policy for `0001_v4_baseline.py`

- **`downgrade()`** drops the baseline objects in reverse dependency order **only** when explicitly invoked in disposable/non-production environments (guarded by an environment safety check preventing accidental downgrade on production databases).
- For persistent environments upgraded via Path B, recovery relies on **verified `pg_dump -Fc` backups** rather than destructive schema teardowns.

---

## 4. Handling Future Unapproved V4 Domains (`0019+` Scope)

Per Task 27A, `98` V4 entities (`commercial`, `procurement` extensions, `quality` extensions, `evidence` bundles, webhooks/tombstones) are not yet approved or implemented. They are **intentionally excluded** from `0001_v4_baseline` today so that `0001_v4_baseline` matches the exact verified `0018` schema with `100%` ORM parity. Once approved (`PO-03`/`PO-04`/`D11`/`D12`), they will be added cleanly as small incremental migrations (`0002_v4_commercial`, `0003_v4_procurement_quality_evidence`, etc.) under **Option C**.
