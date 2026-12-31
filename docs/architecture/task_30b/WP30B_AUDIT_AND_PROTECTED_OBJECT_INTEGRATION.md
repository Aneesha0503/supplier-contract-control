# WP-30B — Audit & Protected Object Integration Specification (`ODD-04` + Invariants)

**Document ID:** `WP30B-PROTECTED`
**Scope:** Design-level proof of preservation for `public.correlation_links`, `public.audit_logs` vs. `platform.audit_events`, and `public.alembic_version`.

---

## 1. `public.correlation_links` — Permanently Protected Invariant

- **Physical Guarantee:** Remains in `public.correlation_links` with **zero** `DROP`, `RENAME`, `TRUNCATE`, `ALTER COLUMN`, or `DROP CONSTRAINT` statements ever executed against it.
- **Referential Integrity Proof:** Its existing FK `organization_id -> public.organizations(id)` remains 100% valid because `public.organizations(id)` stays synchronized 1:1 with `platform.tenants(id)` (`ODD-06`).
- **RLS Alignment Without Structural Alteration:** Only its RLS policy expression is updated to `organization_id = public.app_current_tenant_id()` so it participates seamlessly in the single `app.current_tenant_id` GUC cutover (`ODD-01`) with zero table/column alteration.
- **Integration With V4 Evidence & Mapping Domains:** `evidence.evidence_assessments`, `evidence.evidence_versions`, and `mapping.correlation_evidence_refs` reference `public.correlation_links(id)` read-only/additively. All `22` files (`156` references) continue operating identically.

---

## 2. `public.audit_logs` vs. `platform.audit_events` (`ODD-04` Option A)

Both tables coexist with **zero overlap and crystal-clear separation of responsibilities**:

| Responsibility | Table | Physical Owner & Schema | Columns & Protections |
|---|---|---|---|
| **Canonical Platform & Source-System Event Feed** | `platform.audit_events` | Adopted verbatim from `MockEnv_SCC` (`001_platform_org_commercial.sql`) | `9` columns (`id`, `tenant_id`, `actor`, `action`, `resource_type`, `resource_id`, `correlation_id`, `details`, `occurred_at`), forced RLS, `trg_audit_events_append_only` |
| **SCC Enterprise Compliance Audit Ledger** | `public.audit_logs` | Preserved in `public` (SCC-owned protected object) | `16` columns (`before_state`, `after_state`, `actor_id`, `actor_name`, `actor_role`, `module`, `plant`, `outcome`, `request_id`, etc.), `prevent_audit_log_mutation` trigger, `SELECT, INSERT` only for `scc_app`, powers `WP-27B` SoD checks across `35` files (`176` refs) |

---

## 3. `public.alembic_version` — Controlled Single-Baseline Governance

- Owned strictly by DBA role (`postgres`); `REVOKE ALL ON public.alembic_version FROM PUBLIC, scc_app`.
- Under `PO-07`, SCC maintains a single consolidated baseline (`0001_v4_baseline.py`) during pre-production development, updated only via verified `pg_dump -Fc` backup + disposable PG catalog parity verification (`reset_dev_db.py`). Historical migrations `0001`–`0018` remain preserved in Git history (`22cac78`) and are never casually destroyed.
