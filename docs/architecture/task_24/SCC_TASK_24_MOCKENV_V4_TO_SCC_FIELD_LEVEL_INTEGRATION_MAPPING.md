# Task 24 — MockEnv V4 to SCC Field-Level Integration Mapping

**Status:** Documentation-only baseline; implementation not authorised by this task.
**MockEnv source:** `Aneesha0503/MockEnv_SCC` — branch `main`, reviewed head `06527b9925ddd23e4b7183d73ef286069778f9eb`.
**SCC consumer:** `Aneesha0503/supplier-contract-control` — branch `main` at review time.

## 1. Executive conclusion

MockEnv V4 defines 149 source-side tables across 13 schemas, plus `public.v4_simulation_state` (runtime simulation state). SCC has meaningful canonical coverage for supplier, contract/version/amendment, PO, GRN, inspection, NCR, invoice, payment, documents, email and several service entities. It does not have a one-to-one canonical destination for most of the 149 source tables.

**The source API is narrower than the database.** The current `/api/v1/v4/source` router exposes 20 routes, but most routes expose only a subset of the underlying tables. Database existence is not evidence that SCC can currently ingest the records.

**Recommendation:** build a dedicated MockEnv V4 compatibility connector that translates only supported API payloads into SCC's existing ingestion envelopes. Keep source-only IAM, simulation, master reference and operational detail in MockEnv unless an SCC assurance use case justifies a reviewed extension. Do not connect directly to the MockEnv database.

## 2. Classification definitions

- **Direct foundation:** a corresponding SCC ORM entity and normalizer path exists; still requires explicit payload mapping and integration tests.
- **Partial:** SCC has a related entity or fields, but cannot represent the full source semantics or relationships without loss.
- **Extension required:** no suitable SCC destination or insufficient entity structure.
- **Source-side:** operational/mock-environment administration data should remain in MockEnv; not a candidate for routine SCC ingestion.

## 3. SCC model inventory inspected

SCC ORM model declarations reviewed: `entities.py`, `canonical.py`, and `services.py`. The following destinations are present:

- `approval_workflows` — `ApprovalWorkflow` (22 mapped fields).
- `assurance_cases` — `AssuranceCase` (24 mapped fields).
- `assurance_checks` — `AssuranceCheck` (14 mapped fields).
- `assurance_runs` — `AssuranceRun` (28 mapped fields).
- `audit_logs` — `AuditLog` (16 mapped fields).
- `contract_amendments` — `ContractAmendment` (37 mapped fields).
- `contract_versions` — `ContractVersion` (40 mapped fields).
- `contracts` — `Contract` (37 mapped fields).
- `correlation_links` — `CorrelationLink` (18 mapped fields).
- `documents` — `Document` (40 mapped fields).
- `email_attachments` — `EmailAttachment` (14 mapped fields).
- `evidence_items` — `EvidenceItem` (35 mapped fields).
- `external_entity_mappings` — `ExternalEntityMapping` (25 mapped fields).
- `external_master_mappings` — `ExternalMasterMapping` (24 mapped fields).
- `goods_receipt_lines` — `GoodsReceiptLine` (15 mapped fields).
- `goods_receipts` — `GoodsReceipt` (22 mapped fields).
- `idempotency_keys` — `IdempotencyKey` (8 mapped fields).
- `ingestion_batches` — `IngestionBatch` (18 mapped fields).
- `ingestion_events` — `IngestionEvent` (22 mapped fields).
- `legal_entities` — `LegalEntity` (8 mapped fields).
- `login_attempts` — `LoginAttempt` (5 mapped fields).
- `non_conformance_reports` — `NonConformanceReport` (29 mapped fields).
- `obligations` — `Obligation` (46 mapped fields).
- `organization_settings` — `OrganizationSetting` (11 mapped fields).
- `organizations` — `Organization` (7 mapped fields).
- `payment_references` — `PaymentReference` (20 mapped fields).
- `plants` — `Plant` (7 mapped fields).
- `purchase_order_lines` — `PurchaseOrderLine` (21 mapped fields).
- `purchase_orders` — `PurchaseOrder` (24 mapped fields).
- `quality_inspections` — `QualityInspection` (31 mapped fields).
- `quarantined_records` — `QuarantinedRecord` (18 mapped fields).
- `recovery_claims` — `RecoveryClaim` (15 mapped fields).
- `revoked_tokens` — `RevokedToken` (6 mapped fields).
- `service_entry_lines` — `ServiceEntryLine` (25 mapped fields).
- `service_entry_sheets` — `ServiceEntrySheet` (34 mapped fields).
- `service_incidents` — `ServiceIncident` (33 mapped fields).
- `service_milestones` — `ServiceMilestone` (34 mapped fields).
- `service_rate_cards` — `ServiceRateCard` (34 mapped fields).
- `service_sla_definitions` — `ServiceSlaDefinition` (40 mapped fields).
- `service_sla_measurements` — `ServiceSlaMeasurement` (32 mapped fields).
- `service_timesheets` — `ServiceTimesheet` (36 mapped fields).
- `service_work_orders` — `ServiceWorkOrder` (36 mapped fields).
- `source_sync_checkpoints` — `SourceSyncCheckpoint` (10 mapped fields).
- `source_systems` — `SourceSystem` (16 mapped fields).
- `supplier_email_messages` — `SupplierEmailMessage` (29 mapped fields).
- `supplier_invoice_lines` — `SupplierInvoiceLine` (27 mapped fields).
- `supplier_invoices` — `SupplierInvoice` (38 mapped fields).
- `suppliers` — `Supplier` (39 mapped fields).
- `transactions` — `Transaction` (19 mapped fields).
- `users` — `User` (9 mapped fields).

SCC integration normalizer dispatch supports: `SUPPLIER`, `SUPPLIER_REF`, `MASTER_MAPPING`, `PURCHASE_ORDER`, `GOODS_RECEIPT`, `QUALITY_INSPECTION`, `NCR`, `SUPPLIER_INVOICE`, `PAYMENT_REFERENCE`, `EMAIL_MESSAGE`, `DOCUMENT`, `SERVICE_RATE_CARD`, `SERVICE_SLA_DEFINITION`, `SERVICE_WORK_ORDER`, `SERVICE_MILESTONE`, `SERVICE_ENTRY_SHEET`, `SERVICE_TIMESHEET`, `SERVICE_INCIDENT`, and `SERVICE_SLA_MEASUREMENT`.

The source API does not currently expose all of those service entity types. In particular, the MockEnv DDL/API reviewed here contains no dedicated service SLA measurement table or route, and no route for SCC's rate-card, SLA-definition, milestone, timesheet or incident event types.

## 4. Complete 149-table source-to-SCC crosswalk

The column list is the source DDL inventory. SCC destination is the candidate target identified from current ORM models. `Partial` and `Extension required` rows must not be treated as lossless mappings.

