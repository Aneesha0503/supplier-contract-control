-- SCC v4 Source-Side Schema — Wave 5: finance (14), trade (8), risk (9), communication (7) = 38 tables

-- ============================================================================
-- DOMAIN: finance (14 tables)
-- ============================================================================

CREATE TABLE IF NOT EXISTS finance.invoices (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    invoice_no TEXT NOT NULL,
    supplier_legal_entity_id UUID NOT NULL,
    buyer_entity_id UUID NOT NULL,
    currency CHAR(3) NOT NULL,
    invoice_date DATE NOT NULL,
    due_date DATE NOT NULL,
    subtotal_amount NUMERIC(20, 2) NOT NULL,
    tax_amount NUMERIC(20, 2) NOT NULL DEFAULT 0.00,
    total_amount NUMERIC(20, 2) NOT NULL,
    status TEXT NOT NULL DEFAULT 'posted' CHECK (status IN ('draft', 'received', 'posted', 'on_hold', 'approved', 'partially_paid', 'paid', 'disputed', 'cancelled')),
    source_system_key TEXT NOT NULL DEFAULT 'ApexERP',
    source_record_key TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, invoice_no),
    FOREIGN KEY (tenant_id, supplier_legal_entity_id) REFERENCES supplier.supplier_legal_entities(tenant_id, id),
    FOREIGN KEY (tenant_id, buyer_entity_id) REFERENCES organisation.legal_entities(tenant_id, id)
);
CALL public.app_apply_tenant_rls('finance', 'invoices');

CREATE TABLE IF NOT EXISTS finance.invoice_lines (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    invoice_id UUID NOT NULL,
    po_line_id UUID NULL,
    line_no INTEGER NOT NULL,
    line_type TEXT NOT NULL,
    description TEXT NOT NULL,
    quantity NUMERIC(18, 4) NOT NULL,
    unit_price NUMERIC(18, 4) NOT NULL,
    net_amount NUMERIC(20, 2) NOT NULL,
    service_period_from DATE NULL,
    service_period_to DATE NULL,
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, invoice_id, line_no),
    FOREIGN KEY (tenant_id, invoice_id) REFERENCES finance.invoices(tenant_id, id) ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, po_line_id) REFERENCES procurement.purchase_order_lines(tenant_id, id)
);
CALL public.app_apply_tenant_rls('finance', 'invoice_lines');

CREATE TABLE IF NOT EXISTS finance.invoice_tax_lines (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    invoice_line_id UUID NOT NULL,
    jurisdiction TEXT NOT NULL,
    tax_code TEXT NOT NULL,
    rate NUMERIC(9, 6) NOT NULL,
    amount NUMERIC(20, 2) NOT NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, invoice_line_id) REFERENCES finance.invoice_lines(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('finance', 'invoice_tax_lines');

CREATE TABLE IF NOT EXISTS finance.invoice_holds (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    invoice_id UUID NOT NULL,
    hold_code TEXT NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    source_ref TEXT NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, invoice_id) REFERENCES finance.invoices(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('finance', 'invoice_holds');

CREATE TABLE IF NOT EXISTS finance.credit_debit_notes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    supplier_id UUID NOT NULL,
    note_type TEXT NOT NULL CHECK (note_type IN ('credit_note', 'debit_note')),
    note_no TEXT NOT NULL,
    currency CHAR(3) NOT NULL,
    total_amount NUMERIC(20, 2) NOT NULL,
    issue_date DATE NOT NULL,
    status TEXT NOT NULL DEFAULT 'issued',
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, note_no),
    FOREIGN KEY (tenant_id, supplier_id) REFERENCES supplier.suppliers(tenant_id, id)
);
CALL public.app_apply_tenant_rls('finance', 'credit_debit_notes');

CREATE TABLE IF NOT EXISTS finance.credit_debit_note_lines (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    note_id UUID NOT NULL,
    invoice_line_id UUID NULL,
    po_line_id UUID NULL,
    amount NUMERIC(20, 2) NOT NULL,
    reason TEXT NOT NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, note_id) REFERENCES finance.credit_debit_notes(tenant_id, id) ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, invoice_line_id) REFERENCES finance.invoice_lines(tenant_id, id),
    FOREIGN KEY (tenant_id, po_line_id) REFERENCES procurement.purchase_order_lines(tenant_id, id)
);
CALL public.app_apply_tenant_rls('finance', 'credit_debit_note_lines');

