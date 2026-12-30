# Task 25A — MockEnv V4 API Security and Cursor Remediation Design

**Assessment:** DESIGN COMPLETE — IMPLEMENTATION NOT AUTHORISED BY THIS TASK  
**Date:** 2026-12-30  
**Parent:** Task 25 — MockEnv V4 API Contract and SCC Payload Compatibility Review  
**Scope:** Design-level remediation requirements, threat model, API contract, data/change-feed semantics, document retrieval controls, typed schemas and regression acceptance criteria.

> This is a design artifact only. No MockEnv or SCC application code, tests, database, migrations, runtime configuration, credentials, Docker services, connectors or ingestion were changed or executed as part of Task 25A. Implementation in MockEnv remains subject to its repository owner's/team authorization. This document does not approve a live SCC–MockEnv integration.

## 1. Executive decision

Task 25A defines the remediation design for the six findings recorded in Task 25. The source API remains **NOT READY FOR INTEGRATION** until the critical and high-severity acceptance criteria below are implemented and independently evidenced.

The required design decisions are:

1. **Tenant authority comes from authenticated server-side identity**, not from a caller-selected `X-Tenant-Id` value. A tenant-bound source credential is the preferred initial model.
2. **Database RLS remains mandatory defence in depth.** The API must set transaction-local tenant context only after authenticating and resolving the credential's authorised tenant.
3. **Incremental changes use a stable compound keyset cursor**, with deterministic event identity, explicit event version and deletion/tombstone semantics. Timestamp-only checkpointing is prohibited.
4. **Every list endpoint uses deterministic ordering and a documented pagination contract.** Keyset pagination is preferred; offset pagination is acceptable only with explicit stable-snapshot guarantees and a tested checkpoint strategy.
5. **Document paths are validated as canonical descendants of an approved storage root**, not by string-prefix comparison. The actual file bytes must be checked against the trusted expected digest before delivery.
6. **Every route has a versioned, explicit response model** and contract tests. Accidental `SELECT *` response exposure is prohibited.

The SCC-side connector should not be started until these source-side controls are implemented and the acceptance evidence is reviewed.

## 2. Scope, assumptions and non-goals

### In scope

- P25-01: list pagination and deterministic ordering.
- P25-02: lossless compound change cursor.
- P25-03: completeness and semantics of domain change events.
- P25-04: tenant-bound source credentials and tenant context.
- P25-05: canonical document path containment and checksum verification.
- P25-06: API-boundary verification of the restricted database role and tenant isolation.
- Typed, versioned response contracts and a repeatable regression suite.

### Assumptions carried forward from Task 25

Task 25 was a static source-code/test inspection. It reported a caller-supplied tenant header, shared source/admin bearer-key classes, timestamp-only change cursor, string-prefix path check, offset list pagination, and incomplete API-level security evidence. Task 25A treats these as findings requiring remediation; it does not claim to have reproduced them at runtime.

### Explicit non-goals

- Implementing changes in MockEnv or SCC.
- Creating or applying database migrations.
- Changing the existing SCC database or its revision.
- Starting Docker, connecting to a database, invoking source API routes or running tests.
- Creating production credentials, changing secrets or performing key rotation.
- Implementing the SCC V4 connector, mapping tenant identities to SCC organisations, or ingesting data.
- Granting MockEnv authority to calculate SCC obligations, findings, exposure or recovery decisions.

## 3. Threat model and security invariants

### Assets to protect

- Tenant-scoped supplier, contract, procurement, quality, finance, risk and communication records.
- Document bytes and their metadata/digests.
- Source API credentials and tenant entitlement mappings.
- Change-feed completeness and ordering, which are integrity properties for downstream assurance.
- Database credentials and the restricted `scc_app` access boundary.

### Threat actors and failure modes

- An authenticated tenant user deliberately supplies another tenant's ID.
- A caller reuses, leaks or attempts to elevate a source credential.
- A caller replays, alters or guesses a cursor to skip or repeat events.
- Concurrent writes or same-timestamp events create pagination gaps.
- A malicious or malformed storage reference escapes the approved document directory.
- A response silently changes shape after a database-column change.
- A service is accidentally configured with a database owner/admin connection rather than the restricted runtime role.

