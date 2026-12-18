"""Task 2D.2b — Comprehensive Deterministic Services Assurance Engine Test Suite.

Covers every mandatory category from Task 2D.2b Section 14 against PostgreSQL 16
(`supplier_contract_control_test`):
  1. Delivery & Acceptance (full, partial, rejected, pending, duplicate SES & line, excess submission,
     missing WO, missing completion evidence, milestone acceptance, timesheet mismatch, fixed-fee).
  2. Contract & Rate Reconciliation (price schedule fallback, valid/expired/future/conflicting/missing
     rate cards, UOM mismatch & exact conversion, overtime, tiered, location-specific, PO drift).
  3. Invoice & Financial Reconciliation (full, partial, over-invoicing, duplicate invoice & line,
     credit/debit notes, mixed Goods+Services invoice, currency mismatch, payment dup, unallocated
     payment, Decimal ROUND_HALF_UP, tax discrepancy, overpayment recovery).
  4. SLA Engine (response/resolution met & breach, paused clock, approved/unapproved exclusion,
     missing timestamp, missing SLA def, calendar vs business hours, reopened incident, overlapping
     incident credit dedup, SLA credit calculation, invalid pause/resume, measurement conflict).
  5. Evidence, Domain Separation & Static Security AST Checks (verified, AI_PROPOSED excluded,
     contradictory email, unresolved mapping, quarantined record, zero set_rls_bypass, zero float
     calls in services engine, zero Goods table imports, zero auto AssuranceCase creation).
"""
from __future__ import annotations

import ast
import inspect
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

import app.modules.assurance.services.acceptance_reconciliation as mod_acc
import app.modules.assurance.services.engine as mod_engine
import app.modules.assurance.services.evidence_loader as mod_loader
import app.modules.assurance.services.evidence_validator as mod_val
import app.modules.assurance.services.invoice_reconciliation as mod_inv
import app.modules.assurance.services.payment_reconciliation as mod_pay
import app.modules.assurance.services.rate_reconciliation as mod_rate
import app.modules.assurance.services.result_repository as mod_repo
import app.modules.assurance.services.rules as mod_rules
import app.modules.assurance.services.service_calculator as mod_calc
import app.modules.assurance.services.sla_calculator as mod_sla
from app.core.database import set_rls_org_context
from app.core.money import quantize_ledger
from app.models.canonical import (
    CorrelationLink,
    PaymentReference,
    PurchaseOrder,
    PurchaseOrderLine,
    QuarantinedRecord,
    SourceSystem,
    SupplierEmailMessage,
    SupplierInvoice,
    SupplierInvoiceLine,
)
from app.models.entities import (
    AssuranceCase,
    Contract,
    Document,
    ExternalEntityMapping,
    Plant,
    Supplier,
)
from app.models.services import (
    ServiceEntryLine,
    ServiceEntrySheet,
    ServiceIncident,
    ServiceMilestone,
    ServiceRateCard,
    ServiceSlaDefinition,
    ServiceSlaMeasurement,
    ServiceTimesheet,
    ServiceWorkOrder,
)
from app.modules.assurance.services.engine import (
    evaluate_entry_sheet,
    evaluate_service_invoice,
    evaluate_work_order,
)
from app.modules.assurance.services.rule_registry import SERVICE_RULE_REGISTRY
from app.modules.assurance.services.service_calculator import convert_unit_rate_exact, multiply_qty_price
from app.modules.assurance.services.sla_calculator import compute_elapsed_hours
from app.seed import ORG_A_ID


def _rule_map(snap: dict) -> dict[str, dict]:
    return {r["ruleId"]: r for r in snap["ruleResults"]}


def _setup_base(
    db: Session,
    *,
    include_contract: bool = True,
    currency: str = "USD",
    rate: Decimal | None = Decimal("150.0000"),
    service_code: str = "SVC-CNC-MAINT",
    billing_unit: str = "HR",
    pricing_model: str = "HOURLY",
    billing_model: str = "TIME_AND_MATERIALS",
    ordered_qty: Decimal | None = Decimal("10.0000"),
    include_po: bool = True,
    price_schedule: list[dict] | None = None,
    include_rate_card: bool = True,
    rate_eff_from: date = date(2026, 1, 1),
    rate_eff_to: date | None = date(2026, 12, 31),
    rate_meta: dict | None = None,
    ot_mult: Decimal = Decimal("1.5000"),
    include_mapping: bool = True,
    plant_id: UUID | None = None,
) -> dict[str, UUID]:
    set_rls_org_context(db, ORG_A_ID)
    tag = uuid4().hex[:6].upper()
    supplier = db.execute(
        select(Supplier).where(Supplier.organization_id == ORG_A_ID, Supplier.code == "SUP-1001")
    ).scalar_one()

    src = SourceSystem(
        organization_id=ORG_A_ID,
        system_code=f"CMMS-{tag}",
        name=f"Test CMMS {tag}",
        domain_type="CMMS",
        vendor_type="MOCK_FIXTURE",
        integration_mode="SIMULATED",
        is_simulated=True,
    )
    db.add(src)
    db.flush()

    if include_mapping:
        existing_map = db.execute(
            select(ExternalEntityMapping).where(
                ExternalEntityMapping.organization_id == ORG_A_ID,
                ExternalEntityMapping.supplier_id == supplier.id,
            )
        ).scalars().first()
        if existing_map is None:
            db.add(
                ExternalEntityMapping(
                    organization_id=ORG_A_ID,
                    supplier_id=supplier.id,
                    connector_name=src.system_code,
                    external_id=f"EXT-SUP-{tag}",
                    entity_type="SUPPLIER",
                    verification_status="VERIFIED",
                )
            )
            db.flush()

    contract_id: UUID | None = None
    rc_id: UUID | None = None
    if include_contract:
        ctr = Contract(
            organization_id=ORG_A_ID,
            supplier_id=supplier.id,
            contract_number=f"MSA-SVC-{tag}",
            title=f"CNC Maintenance Contract {tag}",
            contract_type="Service Agreement",
            status="Active",
            currency=currency,
            total_contract_value=Decimal("100000.0000"),
            effective_date=date(2026, 1, 1),
            expiration_date=date(2026, 12, 31),
            payment_terms="Net 30",
            contract_owner="David Chen",
            legal_reviewer="Legal Counsel",
            price_schedule=price_schedule or [],
        )
        db.add(ctr)
        db.flush()
        contract_id = ctr.id

        if include_rate_card and rate is not None:
            rc = ServiceRateCard(
                organization_id=ORG_A_ID,
                contract_id=ctr.id,
                plant_id=plant_id,
                source_system_id=src.id,
                external_record_id=f"RC-EXT-{tag}",
                rate_card_code=f"RC-{tag}",
                service_code=service_code,
                service_category="EQUIPMENT_MAINTENANCE",
                description="CNC Technician Rate",
                pricing_model=pricing_model,
                billing_unit=billing_unit,
                source_currency=currency,
                currency=currency,
                contracted_rate=rate,
                overtime_multiplier=ot_mult,
                weekend_holiday_multiplier=Decimal("2.0000"),
                effective_from=rate_eff_from,
                effective_to=rate_eff_to,
                activation_state="VERIFIED_ACTIVE",
                raw_metadata=rate_meta or {},
            )
            db.add(rc)
            db.flush()
            rc_id = rc.id

    po_id: UUID | None = None
    po_line_id: UUID | None = None
    if include_po and ordered_qty is not None:
        po_rate = rate if rate is not None else Decimal("150.0000")
        po = PurchaseOrder(
            organization_id=ORG_A_ID,
            supplier_id=supplier.id,
            contract_id=contract_id,
            plant_id=plant_id,
            source_system_id=src.id,
            external_record_id=f"PO-EXT-{tag}",
            po_number=f"PO-SVC-{tag}",
            po_status="OPEN",
            order_category="SERVICE",
            source_currency=currency,
            currency=currency,
            source_total_amount=ordered_qty * po_rate,
            order_date=date(2026, 6, 1),
        )
        db.add(po)
        db.flush()
        po_id = po.id
        pl = PurchaseOrderLine(
            organization_id=ORG_A_ID,
            purchase_order_id=po.id,
            line_number=1,
            line_type="SERVICE",
            billing_model=billing_model,
            service_code=service_code,
            material_sku=service_code,
            material_description="CNC Maintenance",
            source_uom=billing_unit,
            uom=billing_unit,
            ordered_qty=ordered_qty,
            po_unit_price=po_rate,
            source_line_total=ordered_qty * po_rate,
            currency=currency,
        )
        db.add(pl)
        db.flush()
        po_line_id = pl.id

    wo = ServiceWorkOrder(
        organization_id=ORG_A_ID,
        supplier_id=supplier.id,
        contract_id=contract_id,
        purchase_order_id=po_id,
        purchase_order_line_id=po_line_id,
        plant_id=plant_id,
        source_system_id=src.id,
        external_record_id=f"WO-EXT-{tag}",
        work_order_number=f"WO-{tag}",
        service_code=service_code,
        work_order_type="PREVENTIVE",
        billing_model=billing_model,
        priority="P1_CRITICAL",
        asset_tag=f"CNC-{tag}",
        service_scope="Spindle calibration and PM",
        scheduled_start_at=datetime(2026, 6, 10, 8, 0, tzinfo=timezone.utc),
        source_currency=currency,
        currency=currency,
        estimated_amount=Decimal("2000.0000"),
        work_order_status="IN_PROGRESS",
    )
    db.add(wo)
    db.flush()
    return {
        "tag": tag,  # type: ignore[dict-item]
        "supplier_id": supplier.id,
        "source_id": src.id,
        "contract_id": contract_id,  # type: ignore[dict-item]
        "rate_card_id": rc_id,  # type: ignore[dict-item]
        "po_id": po_id,  # type: ignore[dict-item]
        "po_line_id": po_line_id,  # type: ignore[dict-item]
        "wo_id": wo.id,
    }


