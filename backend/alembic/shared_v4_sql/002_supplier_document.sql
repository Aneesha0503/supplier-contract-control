-- SCC v4 Source-Side Schema — Wave 2: supplier (15), document (9) = 24 tables

-- ============================================================================
-- DOMAIN: supplier (15 tables)
-- ============================================================================

CREATE TABLE IF NOT EXISTS supplier.suppliers (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    supplier_number TEXT NOT NULL,
    legal_name TEXT NOT NULL,
    parent_supplier_id UUID NULL,
    lifecycle_status TEXT NOT NULL DEFAULT 'active' CHECK (lifecycle_status IN ('active', 'onboarding', 'probation', 'suspended', 'inactive')),
    source_system_key TEXT NULL,
    source_record_key TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, supplier_number),
    FOREIGN KEY (tenant_id, parent_supplier_id) REFERENCES supplier.suppliers(tenant_id, id)
);
CALL public.app_apply_tenant_rls('supplier', 'suppliers');

CREATE TABLE IF NOT EXISTS supplier.supplier_legal_entities (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    supplier_id UUID NOT NULL,
    entity_code TEXT NOT NULL,
    legal_name TEXT NOT NULL,
    country_code CHAR(2) NOT NULL,
    registration_id TEXT NOT NULL,
    tax_id_token TEXT NULL,
    incorporation_date DATE NULL,
    source_system_key TEXT NULL,
    source_record_key TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, entity_code),
    FOREIGN KEY (tenant_id, supplier_id) REFERENCES supplier.suppliers(tenant_id, id)
);
CALL public.app_apply_tenant_rls('supplier', 'supplier_legal_entities');

CREATE TABLE IF NOT EXISTS supplier.supplier_sites (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    supplier_legal_entity_id UUID NOT NULL,
    site_code TEXT NOT NULL,
    name TEXT NOT NULL,
    site_type TEXT NOT NULL CHECK (site_type IN ('manufacturing', 'service', 'sales', 'logistics', 'remittance', 'registered')),
    geography_id UUID NOT NULL,
    timezone TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, site_code),
    FOREIGN KEY (tenant_id, supplier_legal_entity_id) REFERENCES supplier.supplier_legal_entities(tenant_id, id),
    FOREIGN KEY (tenant_id, geography_id) REFERENCES organisation.geographies(tenant_id, id)
);
CALL public.app_apply_tenant_rls('supplier', 'supplier_sites');

CREATE TABLE IF NOT EXISTS supplier.supplier_addresses (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    supplier_site_id UUID NOT NULL,
    address_type TEXT NOT NULL,
    address_fields JSONB NOT NULL,
    valid_from DATE NOT NULL,
    valid_to DATE NULL,
    CHECK (valid_to IS NULL OR valid_to > valid_from),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, supplier_site_id) REFERENCES supplier.supplier_sites(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('supplier', 'supplier_addresses');

CREATE TABLE IF NOT EXISTS supplier.supplier_contacts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    supplier_id UUID NOT NULL,
    contact_role TEXT NOT NULL,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL,
    communication_preference TEXT NOT NULL DEFAULT 'email',
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, supplier_id) REFERENCES supplier.suppliers(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('supplier', 'supplier_contacts');

CREATE TABLE IF NOT EXISTS supplier.supplier_categories (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    category_code TEXT NOT NULL,
    category_family TEXT NOT NULL,
    name TEXT NOT NULL,
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, category_code)
);
CALL public.app_apply_tenant_rls('supplier', 'supplier_categories');

CREATE TABLE IF NOT EXISTS supplier.supplier_category_assignments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    supplier_id UUID NOT NULL,
    category_id UUID NOT NULL,
    valid_from DATE NOT NULL,
    valid_to DATE NULL,
    source TEXT NOT NULL DEFAULT 'mdm',
    CHECK (valid_to IS NULL OR valid_to > valid_from),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, supplier_id) REFERENCES supplier.suppliers(tenant_id, id) ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, category_id) REFERENCES supplier.supplier_categories(tenant_id, id)
);
CALL public.app_apply_tenant_rls('supplier', 'supplier_category_assignments');

