"""Idempotent multi-tenant seed script for Milestone 1 development & demonstrations.

Creates two strictly isolated organizations:
  1. ORG-APEX-MFG  (Apex Industrial Manufacturing Inc.) — primary demo tenant with all 6 RBAC roles
  2. ORG-APEX-AERO (Apex Aerospace Precision Systems)   — secondary tenant proving strict isolation

Dev password for all seeded users: SupplierControl2026!
"""
from __future__ import annotations

import hashlib
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal, clear_rls_context, set_rls_bypass
from app.core.security import hash_password
from app.models.services import ServiceRateCard, ServiceSlaDefinition
from app.models.entities import (
    ApprovalWorkflow,
    AssuranceCase,
    AssuranceCheck,
    AssuranceRun,
    AuditLog,
    Contract,
    ContractVersion,
    Document,
    EvidenceItem,
    ExternalEntityMapping,
    LegalEntity,
    Obligation,
    Organization,
    OrganizationSetting,
    Plant,
    RecoveryClaim,
    Supplier,
    Transaction,
    User,
)

DEV_SEED_PASSWORD = "SupplierControl2026!"

# Stable deterministic UUIDs so seeding is 100% idempotent across restarts
ORG_A_ID = UUID("10000000-0000-4000-8000-000000000001")
ORG_B_ID = UUID("10000000-0000-4000-8000-000000000002")

USER_VP_ID = UUID("20000000-0000-4000-8000-000000000001")
USER_LEAD_ID = UUID("20000000-0000-4000-8000-000000000002")
USER_AUD_ID = UUID("20000000-0000-4000-8000-000000000003")
USER_FIN_ID = UUID("20000000-0000-4000-8000-000000000004")
USER_ORGADMIN_ID = UUID("20000000-0000-4000-8000-000000000005")
USER_PLATADMIN_ID = UUID("20000000-0000-4000-8000-000000000006")
USER_ORGB_VP_ID = UUID("20000000-0000-4000-8000-000000000099")


def seed_database(db: Session) -> None:
    set_rls_bypass(db, True)
    try:
        _seed_database_inner(db)
        # Bypass is strictly transaction-local; _seed_database_inner commits above.
        set_rls_bypass(db, True)
        _seed_services_contract_terms_idempotent(db)
    finally:
        clear_rls_context(db)