def _add_ses(
    db: Session,
    ctx: dict,
    *,
    sub: Decimal,
    acc: Decimal,
    rej: Decimal = Decimal("0"),
    pend: Decimal = Decimal("0"),
    unit_rate: Decimal = Decimal("150.0000"),
    uom: str = "HR",
    service_code: str = "SVC-CNC-MAINT",
    p_start: date = date(2026, 6, 10),
    p_end: date = date(2026, 6, 12),
    status: str = "ACCEPTED",
    is_latest: bool = True,
    with_cert: bool = True,
    line_meta: dict | None = None,
    currency: str = "USD",
) -> tuple[UUID, UUID]:
    set_rls_org_context(db, ORG_A_ID)
    t = uuid4().hex[:6].upper()
    doc_id: UUID | None = None
    if with_cert:
        doc = Document(
            organization_id=ORG_A_ID,
            supplier_id=ctx["supplier_id"],
            contract_id=ctx["contract_id"],
            document_code=f"CERT-{t}",
            file_name=f"cert_{t}.pdf",
            category="Completion Certificate",
            plant="Global",
            uploaded_by="System",
            file_size_kb=42,
            version="1.0",
            verification_state="verified",
            sha256_digest=f"{t.lower():0<64}"[:64],
            storage_key=f"test/certs/{t}.pdf",
            source_system_id=ctx["source_id"],
            external_record_id=f"DOC-EXT-{t}",
            work_order_id=ctx["wo_id"],
        )
        db.add(doc)
        db.flush()
        doc_id = doc.id

    ses = ServiceEntrySheet(
        organization_id=ORG_A_ID,
        supplier_id=ctx["supplier_id"],
        contract_id=ctx["contract_id"],
        purchase_order_id=ctx["po_id"],
        work_order_id=ctx["wo_id"],
        completion_certificate_doc_id=doc_id,
        source_system_id=ctx["source_id"],
        external_record_id=f"SES-EXT-{t}",
        ses_number=f"SES-{t}",
        service_period_start=p_start,
        service_period_end=p_end,
        acceptance_status=status,
        accepted_at=datetime(2026, 6, 12, 16, 0, tzinfo=timezone.utc) if status == "ACCEPTED" else None,
        source_currency=currency,
        currency=currency,
        source_submitted_amount=sub * unit_rate,
        source_accepted_amount=acc * unit_rate,
        source_rejected_amount=rej * unit_rate,
        source_pending_amount=pend * unit_rate,
        is_latest=is_latest,
    )
    db.add(ses)
    db.flush()

    sl = ServiceEntryLine(
        organization_id=ORG_A_ID,
        service_entry_sheet_id=ses.id,
        purchase_order_line_id=ctx["po_line_id"],
        line_number=1,
        service_code=service_code,
        description="CNC PM Labor",
        source_uom=uom,
        uom=uom,
        submitted_qty=sub,
        accepted_qty=acc,
        rejected_qty=rej,
        pending_qty=pend,
        source_unit_rate=unit_rate,
        source_line_amount=sub * unit_rate,
        normalized_line_amount=sub * unit_rate,
        currency=currency,
        raw_metadata=line_meta or {},
    )
    db.add(sl)
    db.flush()
    return ses.id, sl.id


def _add_invoice(
    db: Session,
    ctx: dict,
    *,
    lines: list[dict],
    doc_type: str = "INVOICE",
    domain: str = "SERVICE",
    currency: str = "USD",
    related_inv_id: UUID | None = None,
    inv_number: str | None = None,
    dup_fp: str | None = None,
    header_subtotal_override: Decimal | None = None,
    link_wo: bool = True,
    p_start: date | None = date(2026, 6, 10),
    p_end: date | None = date(2026, 6, 12),
) -> UUID:
    set_rls_org_context(db, ORG_A_ID)
    t = uuid4().hex[:6].upper()
    sign = Decimal("-1") if doc_type == "CREDIT_NOTE" else Decimal("1")
    sub_sum = sum((Decimal(str(l["subtotal"])) for l in lines), Decimal("0")) * sign
    tax_sum = sum((Decimal(str(l.get("tax", 0))) for l in lines), Decimal("0")) * sign
    hdr_sub = header_subtotal_override if header_subtotal_override is not None else sub_sum
    inv = SupplierInvoice(
        organization_id=ORG_A_ID,
        supplier_id=ctx["supplier_id"],
        contract_id=ctx["contract_id"],
        purchase_order_id=ctx["po_id"],
        work_order_id=ctx["wo_id"] if link_wo else None,
        related_invoice_id=related_inv_id,
        source_system_id=ctx["source_id"],
        external_record_id=f"INV-EXT-{t}",
        invoice_number=inv_number or f"INV-SVC-{t}",
        document_type=doc_type,
        invoice_domain=domain,
        service_period_start=p_start,
        service_period_end=p_end,
        invoice_date=date(2026, 6, 15),
        source_currency=currency,
        source_subtotal_amount=abs(hdr_sub),
        source_tax_amount=abs(tax_sum),
        source_total_amount=abs(hdr_sub + tax_sum),
        currency=currency,
        signed_subtotal_amount=hdr_sub,
        signed_tax_amount=tax_sum,
        rounding_adjustment_amount=Decimal("0"),
        signed_total_amount=hdr_sub + tax_sum,
        source_invoice_status="POSTED",
        source_payment_status="UNPAID",
        duplicate_fingerprint=dup_fp or f"fp-{t.lower()}-{uuid4().hex[:8]}",
    )
    db.add(inv)
    db.flush()
    for idx, l in enumerate(lines, start=1):
        ls = Decimal(str(l["subtotal"])) * sign
        lt = Decimal(str(l.get("tax", 0))) * sign
        db.add(
            SupplierInvoiceLine(
                organization_id=ORG_A_ID,
                invoice_id=inv.id,
                purchase_order_line_id=l.get("po_line_id", ctx["po_line_id"]),
                service_entry_line_id=l.get("ses_line_id"),
                milestone_id=l.get("milestone_id"),
                line_number=idx,
                charge_type=l.get("charge_type", "SERVICE"),
                material_sku=l.get("sku", "SVC-CNC-MAINT"),
                description=l.get("desc", "Service line"),
                source_uom=l.get("uom", "HR"),
                uom=l.get("uom", "HR"),
                billed_qty=Decimal(str(l["qty"])),
                billed_unit_price=Decimal(str(l["price"])),
                tax_rate_pct=Decimal(str(l["tax_rate"])) if l.get("tax_rate") is not None else None,
                source_line_subtotal=abs(ls),
                source_tax_amount=abs(lt),
                source_line_total=abs(ls + lt),
                signed_line_subtotal=ls,
                signed_tax_amount=lt,
                signed_line_total=ls + lt,
                raw_metadata=l.get("meta", {}),
            )
        )
    db.flush()
    return inv.id


