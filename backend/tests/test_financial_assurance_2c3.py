"""Task 2C.3 — Comprehensive Deterministic Financial Assurance & Reconciliation Engine Test Suite.

Covers all 8 mandatory Section 18 verification categories against PostgreSQL 16 (`supplier_contract_control_test`):
  A. Financial arithmetic (Decimal-only, ROUND_HALF_UP, large NUMERIC(18,4), negative adjustments, traces).
  B. Quantity reconciliation (full/partial/multi-GRN, pending, rejected, re-inspection supersession,
     ambiguous lineage, over-delivery, universal partition invariant, no double counting).
  C. Invoice reconciliation (full, partial 560-unit, multi-invoice running capacities, multi-line/SKU,
     duplicate invoice, credit/debit notes, unresolved allocation, tax separation).
  D. Payment reconciliation (PAID, partial, multiple, duplicate payment ref, REVERSED/CANCELLED,
     HELD/SCHEDULED pending, unallocated payment preserved without deduction, overpayment recovery).
  E. Financial exposure regressions ($230,720/$219,280 historical case, Variation C late QMS 80%->100%,
     560-unit $21,280 partial-invoice price hold, over-delivery $20,600 hold, no-double-counting).
  F. Currency & UOM (USD, EUR, EUR-on-USD mismatch block, missing contract block, KGM->MT exact UOM,
     incompatible UOM block).
  G. Evidence, Rules & Repeatability (AI_PROPOSED unverified, contradictory email, open quarantine
     dependency, insufficient evidence != confirmed breach, fingerprint reuse vs new versioned runs,
     all /api/v1/assurance/* endpoints).
  H. Security, RBAC, RLS isolation, zero `set_rls_bypass`, zero auto case creation, and Migration 0004
     upgrade/downgrade round-trip.
"""
from __future__ import annotations

import ast
import hashlib
import inspect
import os
import subprocess
import sys
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

import app.modules.assurance.engine as mod_engine
import app.modules.assurance.evidence_loader as mod_loader
import app.modules.assurance.evidence_validator as mod_validator
import app.modules.assurance.financial_calculator as mod_calc
import app.modules.assurance.invoice_reconciliation as mod_inv
import app.modules.assurance.payment_reconciliation as mod_pay
import app.modules.assurance.price_reconciliation as mod_price
import app.modules.assurance.quantity_reconciliation as mod_qty
import app.modules.assurance.result_repository as mod_repo
import app.modules.assurance.rules as mod_rules
from app.core.database import clear_rls_context, set_rls_org_context
from app.models.canonical import (
    CorrelationLink,
    GoodsReceipt,
    GoodsReceiptLine,
    PaymentReference,
    PurchaseOrder,
    PurchaseOrderLine,
    QualityInspection,
    QuarantinedRecord,
    SourceSystem,
    SupplierEmailMessage,
    SupplierInvoice,
    SupplierInvoiceLine,
)
from app.models.entities import AssuranceCase, AssuranceRun, Contract, Supplier
from app.modules.assurance.financial_calculator import (
    TraceCollector,
    compute_percentage_variance,
    compute_variance_amount,
    multiply_qty_price,
    sum_decimals,
)
from app.seed import ORG_A_ID, ORG_B_ID
from tests.conftest import BACKEND_DIR, TEST_DATABASE_URL, auth_headers, run_alembic_as_admin


# ── Helpers ───────────────────────────────────────────────────────────────────


def _setup_org_a_base(
    db: Session,
    *,
    sku: str = "HM-4420-X",
    contract_unit_price: Decimal | None = Decimal("412.0000"),
    contract_currency: str = "USD",
    include_contract: bool = True,
    price_schedule_override: list[dict] | None = None,
) -> dict[str, UUID]:
    set_rls_org_context(db, ORG_A_ID)
    supplier = db.execute(
        select(Supplier).where(Supplier.organization_id == ORG_A_ID, Supplier.code == "SUP-1001")
    ).scalar_one()

    src = SourceSystem(
        organization_id=ORG_A_ID,
        system_code=f"ERP-{uuid4().hex[:6].upper()}",
        name="Test SAP S/4HANA",
        domain_type="ERP",
        vendor_type="MOCK_FIXTURE",
        integration_mode="SIMULATED",
        is_simulated=True,
    )
    db.add(src)
    db.flush()

    contract_id: UUID | None = None
    if include_contract:
        schedule = (
            price_schedule_override
            if price_schedule_override is not None
            else (
                [
                    {
                        "id": "ps-hm",
                        "skuCode": sku,
                        "description": "High-Pressure Hydraulic Valve Manifold",
                        "uom": "EA",
                        "contractedUnitPriceUsd": str(contract_unit_price),
                        "maxAllowedVariancePct": "1.50",
                    }
                ]
                if contract_unit_price is not None
                else []
            )
        )
        ctr = Contract(
            organization_id=ORG_A_ID,
            supplier_id=supplier.id,
            contract_number=f"MSA-2C3-{uuid4().hex[:6].upper()}",
            title="Test Valve Manifold Supply Agreement",
            contract_type="Master Supply Agreement",
            status="Active",
            currency=contract_currency,
            total_contract_value=Decimal("5000000.0000"),
            effective_date=date(2026, 1, 1),
            expiration_date=date(2027, 12, 31),
            contract_owner="David Chen",
            legal_reviewer="Sarah Jenkins",
            price_schedule=schedule,
        )
        db.add(ctr)
        db.flush()
        contract_id = ctr.id

    out = {"supplier_id": supplier.id, "source_system_id": src.id}
    if contract_id is not None:
        out["contract_id"] = contract_id
    db.commit()
    return out


def _add_po(
    db: Session,
    *,
    supplier_id: UUID,
    source_system_id: UUID,
    contract_id: UUID | None,
    po_number: str,
    lines: list[dict],
    currency: str = "USD",
    po_status: str = "PARTIALLY_DELIVERED",
) -> tuple[UUID, list[UUID]]:
    set_rls_org_context(db, ORG_A_ID)
    total = sum(
        (Decimal(str(l["ordered_qty"])) * Decimal(str(l["po_unit_price"])) for l in lines),
        Decimal("0.0000"),
    )
    po = PurchaseOrder(
        organization_id=ORG_A_ID,
        supplier_id=supplier_id,
        contract_id=contract_id,
        source_system_id=source_system_id,
        external_record_id=f"EXT-{po_number}-{uuid4().hex[:6]}",
        po_number=po_number,
        po_status=po_status,
        source_currency=currency,
        currency=currency,
        source_total_amount=total,
        order_date=date(2026, 12, 10),
    )
    db.add(po)
    db.flush()
    line_ids: list[UUID] = []
    for idx, l in enumerate(lines, start=1):
        oq = Decimal(str(l["ordered_qty"]))
        up = Decimal(str(l["po_unit_price"]))
        pl = PurchaseOrderLine(
            organization_id=ORG_A_ID,
            purchase_order_id=po.id,
            line_number=l.get("line_number", idx * 10),
            material_sku=l["sku"],
            material_description=l.get("description", l["sku"]),
            source_uom=l.get("uom", "EA"),
            uom=l.get("uom", "EA"),
            ordered_qty=oq,
            po_unit_price=up,
            source_line_total=oq * up,
            currency=currency,
            inspection_required=l.get("inspection_required", True),
        )
        db.add(pl)
        db.flush()
        line_ids.append(pl.id)
    po_id = po.id
    db.commit()
    return po_id, line_ids