### Mandatory invariants

1. A request can read tenant T only if its authenticated principal is authorised for T.
2. A request header can never grant tenant entitlement.
3. Tenant context is transaction-scoped and set only after credential authentication and entitlement resolution.
4. RLS remains enabled and forced for tenant-scoped tables; the runtime API DB role remains non-superuser, `NOBYPASSRLS`, and read-only.
5. A valid change cursor cannot omit an event that sorts after the cursor, including events sharing the same timestamp.
6. Every exposed mutation has a defined event outcome, including delete/void/supersede where applicable.
7. A document is served only when its canonical resolved path is inside the configured storage root and its bytes match the trusted expected digest.
8. Response schema changes are deliberate, versioned and contract-tested.

## 4. P25-04 / P25-06 — tenant-bound authentication and RLS

### 4.1 Recommended credential model

Use a server-side credential registry. Each source credential record should contain at least:

- immutable credential identifier;
- cryptographic hash of the presented secret (never the raw secret);
- credential class/scope (for example, tenant source-read);
- exactly one bound tenant ID for a tenant source credential;
- status (active, revoked, expired);
- creation, expiry, last-rotated and revocation timestamps;
- optional not-before timestamp and audit metadata.

The bearer secret should be generated with sufficient cryptographic entropy, shown only at issuance, stored only as a one-way hash using an appropriate password/secret-hashing strategy, and compared using a constant-time verification method where applicable. Do not log bearer values. Support overlap during planned rotation only when both credentials are explicitly active and bound to the same tenant; revoke compromised credentials immediately.

A tenant source credential must resolve to exactly one tenant. Do not accept a caller-supplied tenant ID as an authority input.

### 4.2 Request tenant handling

Preferred request contract:

- The authenticated credential determines `principal_id`, `credential_scope` and `tenant_id`.
- Tenant-scoped routes use that resolved tenant ID.
- Remove `X-Tenant-Id` from tenant source requests where practical.
- If compatibility requires retaining the header, treat it only as an assertion: if it differs from the credential-bound tenant, reject the request (403 or a consistently documented 404 policy) before database tenant context is set. Never silently switch tenants.
- Missing, revoked, expired, unknown or insufficiently scoped credentials fail closed.
- Do not reveal whether a foreign tenant ID exists.

### 4.3 Admin access

An admin credential must not be treated as an implicit unrestricted cross-tenant credential merely because it is a different shared bearer key.

If operational cross-tenant access is required, define a separate privileged scope with:
- explicit authorisation and documented purpose;
- least-privilege tenant allow-list or separately granted tenant scope;
- auditable actor identity and request reason;
- explicit per-request tenant selection validated against that scope;
- no use by the normal SCC source connector.

A tenant-bound source credential must never inherit admin behaviour. Keep admin-only operations separate from the read-only source integration surface.

### 4.4 Database context and RLS

After authenticating the credential and resolving its tenant, execute tenant-scoped reads inside a database transaction and set the tenant context transaction-locally (for PostgreSQL, an appropriate `SET LOCAL` / `set_config(..., true)` pattern). Do not set a session-persistent tenant value on a pooled connection.

The request must not be able to set `app.current_tenant_id` directly. The application supplies the server-resolved tenant. Ensure connection-pool checkout/return and exception paths cannot leak a previous tenant context into another request.

Keep `scc_app`:
- `NOSUPERUSER`;
- `NOBYPASSRLS`;
- without schema/table write privileges required for the source API;
- limited to required SELECT privileges.

Do not use an owner or bypass-RLS connection as a fallback when tenant resolution fails. A failed tenant resolution must fail closed.

### 4.5 Required two-real-tenant API test

Create two real test tenants, Tenant A and Tenant B, with distinct sentinel records in multiple exposed domains. Issue separate credentials bound to each tenant.

