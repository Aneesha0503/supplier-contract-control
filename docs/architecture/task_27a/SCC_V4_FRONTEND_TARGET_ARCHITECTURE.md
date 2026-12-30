# SCC Task 27A — V4 Frontend Target Architecture

**Document ID:** `SCC-27A-FE`
**Baseline Commit:** `c0e1108756bdd4a884f32ac02b56e7891fb59d21`
**Companion CSVs:** [SCC_V4_FRONTEND_CONFORMANCE_MATRIX.csv](SCC_V4_FRONTEND_CONFORMANCE_MATRIX.csv) (`24` routes), [SCC_V4_UI_ROUTE_API_CROSSWALK.csv](SCC_V4_UI_ROUTE_API_CROSSWALK.csv) (`24` routes)

---

## 1. Verified Current Frontend Inventory

The React/TypeScript/Vite frontend (`src/`) currently defines **`24` routes**, **`24` service files** (`19` legacy + `5` V4), and **`12` Vitest suites (`59 / 59` passing)**:
- **Standalone Source Simulators (`4` routes):** ApexERP, ApexDMS, ApexQMS, ApexMail — preserved as Source Systems Lab demo assets.
- **V4-Native Route (`1` route):** `/v4-command-center` (`V4CommandCenterPage.tsx`) wired to the `5` V4 TypeScript API clients (`v4PlatformOrgApi.ts`, `v4SuppliersContractsApi.ts`, `v4FinanceAssuranceApi.ts`, `v4CommMonitoringApi.ts`, `v4GlobalAutoApi.ts`).
- **Legacy SCC Application Routes (`18` routes + `*` fallback):** Dashboard, Contracts, Contract Detail, Contract Knowledge, Suppliers, Goods Assurance, Services Assurance, Assurance Evaluation, Cases/Disputes, Documents, Extraction Review, Integrations Hub, Correlation, Communications, Event Monitoring, Conversational AI, Analytics, Settings.

---

## 2. Critical Frontend Gaps Blocking a Unified V4 Product

| Gap ID | Affected File / Route | Verified Defect | Target Remediation |
|---|---|---|---|
| `FE-GAP-01` | `V4CommandCenterPage.tsx` vs `17` legacy pages | V4 capabilities are isolated inside a single `/v4-command-center` page while primary navigation still routes users to legacy API screens. | Unify primary navigation around the **7 Core SCC Capabilities** backed by `/api/v1/v4/*` (`WP-28C`). |
| `FE-GAP-02` | `src/services/goodsAssuranceApi.ts` | Retains a silent mock-data fallback when backend calls fail, violating zero-mock production standards. | Remove mock fallback; surface explicit error/empty states and cut over to `v4_evaluation_runs`/`v4_findings` (`WP-27C`/`WP-28C`). |
| `FE-GAP-03` | `src/pages/ConversationalAiPage.tsx` (`aiMockEngine.ts`) | Uses client-side `aiMockEngine.ts` canned responses instead of real backend RAG / V4 evidence citations. | Replace `aiMockEngine.ts` with backend-verified evidence query endpoint or clearly gate/retire (`WP-28C`). |
| `FE-GAP-04` | `src/pages/EventMonitoringPage.tsx` | Renders static operational metrics rather than live `v4_alert_events` and `0012` ingestion queue health. | Wire directly to `/api/v1/v4/monitoring/alerts` and `/api/v1/ingestion/jobs` (`WP-28C`). |
| `FE-GAP-05` | Missing V4 Domain Workbenches | No UI exists for `commercial` terms/rebates, `evidence` bundles/assessments, `quality` certificates/PPAP, or full 23-stage Obligation Lifecycle tracking. | Deliver dedicated V4 workbenches in `WP-28C` and `WP-28D` as their backend domains land. |
| `FE-GAP-06` | Permission-Aware UI Controls | `/v4-command-center` renders mutation controls regardless of user RBAC permissions or SoD eligibility. | Hydrate current-user permission claims from `/api/v1/auth/me` and enforce action gating + maker-checker badges (`WP-27B`/`WP-28C`). |

---

## 3. Target Unified V4 Navigation & Information Architecture

Instead of separating "Legacy SCC" from "V4 Command Center", the target frontend organizes every screen around the **7 Core Product Capabilities**:

1. **Data Ingestion & Integrations** — Connectors, `0012` durable sync jobs, DLQ replay, webhooks, source-to-canonical health (retaining Source Systems Lab as an isolated demo drawer).
2. **Document Intelligence & Obligation Extraction** — Upload/MinIO/ClamAV status, OCR/extraction runs, Task 8B Human Review & Promotion workbench.
3. **Contract Knowledge & Commercial Terms** — Temporal contract authority timeline, versions/amendments, unified `v4_contract_lines`, price schedules, rebates, escalations, tooling amortization.
4. **Compliance & Assurance Engine** — C01–R02 deterministic evaluation runs (`v4_evaluation_runs`), explainable findings (`v4_findings`), evidence chain explorer (reading `correlation_links` + V4 evidence bundles), and case management (`v4_assurance_cases`).
5. **Continuous Monitoring & Alerts** — Live `v4_monitoring_rules`, `v4_alert_events`, SLA breach trackers, and sanctions/risk screening alerts.
6. **Supplier Communication** — Thread-linked `v4_comm_threads`/`v4_comm_messages` bound to assurance cases and obligation disputes.
7. **Reports & Executive Analytics** — Live `v4_kpi_snapshots`, financial leakage attribution, supplier scorecards, and audit export.

---

## 4. Strangler-Fig Frontend Migration Rules

- Every migrated page MUST have Vitest coverage verifying: (a) live API contract binding, (b) zero fallback to hardcoded mock arrays, (c) empty/error/loading state handling, and (d) RBAC/SoD button gating.
- `/v4-command-center` evolves into the **Executive V4 Overview** rather than an isolated dumping ground for all 50 V4 tables.
- Legacy service files (`19` files) are deleted only after zero React components import them and full Vitest + `vite build` pass cleanly.