CREATE TABLE IF NOT EXISTS supplier.supplier_capabilities (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    supplier_id UUID NOT NULL,
    capability_type TEXT NOT NULL,
    capability_code TEXT NOT NULL,
    evidence_document_id UUID NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, supplier_id) REFERENCES supplier.suppliers(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('supplier', 'supplier_capabilities');

CREATE TABLE IF NOT EXISTS supplier.supplier_relationships (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    from_supplier_id UUID NOT NULL,
    to_supplier_id UUID NOT NULL,
    relationship_type TEXT NOT NULL CHECK (relationship_type IN ('parent_subsidiary', 'jv', 'distributor', 'agent', 'subcontractor', 'related_party')),
    valid_from DATE NOT NULL,
    valid_to DATE NULL,
    CHECK (valid_to IS NULL OR valid_to > valid_from),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, from_supplier_id) REFERENCES supplier.suppliers(tenant_id, id),
    FOREIGN KEY (tenant_id, to_supplier_id) REFERENCES supplier.suppliers(tenant_id, id)
);
CALL public.app_apply_tenant_rls('supplier', 'supplier_relationships');

CREATE TABLE IF NOT EXISTS supplier.supplier_buyer_relationships (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    supplier_id UUID NOT NULL,
    buyer_legal_entity_id UUID NOT NULL,
    business_unit_id UUID NULL,
    relationship_status TEXT NOT NULL DEFAULT 'active',
    valid_from DATE NOT NULL,
    valid_to DATE NULL,
    CHECK (valid_to IS NULL OR valid_to > valid_from),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, supplier_id) REFERENCES supplier.suppliers(tenant_id, id),
    FOREIGN KEY (tenant_id, buyer_legal_entity_id) REFERENCES organisation.legal_entities(tenant_id, id),
    FOREIGN KEY (tenant_id, business_unit_id) REFERENCES organisation.business_units(tenant_id, id)
);
CALL public.app_apply_tenant_rls('supplier', 'supplier_buyer_relationships');

CREATE TABLE IF NOT EXISTS supplier.supplier_site_approvals (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    supplier_site_id UUID NOT NULL,
    buyer_legal_entity_id UUID NOT NULL,
    category_id UUID NOT NULL,
    approval_status TEXT NOT NULL CHECK (approval_status IN ('approved', 'conditional', 'suspended', 'expired', 'revoked')),
    valid_from DATE NOT NULL,
    valid_to DATE NULL,
    CHECK (valid_to IS NULL OR valid_to > valid_from),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, supplier_site_id) REFERENCES supplier.supplier_sites(tenant_id, id),
    FOREIGN KEY (tenant_id, buyer_legal_entity_id) REFERENCES organisation.legal_entities(tenant_id, id),
    FOREIGN KEY (tenant_id, category_id) REFERENCES supplier.supplier_categories(tenant_id, id)
);
CALL public.app_apply_tenant_rls('supplier', 'supplier_site_approvals');

CREATE TABLE IF NOT EXISTS supplier.supplier_certifications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    supplier_id UUID NOT NULL,
    supplier_site_id UUID NULL,
    certification_type TEXT NOT NULL,
    certificate_no TEXT NOT NULL,
    issuer TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'expired', 'revoked', 'suspended')),
    valid_from DATE NOT NULL,
    valid_to DATE NOT NULL,
    CHECK (valid_to > valid_from),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, supplier_id) REFERENCES supplier.suppliers(tenant_id, id),
    FOREIGN KEY (tenant_id, supplier_site_id) REFERENCES supplier.supplier_sites(tenant_id, id)
);
CALL public.app_apply_tenant_rls('supplier', 'supplier_certifications');

CREATE TABLE IF NOT EXISTS supplier.supplier_risk_profiles (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    supplier_id UUID NOT NULL,
    risk_domain TEXT NOT NULL,
    assessment_status TEXT NOT NULL,
    risk_tier TEXT NOT NULL CHECK (risk_tier IN ('low', 'medium', 'high', 'critical')),
    assessed_at TIMESTAMPTZ NOT NULL,
    source_system_key TEXT NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, supplier_id) REFERENCES supplier.suppliers(tenant_id, id)
);
CALL public.app_apply_tenant_rls('supplier', 'supplier_risk_profiles');

CREATE TABLE IF NOT EXISTS supplier.supplier_status_history (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    supplier_id UUID NOT NULL,
    from_status TEXT NULL,
    to_status TEXT NOT NULL,
    reason TEXT NOT NULL,
    effective_at TIMESTAMPTZ NOT NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, supplier_id) REFERENCES supplier.suppliers(tenant_id, id)
);
CALL public.app_apply_tenant_rls('supplier', 'supplier_status_history');
CALL public.app_make_append_only('supplier', 'supplier_status_history');

CREATE TABLE IF NOT EXISTS supplier.supplier_financial_profiles (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    supplier_legal_entity_id UUID NOT NULL,
    currency CHAR(3) NOT NULL,
    payment_terms_ref TEXT NOT NULL,
    verification_status TEXT NOT NULL DEFAULT 'verified',
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, supplier_legal_entity_id) REFERENCES supplier.supplier_legal_entities(tenant_id, id)
);
CALL public.app_apply_tenant_rls('supplier', 'supplier_financial_profiles');