Test at the HTTP/API boundary, not only with direct SQL:

| Request | Expected result |
|---|---|
| Tenant A credential, no tenant header | Only Tenant A rows |
| Tenant B credential, no tenant header | Only Tenant B rows |
| Tenant A credential, header = Tenant A | Tenant A rows (if compatibility header retained) |
| Tenant A credential, header = Tenant B | Rejected; no Tenant B data |
| Tenant A credential, unknown tenant header | Rejected; no existence disclosure |
| Missing/invalid/revoked/expired credential | Rejected |
| Tenant credential against admin-only route | Rejected |
| Admin credential without explicit permitted tenant scope | No implicit cross-tenant access |
| Tenant A credential, guessed Tenant B record UUID | Not found/forbidden without record disclosure |

For every successful tenant-scoped request, capture an assertion that the API database connection reports `current_user = 'scc_app'`. Verify effective privileges are read-only and that attempted write operations are unavailable/rejected. Verify no request can switch tenant context through connection reuse.

### 4.6 Acceptance criteria

- [ ] Tenant credential maps server-side to exactly one tenant and required scope.
- [ ] Raw bearer secrets are not persisted or logged.
- [ ] Header mismatch is rejected before RLS context is set.
- [ ] Tenant context is transaction-local and pool-safe.
- [ ] Two-real-tenant API tests pass across representative endpoints and detail routes.
- [ ] `current_user = 'scc_app'` is asserted through the API execution path.
- [ ] Runtime role remains non-superuser, NOBYPASSRLS and SELECT-only.
- [ ] Admin access is separately scoped, audited and not used by the source connector.

## 5. P25-02 / P25-03 — change-feed cursor and event semantics

### 5.1 Compound cursor

The current timestamp-only checkpoint is not acceptable. The minimum safe ordering key is the tuple:

`(occurred_at_utc, event_id)`

The query predicate must be lexicographic:

```sql
WHERE occurred_at > :cursor_occurred_at
   OR (occurred_at = :cursor_occurred_at AND event_id > :cursor_event_id)
ORDER BY occurred_at ASC, event_id ASC
LIMIT :page_size
```

Use a unique, immutable, consistently ordered event ID. If the event ID is not naturally sortable and stable in the database, use a monotonic event sequence as the second key. The same tuple must be used for filtering, ordering and continuation.

### 5.2 Opaque cursor contract

The API should return an opaque `next_cursor`, not require consumers to construct timestamp/ID tuples.

Conceptual cursor payload:

- cursor format version;
- last event ordering key (UTC timestamp plus event ID/sequence);
- tenant scope or a binding to the authenticated tenant;
- optional snapshot/watermark identifier;
- optional endpoint/filter fingerprint.

Encode the payload using a documented URL-safe representation. Protect integrity with a server-side MAC/signature if clients must not alter fields. A cursor must not grant access to a different tenant. Reject malformed, unsupported-version, tampered or cross-tenant cursors with a stable error contract.

Example response shape (illustrative, not an implemented schema):

```json
{
  "schema_version": "1.1",
  "data": [],
  "next_cursor": "opaque-token",
  "has_more": true,
  "watermark_utc": "2026-12-30T00:00:00Z"
}
```

The cursor must be resumable across process restarts. Document whether it is inclusive/exclusive and whether it expires. A replayed cursor should return the same logical continuation for an immutable event log; consumers must still be idempotent.

### 5.3 Event record contract

Every change event should identify:

- immutable event ID;
- tenant ID (not caller-editable);
- entity/domain type;
- stable source record key;
- source entity version or monotonic revision;
- event type (create, update, delete, void, supersede, restore or another explicitly enumerated type);
- occurred-at timestamp in UTC;
- recorded-at timestamp in UTC;
- optional parent/source relationship keys needed to resolve child changes;
- deletion/tombstone marker and, where relevant, superseded-by reference;
- schema/event version.

Do not rely solely on an audit message or free-text payload to identify the affected source record. Avoid exposing unnecessary sensitive before/after values; the event should carry enough information to fetch the authoritative current record or process a tombstone safely.

