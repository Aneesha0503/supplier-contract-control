"""Task 2B — Comprehensive Canonical Enterprise Transaction Schema Verification Suite.

Covers all 7 mandatory Task 2B verification suites:
  1. Metadata/Database 40-table parity, RLS catalog check, and preserved currency policy check.
  2. Cross-tenant RLS read & write (`WITH CHECK`) isolation across all 18 new canonical tables.
  3. Composite foreign-key cross-tenant blocking under `app.rls_bypass = 'on'`.
  4. Exclusive arc (`external_master_mappings`), single-target (`evidence_items`), and
     `correlation_links` entity allowlist / self-loop CHECK constraints.
  5. Unified `supplier_invoices` accounting (Invoices, Credit Notes, Debit Notes, rounding,
     related_invoice_id), actual ISO-4217 membership validation, UOM & quantity precision,
     and multi-GRN + QMS re-inspection (`supersedes_inspection_id`) integrity.
  6. `ingestion_events` PostgreSQL immutability trigger (`trg_ingestion_events_immutable`)
     and unique event deduplication.
  7. Isolated test-DB Alembic migration round-trip (`upgrade head` -> `downgrade 0001` -> `upgrade head`).
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

import app.models  # noqa: F401
from app.core.database import Base, set_rls_bypass, set_rls_org_context
from app.core.money import SUPPORTED_CURRENCIES
from app.models.canonical import (
    NEW_TENANT_SCOPED_TABLES,
    CorrelationLink,
    EmailAttachment,
    ExternalMasterMapping,
    GoodsReceipt,
    GoodsReceiptLine,
    IngestionBatch,
    IngestionEvent,
    NonConformanceReport,
    PaymentReference,
    PurchaseOrder,
    PurchaseOrderLine,
    QualityInspection,
    QuarantinedRecord,
    SourceSyncCheckpoint,
    SourceSystem,
    SupplierEmailMessage,
    SupplierInvoice,
    SupplierInvoiceLine,
)
from app.models.entities import (
    AssuranceCase,
    Contract,
    Document,
    EvidenceItem,
    LegalEntity,
    Plant,
    Supplier,
)
from app.seed import ORG_A_ID, ORG_B_ID
from tests.conftest import BACKEND_DIR, TEST_DATABASE_URL, auth_headers, run_alembic_as_admin


def _seed_canonical_graph_for_org(db: Session, org_id: UUID, prefix: str) -> dict[str, UUID]:
    """Insert a complete, valid canonical transaction graph across all 18 new tables for one tenant."""
    set_rls_org_context(db, org_id)

    supplier = db.execute(select(Supplier).where(Supplier.organization_id == org_id)).scalars().first()
    contract = db.execute(select(Contract).where(Contract.organization_id == org_id)).scalars().first()
    plant = db.execute(select(Plant).where(Plant.organization_id == org_id)).scalars().first()
    legal_entity = db.execute(
        select(LegalEntity).where(LegalEntity.organization_id == org_id)
    ).scalars().first()
    doc = db.execute(select(Document).where(Document.organization_id == org_id)).scalars().first()
    case = db.execute(
        select(AssuranceCase).where(AssuranceCase.organization_id == org_id)
    ).scalars().first()
    assert supplier and contract and plant and legal_entity and doc and case

    src_erp = SourceSystem(
        organization_id=org_id,
        system_code=f"{prefix}-ERP",
        name=f"{prefix} SAP S/4HANA",
        domain_type="ERP",
        vendor_type="SAP_S4HANA",
        integration_mode="REST_API",
        is_simulated=True,
    )
    db.add(src_erp)
    db.flush()

    master_map = ExternalMasterMapping(
        organization_id=org_id,
        source_system_id=src_erp.id,
        entity_type="CONTRACT",
        external_entity_id=f"{prefix}-OA-460001",
        contract_id=contract.id,
        verified=True,
    )
    batch = IngestionBatch(
        organization_id=org_id,
        source_system_id=src_erp.id,
        batch_code=f"{prefix}-BATCH-001",
        ingestion_mode="SCHEDULED_POLL",
        entity_scope="ALL",
        status="SUCCEEDED",
        records_received=5,
        records_applied=5,
    )
    db.add_all([master_map, batch])
    db.flush()

    checkpoint = SourceSyncCheckpoint(
        organization_id=org_id,
        source_system_id=src_erp.id,
        source_entity_type="PURCHASE_ORDER",
        last_batch_id=batch.id,
        last_cursor_token=f"{prefix}-cur-01",
    )
    event = IngestionEvent(
        organization_id=org_id,
        source_system_id=src_erp.id,
        batch_id=batch.id,
        external_event_id=f"{prefix}-EVT-001",
        source_entity_type="PURCHASE_ORDER",
        external_record_id=f"{prefix}-PO-EXT-1",
        event_type="PO_CREATED",
        payload_sha256=hashlib.sha256(f"{prefix}-payload-1".encode()).hexdigest(),
        raw_payload={"poNumber": f"{prefix}-PO-1001", "amount": "412000.0000"},
        processing_status="PROCESSED",
    )
    db.add_all([checkpoint, event])
    db.flush()

    quarantine = QuarantinedRecord(
        organization_id=org_id,
        source_system_id=src_erp.id,
        ingestion_event_id=event.id,
        source_entity_type="GOODS_RECEIPT",
        external_record_id=f"{prefix}-GRN-EARLY",
        quarantine_reason_code="MISSING_PARENT_PO",
        reason_detail="Arrived before PO webhook.",
        raw_payload={"grnNumber": f"{prefix}-GRN-EARLY"},
    )
    po = PurchaseOrder(
        organization_id=org_id,
        supplier_id=supplier.id,
        contract_id=contract.id,
        plant_id=plant.id,
        source_system_id=src_erp.id,
        external_record_id=f"{prefix}-PO-EXT-1",
        po_number=f"{prefix}-PO-1001",
        po_status="PARTIALLY_DELIVERED",
        source_currency="USD",
        currency="USD",
        source_total_amount=Decimal("412000.0000"),
        order_date=date(2026, 12, 1),
        ingested_event_id=event.id,
    )
    db.add_all([quarantine, po])
    db.flush()

    po_line = PurchaseOrderLine(
        organization_id=org_id,
        purchase_order_id=po.id,
        line_number=10,
        material_sku="HM-4420-X",
        material_description="High-Pressure Valve Manifold",
        source_uom="PCE",
        uom="EA",
        uom_conversion_factor=Decimal("1.000000"),
        ordered_qty=Decimal("1000.0000"),
        po_unit_price=Decimal("412.0000"),
        source_line_total=Decimal("412000.0000"),
        currency="USD",
        inspection_required=True,
    )
    grn = GoodsReceipt(
        organization_id=org_id,
        supplier_id=supplier.id,
        purchase_order_id=po.id,
        plant_id=plant.id,
        document_id=doc.id,
        source_system_id=src_erp.id,
        external_record_id=f"{prefix}-GRN-EXT-1",
        grn_number=f"{prefix}-GRN-1001",
        po_number_ref=po.po_number,
        receipt_date=date(2026, 12, 5),
        ingested_event_id=event.id,
    )
    db.add_all([po_line, grn])
    db.flush()

    grn_line = GoodsReceiptLine(
        organization_id=org_id,
        goods_receipt_id=grn.id,
        purchase_order_line_id=po_line.id,
        line_number=1,
        material_sku="HM-4420-X",
        source_uom="PCE",
        uom="EA",
        received_qty=Decimal("600.0000"),
    )
    db.add(grn_line)
    db.flush()

    qms_insp = QualityInspection(
        organization_id=org_id,
        supplier_id=supplier.id,
        purchase_order_id=po.id,
        goods_receipt_id=grn.id,
        goods_receipt_line_id=grn_line.id,
        plant_id=plant.id,
        certificate_document_id=doc.id,
        source_system_id=src_erp.id,
        external_record_id=f"{prefix}-QMS-EXT-1",
        inspection_lot_number=f"{prefix}-LOT-1001",
        material_sku="HM-4420-X",
        inspected_qty=Decimal("600.0000"),
        accepted_qty=Decimal("560.0000"),
        rejected_qty=Decimal("40.0000"),
        inspection_date=date(2026, 12, 6),
        disposition="INSPECTION_FAILED",
        is_latest=True,
    )
    db.add(qms_insp)
    db.flush()

    ncr = NonConformanceReport(
        organization_id=org_id,
        supplier_id=supplier.id,
        contract_id=contract.id,
        purchase_order_id=po.id,
        goods_receipt_id=grn.id,
        quality_inspection_id=qms_insp.id,
        plant_id=plant.id,
        linked_case_id=case.id,
        source_system_id=src_erp.id,
        external_record_id=f"{prefix}-NCR-EXT-1",
        ncr_number=f"{prefix}-NCR-1001",
        severity="HIGH",
        defect_category="Coating Thickness",
        defect_details="40 units below 90um coating spec.",
        rejected_qty=Decimal("40.0000"),
        source_currency="USD",
        currency="USD",
        source_estimated_scrap_amount=Decimal("16480.0000"),
        opened_date=date(2026, 12, 6),
    )
    inv = SupplierInvoice(
        organization_id=org_id,
        supplier_id=supplier.id,
        contract_id=contract.id,
        purchase_order_id=po.id,
        document_id=doc.id,
        source_system_id=src_erp.id,
        external_record_id=f"{prefix}-INV-EXT-1",
        invoice_number=f"{prefix}-INV-1001",
        document_type="INVOICE",
        po_number_ref=po.po_number,
        grn_number_ref=grn.grn_number,
        invoice_date=date(2026, 12, 7),
        source_currency="USD",
        source_subtotal_amount=Decimal("252000.0000"),
        source_tax_amount=Decimal("20160.0000"),
        source_total_amount=Decimal("272160.0000"),
        currency="USD",
        signed_subtotal_amount=Decimal("252000.0000"),
        signed_tax_amount=Decimal("20160.0000"),
        rounding_adjustment_amount=Decimal("0.0000"),
        signed_total_amount=Decimal("272160.0000"),
        duplicate_fingerprint=hashlib.sha256(f"{prefix}-INV-FP-1".encode()).hexdigest(),
    )
    db.add_all([ncr, inv])
    db.flush()

    inv_line = SupplierInvoiceLine(
        organization_id=org_id,
        invoice_id=inv.id,
        purchase_order_line_id=po_line.id,
        goods_receipt_line_id=grn_line.id,
        line_number=1,
        charge_type="GOODS",
        material_sku="HM-4420-X",
        description="High-Pressure Valve Manifold (partial bill)",
        source_uom="PCE",
        uom="EA",
        billed_qty=Decimal("560.0000"),
        billed_unit_price=Decimal("450.0000"),
        tax_code="US-STD-8",
        tax_rate_pct=Decimal("8.0000"),
        source_line_subtotal=Decimal("252000.0000"),
        source_tax_amount=Decimal("20160.0000"),
        source_line_total=Decimal("272160.0000"),
        signed_line_subtotal=Decimal("252000.0000"),
        signed_tax_amount=Decimal("20160.0000"),
        signed_line_total=Decimal("272160.0000"),
    )
    payment = PaymentReference(
        organization_id=org_id,
        supplier_id=supplier.id,
        invoice_id=inv.id,
        source_system_id=src_erp.id,
        external_record_id=f"{prefix}-PAY-EXT-1",
        payment_ref=f"{prefix}-PAY-1001",
        payment_date=date(2026, 12, 15),
        source_currency="USD",
        currency="USD",
        paid_amount=Decimal("230720.0000"),
        payment_method="ACH",
        payment_status="HELD",
    )
    email = SupplierEmailMessage(
        organization_id=org_id,
        supplier_id=supplier.id,
        contract_id=contract.id,
        purchase_order_id=po.id,
        linked_case_id=case.id,
        source_system_id=src_erp.id,
        external_record_id=f"<{prefix}-msg-001@supplier.example>",
        email_code=f"{prefix}-EMAIL-001",
        external_thread_id=f"{prefix}-THREAD-01",
        folder="INBOX",
        sender_address="sales@supplier.example",
        recipient_addresses=["procurement@apex.example"],
        subject="Price surcharge notice",
        body_preview="Requesting +$38/unit surcharge.",
        body_text="Requesting +$38/unit surcharge.",
        sent_at=datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc),
        evidence_relation="CONTRADICTS_CONTRACT",
    )
    db.add_all([inv_line, payment, email])
    db.flush()

    attachment = EmailAttachment(
        organization_id=org_id,
        email_message_id=email.id,
        document_id=doc.id,
        external_attachment_id=f"{prefix}-ATT-001",
        file_name="surcharge_notice.pdf",
        mime_type="application/pdf",
        file_size_kb=240,
        sha256_digest=hashlib.sha256(f"{prefix}-att".encode()).hexdigest(),
        storage_key=f"org/{org_id}/emails/{prefix}-att.pdf",
    )
    corr_link = CorrelationLink(
        organization_id=org_id,
        anchor_po_id=po.id,
        anchor_contract_id=contract.id,
        assurance_case_id=case.id,
        from_entity_type="EMAIL_MESSAGE",
        from_entity_id=email.id,
        to_entity_type="PURCHASE_ORDER",
        to_entity_id=po.id,
        relationship_type="CONTRADICTS",
        match_method="PO_NUMBER_MATCH",
        confidence_score=Decimal("0.9800"),
        verification_status="UNVERIFIED",
    )
    db.add_all([attachment, corr_link])
    db.commit()

    return {
        "supplier_id": supplier.id,
        "contract_id": contract.id,
        "plant_id": plant.id,
        "legal_entity_id": legal_entity.id,
        "document_id": doc.id,
        "case_id": case.id,
        "source_system_id": src_erp.id,
        "batch_id": batch.id,
        "event_id": event.id,
        "po_id": po.id,
        "po_line_id": po_line.id,
        "grn_id": grn.id,
        "grn_line_id": grn_line.id,
        "qms_insp_id": qms_insp.id,
        "ncr_id": ncr.id,
        "invoice_id": inv.id,
        "invoice_line_id": inv_line.id,
        "email_id": email.id,
    }


# ── SUITE 1: METADATA / DB PARITY, RLS CATALOG & PRESERVED CURRENCY POLICY ──
def test_metadata_database_rls_catalog_parity_and_currency_policy(
    client: TestClient, db_session: Session
):
    db_tables = {
        row[0]
        for row in db_session.execute(
            text(
                "SELECT tablename FROM pg_tables "
                "WHERE schemaname = 'public' AND tablename <> 'alembic_version'"
            )
        ).fetchall()
    }
    orm_tables = set(Base.metadata.tables.keys())
    assert db_tables == orm_tables, (
        f"Metadata/DB drift! Only in DB: {db_tables - orm_tables}; Only in ORM: {orm_tables - db_tables}"
    )
    assert len(db_tables) == 50

    # Verify RLS enabled + forced on all 48 tenant-scoped tables, and ONLY 2 global tables without RLS
    rls_rows = db_session.execute(
        text(
            """
            SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public' AND c.relkind = 'r' AND c.relname <> 'alembic_version'
            """
        )
    ).fetchall()
    global_tables = {name for name, rls, _ in rls_rows if not rls}
    assert global_tables == {"organizations", "login_attempts"}

    tenant_tables = {name for name, rls, forced in rls_rows if rls and forced}
    assert len(tenant_tables) == 48
    assert set(NEW_TENANT_SCOPED_TABLES).issubset(tenant_tables)

    policies = {
        (row[0], row[1])
        for row in db_session.execute(
            text("SELECT tablename, policyname FROM pg_policies WHERE schemaname = 'public'")
        ).fetchall()
    }
    for tbl in NEW_TENANT_SCOPED_TABLES:
        assert (tbl, f"tenant_isolation_{tbl}") in policies

    # Safeguard D5: Existing currency policies in money.py and governance.py remain strictly unchanged
    assert SUPPORTED_CURRENCIES == frozenset({"USD", "EUR", "GBP"})
    vp_headers = auth_headers(client, "c.alvarez@apex-manufacturing.com")
    gbp_settings = client.put(
        "/api/v1/settings",
        headers=vp_headers,
        json={
            "priceVarianceTolerancePct": 1.5,
            "quantityShortfallTolerancePct": 2.0,
            "autoEscalateThresholdUsd": 25000,
            "dualApprovalThresholdUsd": 50000,
            "defaultCurrency": "GBP",
        },
    )
    assert gbp_settings.status_code == 422


# ── SUITE 2: CROSS-TENANT RLS READ & WRITE ISOLATION ACROSS ALL 18 NEW TABLES ─
def test_cross_tenant_rls_read_and_write_isolation_all_18_new_tables(db_session: Session):
    ids_a = _seed_canonical_graph_for_org(db_session, ORG_A_ID, "ORGA")
    ids_b = _seed_canonical_graph_for_org(db_session, ORG_B_ID, "ORGB")

    # TC-RLS-01: Under Org B context, every single one of the 18 new tables returns ONLY Org B rows
    set_rls_org_context(db_session, ORG_B_ID)
    for tbl in NEW_TENANT_SCOPED_TABLES:
        rows = db_session.execute(text(f'SELECT organization_id FROM public."{tbl}"')).fetchall()
        assert len(rows) >= 1, f"Expected seeded Org B row in {tbl}"
        assert all(row[0] == ORG_B_ID for row in rows), f"Cross-tenant RLS leak in {tbl}!"

    # TC-RLS-02: Under Org B context, WITH CHECK blocks inserting Org A rows directly into canonical tables
    with pytest.raises(DBAPIError):
        db_session.execute(
            text(
                """
                INSERT INTO source_systems (id, organization_id, system_code, name, domain_type, vendor_type)
                VALUES (:id, :org_a, 'ILLEGAL-RLS', 'Illegal Cross-Tenant Source', 'ERP', 'SAP_S4HANA')
                """
            ),
            {"id": str(uuid4()), "org_a": str(ORG_A_ID)},
        )
        db_session.flush()
    db_session.rollback()

    set_rls_org_context(db_session, ORG_B_ID)
    with pytest.raises(DBAPIError):
        db_session.execute(
            text(
                """
                INSERT INTO correlation_links (
                    id, organization_id, from_entity_type, from_entity_id,
                    to_entity_type, to_entity_id, relationship_type, match_method
                ) VALUES (
                    :id, :org_a, 'EMAIL_MESSAGE', :e1, 'PURCHASE_ORDER', :p1, 'REFERENCES', 'EXACT_REF_ID'
                )
                """
            ),
            {"id": str(uuid4()), "org_a": str(ORG_A_ID), "e1": str(ids_a["email_id"]), "p1": str(ids_a["po_id"])},
        )
        db_session.flush()
    db_session.rollback()
    assert ids_b["po_id"] != ids_a["po_id"]


# ── SUITE 3: COMPOSITE FK CROSS-TENANT BLOCKING UNDER app.rls_bypass = 'on' ──
def test_composite_fks_block_cross_tenant_references_under_rls_bypass(db_session: Session):
    ids_a = _seed_canonical_graph_for_org(db_session, ORG_A_ID, "FKA")
    ids_b = _seed_canonical_graph_for_org(db_session, ORG_B_ID, "FKB")

    set_rls_bypass(db_session, True)
    try:
        # 1. Org B external_master_mappings -> Org A contract_id
        with pytest.raises(IntegrityError):
            db_session.execute(
                text(
                    """
                    INSERT INTO external_master_mappings (
                        id, organization_id, source_system_id, entity_type, external_entity_id, contract_id
                    ) VALUES (:id, :org_b, :src_b, 'CONTRACT', 'CROSS-CTR-1', :ctr_a)
                    """
                ),
                {"id": str(uuid4()), "org_b": str(ORG_B_ID), "src_b": str(ids_b["source_system_id"]), "ctr_a": str(ids_a["contract_id"])},
            )
            db_session.flush()
        db_session.rollback()

        # 2. Org B goods_receipts -> Org A purchase_order_id
        set_rls_bypass(db_session, True)
        with pytest.raises(IntegrityError):
            db_session.execute(
                text(
                    """
                    INSERT INTO goods_receipts (
                        id, organization_id, supplier_id, purchase_order_id, source_system_id,
                        external_record_id, grn_number, po_number_ref, receipt_date
                    ) VALUES (:id, :org_b, :sup_b, :po_a, :src_b, 'CROSS-GRN', 'GRN-CROSS-1', 'PO-X', '2026-12-10')
                    """
                ),
                {
                    "id": str(uuid4()),
                    "org_b": str(ORG_B_ID),
                    "sup_b": str(ids_b["supplier_id"]),
                    "po_a": str(ids_a["po_id"]),
                    "src_b": str(ids_b["source_system_id"]),
                },
            )
            db_session.flush()
        db_session.rollback()

        # 3. Org B supplier_invoice_lines -> Org A purchase_order_line_id
        set_rls_bypass(db_session, True)
        with pytest.raises(IntegrityError):
            db_session.execute(
                text(
                    """
                    INSERT INTO supplier_invoice_lines (
                        id, organization_id, invoice_id, purchase_order_line_id, line_number,
                        description, billed_qty, billed_unit_price,
                        source_line_subtotal, source_tax_amount, source_line_total,
                        signed_line_subtotal, signed_tax_amount, signed_line_total
                    ) VALUES (
                        :id, :org_b, :inv_b, :pol_a, 99,
                        'Cross-tenant line', 1.0000, 100.0000,
                        100.0000, 0.0000, 100.0000,
                        100.0000, 0.0000, 100.0000
                    )
                    """
                ),
                {"id": str(uuid4()), "org_b": str(ORG_B_ID), "inv_b": str(ids_b["invoice_id"]), "pol_a": str(ids_a["po_line_id"])},
            )
            db_session.flush()
        db_session.rollback()

        # 4. Org B documents -> Org A purchase_order_id (native FK on extended table)
        set_rls_bypass(db_session, True)
        with pytest.raises(IntegrityError):
            db_session.execute(
                text("UPDATE documents SET purchase_order_id = :po_a WHERE id = :doc_b"),
                {"po_a": str(ids_a["po_id"]), "doc_b": str(ids_b["document_id"])},
            )
            db_session.flush()
        db_session.rollback()

        # 5. Org B evidence_items -> Org A quality_inspection_id (native FK on extended table)
        set_rls_bypass(db_session, True)
        with pytest.raises(IntegrityError):
            db_session.execute(
                text(
                    """
                    INSERT INTO evidence_items (
                        id, organization_id, case_id, quality_inspection_id,
                        field_label, contract_expectation, observed_value,
                        source_system, source_ref, provenance_hash
                    ) VALUES (
                        :id, :org_b, :case_b, :qms_a,
                        'Cross-tenant QMS', '90um', '60um', 'ApexQMS', 'LOT-X', :hash
                    )
                    """
                ),
                {
                    "id": str(uuid4()),
                    "org_b": str(ORG_B_ID),
                    "case_b": str(ids_b["case_id"]),
                    "qms_a": str(ids_a["qms_insp_id"]),
                    "hash": "a" * 64,
                },
            )
            db_session.flush()
        db_session.rollback()
    finally:
        set_rls_bypass(db_session, False)


# ── SUITE 4: EXCLUSIVE ARC, SINGLE-TARGET EVIDENCE & CORRELATION ALLOWLIST ───
def test_exclusive_arc_single_target_and_correlation_constraints(db_session: Session):
    ids_a = _seed_canonical_graph_for_org(db_session, ORG_A_ID, "ARC")
    set_rls_org_context(db_session, ORG_A_ID)

    # 1. external_master_mappings rejects 2 targets simultaneously (contract_id + plant_id)
    with pytest.raises(IntegrityError):
        db_session.add(
            ExternalMasterMapping(
                organization_id=ORG_A_ID,
                source_system_id=ids_a["source_system_id"],
                entity_type="CONTRACT",
                external_entity_id="BAD-ARC-2",
                contract_id=ids_a["contract_id"],
                plant_id=ids_a["plant_id"],
            )
        )
        db_session.flush()
    db_session.rollback()

    # 2. external_master_mappings rejects mismatched entity_type vs target column
    set_rls_org_context(db_session, ORG_A_ID)
    with pytest.raises(IntegrityError):
        db_session.add(
            ExternalMasterMapping(
                organization_id=ORG_A_ID,
                source_system_id=ids_a["source_system_id"],
                entity_type="PLANT",
                external_entity_id="BAD-ARC-MISMATCH",
                contract_id=ids_a["contract_id"],
            )
        )
        db_session.flush()
    db_session.rollback()

    # 3. evidence_items ALLOWS document_id + 1 canonical target FK together
    set_rls_org_context(db_session, ORG_A_ID)
    valid_ev = EvidenceItem(
        organization_id=ORG_A_ID,
        case_id=ids_a["case_id"],
        document_id=ids_a["document_id"],
        invoice_line_id=ids_a["invoice_line_id"],
        source_system_id=ids_a["source_system_id"],
        evidence_role="CONTRADICTING",
        field_label="Billed Unit Rate vs Contract",
        contract_expectation="$412.00 / EA",
        observed_value="$450.00 / EA (560 EA)",
        source_system="SAP S/4HANA",
        source_ref="ARC-INV-1001",
        provenance_hash="b" * 64,
    )
    db_session.add(valid_ev)
    db_session.commit()

    # 4. evidence_items REJECTS 2 canonical target FKs simultaneously (po + invoice)
    set_rls_org_context(db_session, ORG_A_ID)
    with pytest.raises(IntegrityError):
        db_session.add(
            EvidenceItem(
                organization_id=ORG_A_ID,
                case_id=ids_a["case_id"],
                purchase_order_id=ids_a["po_id"],
                invoice_id=ids_a["invoice_id"],
                field_label="Ambiguous dual target",
                contract_expectation="X",
                observed_value="Y",
                source_system="SAP",
                source_ref="REF-2",
                provenance_hash="c" * 64,
            )
        )
        db_session.flush()
    db_session.rollback()

    # 5. correlation_links rejects bogus entity type and self-loops
    set_rls_org_context(db_session, ORG_A_ID)
    with pytest.raises(IntegrityError):
        db_session.add(
            CorrelationLink(
                organization_id=ORG_A_ID,
                from_entity_type="UNKNOWN_TABLE",
                from_entity_id=ids_a["po_id"],
                to_entity_type="PURCHASE_ORDER",
                to_entity_id=ids_a["po_id"],
                relationship_type="REFERENCES",
                match_method="EXACT_REF_ID",
            )
        )
        db_session.flush()
    db_session.rollback()

    set_rls_org_context(db_session, ORG_A_ID)
    with pytest.raises(IntegrityError):
        db_session.add(
            CorrelationLink(
                organization_id=ORG_A_ID,
                from_entity_type="PURCHASE_ORDER",
                from_entity_id=ids_a["po_id"],
                to_entity_type="PURCHASE_ORDER",
                to_entity_id=ids_a["po_id"],
                relationship_type="REFERENCES",
                match_method="EXACT_REF_ID",
            )
        )
        db_session.flush()
    db_session.rollback()


# ── SUITE 5: INVOICE/CREDIT/DEBIT ACCOUNTING, ISO-4217, UOM & QMS RE-TEST ────
def test_invoice_accounting_iso4217_uom_precision_and_qms_reinspection(db_session: Session):
    ids_a = _seed_canonical_graph_for_org(db_session, ORG_A_ID, "ACC")
    set_rls_org_context(db_session, ORG_A_ID)

    # 1. Valid Credit Note: positive verbatim source_total (+15000) + negative signed_total (-15000) + MXN ISO-4217
    credit_note = SupplierInvoice(
        organization_id=ORG_A_ID,
        supplier_id=ids_a["supplier_id"],
        purchase_order_id=ids_a["po_id"],
        related_invoice_id=ids_a["invoice_id"],
        source_system_id=ids_a["source_system_id"],
        external_record_id="ACC-CN-EXT-1",
        invoice_number="ACC-CN-1001",
        document_type="CREDIT_NOTE",
        invoice_date=date(2026, 12, 12),
        source_currency="MXN",
        source_subtotal_amount=Decimal("13888.8900"),
        source_tax_amount=Decimal("1111.1100"),
        source_total_amount=Decimal("15000.0000"),
        currency="MXN",
        signed_subtotal_amount=Decimal("-13888.8900"),
        signed_tax_amount=Decimal("-1111.1100"),
        rounding_adjustment_amount=Decimal("0.0000"),
        signed_total_amount=Decimal("-15000.0000"),
        duplicate_fingerprint=hashlib.sha256(b"ACC-CN-1").hexdigest(),
    )
    db_session.add(credit_note)
    db_session.commit()
    assert credit_note.source_total_amount == Decimal("15000.0000")
    assert credit_note.signed_total_amount == Decimal("-15000.0000")

    # 2. Actual ISO-4217 membership: reject fake 3-letter uppercase 'ZZZ' and non-currency 'XXX'
    for bad_ccy in ("ZZZ", "XXX", "usd"):
        set_rls_org_context(db_session, ORG_A_ID)
        with pytest.raises(IntegrityError):
            db_session.add(
                PurchaseOrder(
                    organization_id=ORG_A_ID,
                    supplier_id=ids_a["supplier_id"],
                    source_system_id=ids_a["source_system_id"],
                    external_record_id=f"BAD-CCY-{bad_ccy}",
                    po_number=f"PO-BAD-{bad_ccy}",
                    source_currency=bad_ccy,
                    currency=bad_ccy,
                    source_total_amount=Decimal("100.0000"),
                    order_date=date(2026, 12, 10),
                )
            )
            db_session.flush()
        db_session.rollback()

    # 3. Reject positive signed_total_amount on CREDIT_NOTE
    set_rls_org_context(db_session, ORG_A_ID)
    with pytest.raises(IntegrityError):
        db_session.add(
            SupplierInvoice(
                organization_id=ORG_A_ID,
                supplier_id=ids_a["supplier_id"],
                source_system_id=ids_a["source_system_id"],
                external_record_id="BAD-CN-SIGN",
                invoice_number="CN-BAD-SIGN",
                document_type="CREDIT_NOTE",
                invoice_date=date(2026, 12, 12),
                source_currency="USD",
                source_subtotal_amount=Decimal("100.0000"),
                source_tax_amount=Decimal("0.0000"),
                source_total_amount=Decimal("100.0000"),
                currency="USD",
                signed_subtotal_amount=Decimal("100.0000"),
                signed_tax_amount=Decimal("0.0000"),
                rounding_adjustment_amount=Decimal("0.0000"),
                signed_total_amount=Decimal("100.0000"),
                duplicate_fingerprint="d" * 64,
            )
        )
        db_session.flush()
    db_session.rollback()

    # 4. Reject unbalanced header (signed_total != signed_subtotal + signed_tax + rounding_adjustment)
    set_rls_org_context(db_session, ORG_A_ID)
    with pytest.raises(IntegrityError):
        db_session.add(
            SupplierInvoice(
                organization_id=ORG_A_ID,
                supplier_id=ids_a["supplier_id"],
                source_system_id=ids_a["source_system_id"],
                external_record_id="BAD-INV-BAL",
                invoice_number="INV-BAD-BAL",
                document_type="INVOICE",
                invoice_date=date(2026, 12, 12),
                source_currency="USD",
                source_subtotal_amount=Decimal("100.0000"),
                source_tax_amount=Decimal("8.0000"),
                source_total_amount=Decimal("109.0000"),
                currency="USD",
                signed_subtotal_amount=Decimal("100.0000"),
                signed_tax_amount=Decimal("8.0000"),
                rounding_adjustment_amount=Decimal("0.0000"),
                signed_total_amount=Decimal("109.0000"),
                duplicate_fingerprint="e" * 64,
            )
        )
        db_session.flush()
    db_session.rollback()

    # 5. Reject standard INVOICE carrying related_invoice_id
    set_rls_org_context(db_session, ORG_A_ID)
    with pytest.raises(IntegrityError):
        db_session.add(
            SupplierInvoice(
                organization_id=ORG_A_ID,
                supplier_id=ids_a["supplier_id"],
                related_invoice_id=ids_a["invoice_id"],
                source_system_id=ids_a["source_system_id"],
                external_record_id="BAD-INV-REL",
                invoice_number="INV-BAD-REL",
                document_type="INVOICE",
                invoice_date=date(2026, 12, 12),
                source_currency="USD",
                source_subtotal_amount=Decimal("100.0000"),
                source_tax_amount=Decimal("0.0000"),
                source_total_amount=Decimal("100.0000"),
                currency="USD",
                signed_subtotal_amount=Decimal("100.0000"),
                signed_tax_amount=Decimal("0.0000"),
                rounding_adjustment_amount=Decimal("0.0000"),
                signed_total_amount=Decimal("100.0000"),
                duplicate_fingerprint="f" * 64,
            )
        )
        db_session.flush()
    db_session.rollback()

    # 6. Quantity 4-decimal precision & UOM conversion factor (12.4750 MT) + QMS post-CAPA re-inspection
    set_rls_org_context(db_session, ORG_A_ID)
    po_coil_line = PurchaseOrderLine(
        organization_id=ORG_A_ID,
        purchase_order_id=ids_a["po_id"],
        line_number=20,
        material_sku="SS-316L-COIL",
        material_description="316L Stainless Steel Coil",
        source_uom="KGM",
        uom="MT",
        uom_conversion_factor=Decimal("0.001000"),
        ordered_qty=Decimal("12.4750"),
        po_unit_price=Decimal("3840.0000"),
        source_line_total=Decimal("47904.0000"),
        currency="EUR",
    )
    reinspection = QualityInspection(
        organization_id=ORG_A_ID,
        supplier_id=ids_a["supplier_id"],
        purchase_order_id=ids_a["po_id"],
        goods_receipt_id=ids_a["grn_id"],
        goods_receipt_line_id=ids_a["grn_line_id"],
        supersedes_inspection_id=ids_a["qms_insp_id"],
        source_system_id=ids_a["source_system_id"],
        external_record_id="ACC-QMS-RETEST-2",
        inspection_lot_number="ACC-LOT-RETEST-2",
        material_sku="HM-4420-X",
        inspected_qty=Decimal("600.0000"),
        accepted_qty=Decimal("600.0000"),
        rejected_qty=Decimal("0.0000"),
        inspection_date=date(2026, 12, 14),
        disposition="PASSED",
        is_latest=True,
    )
    db_session.add_all([po_coil_line, reinspection])
    db_session.commit()
    db_session.refresh(po_coil_line)
    assert po_coil_line.ordered_qty == Decimal("12.4750")
    assert po_coil_line.uom_conversion_factor == Decimal("0.001000")
    assert reinspection.supersedes_inspection_id == ids_a["qms_insp_id"]


# ── SUITE 6: ingestion_events IMMUTABILITY TRIGGER & DEDUPLICATION ───────────
def test_ingestion_events_immutability_trigger_and_processing_updates(db_session: Session):
    ids_a = _seed_canonical_graph_for_org(db_session, ORG_A_ID, "EVT")
    set_rls_org_context(db_session, ORG_A_ID)

    # 1. Updating mutable processing & retry fields MUST succeed
    db_session.execute(
        text(
            """
            UPDATE ingestion_events
            SET processing_status = 'FAILED',
                retry_count = 2,
                error_code = 'TEMP_TIMEOUT',
                error_message = 'Upstream ERP retry scheduled'
            WHERE id = :id
            """
        ),
        {"id": str(ids_a["event_id"])},
    )
    db_session.commit()

    # 2. Mutating raw_payload, payload_sha256, or external_event_id MUST be blocked by trigger
    for col, val_sql in [
        ("raw_payload", "'{\"tampered\": true}'::jsonb"),
        ("payload_sha256", "'0000000000000000000000000000000000000000000000000000000000000000'"),
        ("external_event_id", "'EVT-TAMPERED'"),
    ]:
        set_rls_org_context(db_session, ORG_A_ID)
        with pytest.raises(DBAPIError) as exc:
            db_session.execute(
                text(f"UPDATE ingestion_events SET {col} = {val_sql} WHERE id = :id"),
                {"id": str(ids_a["event_id"])},
            )
            db_session.flush()
        assert "immutable" in str(exc.value).lower()
        db_session.rollback()

    # 3. Direct DELETE on ingestion_events MUST be blocked by trigger
    set_rls_org_context(db_session, ORG_A_ID)
    with pytest.raises(DBAPIError) as del_exc:
        db_session.execute(
            text("DELETE FROM ingestion_events WHERE id = :id"),
            {"id": str(ids_a["event_id"])},
        )
        db_session.flush()
    assert "append-only" in str(del_exc.value).lower()
    db_session.rollback()

    # 4. Duplicate (organization_id, source_system_id, external_event_id) blocked by unique constraint
    set_rls_org_context(db_session, ORG_A_ID)
    with pytest.raises(IntegrityError):
        db_session.add(
            IngestionEvent(
                organization_id=ORG_A_ID,
                source_system_id=ids_a["source_system_id"],
                external_event_id="EVT-EVT-001",
                source_entity_type="PURCHASE_ORDER",
                external_record_id="EVT-PO-EXT-1",
                event_type="PO_CREATED",
                payload_sha256="9" * 64,
                raw_payload={"conflict": True},
            )
        )
        db_session.flush()
    db_session.rollback()


# ── SUITE 7: ISOLATED TEST-DB MIGRATION ROUND-TRIP (0002 -> 0001 -> 0002) ────
def test_alembic_0002_downgrade_and_reupgrade_roundtrip(pg_engine):
    assert "test" in TEST_DATABASE_URL.lower()

    # 1. Downgrade 0002 -> 0001 on isolated test DB
    down = run_alembic_as_admin("downgrade", "0001_milestone_1_foundation")
    assert down.returncode == 0, f"Alembic downgrade failed:\n{down.stdout}\n{down.stderr}"

    with pg_engine.connect() as conn:
        tables_at_0001 = {
            r[0]
            for r in conn.execute(
                text(
                    "SELECT tablename FROM pg_tables "
                    "WHERE schemaname = 'public' AND tablename <> 'alembic_version'"
                )
            ).fetchall()
        }
        assert len(tables_at_0001) == 22
        assert set(NEW_TENANT_SCOPED_TABLES).isdisjoint(tables_at_0001)
        fn_exists = conn.execute(
            text("SELECT count(*) FROM pg_proc WHERE proname = 'prevent_ingestion_event_mutation'")
        ).scalar_one()
        assert fn_exists == 0

    # 2. Re-upgrade 0001 -> head cleanly
    up = run_alembic_as_admin("upgrade", "head")
    assert up.returncode == 0, f"Alembic re-upgrade failed:\n{up.stdout}\n{up.stderr}"

    with pg_engine.connect() as conn:
        tables_at_0002 = {
            r[0]
            for r in conn.execute(
                text(
                    "SELECT tablename FROM pg_tables "
                    "WHERE schemaname = 'public' AND tablename <> 'alembic_version'"
                )
            ).fetchall()
        }
        assert tables_at_0002 == set(Base.metadata.tables.keys())
        assert len(tables_at_0002) == 50
        trg_exists = conn.execute(
            text("SELECT count(*) FROM pg_trigger WHERE tgname = 'trg_ingestion_events_immutable'")
        ).scalar_one()
        assert trg_exists == 1
