"""WP-30C Stage C1 (Wave 3B) — Shared-Domain Cross-Schema FKs, Indexes & Least-Privilege Grants.

Revision ID: 0004_wp30c_c1_shared_fks_rls
Revises: 0003_wp30c_c1_shared_schemas
Create Date: 2026-12-30

Authorized under Product Owner GATE-30C-06C1:
  - Executes verbatim MockEnv_SCC `006_fks_and_indexes.sql` (345 FKs incl. 197 composite
    tenant FKs and 408 indexes across all 13 shared schemas).
  - Grants least-privilege `scc_app` permissions across the 148 non-`tenants` shared tables
    (SELECT, INSERT on the 4 append-only tables; SELECT, INSERT, UPDATE on governed shared
    tables; zero DELETE grants).
  - Explicitly preserves Modified Option A (`SEC-30B-01`): `platform.tenants` has ZERO
    direct `scc_app` / `PUBLIC` grants, and zero blanket `ALTER DEFAULT PRIVILEGES` on
    schema `platform`.
"""
from __future__ import annotations

import pathlib

from alembic import op

revision = "0004_wp30c_c1_shared_fks_rls"
down_revision = "0003_wp30c_c1_shared_schemas"
branch_labels = None
depends_on = None

_SQL_DIR = pathlib.Path(__file__).resolve().parent.parent / "shared_v4_sql"
_ALL_13_SHARED_SCHEMAS = (
    "platform",
    "organisation",
    "commercial",
    "supplier",
    "document",
    "contract",
    "procurement",
    "quality",
    "maintenance",
    "finance",
    "trade",
    "risk",
    "communication",
)
_APPEND_ONLY_TABLES = (
    ("platform", "audit_events"),
    ("supplier", "supplier_status_history"),
    ("contract", "contract_events"),
    ("finance", "credit_recovery_events"),
)


def upgrade() -> None:
    # 1. Execute verbatim MockEnv 006_fks_and_indexes.sql + 6 canonical shared-domain indexes from 007
    sql_006 = (_SQL_DIR / "006_fks_and_indexes.sql").read_text(encoding="utf-8")
    op.execute(sql_006)
    op.execute("CREATE INDEX IF NOT EXISTS idx_audit_events_occurred_at ON platform.audit_events (tenant_id, occurred_at, id);")
    op.execute("CREATE INDEX IF NOT EXISTS idx_po_source_record_key ON procurement.purchase_orders (tenant_id, source_system_key, source_record_key);")
    op.execute("CREATE INDEX IF NOT EXISTS idx_se_source_record_key ON procurement.service_entries (tenant_id, source_system_key, source_record_key);")
    op.execute("CREATE INDEX IF NOT EXISTS idx_inv_source_record_key ON finance.invoices (tenant_id, source_system_key, source_record_key);")
    op.execute("CREATE INDEX IF NOT EXISTS idx_wo_source_record_key ON maintenance.work_orders (tenant_id, source_system_key, source_record_key);")
    op.execute("CREATE INDEX IF NOT EXISTS idx_con_source_record_key ON contract.contracts (tenant_id, source_system_key, source_record_key);")

    # 2. Least-privilege grants to scc_app across all 13 shared schemas (preserving Modified Option A!)
    for schema in _ALL_13_SHARED_SCHEMAS:
        op.execute(f"REVOKE ALL ON SCHEMA {schema} FROM PUBLIC;")
        op.execute(f"GRANT USAGE ON SCHEMA {schema} TO scc_app;")

    op.execute(
        """
        DO $$
        DECLARE
            t RECORD;
        BEGIN
            FOR t IN
                SELECT schemaname, tablename
                FROM pg_tables
                WHERE schemaname IN (
                    'platform', 'organisation', 'commercial', 'supplier', 'document',
                    'contract', 'procurement', 'quality', 'maintenance', 'finance',
                    'trade', 'risk', 'communication'
                )
                ORDER BY 1, 2
            LOOP
                EXECUTE format('REVOKE ALL ON TABLE %I.%I FROM PUBLIC, scc_app', t.schemaname, t.tablename);
                -- Modified Option A: platform.tenants MUST have ZERO direct grants to scc_app
                IF t.schemaname = 'platform' AND t.tablename = 'tenants' THEN
                    CONTINUE;
                END IF;
                -- Append-only ledgers receive strictly SELECT, INSERT (no UPDATE, no DELETE)
                IF (t.schemaname, t.tablename) IN (
                    ('platform', 'audit_events'),
                    ('supplier', 'supplier_status_history'),
                    ('contract', 'contract_events'),
                    ('finance', 'credit_recovery_events')
                ) THEN
                    EXECUTE format('GRANT SELECT, INSERT ON TABLE %I.%I TO scc_app', t.schemaname, t.tablename);
                ELSE
                    EXECUTE format('GRANT SELECT, INSERT, UPDATE ON TABLE %I.%I TO scc_app', t.schemaname, t.tablename);
                END IF;
            END LOOP;
        END
        $$;
        """
    )

    # Explicitly enforce zero blanket default privileges on schema `platform`
    op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA platform REVOKE ALL ON TABLES FROM PUBLIC;")
    op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA platform REVOKE ALL ON TABLES FROM scc_app;")


def downgrade() -> None:
    # Revoke grants added to the 12 non-platform shared schemas & non-tenants platform tables
    op.execute(
        """
        DO $$
        DECLARE
            t RECORD;
        BEGIN
            FOR t IN
                SELECT schemaname, tablename
                FROM pg_tables
                WHERE schemaname IN (
                    'platform', 'organisation', 'commercial', 'supplier', 'document',
                    'contract', 'procurement', 'quality', 'maintenance', 'finance',
                    'trade', 'risk', 'communication'
                )
                  AND NOT (schemaname = 'platform' AND tablename = 'tenants')
            LOOP
                EXECUTE format('REVOKE ALL ON TABLE %I.%I FROM scc_app', t.schemaname, t.tablename);
            END LOOP;
        END
        $$;
        """
    )

    # Drop all indexes & foreign keys added by 006_fks_and_indexes.sql
    op.execute(
        """
        DO $$
        DECLARE
            r RECORD;
        BEGIN
            FOR r IN
                SELECT n.nspname AS sch, cl.relname AS tbl, c.conname AS cname
                FROM pg_constraint c
                JOIN pg_class cl ON cl.oid = c.conrelid
                JOIN pg_namespace n ON n.oid = cl.relnamespace
                WHERE n.nspname IN (
                    'platform', 'organisation', 'commercial', 'supplier', 'document',
                    'contract', 'procurement', 'quality', 'maintenance', 'finance',
                    'trade', 'risk', 'communication'
                )
                  AND c.contype = 'f'
                  AND c.conname LIKE 'fk_%'
            LOOP
                EXECUTE format('ALTER TABLE %I.%I DROP CONSTRAINT IF EXISTS %I', r.sch, r.tbl, r.cname);
            END LOOP;

            FOR r IN
                SELECT schemaname, indexname
                FROM pg_indexes
                WHERE schemaname IN (
                    'platform', 'organisation', 'commercial', 'supplier', 'document',
                    'contract', 'procurement', 'quality', 'maintenance', 'finance',
                    'trade', 'risk', 'communication'
                )
                  AND indexname LIKE 'idx_%'
            LOOP
                EXECUTE format('DROP INDEX IF EXISTS %I.%I', r.schemaname, r.indexname);
            END LOOP;
        END
        $$;
        """
    )