### 5.4 Event completeness strategy

A table named `platform.audit_events` is not, by itself, evidence of complete CDC. Build and maintain an explicit coverage matrix for every entity exposed by the API:

| Mutation class | Required event behaviour |
|---|---|
| Insert/create | Emit one create event with stable source key and version |
| Update | Emit an update event with new source version |
| Delete | Emit tombstone/delete event; do not silently disappear |
| Void/cancel | Emit explicit business status event |
| Supersession/amendment | Emit explicit supersede/amend event and link old/new versions |
| Late-arriving child | Emit child event and enough parent keys to resolve linkage |
| Parent reassignment | Emit an event that identifies changed parent linkage |
| Bulk/import operation | Emit equivalent events for all affected exposed records |
| Replay/retry | Preserve event identity or enforce idempotent event creation |

For each exposed entity, identify all mutation paths (API writes, seed/generator flows, background jobs, direct service functions and administrative workflows). Demonstrate that each path produces the required event in the same transaction as the mutation, or document a transactional outbox/reconciliation design that guarantees eventual event creation without silent loss.

If an outbox is selected, the outbox row and business mutation should be committed atomically. Delivery may be at-least-once; event IDs and entity versions must make duplicate delivery safe. A periodic reconciliation process may detect missing events but must not be the sole correctness guarantee.

### 5.5 Snapshot/watermark and late events

Define a high-watermark strategy for initial load and incremental sync. The watermark must have clear semantics and must not assume that wall-clock timestamps alone provide a total order.

For a database-backed event log, prefer a monotonic committed event sequence or equivalent durable ordering key. If using timestamps, the compound key solves same-timestamp page boundaries but does not by itself solve backdated/late-committing events. The implementation must define how events recorded after a prior watermark but carrying an earlier `occurred_at` are surfaced. Prefer ordering/checkpointing by a monotonic event-log sequence while retaining occurred-at as business metadata; otherwise provide a bounded overlap/reconciliation mechanism with idempotent replay and prove its losslessness.

A consumer should checkpoint only after the page has been durably accepted by its downstream processing. Document whether a cursor represents the last emitted event or a committed snapshot boundary.

### 5.6 Required cursor and event tests

- More same-timestamp events than the page limit, with page boundary in the middle of the timestamp group.
- First, middle and final pages return every event exactly once in a complete traversal.
- Equal timestamps and unique event IDs are ordered deterministically.
- Empty feed and no-more-data responses have unambiguous cursor semantics.
- Cursor replay, restart/resume and duplicate delivery are safe.
- Tampered, malformed, old-version and cross-tenant cursors are rejected.
- Concurrent inserts during pagination do not create gaps; snapshot/watermark semantics are verified.
- Late-arriving event with an earlier business timestamp is still surfaced.
- Create/update/delete/void/supersede/late-child mutations each emit the documented event.
- Event and business mutation atomicity is verified, including rollback/failure cases.
- Coverage matrix is complete for all entities exposed by the source API.

### 5.7 Acceptance criteria

- [ ] No timestamp-only continuation remains.
- [ ] Cursor uses a unique compound or monotonic sequence ordering key.
- [ ] Cursor is opaque, versioned, tenant-bound and validated.
- [ ] Event schema includes entity key, version, type, UTC timestamps and tombstone semantics.
- [ ] All exposed entity mutation paths are covered by an evidence-backed matrix.
- [ ] Snapshot/watermark and late-event behaviour are documented and tested.
- [ ] Page traversal has no same-timestamp, concurrency or late-event gaps.

## 6. P25-05 — secure document retrieval

### 6.1 Canonical containment

Resolve the configured storage root once using canonical filesystem resolution. Resolve each candidate document path against that root, then verify the resolved target is a descendant of the resolved allowed base using path-component-aware containment (for example, `Path.relative_to(allowed_base)` after resolution, or an equivalent canonical common-path check).

Do not use `str(target).startswith(str(allowed_base))`.