| # | MockEnv source table | Source columns | SCC destination | Status | Mapping notes |
|---:|---|---|---|---|---|
| 1 | `platform.tenants` | `id`, `tenant_key`, `name`, `status`, `residency_policy_id`, `default_currency`, `default_language`, `hq_timezone`, `created_at`, `updated_at` | organizations | **Partial** | Tenant-to-organisation mapping is a governance boundary; never equate IDs. |
2 | `platform.tenant_regions` | `id`, `tenant_id`, `region_code`, `purpose`, `status`, `created_at` | No direct model | **Source-side** | **Residency/region configuration remains source-side unless SCC tenancy governance requires selected fields.** |
| 3 | `platform.users` | `id`, `tenant_id`, `external_subject`, `email`, `display_name`, `status`, `created_at` | users | **Partial** | External subject and identity provider fields do not align directly; no password import. |
4 | `platform.groups` | `id`, `tenant_id`, `group_key`, `name`, `created_at` | No direct model | **Source-side** | **Source IAM group model.** |
| 5 | `platform.roles` | `id`, `tenant_id`, `role_key`, `name`, `scope_type`, `created_at` | users / authorization | **Partial** | Role scope and tenant bindings differ; map only if SCC needs actor attribution. |
6 | `platform.permissions` | `id`, `permission_key`, `resource`, `action`, `created_at` | No direct model | **Source-side** | **Source IAM permission catalogue.** |
7 | `platform.group_memberships` | `id`, `tenant_id`, `user_id`, `group_id`, `valid_from`, `valid_to` | No direct model | **Source-side** | **Source IAM membership.** |
8 | `platform.role_bindings` | `id`, `tenant_id`, `principal_type`, `principal_id`, `role_id`, `scope_type`, `scope_id`, `valid_from`, `valid_to` | No direct model | **Source-side** | **Source IAM scoped bindings.** |
| 9 | `platform.service_accounts` | `id`, `tenant_id`, `account_key`, `credential_ref`, `status`, `created_at` | source_systems configuration | **Partial** | credential_ref must never be copied as a secret; use secret reference only. |
| 10 | `platform.audit_events` | `id`, `tenant_id`, `actor`, `action`, `resource_type`, `resource_id`, `occurred_at`, `correlation_id`, `details` | audit_logs | **Partial** | Source audit events are provenance, not SCC audit actions; preserve as source evidence. |
| 11 | `platform.retention_policies` | `id`, `tenant_id`, `record_class`, `retention_days`, `legal_hold_rule`, `created_at` | organization_settings / governance | **Partial** | No one-to-one retention-policy entity. |
12 | `platform.legal_holds` | `id`, `tenant_id`, `scope_type`, `scope_id`, `reason`, `valid_from`, `valid_to` | No direct model | **Extension required** | **SCC legal hold model not identified.** |
| 13 | `organisation.organisations` | `id`, `tenant_id`, `parent_id`, `org_code`, `organisation_type`, `name`, `created_at` | organizations | **Partial** | Source organisation hierarchy exceeds SCC's current organization fields. |
| 14 | `organisation.legal_entities` | `id`, `tenant_id`, `organisation_id`, `entity_code`, `legal_name`, `registration_country`, `registration_no`, `functional_currency`, `is_buyer`, `status`, `created_at` | legal_entities | **Direct foundation** | Map entity code/name/country/currency; source registration number requires target-field decision. |
15 | `organisation.business_units` | `id`, `tenant_id`, `legal_entity_id`, `parent_id`, `code`, `name`, `created_at` | No direct model | **Extension required** | **No dedicated business-unit hierarchy model.** |
| 16 | `organisation.geographies` | `id`, `tenant_id`, `parent_id`, `geography_type`, `iso_code`, `name`, `timezone`, `default_currency` | plants / reference data | **Partial** | Geography hierarchy, timezone and currency are not fully represented. |
| 17 | `organisation.sites` | `id`, `tenant_id`, `legal_entity_id`, `geography_id`, `site_code`, `name`, `site_type`, `timezone`, `status`, `created_at` | plants | **Partial** | Map site_code/name/timezone/legal entity; preserve site_type/status as provenance or extend. |
18 | `organisation.site_addresses` | `id`, `tenant_id`, `site_id`, `address_type`, `address_fields`, `valid_from`, `valid_to` | No direct model | **Extension required** | **No dedicated temporal site-address entity.** |
19 | `organisation.site_relationships` | `id`, `tenant_id`, `from_site_id`, `to_site_id`, `relationship_type`, `valid_from`, `valid_to` | No direct model | **Extension required** | **No dedicated site relationship entity.** |
20 | `organisation.site_calendars` | `id`, `tenant_id`, `site_id`, `calendar_code`, `timezone`, `working_days`, `holidays`, `valid_from`, `valid_to` | No direct model | **Extension required** | **No dedicated calendar entity.** |
21 | `organisation.cost_centres` | `id`, `tenant_id`, `legal_entity_id`, `code`, `name`, `valid_from`, `valid_to` | No direct model | **Extension required** | **No dedicated cost-centre entity.** |
| 22 | `organisation.procurement_categories` | `id`, `tenant_id`, `parent_id`, `category_code`, `category_type`, `name` | suppliers.category / reference | **Partial** | Hierarchical category semantics exceed supplier.category. |
| 23 | `organisation.organisation_site_assignments` | `id`, `tenant_id`, `organisation_id`, `site_id`, `assignment_type`, `valid_from`, `valid_to` | plants / organization relationships | **Partial** | No temporal assignment entity. |
| 24 | `commercial.units_of_measure` | `id`, `tenant_id`, `uom_code`, `dimension`, `precision` | UOM normalization | **Partial** | SCC normalizer supports UOM normalization; no independent tenant-scoped UOM catalogue model identified. |
| 25 | `commercial.uom_conversions` | `id`, `tenant_id`, `from_uom`, `to_uom`, `factor`, `valid_from`, `valid_to` | UOM normalization | **Partial** | SCC conversion rules are applied by normalizer; source conversion registry needs explicit import contract. |
26 | `commercial.commodities` | `id`, `tenant_id`, `parent_id`, `commodity_code`, `name`, `risk_class` | No direct model | **Extension required** | **Commodity hierarchy and risk class not modelled as dedicated entities.** |
| 27 | `commercial.goods_catalog_items` | `id`, `tenant_id`, `item_code`, `description`, `commodity_id`, `base_uom`, `hs_code_default`, `status` | purchase_order_lines.material_sku | **Partial** | Item code maps to SKU; commodity/HS/default UOM require additional reference fields. |
| 28 | `commercial.service_catalog_items` | `id`, `tenant_id`, `service_code`, `description`, `service_family`, `unit_of_measure`, `status` | service_rate_cards / service_work_orders | **Partial** | Service code maps; family and catalogue status not first-class. |
29 | `commercial.product_programs` | `id`, `tenant_id`, `program_code`, `name`, `vehicle_platform`, `lifecycle_stage` | No direct model | **Extension required** | **Vehicle programme/lifecycle data not represented.** |
30 | `commercial.part_supplier_qualifications` | `id`, `tenant_id`, `supplier_site_id`, `item_id`, `program_id`, `qualification_status`, `valid_from`, `valid_to` | No direct model | **Extension required** | **Supplier-site-item-program qualification needs dedicated relation.** |
| 31 | `commercial.commercial_schedules` | `id`, `tenant_id`, `contract_line_id`, `schedule_type`, `quantity_value`, `monetary_value`, `currency`, `period_from`, `period_to` | contracts / service rate cards | **Partial** | Schedule period/quantity/monetary terms require explicit mapping. |
| 32 | `commercial.indexation_rules` | `id`, `tenant_id`, `pricing_term_id`, `index_key`, `formula`, `reset_frequency` | contracts pricing metadata | **Extension required** | No dedicated indexation rule model. |
| 33 | `commercial.rebate_programs` | `id`, `tenant_id`, `contract_id`, `rebate_type`, `threshold_amount`, `rate`, `currency`, `calculation_basis`, `period_from`, `period_to` | recovery_claims / contract metadata | **Partial** | Rebate calculation and period terms require explicit extension or retained source evidence. |
| 34 | `supplier.suppliers` | `id`, `tenant_id`, `supplier_number`, `legal_name`, `parent_supplier_id`, `lifecycle_status`, `source_system_key`, `source_record_key`, `created_at`, `updated_at` | suppliers | **Direct foundation** | supplier_number→code; lifecycle_status→status; source_record_key→external_record_id candidate. |
| 35 | `supplier.supplier_legal_entities` | `id`, `tenant_id`, `supplier_id`, `entity_code`, `legal_name`, `country_code`, `registration_id`, `tax_id_token`, `incorporation_date`, `source_system_key`, `source_record_key`, `created_at` | legal_entities / supplier metadata | **Partial** | Supplier legal entity is not the buyer LegalEntity; separate supplier-side identity mapping required. |
| 36 | `supplier.supplier_sites` | `id`, `tenant_id`, `supplier_legal_entity_id`, `site_code`, `name`, `site_type`, `geography_id`, `timezone`, `created_at` | plants / supplier metadata | **Partial** | Supplier site is not buyer plant; preserve distinct identity and mapping. |
37 | `supplier.supplier_addresses` | `id`, `tenant_id`, `supplier_site_id`, `address_type`, `address_fields`, `valid_from`, `valid_to` | No direct model | **Extension required** | **No dedicated supplier address entity.** |
| 38 | `supplier.supplier_contacts` | `id`, `tenant_id`, `supplier_id`, `contact_role`, `full_name`, `email`, `communication_preference` | Supplier.primary_contact | **Partial** | Multiple contacts and preferences are not represented. |
| 39 | `supplier.supplier_categories` | `id`, `tenant_id`, `category_code`, `category_family`, `name` | Supplier.category | **Partial** | Category family and taxonomy require mapping policy. |
| 40 | `supplier.supplier_category_assignments` | `id`, `tenant_id`, `supplier_id`, `category_id`, `valid_from`, `valid_to`, `source` | Supplier.category | **Partial** | Temporal multi-category assignments not represented. |
| 41 | `supplier.supplier_capabilities` | `id`, `tenant_id`, `supplier_id`, `capability_type`, `capability_code`, `evidence_document_id` | Supplier metadata / documents | **Partial** | Capability-to-evidence relation requires extension. |
42 | `supplier.supplier_relationships` | `id`, `tenant_id`, `from_supplier_id`, `to_supplier_id`, `relationship_type`, `valid_from`, `valid_to` | No direct model | **Extension required** | **Parent/affiliate relationship not modelled as a dedicated relation.** |
| 43 | `supplier.supplier_buyer_relationships` | `id`, `tenant_id`, `supplier_id`, `buyer_legal_entity_id`, `business_unit_id`, `relationship_status`, `valid_from`, `valid_to` | ExternalEntityMapping | **Partial** | Buyer/legal-entity relationship and status/validity not fully represented. |
44 | `supplier.supplier_site_approvals` | `id`, `tenant_id`, `supplier_site_id`, `buyer_legal_entity_id`, `category_id`, `approval_status`, `valid_from`, `valid_to` | No direct model | **Extension required** | **Site/category-specific approval entity missing.** |
| 45 | `supplier.supplier_certifications` | `id`, `tenant_id`, `supplier_id`, `supplier_site_id`, `certification_type`, `certificate_no`, `issuer`, `status`, `valid_from`, `valid_to` | documents / Supplier metadata | **Partial** | Certification status, issuer and validity need structured target. |
| 46 | `supplier.supplier_risk_profiles` | `id`, `tenant_id`, `supplier_id`, `risk_domain`, `assessment_status`, `risk_tier`, `assessed_at`, `source_system_key` | Supplier.risk_level | **Partial** | Risk domain and assessment history not represented in full. |
| 47 | `supplier.supplier_status_history` | `id`, `tenant_id`, `supplier_id`, `from_status`, `to_status`, `reason`, `effective_at` | Supplier.status | **Partial** | Temporal history not represented as separate entity. |
| 48 | `supplier.supplier_financial_profiles` | `id`, `tenant_id`, `supplier_legal_entity_id`, `currency`, `payment_terms_ref`, `verification_status` | Supplier financial metadata | **Partial** | Payment terms and verification status need explicit mapping. |
| 49 | `document.document_assets` | `id`, `tenant_id`, `logical_document_key`, `version_key`, `version_no`, `title`, `storage_ref`, `sha256`, `media_type`, `language`, `authority_status`, `issue_date`, `source_system_key`, `source_record_key`, `created_at` | documents | **Direct foundation** | storage_ref/hash/media/authority require controlled mapping to storage and verification fields. |
| 50 | `document.document_relations` | `id`, `tenant_id`, `from_document_id`, `to_document_id`, `relation_type`, `valid_from`, `valid_to` | documents.superseded_by_id / evidence | **Partial** | Generic typed document relationships exceed supersession link. |
| 51 | `document.document_extraction_runs` | `id`, `tenant_id`, `document_version_id`, `run_no`, `parser_version`, `model_version`, `output_hash`, `created_at` | Document extraction provenance | **Partial** | No dedicated extraction-run model identified. |
| 52 | `document.document_sections` | `id`, `tenant_id`, `extraction_run_id`, `section_path`, `page_range`, `text_hash` | Document extraction provenance | **Extension required** | Section/page structure not represented as independent model. |
| 53 | `document.document_classifications` | `id`, `tenant_id`, `document_version_id`, `classification`, `language`, `sensitivity`, `confidence` | documents.category / verification_state | **Partial** | Classification, sensitivity and confidence need explicit fields. |
| 54 | `document.extracted_facts` | `id`, `tenant_id`, `extraction_run_id`, `fact_type`, `value`, `confidence`, `evidence_span`, `review_status` | evidence_items | **Partial** | Facts require reviewed evidence mapping and provenance. |
| 55 | `document.extracted_clauses` | `id`, `tenant_id`, `document_version_id`, `clause_ref`, `clause_type`, `text`, `page_range`, `review_status` | obligations | **Partial** | Clause text is candidate evidence; it must not become an authoritative obligation without SCC review/approval. |
56 | `document.document_access_policies` | `id`, `tenant_id`, `document_id`, `classification`, `access_scope`, `retention_policy_id` | No direct model | **Extension required** | **No document-level access-policy entity identified.** |
| 57 | `document.document_processing_issues` | `id`, `tenant_id`, `document_version_id`, `issue_type`, `severity`, `status` | quarantined_records / document status | **Partial** | Document processing issue taxonomy differs from ingestion quarantine. |
| 58 | `contract.contracts` | `id`, `tenant_id`, `contract_number`, `title`, `contract_family`, `governing_buyer_entity_id`, `primary_supplier_id`, `currency`, `status`, `source_system_key`, `source_record_key`, `created_at`, `updated_at` | contracts | **Direct foundation** | primary_supplier_id and governing_buyer_entity_id require identity resolution. |
| 59 | `contract.contract_parties` | `id`, `tenant_id`, `contract_id`, `party_type`, `party_id`, `role`, `valid_from`, `valid_to` | contracts / legal_entities | **Partial** | Party polymorphism and role validity need explicit mapping. |
| 60 | `contract.contract_versions` | `id`, `tenant_id`, `contract_id`, `version_no`, `document_version_id`, `signature_status`, `executed_at`, `valid_from`, `valid_to` | contract_versions | **Direct foundation** | version_no/signature_status/document_version_id require explicit target mapping. |
| 61 | `contract.contract_relationships` | `id`, `tenant_id`, `from_contract_id`, `to_contract_id`, `relationship_type` | contracts.parent_contract_id | **Partial** | Typed many-to-many relationship not represented. |
| 62 | `contract.contract_scopes` | `id`, `tenant_id`, `contract_version_id`, `scope_type`, `scope_id`, `inclusion_mode`, `valid_from`, `valid_to` | contracts.covered_plants / obligations | **Partial** | Typed scopes and inclusion mode not represented. |
| 63 | `contract.contract_lines` | `id`, `tenant_id`, `contract_version_id`, `line_no`, `line_type`, `goods_item_id`, `service_item_id`, `description`, `uom_code` | Contract.price_schedule / obligations | **Partial** | No dedicated ContractLine model identified; material commercial lines cannot be losslessly persisted. |
64 | `contract.contract_line_scopes` | `id`, `tenant_id`, `contract_line_id`, `scope_type`, `scope_id`, `valid_from`, `valid_to` | No direct model | **Extension required** | **No contract-line scope relation.** |
| 65 | `contract.contract_pricing_terms` | `id`, `tenant_id`, `contract_line_id`, `pricing_method`, `currency`, `unit_amount`, `formula_ref`, `valid_from`, `valid_to` | Contract.price_schedule | **Partial** | Effective-dated line-level price terms need dedicated model. |
66 | `contract.contract_price_components` | `id`, `tenant_id`, `pricing_term_id`, `component_type`, `basis`, `rate`, `cap_floor` | No direct model | **Extension required** | **Price components and cap/floor terms absent.** |
| 67 | `contract.contract_delivery_terms` | `id`, `tenant_id`, `contract_version_id`, `incoterm`, `delivery_point`, `lead_time_days`, `valid_from`, `valid_to` | Contract / Obligation | **Partial** | Incoterm/delivery point/lead-time need structured obligation mapping. |
| 68 | `contract.contract_service_terms` | `id`, `tenant_id`, `contract_line_id`, `service_metric`, `target_value`, `measurement_window` | obligations / service_sla_definitions | **Partial** | Service metric and measurement window require reviewed obligation/SLA mapping. |
| 69 | `contract.contract_quality_terms` | `id`, `tenant_id`, `contract_line_id`, `quality_requirement`, `acceptance_rule`, `severity` | obligations | **Partial** | Quality acceptance rules require obligation extraction/authority review. |
| 70 | `contract.contract_warranty_terms` | `id`, `tenant_id`, `contract_line_id`, `warranty_type`, `duration_months`, `trigger_event`, `remedy` | obligations / assurance cases | **Partial** | Warranty duration/remedy/trigger are not first-class contract terms. |
| 71 | `contract.contract_payment_terms` | `id`, `tenant_id`, `contract_version_id`, `trigger_type`, `net_days`, `retainage_pct`, `early_pay_discount_pct` | Contract.payment_terms / obligations | **Partial** | Trigger and retainage/discount fields need extension. |
| 72 | `contract.contract_obligation_refs` | `id`, `tenant_id`, `contract_version_id`, `clause_id`, `obligation_key`, `authority_status` | obligations | **Partial** | Clause ID and authority status need provenance and approval mapping. |
| 73 | `contract.contract_amendments` | `id`, `tenant_id`, `contract_id`, `amendment_number`, `amendment_type`, `status`, `proposed_effective_date`, `executed_at`, `document_version_id` | contract_amendments | **Direct foundation** | Amendment execution/authority fields need semantic validation. |
| 74 | `contract.amendment_parties` | `id`, `tenant_id`, `amendment_id`, `party_id`, `role`, `signatory_name`, `signature_status`, `signed_at`, `is_authorized_signatory` | ContractAmendment | **Partial** | Signatory authority and signature evidence require explicit mapping. |
| 75 | `contract.amendment_changes` | `id`, `tenant_id`, `amendment_id`, `target_type`, `target_id`, `operation`, `before_value`, `after_value` | ContractVersion / ContractAmendment | **Partial** | Before/after change structure needs preservation. |
| 76 | `contract.amendment_approvals` | `id`, `tenant_id`, `amendment_id`, `approval_stage`, `approver_scope`, `decision`, `decided_at` | approval_workflows | **Partial** | Approval stages and approver scope differ from SCC workflow schema. |
| 77 | `contract.contract_events` | `id`, `tenant_id`, `contract_id`, `event_type`, `actor`, `occurred_at`, `source_ref` | audit_logs / contract provenance | **Partial** | Source event history must remain distinguishable from SCC audit history. |
| 78 | `contract.contract_obligations_snapshots` | `id`, `tenant_id`, `contract_id`, `as_of_date`, `resolution_hash`, `included_versions` | ContractVersion.obligations_snapshot | **Partial** | Resolution hash and included version list need snapshot provenance. |
| 79 | `contract.contract_renewal_options` | `id`, `tenant_id`, `contract_version_id`, `option_type`, `notice_period_days`, `exercise_from`, `exercise_to` | obligations | **Partial** | Renewal notice and exercise window require explicit obligation mapping. |
| 80 | `contract.contract_disputes` | `id`, `tenant_id`, `contract_id`, `amendment_id`, `dispute_type`, `status`, `resolution` | assurance_cases | **Partial** | A source dispute is not automatically an SCC assurance case. |
81 | `procurement.purchase_requisitions` | `id`, `tenant_id`, `pr_number`, `buyer_entity_id`, `requester_scope`, `currency`, `status`, `source_system_key`, `source_record_key`, `created_at` | No direct model | **Extension required** | **No requisition model.** |
| 82 | `procurement.purchase_orders` | `id`, `tenant_id`, `po_number`, `contract_id`, `buyer_entity_id`, `supplier_legal_entity_id`, `currency`, `order_date`, `status`, `source_system_key`, `source_record_key`, `created_at`, `updated_at` | purchase_orders | **Direct foundation** | supplier legal entity and buyer entity IDs need mapping; PO header fields are close. |
| 83 | `procurement.purchase_order_lines` | `id`, `tenant_id`, `purchase_order_id`, `contract_line_id`, `line_no`, `line_type`, `goods_item_id`, `service_item_id`, `description`, `quantity`, `uom_code`, `unit_price`, `line_total` | purchase_order_lines | **Direct foundation** | goods/service item IDs and line amount need typed mapping. |
| 84 | `procurement.purchase_order_schedules` | `id`, `tenant_id`, `po_line_id`, `schedule_no`, `site_id`, `due_date`, `quantity` | purchase_order_lines.expected_delivery_date | **Partial** | Multiple schedule rows per line cannot be represented by one date. |
| 85 | `procurement.purchase_order_change_orders` | `id`, `tenant_id`, `purchase_order_id`, `revision`, `change_type`, `approval_status`, `effective_at` | purchase_orders provenance | **Extension required** | Revision/change-order approval history not represented. |
| 86 | `procurement.goods_receipts` | `id`, `tenant_id`, `purchase_order_id`, `receiving_site_id`, `receipt_no`, `received_at`, `status`, `source_system_key`, `source_record_key` | goods_receipts | **Direct foundation** | receipt header maps; receiving site requires plant identity mapping. |
| 87 | `procurement.goods_receipt_lines` | `id`, `tenant_id`, `goods_receipt_id`, `po_line_id`, `quantity_received`, `quantity_accepted`, `quantity_rejected`, `quantity_quarantined` | goods_receipt_lines | **Direct foundation** | quantity_received/accepted/rejected map; preserve quarantined quantity as extension/raw provenance. |
| 88 | `procurement.service_entries` | `id`, `tenant_id`, `purchase_order_id`, `service_site_id`, `entry_no`, `period_from`, `period_to`, `submitted_by`, `status`, `source_system_key` | service_entry_sheets | **Partial** | entry header maps; accepted/rejected totals and submission provenance need mapping. |
| 89 | `procurement.service_entry_lines` | `id`, `tenant_id`, `service_entry_id`, `po_line_id`, `quantity`, `milestone_ref`, `acceptance_status` | service_entry_lines | **Partial** | line mapping needs rate/milestone and quantity status semantics. |
90 | `procurement.delivery_events` | `id`, `tenant_id`, `po_schedule_id`, `event_type`, `occurred_at`, `quantity`, `location` | No direct model | **Extension required** | **Delivery event stream not represented as dedicated entity.** |
| 91 | `procurement.returns_and_rejections` | `id`, `tenant_id`, `receipt_line_id`, `quantity`, `reason`, `disposition`, `source_ref` | NCR / goods receipt provenance | **Partial** | Return disposition/quantity is not a first-class return model. |
92 | `quality.quality_profiles` | `id`, `tenant_id`, `supplier_site_id`, `item_id`, `program_id`, `status`, `valid_from`, `valid_to` | No direct model | **Extension required** | **Supplier-site-item-program quality profile missing.** |
93 | `quality.inspection_plans` | `id`, `tenant_id`, `plan_code`, `plan_type`, `scope`, `revision` | No direct model | **Extension required** | **Inspection plan/revision not represented.** |
| 94 | `quality.inspections` | `id`, `tenant_id`, `inspection_no`, `supplier_site_id`, `site_id`, `receipt_line_id`, `inspection_type`, `result`, `inspected_at`, `source_system_key`, `source_record_key` | quality_inspections | **Direct foundation** | result and measurement detail require field mapping. |
| 95 | `quality.inspection_measurements` | `id`, `tenant_id`, `inspection_id`, `characteristic`, `measured_value`, `lower_limit`, `upper_limit`, `uom_code`, `passed` | quality_inspections.measured_spec | **Partial** | Multiple characteristics and limits cannot be represented by one measured_spec field. |
| 96 | `quality.nonconformance_reports` | `id`, `tenant_id`, `ncr_no`, `inspection_id`, `item_id`, `defect_code`, `severity`, `status` | non_conformance_reports | **Direct foundation** | inspection linkage and defect/status fields map. |
97 | `quality.corrective_actions` | `id`, `tenant_id`, `ncr_id`, `action_type`, `owner_scope`, `due_at`, `status` | No direct model | **Extension required** | **Dedicated CAPA action/owner/due date model missing.** |
| 98 | `quality.quality_certificates` | `id`, `tenant_id`, `supplier_site_id`, `certificate_type`, `certificate_no`, `issuer`, `status`, `valid_from`, `valid_to`, `document_id` | documents / Supplier | **Partial** | Certificate validity and issuer require structured certification model. |
| 99 | `quality.warranty_claims` | `id`, `tenant_id`, `claim_no`, `supplier_id`, `contract_id`, `item_id`, `failure_date`, `claim_status`, `source_system_key` | assurance_cases / recovery_claims | **Partial** | Warranty claim semantics need separate claim type and lineage. |
| 100 | `quality.replacement_requests` | `id`, `tenant_id`, `warranty_claim_id`, `request_no`, `original_delivery_ref`, `quantity`, `due_date`, `approval_status` | recovery_claims | **Partial** | Replacement quantity and due-date are not represented. |
| 101 | `quality.replacement_receipts` | `id`, `tenant_id`, `replacement_request_id`, `receipt_line_id`, `accepted_quantity`, `received_at` | goods_receipts / evidence_items | **Partial** | Replacement receipt needs explicit lineage. |
| 102 | `quality.replacement_commercial_links` | `id`, `tenant_id`, `replacement_request_id`, `po_line_id`, `invoice_line_id`, `credit_line_id` | evidence_items / recovery_claims | **Partial** | Cross-link to PO/invoice/credit line must be preserved explicitly. |
| 103 | `maintenance.functional_locations` | `id`, `tenant_id`, `parent_id`, `site_id`, `location_code`, `name` | plants / assets | **Extension required** | No functional location hierarchy model. |
104 | `maintenance.assets` | `id`, `tenant_id`, `asset_tag`, `site_id`, `functional_location_id`, `asset_class`, `criticality` | No direct model | **Extension required** | **No dedicated asset model.** |
105 | `maintenance.maintenance_plans` | `id`, `tenant_id`, `asset_id`, `plan_code`, `plan_type`, `frequency`, `valid_from`, `valid_to` | No direct model | **Extension required** | **No maintenance plan model.** |
106 | `maintenance.maintenance_plan_tasks` | `id`, `tenant_id`, `maintenance_plan_id`, `task_code`, `task_description`, `mandatory` | No direct model | **Extension required** | **No maintenance plan task model.** |
| 107 | `maintenance.work_orders` | `id`, `tenant_id`, `work_order_no`, `asset_id`, `site_id`, `contract_id`, `work_type`, `status`, `scheduled_date`, `source_system_key`, `source_record_key` | service_work_orders | **Partial** | Maintenance work order is asset-centred; SCC service work order has supplier/contract/PO semantics. |
| 108 | `maintenance.work_order_operations` | `id`, `tenant_id`, `work_order_id`, `operation_no`, `operation_type`, `planned_quantity`, `actual_quantity` | service_work_orders | **Extension required** | Operation-level detail not represented. |
| 109 | `maintenance.work_order_task_results` | `id`, `tenant_id`, `work_order_id`, `task_id`, `result`, `evidence_ref`, `technician`, `performed_at` | service_work_orders / evidence_items | **Partial** | Task result/evidence link needs explicit mapping. |
| 110 | `maintenance.maintenance_acceptances` | `id`, `tenant_id`, `work_order_id`, `acceptance_type`, `accepted_by`, `accepted_at`, `result` | service_work_orders / evidence_items | **Partial** | Acceptance identity and outcome require structured mapping. |
| 111 | `maintenance.downtime_events` | `id`, `tenant_id`, `asset_id`, `started_at`, `ended_at`, `downtime_reason`, `impact` | service_incidents | **Partial** | Downtime is related but source event attribution/incident identity must be retained. |
| 112 | `finance.invoices` | `id`, `tenant_id`, `invoice_no`, `supplier_legal_entity_id`, `buyer_entity_id`, `currency`, `invoice_date`, `due_date`, `subtotal_amount`, `tax_amount`, `total_amount`, `status`, `source_system_key`, `source_record_key`, `created_at`, `updated_at` | supplier_invoices | **Direct foundation** | supplier/buyer legal entity resolution and totals/currency mapping required. |
| 113 | `finance.invoice_lines` | `id`, `tenant_id`, `invoice_id`, `po_line_id`, `line_no`, `line_type`, `description`, `quantity`, `unit_price`, `net_amount`, `service_period_from`, `service_period_to` | supplier_invoice_lines | **Direct foundation** | PO line link, quantity, unit price and net amount map. |
| 114 | `finance.invoice_tax_lines` | `id`, `tenant_id`, `invoice_line_id`, `jurisdiction`, `tax_code`, `rate`, `amount` | supplier_invoice_lines tax fields | **Partial** | Multiple tax lines per invoice line require extension. |
| 115 | `finance.invoice_holds` | `id`, `tenant_id`, `invoice_id`, `hold_code`, `reason`, `status`, `source_ref` | supplier_invoices / assurance checks | **Partial** | Hold code/status are source finance state, not SCC decision. |
| 116 | `finance.credit_debit_notes` | `id`, `tenant_id`, `supplier_id`, `note_type`, `note_no`, `currency`, `total_amount`, `issue_date`, `status` | supplier_invoices / recovery_claims | **Partial** | Credit/debit note document type and line structure need explicit handling. |
| 117 | `finance.credit_debit_note_lines` | `id`, `tenant_id`, `note_id`, `invoice_line_id`, `po_line_id`, `amount`, `reason` | supplier_invoice_lines / recovery_claims | **Partial** | Line-level credit application linkage needs extension. |
| 118 | `finance.credit_entitlements` | `id`, `tenant_id`, `entitlement_no`, `contract_id`, `supplier_id`, `currency`, `amount_basis`, `due_date`, `status` | recovery_claims | **Partial** | Entitlement basis and due amount need semantic mapping. |
| 119 | `finance.credit_recovery_events` | `id`, `tenant_id`, `entitlement_id`, `event_type`, `event_at`, `amount`, `source_ref` | recovery_claims | **Partial** | Recovery event history not represented as separate event table. |
| 120 | `finance.credit_note_applications` | `id`, `tenant_id`, `note_line_id`, `invoice_id`, `applied_amount`, `applied_at` | recovery_claims / supplier_invoices | **Extension required** | Many-to-many applied amount history absent. |
| 121 | `finance.payments` | `id`, `tenant_id`, `invoice_id`, `payment_ref`, `paid_amount`, `currency`, `paid_at`, `status` | payment_references | **Direct foundation** | payment_ref/amount/date/status map. |
| 122 | `finance.fx_rate_sets` | `id`, `tenant_id`, `provider`, `rate_type`, `base_currency`, `quote_currency`, `fixing_date`, `version_no`, `rate`, `published_at` | FX normalisation / reference data | **Partial** | No standalone FX rate-set ORM model identified. |
| 123 | `finance.fx_calculations` | `id`, `tenant_id`, `fx_rate_id`, `source_amount`, `converted_amount`, `rounding_policy`, `formula`, `invoice_line_id` | financial provenance | **Extension required** | Calculation lineage and rounding policy need explicit persistence. |
| 124 | `finance.financial_adjustments` | `id`, `tenant_id`, `adjustment_no`, `invoice_id`, `adjustment_type`, `amount`, `currency`, `approval_status` | recovery_claims / supplier_invoices | **Partial** | Approval-controlled adjustments need distinct model. |
125 | `finance.cost_allocations` | `id`, `tenant_id`, `invoice_line_id`, `cost_centre_id`, `site_id`, `amount`, `currency` | No direct model | **Extension required** | **No cost-centre allocation entity.** |
126 | `trade.trade_rule_sources` | `id`, `tenant_id`, `source_name`, `jurisdiction`, `version`, `published_at`, `valid_from`, `valid_to` | No direct model | **Extension required** | **Trade rule source registry absent.** |
127 | `trade.trade_classifications` | `id`, `tenant_id`, `code_system`, `code`, `jurisdiction`, `description`, `valid_from`, `valid_to` | No direct model | **Extension required** | **Customs classification catalogue absent.** |
128 | `trade.origin_determinations` | `id`, `tenant_id`, `item_id`, `supplier_site_id`, `origin_country`, `determination_method`, `valid_from`, `valid_to` | No direct model | **Extension required** | **Origin determination history absent.** |
129 | `trade.tariff_measures` | `id`, `tenant_id`, `jurisdiction`, `classification_id`, `rule_source_id`, `origin_country`, `destination_country`, `duty_rate`, `valid_from`, `valid_to` | No direct model | **Extension required** | **API endpoint exists but no canonical SCC entity/model.** |
130 | `trade.trade_entries` | `id`, `tenant_id`, `entry_no`, `importer_entity_id`, `jurisdiction`, `entry_date`, `status`, `source_system_key` | No direct model | **Extension required** | **Customs entry evidence absent.** |
131 | `trade.customs_valuations` | `id`, `tenant_id`, `trade_entry_id`, `shipment_ref`, `valuation_basis`, `declared_value`, `currency` | No direct model | **Extension required** | **Customs valuation absent.** |
132 | `trade.trade_cost_components` | `id`, `tenant_id`, `trade_entry_id`, `component_type`, `basis`, `rate`, `amount` | No direct model | **Extension required** | **Trade cost components absent.** |
133 | `trade.trade_assessments` | `id`, `tenant_id`, `invoice_line_id`, `tariff_measure_id`, `expected_amount`, `charged_amount`, `currency` | No direct model | **Extension required** | **Invoice-line trade assessment absent.** |
134 | `risk.screening_sources` | `id`, `tenant_id`, `provider`, `list_type`, `jurisdiction`, `version`, `published_at` | No direct model | **Extension required** | **Screening source registry absent.** |
135 | `risk.screening_subjects` | `id`, `tenant_id`, `subject_type`, `subject_id`, `subject_name`, `identifiers`, `jurisdiction` | No direct model | **Extension required** | **Screening subject entity absent.** |
136 | `risk.screening_runs` | `id`, `tenant_id`, `subject_id`, `screening_source_id`, `run_at`, `status` | No direct model | **Extension required** | **Screening execution history absent.** |
137 | `risk.screening_matches` | `id`, `tenant_id`, `screening_run_id`, `matched_record_ref`, `match_score`, `match_basis` | No direct model | **Extension required** | **API endpoint exists but no canonical SCC screening match model.** |
138 | `risk.screening_reviews` | `id`, `tenant_id`, `screening_match_id`, `disposition`, `rationale`, `reviewer_id`, `decided_at` | No direct model | **Extension required** | **Human screening review model absent.** |
139 | `risk.beneficial_ownership_links` | `id`, `tenant_id`, `subject_id`, `owner_subject_id`, `ownership_pct`, `source_ref`, `valid_from`, `valid_to` | No direct model | **Extension required** | **Ownership graph absent.** |
| 140 | `risk.risk_assessments` | `id`, `tenant_id`, `subject_type`, `subject_id`, `risk_domain`, `assessment_version`, `result` | Supplier.risk_level | **Partial** | Only high-level supplier risk field exists. |
141 | `risk.risk_indicators` | `id`, `tenant_id`, `risk_assessment_id`, `indicator_type`, `severity`, `evidence_ref` | No direct model | **Extension required** | **Risk indicator evidence absent.** |
| 142 | `risk.risk_exposures` | `id`, `tenant_id`, `risk_indicator_id`, `exposure_type`, `exposure_id`, `amount`, `currency` | assurance_cases / recovery_claims | **Partial** | Exposure polymorphism and amount basis need extension. |
| 143 | `communication.communication_channels` | `id`, `tenant_id`, `channel_key`, `channel_type`, `status` | SourceSystem / config | **Partial** | Channel registry is not an SCC source connection. |
| 144 | `communication.communication_threads` | `id`, `tenant_id`, `supplier_id`, `external_thread_key`, `channel_type`, `subject` | supplier_email_messages.external_thread_id | **Partial** | Thread header and participant model are not separate. |
| 145 | `communication.communication_messages` | `id`, `tenant_id`, `thread_id`, `direction`, `message_key`, `sent_received_at`, `sender`, `recipients`, `body_ref` | supplier_email_messages | **Direct foundation** | Map sender/recipients/body/time and retain thread key. |
| 146 | `communication.message_attachments` | `id`, `tenant_id`, `message_id`, `document_version_id`, `attachment_role` | email_attachments | **Partial** | Document version mapping and attachment role. |
147 | `communication.communication_templates` | `id`, `tenant_id`, `template_key`, `version`, `locale`, `approval_status` | No direct model | **Source-side** | **MockEnv communication template remains source-side.** |
148 | `communication.communication_delivery_events` | `id`, `tenant_id`, `message_id`, `event_type`, `occurred_at`, `provider_ref` | No direct model | **Extension required** | **Delivery status/event history absent.** |
149 | `communication.communication_consents` | `id`, `tenant_id`, `supplier_contact_id`, `channel`, `purpose`, `status`, `valid_from`, `valid_to` | No direct model | **Extension required** | **Supplier contact channel consent model absent.** |