def _seed_services_contract_terms_idempotent(db: Session) -> None:
    """Idempotently seed baseline verified Rate Card & SLA Definition for existing SLA-2026-0118."""
    ctr_maint = db.execute(
        select(Contract).where(
            Contract.organization_id == ORG_A_ID,
            Contract.contract_number == "SLA-2026-0118",
        )
    ).scalar_one_or_none()
    if ctr_maint is None:
        return

    now = datetime.now(timezone.utc)
    existing_rc = db.execute(
        select(ServiceRateCard).where(
            ServiceRateCard.organization_id == ORG_A_ID,
            ServiceRateCard.contract_id == ctr_maint.id,
            ServiceRateCard.rate_card_code == "RC-CNC-TECH-STD",
            ServiceRateCard.effective_from == date(2026, 1, 1),
        )
    ).scalar_one_or_none()
    if existing_rc is None:
        db.add(
            ServiceRateCard(
                organization_id=ORG_A_ID,
                contract_id=ctr_maint.id,
                rate_card_code="RC-CNC-TECH-STD",
                service_code="SVC-CNC-MAINT",
                service_category="EQUIPMENT_MAINTENANCE",
                description="5-Axis CNC Senior Technician Hourly Maintenance Rate",
                role_or_skill_tier="SENIOR_CNC_TECHNICIAN",
                pricing_model="HOURLY",
                billing_unit="HR",
                source_currency="USD",
                currency="USD",
                contracted_rate=Decimal("165.0000"),
                overtime_multiplier=Decimal("1.5000"),
                weekend_holiday_multiplier=Decimal("1.7500"),
                max_tolerance_pct=Decimal("0.0000"),
                nte_cap_amount=Decimal("1850000.0000"),
                effective_from=date(2026, 1, 1),
                effective_to=date(2027, 6, 30),
                activation_state="VERIFIED_ACTIVE",
                verified_by_id=USER_VP_ID,
                verified_at=now,
                raw_metadata={"seededFor": "SLA-2026-0118", "isDemoFixture": True},
            )
        )

    existing_sla = db.execute(
        select(ServiceSlaDefinition).where(
            ServiceSlaDefinition.organization_id == ORG_A_ID,
            ServiceSlaDefinition.contract_id == ctr_maint.id,
            ServiceSlaDefinition.sla_code == "SLA-CNC-P1-RESP",
            ServiceSlaDefinition.effective_from == date(2026, 1, 1),
        )
    ).scalar_one_or_none()
    if existing_sla is None:
        db.add(
            ServiceSlaDefinition(
                organization_id=ORG_A_ID,
                contract_id=ctr_maint.id,
                sla_code="SLA-CNC-P1-RESP",
                metric_name="Critical CNC Breakdown Response Time",
                metric_type="RESPONSE_TIME_HOURS",
                severity_scope="P1_CRITICAL",
                comparison_operator="LTE",
                target_value=Decimal("4.0000"),
                measurement_unit="HOURS",
                measurement_window="PER_INCIDENT",
                time_basis="CALENDAR_HOURS",
                response_threshold_hours=Decimal("4.0000"),
                resolution_threshold_hours=Decimal("12.0000"),
                applicable_service_scope="5-Axis CNC machining centers across Detroit and Stuttgart plants",
                exclusion_policy_ref="SLA-2026-0118 §8.4 Force Majeure & Customer Safety Lockout",
                penalty_model="PCT_OF_PERIOD_FEE",
                credit_rate_pct=Decimal("10.0000"),
                currency="USD",
                max_credit_cap_pct=Decimal("25.0000"),
                grace_breaches_allowed=0,
                effective_from=date(2026, 1, 1),
                effective_to=date(2027, 6, 30),
                activation_state="VERIFIED_ACTIVE",
                verified_by_id=USER_VP_ID,
                verified_at=now,
                raw_metadata={"seededFor": "SLA-2026-0118", "isDemoFixture": True},
            )
        )

    db.commit()