Required handling:

- Reject absolute paths unless the storage model explicitly requires them and independently proves containment.
- Reject traversal outside the base, including encoded or normalised traversal inputs.
- Resolve symlinks and reject any final target that escapes the allowed root.
- Define whether symlinks inside the root are allowed; safest default is to disallow them for document targets.
- Reject directories, special files and non-regular file targets.
- Avoid time-of-check/time-of-use races: open the validated file safely and verify the opened file identity/path where supported; do not validate one path and later reopen a mutable path without revalidation.
- Apply documented maximum file size and permitted media-type rules.
- Do not accept arbitrary remote URLs or filesystem roots from request parameters.

### 6.2 Digest verification

The expected SHA-256 must come from trusted document metadata associated with the authorised tenant and document record, not from a caller-supplied value.

Before serving:
1. Resolve the document record under the authenticated tenant.
2. Resolve and validate its storage target.
3. Read the actual bytes (or stream through a design that verifies the complete digest before any untrusted bytes are treated as verified).
4. Compute SHA-256 and compare it with the stored expected digest using a constant-time comparison where appropriate.
5. Fail closed on missing, malformed or mismatched digest; do not serve corrupted content as verified evidence.
6. Return a documented digest header matching the bytes served.

If streaming prevents verification before first byte, stage to a bounded temporary file or use a verified content-addressed object workflow. Do not claim the content is verified until the full digest has been checked.

### 6.3 Required document tests

- Valid file inside allowed root succeeds and digest matches.
- Sibling-prefix path (for example, allowed directory `docs` versus sibling `docs-escape`) is rejected.
- `..` traversal and normalised traversal are rejected.
- Absolute path outside root is rejected.
- Symlink inside root pointing outside root is rejected.
- Symlink replacement/race attempt cannot escape validation.
- Missing file, directory, special file and permission error fail safely.
- Stored digest mismatch is rejected and no bytes are delivered as valid evidence.
- Wrong-tenant document ID cannot be downloaded.
- Oversized file and disallowed media type follow documented rejection policy.
- Response digest header is verified against actual returned bytes.

### 6.4 Acceptance criteria

- [ ] Component-aware canonical containment replaces string-prefix logic.
- [ ] Symlink and TOCTOU behaviour is explicitly controlled.
- [ ] Stored expected digest is checked against actual bytes before verified delivery.
- [ ] Tenant authorisation is applied to document metadata and file retrieval.
- [ ] Traversal, sibling-prefix, symlink, checksum and cross-tenant tests pass.

## 7. P25-01 — stable list pagination and ordering

### 7.1 Preferred contract

Use keyset pagination with an opaque cursor for every list endpoint. Each endpoint must define:
- deterministic sort tuple;
- unique final tie-breaker (usually immutable primary key or stable source key);
- filter semantics;
- tenant scope;
- cursor version and validation;
- snapshot/watermark behaviour;
- page-size bounds and maximums;
- empty/final-page behaviour.

For a list ordered by `(updated_at, id)`, continuation must use the same lexicographic predicate as ordering. Do not order only by a non-unique timestamp, score or date.

### 7.2 Offset fallback

Offset pagination may be retained for UI convenience, but it must not be the only incremental-sync mechanism. If an adapter-owned offset iterator is retained for a bounded export, it must:
- bind all pages to a stable snapshot or watermark;
- use deterministic total ordering;
- record the exact filter and snapshot with the checkpoint;
- detect source mutation that invalidates the snapshot;
- test insertions/deletions between pages;
- avoid treating a short page as definitive completion unless the contract guarantees it.

### 7.3 Route ordering inventory

Task 25 specifically identified non-unique ordering examples requiring review: goods receipts by received time, work orders by scheduled date, inspections by inspected time, screening matches by score, and messages by sent/received time. The remediation inventory must cover **every** list endpoint, not just these examples. Add immutable ID/source-key tie-breakers and test stable page boundaries for all routes.

### 7.4 Acceptance criteria