def _add_grn(
    db: Session,
    *,
    supplier_id: UUID,
    source_system_id: UUID,
    po_id: UUID,
    po_number: str,
    grn_number: str,
    lines: list[tuple[UUID, str, Decimal, str]],  # (po_line_id, sku, received_qty, uom)
    receipt_status: str = "POSTED",
) -> tuple[UUID, list[UUID]]:
    set_rls_org_context(db, ORG_A_ID)
    grn = GoodsReceipt(
        organization_id=ORG_A_ID,
        supplier_id=supplier_id,
        purchase_order_id=po_id,
        source_system_id=source_system_id,
        external_record_id=f"EXT-{grn_number}-{uuid4().hex[:6]}",
        grn_number=grn_number,
        po_number_ref=po_number,
        receipt_date=date(2026, 12, 12),
        receipt_status=receipt_status,
        source_inspection_status="PENDING_INSPECTION",
    )
    db.add(grn)
    db.flush()
    gl_ids: list[UUID] = []
    for idx, (po_line_id, sku, qty, uom) in enumerate(lines, start=1):
        gl = GoodsReceiptLine(
            organization_id=ORG_A_ID,
            goods_receipt_id=grn.id,
            purchase_order_line_id=po_line_id,
            line_number=idx,
            material_sku=sku,
            source_uom=uom,
            uom=uom,
            received_qty=qty,
        )
        db.add(gl)
        db.flush()
        gl_ids.append(gl.id)
    grn_id = grn.id
    db.commit()
    return grn_id, gl_ids


def _add_qms(
    db: Session,
    *,
    supplier_id: UUID,
    source_system_id: UUID,
    po_id: UUID,
    grn_id: UUID,
    grn_line_id: UUID | None,
    lot_number: str,
    sku: str,
    inspected_qty: Decimal,
    accepted_qty: Decimal,
    rejected_qty: Decimal,
    disposition: str = "PASSED",
    supersedes_id: UUID | None = None,
    is_latest: bool = True,
    uom: str = "EA",
) -> UUID:
    set_rls_org_context(db, ORG_A_ID)
    if supersedes_id is not None:
        prev = db.execute(
            select(QualityInspection).where(QualityInspection.id == supersedes_id)
        ).scalar_one()
        prev.is_latest = False
        prev.disposition = "SUPERSEDED"
    q = QualityInspection(
        organization_id=ORG_A_ID,
        supplier_id=supplier_id,
        purchase_order_id=po_id,
        goods_receipt_id=grn_id,
        goods_receipt_line_id=grn_line_id,
        supersedes_inspection_id=supersedes_id,
        source_system_id=source_system_id,
        external_record_id=f"EXT-{lot_number}-{uuid4().hex[:6]}",
        inspection_lot_number=lot_number,
        material_sku=sku,
        source_uom=uom,
        uom=uom,
        inspected_qty=inspected_qty,
        accepted_qty=accepted_qty,
        rejected_qty=rejected_qty,
        inspection_date=date(2026, 12, 13),
        disposition=disposition,
        is_latest=is_latest,
    )
    db.add(q)
    db.flush()
    q_id = q.id
    db.commit()
    return q_id


def _add_invoice(
    db: Session,
    *,
    supplier_id: UUID,
    source_system_id: UUID,
    contract_id: UUID | None,
    po_id: UUID | None,
    invoice_number: str,
    subtotal: Decimal,
    tax: Decimal = Decimal("0.0000"),
    document_type: str = "INVOICE",
    currency: str = "USD",
    related_invoice_id: UUID | None = None,
    lines: list[dict] | None = None,
    duplicate_fingerprint: str | None = None,
    invoice_date: date = date(2026, 12, 14),
    source_invoice_status: str = "POSTED",
) -> UUID:
    set_rls_org_context(db, ORG_A_ID)
    sign = Decimal("-1") if document_type == "CREDIT_NOTE" else Decimal("1")
    src_sub = abs(subtotal)
    src_tax = abs(tax)
    src_tot = src_sub + src_tax
    s_sub = sign * src_sub
    s_tax = sign * src_tax
    s_tot = s_sub + s_tax
    fp = duplicate_fingerprint or hashlib.sha256(
        f"{supplier_id}|{invoice_number}|{s_tot}|{uuid4().hex}".encode()
    ).hexdigest()

    inv = SupplierInvoice(
        organization_id=ORG_A_ID,
        supplier_id=supplier_id,
        contract_id=contract_id,
        purchase_order_id=po_id,
        related_invoice_id=related_invoice_id,
        source_system_id=source_system_id,
        external_record_id=f"EXT-{invoice_number}-{uuid4().hex[:6]}",
        invoice_number=invoice_number,
        document_type=document_type,
        invoice_date=invoice_date,
        source_currency=currency,
        source_subtotal_amount=src_sub,
        source_tax_amount=src_tax,
        source_total_amount=src_tot,
        currency=currency,
        signed_subtotal_amount=s_sub,
        signed_tax_amount=s_tax,
        rounding_adjustment_amount=Decimal("0.0000"),
        signed_total_amount=s_tot,
        source_invoice_status=source_invoice_status,
        duplicate_fingerprint=fp,
    )
    db.add(inv)
    db.flush()

    for idx, l in enumerate(lines or [], start=1):
        bq = Decimal(str(l["billed_qty"]))
        bup = Decimal(str(l["billed_unit_price"]))
        l_sub = abs(Decimal(str(l.get("subtotal", bq * bup))))
        l_tax = abs(Decimal(str(l.get("tax", "0.0000"))))
        il = SupplierInvoiceLine(
            organization_id=ORG_A_ID,
            invoice_id=inv.id,
            purchase_order_line_id=l.get("po_line_id"),
            line_number=l.get("line_number", idx),
            charge_type=l.get("charge_type", "GOODS"),
            material_sku=l.get("sku"),
            description=l.get("description", "Line item"),
            billed_qty=bq,
            billed_unit_price=bup,
            source_line_subtotal=l_sub,
            source_tax_amount=l_tax,
            source_line_total=l_sub + l_tax,
            signed_line_subtotal=sign * l_sub,
            signed_tax_amount=sign * l_tax,
            signed_line_total=sign * (l_sub + l_tax),
        )
        db.add(il)
    inv_id = inv.id
    db.commit()
    return inv_id


# ═════════════════════════════════════════════════════════════════════════════
# SUITE A — DECIMAL FINANCIAL ARITHMETIC & CALCULATION TRACE
# ═════════════════════════════════════════════════════════════════════════════