CREATE TABLE IF NOT EXISTS finance.credit_entitlements (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    entitlement_no TEXT NOT NULL,
    contract_id UUID NULL,
    supplier_id UUID NOT NULL,
    currency CHAR(3) NOT NULL,
    amount_basis NUMERIC(20, 2) NOT NULL,
    due_date DATE NOT NULL,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'requested', 'partially_applied', 'applied', 'overdue', 'disputed')),
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, entitlement_no),
    FOREIGN KEY (tenant_id, contract_id) REFERENCES contract.contracts(tenant_id, id),
    FOREIGN KEY (tenant_id, supplier_id) REFERENCES supplier.suppliers(tenant_id, id)
);
CALL public.app_apply_tenant_rls('finance', 'credit_entitlements');

CREATE TABLE IF NOT EXISTS finance.credit_recovery_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    entitlement_id UUID NOT NULL,
    event_type TEXT NOT NULL CHECK (event_type IN ('requested', 'issued', 'received', 'posted', 'accepted', 'applied', 'overdue')),
    event_at TIMESTAMPTZ NOT NULL,
    amount NUMERIC(20, 2) NOT NULL,
    source_ref TEXT NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, entitlement_id) REFERENCES finance.credit_entitlements(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('finance', 'credit_recovery_events');
CALL public.app_make_append_only('finance', 'credit_recovery_events');

CREATE TABLE IF NOT EXISTS finance.credit_note_applications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    note_line_id UUID NOT NULL,
    invoice_id UUID NOT NULL,
    applied_amount NUMERIC(20, 2) NOT NULL CHECK (applied_amount > 0),
    applied_at TIMESTAMPTZ NOT NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, note_line_id) REFERENCES finance.credit_debit_note_lines(tenant_id, id),
    FOREIGN KEY (tenant_id, invoice_id) REFERENCES finance.invoices(tenant_id, id)
);
CALL public.app_apply_tenant_rls('finance', 'credit_note_applications');

CREATE TABLE IF NOT EXISTS finance.payments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    invoice_id UUID NOT NULL,
    payment_ref TEXT NOT NULL,
    paid_amount NUMERIC(20, 2) NOT NULL CHECK (paid_amount > 0),
    currency CHAR(3) NOT NULL,
    paid_at TIMESTAMPTZ NOT NULL,
    status TEXT NOT NULL DEFAULT 'settled',
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, payment_ref),
    FOREIGN KEY (tenant_id, invoice_id) REFERENCES finance.invoices(tenant_id, id)
);
CALL public.app_apply_tenant_rls('finance', 'payments');

CREATE TABLE IF NOT EXISTS finance.fx_rate_sets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    provider TEXT NOT NULL,
    rate_type TEXT NOT NULL,
    base_currency CHAR(3) NOT NULL,
    quote_currency CHAR(3) NOT NULL,
    fixing_date DATE NOT NULL,
    version_no INTEGER NOT NULL DEFAULT 1,
    rate NUMERIC(18, 6) NOT NULL CHECK (rate > 0),
    published_at TIMESTAMPTZ NOT NULL,
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, provider, rate_type, base_currency, quote_currency, fixing_date, version_no)
);
CALL public.app_apply_tenant_rls('finance', 'fx_rate_sets');

CREATE TABLE IF NOT EXISTS finance.fx_calculations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    fx_rate_id UUID NOT NULL,
    source_amount NUMERIC(20, 4) NOT NULL,
    converted_amount NUMERIC(20, 4) NOT NULL,
    rounding_policy TEXT NOT NULL DEFAULT 'ROUND_HALF_UP',
    formula TEXT NOT NULL,
    invoice_line_id UUID NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, fx_rate_id) REFERENCES finance.fx_rate_sets(tenant_id, id),
    FOREIGN KEY (tenant_id, invoice_line_id) REFERENCES finance.invoice_lines(tenant_id, id)
);
CALL public.app_apply_tenant_rls('finance', 'fx_calculations');

CREATE TABLE IF NOT EXISTS finance.financial_adjustments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    adjustment_no TEXT NOT NULL,
    invoice_id UUID NULL,
    adjustment_type TEXT NOT NULL,
    amount NUMERIC(20, 2) NOT NULL,
    currency CHAR(3) NOT NULL,
    approval_status TEXT NOT NULL DEFAULT 'pending',
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, adjustment_no),
    FOREIGN KEY (tenant_id, invoice_id) REFERENCES finance.invoices(tenant_id, id)
);
CALL public.app_apply_tenant_rls('finance', 'financial_adjustments');