def _seed_database_inner(db: Session) -> None:
    existing = db.execute(select(Organization).where(Organization.code == "ORG-APEX-MFG")).scalar_one_or_none()
    if existing is not None:
        return

    pw_hash = hash_password(DEV_SEED_PASSWORD)

    # ── Organizations ───────────────────────────────────────────────────────
    org_a = Organization(
        id=ORG_A_ID,
        code="ORG-APEX-MFG",
        name="Apex Industrial Manufacturing Inc.",
        default_currency="USD",
        default_timezone="America/Chicago",
        retention_years=7,
    )
    org_b = Organization(
        id=ORG_B_ID,
        code="ORG-APEX-AERO",
        name="Apex Aerospace Precision Systems",
        default_currency="USD",
        default_timezone="America/New_York",
        retention_years=10,
    )
    db.add_all([org_a, org_b])
    db.flush()

    db.add_all(
        [
            OrganizationSetting(organization_id=org_a.id),
            OrganizationSetting(organization_id=org_b.id, dual_approval_threshold_usd=Decimal("75000.0000")),
        ]
    )

    # ── Legal Entities & Plants ─────────────────────────────────────────────
    le_na = LegalEntity(
        organization_id=org_a.id,
        code="LE-US-01",
        name="Apex Industrial Americas LLC",
        country="United States",
        tax_registration="US-EIN-38-4920112",
        functional_currency="USD",
    )
    le_eu = LegalEntity(
        organization_id=org_a.id,
        code="LE-DE-02",
        name="Apex Industrial Europe GmbH",
        country="Germany",
        tax_registration="DE-VAT-294810334",
        functional_currency="EUR",
    )
    le_aero = LegalEntity(
        organization_id=org_b.id,
        code="LE-AERO-01",
        name="Apex Aerospace Propulsion Corp.",
        country="United States",
        tax_registration="US-EIN-91-7730411",
        functional_currency="USD",
    )
    db.add_all([le_na, le_eu, le_aero])
    db.flush()

    plant_detroit = Plant(
        organization_id=org_a.id,
        legal_entity_id=le_na.id,
        code="PLT-DET-01",
        name="Detroit Powertrain Plant",
        timezone="America/Detroit",
    )
    plant_ohio = Plant(
        organization_id=org_a.id,
        legal_entity_id=le_na.id,
        code="PLT-OHI-02",
        name="Ohio Assembly & Stamping",
        timezone="America/New_York",
    )
    plant_stuttgart = Plant(
        organization_id=org_a.id,
        legal_entity_id=le_eu.id,
        code="PLT-STU-03",
        name="Stuttgart Precision Machining",
        timezone="Europe/Berlin",
    )
    plant_seattle = Plant(
        organization_id=org_b.id,
        legal_entity_id=le_aero.id,
        code="PLT-SEA-01",
        name="Seattle Turbine Composites",
        timezone="America/Los_Angeles",
    )
    db.add_all([plant_detroit, plant_ohio, plant_stuttgart, plant_seattle])
    db.flush()

    # ── Users (6 RBAC Roles in Org A + 1 VP in Org B) ───────────────────────
    users = [
        User(
            id=USER_VP_ID,
            organization_id=org_a.id,
            email="c.alvarez@apex-manufacturing.com",
            full_name="Catherine Alvarez",
            title="VP Global Procurement",
            role="VP_PROCUREMENT",
            password_hash=pw_hash,
        ),
        User(
            id=USER_LEAD_ID,
            organization_id=org_a.id,
            email="d.chen@apex-manufacturing.com",
            full_name="David Chen",
            title="North America Contract Lead",
            role="PROCUREMENT_LEAD",
            password_hash=pw_hash,
        ),
        User(
            id=USER_AUD_ID,
            organization_id=org_a.id,
            email="m.klein@apex-manufacturing.com",
            full_name="Marcus Klein",
            title="Internal Compliance Auditor",
            role="COMPLIANCE_AUDITOR",
            password_hash=pw_hash,
        ),
        User(
            id=USER_FIN_ID,
            organization_id=org_a.id,
            email="r.sterling@apex-manufacturing.com",
            full_name="Richard Sterling",
            title="Corporate Finance Controller",
            role="FINANCE_CONTROLLER",
            password_hash=pw_hash,
        ),
        User(
            id=USER_ORGADMIN_ID,
            organization_id=org_a.id,
            email="s.lindholm@apex-manufacturing.com",
            full_name="Sophia Lindholm",
            title="Enterprise Operations & Org Admin",
            role="ORG_ADMIN",
            password_hash=pw_hash,
        ),
        User(
            id=USER_PLATADMIN_ID,
            organization_id=org_a.id,
            email="r.verma@apex-manufacturing.com",
            full_name="Rajesh Verma",
            title="Global Platform & Integration Admin",
            role="PLATFORM_ADMIN",
            password_hash=pw_hash,
        ),
        User(
            id=USER_ORGB_VP_ID,
            organization_id=org_b.id,
            email="e.vance@apex-aerospace.com",
            full_name="Elena Vance",
            title="VP Aerospace Procurement",
            role="VP_PROCUREMENT",
            password_hash=pw_hash,
        ),
    ]
    db.add_all(users)
    db.flush()

    # ── Suppliers ───────────────────────────────────────────────────────────
    sup_steel = Supplier(
        organization_id=org_a.id,
        code="SUP-1001",
        legal_name="Midwest Precision Alloys Corp.",
        duns_number="08-412-9921",
        tax_id="US-38-2219044",
        category="Specialty Alloys & Raw Materials",
        tier="Strategic",
        status="Active",
        risk_level="High",
        country="United States",
        region="North America",
        headquarters="Cleveland, OH",
        plants_served=["Detroit Powertrain Plant", "Ohio Assembly & Stamping"],
        annual_contracted_spend=Decimal("4250000.0000"),
        compliance_score_pct=Decimal("88.40"),
        on_time_delivery_pct=Decimal("91.20"),
        quality_acceptance_pct=Decimal("94.80"),
        last_audit_date=date(2026, 9, 15),
        primary_contact={
            "name": "Gregory Hayes",
            "role": "Key Account Director",
            "email": "g.hayes@midwestalloys.example",
            "phone": "+1-216-555-0148",
        },
        account_owner="David Chen",
        iso_certifications=["ISO 9001:2015", "IATF 16949"],
        notes="Primary billet and forged shaft supplier for Detroit & Ohio lines.",
    )
    sup_maint = Supplier(
        organization_id=org_a.id,
        code="SUP-1002",
        legal_name="Precision Robotics & CNC Maintenance Ltd.",
        duns_number="09-774-1102",
        tax_id="US-41-9981203",
        category="Plant Maintenance & Calibration",
        tier="Preferred",
        status="Active",
        risk_level="Medium",
        country="United States",
        region="North America",
        headquarters="Detroit, MI",
        plants_served=["Detroit Powertrain Plant", "Stuttgart Precision Machining"],
        annual_contracted_spend=Decimal("1850000.0000"),
        compliance_score_pct=Decimal("93.50"),
        on_time_delivery_pct=Decimal("95.00"),
        quality_acceptance_pct=Decimal("98.20"),
        last_audit_date=date(2026, 10, 1),
        primary_contact={
            "name": "Hannah Brooks",
            "role": "Service Delivery Manager",
            "email": "h.brooks@precisioncnc.example",
            "phone": "+1-313-555-0192",
        },
        account_owner="Catherine Alvarez",
        iso_certifications=["ISO 9001:2015", "ISO 45001"],
        notes="5-axis CNC preventative and emergency breakdown SLA contractor.",
    )
    sup_aero = Supplier(
        organization_id=org_b.id,
        code="SUP-AERO-01",
        legal_name="Pacific Titanium Forgings LLC",
        duns_number="11-223-8840",
        tax_id="US-91-4430199",
        category="Specialty Alloys & Raw Materials",
        tier="Strategic",
        status="Active",
        risk_level="Low",
        country="United States",
        region="North America",
        headquarters="Seattle, WA",
        plants_served=["Seattle Turbine Composites"],
        annual_contracted_spend=Decimal("8900000.0000"),
        compliance_score_pct=Decimal("99.10"),
        on_time_delivery_pct=Decimal("98.50"),
        quality_acceptance_pct=Decimal("99.60"),
        last_audit_date=date(2026, 10, 20),
        primary_contact={
            "name": "Victor Lin",
            "role": "Aerospace Accounts VP",
            "email": "v.lin@pacificti.example",
            "phone": "+1-206-555-0117",
        },
        account_owner="Elena Vance",
        iso_certifications=["AS9100D", "NADCAP"],
        notes="Tenant B isolated aerospace supplier — MUST never be visible to Tenant A.",
    )
    db.add_all([sup_steel, sup_maint, sup_aero])
    db.flush()

    db.add_all(
        [
            ExternalEntityMapping(
                organization_id=org_a.id,
                supplier_id=sup_steel.id,
                source_system="SAP S/4HANA MM",
                external_vendor_id="LIFNR-000104829",
                external_contract_ref="OA-4600018291",
                business_unit="NA Powertrain",
                monitoring_enabled=True,
                sync_cadence="Webhook + Hourly",
                verified=True,
            ),
            ExternalEntityMapping(
                organization_id=org_a.id,
                supplier_id=sup_maint.id,
                source_system="IBM Maximo CMMS",
                external_vendor_id="MX-VEND-8821",
                external_contract_ref="SLA-CNC-2026",
                business_unit="Global Maintenance",
                monitoring_enabled=True,
                sync_cadence="Every 4 Hours",
                verified=True,
            ),
        ]
    )

    # ── Contracts, Versions & Obligations ───────────────────────────────────
    ctr_steel = Contract(
        organization_id=org_a.id,
        supplier_id=sup_steel.id,
        contract_number="MSA-2026-0041",
        title="Master Alloy Billet & Forged Shaft Supply Agreement",
        contract_type="Master Supply Agreement",
        status="Active",
        currency="USD",
        total_contract_value=Decimal("4250000.0000"),
        ytd_invoiced_spend=Decimal("2680000.0000"),
        effective_date=date(2026, 1, 1),
        expiration_date=date(2027, 12, 31),
        renewal_notice_days=90,
        auto_renew=False,
        payment_terms="Net 45",
        covered_plants=["Detroit Powertrain Plant", "Ohio Assembly & Stamping"],
        contract_owner="David Chen",
        legal_reviewer="Sarah Jenkins",
        compliance_score_pct=Decimal("88.40"),
        price_schedule=[
            {
                "id": "ps-1",
                "skuCode": "ALLOY-4140-BIL",
                "description": "4140 Chromoly Forged Billet (100mm)",
                "uom": "EA",
                "contractedUnitPriceUsd": 142.50,
                "latestInvoicedUnitPriceUsd": 156.75,
                "maxAllowedVariancePct": 1.5,
                "annualCommittedQty": 12000,
                "ytdReceivedQty": 6400,
            }
        ],
        sla_terms=[],
        summary="Multi-plant supply of forged 4140 alloy billets with indexed surcharge cap and 1.5% price tolerance.",
    )
    ctr_maint = Contract(
        organization_id=org_a.id,
        supplier_id=sup_maint.id,
        contract_number="SLA-2026-0118",
        title="5-Axis CNC Preventative & Emergency Maintenance SLA",
        contract_type="Equipment Maintenance SLA",
        status="Active",
        currency="USD",
        total_contract_value=Decimal("1850000.0000"),
        ytd_invoiced_spend=Decimal("1120000.0000"),
        effective_date=date(2026, 1, 1),
        expiration_date=date(2027, 6, 30),
        renewal_notice_days=60,
        auto_renew=True,
        payment_terms="Net 30",
        covered_plants=["Detroit Powertrain Plant", "Stuttgart Precision Machining"],
        contract_owner="Catherine Alvarez",
        legal_reviewer="Sarah Jenkins",
        compliance_score_pct=Decimal("93.50"),
        price_schedule=[],
        sla_terms=[
            {
                "id": "sla-1",
                "metricName": "Critical CNC Breakdown Response Time",
                "targetValue": "<= 4.0 hours",
                "measuredValue": "6.5 hours (Q3)",
                "creditRule": "10% monthly fee credit per P1 breach",
                "status": "Breached",
            }
        ],
        summary="24x7 equipment maintenance SLA with capped technician rate card ($165/hr) and 4-hour P1 response.",
    )
    ctr_aero = Contract(
        organization_id=org_b.id,
        supplier_id=sup_aero.id,
        contract_number="AERO-MSA-9001",
        title="Ti-6Al-4V Turbine Ring Supply Agreement",
        contract_type="Master Supply Agreement",
        status="Active",
        currency="USD",
        total_contract_value=Decimal("8900000.0000"),
        ytd_invoiced_spend=Decimal("4100000.0000"),
        effective_date=date(2026, 1, 1),
        expiration_date=date(2028, 12, 31),
        renewal_notice_days=120,
        auto_renew=False,
        payment_terms="Net 60",
        covered_plants=["Seattle Turbine Composites"],
        contract_owner="Elena Vance",
        legal_reviewer="Aerospace Legal",
        compliance_score_pct=Decimal("99.10"),
        price_schedule=[],
        sla_terms=[],
        summary="Tenant B confidential aerospace titanium supply contract.",
    )
    db.add_all([ctr_steel, ctr_maint, ctr_aero])
    db.flush()

    ver_steel_v1 = ContractVersion(
        organization_id=org_a.id,
        contract_id=ctr_steel.id,
        version_number="v1.0",
        amendment_code="BASE",
        title="Executed Base Master Supply Agreement",
        status="Executed Active",
        effective_from=date(2026, 1, 1),
        effective_to=date(2027, 12, 31),
        commercial_delta=Decimal("0.0000"),
        clause_summary="Base pricing schedule and quality acceptance clauses.",
    )
    db.add(ver_steel_v1)
    db.flush()

    obl_price = Obligation(
        organization_id=org_a.id,
        contract_id=ctr_steel.id,
        contract_version_id=ver_steel_v1.id,
        clause_ref="§4.2",
        title="Indexed Alloy Price Cap & Variance Tolerance",
        category="Pricing & Volume Rebate",
        threshold="Unit price variance <= 1.5% without written amendment",
        actual_performance="+10.0% billed on INV-88412 ($156.75 vs $142.50)",
        verification_frequency="Per Shipment",
        financial_penalty_rule="100% overbill credit note within 15 business days",
        activation_state="VERIFIED_ACTIVE",
        compliance_status="Breached",
        estimated_exposure=Decimal("45600.0000"),
        verified_by_id=USER_LEAD_ID,
        verified_by_name="David Chen",
        verified_at=datetime.now(timezone.utc),
    )
    obl_rebate_draft = Obligation(
        organization_id=org_a.id,
        contract_id=ctr_steel.id,
        contract_version_id=ver_steel_v1.id,
        clause_ref="§7.4",
        title="Annual Volume Tier Rebate (>10,000 units)",
        category="Pricing & Volume Rebate",
        threshold="3.0% retrospective credit above 10,000 accepted billets",
        actual_performance="6,400 units YTD — projected to cross threshold in Q4",
        verification_frequency="Quarterly",
        financial_penalty_rule="Annual credit memo issued within 30 days of fiscal close",
        activation_state="DRAFT_AI_EXTRACTED",
        compliance_status="Pending Verification",
        estimated_exposure=Decimal("0.0000"),
    )
    db.add_all([obl_price, obl_rebate_draft])
    db.flush()

    # ── Documents & Transactions ────────────────────────────────────────────
    doc_msa = Document(
        organization_id=org_a.id,
        supplier_id=sup_steel.id,
        contract_id=ctr_steel.id,
        document_code="DOC-MSA-0041",
        file_name="MSA-2026-0041_Midwest_Precision_Alloys_Signed.pdf",
        category="Executed Contract",
        plant="Detroit Powertrain Plant",
        uploaded_by="David Chen",
        file_size_kb=2480,
        version="v1.0",
        verification_state="Indexed & Verified",
        extracted_clauses_count=18,
        sha256_digest=hashlib.sha256(b"MSA-2026-0041-v1.0").hexdigest(),
        storage_key=f"org/{org_a.id}/docs/DOC-MSA-0041/MSA-2026-0041.pdf",
    )
    doc_aero = Document(
        organization_id=org_b.id,
        supplier_id=sup_aero.id,
        contract_id=ctr_aero.id,
        document_code="DOC-AERO-9001",
        file_name="AERO-MSA-9001_Classified.pdf",
        category="Executed Contract",
        plant="Seattle Turbine Composites",
        uploaded_by="Elena Vance",
        file_size_kb=1920,
        version="v1.0",
        verification_state="Indexed & Verified",
        extracted_clauses_count=22,
        sha256_digest=hashlib.sha256(b"AERO-MSA-9001-v1.0").hexdigest(),
        storage_key=f"org/{org_b.id}/docs/DOC-AERO-9001/AERO-MSA-9001.pdf",
    )
    db.add_all([doc_msa, doc_aero])
    db.flush()

    txn_inv = Transaction(
        organization_id=org_a.id,
        supplier_id=sup_steel.id,
        contract_id=ctr_steel.id,
        plant_id=plant_detroit.id,
        business_module="Goods Assurance",
        txn_type="INVOICE",
        source_system="Oracle Fusion AP",
        external_txn_id="INV-88412",
        po_number="PO-2026-7741",
        txn_date=date(2026, 11, 14),
        quantity=Decimal("3200.0000"),
        accepted_quantity=Decimal("3200.0000"),
        unit_price=Decimal("156.7500"),
        total_amount=Decimal("501600.0000"),
        currency="USD",
        dedupe_hash=hashlib.sha256(b"ORG-A:OracleFusionAP:INV-88412").hexdigest(),
        raw_metadata={"sku": "ALLOY-4140-BIL", "contractedUnitPrice": "142.50"},
    )
    db.add(txn_inv)
    db.flush()

    # ── Assurance Run, Check, Cases, Evidence, Approvals ────────────────────
    run_1 = AssuranceRun(
        organization_id=org_a.id,
        supplier_id=sup_steel.id,
        contract_id=ctr_steel.id,
        run_code="RUN-2026-0001",
        entry_point="Continuous Monitoring",
        business_module="Goods Assurance",
        period_start=date(2026, 11, 1),
        period_end=date(2026, 11, 30),
        initiated_by="Continuous Monitoring Scheduler",
        outcome="POTENTIAL_EXCEPTION",
        calculated_exposure=Decimal("45600.0000"),
        summary="Detected +10.0% unit price overbill on INV-88412 vs MSA-2026-0041 §4.2.",
        dedupe_key="cm-msa-2026-0041-inv-88412",
    )
    db.add(run_1)
    db.flush()

    check_1 = AssuranceCheck(
        organization_id=org_a.id,
        run_id=run_1.id,
        obligation_id=obl_price.id,
        rule_code="GOODS_PRICE_VARIANCE_MAX_1_5PCT",
        decision_outcome="POTENTIAL_EXCEPTION",
        calculated_exposure=Decimal("45600.0000"),
        missing_evidence=[],
        dedupe_key="chk-msa-2026-0041-inv-88412-price",
    )
    db.add(check_1)
    db.flush()

    case_1 = AssuranceCase(
        organization_id=org_a.id,
        supplier_id=sup_steel.id,
        contract_id=ctr_steel.id,
        obligation_id=obl_price.id,
        check_id=check_1.id,
        case_number="SAC-2026-101",
        title="4140 Billet Unit Price Overbill on INV-88412 (+10.0%)",
        business_module="Goods Assurance",
        lifecycle_state="UNDER_INVESTIGATION",
        classification="POTENTIAL_EXCEPTION",
        priority="Critical",
        claim_amount=Decimal("45600.0000"),
        agreed_recovery=Decimal("0.0000"),
        owner_id=USER_LEAD_ID,
        owner_name="David Chen",
        target_resolution_date=date.today() + timedelta(days=14),
        clause_citations=["MSA-2026-0041 §4.2"],
        next_action="Verify primary invoice evidence and confirm non-compliance.",
    )
    case_aero = AssuranceCase(
        organization_id=org_b.id,
        supplier_id=sup_aero.id,
        contract_id=ctr_aero.id,
        case_number="SAC-AERO-001",
        title="Tenant B Isolated Titanium Delivery Audit",
        business_module="Goods Assurance",
        lifecycle_state="POTENTIAL_EXCEPTION",
        classification="POTENTIAL_EXCEPTION",
        priority="Medium",
        claim_amount=Decimal("18500.0000"),
        agreed_recovery=Decimal("0.0000"),
        owner_id=USER_ORGB_VP_ID,
        owner_name="Elena Vance",
        target_resolution_date=date.today() + timedelta(days=21),
        clause_citations=["AERO-MSA-9001 §6.1"],
        next_action="Tenant B internal review.",
    )
    db.add_all([case_1, case_aero])
    db.flush()

    ev_1 = EvidenceItem(
        organization_id=org_a.id,
        case_id=case_1.id,
        document_id=doc_msa.id,
        transaction_id=txn_inv.id,
        field_label="Invoiced Unit Price vs Contract Schedule",
        contract_expectation="$142.50 / EA (tolerance <= 1.5%)",
        observed_value="$156.75 / EA on INV-88412 (3,200 EA)",
        source_system="Oracle Fusion AP",
        source_ref="INV-88412",
        provenance_hash=hashlib.sha256(b"INV-88412:156.75:MSA-2026-0041").hexdigest(),
        verified_by_human=False,
    )
    db.add(ev_1)

    approval_1 = ApprovalWorkflow(
        organization_id=org_a.id,
        case_id=case_1.id,
        workflow_code="APR-2026-101",
        title="Recovery Credit Memo Claim — Midwest Precision Alloys ($45,600)",
        workflow_type="Recovery Claim Issuance",
        supplier_name=sup_steel.legal_name,
        contract_number=ctr_steel.contract_number,
        amount=Decimal("45600.0000"),
        current_stage="Stage 1 — Finance Controller Sign-Off",
        approver_role="FINANCE_CONTROLLER",
        assigned_approver="Richard Sterling",
        submitted_by_id=USER_LEAD_ID,
        submitted_by_name="David Chen",
        status="Pending Approval",
        sla_due_date=date.today() + timedelta(days=5),
    )
    db.add(approval_1)

    db.add(
        AuditLog(
            organization_id=org_a.id,
            actor_id=USER_PLATADMIN_ID,
            actor_name="Rajesh Verma",
            actor_role="Platform Admin",
            module="Settings",
            action="MILESTONE_1_SEED_INITIALIZED",
            entity_type="Organization",
            entity_ref=org_a.code,
            plant="Global",
            outcome="Success",
            details="Initialized Milestone 1 multi-tenant foundation seed data.",
            request_id="req_seed_0001",
        )
    )

    db.commit()


if __name__ == "__main__":
    session = SessionLocal()
    try:
        seed_database(session)
        print("Milestone 1 seed completed successfully.")
    finally:
        clear_rls_context(session)
        session.close()
