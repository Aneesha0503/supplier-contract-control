"""WP-30C Stage B1 — Migration Foundation & Modified Option A Tenant-Root Security.

Revision ID: 0002_wp30c_stage_b_tenant_root_security
Revises: 0001_v4_baseline
Create Date: 2026-12-30

Authorized under Product Owner GATE-30C-06B1 (PO-03-V4, PO-07-V4, SEC-30B-01 Modified Option A):
  1. Creates schema `platform` and canonical MockEnv `platform.tenants` (non-RLS root preserved),
     backfilling 1:1 from existing `public.organizations`.
  2. Creates fail-closed `public.app_current_tenant_id()` reading `app.current_tenant_id`.
  3. Creates dedicated minimally privileged owner role `scc_tenant_resolver_owner`
     (NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS).
  4. Creates three narrowly scoped `SECURITY DEFINER` tenant-resolution functions owned by
     `scc_tenant_resolver_owner` with fixed `SET search_path = pg_catalog, platform, public`
     and restricted `EXECUTE` grants (revoked from PUBLIC, granted strictly to `scc_app`).
  5. Revokes direct `platform.tenants` access and blanket `platform` default privileges from
     `PUBLIC` and `scc_app` (remediating SEC-30B-01).
  6. Cuts over all tenant-scoped RLS policies in schema `public` from `app.current_org_id`
     (+ `app.rls_bypass`) to canonical `organization_id = public.app_current_tenant_id()`.
  7. Preserves `public.correlation_links`, `public.audit_logs`, and `0001_v4_baseline` intact.
"""
from __future__ import annotations

from alembic import op

