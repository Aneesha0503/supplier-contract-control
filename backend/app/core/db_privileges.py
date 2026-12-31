"""Centralized PostgreSQL Least-Privilege Policy for SCC (`scc_app` Runtime Role).

Single source of truth consumed by:
  - Migration `0011_scc_app_least_privilege_parity.py`
  - Test fixture `sync_test_runtime_privileges()` in `backend/tests/conftest.py`
  - Security & reproducibility verification suites

Policy invariants:
  - Explicit allowlist covering all 59 application tables in schema `public`.
  - Explicit sequence allowlist (currently empty — all tables use UUID PKs).
  - Fail-closed: any unclassified table raises `UnclassifiedTableError`.
  - Zero wildcard grants; zero `DELETE`, `TRUNCATE`, `REFERENCES`, or `TRIGGER` grants to `scc_app`.
  - Immutable & append-only tables receive strictly `SELECT, INSERT`.
  - Governed business entities receive strictly `SELECT, INSERT, UPDATE`.
  - Ephemeral operational tables receive only the operations actually required by app code (`SELECT, INSERT`).
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


APP_RUNTIME_ROLE = "scc_app"
TENANT_RESOLVER_OWNER_ROLE = "scc_tenant_resolver_owner"
PLATFORM_TENANT_RESOLVER_FUNCTIONS: tuple[str, ...] = (
    "platform.resolve_login_principal(text)",
    "platform.resolve_tenant_for_authenticated_user(uuid, uuid)",
    "platform.resolve_tenant_for_platform_admin(uuid, uuid)",
)
RESTRICTED_NO_DIRECT_APP_ACCESS_TABLES: tuple[str, ...] = ("platform.tenants",)
SHARED_13_DOMAIN_SCHEMAS: tuple[str, ...] = (
    "platform", "organisation", "commercial", "supplier", "document",
    "contract", "procurement", "quality", "maintenance", "finance",
    "trade", "risk", "communication",
)
SCC_8_OWNED_DOMAIN_SCHEMAS: tuple[str, ...] = (
    "integration", "mapping", "obligation", "evidence",
    "assurance", "monitoring", "configuration", "analytics",
)
CANONICAL_21_DOMAIN_SCHEMAS: tuple[str, ...] = SHARED_13_DOMAIN_SCHEMAS + SCC_8_OWNED_DOMAIN_SCHEMAS


class TablePrivilegeClass(StrEnum):
    IMMUTABLE_APPEND_ONLY = "IMMUTABLE_APPEND_ONLY"
    GOVERNED_BUSINESS_ENTITY = "GOVERNED_BUSINESS_ENTITY"
    EPHEMERAL_OPERATIONAL = "EPHEMERAL_OPERATIONAL"


@dataclass(frozen=True)
class TablePrivilegeSpec:
    schema: str
    table_name: str
    classification: TablePrivilegeClass
    allow_select: bool
    allow_insert: bool
    allow_update: bool
    allow_delete: bool
    sequences: tuple[str, ...]
    rationale: str

    @property
    def granted_privileges(self) -> tuple[str, ...]:
        privs: list[str] = []
        if self.allow_select:
            privs.append("SELECT")
        if self.allow_insert:
            privs.append("INSERT")
        if self.allow_update:
            privs.append("UPDATE")
        if self.allow_delete:
            privs.append("DELETE")
        return tuple(privs)


@dataclass(frozen=True)
class SequencePrivilegeSpec:
    schema: str
    sequence_name: str
    allow_usage: bool
    allow_select: bool
    rationale: str


class UnclassifiedTableError(RuntimeError):
    """Raised when an application table in PostgreSQL is missing from TABLE_PRIVILEGE_POLICY."""


def _imm(table: str, rationale: str) -> TablePrivilegeSpec:
    return TablePrivilegeSpec(
        schema="public",
        table_name=table,
        classification=TablePrivilegeClass.IMMUTABLE_APPEND_ONLY,
        allow_select=True,
        allow_insert=True,
        allow_update=False,
        allow_delete=False,
        sequences=(),
        rationale=rationale,
    )


def _gov(table: str, rationale: str) -> TablePrivilegeSpec:
    return TablePrivilegeSpec(
        schema="public",
        table_name=table,
        classification=TablePrivilegeClass.GOVERNED_BUSINESS_ENTITY,
        allow_select=True,
        allow_insert=True,
        allow_update=True,
        allow_delete=False,
        sequences=(),
        rationale=rationale,
    )


def _eph(table: str, rationale: str) -> TablePrivilegeSpec:
    return TablePrivilegeSpec(
        schema="public",
        table_name=table,
        classification=TablePrivilegeClass.EPHEMERAL_OPERATIONAL,
        allow_select=True,
        allow_insert=True,
        allow_update=False,
        allow_delete=False,
        sequences=(),
        rationale=rationale,
    )


# Explicit allowlist of all 67 SCC application tables (Migrations 0001–0013)
TABLE_PRIVILEGE_POLICY: tuple[TablePrivilegeSpec, ...] = (
    # ── Category A: Immutable & Append-Only Tables (8) ───────────────────────
    _imm("audit_logs", "Append-only system audit trail protected by trg_audit_logs_immutable."),
    _imm("contract_authority_resolutions", "Append-only authority resolution ledger protected by trg_authority_resolutions_immutable."),
    _imm("contract_versions", "Immutable contract version snapshots; lifecycle mutations restricted to 0008 SECURITY DEFINER procedures."),
    _imm("cross_source_correlation_audit", "Append-only cross-source correlation audit log protected by trg_cs_corr_audit_immutable."),
    _imm("cross_source_correlation_history", "Append-only cross-source correlation review/state history protected by trg_cs_corr_history_immutable."),
    _imm("document_review_decisions", "Append-only human review decisions protected by trg_doc_review_decisions_append_only."),
    _imm("obligation_state_transitions", "Append-only obligation transition ledger protected by trg_obligation_transitions_immutable."),
    _imm("source_retrieval_audit", "Append-only connector retrieval audit log protected by trg_source_retrieval_audit_immutable."),
    _imm("v4_document_versions", "Immutable V4 document version snapshots protected by trg_v4_doc_versions_immutable."),
    _imm("v4_obligation_versions", "Immutable V4 obligation version snapshots protected by trg_v4_obl_versions_immutable."),
    _imm("v4_credit_applications", "Append-only A01/X15 credit note application ledger protected by trg_v4_credit_apps_immutable."),
    _imm("v4_fx_rate_sets", "Append-only E04/X11 FX fixing rates protected by trg_v4_fx_rates_immutable."),
    # ── Category B: Governed Business Entities (56) ──────────────────────────
    _gov("approval_workflows", "Governed multi-step approval workflow state; no application DELETE."),
    _gov("assurance_cases", "10-state supplier assurance case lifecycle; no application DELETE."),
    _gov("assurance_checks", "Deterministic assurance check results per evaluation run; no application DELETE."),
    _gov("assurance_runs", "Deterministic assurance evaluation run records; no application DELETE."),
    _gov("contract_amendments", "Governed contract amendment workflow records; no application DELETE."),
    _gov("contract_clauses", "Structured clause & term knowledge records; no application DELETE."),
    _gov("contract_conflicts", "Detected contractual conflict & human resolution records; no application DELETE."),
    _gov("contracts", "Canonical supplier contract headers; no application DELETE."),
    _gov("correlation_links", "Cross-system evidence correlation records; no application DELETE."),
    _gov("cross_source_correlations", "Governed cross-source evidence correlation records & review state; no application DELETE."),
    _gov("document_extracted_facts", "AI-extracted facts (original values trigger-protected); review status mutable; no DELETE."),
    _gov("document_extraction_runs", "Document extraction run headers & lifecycle status; no application DELETE."),
    _gov("document_fact_corrections", "Human fact correction records & approval status; no application DELETE."),
    _gov("document_obligation_candidates", "AI-extracted obligation candidates & promotion state; no application DELETE."),
    _gov("documents", "Controlled enterprise document metadata & checksums; no application DELETE."),
    _gov("email_attachments", "Supplier communication attachment metadata; no application DELETE."),
    _gov("evidence_items", "Case & assurance evidence references; no application DELETE."),
    _gov("external_entity_mappings", "Supplier-specific external source identity mappings; no application DELETE."),
    _gov("external_master_mappings", "Shared cross-entity external master mappings; no application DELETE."),
    _gov("goods_receipt_lines", "Canonical ERP goods receipt line records; no application DELETE."),
    _gov("goods_receipts", "Canonical ERP goods receipt headers; no application DELETE."),
    _gov("ingestion_batches", "Integration batch tracking records; no application DELETE."),
    _gov("ingestion_dead_letters", "Durable ingestion dead-letter queue & replay tracking; no application DELETE."),
    _gov("ingestion_events", "Canonical ingestion events (payload immutable via trigger; retry/status columns mutable)."),
    _gov("ingestion_idempotency_receipts", "Durable tenant-scoped ingestion idempotency receipts; no application DELETE."),
    _gov("ingestion_job_attempts", "Durable per-attempt worker execution & lease records; no application DELETE."),
    _gov("ingestion_jobs", "Durable 12-state ingestion orchestration job records; no application DELETE."),
    _gov("legal_entities", "Tenant legal entity master records; no application DELETE."),
    _gov("non_conformance_reports", "Canonical QMS non-conformance reports; no application DELETE."),
    _gov("obligations", "Authoritative 12-state contractual obligations; no application DELETE."),
    _gov("organization_settings", "Tenant governance & threshold configuration; no application DELETE."),
    _gov("organizations", "Tenant organization master records; no application DELETE."),
    _gov("payment_references", "Canonical ERP payment reference records; no application DELETE."),
    _gov("plants", "Tenant manufacturing plant master records; no application DELETE."),
    _gov("purchase_order_lines", "Canonical ERP purchase order line items; no application DELETE."),
    _gov("purchase_orders", "Canonical ERP purchase order headers; no application DELETE."),
    _gov("quality_inspections", "Canonical QMS quality inspection records; no application DELETE."),
    _gov("quarantined_records", "Integration quarantine & replay resolution records; no application DELETE."),
    _gov("recovery_claims", "Financial recovery claim workflow records; no application DELETE."),
    _gov("service_entry_lines", "Canonical services entry sheet line items; no application DELETE."),
    _gov("service_entry_sheets", "Canonical services entry sheet headers; no application DELETE."),
    _gov("service_incidents", "Canonical services SLA incident records; no application DELETE."),
    _gov("service_milestones", "Canonical services milestone records; no application DELETE."),
    _gov("service_rate_cards", "Canonical services rate card records; no application DELETE."),
    _gov("service_sla_definitions", "Canonical services SLA definitions; no application DELETE."),
    _gov("service_sla_measurements", "Canonical services SLA measurement records; no application DELETE."),
    _gov("service_timesheets", "Canonical services timesheet records; no application DELETE."),
    _gov("service_work_orders", "Canonical services work order records; no application DELETE."),
    _gov("source_sync_checkpoints", "Integration connector sync checkpoints; no application DELETE."),
    _gov("source_systems", "Registered enterprise source system connections; no application DELETE."),
    _gov("supplier_email_messages", "Canonical supplier email communication records; no application DELETE."),
    _gov("supplier_invoice_lines", "Canonical supplier invoice line items; no application DELETE."),
    _gov("supplier_invoices", "Canonical supplier invoices, credit notes & debit notes; no application DELETE."),
    _gov("suppliers", "Canonical supplier master records; no application DELETE."),
    _gov("transactions", "Milestone 1 procurement transaction ledger; no application DELETE."),
    _gov("users", "Tenant user directory & RBAC role assignments; no application DELETE."),
    # ── V4 Wave 1: Platform, Organisation, Reference Data & Configuration (18) ─
    _gov("v4_approval_matrices", "V4 configurable approval & SoD matrix rules; no application DELETE."),
    _gov("v4_business_units", "V4 buyer corporate business units; no application DELETE."),
    _gov("v4_corporate_organisations", "V4 buyer corporate hierarchy separated from tenant security boundary; no application DELETE."),
    _gov("v4_group_memberships", "V4 effective-dated user-to-group memberships; no application DELETE."),
    _gov("v4_platform_groups", "V4 tenant-scoped role-bearing user groups; no application DELETE."),
    _gov("v4_platform_permissions", "V4 atomic RBAC permissions; no application DELETE."),
    _gov("v4_platform_roles", "V4 tenant-scoped platform roles; no application DELETE."),
    _gov("v4_ref_countries", "V4 ISO-3166 canonical country reference set; no application DELETE."),
    _gov("v4_ref_currencies", "V4 ISO-4217 canonical currency reference set; no application DELETE."),
    _gov("v4_ref_incoterms", "V4 Incoterms 2020 canonical reference set; no application DELETE."),
    _gov("v4_ref_languages", "V4 ISO-639-1 canonical language reference set; no application DELETE."),
    _gov("v4_ref_units_of_measure", "V4 UNECE canonical UOM reference set; no application DELETE."),
    _gov("v4_role_bindings", "V4 Rule 12 exclusive-arc scoped role bindings; no application DELETE."),
    _gov("v4_service_accounts", "V4 non-human connector and automation identities; no application DELETE."),
    _gov("v4_site_calendars", "V4 plant/site timezone and workday calendars; no application DELETE."),
    _gov("v4_site_holidays", "V4 site holiday schedules; no application DELETE."),
    _gov("v4_tenants", "V4 platform tenant security/commercial boundary bridged to organizations; no application DELETE."),
    _gov("v4_tolerance_profiles", "V4 configurable Decimal tolerance profiles; no application DELETE."),
    # ── V4 Wave 2: 3-Tier Supplier Identity, Site Approvals & Merge Queue (6) ─
    _gov("v4_identity_merge_candidates", "V4 human-reviewed canonical identity merge queue; no application DELETE."),
    _gov("v4_supplier_groups", "V4 top-tier global supplier group hierarchy; no application DELETE."),
    _gov("v4_supplier_identifiers", "V4 jurisdictional supplier identifiers; no application DELETE."),
    _gov("v4_supplier_legal_entities", "V4 regional supplier legal entities bridged to suppliers; no application DELETE."),
    _gov("v4_supplier_site_approvals", "V4 site/category/plant quality approvals & certifications; no application DELETE."),
    _gov("v4_supplier_sites", "V4 supplier manufacturing/service sites; no application DELETE."),
    # ── V4 Wave 3: Multi-Party Contracts, Unified Lines & Amendments (5) ─────
    _gov("v4_amendment_changes", "V4 typed structured amendment change sets (D05); no application DELETE."),
    _gov("v4_amendment_signatories", "V4 signatory DoA verification records (A03); no application DELETE."),
    _gov("v4_contract_lines", "V4 unified goods/services/hybrid contract lines (D04/X03); no application DELETE."),
    _gov("v4_contract_parties", "V4 Rule 12 exclusive-arc multi-party contract roles; no application DELETE."),
    _gov("v4_contract_pricing_terms", "V4 half-open effective-dated pricing terms (C01/L-04); no application DELETE."),
    # ── V4 Wave 4: Assurance, Finance A01, Communication, Monitoring & Analytics (9) ─
    _gov("v4_case_findings", "V4 many-to-many link table decoupling findings from assurance cases; no application DELETE."),
    _gov("v4_communication_messages", "V4 outbound & inbound case-linked supplier messages (GAP-07); no application DELETE."),
    _gov("v4_communication_threads", "V4 supplier communication threads (GAP-07); no application DELETE."),
    _gov("v4_credit_entitlements", "V4 A01/X15 supplier credit entitlement ledger; no application DELETE."),
    _gov("v4_evaluation_runs", "V4 durable supplier assurance evaluation runs (GAP-03); no application DELETE."),
    _gov("v4_findings", "V4 decoupled durable assurance findings (GAP-03); no application DELETE."),
    _gov("v4_monitoring_alerts", "V4 continuous monitoring alerts & expiry notifications (GAP-06); no application DELETE."),
    _gov("v4_monitoring_rules", "V4 continuous monitoring rule definitions (GAP-06); no application DELETE."),
    _gov("v4_spend_facts", "V4 governed reconciled spend facts preventing double-counting (GAP-08/D12); no application DELETE."),
    # ── V4 Wave 5: Global Automotive — EAM, Warranty, Trade & Sanctions (8) ──
    _gov("v4_maintenance_assets", "V4 EAM maintenance asset registry (S07/M01); no application DELETE."),
    _gov("v4_pm_plans", "V4 preventive maintenance plans (S07/M01); no application DELETE."),
    _gov("v4_risk_exposure_snapshots", "V4 sanctions/affiliate risk exposure snapshots (E01/R02); no application DELETE."),
    _gov("v4_sanctions_screenings", "V4 human-reviewed sanctions screening matches (E01/X10); no application DELETE."),
    _gov("v4_tariff_measures", "V4 effective-dated tariff duty measures (E03); no application DELETE."),
    _gov("v4_warranty_claims", "V4 warranty replacement claims & duplicate-charge detection (G02); no application DELETE."),
    _gov("v4_warranty_terms", "V4 contract line warranty coverage terms (G02); no application DELETE."),
    _gov("v4_work_order_task_results", "V4 work-order task technical vs contractual acceptance (S07/M01); no application DELETE."),
    # ── Complete V4 225-Entity Coverage (130 net-new canonical entities) ──
    _gov("v4_tenant_regions", "V4 platform.tenant_regions canonical entity; no application DELETE."),
    _gov("v4_retention_policies", "V4 platform.retention_policies canonical entity; no application DELETE."),
    _gov("v4_legal_holds", "V4 platform.legal_holds canonical entity; no application DELETE."),
    _gov("v4_geographies", "V4 organisation.geographies canonical entity; no application DELETE."),
    _gov("v4_site_addresses", "V4 organisation.site_addresses canonical entity; no application DELETE."),
    _gov("v4_site_relationships", "V4 organisation.site_relationships canonical entity; no application DELETE."),
    _gov("v4_cost_centres", "V4 organisation.cost_centres canonical entity; no application DELETE."),
    _gov("v4_procurement_categories", "V4 organisation.procurement_categories canonical entity; no application DELETE."),
    _gov("v4_organisation_site_assignments", "V4 organisation.organisation_site_assignments canonical entity; no application DELETE."),
    _gov("v4_supplier_addresses", "V4 supplier.supplier_addresses canonical entity; no application DELETE."),
    _gov("v4_supplier_contacts", "V4 supplier.supplier_contacts canonical entity; no application DELETE."),
    _gov("v4_supplier_categories", "V4 supplier.supplier_categories canonical entity; no application DELETE."),
    _gov("v4_supplier_category_assignments", "V4 supplier.supplier_category_assignments canonical entity; no application DELETE."),
    _gov("v4_supplier_capabilities", "V4 supplier.supplier_capabilities canonical entity; no application DELETE."),
    _gov("v4_supplier_relationships", "V4 supplier.supplier_relationships canonical entity; no application DELETE."),
    _gov("v4_supplier_buyer_relationships", "V4 supplier.supplier_buyer_relationships canonical entity; no application DELETE."),
    _gov("v4_supplier_certifications", "V4 supplier.supplier_certifications canonical entity; no application DELETE."),
    _gov("v4_supplier_risk_profiles", "V4 supplier.supplier_risk_profiles canonical entity; no application DELETE."),
    _imm("v4_supplier_status_history", "V4 supplier.supplier_status_history immutable append-only ledger; no UPDATE/DELETE."),
    _gov("v4_supplier_financial_profiles", "V4 supplier.supplier_financial_profiles canonical entity; no application DELETE."),
    _gov("v4_source_objects", "V4 integration.source_objects canonical entity; no application DELETE."),
    _imm("v4_source_record_versions", "V4 integration.source_record_versions immutable append-only ledger; no UPDATE/DELETE."),
    _gov("v4_connector_mappings", "V4 integration.connector_mappings canonical entity; no application DELETE."),
    _gov("v4_data_quality_issues", "V4 integration.data_quality_issues canonical entity; no application DELETE."),
    _imm("v4_identity_merge_events", "V4 mapping.identity_merge_events immutable append-only ledger; no UPDATE/DELETE."),
    _gov("v4_document_relations", "V4 document.document_relations canonical entity; no application DELETE."),
    _gov("v4_document_sections", "V4 document.document_sections canonical entity; no application DELETE."),
    _gov("v4_document_access_policies", "V4 document.document_access_policies canonical entity; no application DELETE."),
    _gov("v4_document_processing_issues", "V4 document.document_processing_issues canonical entity; no application DELETE."),
    _gov("v4_contract_relationships", "V4 contract.contract_relationships canonical entity; no application DELETE."),
    _gov("v4_contract_scopes", "V4 contract.contract_scopes canonical entity; no application DELETE."),
    _gov("v4_contract_line_scopes", "V4 contract.contract_line_scopes canonical entity; no application DELETE."),
    _gov("v4_contract_price_components", "V4 contract.contract_price_components canonical entity; no application DELETE."),
    _gov("v4_contract_delivery_terms", "V4 contract.contract_delivery_terms canonical entity; no application DELETE."),
    _gov("v4_contract_quality_terms", "V4 contract.contract_quality_terms canonical entity; no application DELETE."),
    _gov("v4_contract_payment_terms", "V4 contract.contract_payment_terms canonical entity; no application DELETE."),
    _gov("v4_contract_obligation_refs", "V4 contract.contract_obligation_refs canonical entity; no application DELETE."),
    _gov("v4_amendment_approvals", "V4 contract.amendment_approvals canonical entity; no application DELETE."),
    _imm("v4_contract_events", "V4 contract.contract_events immutable append-only ledger; no UPDATE/DELETE."),
    _gov("v4_contract_renewal_options", "V4 contract.contract_renewal_options canonical entity; no application DELETE."),
    _gov("v4_goods_catalog_items", "V4 commercial.goods_catalog_items canonical entity; no application DELETE."),
    _gov("v4_service_catalog_items", "V4 commercial.service_catalog_items canonical entity; no application DELETE."),
    _gov("v4_commodities", "V4 commercial.commodities canonical entity; no application DELETE."),
    _gov("v4_units_of_measure", "V4 commercial.units_of_measure canonical entity; no application DELETE."),
    _gov("v4_uom_conversions", "V4 commercial.uom_conversions canonical entity; no application DELETE."),
    _gov("v4_product_programs", "V4 commercial.product_programs canonical entity; no application DELETE."),
    _gov("v4_part_supplier_qualifications", "V4 commercial.part_supplier_qualifications canonical entity; no application DELETE."),
    _gov("v4_commercial_schedules", "V4 commercial.commercial_schedules canonical entity; no application DELETE."),
    _gov("v4_indexation_rules", "V4 commercial.indexation_rules canonical entity; no application DELETE."),
    _gov("v4_rebate_programs", "V4 commercial.rebate_programs canonical entity; no application DELETE."),
    _gov("v4_purchase_requisitions", "V4 procurement.purchase_requisitions canonical entity; no application DELETE."),
    _gov("v4_purchase_order_schedules", "V4 procurement.purchase_order_schedules canonical entity; no application DELETE."),
    _gov("v4_purchase_order_change_orders", "V4 procurement.purchase_order_change_orders canonical entity; no application DELETE."),
    _imm("v4_delivery_events", "V4 procurement.delivery_events immutable append-only ledger; no UPDATE/DELETE."),
    _gov("v4_returns_and_rejections", "V4 procurement.returns_and_rejections canonical entity; no application DELETE."),
    _gov("v4_quality_profiles", "V4 quality.quality_profiles canonical entity; no application DELETE."),
    _gov("v4_inspection_plans", "V4 quality.inspection_plans canonical entity; no application DELETE."),
    _gov("v4_inspection_measurements", "V4 quality.inspection_measurements canonical entity; no application DELETE."),
    _gov("v4_corrective_actions", "V4 quality.corrective_actions canonical entity; no application DELETE."),
    _gov("v4_quality_certificates", "V4 quality.quality_certificates canonical entity; no application DELETE."),
    _gov("v4_replacement_requests", "V4 quality.replacement_requests canonical entity; no application DELETE."),
    _gov("v4_replacement_receipts", "V4 quality.replacement_receipts canonical entity; no application DELETE."),
    _gov("v4_replacement_commercial_links", "V4 quality.replacement_commercial_links canonical entity; no application DELETE."),
    _gov("v4_functional_locations", "V4 maintenance.functional_locations canonical entity; no application DELETE."),
    _gov("v4_maintenance_plan_tasks", "V4 maintenance.maintenance_plan_tasks canonical entity; no application DELETE."),
    _gov("v4_work_order_operations", "V4 maintenance.work_order_operations canonical entity; no application DELETE."),
    _gov("v4_maintenance_acceptances", "V4 maintenance.maintenance_acceptances canonical entity; no application DELETE."),
    _imm("v4_downtime_events", "V4 maintenance.downtime_events immutable append-only ledger; no UPDATE/DELETE."),
    _gov("v4_invoice_tax_lines", "V4 finance.invoice_tax_lines canonical entity; no application DELETE."),
    _gov("v4_invoice_holds", "V4 finance.invoice_holds canonical entity; no application DELETE."),
    _gov("v4_credit_debit_note_lines", "V4 finance.credit_debit_note_lines canonical entity; no application DELETE."),
    _imm("v4_credit_recovery_events", "V4 finance.credit_recovery_events immutable append-only ledger; no UPDATE/DELETE."),
    _gov("v4_fx_calculations", "V4 finance.fx_calculations canonical entity; no application DELETE."),
    _gov("v4_financial_adjustments", "V4 finance.financial_adjustments canonical entity; no application DELETE."),
    _gov("v4_cost_allocations", "V4 finance.cost_allocations canonical entity; no application DELETE."),
    _gov("v4_trade_classifications", "V4 trade.trade_classifications canonical entity; no application DELETE."),
    _gov("v4_origin_determinations", "V4 trade.origin_determinations canonical entity; no application DELETE."),
    _gov("v4_customs_valuations", "V4 trade.customs_valuations canonical entity; no application DELETE."),
    _gov("v4_trade_entries", "V4 trade.trade_entries canonical entity; no application DELETE."),
    _gov("v4_trade_cost_components", "V4 trade.trade_cost_components canonical entity; no application DELETE."),
    _gov("v4_trade_rule_sources", "V4 trade.trade_rule_sources canonical entity; no application DELETE."),
    _gov("v4_trade_assessments", "V4 trade.trade_assessments canonical entity; no application DELETE."),
    _gov("v4_screening_sources", "V4 risk.screening_sources canonical entity; no application DELETE."),
    _gov("v4_screening_subjects", "V4 risk.screening_subjects canonical entity; no application DELETE."),
    _imm("v4_screening_runs", "V4 risk.screening_runs immutable append-only ledger; no UPDATE/DELETE."),
    _gov("v4_screening_reviews", "V4 risk.screening_reviews canonical entity; no application DELETE."),
    _gov("v4_beneficial_ownership_links", "V4 risk.beneficial_ownership_links canonical entity; no application DELETE."),
    _gov("v4_risk_assessments", "V4 risk.risk_assessments canonical entity; no application DELETE."),
    _gov("v4_risk_indicators", "V4 risk.risk_indicators canonical entity; no application DELETE."),
    _gov("v4_obligation_types", "V4 obligation.obligation_types canonical entity; no application DELETE."),
    _gov("v4_obligation_scopes", "V4 obligation.obligation_scopes canonical entity; no application DELETE."),
    _gov("v4_obligation_triggers", "V4 obligation.obligation_triggers canonical entity; no application DELETE."),
    _gov("v4_obligation_deadlines", "V4 obligation.obligation_deadlines canonical entity; no application DELETE."),
    _gov("v4_obligation_evidence_requirements", "V4 obligation.obligation_evidence_requirements canonical entity; no application DELETE."),
    _gov("v4_obligation_dependencies", "V4 obligation.obligation_dependencies canonical entity; no application DELETE."),
    _gov("v4_obligation_source_links", "V4 obligation.obligation_source_links canonical entity; no application DELETE."),
    _gov("v4_obligation_applicability_instances", "V4 obligation.obligation_applicability_instances canonical entity; no application DELETE."),
    _imm("v4_evidence_versions", "V4 evidence.evidence_versions immutable append-only ledger; no UPDATE/DELETE."),
    _gov("v4_evidence_requirements", "V4 evidence.evidence_requirements canonical entity; no application DELETE."),
    _gov("v4_evidence_assessments", "V4 evidence.evidence_assessments canonical entity; no application DELETE."),
    _gov("v4_evidence_conflicts", "V4 evidence.evidence_conflicts canonical entity; no application DELETE."),
    _imm("v4_evidence_provenance_events", "V4 evidence.evidence_provenance_events immutable append-only ledger; no UPDATE/DELETE."),
    _gov("v4_evaluation_targets", "V4 assurance.evaluation_targets canonical entity; no application DELETE."),
    _gov("v4_finding_evidence_links", "V4 assurance.finding_evidence_links canonical entity; no application DELETE."),
    _gov("v4_case_tasks", "V4 assurance.case_tasks canonical entity; no application DELETE."),
    _gov("v4_corrective_action_plans", "V4 assurance.corrective_action_plans canonical entity; no application DELETE."),
    _gov("v4_corrective_action_items", "V4 assurance.corrective_action_items canonical entity; no application DELETE."),
    _gov("v4_supplier_responses", "V4 assurance.supplier_responses canonical entity; no application DELETE."),
    _gov("v4_case_sla_policies", "V4 assurance.case_sla_policies canonical entity; no application DELETE."),
    _imm("v4_case_sla_events", "V4 assurance.case_sla_events immutable append-only ledger; no UPDATE/DELETE."),
    _gov("v4_communication_channels", "V4 communication.communication_channels canonical entity; no application DELETE."),
    _gov("v4_communication_templates", "V4 communication.communication_templates canonical entity; no application DELETE."),
    _imm("v4_communication_delivery_events", "V4 communication.communication_delivery_events immutable append-only ledger; no UPDATE/DELETE."),
    _gov("v4_communication_consents", "V4 communication.communication_consents canonical entity; no application DELETE."),
    _gov("v4_monitoring_subscriptions", "V4 monitoring.monitoring_subscriptions canonical entity; no application DELETE."),
    _imm("v4_monitoring_events", "V4 monitoring.monitoring_events immutable append-only ledger; no UPDATE/DELETE."),
    _gov("v4_impact_assessments", "V4 monitoring.impact_assessments canonical entity; no application DELETE."),
    _gov("v4_renewal_notice_calendars", "V4 monitoring.renewal_notice_calendars canonical entity; no application DELETE."),
    _gov("v4_obligation_deadline_instances", "V4 monitoring.obligation_deadline_instances canonical entity; no application DELETE."),
    _gov("v4_configuration_sets", "V4 configuration.configuration_sets canonical entity; no application DELETE."),
    _imm("v4_rule_versions", "V4 configuration.rule_versions immutable append-only ledger; no UPDATE/DELETE."),
    _gov("v4_kpi_definitions", "V4 configuration.kpi_definitions canonical entity; no application DELETE."),
    _gov("v4_configuration_approvals", "V4 configuration.configuration_approvals canonical entity; no application DELETE."),
    _gov("v4_scenario_definitions", "V4 configuration.scenario_definitions canonical entity; no application DELETE."),
    _imm("v4_scenario_runs", "V4 configuration.scenario_runs immutable append-only ledger; no UPDATE/DELETE."),
    _imm("v4_metric_snapshots", "V4 analytics.metric_snapshots immutable append-only ledger; no UPDATE/DELETE."),
    _gov("v4_supplier_scorecards", "V4 analytics.supplier_scorecards canonical entity; no application DELETE."),
    _gov("v4_report_definitions", "V4 analytics.report_definitions canonical entity; no application DELETE."),
    _imm("v4_report_runs", "V4 analytics.report_runs immutable append-only ledger; no UPDATE/DELETE."),
    _imm("v4_data_lineage_edges", "V4 analytics.data_lineage_edges immutable append-only ledger; no UPDATE/DELETE."),
    # ── Category C: Ephemeral Operational & Auth Tables (3) ──────────────────
    _eph("idempotency_keys", "API idempotency response cache; written once per key, no UPDATE or DELETE in app code."),
    _eph("login_attempts", "Authentication brute-force rate-limit log; append-only reads/inserts in app code."),
    _eph("revoked_tokens", "JWT JTI revocation registry; append-only reads/inserts in app code."),
)

# Explicit sequence allowlist (all 59 tables use UUID PKs; empty by design)
SEQUENCE_PRIVILEGE_POLICY: tuple[SequencePrivilegeSpec, ...] = ()

POLICY_BY_TABLE: dict[str, TablePrivilegeSpec] = {
    spec.table_name: spec for spec in TABLE_PRIVILEGE_POLICY
}


def validate_policy_integrity() -> None:
    """Validate internal consistency of the centralized privilege policy."""
    if len(POLICY_BY_TABLE) != len(TABLE_PRIVILEGE_POLICY):
        raise ValueError("Duplicate table_name entries detected in TABLE_PRIVILEGE_POLICY.")
    for spec in TABLE_PRIVILEGE_POLICY:
        if spec.allow_delete:
            raise ValueError(
                f"Table '{spec.table_name}' has allow_delete=True without an approved exception."
            )
        if spec.classification == TablePrivilegeClass.IMMUTABLE_APPEND_ONLY and spec.allow_update:
            raise ValueError(
                f"Immutable/append-only table '{spec.table_name}' must not allow UPDATE."
            )


def validate_all_tables_classified(db_tables: set[str]) -> list[TablePrivilegeSpec]:
    """Fail closed if any public application table in PostgreSQL lacks an explicit policy entry."""
    validate_policy_integrity()
    ignored = {"alembic_version"}
    app_tables = db_tables - ignored
    unclassified = sorted(app_tables - set(POLICY_BY_TABLE.keys()))
    if unclassified:
        raise UnclassifiedTableError(
            f"Unclassified application table(s) missing from TABLE_PRIVILEGE_POLICY: {unclassified}. "
            "Every application table must be explicitly classified before granting runtime privileges."
        )
    return [POLICY_BY_TABLE[t] for t in sorted(app_tables)]