def test_delivery_and_acceptance_scenarios(db_session: Session):
    # 1. Fully accepted + cert + matching invoice -> COMPLIANT, 100% completeness
    ctx = _setup_base(db_session, ordered_qty=Decimal("10"))
    ses_id, sl_id = _add_ses(db_session, ctx, sub=Decimal("10"), acc=Decimal("10"))
    _add_invoice(db_session, ctx, lines=[{"qty": 10, "price": 150, "subtotal": 1500, "ses_line_id": sl_id}])
    snap = evaluate_work_order(db_session, organization_id=ORG_A_ID, work_order_id=ctx["wo_id"])
    assert snap["overallOutcome"] == "COMPLIANT"
    assert snap["evidenceCompletenessPct"] == "100.00"
    assert snap["exposure"]["supportedInvoiceAmount"] == "1500.0000"
    assert snap["exposure"]["totalRecommendedHold"] == "0.0000"
    assert len(snap["ruleResults"]) == len(SERVICE_RULE_REGISTRY) == 61

    # 2. Partial acceptance + rejected + pending (disjoint invariant)
    ctx2 = _setup_base(db_session, ordered_qty=Decimal("10"))
    _, sl2 = _add_ses(
        db_session, ctx2, sub=Decimal("10"), acc=Decimal("5"), rej=Decimal("2"), pend=Decimal("3"),
        status="PARTIALLY_ACCEPTED", with_cert=False,
    )
    _add_invoice(db_session, ctx2, lines=[{"qty": 10, "price": 150, "subtotal": 1500, "ses_line_id": sl2}])
    s2 = evaluate_work_order(db_session, organization_id=ORG_A_ID, work_order_id=ctx2["wo_id"])
    rm2 = _rule_map(s2)
    assert s2["delivery"]["acceptedQty"] == "5.0000"
    assert s2["delivery"]["rejectedQty"] == "2.0000"
    assert s2["delivery"]["pendingQty"] == "3.0000"
    assert s2["delivery"]["completionPct"] == "50.00"
    assert s2["exposure"]["supportedInvoiceAmount"] == "750.0000"
    assert s2["exposure"]["pendingAcceptanceHold"] == "450.0000"
    assert s2["exposure"]["rejectedServiceHold"] == "300.0000"
    assert rm2["RULE-SVC-DEL-REJECTED-05"]["status"] == "FAIL"
    assert rm2["RULE-SVC-DEL-PENDING-ACC-06"]["status"] == "INSUFFICIENT_EVIDENCE"
    assert rm2["RULE-SVC-DEL-MISSING-CERT-09"]["status"] == "INSUFFICIENT_EVIDENCE"

    # 3. Duplicate SES & excess submission
    ctx3 = _setup_base(db_session, ordered_qty=Decimal("10"))
    _add_ses(db_session, ctx3, sub=Decimal("6"), acc=Decimal("6"))
    _add_ses(db_session, ctx3, sub=Decimal("6"), acc=Decimal("6"))  # exact duplicate period/amount -> excluded
    _add_ses(db_session, ctx3, sub=Decimal("8"), acc=Decimal("8"), p_start=date(2026, 6, 15), p_end=date(2026, 6, 16))
    s3 = evaluate_work_order(db_session, organization_id=ORG_A_ID, work_order_id=ctx3["wo_id"])
    rm3 = _rule_map(s3)
    assert s3["delivery"]["duplicateSesCount"] == 1
    assert s3["delivery"]["acceptedQty"] == "14.0000"  # 6 + 8 (NOT 20!)
    assert s3["delivery"]["excessSubmittedQty"] == "4.0000"
    assert rm3["RULE-SVC-DEL-DUP-SES-08"]["status"] == "FAIL"
    assert rm3["RULE-SVC-DEL-EXCESS-SUB-03"]["status"] == "FAIL"

    # 4. Milestone-based acceptance + fixed-fee (non-quantity-based) + missing deliverable
    ctx4 = _setup_base(db_session, billing_model="MILESTONE", pricing_model="MILESTONE", billing_unit="MILESTONE", ordered_qty=None, include_po=False)
    set_rls_org_context(db_session, ORG_A_ID)
    ms1 = ServiceMilestone(
        organization_id=ORG_A_ID, supplier_id=ctx4["supplier_id"], contract_id=ctx4["contract_id"],
        work_order_id=ctx4["wo_id"], source_system_id=ctx4["source_id"], external_record_id=f"MS1-{uuid4().hex[:5]}",
        milestone_code=f"MS-FAT-{uuid4().hex[:4]}", title="FAT", planned_due_date=date(2026, 6, 10),
        planned_amount=Decimal("5000.0000"), milestone_status="ACCEPTED", acceptance_status="ACCEPTED",
        accepted_at=datetime(2026, 6, 10, tzinfo=timezone.utc), deliverable_doc_id=None,
    )
    ms2 = ServiceMilestone(
        organization_id=ORG_A_ID, supplier_id=ctx4["supplier_id"], contract_id=ctx4["contract_id"],
        work_order_id=ctx4["wo_id"], source_system_id=ctx4["source_id"], external_record_id=f"MS2-{uuid4().hex[:5]}",
        milestone_code=f"MS-SAT-{uuid4().hex[:4]}", title="SAT", planned_due_date=date(2026, 7, 1),
        planned_amount=Decimal("5000.0000"), milestone_status="SUBMITTED", acceptance_status="PENDING",
    )
    db_session.add_all([ms1, ms2])
    db_session.flush()
    _add_invoice(db_session, ctx4, lines=[
        {"qty": 1, "price": 5000, "subtotal": 5000, "milestone_id": ms1.id, "uom": "MILESTONE"},
        {"qty": 1, "price": 5000, "subtotal": 5000, "milestone_id": ms2.id, "uom": "MILESTONE"},
    ])
    s4 = evaluate_work_order(db_session, organization_id=ORG_A_ID, work_order_id=ctx4["wo_id"])
    rm4 = _rule_map(s4)
    assert s4["delivery"]["isQuantityBased"] is False
    assert s4["delivery"]["milestonesAccepted"] == 1
    assert s4["exposure"]["supportedInvoiceAmount"] == "5000.0000"
    assert s4["exposure"]["pendingAcceptanceHold"] == "5000.0000"
    assert rm4["RULE-SVC-DEL-MS-NO-EVID-11"]["status"] == "REVIEW_REQUIRED"

    # 5. Timesheet mismatch + unapproved timesheet + missing WO on invoice
    ctx5 = _setup_base(db_session, ordered_qty=Decimal("10"))
    ses5, sl5 = _add_ses(db_session, ctx5, sub=Decimal("10"), acc=Decimal("10"))
    set_rls_org_context(db_session, ORG_A_ID)
    db_session.add(ServiceTimesheet(
        organization_id=ORG_A_ID, supplier_id=ctx5["supplier_id"], contract_id=ctx5["contract_id"],
        work_order_id=ctx5["wo_id"], service_entry_sheet_id=ses5, source_system_id=ctx5["source_id"],
        external_record_id=f"TS-{uuid4().hex[:5]}", timesheet_ref=f"TSR-{uuid4().hex[:5]}",
        worker_external_id="TECH-01", worker_role_tier="Senior", work_date=date(2026, 6, 10),
        regular_hours=Decimal("6"), submitted_hours=Decimal("6"), approved_hours=Decimal("6"),
        approval_status="APPROVED",
    ))
    db_session.add(ServiceTimesheet(
        organization_id=ORG_A_ID, supplier_id=ctx5["supplier_id"], contract_id=ctx5["contract_id"],
        work_order_id=ctx5["wo_id"], service_entry_sheet_id=ses5, source_system_id=ctx5["source_id"],
        external_record_id=f"TS2-{uuid4().hex[:5]}", timesheet_ref=f"TSR2-{uuid4().hex[:5]}",
        worker_external_id="TECH-02", worker_role_tier="Senior", work_date=date(2026, 6, 11),
        regular_hours=Decimal("4"), submitted_hours=Decimal("4"), approved_hours=Decimal("0"),
        approval_status="SUBMITTED",
    ))
    db_session.flush()
    s5 = evaluate_entry_sheet(db_session, organization_id=ORG_A_ID, entry_sheet_id=ses5)
    rm5 = _rule_map(s5)
    assert s5["delivery"]["timesheetMismatchHours"] == "4.0000"
    assert rm5["RULE-SVC-DEL-TS-MISMATCH-12"]["status"] == "FAIL"
    assert rm5["RULE-SVC-DEL-TS-UNAPPR-13"]["status"] == "INSUFFICIENT_EVIDENCE"


def test_contract_and_rate_reconciliation(db_session: Session):
    # 1. Contract price schedule fallback
    ctx_ps = _setup_base(
        db_session, include_rate_card=False,
        price_schedule=[{"serviceCode": "SVC-CNC-MAINT", "contractedRate": "140.00", "billingUnit": "HR"}],
    )
    _, sl_ps = _add_ses(db_session, ctx_ps, sub=Decimal("5"), acc=Decimal("5"), unit_rate=Decimal("140.00"))
    _add_invoice(db_session, ctx_ps, lines=[{"qty": 5, "price": 140, "subtotal": 700, "ses_line_id": sl_ps}])
    s_ps = evaluate_work_order(db_session, organization_id=ORG_A_ID, work_order_id=ctx_ps["wo_id"])
    assert s_ps["exposure"]["supportedInvoiceAmount"] == "700.0000"
    assert any(r["rateBasis"] == "CONTRACT_PRICE_SCHEDULE" for r in s_ps["rateResolutions"])

    # 2. Expired rate card -> blocks payable
    ctx_exp = _setup_base(db_session, rate_eff_from=date(2025, 1, 1), rate_eff_to=date(2025, 12, 31))
    _, sl_exp = _add_ses(db_session, ctx_exp, sub=Decimal("4"), acc=Decimal("4"))
    _add_invoice(db_session, ctx_exp, lines=[{"qty": 4, "price": 150, "subtotal": 600, "ses_line_id": sl_exp}])
    s_exp = evaluate_work_order(db_session, organization_id=ORG_A_ID, work_order_id=ctx_exp["wo_id"])
    assert s_exp["exposure"]["supportedInvoiceAmount"] == "0.0000"
    assert _rule_map(s_exp)["RULE-SVC-RATE-EFF-DATE-03"]["status"] == "FAIL"

    # 3. Future-effective rate card -> blocks payable
    ctx_fut = _setup_base(db_session, rate_eff_from=date(2027, 1, 1), rate_eff_to=date(2027, 12, 31))
    _, sl_fut = _add_ses(db_session, ctx_fut, sub=Decimal("4"), acc=Decimal("4"))
    _add_invoice(db_session, ctx_fut, lines=[{"qty": 4, "price": 150, "subtotal": 600, "ses_line_id": sl_fut}])
    s_fut = evaluate_work_order(db_session, organization_id=ORG_A_ID, work_order_id=ctx_fut["wo_id"])
    assert s_fut["exposure"]["supportedInvoiceAmount"] == "0.0000"
    assert any(r["resolutionStatus"] == "FUTURE_EFFECTIVE" for r in s_fut["rateResolutions"])

    # 4. Conflicting/overlapping rate cards -> blocks payable
    ctx_cf = _setup_base(db_session, rate=Decimal("150.00"))
    set_rls_org_context(db_session, ORG_A_ID)
    db_session.add(ServiceRateCard(
        organization_id=ORG_A_ID, contract_id=ctx_cf["contract_id"], source_system_id=ctx_cf["source_id"],
        external_record_id=f"RC-CF-{uuid4().hex[:5]}", rate_card_code=f"RC-CF-{uuid4().hex[:5]}",
        service_code="SVC-CNC-MAINT", service_category="EQUIPMENT_MAINTENANCE", description="Conflict",
        pricing_model="HOURLY", billing_unit="HR", contracted_rate=Decimal("180.00"),
        effective_from=date(2026, 3, 1), effective_to=date(2026, 9, 30), activation_state="VERIFIED_ACTIVE",
    ))
    db_session.flush()
    _, sl_cf = _add_ses(db_session, ctx_cf, sub=Decimal("4"), acc=Decimal("4"))
    _add_invoice(db_session, ctx_cf, lines=[{"qty": 4, "price": 150, "subtotal": 600, "ses_line_id": sl_cf}])
    s_cf = evaluate_work_order(db_session, organization_id=ORG_A_ID, work_order_id=ctx_cf["wo_id"])
    assert s_cf["exposure"]["supportedInvoiceAmount"] == "0.0000"
    assert _rule_map(s_cf)["RULE-SVC-RATE-OVERLAP-04"]["status"] == "REVIEW_REQUIRED"

    # 5. Missing rate card -> blocks payable
    ctx_miss = _setup_base(db_session, include_rate_card=False)
    _, sl_miss = _add_ses(db_session, ctx_miss, sub=Decimal("2"), acc=Decimal("2"))
    _add_invoice(db_session, ctx_miss, lines=[{"qty": 2, "price": 150, "subtotal": 300, "ses_line_id": sl_miss}])
    s_miss = evaluate_work_order(db_session, organization_id=ORG_A_ID, work_order_id=ctx_miss["wo_id"])
    assert s_miss["exposure"]["supportedInvoiceAmount"] == "0.0000"
    assert _rule_map(s_miss)["RULE-SVC-RATE-MISSING-RC-02"]["status"] == "INSUFFICIENT_EVIDENCE"

    # 6. UOM mismatch (DAY vs HR never guessed!) & exact HR -> MIN conversion
    assert convert_unit_rate_exact(Decimal("120.00"), "HR", "MIN")[0] == Decimal("2.0000")  # type: ignore[index]
    assert convert_unit_rate_exact(Decimal("120.00"), "HR", "DAY") is None
    ctx_uom = _setup_base(db_session, billing_unit="HR")
    _, sl_uom = _add_ses(db_session, ctx_uom, sub=Decimal("1"), acc=Decimal("1"), uom="DAY")
    _add_invoice(db_session, ctx_uom, lines=[{"qty": 1, "price": 1200, "subtotal": 1200, "ses_line_id": sl_uom, "uom": "DAY"}])
    s_uom = evaluate_work_order(db_session, organization_id=ORG_A_ID, work_order_id=ctx_uom["wo_id"])
    assert s_uom["exposure"]["supportedInvoiceAmount"] == "0.0000"
    assert _rule_map(s_uom)["RULE-SVC-RATE-UOM-MISM-05"]["status"] == "FAIL"

    # 7. Overtime multiplier & Tiered rate & Location-specific rate
    ctx_ot = _setup_base(
        db_session, rate=Decimal("100.00"), ot_mult=Decimal("1.5000"),
        rate_meta={"tiers": [{"minQty": "0", "maxQty": "10", "rate": "100.00"}, {"minQty": "11", "maxQty": None, "rate": "80.00"}]},
    )
    _, sl_ot = _add_ses(db_session, ctx_ot, sub=Decimal("20"), acc=Decimal("20"), unit_rate=Decimal("150.00"), line_meta={"isOvertime": True})
    # Tier 2 rate = 80 * 1.5 OT = 120; supplier billed 150 -> 30/hr * 20 = 600 price discrepancy
    _add_invoice(db_session, ctx_ot, lines=[{"qty": 20, "price": 150, "subtotal": 3000, "ses_line_id": sl_ot}])
    s_ot = evaluate_work_order(db_session, organization_id=ORG_A_ID, work_order_id=ctx_ot["wo_id"])
    assert s_ot["exposure"]["supportedInvoiceAmount"] == "2400.0000"
    assert s_ot["exposure"]["priceDiscrepancy"] == "600.0000"
    assert _rule_map(s_ot)["RULE-SVC-RATE-OVERTIME-07"]["status"] == "FAIL"
    assert _rule_map(s_ot)["RULE-SVC-RATE-TIERED-08"]["status"] == "FAIL"

    # 8. Location-specific plant override
    set_rls_org_context(db_session, ORG_A_ID)
    plant = db_session.execute(select(Plant).where(Plant.organization_id == ORG_A_ID)).scalars().first()
    assert plant is not None
    ctx_loc = _setup_base(db_session, rate=Decimal("150.00"), plant_id=None)
    wo_loc = db_session.get(ServiceWorkOrder, ctx_loc["wo_id"])
    assert wo_loc is not None
    wo_loc.plant_id = plant.id
    db_session.add(ServiceRateCard(
        organization_id=ORG_A_ID, contract_id=ctx_loc["contract_id"], plant_id=plant.id,
        source_system_id=ctx_loc["source_id"], external_record_id=f"RC-LOC-{uuid4().hex[:5]}",
        rate_card_code=f"RC-LOC-{uuid4().hex[:5]}", service_code="SVC-CNC-MAINT",
        service_category="EQUIPMENT_MAINTENANCE", description="Plant Specific",
        pricing_model="HOURLY", billing_unit="HR", contracted_rate=Decimal("125.00"),
        effective_from=date(2026, 1, 1), effective_to=date(2026, 12, 31), activation_state="VERIFIED_ACTIVE",
    ))
    db_session.flush()
    _, sl_loc = _add_ses(db_session, ctx_loc, sub=Decimal("4"), acc=Decimal("4"), unit_rate=Decimal("150.00"))
    s_loc = evaluate_work_order(db_session, organization_id=ORG_A_ID, work_order_id=ctx_loc["wo_id"])
    ses_res = [r for r in s_loc["rateResolutions"] if r["targetKey"].startswith("SES_LINE:")][0]
    assert ses_res["authoritativeRate"] == "125.0000"
    assert ses_res["locationSpecific"] is True
    assert _rule_map(s_loc)["RULE-SVC-RATE-LOCATION-09"]["status"] == "REVIEW_REQUIRED"


