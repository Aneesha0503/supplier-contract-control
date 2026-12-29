"""Coherent synthetic manufacturing scenario graph shared across all four source generators.

All company names, people, addresses, tax IDs, DUNS numbers, and domains (.example) are
100% fictional. Every cross-system identifier (supplier_code, contract_number, po_number,
grn_number, inspection_number, ncr_number, capa_number, invoice_number, payment_reference,
document_id, thread_id) is coordinated here so ApexERP, ApexDMS, ApexQMS, and ApexMail
maintain referential integrity while preserving strict source-system ownership.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Optional

from factory.config import DeterministicIdFactory, FactoryConfig
from factory.schemas.common import ScenarioDefinition, fmt_money, fmt_qty
from factory.schemas.dms import (
    DmsContractAmendmentRecord,
    DmsContractRecord,
    DmsContractVersionRecord,
)
from factory.schemas.erp import (
    ErpGoodsReceipt,
    ErpGoodsReceiptLine,
    ErpInvoice,
    ErpInvoiceLine,
    ErpPaymentRecord,
    ErpPurchaseOrder,
    ErpPurchaseOrderLine,
    ErpSupplierRecord,
)
from factory.schemas.qms import (
    QmsCapaRecord,
    QmsDefectRecord,
    QmsInspectionRecord,
    QmsNcrRecord,
    QmsQualityCertificate,
)


@dataclass(frozen=True)
class MailBlueprint:
    """Blueprints for ApexMail threads & messages (materialized into EML/HTML/PDF by ApexMail generator)."""

    scenario_id: str
    thread_id: str
    subject: str
    topic_category: str
    supplier_code: str
    contract_number: Optional[str]
    po_number: Optional[str]
    grn_number: Optional[str]
    invoice_number: Optional[str]
    supplier_responded: bool
    messages: list[dict[str, Any]]


@dataclass(frozen=True)
class DmsDocBlueprint:
    """Blueprints for ApexDMS downloadable documents (materialized into PDF/DOCX/XLSX by ApexDMS generator)."""

    scenario_id: str
    document_id: str
    document_category: str
    title: str
    file_name: str
    file_format: str  # PDF | DOCX | XLSX
    supplier_code: str
    contract_number: Optional[str]
    po_number: Optional[str]
    grn_number: Optional[str]
    effective_date: str
    status: str
    owner_name: str
    record_version: str
    days_offset: int
    sections: list[tuple[str, list[str]]] = field(default_factory=list)
    table_headers: list[str] = field(default_factory=list)
    table_rows: list[list[str]] = field(default_factory=list)


@dataclass
class ManufacturingWorld:
    config: FactoryConfig
    buyer_org: dict[str, Any]
    suppliers: list[ErpSupplierRecord]
    contracts: list[DmsContractRecord]
    amendments: list[DmsContractAmendmentRecord]
    contract_versions: list[DmsContractVersionRecord]
    purchase_orders: list[ErpPurchaseOrder]
    goods_receipts: list[ErpGoodsReceipt]
    invoices: list[ErpInvoice]
    payments: list[ErpPaymentRecord]
    inspections: list[QmsInspectionRecord]
    defects: list[QmsDefectRecord]
    ncrs: list[QmsNcrRecord]
    capas: list[QmsCapaRecord]
    quality_certificates: list[QmsQualityCertificate]
    dms_doc_blueprints: list[DmsDocBlueprint]
    mail_blueprints: list[MailBlueprint]
    scenarios: list[ScenarioDefinition]


def build_manufacturing_world(config: FactoryConfig) -> ManufacturingWorld:
    ids = DeterministicIdFactory(seed=config.seed, tenant_id=config.tenant_id)
    tenant_id = config.tenant_id

    buyer_org = {
        "tenant_id": tenant_id,
        "legal_name": config.buyer_org_name,
        "headquarters": "1400 Meridian Industrial Pkwy, Detroit, MI 48201, USA",
        "domain": "helios-mfg.example",
        "plants": [
            {"plant_code": "PLT-DET-01", "name": "Detroit Powertrain Assembly", "country": "US"},
            {"plant_code": "PLT-AUS-02", "name": "Austin Robotics & Actuators Plant", "country": "US"},
            {"plant_code": "PLT-MUC-03", "name": "Bavaria Precision Machining Plant", "country": "DE"},
        ],
        "contacts": {
            "vp_sourcing": ("Hannah Mercer", "h.mercer@helios-mfg.example"),
            "procurement_lead": ("Devon Patel", "d.patel@helios-mfg.example"),
            "qa_manager": ("Nadia Kowalski", "n.kowalski@helios-mfg.example"),
            "ap_controller": ("Marcus Chen", "m.chen@helios-mfg.example"),
        },
    }

    # ── 1. Five Fictional Suppliers (Owned by ApexERP) ─────────────────────────
    supplier_specs = [
        (
            "SUP-1001", "Kestrel Precision Foundry Ltd.", "US-38-9041120", "08-412-9001", "US",
            "820 Foundry Way, Cleveland, OH 44114, USA", "Henrik Lindholm", "h.lindholm@kestrel-foundry.example",
            "NET-45", "USD", "PLT-DET-01", "ACTIVE", "CTR-2025-1001",
        ),
        (
            "SUP-1002", "Nordvik Specialty Alloys AG", "DE-298441092", "31-502-7741", "DE",
            "Industriestrasse 44, 80939 Munich, Germany", "Astrid Solberg", "a.solberg@nordvik-alloys.example",
            "NET-60", "USD", "PLT-MUC-03", "ACTIVE", "CTR-2025-1002",
        ),
        (
            "SUP-1003", "Valen Industrial Coatings Inc.", "US-74-5518204", "07-884-3312", "US",
            "2150 Surface Tech Blvd, Austin, TX 78758, USA", "Carlos Ramirez", "c.ramirez@valen-coatings.example",
            "NET-30", "USD", "PLT-AUS-02", "ACTIVE", "CTR-2025-1003",
        ),
        (
            "SUP-1004", "Solarix Motion Systems GmbH", "DE-411908234", "34-219-6605", "DE",
            "Werkstrasse 18, 70469 Stuttgart, Germany", "Lukas Weber", "l.weber@solarix-motion.example",
            "NET-45", "EUR", "PLT-MUC-03", "ACTIVE", "CTR-2026-1004R",
        ),
        (
            "SUP-1005", "Meridian Fasteners & Forgings Co.", "US-52-3309481", "05-611-2980", "US",
            "410 Forge Avenue, Pittsburgh, PA 15222, USA", "Priya Nair", "p.nair@meridian-fasteners.example",
            "NET-30", "USD", "PLT-DET-01", "ACTIVE", "CTR-2025-1005",
        ),
    ]
    suppliers: list[ErpSupplierRecord] = []
    supplier_map: dict[str, ErpSupplierRecord] = {}
    for idx, sp in enumerate(supplier_specs):
        rec = ErpSupplierRecord(
            source_record_id=ids.stable_uuid("APEX_ERP:SUPPLIER", sp[0]),
            source_system_code="APEX_ERP",
            tenant_id=tenant_id,
            scenario_id="SCN-MASTER",
            supplier_code=sp[0],
            legal_name=sp[1],
            tax_id=sp[2],
            duns_number=sp[3],
            country=sp[4],
            address=sp[5],
            primary_contact_name=sp[6],
            primary_contact_email=sp[7],
            payment_terms=sp[8],
            default_currency=sp[9],
            assigned_plant_code=sp[10],
            status=sp[11],
            record_version="1.0",
            created_at=ids.timestamp(-60 + idx),
            updated_at=ids.timestamp(-10 + idx),
            related_refs={"primary_contract_number": sp[12]},
        )
        suppliers.append(rec)
        supplier_map[rec.supplier_code] = rec

    # ── 2. Contracts, Amendments & Versions (Owned by ApexDMS) ─────────────────
    contracts: list[DmsContractRecord] = [
        DmsContractRecord(
            source_record_id=ids.stable_uuid("APEX_DMS:CONTRACT", "CTR-2025-1001"),
            source_system_code="APEX_DMS",
            tenant_id=tenant_id,
            scenario_id="SCN-01",
            contract_number="CTR-2025-1001",
            title="Master Supply Agreement — Precision Castings & Valve Manifolds",
            supplier_code="SUP-1001",
            supplier_name=supplier_map["SUP-1001"].legal_name,
            plant_code="PLT-DET-01",
            contract_type="MSA",
            currency="USD",
            annual_ceiling_amount=fmt_money("2500000.00"),
            price_tolerance_pct="1.50",
            sla_delivery_grace_days=5,
            sla_ld_rate_pct_per_week="1.00",
            effective_from="2025-07-01",
            effective_to="2027-06-30",
            status="ACTIVE",
            current_version="v1.0",
            commercial_schedule=[
                {"sku_code": "SKU-HV-4420", "description": "CNC Hydraulic Valve Manifold", "uom": "EA", "unit_price": "412.00"},
                {"sku_code": "SKU-BR-1180", "description": "Precision Bearing Housing", "uom": "EA", "unit_price": "185.00"},
            ],
            owner_name="Hannah Mercer",
            record_version="1.0",
            created_at=ids.timestamp(-50),
            updated_at=ids.timestamp(-50),
            related_refs={"supplier_code": "SUP-1001"},
        ),
        DmsContractRecord(
            source_record_id=ids.stable_uuid("APEX_DMS:CONTRACT", "CTR-2025-1002"),
            source_system_code="APEX_DMS",
            tenant_id=tenant_id,
            scenario_id="SCN-03",
            contract_number="CTR-2025-1002",
            title="Global Alloy & Stainless Coil Supply Agreement",
            supplier_code="SUP-1002",
            supplier_name=supplier_map["SUP-1002"].legal_name,
            plant_code="PLT-MUC-03",
            contract_type="MSA",
            currency="USD",
            annual_ceiling_amount=fmt_money("3200000.00"),
            price_tolerance_pct="1.50",
            sla_delivery_grace_days=7,
            sla_ld_rate_pct_per_week="0.75",
            effective_from="2025-09-01",
            effective_to="2027-08-31",
            status="ACTIVE",
            current_version="v2.0",
            commercial_schedule=[
                {"sku_code": "SKU-AL-7075", "description": "7075-T6 Aerospace Aluminum Billet", "uom": "MT", "unit_price": "3840.00"},
                {"sku_code": "SKU-SS-316L", "description": "316L Cold-Rolled Stainless Coil", "uom": "MT", "unit_price": "2810.00"},
            ],
            owner_name="Hannah Mercer",
            record_version="2.0",
            created_at=ids.timestamp(-48),
            updated_at=ids.timestamp(45),
            related_refs={"supplier_code": "SUP-1002", "latest_amendment": "AMD-2026-001"},
        ),
        DmsContractRecord(
            source_record_id=ids.stable_uuid("APEX_DMS:CONTRACT", "CTR-2025-1003"),
            source_system_code="APEX_DMS",
            tenant_id=tenant_id,
            scenario_id="SCN-06",
            contract_number="CTR-2025-1003",
            title="Thermal Barrier Coating & Surface Treatment Agreement",
            supplier_code="SUP-1003",
            supplier_name=supplier_map["SUP-1003"].legal_name,
            plant_code="PLT-AUS-02",
            contract_type="MSA",
            currency="USD",
            annual_ceiling_amount=fmt_money("950000.00"),
            price_tolerance_pct="1.00",
            sla_delivery_grace_days=4,
            sla_ld_rate_pct_per_week="1.25",
            effective_from="2025-06-01",
            effective_to="2027-05-31",
            status="ACTIVE",
            current_version="v1.0",
            commercial_schedule=[
                {"sku_code": "SKU-CT-900", "description": "Plasma Thermal Barrier Coating Kit", "uom": "EA", "unit_price": "74.50"},
            ],
            owner_name="Devon Patel",
            record_version="1.0",
            created_at=ids.timestamp(-46),
            updated_at=ids.timestamp(-46),
            related_refs={"supplier_code": "SUP-1003"},
        ),
        DmsContractRecord(
            source_record_id=ids.stable_uuid("APEX_DMS:CONTRACT", "CTR-2023-1004"),
            source_system_code="APEX_DMS",
            tenant_id=tenant_id,
            scenario_id="SCN-07",
            contract_number="CTR-2023-1004",
            title="Legacy Servo Actuator Framework Agreement (EXPIRED)",
            supplier_code="SUP-1004",
            supplier_name=supplier_map["SUP-1004"].legal_name,
            plant_code="PLT-MUC-03",
            contract_type="MSA",
            currency="EUR",
            annual_ceiling_amount=fmt_money("1400000.00"),
            price_tolerance_pct="1.00",
            sla_delivery_grace_days=5,
            sla_ld_rate_pct_per_week="1.00",
            effective_from="2023-01-01",
            effective_to="2025-12-31",
            status="EXPIRED",
            current_version="v1.0",
            commercial_schedule=[
                {"sku_code": "SKU-ACT-520", "description": "High-Torque Servo Actuator Module", "uom": "EA", "unit_price": "590.00"},
            ],
            owner_name="Hannah Mercer",
            record_version="1.0",
            created_at=ids.timestamp(-90),
            updated_at=ids.timestamp(-15),
            related_refs={"supplier_code": "SUP-1004", "conflicting_draft_amendment": "AMD-2026-DRAFT-004"},
        ),
        DmsContractRecord(
            source_record_id=ids.stable_uuid("APEX_DMS:CONTRACT", "CTR-2026-1004R"),
            source_system_code="APEX_DMS",
            tenant_id=tenant_id,
            scenario_id="SCN-10",
            contract_number="CTR-2026-1004R",
            title="Renewed Servo Actuator Supply Agreement (2026-2028)",
            supplier_code="SUP-1004",
            supplier_name=supplier_map["SUP-1004"].legal_name,
            plant_code="PLT-MUC-03",
            contract_type="RENEWAL_MSA",
            currency="EUR",
            annual_ceiling_amount=fmt_money("1800000.00"),
            price_tolerance_pct="1.00",
            sla_delivery_grace_days=5,
            sla_ld_rate_pct_per_week="1.00",
            effective_from="2026-03-01",
            effective_to="2028-02-29",
            status="ACTIVE",
            current_version="v1.0",
            commercial_schedule=[
                {"sku_code": "SKU-ACT-520", "description": "High-Torque Servo Actuator Module", "uom": "EA", "unit_price": "620.00"},
            ],
            owner_name="Hannah Mercer",
            record_version="1.0",
            created_at=ids.timestamp(40),
            updated_at=ids.timestamp(45),
            related_refs={"supplier_code": "SUP-1004", "supersedes_contract": "CTR-2023-1004"},
        ),
        DmsContractRecord(
            source_record_id=ids.stable_uuid("APEX_DMS:CONTRACT", "CTR-2025-1005"),
            source_system_code="APEX_DMS",
            tenant_id=tenant_id,
            scenario_id="SCN-04",
            contract_number="CTR-2025-1005",
            title="Master Fasteners & Forgings Supply Agreement",
            supplier_code="SUP-1005",
            supplier_name=supplier_map["SUP-1005"].legal_name,
            plant_code="PLT-DET-01",
            contract_type="MSA",
            currency="USD",
            annual_ceiling_amount=fmt_money("1650000.00"),
            price_tolerance_pct="1.00",
            sla_delivery_grace_days=5,
            sla_ld_rate_pct_per_week="1.00",
            effective_from="2025-08-01",
            effective_to="2027-07-31",
            status="ACTIVE",
            current_version="v1.0",
            commercial_schedule=[
                {"sku_code": "SKU-FST-880", "description": "Titanium Torque Bolt Kit — Grade 5", "uom": "EA", "unit_price": "48.00"},
                {"sku_code": "SKU-SHF-310", "description": "Forged Drive Shaft Blank", "uom": "EA", "unit_price": "260.00"},
            ],
            owner_name="Devon Patel",
            record_version="1.0",
            created_at=ids.timestamp(-44),
            updated_at=ids.timestamp(-44),
            related_refs={"supplier_code": "SUP-1005"},
        ),
    ]

    amendments: list[DmsContractAmendmentRecord] = [
        DmsContractAmendmentRecord(
            source_record_id=ids.stable_uuid("APEX_DMS:AMENDMENT", "AMD-2026-001"),
            source_system_code="APEX_DMS",
            tenant_id=tenant_id,
            scenario_id="SCN-08",
            amendment_number="AMD-2026-001",
            contract_number="CTR-2025-1002",
            supplier_code="SUP-1002",
            title="Amendment #1 — Q1 Volume Tier Discount on 316L Stainless Coil",
            amendment_type="PRICE_REVISION",
            status="EXECUTED",
            effective_from="2026-03-01",
            prior_version="v1.0",
            resulting_version="v2.0",
            sku_code="SKU-SS-316L",
            prior_unit_price=fmt_money("2950.00"),
            new_unit_price=fmt_money("2810.00"),
            currency="USD",
            summary="Bilateral executed price reduction from $2,950.00/MT to $2,810.00/MT effective 2026-03-01.",
            signed_by_buyer="Hannah Mercer",
            signed_by_supplier="Astrid Solberg",
            record_version="1.0",
            created_at=ids.timestamp(40),
            updated_at=ids.timestamp(45),
            related_refs={"contract_number": "CTR-2025-1002", "executed_document_id": "DMS-AMD-2026-001"},
        ),
        DmsContractAmendmentRecord(
            source_record_id=ids.stable_uuid("APEX_DMS:AMENDMENT", "AMD-2026-DRAFT-004"),
            source_system_code="APEX_DMS",
            tenant_id=tenant_id,
            scenario_id="SCN-07",
            amendment_number="AMD-2026-DRAFT-004",
            contract_number="CTR-2023-1004",
            supplier_code="SUP-1004",
            title="Unsigned Supplier Draft — Actuator Price Uplift to EUR 650.00",
            amendment_type="PRICE_REVISION",
            status="UNSIGNED_DRAFT",
            effective_from="2026-01-01",
            prior_version="v1.0",
            resulting_version="v2.0-DRAFT",
            sku_code="SKU-ACT-520",
            prior_unit_price=fmt_money("590.00"),
            new_unit_price=fmt_money("650.00"),
            currency="EUR",
            summary="Unilateral supplier draft proposing EUR 650.00/EA on expired CTR-2023-1004; NOT signed by buyer.",
            signed_by_buyer=None,
            signed_by_supplier="Lukas Weber",
            record_version="0.9",
            created_at=ids.timestamp(5),
            updated_at=ids.timestamp(5),
            related_refs={"contract_number": "CTR-2023-1004", "draft_document_id": "DMS-AMD-DRAFT-004"},
        ),
    ]

    contract_versions: list[DmsContractVersionRecord] = [
        DmsContractVersionRecord(
            source_record_id=ids.stable_uuid("APEX_DMS:VERSION", "CTR-2025-1001:v1.0"),
            source_system_code="APEX_DMS",
            tenant_id=tenant_id,
            scenario_id="SCN-01",
            version_id="VER-1001-01",
            contract_number="CTR-2025-1001",
            supplier_code="SUP-1001",
            sequence_number=1,
            version_label="v1.0",
            version_status="EFFECTIVE",
            effective_from="2025-07-01",
            effective_to="2027-06-30",
            executed_document_id="DMS-CTR-2025-1001",
            commercial_schedule=contracts[0].commercial_schedule,
            record_version="1.0",
            created_at=ids.timestamp(-50),
            updated_at=ids.timestamp(-50),
            related_refs={"contract_number": "CTR-2025-1001"},
        ),
        DmsContractVersionRecord(
            source_record_id=ids.stable_uuid("APEX_DMS:VERSION", "CTR-2025-1002:v1.0"),
            source_system_code="APEX_DMS",
            tenant_id=tenant_id,
            scenario_id="SCN-03",
            version_id="VER-1002-01",
            contract_number="CTR-2025-1002",
            supplier_code="SUP-1002",
            sequence_number=1,
            version_label="v1.0",
            version_status="SUPERSEDED",
            effective_from="2025-09-01",
            effective_to="2026-03-01",
            executed_document_id="DMS-CTR-2025-1002",
            commercial_schedule=[
                {"sku_code": "SKU-AL-7075", "description": "7075-T6 Aerospace Aluminum Billet", "uom": "MT", "unit_price": "3840.00"},
                {"sku_code": "SKU-SS-316L", "description": "316L Cold-Rolled Stainless Coil", "uom": "MT", "unit_price": "2950.00"},
            ],
            record_version="1.0",
            created_at=ids.timestamp(-48),
            updated_at=ids.timestamp(45),
            related_refs={"contract_number": "CTR-2025-1002"},
        ),
        DmsContractVersionRecord(
            source_record_id=ids.stable_uuid("APEX_DMS:VERSION", "CTR-2025-1002:v2.0"),
            source_system_code="APEX_DMS",
            tenant_id=tenant_id,
            scenario_id="SCN-08",
            version_id="VER-1002-02",
            contract_number="CTR-2025-1002",
            supplier_code="SUP-1002",
            sequence_number=2,
            version_label="v2.0",
            version_status="EFFECTIVE",
            effective_from="2026-03-01",
            effective_to="2027-08-31",
            executed_document_id="DMS-AMD-2026-001",
            commercial_schedule=contracts[1].commercial_schedule,
            record_version="2.0",
            created_at=ids.timestamp(45),
            updated_at=ids.timestamp(45),
            related_refs={"contract_number": "CTR-2025-1002", "amendment_number": "AMD-2026-001"},
        ),
        DmsContractVersionRecord(
            source_record_id=ids.stable_uuid("APEX_DMS:VERSION", "CTR-2025-1003:v1.0"),
            source_system_code="APEX_DMS",
            tenant_id=tenant_id,
            scenario_id="SCN-06",
            version_id="VER-1003-01",
            contract_number="CTR-2025-1003",
            supplier_code="SUP-1003",
            sequence_number=1,
            version_label="v1.0",
            version_status="EFFECTIVE",
            effective_from="2025-06-01",
            effective_to="2027-05-31",
            executed_document_id="DMS-CTR-2025-1003",
            commercial_schedule=contracts[2].commercial_schedule,
            record_version="1.0",
            created_at=ids.timestamp(-46),
            updated_at=ids.timestamp(-46),
            related_refs={"contract_number": "CTR-2025-1003"},
        ),
        DmsContractVersionRecord(
            source_record_id=ids.stable_uuid("APEX_DMS:VERSION", "CTR-2023-1004:v1.0"),
            source_system_code="APEX_DMS",
            tenant_id=tenant_id,
            scenario_id="SCN-07",
            version_id="VER-1004-01",
            contract_number="CTR-2023-1004",
            supplier_code="SUP-1004",
            sequence_number=1,
            version_label="v1.0",
            version_status="EXPIRED",
            effective_from="2023-01-01",
            effective_to="2025-12-31",
            executed_document_id="DMS-CTR-2023-1004",
            commercial_schedule=contracts[3].commercial_schedule,
            record_version="1.0",
            created_at=ids.timestamp(-90),
            updated_at=ids.timestamp(-15),
            related_refs={"contract_number": "CTR-2023-1004"},
        ),
        DmsContractVersionRecord(
            source_record_id=ids.stable_uuid("APEX_DMS:VERSION", "CTR-2026-1004R:v1.0"),
            source_system_code="APEX_DMS",
            tenant_id=tenant_id,
            scenario_id="SCN-10",
            version_id="VER-1004R-01",
            contract_number="CTR-2026-1004R",
            supplier_code="SUP-1004",
            sequence_number=1,
            version_label="v1.0",
            version_status="EFFECTIVE",
            effective_from="2026-03-01",
            effective_to="2028-02-29",
            executed_document_id="DMS-CTR-2026-1004R",
            commercial_schedule=contracts[4].commercial_schedule,
            record_version="1.0",
            created_at=ids.timestamp(45),
            updated_at=ids.timestamp(45),
            related_refs={"contract_number": "CTR-2026-1004R"},
        ),
        DmsContractVersionRecord(
            source_record_id=ids.stable_uuid("APEX_DMS:VERSION", "CTR-2025-1005:v1.0"),
            source_system_code="APEX_DMS",
            tenant_id=tenant_id,
            scenario_id="SCN-04",
            version_id="VER-1005-01",
            contract_number="CTR-2025-1005",
            supplier_code="SUP-1005",
            sequence_number=1,
            version_label="v1.0",
            version_status="EFFECTIVE",
            effective_from="2025-08-01",
            effective_to="2027-07-31",
            executed_document_id="DMS-CTR-2025-1005",
            commercial_schedule=contracts[5].commercial_schedule,
            record_version="1.0",
            created_at=ids.timestamp(-44),
            updated_at=ids.timestamp(-44),
            related_refs={"contract_number": "CTR-2025-1005"},
        ),
    ]

    # ── 3. Operational Transactions across all 11 Scenarios ────────────────────
    purchase_orders: list[ErpPurchaseOrder] = []
    goods_receipts: list[ErpGoodsReceipt] = []
    invoices: list[ErpInvoice] = []
    payments: list[ErpPaymentRecord] = []
    inspections: list[QmsInspectionRecord] = []
    defects: list[QmsDefectRecord] = []
    ncrs: list[QmsNcrRecord] = []
    capas: list[QmsCapaRecord] = []
    quality_certificates: list[QmsQualityCertificate] = []
    dms_doc_blueprints: list[DmsDocBlueprint] = []
    mail_blueprints: list[MailBlueprint] = []
    scenarios: list[ScenarioDefinition] = []

    def add_po(
        scn: str, po_num: str, sup: str, ctr: str, ver: str, plant: str,
        day: int, due_day: int, curr: str, sku: str, desc: str, uom: str,
        qty: Decimal, unit_price: Decimal, status: str = "RELEASED",
    ) -> ErpPurchaseOrder:
        amt = qty * unit_price
        line = ErpPurchaseOrderLine(
            line_id=ids.stable_uuid("APEX_ERP:PO_LINE", f"{po_num}:1"),
            line_number=1,
            sku_code=sku,
            description=desc,
            uom=uom,
            ordered_qty=fmt_qty(qty),
            unit_price=fmt_money(unit_price),
            line_amount=fmt_money(amt),
            currency=curr,
            contract_number=ctr,
            promised_delivery_date=ids.date_str(due_day),
        )
        po = ErpPurchaseOrder(
            source_record_id=ids.stable_uuid("APEX_ERP:PO", po_num),
            source_system_code="APEX_ERP",
            tenant_id=tenant_id,
            scenario_id=scn,
            po_number=po_num,
            supplier_code=sup,
            contract_number=ctr,
            contract_version_ref=ver,
            plant_code=plant,
            buyer_name="Devon Patel",
            order_date=ids.date_str(day),
            promised_delivery_date=ids.date_str(due_day),
            currency=curr,
            total_amount=fmt_money(amt),
            status=status,
            lines=[line],
            record_version="1.0",
            created_at=ids.timestamp(day),
            updated_at=ids.timestamp(day + 1),
            related_refs={"supplier_code": sup, "contract_number": ctr},
        )
        purchase_orders.append(po)
        return po

    def add_grn(
        scn: str, grn_num: str, po_num: str, sup: str, plant: str, day: int,
        dn_ref: str, sku: str, uom: str, qty: Decimal, bin_loc: str = "DOCK-A1",
    ) -> ErpGoodsReceipt:
        grn = ErpGoodsReceipt(
            source_record_id=ids.stable_uuid("APEX_ERP:GRN", grn_num),
            source_system_code="APEX_ERP",
            tenant_id=tenant_id,
            scenario_id=scn,
            grn_number=grn_num,
            po_number=po_num,
            supplier_code=sup,
            plant_code=plant,
            receipt_date=ids.date_str(day),
            delivery_note_ref=dn_ref,
            received_by="Owen Brooks",
            status="POSTED",
            lines=[
                ErpGoodsReceiptLine(
                    grn_line_id=ids.stable_uuid("APEX_ERP:GRN_LINE", f"{grn_num}:1"),
                    po_line_number=1,
                    sku_code=sku,
                    uom=uom,
                    received_qty=fmt_qty(qty),
                    warehouse_bin=bin_loc,
                )
            ],
            record_version="1.0",
            created_at=ids.timestamp(day, hours=11),
            updated_at=ids.timestamp(day, hours=11),
            related_refs={"supplier_code": sup, "po_number": po_num, "delivery_note_ref": dn_ref},
        )
        goods_receipts.append(grn)
        return grn

    def add_inv(
        scn: str, inv_num: str, doc_type: str, sup: str, po_num: str, ctr: str,
        grn_nums: list[str], day: int, curr: str, sku: str, uom: str,
        qty: Decimal, unit_price: Decimal, status: str, notes: str,
        related_inv: Optional[str] = None, sign: int = 1,
    ) -> ErpInvoice:
        subtotal = (qty * unit_price) * Decimal(sign)
        tax = Decimal("0.00")
        total = subtotal + tax
        inv = ErpInvoice(
            source_record_id=ids.stable_uuid("APEX_ERP:INVOICE", inv_num),
            source_system_code="APEX_ERP",
            tenant_id=tenant_id,
            scenario_id=scn,
            invoice_number=inv_num,
            document_type=doc_type,
            supplier_code=sup,
            po_number=po_num,
            contract_number=ctr,
            grn_numbers=grn_nums,
            related_invoice_number=related_inv,
            invoice_date=ids.date_str(day),
            due_date=ids.date_str(day + 45),
            currency=curr,
            subtotal_amount=fmt_money(subtotal),
            tax_amount=fmt_money(tax),
            total_amount=fmt_money(total),
            status=status,
            lines=[
                ErpInvoiceLine(
                    invoice_line_id=ids.stable_uuid("APEX_ERP:INV_LINE", f"{inv_num}:1"),
                    line_number=1,
                    po_line_number=1,
                    sku_code=sku,
                    uom=uom,
                    invoiced_qty=fmt_qty(qty),
                    unit_price=fmt_money(unit_price),
                    line_amount=fmt_money(subtotal),
                )
            ],
            notes=notes,
            record_version="1.0",
            created_at=ids.timestamp(day, hours=14),
            updated_at=ids.timestamp(day, hours=14),
            related_refs={
                "supplier_code": sup,
                "po_number": po_num,
                "contract_number": ctr,
                "grn_numbers": grn_nums,
                "related_invoice_number": related_inv,
            },
        )
        invoices.append(inv)
        return inv

    def add_payment(
        scn: str, pay_ref: str, inv_num: str, sup: str, day: int, curr: str, amount: Decimal,
    ) -> ErpPaymentRecord:
        pay = ErpPaymentRecord(
            source_record_id=ids.stable_uuid("APEX_ERP:PAYMENT", pay_ref),
            source_system_code="APEX_ERP",
            tenant_id=tenant_id,
            scenario_id=scn,
            payment_reference=pay_ref,
            invoice_number=inv_num,
            supplier_code=sup,
            payment_date=ids.date_str(day),
            payment_method="ACH_WIRE",
            currency=curr,
            paid_amount=fmt_money(amount),
            bank_trace_id=f"TRACE-{pay_ref}",
            status="SETTLED",
            record_version="1.0",
            created_at=ids.timestamp(day, hours=16),
            updated_at=ids.timestamp(day, hours=16),
            related_refs={"supplier_code": sup, "invoice_number": inv_num},
        )
        payments.append(pay)
        return pay

    def add_inspection(
        scn: str, ins_num: str, lot_num: str, sup: str, ctr: str, po_num: str, grn_num: str,
        plant: str, sku: str, uom: str, inspected: Decimal, accepted: Decimal, rejected: Decimal,
        disposition: str, measured: str, required: str, day: int, cert_num: str, notes: str,
        cert_type: str = "CMM Dimensional Report", cert_status: str = "VERIFIED",
    ) -> QmsInspectionRecord:
        ins = QmsInspectionRecord(
            source_record_id=ids.stable_uuid("APEX_QMS:INSPECTION", ins_num),
            source_system_code="APEX_QMS",
            tenant_id=tenant_id,
            scenario_id=scn,
            inspection_number=ins_num,
            lot_number=lot_num,
            supplier_code=sup,
            contract_number=ctr,
            po_number=po_num,
            grn_number=grn_num,
            plant_code=plant,
            sku_code=sku,
            uom=uom,
            inspected_qty=fmt_qty(inspected),
            accepted_qty=fmt_qty(accepted),
            rejected_qty=fmt_qty(rejected),
            disposition=disposition,
            measured_spec=measured,
            required_spec=required,
            inspector_name="Nadia Kowalski",
            inspection_date=ids.date_str(day),
            certificate_number=cert_num,
            notes=notes,
            record_version="1.0",
            created_at=ids.timestamp(day, hours=13),
            updated_at=ids.timestamp(day, hours=13),
            related_refs={
                "supplier_code": sup,
                "contract_number": ctr,
                "po_number": po_num,
                "grn_number": grn_num,
                "certificate_number": cert_num,
            },
        )
        inspections.append(ins)
        quality_certificates.append(
            QmsQualityCertificate(
                source_record_id=ids.stable_uuid("APEX_QMS:CERT", cert_num),
                source_system_code="APEX_QMS",
                tenant_id=tenant_id,
                scenario_id=scn,
                certificate_number=cert_num,
                certificate_type=cert_type,
                inspection_number=ins_num,
                supplier_code=sup,
                po_number=po_num,
                grn_number=grn_num,
                sku_code=sku,
                lab_facility=f"Helios Metrology Lab ({plant})",
                issued_date=ids.date_str(day),
                verification_status=cert_status,
                record_version="1.0",
                created_at=ids.timestamp(day, hours=13, minutes=30),
                updated_at=ids.timestamp(day, hours=13, minutes=30),
                related_refs={"supplier_code": sup, "po_number": po_num, "grn_number": grn_num, "inspection_number": ins_num},
            )
        )
        return ins

    def add_ncr_and_capa(
        scn: str, ncr_num: str, defect_id: str, capa_num: str, ins_num: str,
        sup: str, ctr: str, po_num: str, grn_num: str, plant: str, sku: str,
        severity: str, rejected_qty: Decimal, scrap_amt: Decimal, curr: str,
        defect_cat: str, detail: str, day: int, root_cause: str, action_plan: str,
    ) -> None:
        ncrs.append(
            QmsNcrRecord(
                source_record_id=ids.stable_uuid("APEX_QMS:NCR", ncr_num),
                source_system_code="APEX_QMS",
                tenant_id=tenant_id,
                scenario_id=scn,
                ncr_number=ncr_num,
                inspection_number=ins_num,
                supplier_code=sup,
                contract_number=ctr,
                po_number=po_num,
                grn_number=grn_num,
                plant_code=plant,
                sku_code=sku,
                severity=severity,
                rejected_qty=fmt_qty(rejected_qty),
                estimated_scrap_amount=fmt_money(scrap_amt),
                currency=curr,
                defect_summary=detail,
                status="UNDER_CAPA",
                opened_date=ids.date_str(day),
                capa_number=capa_num,
                record_version="1.0",
                created_at=ids.timestamp(day, hours=15),
                updated_at=ids.timestamp(day + 2, hours=10),
                related_refs={
                    "supplier_code": sup,
                    "contract_number": ctr,
                    "po_number": po_num,
                    "grn_number": grn_num,
                    "inspection_number": ins_num,
                    "capa_number": capa_num,
                },
            )
        )
        defects.append(
            QmsDefectRecord(
                source_record_id=ids.stable_uuid("APEX_QMS:DEFECT", defect_id),
                source_system_code="APEX_QMS",
                tenant_id=tenant_id,
                scenario_id=scn,
                defect_id=defect_id,
                inspection_number=ins_num,
                ncr_number=ncr_num,
                supplier_code=sup,
                po_number=po_num,
                grn_number=grn_num,
                sku_code=sku,
                defect_category=defect_cat,
                severity=severity,
                defective_qty=fmt_qty(rejected_qty),
                measurement_detail=detail,
                record_version="1.0",
                created_at=ids.timestamp(day, hours=15),
                updated_at=ids.timestamp(day, hours=15),
                related_refs={"supplier_code": sup, "po_number": po_num, "grn_number": grn_num, "ncr_number": ncr_num},
            )
        )
        capas.append(
            QmsCapaRecord(
                source_record_id=ids.stable_uuid("APEX_QMS:CAPA", capa_num),
                source_system_code="APEX_QMS",
                tenant_id=tenant_id,
                scenario_id=scn,
                capa_number=capa_num,
                ncr_number=ncr_num,
                supplier_code=sup,
                po_number=po_num,
                root_cause_summary=root_cause,
                corrective_action_plan=action_plan,
                owner_name="Nadia Kowalski",
                due_date=ids.date_str(day + 21),
                status="IN_PROGRESS",
                record_version="1.0",
                created_at=ids.timestamp(day + 1, hours=10),
                updated_at=ids.timestamp(day + 2, hours=10),
                related_refs={"supplier_code": sup, "po_number": po_num, "ncr_number": ncr_num},
            )
        )

    # ── DMS Core Contract & Amendment Documents ────────────────────────────────
    for ctr in contracts:
        doc_id = f"DMS-{ctr.contract_number}"
        dms_doc_blueprints.append(
            DmsDocBlueprint(
                scenario_id=ctr.scenario_id,
                document_id=doc_id,
                document_category="SIGNED_CONTRACT" if ctr.status == "ACTIVE" else "CONTRACT",
                title=f"{ctr.contract_number} — {ctr.title}",
                file_name=f"{ctr.contract_number}_{ctr.current_version}_Executed.pdf",
                file_format="PDF",
                supplier_code=ctr.supplier_code,
                contract_number=ctr.contract_number,
                po_number=None,
                grn_number=None,
                effective_date=ctr.effective_from,
                status=ctr.status,
                owner_name=ctr.owner_name,
                record_version=ctr.current_version,
                days_offset=-40,
                sections=[
                    ("1. Parties & Scope", [
                        f"Buyer: {config.buyer_org_name} ({tenant_id})",
                        f"Supplier: {ctr.supplier_name} ({ctr.supplier_code})",
                        f"Contract Number: {ctr.contract_number} | Status: {ctr.status}",
                        f"Effective Window: {ctr.effective_from} to {ctr.effective_to or 'Evergreen'}",
                    ]),
                    ("2. Commercial Pricing & Tolerance Schedule", [
                        f"SKU {item['sku_code']} ({item['description']}): {ctr.currency} {item['unit_price']} per {item['uom']}"
                        for item in ctr.commercial_schedule
                    ] + [
                        f"Maximum Price Variance Tolerance: {ctr.price_tolerance_pct}%",
                        f"Delivery Grace Period: {ctr.sla_delivery_grace_days} days; Liquidated Damages: {ctr.sla_ld_rate_pct_per_week}%/week.",
                    ]),
                ],
            )
        )
    # Signed Amendment #1 in both PDF and DOCX + Commercial Rate Sheet XLSX
    dms_doc_blueprints.append(
        DmsDocBlueprint(
            scenario_id="SCN-08",
            document_id="DMS-AMD-2026-001",
            document_category="AMENDMENT",
            title="AMD-2026-001 — Executed Price Revision for CTR-2025-1002",
            file_name="CTR-2025-1002_AMD-2026-001_Executed.pdf",
            file_format="PDF",
            supplier_code="SUP-1002",
            contract_number="CTR-2025-1002",
            po_number="PO-2026-1008",
            grn_number=None,
            effective_date="2026-03-01",
            status="EXECUTED",
            owner_name="Hannah Mercer",
            record_version="v2.0",
            days_offset=45,
            sections=[
                ("Executed Bilateral Amendment", [
                    "Amendment Number: AMD-2026-001 | Governing Contract: CTR-2025-1002",
                    "Effective Date: 2026-03-01 | Prior Version: v1.0 -> New Version: v2.0",
                    "Revised SKU-SS-316L Unit Rate: USD 2,810.00/MT (reduced from USD 2,950.00/MT).",
                    "Signed by Hannah Mercer (Helios) and Astrid Solberg (Nordvik Specialty Alloys AG).",
                ])
            ],
        )
    )
    dms_doc_blueprints.append(
        DmsDocBlueprint(
            scenario_id="SCN-08",
            document_id="DMS-AMD-2026-001-DOCX",
            document_category="AMENDMENT",
            title="AMD-2026-001 — Redline & Execution Copy (DOCX)",
            file_name="CTR-2025-1002_AMD-2026-001_ExecutionCopy.docx",
            file_format="DOCX",
            supplier_code="SUP-1002",
            contract_number="CTR-2025-1002",
            po_number="PO-2026-1008",
            grn_number=None,
            effective_date="2026-03-01",
            status="EXECUTED",
            owner_name="Hannah Mercer",
            record_version="v2.0",
            days_offset=45,
            sections=[
                ("Clause 3.1 Commercial Pricing Revision", [
                    "Effective 2026-03-01, Schedule B pricing for SKU-SS-316L (316L Cold-Rolled Stainless Coil) is amended from USD 2,950.00/MT to USD 2,810.00/MT for all purchase orders issued on or after the effective date.",
                    "All other terms of CTR-2025-1002 remain in full force and effect.",
                ])
            ],
        )
    )
    dms_doc_blueprints.append(
        DmsDocBlueprint(
            scenario_id="SCN-07",
            document_id="DMS-AMD-DRAFT-004",
            document_category="AMENDMENT",
            title="AMD-2026-DRAFT-004 — Unsigned Conflicting Draft (DOCX)",
            file_name="CTR-2023-1004_AMD-2026-DRAFT-004_Unsigned.docx",
            file_format="DOCX",
            supplier_code="SUP-1004",
            contract_number="CTR-2023-1004",
            po_number="PO-2026-1007",
            grn_number=None,
            effective_date="2026-01-01",
            status="UNSIGNED_DRAFT",
            owner_name="Lukas Weber",
            record_version="v2.0-DRAFT",
            days_offset=5,
            sections=[
                ("UNEXECUTED SUPPLIER PROPOSAL — NOT BINDING", [
                    "Proposed unit rate for SKU-ACT-520: EUR 650.00/EA (superseding expired EUR 590.00/EA).",
                    "WARNING: Buyer signature missing. Contract CTR-2023-1004 expired 2025-12-31.",
                ])
            ],
        )
    )
    dms_doc_blueprints.append(
        DmsDocBlueprint(
            scenario_id="SCN-01",
            document_id="DMS-SCHED-2026-ALL",
            document_category="COMMERCIAL_SCHEDULE",
            title="Master Approved Commercial Rate Schedule (XLSX)",
            file_name="Helios_2026_Approved_Contract_Price_Schedule.xlsx",
            file_format="XLSX",
            supplier_code="SUP-1001",
            contract_number="CTR-2025-1001",
            po_number=None,
            grn_number=None,
            effective_date="2026-01-01",
            status="ACTIVE",
            owner_name="Hannah Mercer",
            record_version="v2.0",
            days_offset=0,
            table_headers=["Contract", "Version", "Supplier", "SKU", "UOM", "UnitPrice", "Currency", "Status"],
            table_rows=[
                [c.contract_number, c.current_version, c.supplier_code, item["sku_code"], item["uom"], item["unit_price"], c.currency, c.status]
                for c in contracts
                for item in c.commercial_schedule
            ],
        )
    )

    # ── SCN-01: Compliant Delivery & Invoice ───────────────────────────────────
    add_po("SCN-01", "PO-2026-1001", "SUP-1001", "CTR-2025-1001", "v1.0", "PLT-DET-01", 2, 16, "USD", "SKU-HV-4420", "CNC Hydraulic Valve Manifold", "EA", Decimal("500"), Decimal("412.00"), "CLOSED")
    add_grn("SCN-01", "GRN-2026-1001", "PO-2026-1001", "SUP-1001", "PLT-DET-01", 14, "DMS-DN-2026-1001", "SKU-HV-4420", "EA", Decimal("500"))
    add_inspection("SCN-01", "INS-2026-1001", "LOT-2026-1001", "SUP-1001", "CTR-2025-1001", "PO-2026-1001", "GRN-2026-1001", "PLT-DET-01", "SKU-HV-4420", "EA", Decimal("500"), Decimal("500"), Decimal("0"), "PASSED", "0.008mm concentricity", "<= 0.015mm", 15, "CERT-2026-1001", "Full lot passed dimensional and pressure test.")
    add_inv("SCN-01", "INV-2026-1001", "INVOICE", "SUP-1001", "PO-2026-1001", "CTR-2025-1001", ["GRN-2026-1001"], 17, "USD", "SKU-HV-4420", "EA", Decimal("500"), Decimal("412.00"), "PAID", "Compliant invoice matching PO, GRN, QMS acceptance, and MSA rate.")
    add_payment("SCN-01", "PAY-2026-1001", "INV-2026-1001", "SUP-1001", 32, "USD", Decimal("206000.00"))
    dms_doc_blueprints.append(DmsDocBlueprint("SCN-01", "DMS-DN-2026-1001", "DELIVERY_NOTE", "Delivery Note — PO-2026-1001 (500 EA)", "DN-2026-1001_Kestrel.pdf", "PDF", "SUP-1001", "CTR-2025-1001", "PO-2026-1001", "GRN-2026-1001", ids.date_str(14), "VERIFIED", "Owen Brooks", "1.0", 14, sections=[("Delivery Confirmation", ["PO: PO-2026-1001 | GRN: GRN-2026-1001", "Delivered: 500 EA SKU-HV-4420 in intact sealed crates."])]))
    dms_doc_blueprints.append(DmsDocBlueprint("SCN-01", "DMS-QC-2026-1001", "QUALITY_CERTIFICATE", "Quality Certificate — CERT-2026-1001", "CERT-2026-1001_Kestrel.pdf", "PDF", "SUP-1001", "CTR-2025-1001", "PO-2026-1001", "GRN-2026-1001", ids.date_str(15), "VERIFIED", "Nadia Kowalski", "1.0", 15, sections=[("Metrology Verification", ["Certificate: CERT-2026-1001 | Inspection: INS-2026-1001", "500/500 EA accepted within tolerance."])]))
    mail_blueprints.append(MailBlueprint("SCN-01", "THR-2026-001", "Delivery & Invoice Confirmation — PO-2026-1001 / INV-2026-1001", "ACKNOWLEDGEMENT", "SUP-1001", "CTR-2025-1001", "PO-2026-1001", "GRN-2026-1001", "INV-2026-1001", True, [
        {"direction": "INBOUND", "day": 17, "sender": ("Henrik Lindholm", "h.lindholm@kestrel-foundry.example"), "recipient": ("Marcus Chen", "m.chen@helios-mfg.example"), "body": "Hi Marcus,\n\nAttached is Invoice INV-2026-1001 for 500 EA of SKU-HV-4420 delivered under PO-2026-1001 (GRN-2026-1001) at the contracted rate of $412.00/EA ($206,000.00).\n\nRegards,\nHenrik Lindholm", "attach_pdf": ("INV-2026-1001_Kestrel.pdf", "Invoice INV-2026-1001", ["PO-2026-1001 | GRN-2026-1001 | 500 EA @ USD 412.00 = USD 206,000.00"])},
        {"direction": "OUTBOUND", "day": 19, "sender": ("Marcus Chen", "m.chen@helios-mfg.example"), "recipient": ("Henrik Lindholm", "h.lindholm@kestrel-foundry.example"), "body": "Hi Henrik,\n\nConfirmed—GRN-2026-1001 and QMS inspection INS-2026-1001 (500/500 accepted) match INV-2026-1001. Scheduled for ACH settlement.\n\nBest,\nMarcus Chen"},
    ]))
    scenarios.append(ScenarioDefinition("SCN-01", "Compliant End-to-End Delivery & Settlement", "COMPLIANT", "Invoice, PO, GRN, QMS acceptance (500/500 EA), and MSA rate ($412.00/EA) match cleanly; settled via PAY-2026-1001.", "SUP-1001", "CTR-2025-1001", "PO-2026-1001", ["GRN-2026-1001"], ["INS-2026-1001"], [], [], ["INV-2026-1001"], [], ["PAY-2026-1001"], ["DMS-CTR-2025-1001", "DMS-DN-2026-1001", "DMS-QC-2026-1001", "DMS-SCHED-2026-ALL"], ["THR-2026-001"], "Baseline positive control scenario."))

    # ── SCN-02: Invoice Qty Exceeding QMS-Accepted Qty (Multi-GRN + Credit Note)
    add_po("SCN-02", "PO-2026-1002", "SUP-1001", "CTR-2025-1001", "v1.0", "PLT-DET-01", 5, 25, "USD", "SKU-HV-4420", "CNC Hydraulic Valve Manifold", "EA", Decimal("1000"), Decimal("412.00"))
    add_grn("SCN-02", "GRN-2026-1002A", "PO-2026-1002", "SUP-1001", "PLT-DET-01", 18, "DMS-DN-2026-1002A", "SKU-HV-4420", "EA", Decimal("600"))
    add_grn("SCN-02", "GRN-2026-1002B", "PO-2026-1002", "SUP-1001", "PLT-DET-01", 23, "DMS-DN-2026-1002B", "SKU-HV-4420", "EA", Decimal("300"))
    add_inspection("SCN-02", "INS-2026-1002", "LOT-2026-1002A", "SUP-1001", "CTR-2025-1001", "PO-2026-1002", "GRN-2026-1002A", "PLT-DET-01", "SKU-HV-4420", "EA", Decimal("600"), Decimal("560"), Decimal("40"), "PARTIAL_REJECT", "0.042mm bore taper on 40 units", "<= 0.015mm", 19, "CERT-2026-1002", "560 accepted, 40 rejected; GRN-2026-1002B (300 EA) not yet inspected.", cert_status="REJECTED")
    add_ncr_and_capa("SCN-02", "NCR-2026-001", "DEF-2026-001", "CAPA-2026-001", "INS-2026-1002", "SUP-1001", "CTR-2025-1001", "PO-2026-1002", "GRN-2026-1002A", "PLT-DET-01", "SKU-HV-4420", "HIGH", Decimal("40"), Decimal("16480.00"), "USD", "Dimensional Drift", "40 manifolds exceeded bore taper tolerance on GRN-2026-1002A.", 19, "Worn CNC boring bar insert on shift 2.", "Replace toolholder, implement 100% SPC bore gauge check before dispatch.")
    add_inv("SCN-02", "INV-2026-1002", "INVOICE", "SUP-1001", "PO-2026-1002", "CTR-2025-1001", ["GRN-2026-1002A", "GRN-2026-1002B"], 24, "USD", "SKU-HV-4420", "EA", Decimal("900"), Decimal("412.00"), "HOLD", "Billed 900 EA ($370,800.00) while only 560 EA are QMS-accepted ($230,720.00); 40 rejected, 300 quality-pending.")
    add_inv("SCN-02", "CRN-2026-001", "CREDIT_NOTE", "SUP-1001", "PO-2026-1002", "CTR-2025-1001", ["GRN-2026-1002A"], 27, "USD", "SKU-HV-4420", "EA", Decimal("40"), Decimal("412.00"), "POSTED", "Credit note for 40 rejected manifolds under NCR-2026-001.", related_inv="INV-2026-1002", sign=-1)
    dms_doc_blueprints.append(DmsDocBlueprint("SCN-02", "DMS-DN-2026-1002A", "DELIVERY_NOTE", "Delivery Note — PO-2026-1002 Lot A (600 EA)", "DN-2026-1002A_Kestrel.pdf", "PDF", "SUP-1001", "CTR-2025-1001", "PO-2026-1002", "GRN-2026-1002A", ids.date_str(18), "VERIFIED", "Owen Brooks", "1.0", 18, sections=[("Partial Delivery Lot A", ["PO-2026-1002 | GRN-2026-1002A | 600 EA delivered."])]))
    mail_blueprints.append(MailBlueprint("SCN-02", "THR-2026-002", "Hold Notice — INV-2026-1002 Exceeds QMS-Accepted Quantity", "DISPUTE", "SUP-1001", "CTR-2025-1001", "PO-2026-1002", "GRN-2026-1002A", "INV-2026-1002", True, [
        {"direction": "OUTBOUND", "day": 25, "sender": ("Marcus Chen", "m.chen@helios-mfg.example"), "recipient": ("Henrik Lindholm", "h.lindholm@kestrel-foundry.example"), "body": "Hi Henrik,\n\nINV-2026-1002 bills 900 EA ($370,800.00), but only 560 EA on GRN-2026-1002A are QMS-accepted (40 rejected under NCR-2026-001; 300 EA on GRN-2026-1002B remain pending quality inspection). Payment is held pending credit note and Lot B clearance.\n\nRegards,\nMarcus Chen"},
        {"direction": "INBOUND", "day": 27, "sender": ("Henrik Lindholm", "h.lindholm@kestrel-foundry.example"), "recipient": ("Marcus Chen", "m.chen@helios-mfg.example"), "body": "Hi Marcus,\n\nWe have issued Credit Note CRN-2026-001 (-$16,480.00) for the 40 rejected units and will await QMS clearance on GRN-2026-1002B.\n\nRegards,\nHenrik", "attach_pdf": ("CRN-2026-001_Kestrel.pdf", "Credit Note CRN-2026-001", ["Ref: INV-2026-1002 / NCR-2026-001 | 40 EA @ -$412.00 = -$16,480.00"])},
    ]))
    scenarios.append(ScenarioDefinition("SCN-02", "Invoice Quantity Exceeding QMS-Accepted Quantity (Multi-GRN)", "NON_COMPLIANT", "Billed 900 EA vs 560 QMS-accepted, 40 rejected (CRN-2026-001 issued), 300 quality-pending on GRN-2026-1002B, 100 undelivered.", "SUP-1001", "CTR-2025-1001", "PO-2026-1002", ["GRN-2026-1002A", "GRN-2026-1002B"], ["INS-2026-1002"], ["NCR-2026-001"], ["CAPA-2026-001"], ["INV-2026-1002"], ["CRN-2026-001"], [], ["DMS-CTR-2025-1001", "DMS-DN-2026-1002A"], ["THR-2026-002"], "Tests quality-aware financial separation: accepted vs rejected vs pending vs undelivered."))

    # ── SCN-03: Invoice Price Differing from Contract Price ────────────────────
    add_po("SCN-03", "PO-2026-1003", "SUP-1002", "CTR-2025-1002", "v1.0", "PLT-MUC-03", 8, 22, "USD", "SKU-AL-7075", "7075-T6 Aerospace Aluminum Billet", "MT", Decimal("50"), Decimal("3840.00"))
    add_grn("SCN-03", "GRN-2026-1003", "PO-2026-1003", "SUP-1002", "PLT-MUC-03", 21, "DMS-DN-2026-1003", "SKU-AL-7075", "MT", Decimal("50"))
    add_inspection("SCN-03", "INS-2026-1003", "LOT-2026-1003", "SUP-1002", "CTR-2025-1002", "PO-2026-1003", "GRN-2026-1003", "PLT-MUC-03", "SKU-AL-7075", "MT", Decimal("50"), Decimal("50"), Decimal("0"), "PASSED", "AMS 4045 compliant", "AMS 4045", 22, "CERT-2026-1003", "Spectrometry and tensile tests passed.", cert_type="Mill Test Certificate (MTC)")
    add_inv("SCN-03", "INV-2026-1003", "INVOICE", "SUP-1002", "PO-2026-1003", "CTR-2025-1002", ["GRN-2026-1003"], 24, "USD", "SKU-AL-7075", "MT", Decimal("50"), Decimal("4032.00"), "HOLD", "Billed at $4,032.00/MT (+5.0% unauthorized energy surcharge) vs contracted $3,840.00/MT (+$9,600.00 overbill).")
    mail_blueprints.append(MailBlueprint("SCN-03", "THR-2026-003", "Price Variance Dispute — INV-2026-1003 (+5.0% Energy Surcharge)", "DISPUTE", "SUP-1002", "CTR-2025-1002", "PO-2026-1003", "GRN-2026-1003", "INV-2026-1003", True, [
        {"direction": "INBOUND", "day": 24, "sender": ("Astrid Solberg", "a.solberg@nordvik-alloys.example"), "recipient": ("Devon Patel", "d.patel@helios-mfg.example"), "body": "Dear Devon,\n\nAttached is INV-2026-1003 for 50 MT of SKU-AL-7075 under PO-2026-1003. Due to Q1 smelting energy costs, we applied a 5% surcharge ($4,032.00/MT, total $201,600.00).\n\nBest,\nAstrid Solberg", "attach_pdf": ("INV-2026-1003_Nordvik.pdf", "Invoice INV-2026-1003", ["PO-2026-1003 | 50 MT @ USD 4,032.00/MT = USD 201,600.00 (Contract Rate: USD 3,840.00/MT)"])},
        {"direction": "OUTBOUND", "day": 25, "sender": ("Devon Patel", "d.patel@helios-mfg.example"), "recipient": ("Astrid Solberg", "a.solberg@nordvik-alloys.example"), "body": "Hi Astrid,\n\nCTR-2025-1002 fixes SKU-AL-7075 at $3,840.00/MT with a 1.5% max tolerance unless bilaterally amended. Please credit the $9,600.00 overbill.\n\nRegards,\nDevon Patel"},
    ]))
    scenarios.append(ScenarioDefinition("SCN-03", "Invoice Unit Price Exceeding Contract Rate", "NON_COMPLIANT", "Billed $4,032.00/MT vs contracted $3,840.00/MT (+5.0%, exceeding 1.5% tolerance; +$9,600.00 price overcharge).", "SUP-1002", "CTR-2025-1002", "PO-2026-1003", ["GRN-2026-1003"], ["INS-2026-1003"], [], [], ["INV-2026-1003"], [], [], ["DMS-CTR-2025-1002"], ["THR-2026-003"], "Unilateral surcharge without executed amendment."))

    # ── SCN-04: Duplicate Supplier Invoice ─────────────────────────────────────
    add_po("SCN-04", "PO-2026-1004", "SUP-1005", "CTR-2025-1005", "v1.0", "PLT-DET-01", 10, 20, "USD", "SKU-FST-880", "Titanium Torque Bolt Kit — Grade 5", "EA", Decimal("2000"), Decimal("48.00"), "CLOSED")
    add_grn("SCN-04", "GRN-2026-1004", "PO-2026-1004", "SUP-1005", "PLT-DET-01", 19, "DMS-DN-2026-1004", "SKU-FST-880", "EA", Decimal("2000"))
    add_inspection("SCN-04", "INS-2026-1004", "LOT-2026-1004", "SUP-1005", "CTR-2025-1005", "PO-2026-1004", "GRN-2026-1004", "PLT-DET-01", "SKU-FST-880", "EA", Decimal("2000"), Decimal("2000"), Decimal("0"), "PASSED", "Grade 5 Ti-6Al-4V verified", "ASTM F468", 20, "CERT-2026-1004", "Torque and tensile certification verified.")
    add_inv("SCN-04", "INV-2026-1004A", "INVOICE", "SUP-1005", "PO-2026-1004", "CTR-2025-1005", ["GRN-2026-1004"], 21, "USD", "SKU-FST-880", "EA", Decimal("2000"), Decimal("48.00"), "PAID", "Original valid invoice settled via PAY-2026-1004.")
    add_payment("SCN-04", "PAY-2026-1004", "INV-2026-1004A", "SUP-1005", 34, "USD", Decimal("96000.00"))
    add_inv("SCN-04", "INV-2026-1004B", "INVOICE", "SUP-1005", "PO-2026-1004", "CTR-2025-1005", ["GRN-2026-1004"], 36, "USD", "SKU-FST-880", "EA", Decimal("2000"), Decimal("48.00"), "HOLD", "Duplicate billing submission referencing same PO-2026-1004 / GRN-2026-1004 and identical $96,000.00 amount.", related_inv="INV-2026-1004A")
    mail_blueprints.append(MailBlueprint("SCN-04", "THR-2026-004", "Duplicate Invoice Alert — INV-2026-1004B vs Paid INV-2026-1004A", "DISPUTE", "SUP-1005", "CTR-2025-1005", "PO-2026-1004", "GRN-2026-1004", "INV-2026-1004B", True, [
        {"direction": "OUTBOUND", "day": 37, "sender": ("Marcus Chen", "m.chen@helios-mfg.example"), "recipient": ("Priya Nair", "p.nair@meridian-fasteners.example"), "body": "Hi Priya,\n\nINV-2026-1004B ($96,000.00) duplicates INV-2026-1004A for PO-2026-1004 / GRN-2026-1004, which was already paid on PAY-2026-1004. Please void INV-2026-1004B.\n\nThanks,\nMarcus Chen"},
        {"direction": "INBOUND", "day": 38, "sender": ("Priya Nair", "p.nair@meridian-fasteners.example"), "recipient": ("Marcus Chen", "m.chen@helios-mfg.example"), "body": "Hi Marcus,\n\nApologies—our billing batch re-exported PO-2026-1004 after an ERP patch. Confirming INV-2026-1004B should be cancelled.\n\nBest,\nPriya Nair"},
    ]))
    scenarios.append(ScenarioDefinition("SCN-04", "Duplicate Invoice Submission", "NON_COMPLIANT", "INV-2026-1004B ($96,000.00) duplicates already-paid INV-2026-1004A against the same PO-2026-1004 and GRN-2026-1004.", "SUP-1005", "CTR-2025-1005", "PO-2026-1004", ["GRN-2026-1004"], ["INS-2026-1004"], [], [], ["INV-2026-1004A", "INV-2026-1004B"], [], ["PAY-2026-1004"], ["DMS-CTR-2025-1005"], ["THR-2026-004"], "Duplicate billing exposure of $96,000.00."))

    # ── SCN-05: Missing Goods Receipt Evidence ─────────────────────────────────
    add_po("SCN-05", "PO-2026-1005", "SUP-1003", "CTR-2025-1003", "v1.0", "PLT-AUS-02", 12, 26, "USD", "SKU-CT-900", "Plasma Thermal Barrier Coating Kit", "EA", Decimal("800"), Decimal("74.50"))
    # Intentionally NO GRN and NO QMS Inspection
    add_inv("SCN-05", "INV-2026-1005", "INVOICE", "SUP-1003", "PO-2026-1005", "CTR-2025-1003", [], 28, "USD", "SKU-CT-900", "EA", Decimal("800"), Decimal("74.50"), "HOLD", "Invoice submitted with zero Goods Receipt or QMS inspection evidence.")
    mail_blueprints.append(MailBlueprint("SCN-05", "THR-2026-005", "Missing Receiving Evidence — PO-2026-1005 / INV-2026-1005", "CLARIFICATION", "SUP-1003", "CTR-2025-1003", "PO-2026-1005", None, "INV-2026-1005", True, [
        {"direction": "OUTBOUND", "day": 29, "sender": ("Marcus Chen", "m.chen@helios-mfg.example"), "recipient": ("Carlos Ramirez", "c.ramirez@valen-coatings.example"), "body": "Hi Carlos,\n\nWe received INV-2026-1005 ($59,600.00) for PO-2026-1005, but Austin Plant has no GRN or signed delivery note on file. Please provide proof of delivery.\n\nRegards,\nMarcus Chen"},
        {"direction": "INBOUND", "day": 30, "sender": ("Carlos Ramirez", "c.ramirez@valen-coatings.example"), "recipient": ("Marcus Chen", "m.chen@helios-mfg.example"), "body": "Hi Marcus,\n\nOur carrier notes a dock drop-off on Feb 10, but we do not yet have a countersigned BOL. Checking with dispatch.\n\nCarlos"},
    ]))
    scenarios.append(ScenarioDefinition("SCN-05", "Missing Goods Receipt & Quality Evidence", "EVIDENCE_INSUFFICIENT", "INV-2026-1005 ($59,600.00) lacks any GRN in ApexERP or inspection in ApexQMS; must remain evidence-insufficient / payment-held.", "SUP-1003", "CTR-2025-1003", "PO-2026-1005", [], [], [], [], ["INV-2026-1005"], [], [], ["DMS-CTR-2025-1003"], ["THR-2026-005"], "Tests EVIDENCE_INSUFFICIENT guard (missing receipt != confirmed breach without investigation)."))

    # ── SCN-06: Rejected Quality Quantities + NCR + CAPA + Debit Note ──────────
    add_po("SCN-06", "PO-2026-1006", "SUP-1003", "CTR-2025-1003", "v1.0", "PLT-AUS-02", 15, 29, "USD", "SKU-CT-900", "Plasma Thermal Barrier Coating Kit", "EA", Decimal("1200"), Decimal("74.50"))
    add_grn("SCN-06", "GRN-2026-1006", "PO-2026-1006", "SUP-1003", "PLT-AUS-02", 28, "DMS-DN-2026-1006", "SKU-CT-900", "EA", Decimal("1200"))
    add_inspection("SCN-06", "INS-2026-1006", "LOT-2026-1006", "SUP-1003", "CTR-2025-1003", "PO-2026-1006", "GRN-2026-1006", "PLT-AUS-02", "SKU-CT-900", "EA", Decimal("1200"), Decimal("850"), Decimal("350"), "PARTIAL_REJECT", "61 micron coating (delamination)", "85-95 micron adhesion", 29, "CERT-2026-1006", "350 kits rejected for thermal barrier delamination.", cert_type="Ultrasonic NDT Scan", cert_status="REJECTED")
    add_ncr_and_capa("SCN-06", "NCR-2026-002", "DEF-2026-002", "CAPA-2026-002", "INS-2026-1006", "SUP-1003", "CTR-2025-1003", "PO-2026-1006", "GRN-2026-1006", "PLT-AUS-02", "SKU-CT-900", "CRITICAL", Decimal("350"), Decimal("26075.00"), "USD", "Coating Delamination", "350 units failed ultrasonic adhesion scan (<65 micron thickness).", 29, "Plasma spray nozzle drift during continuous run.", "Recalibrate spray gun every 200 units and attach coupon test sheet to each lot.")
    add_inv("SCN-06", "INV-2026-1006", "INVOICE", "SUP-1003", "PO-2026-1006", "CTR-2025-1003", ["GRN-2026-1006"], 31, "USD", "SKU-CT-900", "EA", Decimal("1200"), Decimal("74.50"), "HOLD", "Billed full 1,200 EA ($89,400.00) despite 350 EA quality rejection ($26,075.00).")
    add_inv("SCN-06", "DBN-2026-001", "DEBIT_NOTE", "SUP-1003", "PO-2026-1006", "CTR-2025-1003", ["GRN-2026-1006"], 33, "USD", "SKU-CT-900", "EA", Decimal("350"), Decimal("74.50"), "POSTED", "Buyer debit note for 350 rejected coating kits under NCR-2026-002.", related_inv="INV-2026-1006", sign=-1)
    mail_blueprints.append(MailBlueprint("SCN-06", "THR-2026-006", "CRITICAL NCR-2026-002 & Debit Note DBN-2026-001 — PO-2026-1006", "QUALITY_ESCALATION", "SUP-1003", "CTR-2025-1003", "PO-2026-1006", "GRN-2026-1006", "INV-2026-1006", True, [
        {"direction": "OUTBOUND", "day": 30, "sender": ("Nadia Kowalski", "n.kowalski@helios-mfg.example"), "recipient": ("Carlos Ramirez", "c.ramirez@valen-coatings.example"), "body": "Carlos,\n\n350 units of SKU-CT-900 on GRN-2026-1006 failed ultrasonic adhesion testing. NCR-2026-002 and CAPA-2026-002 have been opened; AP issued Debit Note DBN-2026-001 (-$26,075.00).\n\nNadia Kowalski", "attach_pdf": ("NCR-2026-002_Valen.pdf", "Non-Conformance Report NCR-2026-002", ["PO-2026-1006 | GRN-2026-1006 | 350 EA rejected | Scrap exposure: USD 26,075.00"])},
        {"direction": "INBOUND", "day": 32, "sender": ("Carlos Ramirez", "c.ramirez@valen-coatings.example"), "recipient": ("Nadia Kowalski", "n.kowalski@helios-mfg.example"), "body": "Nadia,\n\nWe accept NCR-2026-002 and DBN-2026-001. Replacement lot of 350 kits is scheduled after nozzle recalibration.\n\nCarlos Ramirez"},
    ]))
    scenarios.append(ScenarioDefinition("SCN-06", "High-Severity Quality Rejection, NCR, CAPA & Debit Note", "NON_COMPLIANT", "350/1,200 EA rejected on INS-2026-1006 (NCR-2026-002, CAPA-2026-002); DBN-2026-001 issued for -$26,075.00.", "SUP-1003", "CTR-2025-1003", "PO-2026-1006", ["GRN-2026-1006"], ["INS-2026-1006"], ["NCR-2026-002"], ["CAPA-2026-002"], ["INV-2026-1006"], ["DBN-2026-001"], [], ["DMS-CTR-2025-1003"], ["THR-2026-006"], "Exercises QMS rejection, NCR, CAPA, and buyer debit note workflow."))

    # ── SCN-07: Expired / Conflicting Contract Documents ───────────────────────
    add_po("SCN-07", "PO-2026-1007", "SUP-1004", "CTR-2023-1004", "v1.0", "PLT-MUC-03", 31, 44, "EUR", "SKU-ACT-520", "High-Torque Servo Actuator Module", "EA", Decimal("200"), Decimal("620.00"))
    add_grn("SCN-07", "GRN-2026-1007", "PO-2026-1007", "SUP-1004", "PLT-MUC-03", 43, "DMS-DN-2026-1007", "SKU-ACT-520", "EA", Decimal("200"))
    add_inspection("SCN-07", "INS-2026-1007", "LOT-2026-1007", "SUP-1004", "CTR-2023-1004", "PO-2026-1007", "GRN-2026-1007", "PLT-MUC-03", "SKU-ACT-520", "EA", Decimal("200"), Decimal("200"), Decimal("0"), "PASSED", "Torque 45Nm verified", ">= 42Nm", 44, "CERT-2026-1007", "Actuator endurance bench test passed.")
    add_inv("SCN-07", "INV-2026-1007", "INVOICE", "SUP-1004", "PO-2026-1007", "CTR-2023-1004", ["GRN-2026-1007"], 45, "EUR", "SKU-ACT-520", "EA", Decimal("200"), Decimal("650.00"), "HOLD", "Billed EUR 650.00/EA citing unsigned draft AMD-2026-DRAFT-004 on expired contract CTR-2023-1004 (expired 2025-12-31).")
    mail_blueprints.append(MailBlueprint("SCN-07", "THR-2026-007", "Contract Conflict — Expired CTR-2023-1004 & Unsigned Draft Rate on INV-2026-1007", "DISPUTE", "SUP-1004", "CTR-2023-1004", "PO-2026-1007", "GRN-2026-1007", "INV-2026-1007", True, [
        {"direction": "INBOUND", "day": 45, "sender": ("Lukas Weber", "l.weber@solarix-motion.example"), "recipient": ("Hannah Mercer", "h.mercer@helios-mfg.example"), "body": "Hi Hannah,\n\nINV-2026-1007 reflects our 2026 actuator price of EUR 650.00/EA per the draft amendment we circulated in January.\n\nBest,\nLukas Weber"},
        {"direction": "OUTBOUND", "day": 46, "sender": ("Hannah Mercer", "h.mercer@helios-mfg.example"), "recipient": ("Lukas Weber", "l.weber@solarix-motion.example"), "body": "Hi Lukas,\n\nCTR-2023-1004 expired 2025-12-31 and AMD-2026-DRAFT-004 was never executed by Helios. Our renewed agreement CTR-2026-1004R sets the rate at EUR 620.00/EA. Please re-issue INV-2026-1007 at EUR 620.00/EA.\n\nHannah Mercer"},
    ]))
    scenarios.append(ScenarioDefinition("SCN-07", "Expired Contract & Unsigned Conflicting Amendment", "NON_COMPLIANT", "PO-2026-1007 references expired CTR-2023-1004 (expired 2025-12-31) and INV-2026-1007 bills EUR 650.00/EA from unsigned draft AMD-2026-DRAFT-004.", "SUP-1004", "CTR-2023-1004", "PO-2026-1007", ["GRN-2026-1007"], ["INS-2026-1007"], [], [], ["INV-2026-1007"], [], [], ["DMS-CTR-2023-1004", "DMS-AMD-DRAFT-004"], ["THR-2026-007"], "Tests expired-contract detection and unsigned-draft rejection."))

    # ── SCN-08: Executed Contract Amendment Affecting Order ────────────────────
    add_po("SCN-08", "PO-2026-1008", "SUP-1002", "CTR-2025-1002", "v2.0", "PLT-MUC-03", 54, 66, "USD", "SKU-SS-316L", "316L Cold-Rolled Stainless Coil", "MT", Decimal("40"), Decimal("2810.00"), "CLOSED")
    add_grn("SCN-08", "GRN-2026-1008", "PO-2026-1008", "SUP-1002", "PLT-MUC-03", 64, "DMS-DN-2026-1008", "SKU-SS-316L", "MT", Decimal("40"))
    add_inspection("SCN-08", "INS-2026-1008", "LOT-2026-1008", "SUP-1002", "CTR-2025-1002", "PO-2026-1008", "GRN-2026-1008", "PLT-MUC-03", "SKU-SS-316L", "MT", Decimal("40"), Decimal("40"), Decimal("0"), "PASSED", "2.00mm gauge +/-0.02mm", "2.00mm +/-0.05mm", 65, "CERT-2026-1008", "Coil thickness and alloy spec verified.", cert_type="Mill Test Certificate (MTC)")
    add_inv("SCN-08", "INV-2026-1008", "INVOICE", "SUP-1002", "PO-2026-1008", "CTR-2025-1002", ["GRN-2026-1008"], 66, "USD", "SKU-SS-316L", "MT", Decimal("40"), Decimal("2810.00"), "PAID", "Compliant post-amendment invoice applying AMD-2026-001 v2.0 rate ($2,810.00/MT).")
    add_payment("SCN-08", "PAY-2026-1008", "INV-2026-1008", "SUP-1002", 80, "USD", Decimal("112400.00"))
    mail_blueprints.append(MailBlueprint("SCN-08", "THR-2026-008", "Executed Amendment AMD-2026-001 Applied to PO-2026-1008", "ACKNOWLEDGEMENT", "SUP-1002", "CTR-2025-1002", "PO-2026-1008", "GRN-2026-1008", "INV-2026-1008", True, [
        {"direction": "INBOUND", "day": 66, "sender": ("Astrid Solberg", "a.solberg@nordvik-alloys.example"), "recipient": ("Devon Patel", "d.patel@helios-mfg.example"), "body": "Hi Devon,\n\nConfirming INV-2026-1008 applies the new AMD-2026-001 volume tier rate of $2,810.00/MT ($112,400.00 total) effective March 1.\n\nBest,\nAstrid"},
    ]))
    scenarios.append(ScenarioDefinition("SCN-08", "Executed Contract Amendment Affecting Order Pricing", "COMPLIANT", "PO-2026-1008 (issued 2026-03-10) properly uses CTR-2025-1002 v2.0 ($2,810.00/MT via executed AMD-2026-001) instead of superseded v1.0 ($2,950.00/MT).", "SUP-1002", "CTR-2025-1002", "PO-2026-1008", ["GRN-2026-1008"], ["INS-2026-1008"], [], [], ["INV-2026-1008"], [], ["PAY-2026-1008"], ["DMS-CTR-2025-1002", "DMS-AMD-2026-001", "DMS-AMD-2026-001-DOCX"], ["THR-2026-008"], "Tests point-in-time contract version resolution post-amendment."))

    # ── SCN-09: Supplier Delivery Delay Beyond Contractual SLA ─────────────────
    add_po("SCN-09", "PO-2026-1009", "SUP-1005", "CTR-2025-1005", "v1.0", "PLT-DET-01", 25, 45, "USD", "SKU-SHF-310", "Forged Drive Shaft Blank", "EA", Decimal("300"), Decimal("260.00"))
    # Promised day 45, delivered day 66 -> 21 days late (exceeds 5-day grace period -> 3 weeks LD @ 1%/wk = $2,340)
    add_grn("SCN-09", "GRN-2026-1009", "PO-2026-1009", "SUP-1005", "PLT-DET-01", 66, "DMS-DN-2026-1009", "SKU-SHF-310", "EA", Decimal("300"))
    add_inspection("SCN-09", "INS-2026-1009", "LOT-2026-1009", "SUP-1005", "CTR-2025-1005", "PO-2026-1009", "GRN-2026-1009", "PLT-DET-01", "SKU-SHF-310", "EA", Decimal("300"), Decimal("300"), Decimal("0"), "PASSED", "Hardness 32 HRC", "30-35 HRC", 67, "CERT-2026-1009", "Quality acceptable; received 21 days past promised date.")
    add_inv("SCN-09", "INV-2026-1009", "INVOICE", "SUP-1005", "PO-2026-1009", "CTR-2025-1005", ["GRN-2026-1009"], 68, "USD", "SKU-SHF-310", "EA", Decimal("300"), Decimal("260.00"), "HOLD", "Delivered 21 days late (exceeding 5-day SLA grace); invoiced full $78,000.00 without liquidated damages credit.")
    mail_blueprints.append(MailBlueprint("SCN-09", "THR-2026-009", "Delivery Delay & SLA Liquidated Damages — PO-2026-1009", "DELAY_NOTICE", "SUP-1005", "CTR-2025-1005", "PO-2026-1009", "GRN-2026-1009", "INV-2026-1009", True, [
        {"direction": "INBOUND", "day": 44, "sender": ("Priya Nair", "p.nair@meridian-fasteners.example"), "recipient": ("Devon Patel", "d.patel@helios-mfg.example"), "body": "Hi Devon,\n\nDue to forge press maintenance, PO-2026-1009 will ship 3 weeks behind schedule.\n\nPriya Nair"},
        {"direction": "OUTBOUND", "day": 69, "sender": ("Devon Patel", "d.patel@helios-mfg.example"), "recipient": ("Priya Nair", "p.nair@meridian-fasteners.example"), "body": "Hi Priya,\n\nGRN-2026-1009 arrived 21 days late, exceeding the 5-day grace window in CTR-2025-1005. Please apply the contractual 1%/week liquidated damages deduction before we release INV-2026-1009.\n\nDevon Patel"},
    ]))
    scenarios.append(ScenarioDefinition("SCN-09", "Supplier Delivery Delay Beyond SLA Grace Window", "NON_COMPLIANT", "GRN-2026-1009 received 21 days after promised_delivery_date (grace: 5 days), triggering SLA liquidated damages under CTR-2025-1005.", "SUP-1005", "CTR-2025-1005", "PO-2026-1009", ["GRN-2026-1009"], ["INS-2026-1009"], [], [], ["INV-2026-1009"], [], [], ["DMS-CTR-2025-1005"], ["THR-2026-009"], "Tests SLA delivery timeliness and LD recovery eligibility."))

    # ── SCN-10: Missing Supplier Clarification Response ────────────────────────
    add_po("SCN-10", "PO-2026-1010", "SUP-1004", "CTR-2026-1004R", "v1.0", "PLT-MUC-03", 50, 62, "EUR", "SKU-ACT-520", "High-Torque Servo Actuator Module", "EA", Decimal("150"), Decimal("620.00"))
    add_grn("SCN-10", "GRN-2026-1010", "PO-2026-1010", "SUP-1004", "PLT-MUC-03", 61, "DMS-DN-2026-1010", "SKU-ACT-520", "EA", Decimal("140"))
    add_inspection("SCN-10", "INS-2026-1010", "LOT-2026-1010", "SUP-1004", "CTR-2026-1004R", "PO-2026-1010", "GRN-2026-1010", "PLT-MUC-03", "SKU-ACT-520", "EA", Decimal("140"), Decimal("140"), Decimal("0"), "PASSED", "Torque 44Nm verified", ">= 42Nm", 62, "CERT-2026-1010", "140 EA received and accepted; 10 EA short vs PO.")
    add_inv("SCN-10", "INV-2026-1010", "INVOICE", "SUP-1004", "PO-2026-1010", "CTR-2026-1004R", ["GRN-2026-1010"], 63, "EUR", "SKU-ACT-520", "EA", Decimal("150"), Decimal("620.00"), "HOLD", "Billed 150 EA (EUR 93,000.00) vs 140 EA received/accepted; supplier has not replied to two clarification notices.")
    mail_blueprints.append(MailBlueprint("SCN-10", "THR-2026-010", "ACTION REQUIRED: Short-Shipment Clarification — PO-2026-1010 / INV-2026-1010", "NO_RESPONSE", "SUP-1004", "CTR-2026-1004R", "PO-2026-1010", "GRN-2026-1010", "INV-2026-1010", False, [
        {"direction": "OUTBOUND", "day": 64, "sender": ("Marcus Chen", "m.chen@helios-mfg.example"), "recipient": ("Lukas Weber", "l.weber@solarix-motion.example"), "body": "Hi Lukas,\n\nGRN-2026-1010 recorded 140 EA while INV-2026-1010 bills 150 EA (EUR 6,200.00 variance). Please confirm shipment status of the remaining 10 actuators or issue a credit note.\n\nMarcus Chen"},
        {"direction": "OUTBOUND", "day": 71, "sender": ("Marcus Chen", "m.chen@helios-mfg.example"), "recipient": ("Lukas Weber", "l.weber@solarix-motion.example"), "body": "Hi Lukas,\n\nSecond follow-up regarding the 10-unit variance on PO-2026-1010 / INV-2026-1010. Invoice remains on AP hold until we receive your response.\n\nMarcus Chen"},
    ]))
    scenarios.append(ScenarioDefinition("SCN-10", "Missing Supplier Clarification Response", "EVIDENCE_INSUFFICIENT", "10 EA short delivery (140 received vs 150 billed); two outbound clarification emails with zero supplier response.", "SUP-1004", "CTR-2026-1004R", "PO-2026-1010", ["GRN-2026-1010"], ["INS-2026-1010"], [], [], ["INV-2026-1010"], [], [], ["DMS-CTR-2026-1004R"], ["THR-2026-010"], "Tests unresponsive-supplier escalation workflow."))

    # ── SCN-11: Contradictory Evidence Across ERP, DMS, QMS & Mail ─────────────
    add_po("SCN-11", "PO-2026-1011", "SUP-1001", "CTR-2025-1001", "v1.0", "PLT-DET-01", 35, 48, "USD", "SKU-BR-1180", "Precision Bearing Housing", "EA", Decimal("400"), Decimal("185.00"))
    # ERP GRN says 400 EA; DMS Delivery Note says 360 EA; QMS inspected 360 (340 accepted, 20 rejected); Mail claims 400 passed!
    add_grn("SCN-11", "GRN-2026-1011", "PO-2026-1011", "SUP-1001", "PLT-DET-01", 47, "DMS-DN-2026-1011", "SKU-BR-1180", "EA", Decimal("400"))
    add_inspection("SCN-11", "INS-2026-1011", "LOT-2026-1011", "SUP-1001", "CTR-2025-1001", "PO-2026-1011", "GRN-2026-1011", "PLT-DET-01", "SKU-BR-1180", "EA", Decimal("360"), Decimal("340"), Decimal("20"), "PARTIAL_REJECT", "Surface porosity on 20 housings (only 360 physically counted)", "Zero surface porosity; 400 ordered", 48, "CERT-2026-1011", "Physical count in QMS bay was 360 EA (contradicting ERP GRN 400 EA); 340 accepted, 20 rejected.", cert_status="REJECTED")
    add_ncr_and_capa("SCN-11", "NCR-2026-003", "DEF-2026-003", "CAPA-2026-003", "INS-2026-1011", "SUP-1001", "CTR-2025-1001", "PO-2026-1011", "GRN-2026-1011", "PLT-DET-01", "SKU-BR-1180", "HIGH", Decimal("20"), Decimal("3700.00"), "USD", "Metallurgical Porosity", "20 housings showed casting porosity; physical lot size was 360 vs ERP GRN 400.", 48, "Degassing cycle skipped on furnace batch F-19.", "Enforce automated degassing interlock and dock-to-QMS pallet reconciliation.")
    add_inv("SCN-11", "INV-2026-1011", "INVOICE", "SUP-1001", "PO-2026-1011", "CTR-2025-1001", ["GRN-2026-1011"], 49, "USD", "SKU-BR-1180", "EA", Decimal("400"), Decimal("185.00"), "HOLD", "Billed 400 EA ($74,000.00) amid cross-system contradiction (ERP GRN=400, DMS DN=360, QMS=340 accepted/20 rejected, Mail claims 400 passed).")
    dms_doc_blueprints.append(DmsDocBlueprint("SCN-11", "DMS-DN-2026-1011", "DELIVERY_NOTE", "Signed Delivery Note — PO-2026-1011 (360 EA Delivered / 40 Backordered)", "DN-2026-1011_Kestrel_360EA.pdf", "PDF", "SUP-1001", "CTR-2025-1001", "PO-2026-1011", "GRN-2026-1011", ids.date_str(47), "VERIFIED", "Owen Brooks", "1.0", 47, sections=[("Signed Dock Receipt (Contradicts ERP GRN 400 EA)", ["PO-2026-1011 | GRN-2026-1011", "Physically Delivered: 360 EA SKU-BR-1180 (9 pallets x 40 EA).", "Backordered: 40 EA (Pallet #10 omitted from carrier manifest)."])]))
    mail_blueprints.append(MailBlueprint("SCN-11", "THR-2026-011", "Shipment Confirmation — PO-2026-1011 (Conflicting Claim: 400 EA)", "DISPUTE", "SUP-1001", "CTR-2025-1001", "PO-2026-1011", "GRN-2026-1011", "INV-2026-1011", True, [
        {"direction": "INBOUND", "day": 49, "sender": ("Henrik Lindholm", "h.lindholm@kestrel-foundry.example"), "recipient": ("Devon Patel", "d.patel@helios-mfg.example"), "body": "Hi Devon,\n\nAll 400 units of SKU-BR-1180 on PO-2026-1011 passed source inspection and were delivered in full. INV-2026-1011 ($74,000.00) is attached.\n\nHenrik", "attach_pdf": ("INV-2026-1011_Kestrel.pdf", "Invoice INV-2026-1011", ["PO-2026-1011 | 400 EA @ USD 185.00 = USD 74,000.00"])},
        {"direction": "OUTBOUND", "day": 50, "sender": ("Nadia Kowalski", "n.kowalski@helios-mfg.example"), "recipient": ("Henrik Lindholm", "h.lindholm@kestrel-foundry.example"), "body": "Hi Henrik,\n\nOur signed Delivery Note (DMS-DN-2026-1011) and QMS physical count confirm only 360 units arrived (340 accepted, 20 rejected under NCR-2026-003), contradicting both your email and an apparent ERP dock key-entry of 400. Holding payment pending audit reconciliation.\n\nNadia Kowalski"},
    ]))
    scenarios.append(ScenarioDefinition("SCN-11", "Contradictory Evidence Across ERP, DMS, QMS & Email", "CONFLICTING_EVIDENCE", "ERP GRN=400 EA, DMS Signed DN=360 EA, QMS=340 accepted / 20 rejected (NCR-2026-003), Email claims 400 passed, Invoice bills 400 EA.", "SUP-1001", "CTR-2025-1001", "PO-2026-1011", ["GRN-2026-1011"], ["INS-2026-1011"], ["NCR-2026-003"], ["CAPA-2026-003"], ["INV-2026-1011"], [], [], ["DMS-CTR-2025-1001", "DMS-DN-2026-1011"], ["THR-2026-011"], "Cross-system contradiction test requiring multi-source evidence correlation."))

    # ── Optional Configurable Scale Expansion (config.scale > 1) ───────────────
    for extra_idx in range(1, config.scale):
        scn_id = f"SCN-EX-{extra_idx:02d}"
        po_num = f"PO-2026-2{extra_idx:03d}"
        grn_num = f"GRN-2026-2{extra_idx:03d}"
        ins_num = f"INS-2026-2{extra_idx:03d}"
        inv_num = f"INV-2026-2{extra_idx:03d}"
        pay_ref = f"PAY-2026-2{extra_idx:03d}"
        cert_num = f"CERT-2026-2{extra_idx:03d}"
        qty = Decimal(str(100 + (extra_idx * 25)))
        unit_price = Decimal("412.00")
        base_day = 55 + extra_idx * 3
        add_po(scn_id, po_num, "SUP-1001", "CTR-2025-1001", "v1.0", "PLT-DET-01", base_day, base_day + 10, "USD", "SKU-HV-4420", "CNC Hydraulic Valve Manifold", "EA", qty, unit_price, "CLOSED")
        add_grn(scn_id, grn_num, po_num, "SUP-1001", "PLT-DET-01", base_day + 8, f"DMS-DN-{po_num}", "SKU-HV-4420", "EA", qty)
        add_inspection(scn_id, ins_num, f"LOT-{po_num}", "SUP-1001", "CTR-2025-1001", po_num, grn_num, "PLT-DET-01", "SKU-HV-4420", "EA", qty, qty, Decimal("0"), "PASSED", "Within spec", "<= 0.015mm", base_day + 9, cert_num, "Scaled compliant order.")
        add_inv(scn_id, inv_num, "INVOICE", "SUP-1001", po_num, "CTR-2025-1001", [grn_num], base_day + 10, "USD", "SKU-HV-4420", "EA", qty, unit_price, "PAID", "Scaled compliant invoice.")
        add_payment(scn_id, pay_ref, inv_num, "SUP-1001", base_day + 20, "USD", qty * unit_price)
        scenarios.append(ScenarioDefinition(scn_id, f"Scaled Compliant Order #{extra_idx}", "COMPLIANT", "Additional deterministic compliant order generated via scale parameter.", "SUP-1001", "CTR-2025-1001", po_num, [grn_num], [ins_num], [], [], [inv_num], [], [pay_ref], ["DMS-CTR-2025-1001"], [], "Generated by configurable --scale parameter."))

    return ManufacturingWorld(
        config=config,
        buyer_org=buyer_org,
        suppliers=suppliers,
        contracts=contracts,
        amendments=amendments,
        contract_versions=contract_versions,
        purchase_orders=purchase_orders,
        goods_receipts=goods_receipts,
        invoices=invoices,
        payments=payments,
        inspections=inspections,
        defects=defects,
        ncrs=ncrs,
        capas=capas,
        quality_certificates=quality_certificates,
        dms_doc_blueprints=dms_doc_blueprints,
        mail_blueprints=mail_blueprints,
        scenarios=scenarios,
    )
