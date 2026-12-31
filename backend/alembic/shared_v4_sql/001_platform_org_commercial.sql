-- SCC v4 Source-Side Schema — Wave 1: platform (12), organisation (11), commercial (10) = 33 tables

-- ============================================================================
-- DOMAIN: platform (12 tables)
-- ============================================================================

CREATE TABLE IF NOT EXISTS platform.tenants (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_key TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'suspended', 'archived')),
    residency_policy_id UUID NULL,
    default_currency CHAR(3) NOT NULL DEFAULT 'USD',
    default_language TEXT NOT NULL DEFAULT 'en-US',
    hq_timezone TEXT NOT NULL DEFAULT 'America/Detroit',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS platform.tenant_regions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    region_code TEXT NOT NULL,
    purpose TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, region_code, purpose)
);
CALL public.app_apply_tenant_rls('platform', 'tenant_regions');

CREATE TABLE IF NOT EXISTS platform.users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    external_subject TEXT NOT NULL,
    email TEXT NOT NULL,
    display_name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, external_subject)
);
CALL public.app_apply_tenant_rls('platform', 'users');

CREATE TABLE IF NOT EXISTS platform.groups (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    group_key TEXT NOT NULL,
    name TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, group_key)
);
CALL public.app_apply_tenant_rls('platform', 'groups');

CREATE TABLE IF NOT EXISTS platform.roles (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    role_key TEXT NOT NULL,
    name TEXT NOT NULL,
    scope_type TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, role_key)
);
CALL public.app_apply_tenant_rls('platform', 'roles');

CREATE TABLE IF NOT EXISTS platform.permissions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    permission_key TEXT NOT NULL UNIQUE,
    resource TEXT NOT NULL,
    action TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS platform.group_memberships (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    user_id UUID NOT NULL,
    group_id UUID NOT NULL,
    valid_from TIMESTAMPTZ NOT NULL,
    valid_to TIMESTAMPTZ NULL,
    CHECK (valid_to IS NULL OR valid_to > valid_from),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, user_id) REFERENCES platform.users(tenant_id, id) ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, group_id) REFERENCES platform.groups(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('platform', 'group_memberships');

CREATE TABLE IF NOT EXISTS platform.role_bindings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    principal_type TEXT NOT NULL CHECK (principal_type IN ('user', 'group', 'service_account')),
    principal_id UUID NOT NULL,
    role_id UUID NOT NULL,
    scope_type TEXT NOT NULL,
    scope_id UUID NULL,
    valid_from TIMESTAMPTZ NOT NULL DEFAULT now(),
    valid_to TIMESTAMPTZ NULL,
    CHECK (valid_to IS NULL OR valid_to > valid_from),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, role_id) REFERENCES platform.roles(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('platform', 'role_bindings');

CREATE TABLE IF NOT EXISTS platform.service_accounts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    account_key TEXT NOT NULL,
    credential_ref TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, account_key)
);
CALL public.app_apply_tenant_rls('platform', 'service_accounts');

CREATE TABLE IF NOT EXISTS platform.audit_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    resource_type TEXT NOT NULL,
    resource_id TEXT NULL,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    correlation_id TEXT NULL,
    details JSONB NOT NULL DEFAULT '{}'::jsonb,
    UNIQUE (tenant_id, id)
);
CALL public.app_apply_tenant_rls('platform', 'audit_events');
CALL public.app_make_append_only('platform', 'audit_events');

CREATE TABLE IF NOT EXISTS platform.retention_policies (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    record_class TEXT NOT NULL,
    retention_days INTEGER NOT NULL CHECK (retention_days > 0),
    legal_hold_rule TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, record_class)
);
CALL public.app_apply_tenant_rls('platform', 'retention_policies');

