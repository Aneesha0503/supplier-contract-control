"""WP-30C Stage C1 (Wave 3C) — Idempotent Historical Data Backfill Into 13 Shared Schemas.

Revision ID: 0005_wp30c_c1_shared_backfill
Revises: 0004_wp30c_c1_shared_fks_rls
Create Date: 2026-12-30

Authorized under Product Owner GATE-30C-06C1:
  - Idempotently copies existing SCC historical records from `public.*` into the canonical
    MockEnv shared schemas (`platform.tenants`, `platform.users`, `organisation.organisations`,
    `organisation.geographies`, `organisation.legal_entities`, `organisation.sites`,
    `supplier.suppliers`, `contract.contracts`, `contract.contract_versions`) preserving
    exact UUIDs, tenant relationships, and temporal dates.
  - Preserves ALL existing `public.*` tables untouched (`ODD-03` coexistence) and never
    modifies `public.correlation_links` or `public.audit_logs`.
"""
from __future__ import annotations

from alembic import op

revision = "0005_wp30c_c1_shared_backfill"
down_revision = "0004_wp30c_c1_shared_fks_rls"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Sync hq_timezone on platform.tenants from public.organizations
    op.execute(
        """
        UPDATE platform.tenants t
        SET hq_timezone = COALESCE(NULLIF(o.default_timezone, ''), 'America/Detroit')
        FROM public.organizations o
        WHERE t.id = o.id;
        """
    )

    # 2. Backfill platform.users from public.users (preserving exact UUIDs & tenant_id)
    op.execute(
        """
        INSERT INTO platform.users (id, tenant_id, external_subject, email, display_name, status, created_at)
        SELECT
            u.id,
            u.organization_id,
            u.email,
            u.email,
            u.full_name,
            CASE WHEN u.is_active THEN 'active' ELSE 'inactive' END,
            COALESCE(u.created_at, now())
        FROM public.users u
        INNER JOIN platform.tenants t ON t.id = u.organization_id
        ON CONFLICT (id) DO NOTHING;
        """
    )

    # 3. Backfill organisation.organisations (1:1 root enterprise org per tenant)
    op.execute(
        """
        INSERT INTO organisation.organisations (id, tenant_id, org_code, organisation_type, name, created_at)
        SELECT
            o.id,
            o.id,
            o.code,
            'enterprise',
            o.name,
            COALESCE(o.created_at, now())
        FROM public.organizations o
        INNER JOIN platform.tenants t ON t.id = o.id
        ON CONFLICT (id) DO NOTHING;
        """
    )

    # 4. Backfill default organisation.geographies per tenant (required FK parent for organisation.sites)
    op.execute(
        """
        INSERT INTO organisation.geographies (id, tenant_id, geography_type, iso_code, name, timezone)
        SELECT
            o.id,
            o.id,
            'country',
            'US',
            'United States (Default)',
            COALESCE(NULLIF(o.default_timezone, ''), 'America/Detroit')
        FROM public.organizations o
        INNER JOIN platform.tenants t ON t.id = o.id
        ON CONFLICT (id) DO NOTHING;
        """
    )

    # 5. Backfill organisation.legal_entities from public.legal_entities
    op.execute(
        """
        INSERT INTO organisation.legal_entities (
            id, tenant_id, organisation_id, entity_code, legal_name,
            registration_country, registration_no, functional_currency, created_at
        )
        SELECT
            le.id,
            le.organization_id,
            le.organization_id,
            le.code,
            le.name,
            LEFT(UPPER(COALESCE(NULLIF(le.country, ''), 'US')), 2),
            COALESCE(NULLIF(le.tax_registration, ''), le.code),
            LEFT(UPPER(COALESCE(NULLIF(le.functional_currency, ''), 'USD')), 3),
            COALESCE(le.created_at, now())
        FROM public.legal_entities le
        INNER JOIN organisation.organisations oo
            ON oo.tenant_id = le.organization_id AND oo.id = le.organization_id
        ON CONFLICT (id) DO NOTHING;
        """
    )

    # 6. Backfill organisation.sites from public.plants
    op.execute(
        """
        INSERT INTO organisation.sites (
            id, tenant_id, legal_entity_id, geography_id, site_code, name, site_type, timezone, created_at
        )
        SELECT
            p.id,
            p.organization_id,
            p.legal_entity_id,
            p.organization_id,
            p.code,
            p.name,
            'plant',
            COALESCE(NULLIF(p.timezone, ''), 'America/Detroit'),
            COALESCE(p.created_at, now())
        FROM public.plants p
        INNER JOIN organisation.legal_entities le
            ON le.tenant_id = p.organization_id AND le.id = p.legal_entity_id
        ON CONFLICT (id) DO NOTHING;
        """
    )

    # 7. Backfill supplier.suppliers from public.suppliers
    op.execute(
        """
        INSERT INTO supplier.suppliers (
            id, tenant_id, supplier_number, legal_name, lifecycle_status, created_at
        )
        SELECT
            s.id,
            s.organization_id,
            s.code,
            s.legal_name,
            LOWER(COALESCE(NULLIF(s.status, ''), 'active')),
            COALESCE(s.created_at, now())
        FROM public.suppliers s
        INNER JOIN platform.tenants t ON t.id = s.organization_id
        ON CONFLICT (id) DO NOTHING;
        """
    )

    # 8. Backfill contract.contracts from public.contracts
    op.execute(
        """
        INSERT INTO contract.contracts (
            id, tenant_id, contract_number, title, contract_family,
            governing_buyer_entity_id, primary_supplier_id, currency, status, created_at
        )
        SELECT
            c.id,
            c.organization_id,
            c.contract_number,
            c.title,
            LOWER(COALESCE(NULLIF(c.contract_type, ''), 'master_supply')),
            COALESCE(
                c.legal_entity_id,
                (SELECT le.id FROM organisation.legal_entities le WHERE le.tenant_id = c.organization_id LIMIT 1)
            ),
            c.supplier_id,
            LEFT(UPPER(COALESCE(NULLIF(c.currency, ''), 'USD')), 3),
            LOWER(COALESCE(NULLIF(c.status, ''), 'active')),
            COALESCE(c.created_at, now())
        FROM public.contracts c
        INNER JOIN supplier.suppliers ss
            ON ss.tenant_id = c.organization_id AND ss.id = c.supplier_id
        WHERE COALESCE(
            c.legal_entity_id,
            (SELECT le.id FROM organisation.legal_entities le WHERE le.tenant_id = c.organization_id LIMIT 1)
        ) IS NOT NULL
        ON CONFLICT (id) DO NOTHING;
        """
    )

    # 9. Backfill contract.contract_versions from public.contract_versions
    op.execute(
        """
        INSERT INTO contract.contract_versions (
            id, tenant_id, contract_id, version_no, signature_status, executed_at, valid_from, valid_to
        )
        SELECT
            cv.id,
            cv.organization_id,
            cv.contract_id,
            COALESCE(cv.sequence_number, 1),
            CASE
                WHEN LOWER(COALESCE(cv.status, '')) LIKE '%draft%' THEN 'draft'
                WHEN LOWER(COALESCE(cv.status, '')) LIKE '%unsigned%' THEN 'unsigned'
                WHEN LOWER(COALESCE(cv.status, '')) LIKE '%pending%' THEN 'pending_signature'
                WHEN LOWER(COALESCE(cv.status, '')) LIKE '%reject%' THEN 'rejected'
                WHEN LOWER(COALESCE(cv.status, '')) LIKE '%disput%' THEN 'disputed'
                WHEN LOWER(COALESCE(cv.status, '')) LIKE '%supersed%' THEN 'superseded'
                ELSE 'executed'
            END,
            cv.executed_at,
            COALESCE(cv.effective_from, CURRENT_DATE),
            CASE
                WHEN cv.effective_to IS NOT NULL AND cv.effective_to > COALESCE(cv.effective_from, CURRENT_DATE)
                THEN cv.effective_to
                ELSE NULL
            END
        FROM public.contract_versions cv
        INNER JOIN contract.contracts cc
            ON cc.tenant_id = cv.organization_id AND cc.id = cv.contract_id
        ON CONFLICT (id) DO NOTHING;
        """
    )


def downgrade() -> None:
    # Delete only backfilled rows in reverse FK order (leaves all public.* source rows 100% intact!)
    op.execute("DELETE FROM contract.contract_versions WHERE id IN (SELECT id FROM public.contract_versions);")
    op.execute("DELETE FROM contract.contracts WHERE id IN (SELECT id FROM public.contracts);")
    op.execute("DELETE FROM supplier.suppliers WHERE id IN (SELECT id FROM public.suppliers);")
    op.execute("DELETE FROM organisation.sites WHERE id IN (SELECT id FROM public.plants);")
    op.execute("DELETE FROM organisation.legal_entities WHERE id IN (SELECT id FROM public.legal_entities);")
    op.execute("DELETE FROM organisation.geographies WHERE id IN (SELECT id FROM public.organizations);")
    op.execute("DELETE FROM organisation.organisations WHERE id IN (SELECT id FROM public.organizations);")
    op.execute("DELETE FROM platform.users WHERE id IN (SELECT id FROM public.users);")