CREATE TABLE IF NOT EXISTS finance.cost_allocations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    invoice_line_id UUID NOT NULL,
    cost_centre_id UUID NOT NULL,
    site_id UUID NOT NULL,
    amount NUMERIC(20, 2) NOT NULL,
    currency CHAR(3) NOT NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, invoice_line_id) REFERENCES finance.invoice_lines(tenant_id, id) ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, cost_centre_id) REFERENCES organisation.cost_centres(tenant_id, id),
    FOREIGN KEY (tenant_id, site_id) REFERENCES organisation.sites(tenant_id, id)
);
CALL public.app_apply_tenant_rls('finance', 'cost_allocations');

-- ============================================================================
-- DOMAIN: trade (8 tables)
-- ============================================================================

CREATE TABLE IF NOT EXISTS trade.trade_rule_sources (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    source_name TEXT NOT NULL,
    jurisdiction TEXT NOT NULL,
    version TEXT NOT NULL,
    published_at TIMESTAMPTZ NOT NULL,
    valid_from DATE NOT NULL,
    valid_to DATE NULL,
    CHECK (valid_to IS NULL OR valid_to > valid_from),
    UNIQUE (tenant_id, id)
);
CALL public.app_apply_tenant_rls('trade', 'trade_rule_sources');

CREATE TABLE IF NOT EXISTS trade.trade_classifications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    code_system TEXT NOT NULL,
    code TEXT NOT NULL,
    jurisdiction TEXT NOT NULL,
    description TEXT NOT NULL,
    valid_from DATE NOT NULL,
    valid_to DATE NULL,
    CHECK (valid_to IS NULL OR valid_to > valid_from),
    UNIQUE (tenant_id, id)
);
CALL public.app_apply_tenant_rls('trade', 'trade_classifications');

CREATE TABLE IF NOT EXISTS trade.origin_determinations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    item_id UUID NOT NULL,
    supplier_site_id UUID NOT NULL,
    origin_country CHAR(2) NOT NULL,
    determination_method TEXT NOT NULL,
    valid_from DATE NOT NULL,
    valid_to DATE NULL,
    CHECK (valid_to IS NULL OR valid_to > valid_from),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, item_id) REFERENCES commercial.goods_catalog_items(tenant_id, id),
    FOREIGN KEY (tenant_id, supplier_site_id) REFERENCES supplier.supplier_sites(tenant_id, id)
);
CALL public.app_apply_tenant_rls('trade', 'origin_determinations');

CREATE TABLE IF NOT EXISTS trade.tariff_measures (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    jurisdiction TEXT NOT NULL,
    classification_id UUID NOT NULL,
    rule_source_id UUID NULL,
    origin_country CHAR(2) NOT NULL,
    destination_country CHAR(2) NOT NULL,
    duty_rate NUMERIC(9, 6) NOT NULL CHECK (duty_rate >= 0),
    valid_from DATE NOT NULL,
    valid_to DATE NULL,
    CHECK (valid_to IS NULL OR valid_to > valid_from),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, classification_id) REFERENCES trade.trade_classifications(tenant_id, id),
    FOREIGN KEY (tenant_id, rule_source_id) REFERENCES trade.trade_rule_sources(tenant_id, id)
);
CALL public.app_apply_tenant_rls('trade', 'tariff_measures');

CREATE TABLE IF NOT EXISTS trade.trade_entries (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    entry_no TEXT NOT NULL,
    importer_entity_id UUID NOT NULL,
    jurisdiction TEXT NOT NULL,
    entry_date DATE NOT NULL,
    status TEXT NOT NULL DEFAULT 'cleared',
    source_system_key TEXT NOT NULL DEFAULT 'MockTradeFeed',
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, entry_no),
    FOREIGN KEY (tenant_id, importer_entity_id) REFERENCES organisation.legal_entities(tenant_id, id)
);
CALL public.app_apply_tenant_rls('trade', 'trade_entries');

CREATE TABLE IF NOT EXISTS trade.customs_valuations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    trade_entry_id UUID NULL,
    shipment_ref TEXT NOT NULL,
    valuation_basis TEXT NOT NULL,
    declared_value NUMERIC(20, 2) NOT NULL,
    currency CHAR(3) NOT NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, trade_entry_id) REFERENCES trade.trade_entries(tenant_id, id)
);
CALL public.app_apply_tenant_rls('trade', 'customs_valuations');