CREATE TABLE IF NOT EXISTS platform.legal_holds (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    scope_type TEXT NOT NULL,
    scope_id UUID NOT NULL,
    reason TEXT NOT NULL,
    valid_from TIMESTAMPTZ NOT NULL,
    valid_to TIMESTAMPTZ NULL,
    CHECK (valid_to IS NULL OR valid_to > valid_from),
    UNIQUE (tenant_id, id)
);
CALL public.app_apply_tenant_rls('platform', 'legal_holds');

-- ============================================================================
-- DOMAIN: organisation (11 tables)
-- ============================================================================

CREATE TABLE IF NOT EXISTS organisation.organisations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    parent_id UUID NULL,
    org_code TEXT NOT NULL,
    organisation_type TEXT NOT NULL,
    name TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, org_code),
    FOREIGN KEY (tenant_id, parent_id) REFERENCES organisation.organisations(tenant_id, id)
);
CALL public.app_apply_tenant_rls('organisation', 'organisations');

CREATE TABLE IF NOT EXISTS organisation.legal_entities (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    organisation_id UUID NOT NULL,
    entity_code TEXT NOT NULL,
    legal_name TEXT NOT NULL,
    registration_country CHAR(2) NOT NULL,
    registration_no TEXT NOT NULL,
    functional_currency CHAR(3) NOT NULL,
    is_buyer BOOLEAN NOT NULL DEFAULT true,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, entity_code),
    FOREIGN KEY (tenant_id, organisation_id) REFERENCES organisation.organisations(tenant_id, id)
);
CALL public.app_apply_tenant_rls('organisation', 'legal_entities');

CREATE TABLE IF NOT EXISTS organisation.business_units (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    legal_entity_id UUID NOT NULL,
    parent_id UUID NULL,
    code TEXT NOT NULL,
    name TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, code),
    FOREIGN KEY (tenant_id, legal_entity_id) REFERENCES organisation.legal_entities(tenant_id, id),
    FOREIGN KEY (tenant_id, parent_id) REFERENCES organisation.business_units(tenant_id, id)
);
CALL public.app_apply_tenant_rls('organisation', 'business_units');

CREATE TABLE IF NOT EXISTS organisation.geographies (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    parent_id UUID NULL,
    geography_type TEXT NOT NULL CHECK (geography_type IN ('global', 'region', 'country', 'state', 'city')),
    iso_code TEXT NOT NULL,
    name TEXT NOT NULL,
    timezone TEXT NOT NULL,
    default_currency CHAR(3) NULL,
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, geography_type, iso_code),
    FOREIGN KEY (tenant_id, parent_id) REFERENCES organisation.geographies(tenant_id, id)
);
CALL public.app_apply_tenant_rls('organisation', 'geographies');

CREATE TABLE IF NOT EXISTS organisation.sites (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    legal_entity_id UUID NOT NULL,
    geography_id UUID NOT NULL,
    site_code TEXT NOT NULL,
    name TEXT NOT NULL,
    site_type TEXT NOT NULL CHECK (site_type IN ('plant', 'assembly', 'warehouse', 'rd_center', 'service_center', 'corporate_office', 'project_site')),
    timezone TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, site_code),
    FOREIGN KEY (tenant_id, legal_entity_id) REFERENCES organisation.legal_entities(tenant_id, id),
    FOREIGN KEY (tenant_id, geography_id) REFERENCES organisation.geographies(tenant_id, id)
);
CALL public.app_apply_tenant_rls('organisation', 'sites');

CREATE TABLE IF NOT EXISTS organisation.site_addresses (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    site_id UUID NOT NULL,
    address_type TEXT NOT NULL,
    address_fields JSONB NOT NULL,
    valid_from DATE NOT NULL,
    valid_to DATE NULL,
    CHECK (valid_to IS NULL OR valid_to > valid_from),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, site_id) REFERENCES organisation.sites(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('organisation', 'site_addresses');

CREATE TABLE IF NOT EXISTS organisation.site_relationships (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    from_site_id UUID NOT NULL,
    to_site_id UUID NOT NULL,
    relationship_type TEXT NOT NULL,
    valid_from DATE NOT NULL,
    valid_to DATE NULL,
    CHECK (valid_to IS NULL OR valid_to > valid_from),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, from_site_id) REFERENCES organisation.sites(tenant_id, id),
    FOREIGN KEY (tenant_id, to_site_id) REFERENCES organisation.sites(tenant_id, id)
);
CALL public.app_apply_tenant_rls('organisation', 'site_relationships');

