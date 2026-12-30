# Task 25B — MockEnv V4 Remediation Implementation-Readiness and Ownership Assessment

**Assessment:** READ-ONLY ASSESSMENT COMPLETE — IMPLEMENTATION NOT AUTHORISED  
**Date:** 2026-12-30  
**Parent:** Task 25A — MockEnv V4 API Security and Cursor Remediation Design  
**Repositories reviewed:** `Aneesha0503/MockEnv_SCC` (source) and `Aneesha0503/supplier-contract-control` (SCC reporting destination)  
**Source branch reviewed:** `main`

## 1. Executive outcome

Task 25B inspected the current MockEnv repository instructions, source API implementation, authentication dependency, read-only database-role setup, current audit exit test, Compose configuration and the archived handoff guidance.

**Decision: READY FOR OWNER REVIEW AND IMPLEMENTATION SCHEDULING; NOT AUTHORISED TO IMPLEMENT.**

The Task 25A design can be decomposed into focused source-side work packages. The primary implementation locations are identifiable:

- `backend/app/security.py` — bearer token role authentication;
- `backend/app/api/v4_source.py` — tenant selection, RLS context, list pagination, change feed and document download;
- `backend/app/v4/db_setup.py` and `backend/migrations_v4/sql/007_runtime_role_and_sim_state.sql` — restricted runtime DB role and grants;
- `backend/tests/test_v4_audit_exit.py` plus new focused API/security tests — current integration evidence and missing regression coverage;
- `backend/app/settings.py`, `.env.example`, `compose.yaml` — configuration and credential lifecycle wiring.

The current source implementation confirms the key Task 25 blockers at code level. The source API authentication dependency distinguishes only global `source` and `admin` roles. The source API then takes tenant identity from `X-Tenant-Id` or resolves the most recently created tenant through an owner-engine helper. It sets `app.current_tenant_id` from that result. The current test exercises a single generated tenant and a fake/nonexistent tenant at direct SQL level; it does not prove isolation between two real tenants through the API.

The current change feed still filters by timestamp only and returns the last event timestamp as its next cursor. Document download still uses a string-prefix containment test and returns a computed digest header without comparing the computed value to the stored expected digest. These are implementation findings from the inspected source, not runtime exploit demonstrations.

## 2. Repository and ownership assessment

### 2.1 Repository governance evidence

The source repository root `AGENTS.md` establishes that:
- MockEnv is responsible for synthetic source-side enterprise data, source APIs, business events and source evidence.
- SCC compliance verification, obligation extraction, discrepancy investigation, findings, exposure and recovery decisions are outside MockEnv scope.
- Material architecture/scope changes require approval.
- Source API interfaces should be read-only for SCC.
- secrets must not be hardcoded.
- tests and actual validation results must be reported.
- external operations, repository pushes and deployments require appropriate authorization.

The root `AGENTS.md` directs readers to `scc-handoff/AGENTS.md` and `scc-handoff/ROADMAP.md`, but those exact paths were not retrievable from the reviewed `main` branch. Similar handoff documents are present under `archive/legacy_guidance/scc-handoff-docs/`. That archived material is useful historical context but must not silently be promoted to the active implementation authority. It contains stage-specific implementation autonomy language that is not consistent with the current root instruction's requirement for appropriate authorization of external operations. The repository owner/team should confirm the active implementation baseline and resolve this documentation-path discrepancy before implementation.

### 2.2 Ownership finding

No `CODEOWNERS` file was found at the repository root or `.github/CODEOWNERS` path. The inspected root instructions do not name a specific maintainer for the V4 API, authentication, migrations or tests. The available repository material therefore does **not** establish which teammate is the authorised technical owner or approver for these source-side changes.

Do not infer that SCC's Product Owner approval, the user's GitHub access, or the existence of the public GitHub mirror automatically authorises modification of the teammate's MockEnv source. Before implementation, obtain confirmation from the MockEnv repository owner/team covering:
- who owns API/security changes;
- who approves tenant identity and admin-scope policy;
- who owns schema/migration review;
- who can approve test-environment and database use;
- whether changes should be made in the original Azure DevOps repository, this GitHub mirror, or a separately controlled branch/PR workflow.

No source repository write, branch creation, pull request, issue or code change was made by Task 25B.

### 2.3 Source repository guidance and design baseline