def test_invoice_mixed_payments_and_rounding(db_session: Session):
    # 1. Partial invoice + over-invoicing across two invoices + price discrepancy + tax discrepancy
    ctx = _setup_base(db_session, ordered_qty=Decimal("10"), rate=Decimal("100.00"))
    _, sl = _add_ses(db_session, ctx, sub=Decimal("10"), acc=Decimal("8"), rej=Decimal("0"), pend=Decimal("2"), unit_rate=Decimal("100.00"))
    inv1 = _add_invoice(db_session, ctx, lines=[{"qty": 5, "price": 100, "subtotal": 500, "tax": 50, "tax_rate": 10, "ses_line_id": sl}])
    _add_invoice(db_session, ctx, lines=[{"qty": 6, "price": 110, "subtotal": 660, "tax": 50, "tax_rate": 10, "ses_line_id": sl}])
    # inv1: 5 acc -> 500 supported
    # inv2: 3 acc (300) + 2 pend (200) + 1 excess (100) + price disc 6*10 (60) = 660; tax expected 66 vs 50 -> 16 disc
    s = evaluate_work_order(db_session, organization_id=ORG_A_ID, work_order_id=ctx["wo_id"])
    assert s["exposure"]["supportedInvoiceAmount"] == "800.0000"
    assert s["exposure"]["pendingAcceptanceHold"] == "200.0000"
    assert s["exposure"]["unsupportedOrExcessServiceValue"] == "100.0000"
    assert s["exposure"]["priceDiscrepancy"] == "60.0000"
    assert _rule_map(s)["RULE-SVC-INV-TAX-DISC-14"]["status"] == "WARNING"

    # 2. Credit note & Debit note
    _add_invoice(db_session, ctx, lines=[{"qty": 1, "price": 100, "subtotal": 100}], doc_type="CREDIT_NOTE", related_inv_id=inv1)
    _add_invoice(db_session, ctx, lines=[{"qty": 1, "price": 50, "subtotal": 50}], doc_type="DEBIT_NOTE", related_inv_id=inv1)
    s_cn = evaluate_work_order(db_session, organization_id=ORG_A_ID, work_order_id=ctx["wo_id"])
    assert s_cn["exposure"]["creditNoteAdjustments"] == "-100.0000"
    assert s_cn["exposure"]["debitNoteAdjustments"] == "50.0000"
    assert s_cn["exposure"]["supportedInvoiceAmount"] == "700.0000"

    # 3. Duplicate invoice & duplicate invoice line
    ctx_d = _setup_base(db_session, ordered_qty=Decimal("10"), rate=Decimal("100.00"))
    _, sl_d = _add_ses(db_session, ctx_d, sub=Decimal("10"), acc=Decimal("10"), unit_rate=Decimal("100.00"))
    _add_invoice(db_session, ctx_d, lines=[
        {"qty": 4, "price": 100, "subtotal": 400, "ses_line_id": sl_d},
        {"qty": 4, "price": 100, "subtotal": 400, "ses_line_id": sl_d},  # dup line
    ], inv_number="INV-DUP-001", dup_fp="FP-DUP-001")
    _add_invoice(db_session, ctx_d, lines=[
        {"qty": 4, "price": 100, "subtotal": 400, "ses_line_id": sl_d},
    ], inv_number="INV-DUP-002", dup_fp="FP-DUP-001")  # dup invoice
    s_d = evaluate_work_order(db_session, organization_id=ORG_A_ID, work_order_id=ctx_d["wo_id"])
    rm_d = _rule_map(s_d)
    assert rm_d["RULE-SVC-INV-DUPLICATE-01"]["status"] == "FAIL"
    assert rm_d["RULE-SVC-INV-DUP-LINE-02"]["status"] == "FAIL"
    assert s_d["exposure"]["duplicateInvoiceExposure"] == "800.0000"

    # 4. Mixed Goods + Services invoice (600 SERVICE + 400 GOODS = 1000) & proportional payment (1000 -> 600 service share)
    ctx_m = _setup_base(db_session, ordered_qty=Decimal("6"), rate=Decimal("100.00"))
    _, sl_m = _add_ses(db_session, ctx_m, sub=Decimal("6"), acc=Decimal("6"), unit_rate=Decimal("100.00"))
    inv_m = _add_invoice(db_session, ctx_m, domain="MIXED", lines=[
        {"qty": 6, "price": 100, "subtotal": 600, "charge_type": "SERVICE", "ses_line_id": sl_m},
        {"qty": 4, "price": 100, "subtotal": 400, "charge_type": "GOODS"},
    ])
    set_rls_org_context(db_session, ORG_A_ID)
    db_session.add(PaymentReference(
        organization_id=ORG_A_ID, supplier_id=ctx_m["supplier_id"], invoice_id=inv_m,
        source_system_id=ctx_m["source_id"], external_record_id=f"PAY-1-{uuid4().hex[:5]}",
        payment_ref="WIRE-MIX-01", payment_date=date(2026, 6, 20),
        paid_amount=Decimal("1000.0000"), payment_status="PAID", currency="USD",
    ))
    db_session.add(PaymentReference(
        organization_id=ORG_A_ID, supplier_id=ctx_m["supplier_id"], invoice_id=inv_m,
        source_system_id=ctx_m["source_id"], external_record_id=f"PAY-2-{uuid4().hex[:5]}",
        payment_ref="WIRE-MIX-01", payment_date=date(2026, 6, 20),  # duplicate payment ref
        paid_amount=Decimal("1000.0000"), payment_status="PAID", currency="USD",
    ))
    db_session.add(PaymentReference(
        organization_id=ORG_A_ID, supplier_id=ctx_m["supplier_id"], invoice_id=None,
        source_system_id=ctx_m["source_id"], external_record_id=f"PAY-U-{uuid4().hex[:5]}",
        payment_ref="WIRE-UNALLOC-01", payment_date=date(2026, 6, 21),
        paid_amount=Decimal("250.0000"), payment_status="PAID", currency="USD",
    ))
    db_session.flush()
    s_m = evaluate_service_invoice(db_session, organization_id=ORG_A_ID, invoice_id=inv_m)
    assert s_m["exposure"]["supportedInvoiceAmount"] == "600.0000"
    # F4: Proportional fallback on MIXED invoice is ESTIMATED, not verified settlement evidence
    assert s_m["exposure"]["confirmedPayments"] == "0.0000"
    assert s_m["exposure"]["estimatedServicePaymentAmount"] == "600.0000"
    assert s_m["exposure"]["remainingPayableExposure"] == "600.0000"
    assert s_m["exposure"]["estimatedRemainingPayableAfterEstimates"] == "0.0000"
    assert s_m["paymentReconciliation"]["payments"][0]["allocationBasis"] == "PROPORTIONAL_ESTIMATED"
    assert s_m["paymentReconciliation"]["payments"][0]["isEstimated"] is True
    assert s_m["paymentReconciliation"]["duplicatePaymentAmount"] == "600.0000"
    assert s_m["paymentReconciliation"]["unallocatedPaymentAmount"] == "250.0000"
    assert s_m["mixedInvoiceAllocations"][0]["isBalanced"] is True
    assert s_m["mixedInvoiceAllocations"][0]["goodsLinesSubtotal"] == "400.0000"

    # 5. Currency mismatch -> blocks payable
    ctx_fx = _setup_base(db_session, currency="USD")
    _, sl_fx = _add_ses(db_session, ctx_fx, sub=Decimal("2"), acc=Decimal("2"))
    inv_fx = _add_invoice(db_session, ctx_fx, currency="EUR", lines=[{"qty": 2, "price": 150, "subtotal": 300, "ses_line_id": sl_fx}])
    s_fx = evaluate_service_invoice(db_session, organization_id=ORG_A_ID, invoice_id=inv_fx)
    assert s_fx["exposure"]["supportedInvoiceAmount"] == "0.0000"
    assert _rule_map(s_fx)["RULE-SVC-INV-FX-MISMATCH-13"]["status"] == "REVIEW_REQUIRED"

    # 6. Decimal ROUND_HALF_UP precision
    assert multiply_qty_price(Decimal("1.005"), Decimal("0.10")) == Decimal("0.1005")
    assert quantize_ledger(Decimal("10.00005")) == Decimal("10.0001")