revision = "0002_wp30c_tenant_root_security"
down_revision = "0001_v4_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Create canonical `platform` schema and MockEnv-aligned `platform.tenants` root table
    op.execute("CREATE SCHEMA IF NOT EXISTS platform;")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS platform.tenants (
            id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_key       TEXT NOT NULL UNIQUE,
            name             TEXT NOT NULL,
            status           TEXT NOT NULL DEFAULT 'active',
            default_currency CHAR(3) NOT NULL DEFAULT 'USD',
            created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at       TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """
    )

    # 1:1 identity/lifecycle backfill from existing public.organizations
    op.execute(
        """
        INSERT INTO platform.tenants (id, tenant_key, name, status, default_currency, created_at, updated_at)
        SELECT
            o.id,
            o.code,
            o.name,
            'active',
            LEFT(COALESCE(o.default_currency, 'USD'), 3),
            COALESCE(o.created_at, now()),
            COALESCE(o.created_at, now())
        FROM public.organizations o
        ON CONFLICT (id) DO NOTHING;
        """
    )

    # 2. Fail-closed canonical tenant context reader (`app.current_tenant_id`)
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.app_current_tenant_id()
        RETURNS uuid
        LANGUAGE plpgsql
        STABLE
        AS $$
        DECLARE
            v_raw TEXT;
        BEGIN
            v_raw := NULLIF(btrim(current_setting('app.current_tenant_id', true)), '');
            IF v_raw IS NULL THEN
                RETURN NULL;
            END IF;
            RETURN v_raw::uuid;
        EXCEPTION
            WHEN invalid_text_representation THEN
                RETURN NULL;
        END;
        $$;
        """
    )
    op.execute("REVOKE ALL ON FUNCTION public.app_current_tenant_id() FROM PUBLIC;")
    op.execute("GRANT EXECUTE ON FUNCTION public.app_current_tenant_id() TO scc_app;")

    # 3. Dedicated minimally privileged non-superuser owner role (`scc_tenant_resolver_owner`)
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'scc_tenant_resolver_owner') THEN
                CREATE ROLE scc_tenant_resolver_owner
                    NOLOGIN
                    NOSUPERUSER
                    NOCREATEDB
                    NOCREATEROLE
                    NOINHERIT
                    NOREPLICATION
                    NOBYPASSRLS;
            ELSE
                ALTER ROLE scc_tenant_resolver_owner
                    NOLOGIN
                    NOSUPERUSER
                    NOCREATEDB
                    NOCREATEROLE
                    NOINHERIT
                    NOREPLICATION
                    NOBYPASSRLS;
            END IF;
        END
        $$;
        """
    )

    # Minimal column-level SELECT grants ONLY for scc_tenant_resolver_owner (zero write privileges)
    op.execute("GRANT USAGE ON SCHEMA platform TO scc_tenant_resolver_owner;")
    op.execute("GRANT USAGE ON SCHEMA public TO scc_tenant_resolver_owner;")
    op.execute(
        "GRANT SELECT (id, tenant_key, name, status, default_currency) "
        "ON TABLE platform.tenants TO scc_tenant_resolver_owner;"
    )
    op.execute(
        "GRANT SELECT (id, organization_id, email, full_name, title, role, password_hash, is_active) "
        "ON TABLE public.users TO scc_tenant_resolver_owner;"
    )

    # Narrow read-only RLS policy on public.users for scc_tenant_resolver_owner (preserves NOBYPASSRLS)
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_policies
                WHERE schemaname = 'public'
                  AND tablename = 'users'
                  AND policyname = 'users_tenant_resolver_select_policy'
            ) THEN
                CREATE POLICY users_tenant_resolver_select_policy
                    ON public.users
                    FOR SELECT
                    TO scc_tenant_resolver_owner
                    USING (true);
            END IF;
        END
        $$;
        """
    )

    # 4. Three narrowly scoped SECURITY DEFINER resolver functions (owned by scc_tenant_resolver_owner)
    op.execute(
        """
        CREATE OR REPLACE FUNCTION platform.resolve_login_principal(p_email TEXT)
        RETURNS TABLE (
            user_id          UUID,
            tenant_id        UUID,
            tenant_key       TEXT,
            tenant_name      TEXT,
            tenant_status    TEXT,
            email            TEXT,
            full_name        TEXT,
            title            TEXT,
            role             TEXT,
            password_hash    TEXT,
            is_active        BOOLEAN
        )
        LANGUAGE plpgsql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, platform, public
        AS $$
        BEGIN
            IF p_email IS NULL OR length(btrim(p_email)) = 0 THEN
                RETURN;
            END IF;

            RETURN QUERY
            SELECT
                u.id::uuid                 AS user_id,
                t.id::uuid                 AS tenant_id,
                t.tenant_key::text         AS tenant_key,
                t.name::text               AS tenant_name,
                t.status::text             AS tenant_status,
                u.email::text              AS email,
                u.full_name::text          AS full_name,
                u.title::text              AS title,
                u.role::text               AS role,
                u.password_hash::text      AS password_hash,
                u.is_active::boolean       AS is_active
            FROM public.users u
            INNER JOIN platform.tenants t
                ON t.id = u.organization_id
            WHERE lower(btrim(u.email)) = lower(btrim(p_email))
              AND t.status = 'active'
            LIMIT 1;
        END;
        $$;
        """
    )
    op.execute("ALTER FUNCTION platform.resolve_login_principal(TEXT) OWNER TO scc_tenant_resolver_owner;")
    op.execute("REVOKE ALL ON FUNCTION platform.resolve_login_principal(TEXT) FROM PUBLIC;")
    op.execute("GRANT EXECUTE ON FUNCTION platform.resolve_login_principal(TEXT) TO scc_app;")

    op.execute(
        """
        CREATE OR REPLACE FUNCTION platform.resolve_tenant_for_authenticated_user(
            p_user_id           UUID,
            p_claimed_tenant_id UUID
        )
        RETURNS TABLE (
            tenant_id        UUID,
            tenant_key       TEXT,
            tenant_name      TEXT,
            tenant_status    TEXT,
            default_currency CHAR(3),
            user_role        TEXT
        )
        LANGUAGE plpgsql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, platform, public
        AS $$
        BEGIN
            IF p_user_id IS NULL OR p_claimed_tenant_id IS NULL THEN
                RETURN;
            END IF;

            RETURN QUERY
            SELECT
                t.id::uuid                    AS tenant_id,
                t.tenant_key::text            AS tenant_key,
                t.name::text                  AS tenant_name,
                t.status::text                AS tenant_status,
                t.default_currency::char(3)   AS default_currency,
                u.role::text                  AS user_role
            FROM public.users u
            INNER JOIN platform.tenants t
                ON t.id = u.organization_id
            WHERE u.id = p_user_id
              AND u.organization_id = p_claimed_tenant_id
              AND u.is_active = TRUE
              AND t.status = 'active'
            LIMIT 1;
        END;
        $$;
        """
    )
    op.execute(
        "ALTER FUNCTION platform.resolve_tenant_for_authenticated_user(UUID, UUID) "
        "OWNER TO scc_tenant_resolver_owner;"
    )
    op.execute("REVOKE ALL ON FUNCTION platform.resolve_tenant_for_authenticated_user(UUID, UUID) FROM PUBLIC;")
    op.execute("GRANT EXECUTE ON FUNCTION platform.resolve_tenant_for_authenticated_user(UUID, UUID) TO scc_app;")

    op.execute(
        """
        CREATE OR REPLACE FUNCTION platform.resolve_tenant_for_platform_admin(
            p_actor_user_id    UUID,
            p_target_tenant_id UUID
        )
        RETURNS TABLE (
            tenant_id        UUID,
            tenant_key       TEXT,
            tenant_name      TEXT,
            tenant_status    TEXT,
            default_currency CHAR(3)
        )
        LANGUAGE plpgsql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, platform, public
        AS $$
        BEGIN
            IF p_actor_user_id IS NULL OR p_target_tenant_id IS NULL THEN
                RETURN;
            END IF;

            IF NOT EXISTS (
                SELECT 1
                FROM public.users u
                INNER JOIN platform.tenants ht ON ht.id = u.organization_id
                WHERE u.id = p_actor_user_id
                  AND u.role = 'PLATFORM_ADMIN'
                  AND u.is_active = TRUE
                  AND ht.status = 'active'
            ) THEN
                RETURN;
            END IF;

            RETURN QUERY
            SELECT
                t.id::uuid                  AS tenant_id,
                t.tenant_key::text          AS tenant_key,
                t.name::text                AS tenant_name,
                t.status::text              AS tenant_status,
                t.default_currency::char(3) AS default_currency
            FROM platform.tenants t
            WHERE t.id = p_target_tenant_id
              AND t.status = 'active'
            LIMIT 1;
        END;
        $$;
        """
    )
    op.execute(
        "ALTER FUNCTION platform.resolve_tenant_for_platform_admin(UUID, UUID) "
        "OWNER TO scc_tenant_resolver_owner;"
    )
    op.execute("REVOKE ALL ON FUNCTION platform.resolve_tenant_for_platform_admin(UUID, UUID) FROM PUBLIC;")
    op.execute("GRANT EXECUTE ON FUNCTION platform.resolve_tenant_for_platform_admin(UUID, UUID) TO scc_app;")

    # 5. Enforce Modified Option A privilege restrictions on schema `platform` & `platform.tenants`
    op.execute("REVOKE ALL ON SCHEMA platform FROM PUBLIC;")
    op.execute("REVOKE ALL ON TABLE platform.tenants FROM PUBLIC;")
    op.execute("REVOKE ALL ON TABLE platform.tenants FROM scc_app;")
    op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA platform REVOKE ALL ON TABLES FROM PUBLIC;")
    op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA platform REVOKE ALL ON TABLES FROM scc_app;")
    op.execute("GRANT USAGE ON SCHEMA platform TO scc_app;")

    # 6. Cut over all tenant-scoped RLS policies in schema `public` to `public.app_current_tenant_id()`
    #    (removes `app.rls_bypass` escape hatch and `app.current_org_id` across all 240 RLS tables;
    #    leaves `users_tenant_resolver_select_policy` intact)
    op.execute(
        """
        DO $$
        DECLARE
            pol RECORD;
        BEGIN
            FOR pol IN
                SELECT schemaname, tablename, policyname
                FROM pg_policies
                WHERE schemaname = 'public'
                  AND policyname <> 'users_tenant_resolver_select_policy'
                  AND (
                      COALESCE(qual, '') LIKE '%app.current_org_id%'
                      OR COALESCE(with_check, '') LIKE '%app.current_org_id%'
                  )
                ORDER BY tablename, policyname
            LOOP
                EXECUTE format(
                    'ALTER POLICY %I ON %I.%I USING (organization_id = public.app_current_tenant_id()) WITH CHECK (organization_id = public.app_current_tenant_id())',
                    pol.policyname,
                    pol.schemaname,
                    pol.tablename
                );
            END LOOP;
        END
        $$;
        """
    )