CREATE TABLE IF NOT EXISTS trade.trade_cost_components (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    trade_entry_id UUID NOT NULL,
    component_type TEXT NOT NULL,
    basis TEXT NOT NULL,
    rate NUMERIC(9, 6) NOT NULL,
    amount NUMERIC(20, 2) NOT NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, trade_entry_id) REFERENCES trade.trade_entries(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('trade', 'trade_cost_components');

CREATE TABLE IF NOT EXISTS trade.trade_assessments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    invoice_line_id UUID NOT NULL,
    tariff_measure_id UUID NOT NULL,
    expected_amount NUMERIC(20, 2) NOT NULL,
    charged_amount NUMERIC(20, 2) NOT NULL,
    currency CHAR(3) NOT NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, invoice_line_id) REFERENCES finance.invoice_lines(tenant_id, id),
    FOREIGN KEY (tenant_id, tariff_measure_id) REFERENCES trade.tariff_measures(tenant_id, id)
);
CALL public.app_apply_tenant_rls('trade', 'trade_assessments');

-- ============================================================================
-- DOMAIN: risk (9 tables — external sanctions/watchlist & ownership feeds)
-- ============================================================================

CREATE TABLE IF NOT EXISTS risk.screening_sources (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    provider TEXT NOT NULL,
    list_type TEXT NOT NULL,
    jurisdiction TEXT NOT NULL,
    version TEXT NOT NULL,
    published_at TIMESTAMPTZ NOT NULL,
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, provider, list_type, version)
);
CALL public.app_apply_tenant_rls('risk', 'screening_sources');

CREATE TABLE IF NOT EXISTS risk.screening_subjects (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    subject_type TEXT NOT NULL CHECK (subject_type IN ('supplier', 'supplier_legal_entity', 'director', 'beneficial_owner')),
    subject_id UUID NULL,
    subject_name TEXT NOT NULL,
    identifiers JSONB NOT NULL DEFAULT '{}'::jsonb,
    jurisdiction CHAR(2) NULL,
    UNIQUE (tenant_id, id)
);
CALL public.app_apply_tenant_rls('risk', 'screening_subjects');

CREATE TABLE IF NOT EXISTS risk.screening_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    subject_id UUID NOT NULL,
    screening_source_id UUID NOT NULL,
    run_at TIMESTAMPTZ NOT NULL,
    status TEXT NOT NULL DEFAULT 'completed',
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, subject_id) REFERENCES risk.screening_subjects(tenant_id, id),
    FOREIGN KEY (tenant_id, screening_source_id) REFERENCES risk.screening_sources(tenant_id, id)
);
CALL public.app_apply_tenant_rls('risk', 'screening_runs');

CREATE TABLE IF NOT EXISTS risk.screening_matches (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    screening_run_id UUID NOT NULL,
    matched_record_ref TEXT NOT NULL,
    match_score NUMERIC(5, 4) NOT NULL,
    match_basis TEXT NOT NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, screening_run_id) REFERENCES risk.screening_runs(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('risk', 'screening_matches');

CREATE TABLE IF NOT EXISTS risk.screening_reviews (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    screening_match_id UUID NOT NULL,
    disposition TEXT NOT NULL CHECK (disposition IN ('pending_review', 'true_match', 'false_positive', 'escalated')),
    rationale TEXT NULL,
    reviewer_id TEXT NULL,
    decided_at TIMESTAMPTZ NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, screening_match_id) REFERENCES risk.screening_matches(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('risk', 'screening_reviews');

CREATE TABLE IF NOT EXISTS risk.beneficial_ownership_links (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    subject_id UUID NOT NULL,
    owner_subject_id UUID NOT NULL,
    ownership_pct NUMERIC(5, 2) NOT NULL CHECK (ownership_pct > 0 AND ownership_pct <= 100),
    source_ref TEXT NOT NULL,
    valid_from DATE NOT NULL,
    valid_to DATE NULL,
    CHECK (valid_to IS NULL OR valid_to > valid_from),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, subject_id) REFERENCES risk.screening_subjects(tenant_id, id),
    FOREIGN KEY (tenant_id, owner_subject_id) REFERENCES risk.screening_subjects(tenant_id, id)
);
CALL public.app_apply_tenant_rls('risk', 'beneficial_ownership_links');

CREATE TABLE IF NOT EXISTS risk.risk_assessments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    subject_type TEXT NOT NULL,
    subject_id UUID NOT NULL,
    risk_domain TEXT NOT NULL,
    assessment_version TEXT NOT NULL,
    result TEXT NOT NULL,
    UNIQUE (tenant_id, id)
);
CALL public.app_apply_tenant_rls('risk', 'risk_assessments');