def test_a_decimal_arithmetic_rounding_large_values_and_traces():
    # Exact ROUND_HALF_UP on .5 boundary without float drift
    assert multiply_qty_price(Decimal("0.1000"), Decimal("0.2000")) == Decimal("0.0200")
    assert multiply_qty_price(Decimal("1.0005"), Decimal("1.0005")) == Decimal("1.0010")
    # Large NUMERIC(18,4) manufacturing volume (500,000 units * $1,234.5678 = $617,283,900.0000)
    assert multiply_qty_price(Decimal("500000.0000"), Decimal("1234.5678")) == Decimal("617283900.0000")
    # Signed variance & negative adjustments
    assert compute_variance_amount(Decimal("450.0000"), Decimal("412.0000")) == Decimal("38.0000")
    assert compute_variance_amount(Decimal("395.0000"), Decimal("412.0000")) == Decimal("-17.0000")
    assert compute_percentage_variance(Decimal("450.0000"), Decimal("412.0000")) == Decimal("9.22")
    assert sum_decimals([Decimal("450000.0000"), Decimal("-16200.0000"), Decimal("1500.0000")]) == Decimal("435300.0000")

    tc = TraceCollector(evaluation_id="eval-unit-1", default_currency="USD")
    out = tc.record(
        formula_id="UNIT_TEST_FORMULA",
        inputs={"qty": Decimal("560"), "unitPrice": Decimal("412.0000")},
        output_amount=Decimal("230720.0000"),
    )
    assert out == Decimal("230720.0000")
    assert len(tc.entries) == 1
    assert tc.entries[0].rounding_mode == "ROUND_HALF_UP"
    assert tc.entries[0].decimal_precision == "NUMERIC(18,4)"


# ═════════════════════════════════════════════════════════════════════════════
# SUITE B & E — HISTORICAL $230,720/$219,280 REGRESSION, VARIATION C (80%->100%),
#               PARTIAL 560-UNIT INVOICE, RE-INSPECTION & OVER-DELIVERY
# ═════════════════════════════════════════════════════════════════════════════


def test_b_and_e_historical_regression_variation_c_partial_invoice_and_overdelivery(
    client: TestClient, db_session: Session
):
    auditor_hdrs = auth_headers(client, "m.klein@apex-manufacturing.com")
    base = _setup_org_a_base(db_session, sku="HM-4420-X", contract_unit_price=Decimal("412.0000"))

    # 1. Historical Regression (Variation A):
    #    PO 1,000 @ $412 = $412,000; GRN1 = 600 (560 acc, 40 rej); GRN2 = 300 (pending); Inv = $450,000
    po_id, [po_line_id] = _add_po(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        contract_id=base["contract_id"],
        po_number="PO-2026-45209",
        lines=[{"sku": "HM-4420-X", "ordered_qty": "1000.0000", "po_unit_price": "412.0000"}],
    )
    grn1_id, [gl1_id] = _add_grn(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        po_id=po_id,
        po_number="PO-2026-45209",
        grn_number="GRN-45209-1",
        lines=[(po_line_id, "HM-4420-X", Decimal("600.0000"), "EA")],
    )
    grn2_id, [gl2_id] = _add_grn(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        po_id=po_id,
        po_number="PO-2026-45209",
        grn_number="GRN-45209-2",
        lines=[(po_line_id, "HM-4420-X", Decimal("300.0000"), "EA")],
    )
    _add_qms(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        po_id=po_id,
        grn_id=grn1_id,
        grn_line_id=gl1_id,
        lot_number="LOT-45209-1",
        sku="HM-4420-X",
        inspected_qty=Decimal("600.0000"),
        accepted_qty=Decimal("560.0000"),
        rejected_qty=Decimal("40.0000"),
        disposition="INSPECTION_FAILED",
    )
    inv_full_id = _add_invoice(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        contract_id=base["contract_id"],
        po_id=po_id,
        invoice_number="INV-45209-FULL",
        subtotal=Decimal("450000.0000"),
        lines=[
            {
                "po_line_id": po_line_id,
                "sku": "HM-4420-X",
                "billed_qty": "1000.0000",
                "billed_unit_price": "450.0000",
                "subtotal": "450000.0000",
            }
        ],
    )
    clear_rls_context(db_session)

    r1 = client.post(
        f"/api/v1/assurance/evaluate/purchase-orders/{po_id}",
        headers=auditor_hdrs,
    )
    assert r1.status_code == 200, r1.text
    d1 = r1.json()["data"]
    eval_1_id = d1["evaluationId"]
    lq = d1["lineQuantities"][0]
    exp = d1["exposure"]

    # Disjoint quantity partition
    assert Decimal(lq["orderedQty"]) == Decimal("1000.0000")
    assert Decimal(lq["receivedQty"]) == Decimal("900.0000")
    assert Decimal(lq["acceptedQty"]) == Decimal("560.0000")
    assert Decimal(lq["rejectedQty"]) == Decimal("40.0000")
    assert Decimal(lq["qualityPendingQty"]) == Decimal("300.0000")
    assert Decimal(lq["undeliveredQty"]) == Decimal("100.0000")
    assert Decimal(lq["overDeliveredQty"]) == Decimal("0.0000")

    # Exact disjoint financial exposure breakdown (zero double counting)
    assert Decimal(exp["supportedPayable"]) == Decimal("230720.0000")
    assert Decimal(exp["priceVarianceHold"]) == Decimal("38000.0000")
    assert Decimal(exp["qualityPendingHold"]) == Decimal("123600.0000")
    assert Decimal(exp["qualityRejectionHold"]) == Decimal("16480.0000")
    assert Decimal(exp["undeliveredQuantityHold"]) == Decimal("41200.0000")
    assert Decimal(exp["totalRecommendedHold"]) == Decimal("219280.0000")
    assert Decimal(exp["supportedPayable"]) + Decimal(exp["totalRecommendedHold"]) == Decimal("450000.0000")
    assert Decimal(d1["evidenceCompletenessPct"]) == Decimal("80.00")
    assert d1["overallOutcome"] == "POTENTIAL_DISCREPANCY"

    # 2. Repeatability check: identical evidence + same rule version reuses persisted run!
    r1_repeat = client.post(
        f"/api/v1/assurance/evaluate/purchase-orders/{po_id}",
        headers=auditor_hdrs,
    )
    assert r1_repeat.status_code == 200
    assert r1_repeat.json()["data"]["reusedExistingRun"] is True
    assert r1_repeat.json()["data"]["evaluationId"] == eval_1_id

    # 3. Variation C: GRN #2 inspected AFTER initial evaluation -> creates NEW traceable run,
    #    transitions payable $230,720 -> $346,080 (560 + 280 = 840 * $412) & completeness 80% -> 100%!
    _add_qms(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        po_id=po_id,
        grn_id=grn2_id,
        grn_line_id=gl2_id,
        lot_number="LOT-45209-2",
        sku="HM-4420-X",
        inspected_qty=Decimal("300.0000"),
        accepted_qty=Decimal("280.0000"),
        rejected_qty=Decimal("20.0000"),
        disposition="INSPECTION_FAILED",
    )
    clear_rls_context(db_session)

    r_var_c = client.post(
        f"/api/v1/assurance/evaluate/purchase-orders/{po_id}",
        headers=auditor_hdrs,
    )
    assert r_var_c.status_code == 200
    dc = r_var_c.json()["data"]
    assert dc["reusedExistingRun"] is False
    assert dc["evaluationId"] != eval_1_id  # Preserves historical evaluation #1!
    assert Decimal(dc["exposure"]["supportedPayable"]) == Decimal("346080.0000")
    assert Decimal(dc["exposure"]["totalRecommendedHold"]) == Decimal("103920.0000")
    assert Decimal(dc["exposure"]["qualityPendingHold"]) == Decimal("0.0000")
    assert Decimal(dc["exposure"]["qualityRejectionHold"]) == Decimal("24720.0000")
    assert Decimal(dc["evidenceCompletenessPct"]) == Decimal("100.00")

    # 4. Partial-invoice regression (560 units billed @ $450 = $252,000; accepted 560, pending 300, rej 40, undeliv 100):
    #    Expected: Payable = $230,720, Price Variance Hold = $21,280, ALL other holds = $0!
    po2_id, [po2_line_id] = _add_po(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        contract_id=base["contract_id"],
        po_number="PO-2026-PART560",
        lines=[{"sku": "HM-4420-X", "ordered_qty": "1000.0000", "po_unit_price": "412.0000"}],
    )
    g2_1, [gl2_1] = _add_grn(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        po_id=po2_id,
        po_number="PO-2026-PART560",
        grn_number="GRN-PART-1",
        lines=[(po2_line_id, "HM-4420-X", Decimal("600.0000"), "EA")],
    )
    _add_grn(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        po_id=po2_id,
        po_number="PO-2026-PART560",
        grn_number="GRN-PART-2",
        lines=[(po2_line_id, "HM-4420-X", Decimal("300.0000"), "EA")],
    )
    _add_qms(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        po_id=po2_id,
        grn_id=g2_1,
        grn_line_id=gl2_1,
        lot_number="LOT-PART-1",
        sku="HM-4420-X",
        inspected_qty=Decimal("600.0000"),
        accepted_qty=Decimal("560.0000"),
        rejected_qty=Decimal("40.0000"),
        disposition="INSPECTION_FAILED",
    )
    inv_part_id = _add_invoice(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        contract_id=base["contract_id"],
        po_id=po2_id,
        invoice_number="INV-PART-560",
        subtotal=Decimal("252000.0000"),
        lines=[
            {
                "po_line_id": po2_line_id,
                "sku": "HM-4420-X",
                "billed_qty": "560.0000",
                "billed_unit_price": "450.0000",
                "subtotal": "252000.0000",
            }
        ],
    )
    clear_rls_context(db_session)

    r_part = client.post(
        f"/api/v1/assurance/evaluate/invoices/{inv_part_id}",
        headers=auditor_hdrs,
    )
    assert r_part.status_code == 200, r_part.text
    ep = r_part.json()["data"]["exposure"]
    assert Decimal(ep["supportedPayable"]) == Decimal("230720.0000")
    assert Decimal(ep["priceVarianceHold"]) == Decimal("21280.0000")
    assert Decimal(ep["qualityPendingHold"]) == Decimal("0.0000")
    assert Decimal(ep["qualityRejectionHold"]) == Decimal("0.0000")
    assert Decimal(ep["undeliveredQuantityHold"]) == Decimal("0.0000")
    assert Decimal(ep["totalRecommendedHold"]) == Decimal("21280.0000")
    assert Decimal(ep["supportedPayable"]) + Decimal(ep["totalRecommendedHold"]) == Decimal("252000.0000")

    # 5. Over-delivery + Re-inspection supersession:
    #    PO 1,000 @ $412; GRN 1,050; QMS lot 1 (1000 acc, 50 rej) SUPERSEDED by lot 2 (1050 acc, 0 rej);
    #    Invoice 1,050 @ $412 = $432,600 -> Payable capped at $412,000, overDeliveryHold = $20,600!
    po3_id, [po3_line_id] = _add_po(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        contract_id=base["contract_id"],
        po_number="PO-2026-OVER1050",
        lines=[{"sku": "HM-4420-X", "ordered_qty": "1000.0000", "po_unit_price": "412.0000"}],
    )
    g3_id, [gl3_id] = _add_grn(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        po_id=po3_id,
        po_number="PO-2026-OVER1050",
        grn_number="GRN-OVER-1",
        lines=[(po3_line_id, "HM-4420-X", Decimal("1050.0000"), "EA")],
    )
    lot3_old = _add_qms(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        po_id=po3_id,
        grn_id=g3_id,
        grn_line_id=gl3_id,
        lot_number="LOT-OVER-1",
        sku="HM-4420-X",
        inspected_qty=Decimal("1050.0000"),
        accepted_qty=Decimal("1000.0000"),
        rejected_qty=Decimal("50.0000"),
        disposition="INSPECTION_FAILED",
    )
    _add_qms(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        po_id=po3_id,
        grn_id=g3_id,
        grn_line_id=gl3_id,
        lot_number="LOT-OVER-2-RE",
        sku="HM-4420-X",
        inspected_qty=Decimal("1050.0000"),
        accepted_qty=Decimal("1050.0000"),
        rejected_qty=Decimal("0.0000"),
        disposition="PASSED",
        supersedes_id=lot3_old,
    )
    _add_invoice(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        contract_id=base["contract_id"],
        po_id=po3_id,
        invoice_number="INV-OVER-1050",
        subtotal=Decimal("432600.0000"),
        lines=[
            {
                "po_line_id": po3_line_id,
                "sku": "HM-4420-X",
                "billed_qty": "1050.0000",
                "billed_unit_price": "412.0000",
                "subtotal": "432600.0000",
            }
        ],
    )
    clear_rls_context(db_session)

    r_over = client.post(
        f"/api/v1/assurance/evaluate/purchase-orders/{po3_id}",
        headers=auditor_hdrs,
    )
    assert r_over.status_code == 200
    do = r_over.json()["data"]
    assert Decimal(do["lineQuantities"][0]["acceptedQty"]) == Decimal("1000.0000")
    assert Decimal(do["lineQuantities"][0]["overDeliveredQty"]) == Decimal("50.0000")
    assert do["lineQuantities"][0]["supersededInspectionCount"] == 1
    assert Decimal(do["exposure"]["supportedPayable"]) == Decimal("412000.0000")
    assert Decimal(do["exposure"]["overDeliveryHold"]) == Decimal("20600.0000")
    assert Decimal(do["exposure"]["totalRecommendedHold"]) == Decimal("20600.0000")