CREATE TABLE IF NOT EXISTS organisation.site_calendars (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    site_id UUID NOT NULL,
    calendar_code TEXT NOT NULL,
    timezone TEXT NOT NULL,
    working_days INTEGER[] NOT NULL DEFAULT ARRAY[1,2,3,4,5],
    holidays JSONB NOT NULL DEFAULT '[]'::jsonb,
    valid_from DATE NOT NULL,
    valid_to DATE NULL,
    CHECK (valid_to IS NULL OR valid_to > valid_from),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, site_id) REFERENCES organisation.sites(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('organisation', 'site_calendars');

CREATE TABLE IF NOT EXISTS organisation.cost_centres (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    legal_entity_id UUID NOT NULL,
    code TEXT NOT NULL,
    name TEXT NOT NULL,
    valid_from DATE NOT NULL,
    valid_to DATE NULL,
    CHECK (valid_to IS NULL OR valid_to > valid_from),
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, code),
    FOREIGN KEY (tenant_id, legal_entity_id) REFERENCES organisation.legal_entities(tenant_id, id)
);
CALL public.app_apply_tenant_rls('organisation', 'cost_centres');

CREATE TABLE IF NOT EXISTS organisation.procurement_categories (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    parent_id UUID NULL,
    category_code TEXT NOT NULL,
    category_type TEXT NOT NULL,
    name TEXT NOT NULL,
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, category_code),
    FOREIGN KEY (tenant_id, parent_id) REFERENCES organisation.procurement_categories(tenant_id, id)
);
CALL public.app_apply_tenant_rls('organisation', 'procurement_categories');

CREATE TABLE IF NOT EXISTS organisation.organisation_site_assignments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    organisation_id UUID NOT NULL,
    site_id UUID NOT NULL,
    assignment_type TEXT NOT NULL,
    valid_from DATE NOT NULL,
    valid_to DATE NULL,
    CHECK (valid_to IS NULL OR valid_to > valid_from),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, organisation_id) REFERENCES organisation.organisations(tenant_id, id),
    FOREIGN KEY (tenant_id, site_id) REFERENCES organisation.sites(tenant_id, id)
);
CALL public.app_apply_tenant_rls('organisation', 'organisation_site_assignments');

-- ============================================================================
-- DOMAIN: commercial (10 tables)
-- ============================================================================

CREATE TABLE IF NOT EXISTS commercial.units_of_measure (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    uom_code TEXT NOT NULL,
    dimension TEXT NOT NULL,
    precision INTEGER NOT NULL DEFAULT 2,
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, uom_code)
);
CALL public.app_apply_tenant_rls('commercial', 'units_of_measure');

CREATE TABLE IF NOT EXISTS commercial.uom_conversions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    from_uom TEXT NOT NULL,
    to_uom TEXT NOT NULL,
    factor NUMERIC(18, 6) NOT NULL CHECK (factor > 0),
    valid_from DATE NOT NULL,
    valid_to DATE NULL,
    CHECK (valid_to IS NULL OR valid_to > valid_from),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, from_uom) REFERENCES commercial.units_of_measure(tenant_id, uom_code),
    FOREIGN KEY (tenant_id, to_uom) REFERENCES commercial.units_of_measure(tenant_id, uom_code)
);
CALL public.app_apply_tenant_rls('commercial', 'uom_conversions');