The root `AGENTS.md` and `README.md` are the current top-level guidance inspected. The README describes the V4 source API as authenticated using `SOURCE_API_KEY`, backed by the read-only `scc_app` role, and identifies the source API and audit exit test paths. It also describes `MOCK_AUTH_ENABLED=false` as a local UI-browsing mode; this must not be enabled in any shared/staging environment.

The archived `README_FIRST.md` and `ROADMAP.md` describe an older staged handoff and historical acceptance workflow. They are not evidence that those older stage gates were run against the current V4 implementation. They should be consulted only to understand history unless the owner confirms they remain authoritative.

## 3. Verified current implementation map

The following paths and responsibilities were verified by fetching their contents from source `main`.

| Area | Current file | Observed responsibility | Task 25A work |
|---|---|---|---|
| Authentication | `backend/app/security.py` | Compares configured global source/admin bearer tokens; returns role `source` or `admin` | Tenant-bound credential identity, scope, expiry/revocation/rotation; keep admin scope separate |
| Source API | `backend/app/api/v4_source.py` | Source routes, tenant context, list pagination, change feed, document download | Most P25 remediation; split into small testable helpers/modules if warranted |
| DB URL / role engine | `backend/app/v4/db_setup.py` | Derives or accepts `scc_app` URL and creates read-only SQLAlchemy engine | Verify role connection and pool-safe tenant context; avoid owner fallback |
| Role grants | `backend/migrations_v4/sql/007_runtime_role_and_sim_state.sql` | Creates/updates `scc_app` as NOSUPERUSER/NOBYPASSRLS and grants SELECT | Review grants/default privileges and ensure no unnecessary privilege drift |
| Audit exit tests | `backend/tests/test_v4_audit_exit.py` | Disposable-DB data, role/RLS, auth and document-hash checks | Add two-real-tenant API, role-at-API, cursor, path traversal and response-schema tests |
| Environment wiring | `.env.example`, `compose.yaml`, settings module | Global source/admin tokens and app DB password passed to backend | Credential registry/config, secure lifecycle, test-only configuration |
| API contract docs | `README.md` and OpenAPI generated by FastAPI | Lists source endpoints and high-level contract | Update only after typed response models and pagination semantics are implemented |

### 3.1 Authentication and tenant resolution

In `backend/app/security.py`, `_identify_role()` checks the bearer token against one configured `ADMIN_API_KEY` or one configured `SOURCE_API_KEY`. `require_source_or_admin_read()` permits either global role on source read routes. The dependency does not return a tenant identity or a tenant-specific credential scope.

In `backend/app/api/v4_source.py`:
- `_paged_query()` selects tenant from the request's `X-Tenant-Id` header or calls `_resolve_active_tenant_id()`.
- Detail, download and changes routes repeat that caller-header-or-active-tenant selection.
- `_resolve_active_tenant_id()` imports the admin API's owner engine and selects the most recently created tenant from `platform.tenants`.
- `_set_tenant()` calls `set_config('app.current_tenant_id', :tid, true)` on the source read connection.

This establishes a concrete implementation target: tenant resolution must be moved behind authenticated credential identity, and owner-engine tenant discovery must not be used as a fallback for an external source request. The source request should fail closed when no authorised tenant is resolved.

### 3.2 Pagination and change feed

The shared `_paged_query()` returns `pagination.total`, `limit`, `offset` and `data`. Source list endpoints accept offset and use SQL `LIMIT/OFFSET`. Some orderings have a secondary business field, but not all are unique total orderings. Examples in the inspected code include goods receipts by `received_at` only, work orders by `scheduled_date` only, inspections by `inspected_at` only, screening matches by `match_score` only and messages by `sent_received_at` only.

`list_changes()` filters by `occurred_at > cursor`, orders by `occurred_at ASC, id ASC`, and returns the last row's `occurred_at` as `cursor`. It does not return the last event ID as part of the continuation token. The same-timestamp page-boundary gap therefore remains in current source code.

### 3.3 Document retrieval

`download_source_document()` resolves the storage root, allowed document base and target. It checks `str(target).startswith(str(allowed_base))`, checks `is_file()`, computes SHA-256 from file bytes and returns that computed value in `X-Content-SHA256`. It does not compare the computed digest with the database's stored `sha256` before serving. The current audit test compares the returned bytes with the stored digest for generated valid documents, but does not test a mismatched stored digest or path traversal cases.