# ═════════════════════════════════════════════════════════════════════════════
# SUITE C & D — MULTI-INVOICE, DUPLICATES, CREDIT/DEBIT NOTES, PAYMENTS & RECOVERY
# ═════════════════════════════════════════════════════════════════════════════


def test_c_and_d_multi_invoice_duplicates_memos_and_payment_reconciliation(
    client: TestClient, db_session: Session
):
    fin_hdrs = auth_headers(client, "r.sterling@apex-manufacturing.com")
    base = _setup_org_a_base(db_session, sku="SKU-MULTI-1", contract_unit_price=Decimal("100.0000"))

    po_id, [po_line_id] = _add_po(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        contract_id=base["contract_id"],
        po_number="PO-2026-MULTI",
        lines=[{"sku": "SKU-MULTI-1", "ordered_qty": "100.0000", "po_unit_price": "100.0000"}],
    )
    g_id, [gl_id] = _add_grn(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        po_id=po_id,
        po_number="PO-2026-MULTI",
        grn_number="GRN-MULTI-1",
        lines=[(po_line_id, "SKU-MULTI-1", Decimal("60.0000"), "EA")],
    )
    _add_qms(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        po_id=po_id,
        grn_id=g_id,
        grn_line_id=gl_id,
        lot_number="LOT-MULTI-1",
        sku="SKU-MULTI-1",
        inspected_qty=Decimal("60.0000"),
        accepted_qty=Decimal("60.0000"),
        rejected_qty=Decimal("0.0000"),
        disposition="PASSED",
    )

    # Invoice 1 bills 50 units @ $100 ($5,000) -> supported payable $5,000 (consumes 50 of 60 accepted!)
    dup_fp = hashlib.sha256(b"dup-multi-invoice-fp").hexdigest()
    inv1_id = _add_invoice(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        contract_id=base["contract_id"],
        po_id=po_id,
        invoice_number="INV-MULTI-01",
        subtotal=Decimal("5000.0000"),
        tax=Decimal("400.0000"),
        duplicate_fingerprint=dup_fp,
        invoice_date=date(2026, 12, 14),
        lines=[{"po_line_id": po_line_id, "sku": "SKU-MULTI-1", "billed_qty": "50.0000", "billed_unit_price": "100.0000"}],
    )
    # Invoice 2 (DUPLICATE of Invoice 1!) -> $5,000 isolated in duplicateInvoiceExposure
    _add_invoice(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        contract_id=base["contract_id"],
        po_id=po_id,
        invoice_number="INV-MULTI-01",
        subtotal=Decimal("5000.0000"),
        tax=Decimal("400.0000"),
        duplicate_fingerprint=dup_fp,
        invoice_date=date(2026, 12, 15),
        lines=[{"po_line_id": po_line_id, "sku": "SKU-MULTI-1", "billed_qty": "50.0000", "billed_unit_price": "100.0000"}],
    )
    # Invoice 3 bills 30 units @ $100 ($3,000) -> only 10 accepted left ($1,000 payable), 20 undelivered ($2,000 hold)!
    inv3_id = _add_invoice(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        contract_id=base["contract_id"],
        po_id=po_id,
        invoice_number="INV-MULTI-03",
        subtotal=Decimal("3000.0000"),
        invoice_date=date(2026, 12, 16),
        lines=[{"po_line_id": po_line_id, "sku": "SKU-MULTI-1", "billed_qty": "30.0000", "billed_unit_price": "100.0000"}],
    )
    # Credit Note -$500 against inv3 (reduces undelivered hold $2,000 -> $1,500)
    _add_invoice(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        contract_id=base["contract_id"],
        po_id=po_id,
        invoice_number="CN-MULTI-01",
        document_type="CREDIT_NOTE",
        related_invoice_id=inv3_id,
        subtotal=Decimal("500.0000"),
        invoice_date=date(2026, 12, 17),
    )
    # Debit Note +$200 against inv3 -> held in otherUnresolvedExposure
    _add_invoice(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        contract_id=base["contract_id"],
        po_id=po_id,
        invoice_number="DN-MULTI-01",
        document_type="DEBIT_NOTE",
        related_invoice_id=inv3_id,
        subtotal=Decimal("200.0000"),
        invoice_date=date(2026, 12, 17),
    )

    # Payments:
    # - Confirmed PAID $7,000 on inv1 (exceeds total supported payable $6,000 -> $1,000 potential recovery!)
    # - Duplicate payment ref PAY-CONF-1 ($7,000) -> NOT double-subtracted!
    # - HELD payment $1,000 -> NOT counted as settled!
    # - REVERSED payment $500 -> excluded!
    # - Unallocated supplier payment (invoice_id=None) $2,500 -> preserved, NOT subtracted!
    set_rls_org_context(db_session, ORG_A_ID)
    db_session.add_all(
        [
            PaymentReference(
                organization_id=ORG_A_ID,
                supplier_id=base["supplier_id"],
                invoice_id=inv1_id,
                source_system_id=base["source_system_id"],
                external_record_id="EXT-PAY-1",
                payment_ref="PAY-CONF-1",
                paid_amount=Decimal("7000.0000"),
                payment_status="PAID",
            ),
            PaymentReference(
                organization_id=ORG_A_ID,
                supplier_id=base["supplier_id"],
                invoice_id=inv1_id,
                source_system_id=base["source_system_id"],
                external_record_id="EXT-PAY-1-DUP",
                payment_ref="PAY-CONF-1",
                paid_amount=Decimal("7000.0000"),
                payment_status="PAID",
            ),
            PaymentReference(
                organization_id=ORG_A_ID,
                supplier_id=base["supplier_id"],
                invoice_id=inv3_id,
                source_system_id=base["source_system_id"],
                external_record_id="EXT-PAY-HELD",
                payment_ref="PAY-HELD-1",
                paid_amount=Decimal("1000.0000"),
                payment_status="HELD",
            ),
            PaymentReference(
                organization_id=ORG_A_ID,
                supplier_id=base["supplier_id"],
                invoice_id=inv1_id,
                source_system_id=base["source_system_id"],
                external_record_id="EXT-PAY-REV",
                payment_ref="PAY-REV-1",
                paid_amount=Decimal("500.0000"),
                payment_status="REVERSED",
            ),
            PaymentReference(
                organization_id=ORG_A_ID,
                supplier_id=base["supplier_id"],
                invoice_id=None,
                source_system_id=base["source_system_id"],
                external_record_id="EXT-PAY-UNALLOC",
                payment_ref="PAY-UNALLOC-1",
                paid_amount=Decimal("2500.0000"),
                payment_status="PAID",
            ),
        ]
    )
    db_session.commit()
    clear_rls_context(db_session)

    r = client.post(
        f"/api/v1/assurance/evaluate/purchase-orders/{po_id}/invoices",
        headers=fin_hdrs,
    )
    assert r.status_code == 200, r.text
    po_eval = r.json()["data"]["purchaseOrderEvaluation"]
    exp = po_eval["exposure"]
    pay = po_eval["paymentReconciliation"]

    # Running capacities: 60 accepted total -> $6,000 payable (50 from inv1 + 10 from inv3)
    assert Decimal(exp["supportedPayable"]) == Decimal("6000.0000")
    assert Decimal(exp["duplicateInvoiceExposure"]) == Decimal("5000.0000")
    assert Decimal(exp["undeliveredQuantityHold"]) == Decimal("1500.0000")  # $2,000 - $500 credit note
    assert Decimal(exp["creditNoteAdjustments"]) == Decimal("-500.0000")
    assert Decimal(exp["debitNoteAdjustments"]) == Decimal("200.0000")
    assert Decimal(exp["otherUnresolvedExposure"]) == Decimal("200.0000")
    assert Decimal(exp["invoicedTaxAmount"]) == Decimal("800.0000")  # Separated from base goods!

    # Payment reconciliation invariants
    assert Decimal(pay["confirmedPaidAmount"]) == Decimal("7000.0000")
    assert Decimal(pay["duplicatePaymentAmount"]) == Decimal("7000.0000")
    assert Decimal(pay["pendingPaymentAmount"]) == Decimal("1000.0000")
    assert Decimal(pay["reversedOrCancelledAmount"]) == Decimal("500.0000")
    assert Decimal(pay["unallocatedPaymentAmount"]) == Decimal("2500.0000")
    assert Decimal(pay["remainingPayable"]) == Decimal("0.0000")
    assert Decimal(pay["potentialRecoveryAmount"]) == Decimal("1000.0000")  # $7,000 paid - $6,000 supported!


