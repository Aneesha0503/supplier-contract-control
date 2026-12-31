-- SCC v4 Source-Side Schema — Wave 4: procurement (11), quality (11), maintenance (9) = 31 tables

-- ============================================================================
-- DOMAIN: procurement (11 tables)
-- ============================================================================

CREATE TABLE IF NOT EXISTS procurement.purchase_requisitions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    pr_number TEXT NOT NULL,
    buyer_entity_id UUID NOT NULL,
    requester_scope TEXT NOT NULL,
    currency CHAR(3) NOT NULL,
    status TEXT NOT NULL DEFAULT 'approved',
    source_system_key TEXT NOT NULL DEFAULT 'ApexERP',
    source_record_key TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, pr_number),
    FOREIGN KEY (tenant_id, buyer_entity_id) REFERENCES organisation.legal_entities(tenant_id, id)
);
CALL public.app_apply_tenant_rls('procurement', 'purchase_requisitions');

CREATE TABLE IF NOT EXISTS procurement.purchase_orders (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    po_number TEXT NOT NULL,
    contract_id UUID NULL,
    buyer_entity_id UUID NOT NULL,
    supplier_legal_entity_id UUID NOT NULL,
    currency CHAR(3) NOT NULL,
    order_date DATE NOT NULL,
    status TEXT NOT NULL DEFAULT 'issued' CHECK (status IN ('draft', 'issued', 'partially_received', 'received', 'closed', 'cancelled')),
    source_system_key TEXT NOT NULL DEFAULT 'ApexERP',
    source_record_key TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, po_number),
    FOREIGN KEY (tenant_id, contract_id) REFERENCES contract.contracts(tenant_id, id),
    FOREIGN KEY (tenant_id, buyer_entity_id) REFERENCES organisation.legal_entities(tenant_id, id),
    FOREIGN KEY (tenant_id, supplier_legal_entity_id) REFERENCES supplier.supplier_legal_entities(tenant_id, id)
);
CALL public.app_apply_tenant_rls('procurement', 'purchase_orders');

CREATE TABLE IF NOT EXISTS procurement.purchase_order_lines (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    purchase_order_id UUID NOT NULL,
    contract_line_id UUID NULL,
    line_no INTEGER NOT NULL,
    line_type TEXT NOT NULL CHECK (line_type IN ('goods', 'service', 'hybrid_deliverable', 'milestone', 'subscription', 'capacity')),
    goods_item_id UUID NULL,
    service_item_id UUID NULL,
    description TEXT NOT NULL,
    quantity NUMERIC(18, 4) NOT NULL CHECK (quantity > 0),
    uom_code TEXT NOT NULL,
    unit_price NUMERIC(18, 4) NOT NULL CHECK (unit_price >= 0),
    line_total NUMERIC(20, 2) NOT NULL,
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, purchase_order_id, line_no),
    FOREIGN KEY (tenant_id, purchase_order_id) REFERENCES procurement.purchase_orders(tenant_id, id) ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, contract_line_id) REFERENCES contract.contract_lines(tenant_id, id),
    FOREIGN KEY (tenant_id, goods_item_id) REFERENCES commercial.goods_catalog_items(tenant_id, id),
    FOREIGN KEY (tenant_id, service_item_id) REFERENCES commercial.service_catalog_items(tenant_id, id)
);
CALL public.app_apply_tenant_rls('procurement', 'purchase_order_lines');

CREATE TABLE IF NOT EXISTS procurement.purchase_order_schedules (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    po_line_id UUID NOT NULL,
    schedule_no INTEGER NOT NULL,
    site_id UUID NOT NULL,
    due_date DATE NOT NULL,
    quantity NUMERIC(18, 4) NOT NULL CHECK (quantity > 0),
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, po_line_id, schedule_no),
    FOREIGN KEY (tenant_id, po_line_id) REFERENCES procurement.purchase_order_lines(tenant_id, id) ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, site_id) REFERENCES organisation.sites(tenant_id, id)
);
CALL public.app_apply_tenant_rls('procurement', 'purchase_order_schedules');