def test_sla_clocks_pauses_reopen_overlap_and_credits(db_session: Session):
    # Pure business-hours vs calendar-hours check
    cal = {"workDays": {0, 1, 2, 3, 4}, "startHour": 8, "endHour": 17, "holidays": {"2026-06-16"}}
    # Mon 2026-06-15 15:00 UTC -> Wed 2026-06-17 10:00 UTC (Tue is holiday!)
    # Mon: 15-17 = 2h, Tue: 0h (holiday), Wed: 8-10 = 2h -> 4.0000h business vs 43.0000h calendar
    t0 = datetime(2026, 6, 15, 15, 0, tzinfo=timezone.utc)
    t1 = datetime(2026, 6, 17, 10, 0, tzinfo=timezone.utc)
    assert compute_elapsed_hours(t0, t1, time_basis="CALENDAR_HOURS", tz_name="UTC") == Decimal("43.0000")
    assert compute_elapsed_hours(t0, t1, time_basis="BUSINESS_HOURS", tz_name="UTC", business_calendar=cal) == Decimal("4.0000")
    assert compute_elapsed_hours(t0, t1, time_basis="BUSINESS_HOURS", tz_name="UTC", business_calendar=None) is None

    # Full SLA evaluation with response, resolution, approved/unapproved pause, invalid pause, reopen, overlap, credit, conflict
    ctx = _setup_base(db_session)
    set_rls_org_context(db_session, ORG_A_ID)
    sd_resp = ServiceSlaDefinition(
        organization_id=ORG_A_ID, contract_id=ctx["contract_id"], sla_code=f"SLA-RESP-{uuid4().hex[:4]}",
        metric_name="P1 Response", metric_type="RESPONSE_TIME_HOURS", severity_scope="P1_CRITICAL",
        comparison_operator="LTE", target_value=Decimal("4.0000"), time_basis="CALENDAR_HOURS",
        penalty_model="FIXED_AMOUNT", fixed_credit_amount=Decimal("250.0000"), currency="USD",
        effective_from=date(2026, 1, 1), activation_state="VERIFIED_ACTIVE",
    )
    sd_res = ServiceSlaDefinition(
        organization_id=ORG_A_ID, contract_id=ctx["contract_id"], sla_code=f"SLA-RES-{uuid4().hex[:4]}",
        metric_name="P1 Resolution", metric_type="RESOLUTION_TIME_HOURS", severity_scope="P1_CRITICAL",
        comparison_operator="LTE", target_value=Decimal("8.0000"), time_basis="CALENDAR_HOURS",
        penalty_model="PCT_OF_WORK_ORDER", credit_rate_pct=Decimal("10.0000"), currency="USD",
        effective_from=date(2026, 1, 1), activation_state="VERIFIED_ACTIVE",
        raw_metadata={"reopenPolicy": "CONTINUOUS"},
    )
    db_session.add_all([sd_resp, sd_res])
    db_session.flush()

    # Incident 1: opened 08:00, responded 11:00 (3h -> MET), resolved 20:00 (12h gross - 2h approved pause = 10h -> BREACH by 2h)
    # Also includes 1h unapproved pause (NOT deducted) and 1 invalid inverted pause, reopened=1
    inc1 = ServiceIncident(
        organization_id=ORG_A_ID, supplier_id=ctx["supplier_id"], contract_id=ctx["contract_id"],
        work_order_id=ctx["wo_id"], source_system_id=ctx["source_id"], external_record_id=f"INC1-{uuid4().hex[:5]}",
        incident_number=f"INC-1-{uuid4().hex[:5]}", asset_tag="CNC-SHARED", severity="P1_CRITICAL",
        opened_at=datetime(2026, 6, 10, 8, 0, tzinfo=timezone.utc),
        responded_at=datetime(2026, 6, 10, 11, 0, tzinfo=timezone.utc),
        resolved_at=datetime(2026, 6, 10, 20, 0, tzinfo=timezone.utc),
        fault_attribution="SUPPLIER_ATTRIBUTABLE", reopen_count=1, incident_status="CLOSED",
        raw_metadata={"clockPauses": [
            {"pausedAt": "2026-06-10T12:00:00Z", "resumedAt": "2026-06-10T14:00:00Z", "approved": True},
            {"pausedAt": "2026-06-10T14:00:00Z", "resumedAt": "2026-06-10T15:00:00Z", "approved": False},
            {"pausedAt": "2026-06-10T16:00:00Z", "resumedAt": "2026-06-10T15:30:00Z", "approved": True},
        ]},
    )
    # Incident 2: overlapping on same asset (10:00 -> 22:00), response breached (15:00 -> 5h), resolution breached (12h)
    # Resolution credit MUST be deduplicated with Incident 1!
    inc2 = ServiceIncident(
        organization_id=ORG_A_ID, supplier_id=ctx["supplier_id"], contract_id=ctx["contract_id"],
        work_order_id=ctx["wo_id"], source_system_id=ctx["source_id"], external_record_id=f"INC2-{uuid4().hex[:5]}",
        incident_number=f"INC-2-{uuid4().hex[:5]}", asset_tag="CNC-SHARED", severity="P1_CRITICAL",
        opened_at=datetime(2026, 6, 10, 10, 0, tzinfo=timezone.utc),
        responded_at=datetime(2026, 6, 10, 15, 0, tzinfo=timezone.utc),
        resolved_at=datetime(2026, 6, 10, 22, 0, tzinfo=timezone.utc),
        fault_attribution="SUPPLIER_ATTRIBUTABLE", incident_status="CLOSED",
    )
    # Incident 3: missing resolved_at timestamp
    inc3 = ServiceIncident(
        organization_id=ORG_A_ID, supplier_id=ctx["supplier_id"], contract_id=ctx["contract_id"],
        work_order_id=ctx["wo_id"], source_system_id=ctx["source_id"], external_record_id=f"INC3-{uuid4().hex[:5]}",
        incident_number=f"INC-3-{uuid4().hex[:5]}", asset_tag="CNC-OTHER", severity="P1_CRITICAL",
        opened_at=datetime(2026, 6, 12, 8, 0, tzinfo=timezone.utc),
        responded_at=datetime(2026, 6, 12, 9, 0, tzinfo=timezone.utc),
        resolved_at=None, fault_attribution="SUPPLIER_ATTRIBUTABLE", incident_status="RESPONDED",
    )
    # Incident 4: P4_LOW -> no matching SLA def (no default assumed!)
    inc4 = ServiceIncident(
        organization_id=ORG_A_ID, supplier_id=ctx["supplier_id"], contract_id=ctx["contract_id"],
        work_order_id=ctx["wo_id"], source_system_id=ctx["source_id"], external_record_id=f"INC4-{uuid4().hex[:5]}",
        incident_number=f"INC-4-{uuid4().hex[:5]}", asset_tag="CNC-LOW", severity="P4_LOW",
        opened_at=datetime(2026, 6, 12, 8, 0, tzinfo=timezone.utc),
        resolved_at=datetime(2026, 6, 12, 9, 0, tzinfo=timezone.utc),
        incident_status="CLOSED",
    )
    db_session.add_all([inc1, inc2, inc3, inc4])
    db_session.flush()

    # Conflicting source SLA measurement for inc1 resolution (claims 6.0h vs computed 10.0h)
    db_session.add(ServiceSlaMeasurement(
        organization_id=ORG_A_ID, supplier_id=ctx["supplier_id"], contract_id=ctx["contract_id"],
        sla_definition_id=sd_res.id, work_order_id=ctx["wo_id"], incident_id=inc1.id,
        source_system_id=ctx["source_id"], external_record_id=f"SM-{uuid4().hex[:5]}",
        measurement_code=f"SM-{uuid4().hex[:5]}", period_start=date(2026, 6, 1), period_end=date(2026, 6, 30),
        measured_value=Decimal("6.0000"), measurement_basis="CALENDAR_HOURS",
        source_reported_result="MET", verification_status="UNVERIFIED",
    ))
    db_session.flush()

    snap = evaluate_work_order(db_session, organization_id=ORG_A_ID, work_order_id=ctx["wo_id"])
    rm = _rule_map(snap)
    assert rm["RULE-SVC-SLA-RESP-BREACH-01"]["status"] == "FAIL"
    assert rm["RULE-SVC-SLA-RES-BREACH-02"]["status"] == "FAIL"
    assert rm["RULE-SVC-SLA-MISSING-TS-05"]["status"] == "INSUFFICIENT_EVIDENCE"
    assert rm["RULE-SVC-SLA-MISSING-DEF-06"]["status"] == "INSUFFICIENT_EVIDENCE"
    assert rm["RULE-SVC-SLA-INVALID-PAUSE-08"]["status"] == "FAIL"
    assert rm["RULE-SVC-SLA-UNAPPR-EXCL-09"]["status"] == "REVIEW_REQUIRED"
    assert rm["RULE-SVC-SLA-REOPENED-10"]["status"] == "WARNING"
    assert rm["RULE-SVC-SLA-OVERLAP-11"]["status"] == "WARNING"
    assert rm["RULE-SVC-SLA-CONFLICT-12"]["status"] == "REVIEW_REQUIRED"
    assert rm["RULE-SVC-SLA-CREDIT-ELIG-13"]["status"] == "WARNING"
    # Credit: inc1 resolution (10% of 2000 = 200) + inc2 response (fixed 250) = 450 (inc2 resolution deduplicated!)
    assert snap["exposure"]["potentialSlaCredit"] == "450.0000"


