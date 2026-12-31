-- SCC v4 Source-Side Schema — Wave 6: Cross-wave composite tenant-safe FKs + secondary indexes
-- Idempotent: safe to re-run on an existing scc_v4_mock database.

DO $$
BEGIN
    -- 1. commercial.part_supplier_qualifications -> supplier.supplier_sites
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'fk_psq_supplier_site'
    ) THEN
        ALTER TABLE commercial.part_supplier_qualifications
            ADD CONSTRAINT fk_psq_supplier_site
            FOREIGN KEY (tenant_id, supplier_site_id)
            REFERENCES supplier.supplier_sites(tenant_id, id);
    END IF;

    -- 2. commercial.commercial_schedules -> contract.contract_lines
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'fk_comm_sched_contract_line'
    ) THEN
        ALTER TABLE commercial.commercial_schedules
            ADD CONSTRAINT fk_comm_sched_contract_line
            FOREIGN KEY (tenant_id, contract_line_id)
            REFERENCES contract.contract_lines(tenant_id, id)
            ON DELETE CASCADE;
    END IF;

    -- 3. commercial.indexation_rules -> contract.contract_pricing_terms
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'fk_index_rule_pricing_term'
    ) THEN
        ALTER TABLE commercial.indexation_rules
            ADD CONSTRAINT fk_index_rule_pricing_term
            FOREIGN KEY (tenant_id, pricing_term_id)
            REFERENCES contract.contract_pricing_terms(tenant_id, id)
            ON DELETE CASCADE;
    END IF;

    -- 4. commercial.rebate_programs -> contract.contracts
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'fk_rebate_program_contract'
    ) THEN
        ALTER TABLE commercial.rebate_programs
            ADD CONSTRAINT fk_rebate_program_contract
            FOREIGN KEY (tenant_id, contract_id)
            REFERENCES contract.contracts(tenant_id, id)
            ON DELETE CASCADE;
    END IF;

    -- 5. supplier.supplier_capabilities -> document.document_assets
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'fk_sup_cap_evidence_doc'
    ) THEN
        ALTER TABLE supplier.supplier_capabilities
            ADD CONSTRAINT fk_sup_cap_evidence_doc
            FOREIGN KEY (tenant_id, evidence_document_id)
            REFERENCES document.document_assets(tenant_id, id);
    END IF;

    -- 6. quality.replacement_commercial_links -> finance.invoice_lines
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'fk_rep_comm_invoice_line'
    ) THEN
        ALTER TABLE quality.replacement_commercial_links
            ADD CONSTRAINT fk_rep_comm_invoice_line
            FOREIGN KEY (tenant_id, invoice_line_id)
            REFERENCES finance.invoice_lines(tenant_id, id);
    END IF;

    -- 7. quality.replacement_commercial_links -> finance.credit_debit_note_lines
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'fk_rep_comm_credit_line'
    ) THEN
        ALTER TABLE quality.replacement_commercial_links
            ADD CONSTRAINT fk_rep_comm_credit_line
            FOREIGN KEY (tenant_id, credit_line_id)
            REFERENCES finance.credit_debit_note_lines(tenant_id, id);
    END IF;
END $$;

-- ============================================================================
-- Explicit secondary indexes (v4-final §11)
-- ============================================================================

-- platform
CREATE INDEX IF NOT EXISTS idx_audit_events_tenant_occurred
    ON platform.audit_events (tenant_id, occurred_at DESC);

-- organisation
CREATE INDEX IF NOT EXISTS idx_org_sites_tenant_entity
    ON organisation.sites (tenant_id, legal_entity_id);
CREATE INDEX IF NOT EXISTS idx_org_site_cal_tenant_dates
    ON organisation.site_calendars (tenant_id, site_id, valid_from, valid_to);

-- commercial
CREATE INDEX IF NOT EXISTS idx_comm_schedules_tenant_line
    ON commercial.commercial_schedules (tenant_id, contract_line_id);
CREATE INDEX IF NOT EXISTS idx_comm_rebates_tenant_contract
    ON commercial.rebate_programs (tenant_id, contract_id);

-- supplier
CREATE INDEX IF NOT EXISTS idx_suppliers_tenant_status
    ON supplier.suppliers (tenant_id, lifecycle_status);
CREATE INDEX IF NOT EXISTS idx_suppliers_tenant_source
    ON supplier.suppliers (tenant_id, source_system_key, source_record_key);
CREATE INDEX IF NOT EXISTS idx_sup_le_tenant_supplier
    ON supplier.supplier_legal_entities (tenant_id, supplier_id);
CREATE INDEX IF NOT EXISTS idx_sup_sites_tenant_le
    ON supplier.supplier_sites (tenant_id, supplier_legal_entity_id);
CREATE INDEX IF NOT EXISTS idx_sup_cat_assign_tenant_dates
    ON supplier.supplier_category_assignments (tenant_id, supplier_id, valid_from, valid_to);
CREATE INDEX IF NOT EXISTS idx_sup_certs_tenant_dates
    ON supplier.supplier_certifications (tenant_id, supplier_id, status, valid_to);
CREATE INDEX IF NOT EXISTS idx_sup_rel_tenant_from
    ON supplier.supplier_relationships (tenant_id, from_supplier_id, relationship_type);

-- document
CREATE INDEX IF NOT EXISTS idx_doc_assets_tenant_key
    ON document.document_assets (tenant_id, logical_document_key, version_no DESC);