# ═════════════════════════════════════════════════════════════════════════════
# SUITE F & G — CURRENCY MISMATCH, MISSING CONTRACT, UOM, AMBIGUOUS LINEAGE,
#               AI_PROPOSED UNVERIFIED, QUARANTINE & ALL READ ENDPOINTS
# ═════════════════════════════════════════════════════════════════════════════


def test_f_and_g_currency_contract_uom_ai_correlation_quarantine_and_endpoints(
    client: TestClient, db_session: Session
):
    vp_hdrs = auth_headers(client, "c.alvarez@apex-manufacturing.com")

    # 1. EUR invoice on USD contract -> payable blocked to $0, NO auto-FX conversion!
    base = _setup_org_a_base(db_session, sku="FX-PART-1", contract_unit_price=Decimal("100.0000"), contract_currency="USD")
    po_fx_id, [po_fx_line] = _add_po(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        contract_id=base["contract_id"],
        po_number="PO-2026-FX-EUR",
        lines=[{"sku": "FX-PART-1", "ordered_qty": "10.0000", "po_unit_price": "100.0000"}],
    )
    g_fx, [gl_fx] = _add_grn(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        po_id=po_fx_id,
        po_number="PO-2026-FX-EUR",
        grn_number="GRN-FX-1",
        lines=[(po_fx_line, "FX-PART-1", Decimal("10.0000"), "EA")],
    )
    _add_qms(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        po_id=po_fx_id,
        grn_id=g_fx,
        grn_line_id=gl_fx,
        lot_number="LOT-FX-1",
        sku="FX-PART-1",
        inspected_qty=Decimal("10.0000"),
        accepted_qty=Decimal("10.0000"),
        rejected_qty=Decimal("0.0000"),
    )
    inv_eur_id = _add_invoice(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        contract_id=base["contract_id"],
        po_id=po_fx_id,
        invoice_number="INV-EUR-FX-01",
        currency="EUR",
        subtotal=Decimal("1000.0000"),
        lines=[{"po_line_id": po_fx_line, "sku": "FX-PART-1", "billed_qty": "10.0000", "billed_unit_price": "100.0000"}],
    )

    # Also add an UNVERIFIED AI_PROPOSED correlation link, contradictory email, and open quarantine record
    set_rls_org_context(db_session, ORG_A_ID)
    em = SupplierEmailMessage(
        organization_id=ORG_A_ID,
        supplier_id=base["supplier_id"],
        contract_id=base["contract_id"],
        purchase_order_id=po_fx_id,
        source_system_id=base["source_system_id"],
        external_record_id="<fx-contradict@supplier.example>",
        email_code="EMAIL-FX-01",
        external_thread_id="THR-FX-1",
        sender_address="sales@supplier.example",
        subject="Demanding EUR settlement",
        sent_at=datetime.now(timezone.utc),
        evidence_relation="CONTRADICTS_CONTRACT",
    )
    db_session.add(em)
    db_session.flush()
    db_session.add(
        CorrelationLink(
            organization_id=ORG_A_ID,
            anchor_po_id=po_fx_id,
            anchor_contract_id=base["contract_id"],
            from_entity_type="EMAIL_MESSAGE",
            from_entity_id=em.id,
            to_entity_type="PURCHASE_ORDER",
            to_entity_id=po_fx_id,
            relationship_type="REFERENCES",
            match_method="AI_PROPOSED",
            confidence_score=Decimal("0.8800"),
            verification_status="UNVERIFIED",
        )
    )
    db_session.add(
        QuarantinedRecord(
            organization_id=ORG_A_ID,
            source_system_id=base["source_system_id"],
            source_entity_type="GOODS_RECEIPT",
            external_record_id="GRN-QUAR-99",
            quarantine_reason_code="MISSING_PARENT",
            reason_detail="Pending replay",
            raw_payload={"poNumber": "PO-2026-FX-EUR"},
            resolution_status="OPEN",
        )
    )
    db_session.commit()
    clear_rls_context(db_session)

    r_fx = client.post(
        f"/api/v1/assurance/evaluate/purchase-orders/{po_fx_id}",
        headers=vp_hdrs,
    )
    assert r_fx.status_code == 200, r_fx.text
    fx_data = r_fx.json()["data"]
    eval_fx_id = fx_data["evaluationId"]
    assert Decimal(fx_data["exposure"]["supportedPayable"]) == Decimal("0.0000")
    assert Decimal(fx_data["exposure"]["totalRecommendedHold"]) == Decimal("1000.0000")
    assert fx_data["overallOutcome"] == "REVIEW_REQUIRED"

    rule_map = {r["ruleId"]: r for r in fx_data["ruleResults"]}
    assert rule_map["RULE-INV-FX-MISMATCH-02"]["status"] == "REVIEW_REQUIRED"
    assert rule_map["RULE-EVID-UNVERIFIED-AI-LINK-03"]["status"] == "REVIEW_REQUIRED"
    assert rule_map["RULE-EVID-CONTRADICTORY-04"]["status"] == "WARNING"
    assert rule_map["RULE-EVID-QUARANTINED-SRC-05"]["status"] == "INSUFFICIENT_EVIDENCE"
    assert rule_map["RULE-EVID-QUARANTINED-SRC-05"]["findingCategory"] == "INTEGRATION_FAILURE"

    # Verify all read sub-endpoints return consistent structured data
    assert client.get("/api/v1/assurance/rules", headers=vp_hdrs).status_code == 200
    assert len(client.get("/api/v1/assurance/evaluations", headers=vp_hdrs).json()["data"]) >= 1
    assert client.get(f"/api/v1/assurance/evaluations/{eval_fx_id}", headers=vp_hdrs).status_code == 200
    assert client.get(f"/api/v1/assurance/evaluations/{eval_fx_id}/lines", headers=vp_hdrs).status_code == 200
    assert client.get(f"/api/v1/assurance/evaluations/{eval_fx_id}/exposure", headers=vp_hdrs).status_code == 200
    assert len(client.get(f"/api/v1/assurance/evaluations/{eval_fx_id}/trace", headers=vp_hdrs).json()["data"]["calculationTrace"]) >= 1
    assert len(client.get(f"/api/v1/assurance/evaluations/{eval_fx_id}/rules", headers=vp_hdrs).json()["data"]) == 20
    assert len(client.get(f"/api/v1/assurance/evaluations/{eval_fx_id}/unresolved", headers=vp_hdrs).json()["data"]["unresolvedConditions"]) >= 3

    # 2. Missing Governing Contract (contract_id IS NULL persisted cleanly via Migration 0004!)
    base_noctr = _setup_org_a_base(db_session, include_contract=False)
    po_nc_id, [po_nc_line] = _add_po(
        db_session,
        supplier_id=base_noctr["supplier_id"],
        source_system_id=base_noctr["source_system_id"],
        contract_id=None,
        po_number="PO-2026-NOCONTRACT",
        lines=[{"sku": "NOCTR-1", "ordered_qty": "10.0000", "po_unit_price": "50.0000"}],
    )
    g_nc, [gl_nc] = _add_grn(
        db_session,
        supplier_id=base_noctr["supplier_id"],
        source_system_id=base_noctr["source_system_id"],
        po_id=po_nc_id,
        po_number="PO-2026-NOCONTRACT",
        grn_number="GRN-NC-1",
        lines=[(po_nc_line, "NOCTR-1", Decimal("10.0000"), "EA")],
    )
    _add_qms(
        db_session,
        supplier_id=base_noctr["supplier_id"],
        source_system_id=base_noctr["source_system_id"],
        po_id=po_nc_id,
        grn_id=g_nc,
        grn_line_id=gl_nc,
        lot_number="LOT-NC-1",
        sku="NOCTR-1",
        inspected_qty=Decimal("10.0000"),
        accepted_qty=Decimal("10.0000"),
        rejected_qty=Decimal("0.0000"),
    )
    _add_invoice(
        db_session,
        supplier_id=base_noctr["supplier_id"],
        source_system_id=base_noctr["source_system_id"],
        contract_id=None,
        po_id=po_nc_id,
        invoice_number="INV-NC-1",
        subtotal=Decimal("500.0000"),
        lines=[{"po_line_id": po_nc_line, "sku": "NOCTR-1", "billed_qty": "10.0000", "billed_unit_price": "50.0000"}],
    )
    clear_rls_context(db_session)

    r_nc = client.post(
        f"/api/v1/assurance/evaluate/purchase-orders/{po_nc_id}",
        headers=vp_hdrs,
    )
    assert r_nc.status_code == 200, r_nc.text
    nc_data = r_nc.json()["data"]
    assert nc_data["contractId"] is None
    assert Decimal(nc_data["exposure"]["supportedPayable"]) == Decimal("0.0000")
    assert Decimal(nc_data["exposure"]["totalRecommendedHold"]) == Decimal("500.0000")
    assert any(c["code"] == "COND-NO-CONTRACT" for c in nc_data["unresolvedConditions"])

    # 3. Exact UOM conversion (KG GRN against MT PO line) AND incompatible UOM blocking (BOX vs EA)
    po_uom_id, [po_mt_line, po_ea_line] = _add_po(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        contract_id=base["contract_id"],
        po_number="PO-2026-UOM",
        lines=[
            {"sku": "STEEL-MT", "ordered_qty": "1.0000", "po_unit_price": "1000.0000", "uom": "MT"},
            {"sku": "BOLT-EA", "ordered_qty": "100.0000", "po_unit_price": "2.0000", "uom": "EA"},
        ],
    )
    g_uom, [gl_kg, gl_box] = _add_grn(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        po_id=po_uom_id,
        po_number="PO-2026-UOM",
        grn_number="GRN-UOM-1",
        lines=[
            (po_mt_line, "STEEL-MT", Decimal("500.0000"), "KG"),  # Exact metric -> 0.5000 MT!
            (po_ea_line, "BOLT-EA", Decimal("5.0000"), "BOX"),   # Unconvertible -> COND-UOM-MISMATCH!
        ],
    )
    _add_qms(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        po_id=po_uom_id,
        grn_id=g_uom,
        grn_line_id=gl_kg,
        lot_number="LOT-KG-1",
        sku="STEEL-MT",
        inspected_qty=Decimal("500.0000"),
        accepted_qty=Decimal("500.0000"),
        rejected_qty=Decimal("0.0000"),
        uom="KG",
    )
    clear_rls_context(db_session)

    r_uom = client.post(
        f"/api/v1/assurance/evaluate/purchase-orders/{po_uom_id}",
        headers=vp_hdrs,
    )
    assert r_uom.status_code == 200
    uom_data = r_uom.json()["data"]
    assert Decimal(uom_data["lineQuantities"][0]["acceptedQty"]) == Decimal("0.5000")  # 500 KG = 0.5000 MT!
    assert uom_data["lineQuantities"][1]["uomMismatchDetected"] is True
    assert any(c["code"] == "COND-UOM-MISMATCH" for c in uom_data["unresolvedConditions"])

    # 4. Open PO with no GRN and no Invoice -> INSUFFICIENT_EVIDENCE (never confirmed non-compliance!)
    po_open_id, _ = _add_po(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        contract_id=base["contract_id"],
        po_number="PO-2026-OPEN-ONLY",
        po_status="OPEN",
        lines=[{"sku": "FX-PART-1", "ordered_qty": "50.0000", "po_unit_price": "100.0000"}],
    )
    clear_rls_context(db_session)
    r_open = client.post(
        f"/api/v1/assurance/evaluate/purchase-orders/{po_open_id}",
        headers=vp_hdrs,
    )
    assert r_open.status_code == 200
    assert r_open.json()["data"]["overallOutcome"] == "INSUFFICIENT_EVIDENCE"
    assert Decimal(r_open.json()["data"]["evidenceCompletenessPct"]) == Decimal("40.00")