CREATE TABLE IF NOT EXISTS procurement.purchase_order_change_orders (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    purchase_order_id UUID NOT NULL,
    revision INTEGER NOT NULL,
    change_type TEXT NOT NULL,
    approval_status TEXT NOT NULL,
    effective_at TIMESTAMPTZ NOT NULL,
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, purchase_order_id, revision),
    FOREIGN KEY (tenant_id, purchase_order_id) REFERENCES procurement.purchase_orders(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('procurement', 'purchase_order_change_orders');

CREATE TABLE IF NOT EXISTS procurement.goods_receipts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    purchase_order_id UUID NOT NULL,
    receiving_site_id UUID NOT NULL,
    receipt_no TEXT NOT NULL,
    received_at TIMESTAMPTZ NOT NULL,
    status TEXT NOT NULL DEFAULT 'posted',
    source_system_key TEXT NOT NULL DEFAULT 'ApexERP',
    source_record_key TEXT NULL,
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, receipt_no),
    FOREIGN KEY (tenant_id, purchase_order_id) REFERENCES procurement.purchase_orders(tenant_id, id),
    FOREIGN KEY (tenant_id, receiving_site_id) REFERENCES organisation.sites(tenant_id, id)
);
CALL public.app_apply_tenant_rls('procurement', 'goods_receipts');

CREATE TABLE IF NOT EXISTS procurement.goods_receipt_lines (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    goods_receipt_id UUID NOT NULL,
    po_line_id UUID NOT NULL,
    quantity_received NUMERIC(18, 4) NOT NULL CHECK (quantity_received >= 0),
    quantity_accepted NUMERIC(18, 4) NOT NULL CHECK (quantity_accepted >= 0),
    quantity_rejected NUMERIC(18, 4) NOT NULL CHECK (quantity_rejected >= 0),
    quantity_quarantined NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (quantity_quarantined >= 0),
    CHECK (quantity_accepted + quantity_rejected + quantity_quarantined <= quantity_received),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, goods_receipt_id) REFERENCES procurement.goods_receipts(tenant_id, id) ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, po_line_id) REFERENCES procurement.purchase_order_lines(tenant_id, id)
);
CALL public.app_apply_tenant_rls('procurement', 'goods_receipt_lines');

CREATE TABLE IF NOT EXISTS procurement.service_entries (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    purchase_order_id UUID NOT NULL,
    service_site_id UUID NOT NULL,
    entry_no TEXT NOT NULL,
    period_from DATE NOT NULL,
    period_to DATE NOT NULL,
    submitted_by TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'submitted',
    source_system_key TEXT NOT NULL DEFAULT 'ApexERP',
    CHECK (period_to >= period_from),
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, entry_no),
    FOREIGN KEY (tenant_id, purchase_order_id) REFERENCES procurement.purchase_orders(tenant_id, id),
    FOREIGN KEY (tenant_id, service_site_id) REFERENCES organisation.sites(tenant_id, id)
);
CALL public.app_apply_tenant_rls('procurement', 'service_entries');

CREATE TABLE IF NOT EXISTS procurement.service_entry_lines (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    service_entry_id UUID NOT NULL,
    po_line_id UUID NOT NULL,
    quantity NUMERIC(18, 4) NOT NULL CHECK (quantity >= 0),
    milestone_ref TEXT NULL,
    acceptance_status TEXT NOT NULL DEFAULT 'pending' CHECK (acceptance_status IN ('pending', 'accepted', 'rejected', 'disputed')),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, service_entry_id) REFERENCES procurement.service_entries(tenant_id, id) ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, po_line_id) REFERENCES procurement.purchase_order_lines(tenant_id, id)
);
CALL public.app_apply_tenant_rls('procurement', 'service_entry_lines');

CREATE TABLE IF NOT EXISTS procurement.delivery_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    po_schedule_id UUID NOT NULL,
    event_type TEXT NOT NULL CHECK (event_type IN ('asn_created', 'shipped', 'customs_cleared', 'in_transit', 'delayed', 'delivered')),
    occurred_at TIMESTAMPTZ NOT NULL,
    quantity NUMERIC(18, 4) NOT NULL CHECK (quantity >= 0),
    location TEXT NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, po_schedule_id) REFERENCES procurement.purchase_order_schedules(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('procurement', 'delivery_events');

CREATE TABLE IF NOT EXISTS procurement.returns_and_rejections (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    receipt_line_id UUID NOT NULL,
    quantity NUMERIC(18, 4) NOT NULL CHECK (quantity > 0),
    reason TEXT NOT NULL,
    disposition TEXT NOT NULL,
    source_ref TEXT NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, receipt_line_id) REFERENCES procurement.goods_receipt_lines(tenant_id, id)
);
CALL public.app_apply_tenant_rls('procurement', 'returns_and_rejections');