**Table inventory check:** 149 table definitions extracted from migrations 001–005. Expected source count: 149. Count matches.

## 5. Critical field mapping candidates

These are candidate mappings from source column semantics to SCC model fields, not approved transformations. Source keys and original values must be retained in `raw_metadata`/provenance where the SCC schema lacks an equivalent.

| MockEnv source | SCC target | Candidate field mapping / qualification |
|---|---|---|
| `supplier.suppliers` | `Supplier` | `supplier_number` → `code`; `legal_name` → `legal_name`; `lifecycle_status` → `status`; `source_record_key` → `external_record_id` (after confirming key semantics). `parent_supplier_id` and source risk/status history need separate handling. |
| `organisation.legal_entities` | `LegalEntity` | `entity_code` → `code`; `legal_name` → `name`; `registration_country` → `country`; `functional_currency` → `functional_currency`. Buyer/supplier-side legal entities must remain distinct. |
| `organisation.sites` | `Plant` | `site_code` → `code`; `name` → `name`; `timezone` → `timezone`; `legal_entity_id` resolved to SCC `legal_entity_id`. Site type/status/geography need provenance or model extension. |
| `contract.contracts` | `Contract` | `contract_number` → `contract_number`; `title` → `title`; `contract_family` → `contract_type`; `primary_supplier_id` resolved to `supplier_id`; `currency` → `currency`; `status` → `status`. Buyer entity and source identity need resolution. |
| `contract.contract_versions` | `ContractVersion` | `version_no` → `version_number`; `valid_from`/`valid_to` → `effective_from`/`effective_to`; signature/execution and document-version references require authority-aware mapping. |
| `contract.contract_amendments` | `ContractAmendment` | `amendment_number` → `amendment_code`; `amendment_type` → `amendment_kind`; `status` → `amendment_state`; preserve document and execution references. |
| `procurement.purchase_orders` | `PurchaseOrder` | `po_number` → `po_number`; `order_date` → `order_date`; `currency` → `source_currency`/`currency`; `status` → `po_status`; supplier legal entity and buyer entity require identity mapping. |
| `procurement.purchase_order_lines` | `PurchaseOrderLine` | `line_no` → `line_number`; `line_type` → `line_type`; `goods_item_id` → `material_sku` via master mapping; `service_item_id` → `service_code`; `quantity` → `ordered_qty`; `uom_code` → `source_uom`; `unit_price` → `po_unit_price`; `line_total` → `source_line_total`. |
| `procurement.goods_receipts` | `GoodsReceipt` | `receipt_no` → `grn_number`; `received_at` → `receipt_date`; `status` → `receipt_status`; `purchase_order_id` resolved to SCC `purchase_order_id`; `receiving_site_id` resolved to `plant_id`. |
| `procurement.goods_receipt_lines` | `GoodsReceiptLine` | `quantity_received` → `received_qty`; `quantity_accepted` → `source_reported_accepted_qty`; `quantity_rejected` → `source_reported_rejected_qty`; preserve `quantity_quarantined` separately because no matching dedicated SCC field was confirmed. |
| `quality.inspections` | `QualityInspection` | `inspection_no` → `inspection_lot_number`; `receipt_line_id` → `goods_receipt_line_id`; `result` → `disposition`; `inspected_at` → `inspection_date`; `inspection_measurements` are multi-row and cannot be flattened safely into one field. |
| `quality.nonconformance_reports` | `NonConformanceReport` | `ncr_no` → `ncr_number`; `defect_code` → `defect_category`; `severity` and `status` map after controlled enum translation; parent inspection and PO links must resolve. |
| `finance.invoices` | `SupplierInvoice` | `invoice_no` → `invoice_number`; `invoice_date`/`due_date` map directly; `subtotal_amount`/`tax_amount`/`total_amount` → source amount fields; preserve source currency and source status. |
| `finance.invoice_lines` | `SupplierInvoiceLine` | `line_no` → `line_number`; `po_line_id` → `purchase_order_line_id`; `quantity` → `billed_qty`; `unit_price` → `billed_unit_price`; `net_amount` → `source_line_subtotal`; tax rows need separate handling. |
| `finance.payments` | `PaymentReference` | `payment_ref` → `payment_ref`; `paid_amount` → `paid_amount`; `paid_at` → `payment_date`; `status` → `payment_status`; invoice link must resolve. |
| `document.document_assets` | `Document` | `logical_document_key`/`version_key` map to stable source identity; `sha256` → `sha256_digest`; `media_type` → `mime_type`; `storage_ref` → storage key/URI only after secure retrieval mapping; authority status must not be treated as SCC verification. |
| `communication.communication_messages` | `SupplierEmailMessage` | `message_key` → `external_record_id` candidate; `thread_id` → `external_thread_id`; sender/recipients/time/body reference mapped with message direction and tenant identity retained. |
| `procurement.service_entries` | `ServiceEntrySheet` | `entry_no` → `ses_number`; `period_from`/`period_to` → service period; status and accepted/rejected quantities require explicit source-to-SCC enum/amount translation. |
| `maintenance.work_orders` | `ServiceWorkOrder` | `work_order_no` → `work_order_number`; `contract_id` resolved; `site_id` → `plant_id`; asset-centred maintenance fields remain source metadata unless modelled explicitly. |