### 3.4 Response schemas

The source route functions currently return dictionaries and are annotated broadly as `dict[str, Any]`. The inspected router does not declare explicit route-specific Pydantic `response_model` contracts or a common schema-version envelope. Several detail queries use `SELECT *`. The README's description of typed source APIs should not be treated as proof that all route outputs are constrained by explicit response models.

## 4. Current test coverage and missing evidence

The current `backend/tests/test_v4_audit_exit.py` is a useful disposable-database exit test. It:
- applies the V4 schema to the configured test DB and generates one dataset/tenant;
- checks generated document file hashes against DB metadata;
- creates a read-only `scc_app` engine;
- asserts `rolsuper=False` and `rolbypassrls=False`;
- sets a fake/nonexistent tenant context and asserts zero supplier rows;
- verifies a DELETE fails under `scc_app`;
- sets the one generated real tenant and verifies expected supplier rows;
- uses FastAPI TestClient to test missing auth, source-token rejection on an admin event route, source-token access to source list/changes/documents and a document download digest, and admin-token access to an admin event route.

This is not equivalent to:
- two real tenants with separate credentials tested through the API;
- proving `current_user='scc_app'` inside API request execution;
- testing credential/header mismatch and revoked/expired credentials;
- proving transaction-local tenant context does not leak across pooled connections;
- testing a same-timestamp cursor page boundary, cursor tampering, replay, concurrent writes or late events;
- testing all exposed mutation paths for create/update/delete/void/supersede event completeness;
- testing sibling-prefix paths, traversal, symlinks, race conditions or stored-digest mismatch;
- testing all route response models and schema compatibility;
- testing deterministic pagination under concurrent mutations.

The test uses a single generated tenant for the API smoke section. Its fake-tenant RLS assertion is a valuable negative database check, but it is not a two-real-tenant credential-entitlement test.

No test command was executed in Task 25B. No database was connected and no container was started.

## 5. Implementation work packages and ownership dependencies

| Work package | Primary source paths | Additional likely touchpoints | Required owner/approval |
|---|---|---|---|
| 25B-1 Credential identity model | `backend/app/security.py`, settings | Credential persistence/config, tests, `.env.example` | MockEnv security/API owner; owner decision on tenant credential lifecycle |
| 25B-2 Tenant context / RLS boundary | `backend/app/api/v4_source.py`, `backend/app/v4/db_setup.py` | DB transaction helpers, role SQL, API tests | MockEnv API + DB owner; migration approval if registry tables are required |
| 25B-3 Event completeness | Event engine and domain mutation services | Audit/event schema and mutation tests | MockEnv domain/event owner; DB owner if event schema changes |
| 25B-4 Change cursor | `backend/app/api/v4_source.py` | Audit/event schema, indexes, cursor helper, tests | API/event owner; DB owner if sequence/outbox/index migration is needed |
| 25B-5 Document security | `backend/app/api/v4_source.py` | Storage service, metadata model, tests | Document/storage owner and security reviewer |
| 25B-6 List pagination | `backend/app/api/v4_source.py` | Shared pagination helpers and per-route tests | API owner; DB owner for indexes/snapshot support |
| 25B-7 Typed response contract | `backend/app/api/v4_source.py` | Pydantic schemas, OpenAPI snapshots, README | API contract owner and SCC consumer review |
| 25B-8 Independent verification | New/expanded backend tests and CI | Test DB workflow, evidence report | Independent reviewer and environment owner |

These are proposed ownership roles, not confirmed names. The current repository did not identify named owners for these responsibilities.

## 6. Recommended implementation sequence

The following sequence minimizes the risk of adding pagination or connector work on top of an unsafe identity boundary.

### Phase A — confirm authority and test environment

1. Confirm MockEnv repository owner, technical approver and intended source-of-truth repository (Azure DevOps versus GitHub mirror).
2. Confirm branch/PR and commit policy, including whether the GitHub repository is an approved working mirror.
3. Confirm safe disposable PostgreSQL test DB name and credentials process; do not use the shared/live mock database for destructive tests.
4. Confirm whether a credential registry requires a migration or whether an approved external secret/identity store already exists.
5. Resolve the stale `scc-handoff/` root references and identify the active V4 implementation baseline.