def test_evidence_states_and_static_security_invariants(db_session: Session):
    ctx = _setup_base(db_session)
    set_rls_org_context(db_session, ORG_A_ID)
    # AI_PROPOSED correlation link (must NOT be verified)
    db_session.add(CorrelationLink(
        organization_id=ORG_A_ID, anchor_work_order_id=ctx["wo_id"],
        from_entity_type="SERVICE_WORK_ORDER", from_entity_id=ctx["wo_id"],
        to_entity_type="CONTRACT", to_entity_id=ctx["contract_id"],
        relationship_type="REFERENCES", match_method="AI_PROPOSED", verification_status="UNVERIFIED",
    ))
    # Contradictory email
    db_session.add(SupplierEmailMessage(
        organization_id=ORG_A_ID, supplier_id=ctx["supplier_id"], work_order_id=ctx["wo_id"],
        source_system_id=ctx["source_id"], external_record_id=f"EM-{uuid4().hex[:5]}",
        email_code=f"EM-{uuid4().hex[:5]}", external_thread_id=f"THR-{uuid4().hex[:5]}",
        sender_address="sup@example.com", sender_name="Vendor",
        recipient_addresses=["buyer@example.com"], subject="Disputing hours",
        body_preview="We did not agree", body_text="Full dispute", evidence_relation="CONTRADICTS_CONTRACT",
        sent_at=datetime(2026, 6, 14, 12, 0, tzinfo=timezone.utc),
    ))
    # Open quarantined record
    db_session.add(QuarantinedRecord(
        organization_id=ORG_A_ID, source_system_id=ctx["source_id"],
        source_entity_type="SERVICE_ENTRY_SHEET", external_record_id=f"QR-{uuid4().hex[:5]}",
        quarantine_reason_code="MISSING_PARENT", reason_detail="Waiting for WO",
        raw_payload={"stub": True},
        resolution_status="OPEN", resolved_supplier_id=ctx["supplier_id"],
    ))
    db_session.flush()

    cases_before = db_session.execute(select(func.count(AssuranceCase.id))).scalar_one()
    snap = evaluate_work_order(db_session, organization_id=ORG_A_ID, work_order_id=ctx["wo_id"])
    set_rls_org_context(db_session, ORG_A_ID)
    cases_after = db_session.execute(select(func.count(AssuranceCase.id))).scalar_one()
    assert cases_after == cases_before  # NEVER auto-create AssuranceCase

    rm = _rule_map(snap)
    assert rm["RULE-SVC-EVID-UNVER-CORR-04"]["status"] == "REVIEW_REQUIRED"
    assert rm["RULE-SVC-EVID-CONTRA-05"]["status"] == "WARNING"
    assert rm["RULE-SVC-EVID-QUARANTINE-06"]["status"] == "INSUFFICIENT_EVIDENCE"
    assert rm["RULE-SVC-EVID-QUARANTINE-06"]["findingCategory"] == "INTEGRATION_FAILURE"

    # Static AST security checks across all services assurance modules
    modules = (mod_acc, mod_engine, mod_loader, mod_val, mod_inv, mod_pay, mod_rate, mod_repo, mod_rules, mod_calc, mod_sla)
    forbidden_names = {"set_rls_bypass", "GoodsReceipt", "GoodsReceiptLine", "QualityInspection", "NonConformanceReport", "float"}
    for m in modules:
        src_code = inspect.getsource(m)
        tree = ast.parse(src_code)
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and node.id in forbidden_names:
                raise AssertionError(f"Forbidden symbol '{node.id}' found in {m.__name__}")
            if isinstance(node, ast.alias) and node.name in forbidden_names:
                raise AssertionError(f"Forbidden import '{node.name}' found in {m.__name__}")


def test_f1_work_order_fulfillment_statuses(db_session: Session):
    ref_now = datetime(2026, 6, 15, 12, 0, tzinfo=timezone.utc)

    # 1. Active work order before due date -> WORK_IN_PROGRESS (PASS, not non-compliance)
    c1 = _setup_base(db_session, ordered_qty=Decimal("10"))
    wo1 = db_session.get(ServiceWorkOrder, c1["wo_id"])
    assert wo1 is not None
    wo1.scheduled_start_at = datetime(2026, 6, 1, 8, 0, tzinfo=timezone.utc)
    wo1.scheduled_end_at = datetime(2026, 6, 30, 17, 0, tzinfo=timezone.utc)
    _add_ses(db_session, c1, sub=Decimal("4"), acc=Decimal("4"))
    s1 = evaluate_work_order(db_session, organization_id=ORG_A_ID, work_order_id=c1["wo_id"], as_of=ref_now)
    assert s1["delivery"]["fulfillmentStatus"] == "WORK_IN_PROGRESS"
    assert _rule_map(s1)["RULE-SVC-DEL-UNFULFILLED-02"]["status"] == "PASS"

    # 2. Active work order past due date -> OVERDUE_WORK (WARNING / OPERATIONAL_DELAY)
    c2 = _setup_base(db_session, ordered_qty=Decimal("10"))
    wo2 = db_session.get(ServiceWorkOrder, c2["wo_id"])
    assert wo2 is not None
    wo2.scheduled_end_at = datetime(2026, 6, 10, 17, 0, tzinfo=timezone.utc)
    _add_ses(db_session, c2, sub=Decimal("4"), acc=Decimal("4"))
    s2 = evaluate_work_order(db_session, organization_id=ORG_A_ID, work_order_id=c2["wo_id"], as_of=ref_now)
    assert s2["delivery"]["fulfillmentStatus"] == "OVERDUE_WORK"
    assert _rule_map(s2)["RULE-SVC-DEL-UNFULFILLED-02"]["status"] == "WARNING"
    assert _rule_map(s2)["RULE-SVC-DEL-UNFULFILLED-02"]["findingCategory"] == "OPERATIONAL_DELAY"

    # 3. Completed work order -> FULFILLED (PASS)
    c3 = _setup_base(db_session, ordered_qty=Decimal("10"))
    _add_ses(db_session, c3, sub=Decimal("10"), acc=Decimal("10"))
    s3 = evaluate_work_order(db_session, organization_id=ORG_A_ID, work_order_id=c3["wo_id"], as_of=ref_now)
    assert s3["delivery"]["fulfillmentStatus"] == "FULFILLED"
    assert _rule_map(s3)["RULE-SVC-DEL-UNFULFILLED-02"]["status"] == "PASS"

    # 4. Missing contractual due date -> MISSING_CONTRACTUAL_DEADLINE (INSUFFICIENT_EVIDENCE, never confirmed breach)
    c4 = _setup_base(db_session, ordered_qty=Decimal("10"))
    _add_ses(db_session, c4, sub=Decimal("4"), acc=Decimal("4"))
    s4 = evaluate_work_order(db_session, organization_id=ORG_A_ID, work_order_id=c4["wo_id"], as_of=ref_now)
    assert s4["delivery"]["fulfillmentStatus"] == "MISSING_CONTRACTUAL_DEADLINE"
    assert _rule_map(s4)["RULE-SVC-DEL-UNFULFILLED-02"]["status"] == "INSUFFICIENT_EVIDENCE"

    # 5. Overdue milestone -> CONTRACTUALLY_MISSED_MILESTONE (FAIL)
    c5 = _setup_base(db_session, billing_model="MILESTONE", pricing_model="MILESTONE", billing_unit="MILESTONE", ordered_qty=None, include_po=False)
    set_rls_org_context(db_session, ORG_A_ID)
    db_session.add(ServiceMilestone(
        organization_id=ORG_A_ID, supplier_id=c5["supplier_id"], contract_id=c5["contract_id"],
        work_order_id=c5["wo_id"], source_system_id=c5["source_id"], external_record_id=f"MS-OD-{uuid4().hex[:5]}",
        milestone_code=f"MS-OD-{uuid4().hex[:4]}", title="FAT", planned_due_date=date(2026, 6, 1),
        planned_amount=Decimal("2000.0000"), milestone_status="DELAYED", acceptance_status="PENDING",
    ))
    db_session.flush()
    s5 = evaluate_work_order(db_session, organization_id=ORG_A_ID, work_order_id=c5["wo_id"], as_of=ref_now)
    assert s5["delivery"]["fulfillmentStatus"] == "CONTRACTUALLY_MISSED_MILESTONE"
    assert _rule_map(s5)["RULE-SVC-DEL-UNFULFILLED-02"]["status"] == "FAIL"

    # 6. Future service period -> WORK_NOT_YET_DUE (PASS)
    c6 = _setup_base(db_session, ordered_qty=Decimal("10"))
    wo6 = db_session.get(ServiceWorkOrder, c6["wo_id"])
    assert wo6 is not None
    wo6.scheduled_start_at = datetime(2026, 8, 1, 8, 0, tzinfo=timezone.utc)
    wo6.scheduled_end_at = datetime(2026, 8, 31, 17, 0, tzinfo=timezone.utc)
    s6 = evaluate_work_order(db_session, organization_id=ORG_A_ID, work_order_id=c6["wo_id"], as_of=ref_now)
    assert s6["delivery"]["fulfillmentStatus"] == "WORK_NOT_YET_DUE"
    assert _rule_map(s6)["RULE-SVC-DEL-UNFULFILLED-02"]["status"] == "PASS"

    # 7. Expired contract commitment -> EXPIRED_SERVICE_COMMITMENT (FAIL)
    c7 = _setup_base(db_session, ordered_qty=Decimal("10"))
    s7 = evaluate_work_order(db_session, organization_id=ORG_A_ID, work_order_id=c7["wo_id"], as_of=datetime(2027, 2, 1, tzinfo=timezone.utc))
    assert s7["delivery"]["fulfillmentStatus"] == "EXPIRED_SERVICE_COMMITMENT"
    assert _rule_map(s7)["RULE-SVC-DEL-UNFULFILLED-02"]["status"] == "FAIL"