## 6. Relationship and identity rules

1. `tenant_id` in MockEnv is not SCC `organization_id`. Maintain an explicit, approved tenant-to-organization mapping. Never cast or reuse IDs by assumption.
2. Preserve each source table's UUID and stable business key as source identity. SCC-generated primary keys remain separate.
3. Resolve supplier, supplier legal entity, supplier site, buyer legal entity, buyer site/plant, contract, contract version, PO, PO line, receipt line, invoice line and document references before writing dependent records.
4. Preserve temporal and version lineage. Contract amendments and versions must not overwrite prior executed terms.
5. Keep `NUMERIC` values as decimal strings/`Decimal`; never pass through binary floating point.
6. Preserve multi-row children as child records or explicit provenance; do not flatten multi-valued inspection measurements, invoice taxes, PO schedules or contract components into lossy scalar fields.
7. Preserve source timestamps, event identifiers, version numbers, payload hash and source record keys for idempotency and audit.
8. Source-side IAM roles, groups, service-account credentials, simulation state and audit events are not SCC business assurance decisions.

### FK relationships requiring preservation

The migration DDL uses composite `(tenant_id, id)` foreign keys for tenant-safe relationships. The additional cross-wave constraints in migration 006 include:
- `commercial.part_supplier_qualifications` → `supplier.supplier_sites`
- `commercial.commercial_schedules` → `contract.contract_lines`
- `commercial.indexation_rules` → `contract.contract_pricing_terms`
- `commercial.rebate_programs` → `contract.contracts`
- `supplier.supplier_capabilities` → `document.document_assets`
- `quality.replacement_commercial_links` → `finance.invoice_lines`
- `quality.replacement_commercial_links` → `finance.credit_debit_note_lines`