def downgrade() -> None:
    # 1. Restore all public tenant-scoped RLS policies back to 0001_v4_baseline `app.current_org_id`
    op.execute(
        """
        DO $$
        DECLARE
            pol RECORD;
        BEGIN
            FOR pol IN
                SELECT schemaname, tablename, policyname
                FROM pg_policies
                WHERE schemaname = 'public'
                  AND policyname <> 'users_tenant_resolver_select_policy'
                  AND (
                      COALESCE(qual, '') LIKE '%app_current_tenant_id%'
                      OR COALESCE(with_check, '') LIKE '%app_current_tenant_id%'
                  )
                ORDER BY tablename, policyname
            LOOP
                EXECUTE format(
                    'ALTER POLICY %I ON %I.%I USING ((current_setting(''app.rls_bypass'', true) = ''on'') OR (organization_id = NULLIF(current_setting(''app.current_org_id'', true), '''')::uuid)) WITH CHECK ((current_setting(''app.rls_bypass'', true) = ''on'') OR (organization_id = NULLIF(current_setting(''app.current_org_id'', true), '''')::uuid))',
                    pol.policyname,
                    pol.schemaname,
                    pol.tablename
                );
            END LOOP;
        END
        $$;
        """
    )

    # 2. Drop the three tenant-resolver SECURITY DEFINER functions
    op.execute("DROP FUNCTION IF EXISTS platform.resolve_tenant_for_platform_admin(UUID, UUID);")
    op.execute("DROP FUNCTION IF EXISTS platform.resolve_tenant_for_authenticated_user(UUID, UUID);")
    op.execute("DROP FUNCTION IF EXISTS platform.resolve_login_principal(TEXT);")

    # 3. Drop the scoped resolver RLS policy on public.users & revoke role privileges
    op.execute("DROP POLICY IF EXISTS users_tenant_resolver_select_policy ON public.users;")
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'scc_tenant_resolver_owner') THEN
                REVOKE ALL ON TABLE public.users FROM scc_tenant_resolver_owner;
                REVOKE ALL ON TABLE platform.tenants FROM scc_tenant_resolver_owner;
                REVOKE USAGE ON SCHEMA public FROM scc_tenant_resolver_owner;
                REVOKE USAGE ON SCHEMA platform FROM scc_tenant_resolver_owner;
            END IF;
        END
        $$;
        """
    )

    # 4. Drop platform.tenants, schema platform, and public.app_current_tenant_id()
    op.execute("DROP TABLE IF EXISTS platform.tenants;")
    op.execute("REVOKE ALL ON SCHEMA platform FROM scc_app;")
    op.execute("DROP SCHEMA IF EXISTS platform;")
    op.execute("DROP FUNCTION IF EXISTS public.app_current_tenant_id();")
