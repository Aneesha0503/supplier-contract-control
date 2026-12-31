"""WP-30C Stage C1 Step 0 — Resolver SECURITY DEFINER search_path Hardening.

Revision ID: 0002b_wp30c_resolver_path
Revises: 0002_wp30c_tenant_root_security
Create Date: 2026-12-30

Authorized under Product Owner GATE-30C-06C1 (Step 0):
  - Tightens all three `platform.resolve_*` SECURITY DEFINER functions from
    `search_path = pg_catalog, platform, public` to exact approved contract
    `search_path = pg_catalog, platform`.
  - Preserves function signatures, `scc_tenant_resolver_owner` ownership,
    restricted EXECUTE grants, and deployed migrations `0001` and `0002` untouched.
"""
from __future__ import annotations

from alembic import op

revision = "0002b_wp30c_resolver_path"
down_revision = "0002_wp30c_tenant_root_security"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER FUNCTION platform.resolve_login_principal(TEXT) "
        "SET search_path = pg_catalog, platform;"
    )
    op.execute(
        "ALTER FUNCTION platform.resolve_tenant_for_authenticated_user(UUID, UUID) "
        "SET search_path = pg_catalog, platform;"
    )
    op.execute(
        "ALTER FUNCTION platform.resolve_tenant_for_platform_admin(UUID, UUID) "
        "SET search_path = pg_catalog, platform;"
    )


def downgrade() -> None:
    op.execute(
        "ALTER FUNCTION platform.resolve_login_principal(TEXT) "
        "SET search_path = pg_catalog, platform, public;"
    )
    op.execute(
        "ALTER FUNCTION platform.resolve_tenant_for_authenticated_user(UUID, UUID) "
        "SET search_path = pg_catalog, platform, public;"
    )
    op.execute(
        "ALTER FUNCTION platform.resolve_tenant_for_platform_admin(UUID, UUID) "
        "SET search_path = pg_catalog, platform, public;"
    )