Other inline composite foreign keys are defined throughout migrations 001–005. The source API currently returns IDs from the source database; the adapter must resolve them using the source-to-SCC mapping registry, not treat them as SCC UUIDs.

## 7. API-to-ingestion crosswalk

All current routes below are under `/api/v1/v4/source`. List endpoints use `limit`/`offset` pagination (bounded by the API); this does not directly match SCC's cursor-oriented `PageResult`/`IngestionCursor` connector contract.

| Source route | Main source table(s) exposed | SCC candidate type | Coverage / gap |
|---|---|---|---|
| `GET /suppliers` | `supplier.suppliers` | `SUPPLIER` | List projection is header-only; supplier detail additionally returns legal entities and certifications. No supplier sites, contacts, capabilities, buyer relationships or risk profile in current detail payload. |
| `GET /suppliers/{supplier_id}` | `supplier.suppliers`, `supplier.supplier_legal_entities`, `supplier.supplier_certifications` | `SUPPLIER` plus reference mappings | Detail route returns these three sets only; source UUID must be resolved to SCC supplier identity. |
| `GET /contracts` | `contract.contracts` | No current contract entity type in supported event list | List header projection only. |
| `GET /contracts/{contract_id}` | `contract.contracts`, `contract.contract_versions`, `contract.contract_amendments`, `contract.contract_events` | Contract/version/amendment extension | Does not return contract lines, scopes, pricing/delivery/service/quality/warranty/payment terms, obligation refs, renewal options or disputes. |
| `GET /purchase-orders` | `procurement.purchase_orders` | `PURCHASE_ORDER` | Header projection; use detail route for lines. |
| `GET /purchase-orders/{po_id}` | `procurement.purchase_orders`, `procurement.purchase_order_lines` | `PURCHASE_ORDER` | Detail returns PO and PO lines; line item reference resolution required. |
| `GET /goods-receipts` | `procurement.goods_receipts` | `GOODS_RECEIPT` | Header only; no receipt detail route or line projection in current router. |
| `GET /service-entries` | `procurement.service_entries` | `SERVICE_ENTRY_SHEET` | Header only; no service-entry-line projection in current router. |
| `GET /invoices` | `finance.invoices` | `SUPPLIER_INVOICE` | Header projection; use detail route for invoice lines, holds and payments. |
| `GET /invoices/{invoice_id}` | `finance.invoices`, `finance.invoice_lines`, `finance.invoice_holds`, `finance.payments` | `SUPPLIER_INVOICE`, `PAYMENT_REFERENCE` | Detail supports invoice child records, but credit/debit note lines and tax lines are not included. |
| `GET /credit-entitlements` | `finance.credit_entitlements` | Recovery extension | No route for recovery events, credit note applications or credit/debit note lines. |
| `GET /fx-rates` | `finance.fx_rate_sets` | Reference-data extension | No SCC standalone FX-rate model confirmed. |
| `GET /work-orders` | `maintenance.work_orders` | `SERVICE_WORK_ORDER` candidate | Maintenance work orders are not necessarily supplier service work orders; asset/operation/task results are not returned. |
| `GET /inspections` | `quality.inspections` | `QUALITY_INSPECTION` | Header projection; inspection measurements are not returned. |
| `GET /tariff-measures` | `trade.tariff_measures` | Trade extension | No SCC canonical tariff model confirmed. |
| `GET /screening-matches` | `risk.screening_matches` | Risk extension | No SCC canonical screening-match model confirmed; no subject/run/review context returned. |
| `GET /messages` | `communication.communication_messages` | `EMAIL_MESSAGE` | Message rows only; thread/attachments/consent/delivery events not included. |
| `GET /documents` | `document.document_assets` | `DOCUMENT` | Metadata projection; file bytes retrieved separately. |
| `GET /documents/{document_id}/download` | `document.document_assets` + storage object | `DOCUMENT` evidence retrieval | Validate path containment, checksum, media type, access policy and source document authority before ingestion. |
| `GET /changes` | `platform.audit_events` | Incremental sync signal | Current cursor uses timestamp only although ordering is `(occurred_at, id)`; same-timestamp events can be skipped across page boundaries. |