def test_f2_invoice_quantity_rule_semantics_separation(db_session: Session):
    # Pending-only invoice line MUST NOT trigger RULE-SVC-INV-QTY-EXCEED-03
    cp = _setup_base(db_session, ordered_qty=Decimal("10"), rate=Decimal("100.00"))
    _, sl_p = _add_ses(db_session, cp, sub=Decimal("10"), acc=Decimal("6"), pend=Decimal("4"), unit_rate=Decimal("100.00"), status="PARTIALLY_ACCEPTED")
    _add_invoice(db_session, cp, lines=[{"qty": 10, "price": 100, "subtotal": 1000, "ses_line_id": sl_p}])
    sp = evaluate_work_order(db_session, organization_id=ORG_A_ID, work_order_id=cp["wo_id"])
    rmp = _rule_map(sp)
    assert rmp["RULE-SVC-INV-QTY-EXCEED-03"]["status"] == "PASS"
    assert rmp["RULE-SVC-DEL-PENDING-ACC-06"]["status"] == "INSUFFICIENT_EVIDENCE"
    assert sp["exposure"]["pendingAcceptanceHold"] == "400.0000"
    assert sp["exposure"]["excessQuantityHold"] == "0.0000"

    # Rejected-only invoice line MUST NOT trigger RULE-SVC-INV-QTY-EXCEED-03
    cr = _setup_base(db_session, ordered_qty=Decimal("10"), rate=Decimal("100.00"))
    _, sl_r = _add_ses(db_session, cr, sub=Decimal("10"), acc=Decimal("7"), rej=Decimal("3"), unit_rate=Decimal("100.00"), status="PARTIALLY_ACCEPTED")
    _add_invoice(db_session, cr, lines=[{"qty": 10, "price": 100, "subtotal": 1000, "ses_line_id": sl_r}])
    sr = evaluate_work_order(db_session, organization_id=ORG_A_ID, work_order_id=cr["wo_id"])
    rmr = _rule_map(sr)
    assert rmr["RULE-SVC-INV-QTY-EXCEED-03"]["status"] == "PASS"
    assert rmr["RULE-SVC-DEL-REJECTED-05"]["status"] == "FAIL"
    assert sr["exposure"]["rejectedServiceHold"] == "300.0000"

    # Unsupported line (no SES ref) MUST trigger RULE-SVC-INV-UNSUPP-LINE-07, NOT RULE-SVC-INV-QTY-EXCEED-03
    cu = _setup_base(db_session, ordered_qty=Decimal("10"), rate=Decimal("100.00"))
    _add_invoice(db_session, cu, lines=[{"qty": 2, "price": 100, "subtotal": 200, "ses_line_id": None}])
    su = evaluate_work_order(db_session, organization_id=ORG_A_ID, work_order_id=cu["wo_id"])
    rmu = _rule_map(su)
    assert rmu["RULE-SVC-INV-QTY-EXCEED-03"]["status"] == "PASS"
    assert rmu["RULE-SVC-INV-UNSUPP-LINE-07"]["status"] == "FAIL"
    assert su["exposure"]["unsupportedLineHold"] == "200.0000"
    assert su["exposure"]["excessQuantityHold"] == "0.0000"

    # True excess qty (billed 13 vs submitted 10) triggers RULE-SVC-INV-QTY-EXCEED-03 for ONLY the 3 excess units ($300)
    ce = _setup_base(db_session, ordered_qty=Decimal("10"), rate=Decimal("100.00"))
    _, sl_e = _add_ses(db_session, ce, sub=Decimal("10"), acc=Decimal("6"), pend=Decimal("2"), rej=Decimal("2"), unit_rate=Decimal("100.00"), status="PARTIALLY_ACCEPTED")
    _add_invoice(db_session, ce, lines=[{"qty": 13, "price": 100, "subtotal": 1300, "ses_line_id": sl_e}])
    se = evaluate_work_order(db_session, organization_id=ORG_A_ID, work_order_id=ce["wo_id"])
    rme = _rule_map(se)
    assert rme["RULE-SVC-INV-QTY-EXCEED-03"]["status"] == "FAIL"
    assert rme["RULE-SVC-INV-QTY-EXCEED-03"]["calculatedExposure"] == "300.0000"
    assert se["exposure"]["supportedInvoiceAmount"] == "600.0000"
    assert se["exposure"]["pendingAcceptanceHold"] == "200.0000"
    assert se["exposure"]["rejectedServiceHold"] == "200.0000"
    assert se["exposure"]["excessQuantityHold"] == "300.0000"
    assert se["exposure"]["totalRecommendedHold"] == "700.0000"


def test_f3_reopened_incident_sla_policies(db_session: Session):
    def _mk_sla(ctx, policy):
        set_rls_org_context(db_session, ORG_A_ID)
        meta = {"reopenPolicy": policy} if policy is not None else {}
        sd = ServiceSlaDefinition(
            organization_id=ORG_A_ID, contract_id=ctx["contract_id"], sla_code=f"SLA-{uuid4().hex[:5]}",
            metric_name="Res SLA", metric_type="RESOLUTION_TIME_HOURS", severity_scope="P1_CRITICAL",
            comparison_operator="LTE", target_value=Decimal("6.0000"), time_basis="CALENDAR_HOURS",
            penalty_model="FIXED_AMOUNT", fixed_credit_amount=Decimal("500.0000"), currency="USD",
            effective_from=date(2026, 1, 1), activation_state="VERIFIED_ACTIVE", raw_metadata=meta,
        )
        db_session.add(sd)
        db_session.flush()
        return sd

    # 1. Resolved without reopening (4h <= 6h -> MET, no credit)
    c1 = _setup_base(db_session)
    _mk_sla(c1, None)
    db_session.add(ServiceIncident(
        organization_id=ORG_A_ID, supplier_id=c1["supplier_id"], contract_id=c1["contract_id"],
        work_order_id=c1["wo_id"], source_system_id=c1["source_id"], external_record_id=f"I1-{uuid4().hex[:5]}",
        incident_number=f"I1-{uuid4().hex[:5]}", severity="P1_CRITICAL",
        opened_at=datetime(2026, 6, 1, 8, 0, tzinfo=timezone.utc),
        resolved_at=datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc),
        fault_attribution="SUPPLIER_ATTRIBUTABLE", reopen_count=0, incident_status="CLOSED",
    ))
    db_session.flush()
    s1 = evaluate_work_order(db_session, organization_id=ORG_A_ID, work_order_id=c1["wo_id"])
    assert s1["slaMeasurements"][0]["breachStatus"] == "MET"
    assert s1["exposure"]["potentialSlaCredit"] == "0.0000"

    # 2 & 4. Reopened after resolution under CONTINUOUS policy (08:00 -> 18:00 = 10h > 6h -> BREACHED, $500)
    c2 = _setup_base(db_session)
    sd2 = _mk_sla(c2, "CONTINUOUS")
    inc2 = ServiceIncident(
        organization_id=ORG_A_ID, supplier_id=c2["supplier_id"], contract_id=c2["contract_id"],
        work_order_id=c2["wo_id"], source_system_id=c2["source_id"], external_record_id=f"I2-{uuid4().hex[:5]}",
        incident_number=f"I2-{uuid4().hex[:5]}", severity="P1_CRITICAL",
        opened_at=datetime(2026, 6, 1, 8, 0, tzinfo=timezone.utc),
        resolved_at=datetime(2026, 6, 1, 18, 0, tzinfo=timezone.utc),
        fault_attribution="SUPPLIER_ATTRIBUTABLE", reopen_count=1, incident_status="CLOSED",
        raw_metadata={"initialResolvedAt": "2026-06-01T10:00:00Z", "reopenHistory": [{"reopenedAt": "2026-06-01T16:00:00Z", "resolvedAt": "2026-06-01T18:00:00Z"}]},
    )
    db_session.add(inc2)
    db_session.flush()
    # Add historical SLA measurement to verify it is NOT overwritten
    hm = ServiceSlaMeasurement(
        organization_id=ORG_A_ID, supplier_id=c2["supplier_id"], contract_id=c2["contract_id"],
        sla_definition_id=sd2.id, work_order_id=c2["wo_id"], incident_id=inc2.id,
        source_system_id=c2["source_id"], external_record_id=f"HM-{uuid4().hex[:5]}",
        measurement_code=f"HM-{uuid4().hex[:5]}", period_start=date(2026, 6, 1), period_end=date(2026, 6, 30),
        measured_value=Decimal("2.0000"), source_reported_result="MET", verification_status="VERIFIED",
    )
    db_session.add(hm)
    db_session.flush()
    hm_id = hm.id
    s2 = evaluate_work_order(db_session, organization_id=ORG_A_ID, work_order_id=c2["wo_id"])
    assert s2["slaMeasurements"][0]["reopenPolicyApplied"] == "CONTINUOUS"
    assert s2["slaMeasurements"][0]["netElapsedHours"] == "10.0000"
    assert s2["exposure"]["potentialSlaCredit"] == "500.0000"
    set_rls_org_context(db_session, ORG_A_ID)
    assert db_session.get(ServiceSlaMeasurement, hm_id).measured_value == Decimal("2.0000")  # type: ignore[union-attr]

    # 3, 5 & 8. Multiple reopening cycles + approved pauses under CUMULATIVE_ACTIVE policy
    # Cycles: [08-10] (2h), [14-17] (3h - 1h pause = 2h), [20-23] (3h - 0.5h pause = 2.5h) -> total 6.5h > 6h -> BREACHED
    c3 = _setup_base(db_session)
    _mk_sla(c3, "CUMULATIVE_ACTIVE")
    db_session.add(ServiceIncident(
        organization_id=ORG_A_ID, supplier_id=c3["supplier_id"], contract_id=c3["contract_id"],
        work_order_id=c3["wo_id"], source_system_id=c3["source_id"], external_record_id=f"I3-{uuid4().hex[:5]}",
        incident_number=f"I3-{uuid4().hex[:5]}", severity="P1_CRITICAL",
        opened_at=datetime(2026, 6, 1, 8, 0, tzinfo=timezone.utc),
        resolved_at=datetime(2026, 6, 1, 23, 0, tzinfo=timezone.utc),
        fault_attribution="SUPPLIER_ATTRIBUTABLE", reopen_count=2, incident_status="CLOSED",
        raw_metadata={
            "activeIntervals": [
                {"openedAt": "2026-06-01T08:00:00Z", "resolvedAt": "2026-06-01T10:00:00Z"},
                {"openedAt": "2026-06-01T14:00:00Z", "resolvedAt": "2026-06-01T17:00:00Z"},
                {"openedAt": "2026-06-01T20:00:00Z", "resolvedAt": "2026-06-01T23:00:00Z"},
            ],
            "clockPauses": [
                {"pausedAt": "2026-06-01T15:00:00Z", "resumedAt": "2026-06-01T16:00:00Z", "approved": True},
                {"pausedAt": "2026-06-01T21:00:00Z", "resumedAt": "2026-06-01T21:30:00Z", "approved": True},
            ],
        },
    ))
    db_session.flush()
    s3 = evaluate_work_order(db_session, organization_id=ORG_A_ID, work_order_id=c3["wo_id"])
    assert s3["slaMeasurements"][0]["reopenPolicyApplied"] == "CUMULATIVE_ACTIVE"
    assert s3["slaMeasurements"][0]["elapsedHours"] == "8.0000"
    assert s3["slaMeasurements"][0]["pausedHours"] == "1.5000"
    assert s3["slaMeasurements"][0]["netElapsedHours"] == "6.5000"
    assert s3["slaMeasurements"][0]["breachStatus"] == "BREACHED"
    assert len(s3["slaMeasurements"][0]["reopenIntervals"]) == 3

    # 6. Missing contractual reopening policy -> REVIEW_REQUIRED, UNRESOLVED, credit = 0
    c4 = _setup_base(db_session)
    _mk_sla(c4, None)
    db_session.add(ServiceIncident(
        organization_id=ORG_A_ID, supplier_id=c4["supplier_id"], contract_id=c4["contract_id"],
        work_order_id=c4["wo_id"], source_system_id=c4["source_id"], external_record_id=f"I4-{uuid4().hex[:5]}",
        incident_number=f"I4-{uuid4().hex[:5]}", severity="P1_CRITICAL",
        opened_at=datetime(2026, 6, 1, 8, 0, tzinfo=timezone.utc),
        resolved_at=datetime(2026, 6, 1, 20, 0, tzinfo=timezone.utc),
        fault_attribution="SUPPLIER_ATTRIBUTABLE", reopen_count=1, incident_status="CLOSED",
    ))
    db_session.flush()
    s4 = evaluate_work_order(db_session, organization_id=ORG_A_ID, work_order_id=c4["wo_id"])
    assert s4["slaMeasurements"][0]["breachStatus"] == "UNRESOLVED"
    assert s4["slaMeasurements"][0]["reopenPolicyApplied"] == "MISSING_OR_AMBIGUOUS"
    assert s4["exposure"]["potentialSlaCredit"] == "0.0000"
    assert _rule_map(s4)["RULE-SVC-SLA-REOPENED-10"]["status"] == "REVIEW_REQUIRED"

    # 7. Missing timestamps under CUMULATIVE_ACTIVE -> UNRESOLVED, credit = 0
    c5 = _setup_base(db_session)
    _mk_sla(c5, "CUMULATIVE_ACTIVE")
    db_session.add(ServiceIncident(
        organization_id=ORG_A_ID, supplier_id=c5["supplier_id"], contract_id=c5["contract_id"],
        work_order_id=c5["wo_id"], source_system_id=c5["source_id"], external_record_id=f"I5-{uuid4().hex[:5]}",
        incident_number=f"I5-{uuid4().hex[:5]}", severity="P1_CRITICAL",
        opened_at=datetime(2026, 6, 1, 8, 0, tzinfo=timezone.utc),
        resolved_at=datetime(2026, 6, 1, 20, 0, tzinfo=timezone.utc),
        fault_attribution="SUPPLIER_ATTRIBUTABLE", reopen_count=1, incident_status="CLOSED",
        raw_metadata={},  # no activeIntervals!
    ))
    db_session.flush()
    s5 = evaluate_work_order(db_session, organization_id=ORG_A_ID, work_order_id=c5["wo_id"])
    assert s5["slaMeasurements"][0]["breachStatus"] == "UNRESOLVED"
    assert s5["exposure"]["potentialSlaCredit"] == "0.0000"