CREATE TABLE IF NOT EXISTS commercial.commodities (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    parent_id UUID NULL,
    commodity_code TEXT NOT NULL,
    name TEXT NOT NULL,
    risk_class TEXT NOT NULL DEFAULT 'standard',
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, commodity_code),
    FOREIGN KEY (tenant_id, parent_id) REFERENCES commercial.commodities(tenant_id, id)
);
CALL public.app_apply_tenant_rls('commercial', 'commodities');

CREATE TABLE IF NOT EXISTS commercial.goods_catalog_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    item_code TEXT NOT NULL,
    description TEXT NOT NULL,
    commodity_id UUID NOT NULL,
    base_uom TEXT NOT NULL,
    hs_code_default TEXT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, item_code),
    FOREIGN KEY (tenant_id, commodity_id) REFERENCES commercial.commodities(tenant_id, id),
    FOREIGN KEY (tenant_id, base_uom) REFERENCES commercial.units_of_measure(tenant_id, uom_code)
);
CALL public.app_apply_tenant_rls('commercial', 'goods_catalog_items');

CREATE TABLE IF NOT EXISTS commercial.service_catalog_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    service_code TEXT NOT NULL,
    description TEXT NOT NULL,
    service_family TEXT NOT NULL,
    unit_of_measure TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, service_code),
    FOREIGN KEY (tenant_id, unit_of_measure) REFERENCES commercial.units_of_measure(tenant_id, uom_code)
);
CALL public.app_apply_tenant_rls('commercial', 'service_catalog_items');

CREATE TABLE IF NOT EXISTS commercial.product_programs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    program_code TEXT NOT NULL,
    name TEXT NOT NULL,
    vehicle_platform TEXT NOT NULL,
    lifecycle_stage TEXT NOT NULL,
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, program_code)
);
CALL public.app_apply_tenant_rls('commercial', 'product_programs');

CREATE TABLE IF NOT EXISTS commercial.part_supplier_qualifications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    supplier_site_id UUID NOT NULL,
    item_id UUID NOT NULL,
    program_id UUID NULL,
    qualification_status TEXT NOT NULL,
    valid_from DATE NOT NULL,
    valid_to DATE NULL,
    CHECK (valid_to IS NULL OR valid_to > valid_from),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, item_id) REFERENCES commercial.goods_catalog_items(tenant_id, id),
    FOREIGN KEY (tenant_id, program_id) REFERENCES commercial.product_programs(tenant_id, id)
);
CALL public.app_apply_tenant_rls('commercial', 'part_supplier_qualifications');

CREATE TABLE IF NOT EXISTS commercial.commercial_schedules (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    contract_line_id UUID NOT NULL,
    schedule_type TEXT NOT NULL,
    quantity_value NUMERIC(18, 4) NULL,
    monetary_value NUMERIC(20, 2) NULL,
    currency CHAR(3) NULL,
    period_from DATE NOT NULL,
    period_to DATE NOT NULL,
    CHECK (period_to > period_from),
    UNIQUE (tenant_id, id)
);
CALL public.app_apply_tenant_rls('commercial', 'commercial_schedules');

CREATE TABLE IF NOT EXISTS commercial.indexation_rules (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    pricing_term_id UUID NOT NULL,
    index_key TEXT NOT NULL,
    formula TEXT NOT NULL,
    reset_frequency TEXT NOT NULL,
    UNIQUE (tenant_id, id)
);
CALL public.app_apply_tenant_rls('commercial', 'indexation_rules');

CREATE TABLE IF NOT EXISTS commercial.rebate_programs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    contract_id UUID NOT NULL,
    rebate_type TEXT NOT NULL,
    threshold_amount NUMERIC(20, 2) NOT NULL,
    rate NUMERIC(9, 6) NOT NULL,
    currency CHAR(3) NOT NULL,
    calculation_basis TEXT NOT NULL,
    period_from DATE NOT NULL,
    period_to DATE NOT NULL,
    CHECK (period_to > period_from),
    UNIQUE (tenant_id, id)
);
CALL public.app_apply_tenant_rls('commercial', 'rebate_programs');