CREATE TABLE IF NOT EXISTS risk.risk_indicators (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    risk_assessment_id UUID NOT NULL,
    indicator_type TEXT NOT NULL,
    severity TEXT NOT NULL,
    evidence_ref TEXT NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, risk_assessment_id) REFERENCES risk.risk_assessments(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('risk', 'risk_indicators');

CREATE TABLE IF NOT EXISTS risk.risk_exposures (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    risk_indicator_id UUID NOT NULL,
    exposure_type TEXT NOT NULL,
    exposure_id UUID NOT NULL,
    amount NUMERIC(20, 2) NULL,
    currency CHAR(3) NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, risk_indicator_id) REFERENCES risk.risk_indicators(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('risk', 'risk_exposures');

-- ============================================================================
-- DOMAIN: communication (7 tables — ApexMail threads/messages/attachments)
-- ============================================================================

CREATE TABLE IF NOT EXISTS communication.communication_channels (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    channel_key TEXT NOT NULL,
    channel_type TEXT NOT NULL CHECK (channel_type IN ('email', 'portal', 'edi', 'api')),
    status TEXT NOT NULL DEFAULT 'active',
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, channel_key)
);
CALL public.app_apply_tenant_rls('communication', 'communication_channels');

CREATE TABLE IF NOT EXISTS communication.communication_threads (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    supplier_id UUID NOT NULL,
    external_thread_key TEXT NOT NULL,
    channel_type TEXT NOT NULL,
    subject TEXT NOT NULL,
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, external_thread_key),
    FOREIGN KEY (tenant_id, supplier_id) REFERENCES supplier.suppliers(tenant_id, id)
);
CALL public.app_apply_tenant_rls('communication', 'communication_threads');

CREATE TABLE IF NOT EXISTS communication.communication_messages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    thread_id UUID NOT NULL,
    direction TEXT NOT NULL CHECK (direction IN ('inbound', 'outbound')),
    message_key TEXT NOT NULL,
    sent_received_at TIMESTAMPTZ NOT NULL,
    sender TEXT NOT NULL,
    recipients TEXT[] NOT NULL,
    body_ref TEXT NULL,
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, message_key),
    FOREIGN KEY (tenant_id, thread_id) REFERENCES communication.communication_threads(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('communication', 'communication_messages');

CREATE TABLE IF NOT EXISTS communication.message_attachments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    message_id UUID NOT NULL,
    document_version_id UUID NOT NULL,
    attachment_role TEXT NOT NULL DEFAULT 'supporting',
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, message_id) REFERENCES communication.communication_messages(tenant_id, id) ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, document_version_id) REFERENCES document.document_assets(tenant_id, id)
);
CALL public.app_apply_tenant_rls('communication', 'message_attachments');

CREATE TABLE IF NOT EXISTS communication.communication_templates (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    template_key TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    locale TEXT NOT NULL DEFAULT 'en-US',
    approval_status TEXT NOT NULL DEFAULT 'approved',
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, template_key, version, locale)
);
CALL public.app_apply_tenant_rls('communication', 'communication_templates');

CREATE TABLE IF NOT EXISTS communication.communication_delivery_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    message_id UUID NOT NULL,
    event_type TEXT NOT NULL CHECK (event_type IN ('sent', 'delivered', 'bounced', 'read', 'acknowledged')),
    occurred_at TIMESTAMPTZ NOT NULL,
    provider_ref TEXT NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, message_id) REFERENCES communication.communication_messages(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('communication', 'communication_delivery_events');

CREATE TABLE IF NOT EXISTS communication.communication_consents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    supplier_contact_id UUID NOT NULL,
    channel TEXT NOT NULL,
    purpose TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'opted_in',
    valid_from DATE NOT NULL,
    valid_to DATE NULL,
    CHECK (valid_to IS NULL OR valid_to > valid_from),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, supplier_contact_id) REFERENCES supplier.supplier_contacts(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('communication', 'communication_consents');