# ═════════════════════════════════════════════════════════════════════════════
# SUITE H — SECURITY, RBAC, RLS ISOLATION, ZERO SIDE EFFECTS & MIGRATION 0004
# ═════════════════════════════════════════════════════════════════════════════


def test_h_security_rbac_rls_no_bypass_no_auto_case_and_migration_0004(
    client: TestClient, db_session: Session, pg_engine
):
    # 1. Static AST check: ZERO imports or calls to set_rls_bypass in any assurance engine module
    for mod in (
        mod_loader,
        mod_validator,
        mod_calc,
        mod_qty,
        mod_price,
        mod_inv,
        mod_pay,
        mod_rules,
        mod_repo,
        mod_engine,
    ):
        tree = ast.parse(inspect.getsource(mod))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                imported = [alias.name for alias in node.names]
                assert "set_rls_bypass" not in imported, f"{mod.__name__} must never import set_rls_bypass!"
            elif isinstance(node, ast.Name):
                assert node.id != "set_rls_bypass", f"{mod.__name__} must never reference set_rls_bypass!"
            elif isinstance(node, ast.Attribute):
                assert node.attr != "set_rls_bypass", f"{mod.__name__} must never call set_rls_bypass!"

    org_admin_hdrs = auth_headers(client, "s.lindholm@apex-manufacturing.com")  # lacks investigation:run_on_demand
    auditor_hdrs = auth_headers(client, "m.klein@apex-manufacturing.com")       # has investigation:run_on_demand
    org_b_hdrs = auth_headers(client, "e.vance@apex-aerospace.com")             # Tenant B

    base = _setup_org_a_base(db_session)
    po_id, _ = _add_po(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        contract_id=base["contract_id"],
        po_number="PO-2026-SEC-01",
        lines=[{"sku": "HM-4420-X", "ordered_qty": "10.0000", "po_unit_price": "412.0000"}],
    )

    set_rls_org_context(db_session, ORG_A_ID)
    cases_before = int(db_session.execute(select(func.count(AssuranceCase.id))).scalar_one())
    clear_rls_context(db_session)

    # 2. RBAC blocks ORG_ADMIN from running evaluations -> 403 FORBIDDEN_RBAC
    r_forbid = client.post(
        f"/api/v1/assurance/evaluate/purchase-orders/{po_id}",
        headers=org_admin_hdrs,
    )
    assert r_forbid.status_code == 403
    assert r_forbid.json()["code"] == "FORBIDDEN_RBAC"

    # 3. Authorized auditor runs evaluation -> 200 OK; zero automatic AssuranceCase creation!
    r_ok = client.post(
        f"/api/v1/assurance/evaluate/purchase-orders/{po_id}",
        headers=auditor_hdrs,
    )
    assert r_ok.status_code == 200
    eval_id = r_ok.json()["data"]["evaluationId"]

    set_rls_org_context(db_session, ORG_A_ID)
    cases_after = int(db_session.execute(select(func.count(AssuranceCase.id))).scalar_one())
    assert cases_after == cases_before
    clear_rls_context(db_session)

    # 4. Cross-tenant RLS isolation: Org B cannot evaluate Org A PO or read Org A evaluation
    r_b_eval = client.post(
        f"/api/v1/assurance/evaluate/purchase-orders/{po_id}",
        headers=org_b_hdrs,
    )
    assert r_b_eval.status_code == 404
    assert r_b_eval.json()["code"] == "PURCHASE_ORDER_NOT_FOUND"

    r_b_get = client.get(f"/api/v1/assurance/evaluations/{eval_id}", headers=org_b_hdrs)
    assert r_b_get.status_code == 404
    assert r_b_get.json()["code"] == "ASSURANCE_EVALUATION_NOT_FOUND"
    assert client.get("/api/v1/assurance/evaluations", headers=org_b_hdrs).json()["data"] == []

    # Release db_session's open READ transaction before external Alembic DDL acquires ACCESS EXCLUSIVE lock
    db_session.rollback()

    # 5. Isolated test-DB Alembic Migration 0004 downgrade -> upgrade round-trip
    down = run_alembic_as_admin("downgrade", "0003_integration_runtime")
    assert down.returncode == 0, f"Downgrade 0004->0003 failed:\n{down.stdout}\n{down.stderr}"

    with pg_engine.connect() as conn:
        cols_down = {
            r[0]
            for r in conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = 'public' AND table_name = 'assurance_runs'"
                )
            ).all()
        }
        assert "evidence_fingerprint" not in cols_down
        assert "result_payload" not in cols_down

    up = run_alembic_as_admin("upgrade", "head")
    assert up.returncode == 0, f"Upgrade 0003->0004 failed:\n{up.stdout}\n{up.stderr}"

    with pg_engine.connect() as conn:
        cols_up = {
            r[0]
            for r in conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = 'public' AND table_name = 'assurance_runs'"
                )
            ).all()
        }
        assert "evidence_fingerprint" in cols_up
        assert "result_payload" in cols_up
        assert "purchase_order_id" in cols_up


