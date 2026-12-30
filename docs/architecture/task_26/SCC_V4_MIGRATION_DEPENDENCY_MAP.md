# SCC V4 Migration Dependency Map & Phased Implementation Sequence

**Baseline:** `main` @ `ec51250309ea75aebd86213427815b8007615649` | Dev DB `0012_ingestion_orchestration` (`65` public tables) | Alembic Code Head `0013_correlation_persistence`  
**Governance Rule:** No database migration or Task 27+ implementation may begin without explicit Product Owner & Stakeholder gate sign-off.

---

## 1. Dependency Graph (V4 Migration Programme)

```mermaid
flowchart TD
    G0["Gate 0: Formal Sign-Off<br/>R-01/R-03 Closure + PO-02..PO-05 + D02..D06/L-01..L-04"]
    T18C["Task 18C (PO-02): Apply Migration 0013<br/>Close GAP-02 + Wire pipeline.py"]
    T27["Task 27: V4 Platform, Tenancy/Org Hierarchy,<br/>RBAC & Global Reference Data (D01/D06/L-01)"]
    T28["Task 28: V4 3-Tier Supplier Identity & MDM<br/>Groups -> Legal Entities -> Sites (D02)"]
    T29["Task 29: V4 Integration Event Contract,<br/>Webhooks, Tombstones & Identity Links (D11)"]
    T30["Task 30: V4 Document Versioning (L-02),<br/>Contract Parties, Unified Lines & Amendments (D03/D04/D05)"]
    T31["Task 31: V4 Commercial Terms &<br/>Unified Goods/Services/Hybrid Fulfilment (X03)"]
    T32["Task 32: V4 Quality Site Approvals (Q02) &<br/>EAM Maintenance Evidence (S07/M01, L-03)"]
    T33["Task 33: V4 Financial Lifecycle &<br/>Credit Entitlement Recovery Ledger (A01/X15)"]
    T34["Task 34 (Migration 0014): V4 Assurance Evaluation<br/>Persistence & M:N Findings/Cases (GAP-03)"]
    T35["Task 35: V4 Outbound Communication (GAP-07),<br/>Continuous Monitoring (GAP-06/L02) & Workflows (D14)"]
    T36["Task 36: V4 Governed Analytics &<br/>Reconciled Spend Facts (GAP-08/D12)"]
    T37["Task 37 (Phase 2C - PO-05 Lift): Global Automotive<br/>Trade (E03), FX (E04), Risk/Sanctions (E01/R02), Warranty (G02), Residency"]

    G0 --> T18C
    G0 --> T27
    T27 --> T28
    T28 --> T29
    T18C --> T29
    T28 --> T30
    T27 --> T30
    T30 --> T31
    T28 --> T32
    T30 --> T32
    T31 --> T33
    T18C --> T34
    T30 --> T34
    T33 --> T34
    T34 --> T35
    T33 --> T36
    T34 --> T36
    T28 --> T37
    T33 --> T37
```

---

## 2. Phased Implementation Sequence & Data Preservation Rules