- [ ] Every list endpoint has documented deterministic total ordering.
- [ ] Every list endpoint exposes a consistent cursor/pagination contract.
- [ ] Cursor includes a unique tie-breaker and tenant/filter/snapshot binding as required.
- [ ] Page traversal under concurrent mutation is tested.
- [ ] Offset pagination is not presented as lossless CDC without snapshot guarantees.
- [ ] Maximum page size and invalid-cursor errors are specified.

## 8. Typed, versioned response schemas

### 8.1 Envelope

Adopt one common envelope for list responses, with route-specific typed `data`:

- `schema_version`: explicit API schema version, for example `1.1`;
- `data`: typed records or typed aggregate detail object;
- `next_cursor`: opaque cursor or null;
- `has_more`: boolean;
- `watermark_utc`: documented snapshot/change-feed watermark;
- `errors`: absent on success or a documented structured error representation.

Do not include pagination fields with ambiguous semantics. If offset is supported for a UI endpoint, label it explicitly and do not conflate it with cursor progress.

### 8.2 Route models and field discipline

- Define explicit Pydantic request/response models for all source list and detail routes.
- Replace response-facing `SELECT *` with explicit column projections.
- Define UUID, date, datetime, Decimal/numeric, enum/status and nullable-field serialisation precisely.
- Use UTC RFC 3339 timestamps with explicit timezone.
- Preserve monetary and quantity precision; consumers must parse numeric strings/JSON numbers into decimal-safe types, never binary float for financial values.
- Distinguish stable source record ID, business key, parent key and SCC canonical identity.
- Define whether absent, null and empty child collections have different meanings.
- Define stable error codes for unauthorised tenant, invalid cursor, schema incompatibility, missing document and checksum failure.

### 8.3 Versioning policy

- Additive optional fields may be introduced only under a documented compatibility policy and contract tests.
- Removing, renaming or changing the meaning/type of a field requires a new schema/API version or an explicitly managed breaking-change window.
- A consumer must be able to reject an unsupported major schema version safely.
- Publish representative list and detail examples from the actual response models.
- Ensure generated OpenAPI accurately reflects the runtime response contract.

### 8.4 Contract test requirements

For each route, assert:
- response validates against its declared model;
- required fields and types are present;
- no undeclared database columns leak into output;
- enum/status values are within the published set;
- UUID/date/time/Decimal serialisation is stable;
- list envelope and cursor semantics are consistent;
- detail child collections are present with documented semantics;
- tenant-scoped results do not include foreign-tenant references.

### 8.5 Acceptance criteria

- [ ] Every route has an explicit typed response model.
- [ ] Every response identifies its schema version.
- [ ] No response relies on accidental `SELECT *` shape.
- [ ] OpenAPI and contract tests match runtime output.
- [ ] Numeric/date/time/nullability semantics are documented.
- [ ] Breaking changes are versioned and unsupported versions fail safely.

## 9. Remediation work breakdown and sequencing

| Work package | Main deliverable | Depends on | Exit evidence |
|---|---|---|---|
| 25A-1 Identity and tenant auth | Credential registry, tenant-bound auth policy, scoped admin model | Owner approval and security design review | Two-real-tenant API isolation suite; credential lifecycle evidence |
| 25A-2 RLS request boundary | Transaction-local tenant context and restricted DB role proof | 25A-1 | API-path current_user/privilege assertions; pool-reuse test |
| 25A-3 Event model and coverage | Versioned domain event contract and entity mutation coverage matrix | Domain mutation inventory | Mutation-path evidence; atomicity and tombstone tests |
| 25A-4 Change cursor | Opaque compound/sequence cursor and watermark semantics | 25A-3 | Same-timestamp, concurrent-write, late-event, replay and resume tests |
| 25A-5 Document security | Canonical containment, symlink controls and digest verification | Storage model confirmation | Traversal, race, checksum and tenant-isolation tests |
| 25A-6 List pagination | Stable keyset cursor and deterministic order on all list routes | 25A-3 where change snapshots apply | All-route pagination matrix and mutation-during-page tests |
| 25A-7 Response schemas | Versioned Pydantic models and explicit projections | API contract agreement | OpenAPI diff and route contract suite |
| 25A-8 Independent verification | Consolidated test report and residual-risk review | 25A-1 through 25A-7 | Reproducible test run, reviewer sign-off and documented exceptions |