def test_i_ambiguous_inspection_lineage_conflicting_prices_and_unresolved_allocation(
    client: TestClient, db_session: Session
):
    auditor_hdrs = auth_headers(client, "m.klein@apex-manufacturing.com")

    # 1. Ambiguous overlapping active QMS inspections (no supersedes_inspection_id) -> classified pending, NEVER double counted!
    base = _setup_org_a_base(db_session, sku="AMB-LOT-1", contract_unit_price=Decimal("100.0000"))
    po_amb_id, [po_amb_line] = _add_po(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        contract_id=base["contract_id"],
        po_number="PO-2026-AMB-QMS",
        lines=[{"sku": "AMB-LOT-1", "ordered_qty": "100.0000", "po_unit_price": "100.0000"}],
    )
    g_amb, [gl_amb] = _add_grn(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        po_id=po_amb_id,
        po_number="PO-2026-AMB-QMS",
        grn_number="GRN-AMB-1",
        lines=[(po_amb_line, "AMB-LOT-1", Decimal("100.0000"), "EA")],
    )
    # Two active (is_latest=True) lots each inspecting 100 units without supersession link!
    _add_qms(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        po_id=po_amb_id,
        grn_id=g_amb,
        grn_line_id=gl_amb,
        lot_number="LOT-AMB-A",
        sku="AMB-LOT-1",
        inspected_qty=Decimal("100.0000"),
        accepted_qty=Decimal("90.0000"),
        rejected_qty=Decimal("10.0000"),
    )
    _add_qms(
        db_session,
        supplier_id=base["supplier_id"],
        source_system_id=base["source_system_id"],
        po_id=po_amb_id,
        grn_id=g_amb,
        grn_line_id=gl_amb,
        lot_number="LOT-AMB-B",
        sku="AMB-LOT-1",
        inspected_qty=Decimal("100.0000"),
        accepted_qty=Decimal("100.0000"),
        rejected_qty=Decimal("0.0000"),
    )
    clear_rls_context(db_session)

    r_amb = client.post(
        f"/api/v1/assurance/evaluate/purchase-orders/{po_amb_id}",
        headers=auditor_hdrs,
    )
    assert r_amb.status_code == 200
    d_amb = r_amb.json()["data"]
    assert d_amb["lineQuantities"][0]["ambiguousInspectionLineage"] is True
    assert Decimal(d_amb["lineQuantities"][0]["acceptedQty"]) == Decimal("0.0000")
    assert Decimal(d_amb["lineQuantities"][0]["qualityPendingQty"]) == Decimal("100.0000")
    assert any(c["code"] == "COND-AMBIGUOUS-INSPECTION-LINEAGE" for c in d_amb["unresolvedConditions"])

    # 2. Conflicting contract prices & PO-vs-Contract rate drift & missing contract price fallback
    base_conf = _setup_org_a_base(
        db_session,
        price_schedule_override=[
            {"skuCode": "CONF-SKU", "contractedUnitPriceUsd": "100.00"},
            {"skuCode": "CONF-SKU", "contractedUnitPriceUsd": "120.00"},
            {"skuCode": "DRIFT-SKU", "contractedUnitPriceUsd": "100.00", "maxAllowedVariancePct": "1.50"},
        ],
    )
    po_pr_id, _ = _add_po(
        db_session,
        supplier_id=base_conf["supplier_id"],
        source_system_id=base_conf["source_system_id"],
        contract_id=base_conf["contract_id"],
        po_number="PO-2026-PRICE-EDGE",
        lines=[
            {"sku": "CONF-SKU", "ordered_qty": "10.0000", "po_unit_price": "100.0000"},
            {"sku": "DRIFT-SKU", "ordered_qty": "10.0000", "po_unit_price": "115.0000"},
            {"sku": "UNLISTED-SKU", "ordered_qty": "10.0000", "po_unit_price": "80.0000"},
        ],
    )
    # Header-only invoice against 3-line PO -> UNRESOLVED_ALLOCATION!
    _add_invoice(
        db_session,
        supplier_id=base_conf["supplier_id"],
        source_system_id=base_conf["source_system_id"],
        contract_id=base_conf["contract_id"],
        po_id=po_pr_id,
        invoice_number="INV-HDR-MULTI",
        subtotal=Decimal("2950.0000"),
        lines=[],
    )
    clear_rls_context(db_session)

    r_pr = client.post(
        f"/api/v1/assurance/evaluate/purchase-orders/{po_pr_id}",
        headers=auditor_hdrs,
    )
    assert r_pr.status_code == 200
    d_pr = r_pr.json()["data"]
    lp_by_sku = {p["materialSku"]: p for p in d_pr["linePrices"]}
    assert lp_by_sku["CONF-SKU"]["contractPriceStatus"] == "CONFLICTING"
    assert lp_by_sku["DRIFT-SKU"]["poExceedsContractTolerance"] is True
    assert lp_by_sku["UNLISTED-SKU"]["contractPriceStatus"] == "UNRESOLVED_FALLBACK_TO_PO"
    assert Decimal(d_pr["exposure"]["supportedPayable"]) == Decimal("0.0000")
    assert Decimal(d_pr["exposure"]["otherUnresolvedExposure"]) == Decimal("2950.0000")
    codes = {c["code"] for c in d_pr["unresolvedConditions"]}
    assert {
        "COND-CONFLICTING-CONTRACT-PRICE",
        "COND-MISSING-CONTRACT-PRICE",
        "COND-UNRESOLVED-HEADER-INVOICE",
    }.issubset(codes)