### API contract constraints

- Current source routes are read-only GET endpoints and require the source/admin read dependency.
- `_paged_query` exposes offset pagination with `count`, `limit`, `offset` and `data`; SCC connectors expect cursor-based pages with `next_cursor`/`has_more` semantics.
- The `/changes` route filters `occurred_at > cursor`, orders by `occurred_at, id`, but returns only the last `occurred_at` as cursor. A compound `(occurred_at, id)` cursor or opaque continuation token is required before relying on it for lossless incremental sync.
- The V4 source router uses an owner URL to resolve the active tenant and a read-only engine for source queries. The DDL/README describe an `scc_app` restricted role, but runtime/API-level role switching and cross-tenant behaviour were not independently executed in this review.
- Document download code must be security-tested for canonical path containment (not string-prefix-only checks), checksum verification and access-control enforcement before shared integration.

## 8. SCC ingestion compatibility gaps

| Gap | Evidence | Required resolution before integration |
|---|---|---|
| No contract ingestion normalizer | SCC supported entity list and normalizer dispatch have no `CONTRACT`, `CONTRACT_VERSION`, `CONTRACT_AMENDMENT` entity types | Add governed contract ingestion types and persistence only after authority/version semantics are specified.
| Contract child detail not exposed | Contract detail route omits lines/scopes/terms/obligation refs | Extend source API with typed child resources or a versioned aggregate response.
| GRN child data not exposed | Goods receipt list returns headers only; no receipt detail route | Add receipt detail/line endpoint.
| Service-entry child data not exposed | Service entries list returns headers only | Add service-entry detail/line endpoint.
| SLA/service types not exposed | No source API route for rate cards, SLA definitions, milestones, timesheets, incidents or SLA measurements | Decide whether MockEnv will generate/expose these source records or SCC scope excludes them for this integration.
| Trade/risk API projections incomplete | tariff measures and screening matches only | Add contextual endpoints for source/rule, subject/run/review and assessment lineage.
| Source pagination mismatch | offset/limit vs cursor-oriented SCC connector | Implement stable source-side cursor or adapter-managed keyset/offset checkpoint with deterministic ordering and mutation handling.
| Tenant identity mismatch | MockEnv tenant UUID vs SCC organization UUID | Add explicit mapping table/config and reject unknown tenant.
| Contract/PO/invoice line loss | several source children have no SCC model or API projection | Add models or preserve source child snapshots in evidence/provenance until approved target design.
| Source event semantics | `/changes` is based on platform audit events rather than domain change feed | Define event coverage, ordering, deletion/tombstone semantics and stable replay cursor.

