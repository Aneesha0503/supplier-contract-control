# WP-30C Wave 7B — Live Application Runtime Verification

**Work Package:** WP-30C — Wave 7B  
**Target Database:** `supplier_contract_control` (PostgreSQL `18.7`, `0009_wp30c_c4_envelope_deepen`, role `scc_app`)  
**Date:** 2026-12-31  
**Runtime Verdict:** **`PASS`**

---

## 1. Live Startup Commands

- **Backend (FastAPI, port `8001`):**
  ```powershell
  $env:DATABASE_URL="postgresql+psycopg://scc_app:scc_app_password@127.0.0.1:5432/supplier_contract_control"
  cd backend; .venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8001
  ```
- **Frontend (Vite, port `5173`):**
  ```powershell
  npm run dev
  ```

## 2. Live Authenticated HTTP Smoke-Test Results (Against Promoted `supplier_contract_control`)

| Endpoint | HTTP Status | Verified Live Response |
|---|---:|---|
| `GET http://localhost:5173/` | `200` | React/Vite SCC SPA served (`1,078` bytes index) |
| `GET /api/v1/health` | `200` | `{"status":"ok","database":"connected","environment":"development"}` |
| `POST /api/v1/auth/login` (`c.alvarez@apex-manufacturing.com`) | `200` | Authenticated via Modified Option A `platform.resolve_*` + JWT issued |
| `GET /api/v1/auth/me` | `200` | `Catherine Alvarez` (`Tenant A`) |
| `GET /api/v1/v4/domains/canonical/summary` | `200` | `schemaVersion: "4.0-canonical-21-domain"`, 21 schemas |
| `GET /api/v1/v4/domains/canonical/workflows/overview` | `200` | `schemaArchitecture: "21-domain-canonical-v4"`, live 11-workflow counts |
| `GET /api/v1/v4/domains/canonical/suppliers` | `200` | `3` Tenant-A suppliers from `supplier.suppliers` under forced RLS |
| `GET /api/v1/v4/domains/canonical/contracts` | `200` | `3` Tenant-A contracts from `contract.contracts` under forced RLS |
| `GET /api/v1/v4/domains/canonical/obligations` | `200` | `2` Tenant-A obligations from `obligation.obligations` under forced RLS |
| `GET /api/v1/v4/domains/canonical/evidence` | `200` | `1` Tenant-A evidence item from `evidence.evidence_items` under forced RLS |
| `GET /api/v1/v4/domains/canonical/assurance/cases` | `200` | `1` Tenant-A assurance case from `assurance.assurance_cases` under forced RLS |
| `GET /api/v1/v4/domains/canonical/platform/tenants` | **`403`** | `TENANT_ROOT_ACCESS_RESTRICTED` (Modified Option A enforced live) |