-- ============================================================================
-- DOMAIN: quality (11 tables)
-- ============================================================================

CREATE TABLE IF NOT EXISTS quality.quality_profiles (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    supplier_site_id UUID NOT NULL,
    item_id UUID NULL,
    program_id UUID NULL,
    status TEXT NOT NULL DEFAULT 'approved',
    valid_from DATE NOT NULL,
    valid_to DATE NULL,
    CHECK (valid_to IS NULL OR valid_to > valid_from),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, supplier_site_id) REFERENCES supplier.supplier_sites(tenant_id, id),
    FOREIGN KEY (tenant_id, item_id) REFERENCES commercial.goods_catalog_items(tenant_id, id),
    FOREIGN KEY (tenant_id, program_id) REFERENCES commercial.product_programs(tenant_id, id)
);
CALL public.app_apply_tenant_rls('quality', 'quality_profiles');

CREATE TABLE IF NOT EXISTS quality.inspection_plans (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    plan_code TEXT NOT NULL,
    plan_type TEXT NOT NULL,
    scope TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, plan_code, revision)
);
CALL public.app_apply_tenant_rls('quality', 'inspection_plans');

CREATE TABLE IF NOT EXISTS quality.inspections (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    inspection_no TEXT NOT NULL,
    supplier_site_id UUID NOT NULL,
    site_id UUID NOT NULL,
    receipt_line_id UUID NULL,
    inspection_type TEXT NOT NULL,
    result TEXT NOT NULL CHECK (result IN ('pass', 'conditional', 'fail', 'pending')),
    inspected_at TIMESTAMPTZ NOT NULL,
    source_system_key TEXT NOT NULL DEFAULT 'ApexQMS',
    source_record_key TEXT NULL,
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, inspection_no),
    FOREIGN KEY (tenant_id, supplier_site_id) REFERENCES supplier.supplier_sites(tenant_id, id),
    FOREIGN KEY (tenant_id, site_id) REFERENCES organisation.sites(tenant_id, id),
    FOREIGN KEY (tenant_id, receipt_line_id) REFERENCES procurement.goods_receipt_lines(tenant_id, id)
);
CALL public.app_apply_tenant_rls('quality', 'inspections');

CREATE TABLE IF NOT EXISTS quality.inspection_measurements (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    inspection_id UUID NOT NULL,
    characteristic TEXT NOT NULL,
    measured_value NUMERIC(18, 6) NOT NULL,
    lower_limit NUMERIC(18, 6) NULL,
    upper_limit NUMERIC(18, 6) NULL,
    uom_code TEXT NULL,
    passed BOOLEAN NOT NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, inspection_id) REFERENCES quality.inspections(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('quality', 'inspection_measurements');

CREATE TABLE IF NOT EXISTS quality.nonconformance_reports (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    ncr_no TEXT NOT NULL,
    inspection_id UUID NULL,
    item_id UUID NULL,
    defect_code TEXT NOT NULL,
    severity TEXT NOT NULL CHECK (severity IN ('minor', 'major', 'critical')),
    status TEXT NOT NULL DEFAULT 'open',
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, ncr_no),
    FOREIGN KEY (tenant_id, inspection_id) REFERENCES quality.inspections(tenant_id, id),
    FOREIGN KEY (tenant_id, item_id) REFERENCES commercial.goods_catalog_items(tenant_id, id)
);
CALL public.app_apply_tenant_rls('quality', 'nonconformance_reports');

CREATE TABLE IF NOT EXISTS quality.corrective_actions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    ncr_id UUID NOT NULL,
    action_type TEXT NOT NULL,
    owner_scope TEXT NOT NULL,
    due_at TIMESTAMPTZ NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, ncr_id) REFERENCES quality.nonconformance_reports(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('quality', 'corrective_actions');

CREATE TABLE IF NOT EXISTS quality.quality_certificates (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    supplier_site_id UUID NOT NULL,
    certificate_type TEXT NOT NULL,
    certificate_no TEXT NOT NULL,
    issuer TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'expired', 'revoked', 'suspended')),
    valid_from DATE NOT NULL,
    valid_to DATE NOT NULL,
    document_id UUID NULL,
    CHECK (valid_to > valid_from),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, supplier_site_id) REFERENCES supplier.supplier_sites(tenant_id, id),
    FOREIGN KEY (tenant_id, document_id) REFERENCES document.document_assets(tenant_id, id)
);
CALL public.app_apply_tenant_rls('quality', 'quality_certificates');