Recommended implementation order is identity/RLS first, then event model and cursor, then document security and list pagination, then typed schemas, followed by an independent full regression review. Cross-cutting contract tests should be introduced with each work package rather than deferred to the end.

## 10. Consolidated release gate

The source API must remain blocked from SCC integration until all of the following are evidenced:

### Critical security and integrity gates
- [ ] Credential-bound tenant authorisation; no caller-selected tenant authority.
- [ ] Two-real-tenant API isolation proven.
- [ ] Restricted runtime DB role and RLS verified through API execution.
- [ ] Lossless compound/monotonic change cursor proven at same-timestamp boundaries.
- [ ] Complete exposed-entity mutation event semantics, including deletes and late children.
- [ ] Canonical document containment and expected SHA-256 validation proven.

### High-priority contract gates
- [ ] Stable pagination and deterministic ordering on every list endpoint.
- [ ] Typed versioned models for every route.
- [ ] No accidental `SELECT *` response exposure.
- [ ] Stable errors, numeric/date/time semantics and OpenAPI contract.
- [ ] Full regression suite includes cross-tenant, cursor, document and contract tests.

### Operational and governance gates
- [ ] MockEnv repository owner/team approves implementation scope and execution.
- [ ] Secrets are issued/rotated through the approved process; no credentials in source control or logs.
- [ ] Test evidence identifies commit, environment, test command, result and known limitations.
- [ ] Independent reviewer accepts residual risks.
- [ ] SCC connector work receives its own explicit approval after source API exit review.

A failed or unexecuted test is not a pass. A code-level assertion without API-boundary evidence is insufficient for tenant isolation. A documented design is not implementation evidence.

## 11. SCC integration implications after source remediation

Once the source API passes the release gate, SCC should still use a dedicated `MockEnvV4Connector` and compatibility/identity adapter. The adapter should:
- authenticate using a tenant-bound source-read credential;
- map the source tenant to an SCC organisation through an explicit, governed identity registry (never equate IDs by value);
- consume versioned response envelopes and durable cursors;
- preserve source IDs, stable business keys, source versions and raw payload lineage;
- parse monetary/quantity values with decimal-safe types;
- verify downloaded document bytes against trusted source metadata;
- quarantine unresolved parent references rather than guessing;
- emit only entity types supported by SCC normalizers until missing domain support is separately designed.

No direct MockEnv database access from SCC is recommended. MockEnv remains a synthetic source-side environment; SCC remains responsible for assurance interpretation and decisions.

## 12. Governance and repository boundaries

This task authorises only preparation of this SCC design report under the existing SCC documentation/reporting workflow. It does not authorise:
- changes to the MockEnv repository;
- changes to SCC application code or connectors;
- database or migration changes in either repository;
- runtime startup, API calls or database verification;
- live or scheduled ingestion;
- credential issuance or rotation;
- changes to existing Product Owner gates.

Any MockEnv implementation must be approved by its repository owner/team and performed in the MockEnv repository under its own change review. Any SCC connector implementation or external integration requires separate SCC Product Owner direction. Existing SCC migration and Wave 0A gates remain unchanged.

## 13. Final Task 25A assessment

**Task 25A design: COMPLETE — ACCEPT AS DESIGN BASELINE, NOT AS REMEDIATION EVIDENCE.**

The design specifies a tenant-authoritative authentication boundary, RLS defence in depth, lossless change cursor and event semantics, safe document retrieval, deterministic pagination and versioned typed response contracts. It also defines concrete negative and positive tests required before integration.

**Current integration status remains: BLOCKED / NOT APPROVED.** Task 25A does not close P25-01 through P25-06; those findings remain open until implementation and evidence are independently reviewed.
