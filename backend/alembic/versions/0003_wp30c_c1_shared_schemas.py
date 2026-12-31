"""WP-30C Stage C1 (Wave 3A) — 13 MockEnv Shared-Domain Schemas & 149 Canonical Tables.

Revision ID: 0003_wp30c_c1_shared_schemas
Revises: 0002b_wp30c_resolver_path
Create Date: 2026-12-30

Authorized under Product Owner GATE-30C-06C1:
  - Creates the 12 remaining shared domain schemas (platform already exists from 0002).
  - Creates MockEnv helper routines (`app_prevent_mutation`, `app_apply_tenant_rls`,
    `app_make_append_only`) while preserving 0002's hardened fail-closed
    `public.app_current_tenant_id()`.
  - Aligns `platform.tenants` with MockEnv's exact columns (`residency_policy_id`,
    `default_language`, `hq_timezone`) and status CHECK constraint.
  - Executes verbatim MockEnv_SCC (`06527b99`) SQL files `001` through `005` creating
    all 149 shared canonical tables, forced RLS policies, and 4 append-only triggers.
  - Excludes `public.sim_state` (MockEnv simulation-only) and preserves all existing
    `public.*` tables (`ODD-03` coexistence) and `public.correlation_links` untouched.
"""
from __future__ import annotations

import pathlib

from alembic import op

revision = "0003_wp30c_c1_shared_schemas"
down_revision = "0002b_wp30c_resolver_path"
branch_labels = None
depends_on = None

_SQL_DIR = pathlib.Path(__file__).resolve().parent.parent / "shared_v4_sql"
_SCHEMA_SQL_FILES = (
    "001_platform_org_commercial.sql",
    "002_supplier_document.sql",
    "003_contract.sql",
    "004_procurement_quality_maintenance.sql",
    "005_finance_trade_risk_communication.sql",
)
_NEW_SHARED_SCHEMAS = (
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


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto;")
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist;")

    for schema in _NEW_SHARED_SCHEMAS:
        op.execute(f"CREATE SCHEMA IF NOT EXISTS {schema};")

    # Align platform.tenants (created in 0002) with MockEnv 001 exact columns & CHECK constraint
    op.execute("ALTER TABLE platform.tenants ADD COLUMN IF NOT EXISTS residency_policy_id UUID NULL;")
    op.execute("ALTER TABLE platform.tenants ADD COLUMN IF NOT EXISTS default_language TEXT NOT NULL DEFAULT 'en-US';")
    op.execute("ALTER TABLE platform.tenants ADD COLUMN IF NOT EXISTS hq_timezone TEXT NOT NULL DEFAULT 'America/Detroit';")
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint c
                JOIN pg_class cl ON cl.oid = c.conrelid
                JOIN pg_namespace n ON n.oid = cl.relnamespace
                WHERE n.nspname = 'platform' AND cl.relname = 'tenants' AND c.contype = 'c'
            ) THEN
                ALTER TABLE platform.tenants
                    ADD CONSTRAINT tenants_status_check CHECK (status IN ('active', 'suspended', 'archived'));
            END IF;
        END
        $$;
        """
    )

    # Create MockEnv helper routines (preserving 0002's hardened public.app_current_tenant_id)
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.app_prevent_mutation()
        RETURNS TRIGGER
        LANGUAGE plpgsql
        AS $$
        BEGIN
            RAISE EXCEPTION 'Table %.% is append-only; % is not permitted', TG_TABLE_SCHEMA, TG_TABLE_NAME, TG_OP;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE OR REPLACE PROCEDURE public.app_apply_tenant_rls(p_schema TEXT, p_table TEXT)
        LANGUAGE plpgsql
        AS $$
        DECLARE
            v_full TEXT := format('%I.%I', p_schema, p_table);
        BEGIN
            EXECUTE format('ALTER TABLE %s ENABLE ROW LEVEL SECURITY', v_full);
            EXECUTE format('ALTER TABLE %s FORCE ROW LEVEL SECURITY', v_full);
            EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %s', v_full);
            EXECUTE format(
                'CREATE POLICY tenant_isolation ON %s USING (tenant_id = public.app_current_tenant_id()) WITH CHECK (tenant_id = public.app_current_tenant_id())',
                v_full
            );
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE OR REPLACE PROCEDURE public.app_make_append_only(p_schema TEXT, p_table TEXT)
        LANGUAGE plpgsql
        AS $$
        DECLARE
            v_full TEXT := format('%I.%I', p_schema, p_table);
            v_trg TEXT := format('trg_%s_append_only', p_table);
        BEGIN
            EXECUTE format('DROP TRIGGER IF EXISTS %I ON %s', v_trg, v_full);
            EXECUTE format(
                'CREATE TRIGGER %I BEFORE UPDATE OR DELETE ON %s FOR EACH ROW EXECUTE FUNCTION public.app_prevent_mutation()',
                v_trg, v_full
            );
        END;
        $$;
        """
    )

    # Execute verbatim MockEnv SQL 001..005 (all 149 shared tables)
    for fname in _SCHEMA_SQL_FILES:
        sql_text = (_SQL_DIR / fname).read_text(encoding="utf-8")
        op.execute(sql_text)

    # MockEnv 007 canonical shared-domain column parity (`procurement.service_entries.source_record_key`)
    op.execute(
        "ALTER TABLE procurement.service_entries ADD COLUMN IF NOT EXISTS source_record_key TEXT NULL;"
    )


def downgrade() -> None:
    # Drop the 12 newly created shared schemas (leaves `platform.tenants` & 0002 resolvers intact!)
    for schema in reversed(_NEW_SHARED_SCHEMAS):
        op.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE;")

    # Drop the 11 non-tenants tables created inside `platform` by 001
    for tbl in (
        "audit_events",
        "legal_holds",
        "retention_policies",
        "data_residency_policies",
        "api_tokens",
        "user_roles",
        "role_permissions",
        "permissions",
        "roles",
        "groups",
        "users",
        "tenant_regions",
    ):
        op.execute(f"DROP TABLE IF EXISTS platform.{tbl} CASCADE;")

    # Revert the 3 additive columns & CHECK constraint on platform.tenants
    op.execute("ALTER TABLE platform.tenants DROP CONSTRAINT IF EXISTS tenants_status_check;")
    op.execute("ALTER TABLE platform.tenants DROP COLUMN IF EXISTS hq_timezone;")
    op.execute("ALTER TABLE platform.tenants DROP COLUMN IF EXISTS default_language;")
    op.execute("ALTER TABLE platform.tenants DROP COLUMN IF EXISTS residency_policy_id;")

    op.execute("DROP PROCEDURE IF EXISTS public.app_make_append_only(TEXT, TEXT);")
    op.execute("DROP PROCEDURE IF EXISTS public.app_apply_tenant_rls(TEXT, TEXT);")
    op.execute("DROP FUNCTION IF EXISTS public.app_prevent_mutation();")
