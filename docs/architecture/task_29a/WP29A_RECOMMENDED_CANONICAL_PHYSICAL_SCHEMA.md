# WP-29A — Recommended Canonical Physical Schema Compatibility Strategy

**Document ID:** `WP29A-REC-ARCH`
**Recommended Strategy:** **Option 3 — Bespoke Shared-Domain Column Alignment in SCC + `security_invoker = true` Domain-Qualified Canonical Views (`platform.*`, `contract.*`, etc.), Preserving `public.correlation_links` & `public.audit_logs` Permanently**

---

## 1. Evaluation of the Three Physical Organisation Alternatives

| Criterion | Option 1: Immediately Move All SCC Tables into 13+ Domain Schemas | Option 2: Keep `public.v4_*` Only With Zero Schema Views | **Option 3 (RECOMMENDED): Align Shared-Domain Physical Columns + Expose `security_invoker = true` Domain-Qualified Canonical Views** |
|---|---|---|---|
| **Compatibility with `MockEnv_SCC` (`13` schemas)** | Exact namespace match | Namespace mismatch persists | **Immediate read/query namespace compatibility (`platform.tenants`, `contract.contracts`, `finance.invoices`, etc.)** |
| **Impact on Existing SCC ORM / APIs / Tests (`23` routers, `40+` tests)** | **BREAKING** — requires rewriting all `247` ORM `__table_args__`, `598` FKs, `240` RLS policies, and `db_privileges.py` at once | Zero breakage | **Zero breaking impact on existing SCC code**, while enabling incremental V4 migration |
| **Bespoke Column & Composite FK Parity (`933` mismatches)** | Still requires replacing all `88` generic envelopes | Does NOT fix `687` missing bespoke columns unless done separately | **Explicitly fixes all `88` generic envelopes (`687` missing columns) + `7` semantic mismatches in controlled domain waves** |
| **Protection of `public.correlation_links` & `public.audit_logs`** | High risk during mass schema move | Safe | **100% protected permanently in `public`** |
| **RLS Security Integrity** | Must recreate `240` RLS policies | Intact | **Intact — PostgreSQL 15+ `CREATE VIEW ... WITH (security_invoker = true)` enforces underlying table RLS & `scc_app` grants** |

---

## 2. Exact Target Compatibility Blueprint

1. **Single Authoritative Logical Model:** Both `MockEnv_SCC` and `SCC` conform strictly to `SCC_Canonical_Data_Schema_v4 (1).md` for all `149` entities across the `13` shared domains.
2. **Replace SCC's `88` Generic Envelopes With Exact Bespoke V4 Columns & Composite FKs:**
   - Wave A (`WP-29C`): `commercial` (`10`), `contract` (`11`), `procurement` (`5`), `quality` (`8`) + reconcile `7` semantic mismatches.
   - Wave B (`WP-29D`): `supplier` (`11`), `organisation` (`6`), `document` (`4`), `maintenance` (`5`), `finance` (`7`), `trade` (`7`), `risk` (`7`), `communication` (`4`), `platform` (`3`).
   - Add `pgcrypto` and `btree_gist` extensions to SCC's single baseline `0001_v4_baseline.py` to match MockEnv's half-open `[valid_from, valid_to)` temporal exclusion constraints.
3. **Dual-GUC Tenant Bridge (`PO-03`):**
   - Set both `app.current_org_id` and `app.current_tenant_id` in SCC's transaction context; map `v4_tenants.id == organizations.id` 1:1.
4. **Domain-Qualified Canonical Views (`PO-08`):**
   - Create the `13` PostgreSQL schemas (`platform`, `organisation`, `supplier`, `document`, `contract`, `commercial`, `procurement`, `quality`, `maintenance`, `finance`, `trade`, `risk`, `communication`) in SCC containing `WITH (security_invoker = true)` canonical views projecting exact MockEnv/V4 column names (including `organization_id AS tenant_id`) over SCC's aligned physical tables.
   - Keeps `public.correlation_links` and `public.audit_logs` permanently untouched.
5. **Cross-Repo CI Drift Gate:**
   - Run an automated read-only parity script in CI comparing `MockEnv_SCC/backend/migrations_v4/sql/*.sql` against `SCC/backend/alembic/baseline/v4_baseline_schema.sql` so the two repositories can never silently diverge again.