CREATE TABLE IF NOT EXISTS quality.warranty_claims (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    claim_no TEXT NOT NULL,
    supplier_id UUID NOT NULL,
    contract_id UUID NULL,
    item_id UUID NULL,
    failure_date DATE NOT NULL,
    claim_status TEXT NOT NULL DEFAULT 'open',
    source_system_key TEXT NOT NULL DEFAULT 'ApexQMS',
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, claim_no),
    FOREIGN KEY (tenant_id, supplier_id) REFERENCES supplier.suppliers(tenant_id, id),
    FOREIGN KEY (tenant_id, contract_id) REFERENCES contract.contracts(tenant_id, id),
    FOREIGN KEY (tenant_id, item_id) REFERENCES commercial.goods_catalog_items(tenant_id, id)
);
CALL public.app_apply_tenant_rls('quality', 'warranty_claims');

CREATE TABLE IF NOT EXISTS quality.replacement_requests (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    warranty_claim_id UUID NULL,
    request_no TEXT NOT NULL,
    original_delivery_ref TEXT NOT NULL,
    quantity NUMERIC(18, 4) NOT NULL CHECK (quantity > 0),
    due_date DATE NOT NULL,
    approval_status TEXT NOT NULL DEFAULT 'approved',
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, request_no),
    FOREIGN KEY (tenant_id, warranty_claim_id) REFERENCES quality.warranty_claims(tenant_id, id)
);
CALL public.app_apply_tenant_rls('quality', 'replacement_requests');

CREATE TABLE IF NOT EXISTS quality.replacement_receipts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    replacement_request_id UUID NOT NULL,
    receipt_line_id UUID NULL,
    accepted_quantity NUMERIC(18, 4) NOT NULL CHECK (accepted_quantity >= 0),
    received_at TIMESTAMPTZ NOT NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, replacement_request_id) REFERENCES quality.replacement_requests(tenant_id, id),
    FOREIGN KEY (tenant_id, receipt_line_id) REFERENCES procurement.goods_receipt_lines(tenant_id, id)
);
CALL public.app_apply_tenant_rls('quality', 'replacement_receipts');

CREATE TABLE IF NOT EXISTS quality.replacement_commercial_links (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    replacement_request_id UUID NOT NULL,
    po_line_id UUID NULL,
    invoice_line_id UUID NULL,
    credit_line_id UUID NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, replacement_request_id) REFERENCES quality.replacement_requests(tenant_id, id),
    FOREIGN KEY (tenant_id, po_line_id) REFERENCES procurement.purchase_order_lines(tenant_id, id)
);
CALL public.app_apply_tenant_rls('quality', 'replacement_commercial_links');

-- ============================================================================
-- DOMAIN: maintenance (9 tables)
-- ============================================================================

CREATE TABLE IF NOT EXISTS maintenance.functional_locations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    parent_id UUID NULL,
    site_id UUID NOT NULL,
    location_code TEXT NOT NULL,
    name TEXT NOT NULL,
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, location_code),
    FOREIGN KEY (tenant_id, parent_id) REFERENCES maintenance.functional_locations(tenant_id, id),
    FOREIGN KEY (tenant_id, site_id) REFERENCES organisation.sites(tenant_id, id)
);
CALL public.app_apply_tenant_rls('maintenance', 'functional_locations');

CREATE TABLE IF NOT EXISTS maintenance.assets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    asset_tag TEXT NOT NULL,
    site_id UUID NOT NULL,
    functional_location_id UUID NULL,
    asset_class TEXT NOT NULL,
    criticality TEXT NOT NULL CHECK (criticality IN ('low', 'medium', 'high', 'critical')),
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, asset_tag),
    FOREIGN KEY (tenant_id, site_id) REFERENCES organisation.sites(tenant_id, id),
    FOREIGN KEY (tenant_id, functional_location_id) REFERENCES maintenance.functional_locations(tenant_id, id)
);
CALL public.app_apply_tenant_rls('maintenance', 'assets');