## 9. Proposed integration architecture

`MockEnv V4 source API (read-only)` → `MockEnvV4Connector` → `MockEnv V4 compatibility/identity adapter` → `SCC IngestionEventEnvelopeIn` → existing ingestion event store/worker → existing normalizers or separately approved contract/domain normalizers → SCC canonical persistence.

Do not connect SCC directly to MockEnv PostgreSQL. Do not let MockEnv perform SCC obligation verification, discrepancy determination, financial exposure calculation, assurance case creation or recovery decisions. Those remain SCC responsibilities.

## 10. Test plan before any integration code

1. Contract tests for every source endpoint: auth, tenant context, response schema, empty results, pagination boundary, duplicate timestamps, error handling.
2. Identity tests: tenant-to-organization mapping, supplier/legal entity/site mapping, buyer/supplier legal-entity separation, parent-before-child and missing-parent quarantine.
3. Relationship tests: contract/version/amendment, PO/PO line, GRN/GRN line, inspection/receipt line, invoice/invoice line, credit/payment and document references.
4. Determinism/idempotency tests: same snapshot replay, changed source version, duplicate page, out-of-order update, late-arriving child, deleted/voided source record.
5. Financial precision tests: NUMERIC → Decimal, currency validation, UOM conversion, totals and tax-line reconciliation.
6. Security tests: source API restricted role, tenant RLS, foreign tenant ID, no writes, storage path traversal, checksum mismatch and credential handling.
7. End-to-end scenario: supplier → contract/version → PO/line → GRN/line → inspection/NCR → invoice/line → payment/credit, with source references retained in SCC.

