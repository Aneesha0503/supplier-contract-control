# SCC Architecture Guardrails

**Authority:** SCC Canonical Data Schema v4.0, SCC Global Automotive Reference Architecture v4.0, and Shared AI Coordination Operating Rules  
**Applies To:** All future tasks executed by Antigravity and reviewed by ChatGPT

---

## 1. Seven Core Product Capabilities (Scope Boundary)

Every task, migration, endpoint, and UI change **must** trace directly to one or more of these seven capabilities:
1. **Data Ingestion**
2. **Obligation Extraction**
3. **Compliance Engine**
4. **Contract Knowledge Model**
5. **Reports & Analytics Dashboard**
6. **Supplier Communication**
7. **Continuous Monitoring of Contracts**

Unrelated features or speculative scope outside these seven capabilities are **prohibited** unless explicitly approved in `DECISION_REGISTER.md`.

---

## 2. Non-Negotiable Data & Security Guardrails

1. **Tenant Isolation by Construction:** Every tenant-owned table MUST carry `organization_id` (logical `tenant_id`), composite `(organization_id, id)` unique constraints and composite tenant-safe foreign keys, plus PostgreSQL `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY` with transaction-local `set_rls_org_context()`.
2. **Least-Privilege Runtime Role (`scc_app`):** Every new table MUST be explicitly classified in `backend/app/core/db_privileges.py` (`IMMUTABLE_APPEND_ONLY`, `GOVERNED_BUSINESS_ENTITY`, or `EPHEMERAL_OPERATIONAL`). Unclassified tables fail closed. `scc_app` must own **zero** tables and hold **zero** `DELETE` grants on governed business or audit tables.
3. **Immutable History & Append-Only Audit:** Contract versions, audit logs, review decisions, obligation state transitions, authority resolutions, and retrieval audits must never be destructively mutated. Correct errors by superseding with lineage.
4. **Contract Authority vs. Extracted Text:** Unsigned or draft amendments must remain visible for transparency but must **never** silently supersede an executed agreement.
5. **Deterministic Financial Calculations:** Use Python `Decimal` / PostgreSQL `NUMERIC` and string-only frontend formatting. Never pass raw financial records to an LLM to compute variances, holds, or payables.
6. **Human-in-the-Loop Governance:** Ambiguous supplier identity merges, extracted contractual obligations, disputed contract authority, and high-impact recovery actions require explicit human review with Segregation of Duties (SoD).
7. **Zero Secret Leakage:** Credentials, API keys, bearer tokens, encryption keys, and internal object-storage keys must never appear in API responses, error messages, dead-letter payloads, or audit logs.

---

## 3. Operational & Coordination Guardrails

1. **No Unapproved Migrations or Schema Changes:** Never create, edit, or execute Alembic migrations against `supplier_contract_control` or `supplier_contract_control_test` without explicit Product Owner approval. All migration development & testing must use ephemeral disposable PostgreSQL databases (`*_test`) that are dropped after tests complete.
2. **No Unapproved Live Ingestion or External Calls:** Do not start live enterprise ingestion or connect to real external systems without explicit approval.
3. **Default GitHub Sync (`origin/main` only — Approved via `PO-06`):** Per Product Owner standing approval (`PO-06`, 2026-12-29), commit and push completed task changes, audit/implementation reports, and `project-control/` updates to `origin/main` (GitHub) by default so ChatGPT stays synchronized. Always verify zero `.env`, `.dump`, or `.db` files are staged, and never push to `azure` unless explicitly requested.
4. **Reuse Existing Mock Source Systems:** Reuse `ApexERP` (`8101`), `ApexDMS` (`8102`), `ApexQMS` (`8103`), `ApexMail` (`8104`), and `Source Systems Lab` (`8100`) under `sources/`. Do not rebuild them.
5. **No Fashion-Driven Infrastructure Sprawl:** Do not introduce Redis, Kafka, Temporal, new databases, or microservices without documented workload justification and Product Owner approval.
6. **C01 Vertical-Slice Discipline:** Keep implementation focused on completing the end-to-end **C01 (Contract Price Amendment Mismatch)** vertical slice until ChatGPT and the Product Owner approve advancing to Phase 2.
7. **Review Gate Between Tasks:** Do not begin the next implementation task until ChatGPT has reviewed `ANTIGRAVITY_REPORT.md` / `CHATGPT_REVIEW.md` and the Product Owner has granted approval.