### Phase B — identity and tenant isolation

1. Implement credential-to-tenant/scope resolution and lifecycle.
2. Remove active-tenant owner-engine fallback from source API requests.
3. Ensure transaction-local tenant context is set only from authenticated identity.
4. Add two-real-tenant API tests and API-path role assertions.
5. Verify pool reuse and fail-closed behaviour.

Do not begin the connector until this phase passes.

### Phase C — event model and incremental feed

1. Inventory all mutation paths for exposed entities.
2. Define event identity, entity version, event type and tombstone semantics.
3. Decide whether a durable event sequence or transactional outbox is needed.
4. Implement an opaque, tenant-bound continuation cursor.
5. Test same-timestamp page boundaries, late events, concurrent inserts, replay and resume.

### Phase D — document and list safety

1. Implement canonical component-aware path containment and explicit symlink policy.
2. Verify actual file bytes against trusted stored digest before delivery.
3. Add path, tenant, checksum and race-focused tests.
4. Add stable unique tie-breakers to every list route.
5. Introduce keyset pagination and snapshot semantics, or document/test any bounded offset fallback.

### Phase E — typed contracts and independent exit review

1. Add route-specific Pydantic response models and a schema-version policy.
2. Remove response-facing `SELECT *` projections.
3. Publish OpenAPI and response examples from actual models.
4. Add all-route contract tests and regression suite.
5. Have an independent reviewer assess residual risk and verify evidence.
6. Only then return to SCC for a separate connector implementation approval.

## 7. Design questions requiring MockEnv owner decisions

The following choices cannot be safely inferred from current source code or repository guidance:

1. **Credential authority:** Should the source API use per-tenant bearer credentials stored as hashed DB records, an existing identity provider, or another approved secret service?
2. **Tenant header compatibility:** Should `X-Tenant-Id` be removed from source routes or retained only as a strict assertion against credential-bound tenant identity?
3. **Admin cross-tenant access:** Is any cross-tenant admin read needed? If yes, what explicit scope, audit and approval model applies?
4. **Event architecture:** Does the existing event engine guarantee every exposed mutation is recorded atomically, or is a transactional outbox/sequence migration required?
5. **Late event ordering:** Can the change feed use a monotonic committed event sequence as its checkpoint key, retaining occurred-at as event metadata?
6. **Pagination snapshot:** Is a stable snapshot/watermark available for keyset pagination, and what should happen when a source changes during a traversal?
7. **Document storage:** Are symlinks ever required? What maximum file size and media-type allowlist are appropriate?
8. **Schema versioning:** Is versioning per API base path or per response envelope? What compatibility window is expected?
9. **Source repository of record:** Should implementation and review occur in Azure DevOps or in the GitHub mirror?

These questions should be resolved by the MockEnv owner/team before source implementation starts. They are not reasons to block this design assessment.

## 8. Governance boundary and current status

Task 25B authorises and records a read-only readiness assessment in the SCC reporting repository. It does not authorise:
- modifying `Aneesha0503/MockEnv_SCC` or the original Azure DevOps repository;
- creating a branch, issue, PR or commit in MockEnv;
- implementing a credential registry or database migration;
- changing MockEnv runtime settings or secrets;
- starting containers, connecting to databases or running tests;
- implementing the SCC connector or performing ingestion;
- changing SCC database/migration or Product Owner gates.

The root MockEnv instructions require appropriate authorization for external operations and material changes. The archived handoff's stage-autonomy language is historical and must not be assumed to supersede current root guidance.

Task 25A remains a design baseline only. P25-01 through P25-06 remain open. The source API remains **BLOCKED / NOT APPROVED FOR SCC INTEGRATION**.

## 9. Final Task 25B assessment

**Task 25B: COMPLETE — ACCEPT AS IMPLEMENTATION-READINESS ASSESSMENT.**

The affected source modules, current code paths, existing test coverage, implementation sequence and approval dependencies are identified. The most important immediate owner decision is to establish tenant credential authority and the source repository/branch approval model.

**Recommended next action:** obtain MockEnv owner/team approval for Phase A and Phase B only. After that approval, implementation should occur in the authorised MockEnv repository with real disposable-PostgreSQL and API-level regression evidence. Do not start SCC connector implementation until the source API exit gates are independently passed.