## 11. Scope and governance

- Documentation-only review. No code, SQL migration, schema, connector, seed, or database was changed.
- No Docker containers were started and no runtime integration/security tests were executed.
- SCC development database remains outside this task; no migration or live ingestion was attempted.
- Existing local Apex mock systems remain untouched. Do not delete until the new source API integration is implemented and passes end-to-end regression.
- This report does not approve Migration 0013, Task 18C, production connectors, or Wave 0A.

## 12. Source files and blob identifiers reviewed

MockEnv SQL and SCC model file blob SHAs:

- `backend/migrations_v4/sql/001_platform_org_commercial.sql: 6b0295da55e9e37a8f5b6af43ca6c7f82071bd67`
- `backend/migrations_v4/sql/002_supplier_document.sql: f08af7fa395067120c7d7013940ce7935f6dba00`
- `backend/migrations_v4/sql/003_contract.sql: fd86cbb1576fdc93dac39e7b715eed32b1857b35`
- `backend/migrations_v4/sql/004_procurement_quality_maintenance.sql: 8398705be41ac399c27ce517cc86a920dc91a47a`
- `backend/migrations_v4/sql/005_finance_trade_risk_communication.sql: 50f033b93cb28307e46454a087e6735130affa13`
- `backend/app/models/entities.py: 398578b13b4a59bbd1a720015337c69a9f03a450`
- `backend/app/models/canonical.py: 9b4f77ffe240a29447e6c5d2cdd9786a77ce7400`
- `backend/app/models/services.py: 2b6eba3b8fe36ffb6a9a1f582b7c91abc175dc05`

Other reviewed source files: MockEnv `backend/app/api/v4_source.py`; SCC `backend/app/modules/integrations/schemas.py`, `normalizer.py`, `services_normalizer.py`, and connector modules `erp.py`, `dms.py`, `qms.py`, `mail.py`.

## 13. Exit assessment

**Task 24 mapping baseline: ACCEPT WITH DOCUMENTED GAPS.** The source schema inventory and destination classification are complete at table level with source column inventories. Exact field transformations, API response examples, tenant mapping values and runtime behaviour remain to be validated in a subsequent contract-test/design stage. The integration must not begin until those gaps are resolved and implementation scope is separately approved.