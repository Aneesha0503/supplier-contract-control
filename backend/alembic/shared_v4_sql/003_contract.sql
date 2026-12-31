-- SCC v4 Source-Side Schema — Wave 3: contract (23 tables)

CREATE TABLE IF NOT EXISTS contract.contracts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    contract_number TEXT NOT NULL,
    title TEXT NOT NULL,
    contract_family TEXT NOT NULL,
    governing_buyer_entity_id UUID NOT NULL,
    primary_supplier_id UUID NOT NULL,
    currency CHAR(3) NOT NULL,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('draft', 'active', 'expired', 'terminated', 'disputed', 'superseded')),
    source_system_key TEXT NOT NULL DEFAULT 'ApexDMS',
    source_record_key TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, contract_number),
    FOREIGN KEY (tenant_id, governing_buyer_entity_id) REFERENCES organisation.legal_entities(tenant_id, id),
    FOREIGN KEY (tenant_id, primary_supplier_id) REFERENCES supplier.suppliers(tenant_id, id)
);
CALL public.app_apply_tenant_rls('contract', 'contracts');

CREATE TABLE IF NOT EXISTS contract.contract_parties (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    contract_id UUID NOT NULL,
    party_type TEXT NOT NULL CHECK (party_type IN ('buyer_legal_entity', 'supplier', 'supplier_legal_entity', 'guarantor', 'agent', 'subcontractor')),
    party_id UUID NOT NULL,
    role TEXT NOT NULL,
    valid_from DATE NOT NULL,
    valid_to DATE NULL,
    CHECK (valid_to IS NULL OR valid_to > valid_from),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, contract_id) REFERENCES contract.contracts(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('contract', 'contract_parties');

CREATE TABLE IF NOT EXISTS contract.contract_versions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    contract_id UUID NOT NULL,
    version_no INTEGER NOT NULL,
    document_version_id UUID NULL,
    signature_status TEXT NOT NULL CHECK (signature_status IN ('draft', 'unsigned', 'pending_signature', 'executed', 'rejected', 'disputed', 'superseded')),
    executed_at TIMESTAMPTZ NULL,
    valid_from DATE NOT NULL,
    valid_to DATE NULL,
    CHECK (valid_to IS NULL OR valid_to > valid_from),
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, contract_id, version_no),
    FOREIGN KEY (tenant_id, contract_id) REFERENCES contract.contracts(tenant_id, id) ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, document_version_id) REFERENCES document.document_assets(tenant_id, id)
);
CALL public.app_apply_tenant_rls('contract', 'contract_versions');

CREATE TABLE IF NOT EXISTS contract.contract_relationships (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    from_contract_id UUID NOT NULL,
    to_contract_id UUID NOT NULL,
    relationship_type TEXT NOT NULL CHECK (relationship_type IN ('parent_child', 'framework_calloff', 'master_sow', 'novation', 'replacement')),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, from_contract_id) REFERENCES contract.contracts(tenant_id, id),
    FOREIGN KEY (tenant_id, to_contract_id) REFERENCES contract.contracts(tenant_id, id)
);
CALL public.app_apply_tenant_rls('contract', 'contract_relationships');

CREATE TABLE IF NOT EXISTS contract.contract_scopes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    contract_version_id UUID NOT NULL,
    scope_type TEXT NOT NULL CHECK (scope_type IN ('site', 'legal_entity', 'business_unit', 'category', 'program', 'region', 'country')),
    scope_id UUID NOT NULL,
    inclusion_mode TEXT NOT NULL DEFAULT 'include' CHECK (inclusion_mode IN ('include', 'exclude')),
    valid_from DATE NOT NULL,
    valid_to DATE NULL,
    CHECK (valid_to IS NULL OR valid_to > valid_from),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, contract_version_id) REFERENCES contract.contract_versions(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('contract', 'contract_scopes');

CREATE TABLE IF NOT EXISTS contract.contract_lines (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    contract_version_id UUID NOT NULL,
    line_no INTEGER NOT NULL,
    line_type TEXT NOT NULL CHECK (line_type IN ('goods', 'service', 'hybrid_deliverable', 'milestone', 'subscription', 'capacity')),
    goods_item_id UUID NULL,
    service_item_id UUID NULL,
    description TEXT NOT NULL,
    uom_code TEXT NOT NULL,
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, contract_version_id, line_no),
    FOREIGN KEY (tenant_id, contract_version_id) REFERENCES contract.contract_versions(tenant_id, id) ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, goods_item_id) REFERENCES commercial.goods_catalog_items(tenant_id, id),
    FOREIGN KEY (tenant_id, service_item_id) REFERENCES commercial.service_catalog_items(tenant_id, id),
    FOREIGN KEY (tenant_id, uom_code) REFERENCES commercial.units_of_measure(tenant_id, uom_code)
);
CALL public.app_apply_tenant_rls('contract', 'contract_lines');