CREATE INDEX IF NOT EXISTS idx_doc_assets_tenant_authority
    ON document.document_assets (tenant_id, authority_status);
CREATE INDEX IF NOT EXISTS idx_doc_clauses_tenant_doc
    ON document.extracted_clauses (tenant_id, document_version_id, clause_type);

-- contract
CREATE INDEX IF NOT EXISTS idx_contracts_tenant_supplier
    ON contract.contracts (tenant_id, primary_supplier_id, status);
CREATE INDEX IF NOT EXISTS idx_contracts_tenant_buyer
    ON contract.contracts (tenant_id, governing_buyer_entity_id);
CREATE INDEX IF NOT EXISTS idx_contracts_tenant_updated
    ON contract.contracts (tenant_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_contract_parties_tenant_contract
    ON contract.contract_parties (tenant_id, contract_id, party_type);
CREATE INDEX IF NOT EXISTS idx_contract_versions_tenant_dates
    ON contract.contract_versions (tenant_id, contract_id, valid_from, valid_to);
CREATE INDEX IF NOT EXISTS idx_contract_lines_tenant_version
    ON contract.contract_lines (tenant_id, contract_version_id, line_type);
CREATE INDEX IF NOT EXISTS idx_contract_pricing_tenant_dates
    ON contract.contract_pricing_terms (tenant_id, contract_line_id, valid_from, valid_to);
CREATE INDEX IF NOT EXISTS idx_contract_amendments_tenant_contract
    ON contract.contract_amendments (tenant_id, contract_id, status, proposed_effective_date);
CREATE INDEX IF NOT EXISTS idx_contract_events_tenant_contract
    ON contract.contract_events (tenant_id, contract_id, occurred_at DESC);
CREATE INDEX IF NOT EXISTS idx_contract_ob_refs_tenant_version
    ON contract.contract_obligation_refs (tenant_id, contract_version_id);

-- procurement
CREATE INDEX IF NOT EXISTS idx_po_tenant_contract
    ON procurement.purchase_orders (tenant_id, contract_id, status);
CREATE INDEX IF NOT EXISTS idx_po_tenant_supplier_le
    ON procurement.purchase_orders (tenant_id, supplier_legal_entity_id, order_date DESC);
CREATE INDEX IF NOT EXISTS idx_po_lines_tenant_po
    ON procurement.purchase_order_lines (tenant_id, purchase_order_id);
CREATE INDEX IF NOT EXISTS idx_gr_tenant_po
    ON procurement.goods_receipts (tenant_id, purchase_order_id, received_at DESC);
CREATE INDEX IF NOT EXISTS idx_se_tenant_po
    ON procurement.service_entries (tenant_id, purchase_order_id, period_from);

-- quality
CREATE INDEX IF NOT EXISTS idx_inspections_tenant_site
    ON quality.inspections (tenant_id, supplier_site_id, result, inspected_at DESC);
CREATE INDEX IF NOT EXISTS idx_warranty_tenant_contract
    ON quality.warranty_claims (tenant_id, contract_id, claim_status);

-- maintenance
CREATE INDEX IF NOT EXISTS idx_wo_tenant_asset
    ON maintenance.work_orders (tenant_id, asset_id, status, scheduled_date DESC);
CREATE INDEX IF NOT EXISTS idx_wo_results_tenant_wo
    ON maintenance.work_order_task_results (tenant_id, work_order_id);

-- finance
CREATE INDEX IF NOT EXISTS idx_invoices_tenant_supplier_le
    ON finance.invoices (tenant_id, supplier_legal_entity_id, status, invoice_date DESC);
CREATE INDEX IF NOT EXISTS idx_invoices_tenant_buyer
    ON finance.invoices (tenant_id, buyer_entity_id, due_date);
CREATE INDEX IF NOT EXISTS idx_invoice_lines_tenant_po_line
    ON finance.invoice_lines (tenant_id, po_line_id);
CREATE INDEX IF NOT EXISTS idx_credit_ent_tenant_status
    ON finance.credit_entitlements (tenant_id, supplier_id, status, due_date);
CREATE INDEX IF NOT EXISTS idx_credit_ev_tenant_ent
    ON finance.credit_recovery_events (tenant_id, entitlement_id, event_at DESC);
CREATE INDEX IF NOT EXISTS idx_fx_rates_tenant_lookup
    ON finance.fx_rate_sets (tenant_id, base_currency, quote_currency, fixing_date DESC, version_no DESC);

-- trade
CREATE INDEX IF NOT EXISTS idx_tariff_measures_tenant_route
    ON trade.tariff_measures (tenant_id, origin_country, destination_country, valid_from, valid_to);
CREATE INDEX IF NOT EXISTS idx_trade_assess_tenant_inv_line
    ON trade.trade_assessments (tenant_id, invoice_line_id);

-- risk
CREATE INDEX IF NOT EXISTS idx_screen_runs_tenant_subj
    ON risk.screening_runs (tenant_id, subject_id, run_at DESC);
CREATE INDEX IF NOT EXISTS idx_screen_reviews_tenant_disp
    ON risk.screening_reviews (tenant_id, disposition);

-- communication
CREATE INDEX IF NOT EXISTS idx_comm_threads_tenant_sup
    ON communication.communication_threads (tenant_id, supplier_id);
CREATE INDEX IF NOT EXISTS idx_comm_msgs_tenant_thread
    ON communication.communication_messages (tenant_id, thread_id, sent_received_at DESC);
