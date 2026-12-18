# Supplier Contract Control — FastAPI Backend (Milestone 1 Foundation)

Hardened multi-tenant FastAPI + PostgreSQL foundation implementing:
- Strict multi-tenant isolation: `organization_id` on all tenant tables, **composite unique keys & composite foreign keys** `(organization_id, <parent_id>)`, **PostgreSQL Row-Level Security (RLS)** (`ENABLE` + `FORCE ROW LEVEL SECURITY`), FastAPI JWT `org_id` scoping, and explicitly authorized & dual-audited Platform Admin cross-tenant access (`X-Target-Organization-Id` + `X-Cross-Tenant-Reason`)
- Backend `bcrypt` + HS256 JWT authentication with `jti` revocation (`POST /api/v1/auth/logout`), login brute-force rate limiting (`429 LOGIN_RATE_LIMITED`), production secret validation, and 6-role RBAC matching `src/domain/permissions.ts`
- Database & backend Segregation of Duties (`decided_by_id <> submitted_by_id`, `403 SOD_VIOLATION`)
- Centralized Case State Machine (`app/modules/cases/fsm.py`) separating `POTENTIAL_EXCEPTION`, `EVIDENCE_INSUFFICIENT`, and `CONFIRMED_NON_COMPLIANCE`, requiring newly linked & human-verified evidence to exit `EVIDENCE_INSUFFICIENT`, enforcing all 4 Verified Closure Gates, and returning `HTTP 409` on invalid transitions
- Database-enforced append-only `audit_logs` (`BEFORE UPDATE OR DELETE` PostgreSQL trigger `trg_audit_logs_immutable`)
- `NUMERIC(18, 4)` / Python `Decimal` (`ROUND_HALF_UP`) financial integrity with positive recovery claims and signed adjustments/credits
- Organization-scoped `Idempotency-Key` safe replay & `409` conflict detection
- Lean PostgreSQL infrastructure (**no `pgvector`** in Milestone 1; deferred to Milestone 4)

## Browser Token Storage Trade-Offs
- **PoC Mode (`localStorage`):** Used in Milestone 1 so the cross-origin Vite SPA (`localhost:5173`) can authenticate cleanly against FastAPI (`localhost:8000`) during local development. Trade-off: `localStorage` is accessible to JavaScript in the event of an XSS flaw.
- **Production Hardening Target:** Serve SPA and API under one TLS origin and store tokens in `HttpOnly; Secure; SameSite=Strict` cookies with CSRF double-submit verification.

## Run with Docker Compose (PostgreSQL 16)

```bash
docker compose up --build
```

## Run Locally with PostgreSQL

```bash
cd backend
cp .env.example .env
alembic upgrade head
python -m app.seed
uvicorn app.main:app --reload --port 8000
```

## Run Automated PostgreSQL Test Suite

```bash
cd backend
.venv\Scripts\pytest -v
```