-- ============================================================================
-- DOMAIN: document (9 tables)
-- ============================================================================

CREATE TABLE IF NOT EXISTS document.document_assets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    logical_document_key TEXT NOT NULL,
    version_key TEXT NOT NULL,
    version_no INTEGER NOT NULL DEFAULT 1,
    title TEXT NOT NULL,
    storage_ref TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    media_type TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'en',
    authority_status TEXT NOT NULL DEFAULT 'authoritative' CHECK (authority_status IN ('draft', 'unsigned', 'authoritative', 'superseded', 'disputed')),
    issue_date DATE NULL,
    source_system_key TEXT NOT NULL DEFAULT 'ApexDMS',
    source_record_key TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, logical_document_key, version_key)
);
CALL public.app_apply_tenant_rls('document', 'document_assets');

CREATE TABLE IF NOT EXISTS document.document_relations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    from_document_id UUID NOT NULL,
    to_document_id UUID NOT NULL,
    relation_type TEXT NOT NULL CHECK (relation_type IN ('supersedes', 'amends', 'incorporates', 'references', 'attachment')),
    valid_from DATE NOT NULL,
    valid_to DATE NULL,
    CHECK (valid_to IS NULL OR valid_to > valid_from),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, from_document_id) REFERENCES document.document_assets(tenant_id, id),
    FOREIGN KEY (tenant_id, to_document_id) REFERENCES document.document_assets(tenant_id, id)
);
CALL public.app_apply_tenant_rls('document', 'document_relations');

CREATE TABLE IF NOT EXISTS document.document_extraction_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    document_version_id UUID NOT NULL,
    run_no INTEGER NOT NULL,
    parser_version TEXT NOT NULL,
    model_version TEXT NULL,
    output_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, document_version_id) REFERENCES document.document_assets(tenant_id, id)
);
CALL public.app_apply_tenant_rls('document', 'document_extraction_runs');

CREATE TABLE IF NOT EXISTS document.document_sections (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    extraction_run_id UUID NOT NULL,
    section_path TEXT NOT NULL,
    page_range TEXT NOT NULL,
    text_hash TEXT NOT NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, extraction_run_id) REFERENCES document.document_extraction_runs(tenant_id, id)
);
CALL public.app_apply_tenant_rls('document', 'document_sections');

CREATE TABLE IF NOT EXISTS document.document_classifications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    document_version_id UUID NOT NULL,
    classification TEXT NOT NULL,
    language TEXT NOT NULL,
    sensitivity TEXT NOT NULL DEFAULT 'internal',
    confidence NUMERIC(5, 4) NOT NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, document_version_id) REFERENCES document.document_assets(tenant_id, id)
);
CALL public.app_apply_tenant_rls('document', 'document_classifications');

CREATE TABLE IF NOT EXISTS document.extracted_facts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    extraction_run_id UUID NOT NULL,
    fact_type TEXT NOT NULL,
    value JSONB NOT NULL,
    confidence NUMERIC(5, 4) NOT NULL,
    evidence_span TEXT NULL,
    review_status TEXT NOT NULL DEFAULT 'unreviewed',
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, extraction_run_id) REFERENCES document.document_extraction_runs(tenant_id, id)
);
CALL public.app_apply_tenant_rls('document', 'extracted_facts');

CREATE TABLE IF NOT EXISTS document.extracted_clauses (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    document_version_id UUID NOT NULL,
    clause_ref TEXT NOT NULL,
    clause_type TEXT NOT NULL,
    text TEXT NOT NULL,
    page_range TEXT NOT NULL,
    review_status TEXT NOT NULL DEFAULT 'unreviewed',
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, document_version_id) REFERENCES document.document_assets(tenant_id, id)
);
CALL public.app_apply_tenant_rls('document', 'extracted_clauses');

CREATE TABLE IF NOT EXISTS document.document_access_policies (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    document_id UUID NOT NULL,
    classification TEXT NOT NULL,
    access_scope TEXT NOT NULL,
    retention_policy_id UUID NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, document_id) REFERENCES document.document_assets(tenant_id, id),
    FOREIGN KEY (tenant_id, retention_policy_id) REFERENCES platform.retention_policies(tenant_id, id)
);
CALL public.app_apply_tenant_rls('document', 'document_access_policies');

CREATE TABLE IF NOT EXISTS document.document_processing_issues (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    document_version_id UUID NOT NULL,
    issue_type TEXT NOT NULL,
    severity TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, document_version_id) REFERENCES document.document_assets(tenant_id, id)
);
CALL public.app_apply_tenant_rls('document', 'document_processing_issues');