def test_f4_mixed_invoice_payment_attribution(db_session: Session):
    # Mixed invoice: 100 SERVICE + 100 GOODS + 100 OTHER = 300 (tests 1/3 rounding remainder!)
    ctx = _setup_base(db_session, ordered_qty=Decimal("1"), rate=Decimal("100.00"))
    _, sl = _add_ses(db_session, ctx, sub=Decimal("1"), acc=Decimal("1"), unit_rate=Decimal("100.00"))
    inv_id = _add_invoice(db_session, ctx, domain="MIXED", lines=[
        {"qty": 1, "price": 100, "subtotal": 100, "charge_type": "SERVICE", "ses_line_id": sl},
        {"qty": 1, "price": 100, "subtotal": 100, "charge_type": "GOODS"},
        {"qty": 1, "price": 100, "subtotal": 100, "charge_type": "FREIGHT"},
    ])
    set_rls_org_context(db_session, ORG_A_ID)
    # 1. Explicit line-level allocation (partial payment #1: $30 -> $20 SERVICE, $10 GOODS)
    db_session.add(PaymentReference(
        organization_id=ORG_A_ID, supplier_id=ctx["supplier_id"], invoice_id=inv_id,
        source_system_id=ctx["source_id"], external_record_id=f"PE1-{uuid4().hex[:5]}",
        payment_ref="WIRE-EXP-01", payment_date=date(2026, 6, 20),
        paid_amount=Decimal("30.0000"), payment_status="PAID", currency="USD",
        raw_metadata={"domainAllocations": {"SERVICE": "20.0000", "GOODS": "10.0000", "OTHER": "0.0000"}},
    ))
    # 2 & 6. Proportional fallback with rounding remainder ($100 split 1:1:1 -> 33.3334 + 33.3333 + 33.3333 == 100.0000!)
    db_session.add(PaymentReference(
        organization_id=ORG_A_ID, supplier_id=ctx["supplier_id"], invoice_id=inv_id,
        source_system_id=ctx["source_id"], external_record_id=f"PE2-{uuid4().hex[:5]}",
        payment_ref="WIRE-PROP-02", payment_date=date(2026, 6, 21),
        paid_amount=Decimal("100.0000"), payment_status="PAID", currency="USD",
    ))
    # 7. Currency mismatch payment (EUR on USD invoice -> excluded from subtraction)
    db_session.add(PaymentReference(
        organization_id=ORG_A_ID, supplier_id=ctx["supplier_id"], invoice_id=inv_id,
        source_system_id=ctx["source_id"], external_record_id=f"PE3-{uuid4().hex[:5]}",
        payment_ref="WIRE-EUR-03", payment_date=date(2026, 6, 22),
        paid_amount=Decimal("10.0000"), payment_status="PAID", currency="EUR", source_currency="EUR",
    ))
    # 8. Duplicate payment ref -> excluded
    db_session.add(PaymentReference(
        organization_id=ORG_A_ID, supplier_id=ctx["supplier_id"], invoice_id=inv_id,
        source_system_id=ctx["source_id"], external_record_id=f"PE4-{uuid4().hex[:5]}",
        payment_ref="WIRE-EXP-01", payment_date=date(2026, 6, 20),
        paid_amount=Decimal("30.0000"), payment_status="PAID", currency="USD",
        raw_metadata={"domainAllocations": {"SERVICE": "20.0000", "GOODS": "10.0000", "OTHER": "0.0000"}},
    ))
    # Unbalanced explicit allocation -> unresolved condition, NOT silently adjusted or deducted
    db_session.add(PaymentReference(
        organization_id=ORG_A_ID, supplier_id=ctx["supplier_id"], invoice_id=inv_id,
        source_system_id=ctx["source_id"], external_record_id=f"PE5-{uuid4().hex[:5]}",
        payment_ref="WIRE-BAD-05", payment_date=date(2026, 6, 23),
        paid_amount=Decimal("50.0000"), payment_status="PAID", currency="USD",
        raw_metadata={"domainAllocations": {"SERVICE": "30.0000", "GOODS": "10.0000"}},
    ))
    # 9. Unallocated payment -> preserved separately
    db_session.add(PaymentReference(
        organization_id=ORG_A_ID, supplier_id=ctx["supplier_id"], invoice_id=None,
        source_system_id=ctx["source_id"], external_record_id=f"PE6-{uuid4().hex[:5]}",
        payment_ref="WIRE-UNALLOC-06", payment_date=date(2026, 6, 24),
        paid_amount=Decimal("75.0000"), payment_status="PAID", currency="USD",
    ))
    # 5. Credit note interaction (-$10 on invoice -> supported 100 - 10 = 90)
    _add_invoice(db_session, ctx, lines=[{"qty": 1, "price": 10, "subtotal": 10}], doc_type="CREDIT_NOTE", related_inv_id=inv_id)
    db_session.flush()

    snap = evaluate_service_invoice(db_session, organization_id=ORG_A_ID, invoice_id=inv_id)
    exp = snap["exposure"]
    assert exp["supportedInvoiceAmount"] == "90.0000"
    assert exp["confirmedPayments"] == "20.0000"  # ONLY explicit verified allocation!
    assert exp["estimatedServicePaymentAmount"] == "33.3333"  # Hamilton split of 100/3 (GOODS gets .3334 by alphabetical tie-break)
    assert exp["remainingPayableExposure"] == "70.0000"  # 90 - 20 verified
    assert exp["estimatedRemainingPayableAfterEstimates"] == "36.6667"  # 90 - 20 - 33.3333

    # Verify exact zero-leakage reconciliation on proportional payment
    prop_entry = [p for p in snap["paymentReconciliation"]["payments"] if p["paymentRef"] == "WIRE-PROP-02"][0]
    assert prop_entry["allocationBasis"] == "PROPORTIONAL_ESTIMATED"
    assert prop_entry["isEstimated"] is True
    assert prop_entry["allocationReconciliationDelta"] == "0.0000"
    total_split = (
        Decimal(prop_entry["allocatedServiceAmount"])
        + Decimal(prop_entry["allocatedGoodsAmount"])
        + Decimal(prop_entry["allocatedOtherAmount"])
    )
    assert total_split == Decimal("100.0000")

    cond_codes = {c["code"] for c in snap["unresolvedConditions"]}
    assert "COND-SVC-PAYMENT-ALLOC-MISMATCH" in cond_codes
    assert "COND-SVC-ESTIMATED-PAYMENT-ALLOCATION" in cond_codes
    assert "COND-SVC-PAYMENT-CURRENCY-MISMATCH" in cond_codes
    assert "COND-SVC-DUPLICATE-PAYMENT-REF" in cond_codes
    assert "COND-SVC-UNALLOCATED-PAYMENT" in cond_codes