CREATE TABLE IF NOT EXISTS maintenance.maintenance_plans (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    asset_id UUID NOT NULL,
    plan_code TEXT NOT NULL,
    plan_type TEXT NOT NULL CHECK (plan_type IN ('preventive', 'predictive', 'corrective', 'calibration')),
    frequency TEXT NOT NULL,
    valid_from DATE NOT NULL,
    valid_to DATE NULL,
    CHECK (valid_to IS NULL OR valid_to > valid_from),
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, plan_code),
    FOREIGN KEY (tenant_id, asset_id) REFERENCES maintenance.assets(tenant_id, id)
);
CALL public.app_apply_tenant_rls('maintenance', 'maintenance_plans');

CREATE TABLE IF NOT EXISTS maintenance.maintenance_plan_tasks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    maintenance_plan_id UUID NOT NULL,
    task_code TEXT NOT NULL,
    task_description TEXT NOT NULL,
    mandatory BOOLEAN NOT NULL DEFAULT true,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, maintenance_plan_id) REFERENCES maintenance.maintenance_plans(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('maintenance', 'maintenance_plan_tasks');

CREATE TABLE IF NOT EXISTS maintenance.work_orders (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    work_order_no TEXT NOT NULL,
    asset_id UUID NOT NULL,
    site_id UUID NOT NULL,
    contract_id UUID NULL,
    work_type TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    scheduled_date DATE NOT NULL,
    source_system_key TEXT NOT NULL DEFAULT 'ApexEAM',
    source_record_key TEXT NULL,
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, work_order_no),
    FOREIGN KEY (tenant_id, asset_id) REFERENCES maintenance.assets(tenant_id, id),
    FOREIGN KEY (tenant_id, site_id) REFERENCES organisation.sites(tenant_id, id),
    FOREIGN KEY (tenant_id, contract_id) REFERENCES contract.contracts(tenant_id, id)
);
CALL public.app_apply_tenant_rls('maintenance', 'work_orders');

CREATE TABLE IF NOT EXISTS maintenance.work_order_operations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    work_order_id UUID NOT NULL,
    operation_no INTEGER NOT NULL,
    operation_type TEXT NOT NULL,
    planned_quantity NUMERIC(18, 4) NOT NULL,
    actual_quantity NUMERIC(18, 4) NULL,
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, work_order_id, operation_no),
    FOREIGN KEY (tenant_id, work_order_id) REFERENCES maintenance.work_orders(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('maintenance', 'work_order_operations');

CREATE TABLE IF NOT EXISTS maintenance.work_order_task_results (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    work_order_id UUID NOT NULL,
    task_id UUID NULL,
    result TEXT NOT NULL CHECK (result IN ('completed', 'skipped', 'failed', 'not_performed')),
    evidence_ref TEXT NULL,
    technician TEXT NULL,
    performed_at TIMESTAMPTZ NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, work_order_id) REFERENCES maintenance.work_orders(tenant_id, id) ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, task_id) REFERENCES maintenance.maintenance_plan_tasks(tenant_id, id)
);
CALL public.app_apply_tenant_rls('maintenance', 'work_order_task_results');

CREATE TABLE IF NOT EXISTS maintenance.maintenance_acceptances (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    work_order_id UUID NOT NULL,
    acceptance_type TEXT NOT NULL CHECK (acceptance_type IN ('technical', 'contractual')),
    accepted_by TEXT NOT NULL,
    accepted_at TIMESTAMPTZ NOT NULL,
    result TEXT NOT NULL CHECK (result IN ('accepted', 'rejected', 'conditional')),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, work_order_id) REFERENCES maintenance.work_orders(tenant_id, id) ON DELETE CASCADE
);
CALL public.app_apply_tenant_rls('maintenance', 'maintenance_acceptances');

CREATE TABLE IF NOT EXISTS maintenance.downtime_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
    asset_id UUID NOT NULL,
    started_at TIMESTAMPTZ NOT NULL,
    ended_at TIMESTAMPTZ NULL,
    downtime_reason TEXT NOT NULL,
    impact TEXT NOT NULL,
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, asset_id) REFERENCES maintenance.assets(tenant_id, id)
);
CALL public.app_apply_tenant_rls('maintenance', 'downtime_events');