| Wave / Task | V4 Domains Covered | Entities Targeted | Mandatory Pre-Gate(s) | Existing Data Preservation & Rollback Strategy |
|---|---|---:|---|---|
| **Pre-Wave: Task 18C** | `mapping`, `evidence` | 2 (`0013` Dev Apply) | `PO-02`, `R-01`/`R-03` review | Pre-migration `pg_dump -Fc` backup + disposable restore verification; additive tables only; `correlation_links` preserved untouched. |
| **Wave 1: Task 27** | `platform`, `organisation`, `configuration` | 25 | `PO-03` / `D01`, `D06`, `D16-REF`, `L-01`, `L-04` | Additive `business_units`, `site_calendars`, global reference tables, scoped `role_bindings`. If `PO-03` defers `tenant_id` rename, keep `organization_id` alias view + additive `corporate_organisations`. |
| **Wave 2: Task 28** | `supplier`, `mapping` | 15 | `D02`, Task 27 | Additive `supplier_groups`, `supplier_legal_entities`, `supplier_sites`, `identity_merge_candidates`; backfill 1:1 default legal entity + site from existing `suppliers` with zero broken FKs. |
| **Wave 3: Task 29** | `integration`, `mapping` | 9 | `D11`, Task 18C, Task 28 | Additive `source_events` + tombstone tracking on top of existing `0012` ingestion queue; zero disruption to `ingestion_jobs` / `ingestion_dead_letters`. |
| **Wave 4: Task 30** | `document`, `contract`, `obligation`, `evidence` | 38 | `PO-04`, `D03`, `D04`, `D05`, `D15-SCH`, `L-02`, `L-04` | Additive `document_versions` backfilled from `documents`; additive `contract_parties`, `contract_lines`, `amendment_changes`, `obligation_versions`; preserve `0007`/`0008` immutability triggers & `SECURITY DEFINER` boundary. |
| **Wave 5: Task 31** | `commercial`, `procurement` | 17 | Task 30 | Additive `delivery_schedules`, `advance_ship_notices`, `commercial` terms; nullable `contract_line_id` on `purchase_order_lines` & `goods_receipt_lines` for zero-regression backfill. |
| **Wave 6: Task 32** | `quality`, `maintenance` | 15 | `L-03`, Task 28, Task 30 | Additive `supplier_site_approvals`, `quality_certificates`, EAM `assets`, `pm_plans`, `work_order_operations`, `task_results`; preserve `service_work_orders` and `non_conformance_reports`. |
| **Wave 7: Task 33** | `finance` | 11 | Task 31 | Additive `credit_entitlements`, `credit_debit_notes`, `payment_allocations`, `recovery_events` (`A01`/`X15`); preserve `supplier_invoices`, `supplier_invoice_lines`, `payment_references`. |
| **Wave 8: Task 34** | `assurance` | 16 | `PO-02` (Task 18C), `L-01`, Task 30, Task 33 | Migration `0014`: durable `evaluation_runs`, `evaluation_targets`, `evaluation_results`, decoupled `findings`, M:N `case_findings`; retire `InMemoryEvaluationRepository` (`GAP-03`). |
| **Wave 9: Task 35** | `communication`, `monitoring`, `configuration` | 17 | `D14`, Task 34 | Migration `0015`: outbound `communication_threads`, `monitoring_rules`, `monitoring_subscriptions`, expiry clocks (`GAP-06`, `GAP-07`, `L02`). |
| **Wave 10: Task 36** | `analytics` | 6 | `D12`, Task 33, Task 34 | Governed `spend_facts`, `metric_snapshots`, `supplier_scorecards`, `data_lineage_edges` (`GAP-08`). |
| **Wave 11: Task 37 (Phase 2C)** | `trade`, `risk`, `quality` (warranty), `finance` (FX), `platform`/`organisation` (residency) | 39 | `PO-05` lift, `D01`, `D07`, `D08`, `D13` | Strictly gated on licensed external data providers (`E01`, `E03`, `E04`, `R02`, `G02`) and regional privacy/retention policies. |

---

## 3. Non-Negotiable Migration Invariants (Every Wave)

1. **Zero Destructive Rewrites:** All V4 migrations must be additive with deterministic backfill and tested downgrade/re-upgrade on ephemeral disposable PostgreSQL databases.
2. **PostgreSQL Security Parity (`B-02`):** Every new table must have composite `(tenant/org_id, id)` foreign keys, RLS `ENABLE` + `FORCE`, `postgres` owner, least-privilege `scc_app` grants classified in `backend/app/core/db_privileges.py`, and append-only triggers on audit/history tables.
3. **Exact Financial Precision (`B-03`):** `NUMERIC` only in PostgreSQL, `Decimal` only in Python, string serialization in TypeScript (`moneyMath.ts`).
4. **No Premature Live Ingestion:** MockEnv V4 and live enterprise connectors remain disconnected until explicit Product Owner authorization.