CREATE TABLE IF NOT EXISTS contract.contract_line_scopes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    contract_line_id UUID NOT NULL,
    scope_type TEXT NOT NULL,
    scope_id UUID NOT NULL,
    valid_from DATE NOT NULL,
    valid_to DATE NULL,
    CHECK (valid_to IS NULL OR valid_to > valid_from),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, contract_line_id) REFERENCES contract.contract_lines(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('contract', 'contract_line_scopes');

CREATE TABLE IF NOT EXISTS contract.contract_pricing_terms (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    contract_line_id UUID NOT NULL,
    pricing_method TEXT NOT NULL CHECK (pricing_method IN ('fixed', 'unit', 'tiered', 'indexed', 'cost_plus', 'milestone', 'rate_card')),
    currency CHAR(3) NOT NULL,
    unit_amount NUMERIC(18, 4) NULL,
    formula_ref TEXT NULL,
    valid_from DATE NOT NULL,
    valid_to DATE NULL,
    CHECK (valid_to IS NULL OR valid_to > valid_from),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, contract_line_id) REFERENCES contract.contract_lines(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('contract', 'contract_pricing_terms');

CREATE TABLE IF NOT EXISTS contract.contract_price_components (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    pricing_term_id UUID NOT NULL,
    component_type TEXT NOT NULL,
    basis TEXT NOT NULL,
    rate NUMERIC(12, 6) NOT NULL,
    cap_floor JSONB NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, pricing_term_id) REFERENCES contract.contract_pricing_terms(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('contract', 'contract_price_components');

CREATE TABLE IF NOT EXISTS contract.contract_delivery_terms (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    contract_version_id UUID NOT NULL,
    incoterm TEXT NOT NULL,
    delivery_point TEXT NOT NULL,
    lead_time_days INTEGER NOT NULL CHECK (lead_time_days >= 0),
    valid_from DATE NOT NULL,
    valid_to DATE NULL,
    CHECK (valid_to IS NULL OR valid_to > valid_from),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, contract_version_id) REFERENCES contract.contract_versions(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('contract', 'contract_delivery_terms');

CREATE TABLE IF NOT EXISTS contract.contract_service_terms (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    contract_line_id UUID NOT NULL,
    service_metric TEXT NOT NULL,
    target_value TEXT NOT NULL,
    measurement_window TEXT NOT NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, contract_line_id) REFERENCES contract.contract_lines(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('contract', 'contract_service_terms');

CREATE TABLE IF NOT EXISTS contract.contract_quality_terms (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    contract_line_id UUID NOT NULL,
    quality_requirement TEXT NOT NULL,
    acceptance_rule TEXT NOT NULL,
    severity TEXT NOT NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, contract_line_id) REFERENCES contract.contract_lines(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('contract', 'contract_quality_terms');

CREATE TABLE IF NOT EXISTS contract.contract_warranty_terms (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    contract_line_id UUID NOT NULL,
    warranty_type TEXT NOT NULL,
    duration_months INTEGER NOT NULL CHECK (duration_months > 0),
    trigger_event TEXT NOT NULL,
    remedy TEXT NOT NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, contract_line_id) REFERENCES contract.contract_lines(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('contract', 'contract_warranty_terms');

CREATE TABLE IF NOT EXISTS contract.contract_payment_terms (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    contract_version_id UUID NOT NULL,
    trigger_type TEXT NOT NULL,
    net_days INTEGER NOT NULL CHECK (net_days >= 0),
    retainage_pct NUMERIC(5, 2) NOT NULL DEFAULT 0.00,
    early_pay_discount_pct NUMERIC(5, 2) NOT NULL DEFAULT 0.00,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, contract_version_id) REFERENCES contract.contract_versions(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('contract', 'contract_payment_terms');

CREATE TABLE IF NOT EXISTS contract.contract_obligation_refs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    contract_version_id UUID NOT NULL,
    clause_id UUID NULL,
    obligation_key TEXT NOT NULL,
    authority_status TEXT NOT NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, contract_version_id) REFERENCES contract.contract_versions(tenant_id, id) ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, clause_id) REFERENCES document.extracted_clauses(tenant_id, id)
);
CALL public.app_apply_tenant_rls('contract', 'contract_obligation_refs');

CREATE TABLE IF NOT EXISTS contract.contract_amendments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    contract_id UUID NOT NULL,
    amendment_number TEXT NOT NULL,
    amendment_type TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('draft_unsigned', 'pending_approval', 'executed', 'rejected', 'disputed', 'superseded')),
    proposed_effective_date DATE NOT NULL,
    executed_at TIMESTAMPTZ NULL,
    document_version_id UUID NULL,
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, contract_id, amendment_number),
    FOREIGN KEY (tenant_id, contract_id) REFERENCES contract.contracts(tenant_id, id) ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, document_version_id) REFERENCES document.document_assets(tenant_id, id)
);
CALL public.app_apply_tenant_rls('contract', 'contract_amendments');

CREATE TABLE IF NOT EXISTS contract.amendment_parties (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    amendment_id UUID NOT NULL,
    party_id UUID NOT NULL,
    role TEXT NOT NULL,
    signatory_name TEXT NOT NULL,
    signature_status TEXT NOT NULL,
    signed_at TIMESTAMPTZ NULL,
    is_authorized_signatory BOOLEAN NOT NULL DEFAULT true,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, amendment_id) REFERENCES contract.contract_amendments(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('contract', 'amendment_parties');

CREATE TABLE IF NOT EXISTS contract.amendment_changes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    amendment_id UUID NOT NULL,
    target_type TEXT NOT NULL,
    target_id UUID NULL,
    operation TEXT NOT NULL CHECK (operation IN ('add', 'replace', 'remove')),
    before_value JSONB NULL,
    after_value JSONB NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, amendment_id) REFERENCES contract.contract_amendments(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('contract', 'amendment_changes');

CREATE TABLE IF NOT EXISTS contract.amendment_approvals (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    amendment_id UUID NOT NULL,
    approval_stage TEXT NOT NULL,
    approver_scope TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('approved', 'rejected', 'pending', 'delegated')),
    decided_at TIMESTAMPTZ NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, amendment_id) REFERENCES contract.contract_amendments(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('contract', 'amendment_approvals');

CREATE TABLE IF NOT EXISTS contract.contract_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    contract_id UUID NOT NULL,
    event_type TEXT NOT NULL,
    actor TEXT NOT NULL,
    occurred_at TIMESTAMPTZ NOT NULL,
    source_ref TEXT NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, contract_id) REFERENCES contract.contracts(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('contract', 'contract_events');
CALL public.app_make_append_only('contract', 'contract_events');

CREATE TABLE IF NOT EXISTS contract.contract_obligations_snapshots (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    contract_id UUID NOT NULL,
    as_of_date DATE NOT NULL,
    resolution_hash TEXT NOT NULL,
    included_versions JSONB NOT NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, contract_id) REFERENCES contract.contracts(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('contract', 'contract_obligations_snapshots');

CREATE TABLE IF NOT EXISTS contract.contract_renewal_options (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    contract_version_id UUID NOT NULL,
    option_type TEXT NOT NULL,
    notice_period_days INTEGER NOT NULL,
    exercise_from DATE NOT NULL,
    exercise_to DATE NOT NULL,
    CHECK (exercise_to > exercise_from),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, contract_version_id) REFERENCES contract.contract_versions(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('contract', 'contract_renewal_options');

CREATE TABLE IF NOT EXISTS contract.contract_disputes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    contract_id UUID NOT NULL,
    amendment_id UUID NULL,
    dispute_type TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    resolution TEXT NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, contract_id) REFERENCES contract.contracts(tenant_id, id) ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, amendment_id) REFERENCES contract.contract_amendments(tenant_id, id)
);
CALL public.app_apply_tenant_rls('contract', 'contract_disputes');
