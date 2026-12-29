"""Phase 1, Task 9 — Structured Source Data Normalization Engine Test Suite.

Covers all 4 synthetic source providers (ApexERP, ApexDMS, ApexQMS, ApexMail),
all 23 canonical entity families, all 11 synthetic scenarios (loaded locally from JSON
without triggering live source ingestion), financial/Decimal/currency/date/timezone
integrity, provenance, idempotency, duplicates vs. version updates, broken & ambiguous
cross-source references, tenant isolation, and deterministic reproducibility.
"""
from __future__ import annotations

import json
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

import pytest

from app.modules.normalization import (
    CanonicalEntityType,
    InMemoryIdempotencyLedger,
    NormalizationErrorCode,
    NormalizationOutcome,
    ReferenceContext,
    SourceProviderCode,
    build_default_normalization_registry,
)

DEMO_ROOT = Path(__file__).resolve().parents[2] / "data" / "manufacturing_demo"
TENANT_ID = "org-helios-mfg-001"


def _load_json(rel_path: str):
    return json.loads((DEMO_ROOT / rel_path).read_text(encoding="utf-8"))


# ── Test 1: Complete 4-Provider / 23-Entity Coverage Across All 11 Scenarios ─


def test_01_all_four_providers_and_23_entity_families_across_11_scenarios():
    registry = build_default_normalization_registry()
    supported = registry.supported_entities()
    assert len(supported) == 23

    ref_ctx = ReferenceContext()
    ledger = InMemoryIdempotencyLedger()
    scenarios_seen: set[str] = set()

    # 1. ApexERP: Suppliers -> POs -> PO Lines -> GRNs -> Invoices -> Invoice Lines -> Credit/Debit Notes -> Payments
    suppliers = _load_json("apex_erp/records/suppliers.json")
    for s in suppliers:
        res = registry.normalize(
            source_system=SourceProviderCode.APEX_ERP,
            entity_type=CanonicalEntityType.SUPPLIER,
            payload=s,
            tenant_id=TENANT_ID,
            ref_ctx=ref_ctx,
            ledger=ledger,
        )
        assert res.outcome in (NormalizationOutcome.NORMALIZED, NormalizationOutcome.NORMALIZED_WITH_WARNINGS)
        assert res.canonical_id is not None
        assert res.contractual_authority_evaluated is False
        ref_ctx.register(tenant_id=TENANT_ID, ref_type="SUPPLIER", identifier=s["supplier_code"], canonical_id=res.canonical_id)
        if s.get("scenario_id"):
            scenarios_seen.add(s["scenario_id"])

    # 2. ApexDMS: Contracts -> Amendments -> Versions -> Supporting Documents -> Contractual Obligation (controlled)
    contracts = _load_json("apex_dms/records/contracts.json")
    for c in contracts:
        res = registry.normalize(
            source_system=SourceProviderCode.APEX_DMS,
            entity_type=CanonicalEntityType.SUPPLIER_CONTRACT,
            payload=c,
            tenant_id=TENANT_ID,
            ref_ctx=ref_ctx,
            ledger=ledger,
        )
        assert res.outcome == NormalizationOutcome.NORMALIZED
        assert res.canonical_id is not None
        ref_ctx.register(tenant_id=TENANT_ID, ref_type="CONTRACT", identifier=c["contract_number"], canonical_id=res.canonical_id)
        if c.get("scenario_id"):
            scenarios_seen.add(c["scenario_id"])

    for a in _load_json("apex_dms/records/amendments.json"):
        res = registry.normalize(
            source_system=SourceProviderCode.APEX_DMS,
            entity_type=CanonicalEntityType.CONTRACT_AMENDMENT,
            payload=a,
            tenant_id=TENANT_ID,
            ref_ctx=ref_ctx,
            ledger=ledger,
        )
        assert res.outcome == NormalizationOutcome.NORMALIZED
        if a.get("scenario_id"):
            scenarios_seen.add(a["scenario_id"])

    for v in _load_json("apex_dms/records/contract_versions.json"):
        res = registry.normalize(
            source_system=SourceProviderCode.APEX_DMS,
            entity_type=CanonicalEntityType.CONTRACT_VERSION,
            payload=v,
            tenant_id=TENANT_ID,
            ref_ctx=ref_ctx,
            ledger=ledger,
        )
        assert res.outcome == NormalizationOutcome.NORMALIZED

    # Controlled Contractual Obligation payload (not in raw DMS JSON; normalizes deterministically without granting authority)
    ob_res = registry.normalize(
        source_system=SourceProviderCode.APEX_DMS,
        entity_type=CanonicalEntityType.CONTRACTUAL_OBLIGATION,
        payload={
            "tenant_id": TENANT_ID,
            "source_system_code": "APEX_DMS",
            "obligation_id": "OBL-CTR-2025-1001-01",
            "contract_number": contracts[0]["contract_number"],
            "supplier_code": contracts[0]["supplier_code"],
            "clause_ref": "Clause 4.2",
            "title": "On-time delivery >= 98.5%",
            "category": "DELIVERY",
            "currency": "USD",
            "estimated_exposure": "15000.00",
            "effective_date": "2025-01-01",
            "record_version": "1.0",
        },
        tenant_id=TENANT_ID,
        ref_ctx=ref_ctx,
        ledger=ledger,
    )
    assert ob_res.outcome == NormalizationOutcome.NORMALIZED
    assert ob_res.canonical_payload is not None
    assert ob_res.canonical_payload["activation_state"] == "DRAFT_SOURCE_NORMALIZED"

    # ApexERP POs & PO Lines
    pos = _load_json("apex_erp/records/purchase_orders.json")
    for po in pos:
        res = registry.normalize(
            source_system=SourceProviderCode.APEX_ERP,
            entity_type=CanonicalEntityType.PURCHASE_ORDER,
            payload=po,
            tenant_id=TENANT_ID,
            ref_ctx=ref_ctx,
            ledger=ledger,
        )
        assert res.outcome == NormalizationOutcome.NORMALIZED
        assert res.canonical_id is not None
        ref_ctx.register(tenant_id=TENANT_ID, ref_type="PURCHASE_ORDER", identifier=po["po_number"], canonical_id=res.canonical_id)
        if po.get("scenario_id"):
            scenarios_seen.add(po["scenario_id"])
        # Standalone PO Line normalization
        first_line = dict(po["lines"][0], po_number=po["po_number"], tenant_id=TENANT_ID, source_system_code="APEX_ERP")
        lres = registry.normalize(
            source_system=SourceProviderCode.APEX_ERP,
            entity_type=CanonicalEntityType.PURCHASE_ORDER_LINE,
            payload=first_line,
            tenant_id=TENANT_ID,
            ref_ctx=ref_ctx,
            ledger=ledger,
        )
        assert lres.outcome == NormalizationOutcome.NORMALIZED

    # ApexERP GRNs
    for grn in _load_json("apex_erp/records/goods_receipts.json"):
        res = registry.normalize(
            source_system=SourceProviderCode.APEX_ERP,
            entity_type=CanonicalEntityType.GOODS_RECEIPT,
            payload=grn,
            tenant_id=TENANT_ID,
            ref_ctx=ref_ctx,
            ledger=ledger,
        )
        assert res.outcome == NormalizationOutcome.NORMALIZED
        assert res.canonical_id is not None
        ref_ctx.register(tenant_id=TENANT_ID, ref_type="GOODS_RECEIPT", identifier=grn["grn_number"], canonical_id=res.canonical_id)
        if grn.get("scenario_id"):
            scenarios_seen.add(grn["scenario_id"])

    # ApexDMS Supporting Documents (now POs & GRNs are registered too)
    for d in _load_json("apex_dms/records/documents.json"):
        res = registry.normalize(
            source_system=SourceProviderCode.APEX_DMS,
            entity_type=CanonicalEntityType.SUPPORTING_DOCUMENT,
            payload=d,
            tenant_id=TENANT_ID,
            ref_ctx=ref_ctx,
            ledger=ledger,
        )
        assert res.outcome in (NormalizationOutcome.NORMALIZED, NormalizationOutcome.NORMALIZED_WITH_WARNINGS)

    # ApexERP Invoices, Invoice Lines, Credit Notes, Debit Notes, Payments
    for inv in _load_json("apex_erp/records/invoices.json"):
        res = registry.normalize(
            source_system=SourceProviderCode.APEX_ERP,
            entity_type=CanonicalEntityType.INVOICE,
            payload=inv,
            tenant_id=TENANT_ID,
            ref_ctx=ref_ctx,
            ledger=ledger,
        )
        assert res.outcome in (NormalizationOutcome.NORMALIZED, NormalizationOutcome.NORMALIZED_WITH_WARNINGS)
        assert res.canonical_id is not None
        ref_ctx.register(tenant_id=TENANT_ID, ref_type="INVOICE", identifier=inv["invoice_number"], canonical_id=res.canonical_id)
        if inv.get("scenario_id"):
            scenarios_seen.add(inv["scenario_id"])
        first_il = dict(inv["lines"][0], invoice_number=inv["invoice_number"], currency=inv["currency"], tenant_id=TENANT_ID, source_system_code="APEX_ERP")
        il_res = registry.normalize(
            source_system=SourceProviderCode.APEX_ERP,
            entity_type=CanonicalEntityType.INVOICE_LINE,
            payload=first_il,
            tenant_id=TENANT_ID,
            ref_ctx=ref_ctx,
            ledger=ledger,
        )
        assert il_res.outcome == NormalizationOutcome.NORMALIZED

    for cdn in _load_json("apex_erp/records/credit_debit_notes.json"):
        etype = (
            CanonicalEntityType.CREDIT_NOTE
            if cdn["document_type"] == "CREDIT_NOTE"
            else CanonicalEntityType.DEBIT_NOTE
        )
        res = registry.normalize(
            source_system=SourceProviderCode.APEX_ERP,
            entity_type=etype,
            payload=cdn,
            tenant_id=TENANT_ID,
            ref_ctx=ref_ctx,
            ledger=ledger,
        )
        assert res.outcome == NormalizationOutcome.NORMALIZED
        assert res.canonical_payload is not None
        # Credit & debit notes preserve exact financial sign semantics
        assert Decimal(res.canonical_payload["source_total_amount"]) == Decimal(str(cdn["total_amount"]))
        assert Decimal(res.canonical_payload["normalized_total_amount"]) < Decimal("0")

    for pay in _load_json("apex_erp/records/payments.json"):
        res = registry.normalize(
            source_system=SourceProviderCode.APEX_ERP,
            entity_type=CanonicalEntityType.PAYMENT,
            payload=pay,
            tenant_id=TENANT_ID,
            ref_ctx=ref_ctx,
            ledger=ledger,
        )
        assert res.outcome == NormalizationOutcome.NORMALIZED

    # 3. ApexQMS: Inspections, Inspection Line, CAPAs, NCRs, Defects, Quality Certificates
    for insp in _load_json("apex_qms/records/inspections.json"):
        res = registry.normalize(
            source_system=SourceProviderCode.APEX_QMS,
            entity_type=CanonicalEntityType.QUALITY_INSPECTION,
            payload=insp,
            tenant_id=TENANT_ID,
            ref_ctx=ref_ctx,
            ledger=ledger,
        )
        assert res.outcome == NormalizationOutcome.NORMALIZED
        assert res.canonical_id is not None
        ref_ctx.register(tenant_id=TENANT_ID, ref_type="QUALITY_INSPECTION", identifier=insp["inspection_number"], canonical_id=res.canonical_id)
        if insp.get("scenario_id"):
            scenarios_seen.add(insp["scenario_id"])

    insp_line_res = registry.normalize(
        source_system=SourceProviderCode.APEX_QMS,
        entity_type=CanonicalEntityType.INSPECTION_LINE,
        payload={
            "tenant_id": TENANT_ID,
            "source_system_code": "APEX_QMS",
            "inspection_line_id": "INSP-LINE-001",
            "inspection_number": _load_json("apex_qms/records/inspections.json")[0]["inspection_number"],
            "line_number": 1,
            "sku_code": "SKU-VLV-412",
            "characteristic": "Bore Tolerance",
            "required_spec": "+/- 0.02mm",
            "measured_spec": "+0.01mm",
            "inspected_qty": "600",
            "accepted_qty": "560",
            "rejected_qty": "40",
            "uom": "PCS",
            "result": "PARTIAL_REJECT",
        },
        tenant_id=TENANT_ID,
        ref_ctx=ref_ctx,
        ledger=ledger,
    )
    assert insp_line_res.outcome == NormalizationOutcome.NORMALIZED
    assert insp_line_res.provenance.proposed_canonical_extension == "quality_inspection_lines"
    assert insp_line_res.canonical_payload["canonical_uom"] == "EA"

    for capa in _load_json("apex_qms/records/capas.json"):
        res = registry.normalize(
            source_system=SourceProviderCode.APEX_QMS,
            entity_type=CanonicalEntityType.CAPA,
            payload=capa,
            tenant_id=TENANT_ID,
            ref_ctx=ref_ctx,
            ledger=ledger,
        )
        assert res.outcome in (NormalizationOutcome.NORMALIZED, NormalizationOutcome.NORMALIZED_WITH_WARNINGS)
        assert res.canonical_id is not None
        ref_ctx.register(tenant_id=TENANT_ID, ref_type="CAPA", identifier=capa["capa_number"], canonical_id=res.canonical_id)

    for ncr in _load_json("apex_qms/records/ncrs.json"):
        res = registry.normalize(
            source_system=SourceProviderCode.APEX_QMS,
            entity_type=CanonicalEntityType.NCR,
            payload=ncr,
            tenant_id=TENANT_ID,
            ref_ctx=ref_ctx,
            ledger=ledger,
        )
        assert res.outcome in (NormalizationOutcome.NORMALIZED, NormalizationOutcome.NORMALIZED_WITH_WARNINGS)
        assert res.canonical_id is not None
        ref_ctx.register(tenant_id=TENANT_ID, ref_type="NCR", identifier=ncr["ncr_number"], canonical_id=res.canonical_id)

    for defect in _load_json("apex_qms/records/defects.json"):
        res = registry.normalize(
            source_system=SourceProviderCode.APEX_QMS,
            entity_type=CanonicalEntityType.DEFECT,
            payload=defect,
            tenant_id=TENANT_ID,
            ref_ctx=ref_ctx,
            ledger=ledger,
        )
        assert res.outcome == NormalizationOutcome.NORMALIZED
        assert res.provenance.proposed_canonical_extension == "quality_defects"

    for cert in _load_json("apex_qms/records/quality_certificates.json"):
        res = registry.normalize(
            source_system=SourceProviderCode.APEX_QMS,
            entity_type=CanonicalEntityType.QUALITY_CERTIFICATE,
            payload=cert,
            tenant_id=TENANT_ID,
            ref_ctx=ref_ctx,
            ledger=ledger,
        )
        assert res.outcome == NormalizationOutcome.NORMALIZED
        assert res.provenance.proposed_canonical_extension == "quality_certificates"

    # 4. ApexMail: Threads, Messages, Attachment Metadata
    for thread in _load_json("apex_mail/records/threads.json"):
        res = registry.normalize(
            source_system=SourceProviderCode.APEX_MAIL,
            entity_type=CanonicalEntityType.EMAIL_THREAD,
            payload=thread,
            tenant_id=TENANT_ID,
            ref_ctx=ref_ctx,
            ledger=ledger,
        )
        assert res.outcome in (NormalizationOutcome.NORMALIZED, NormalizationOutcome.NORMALIZED_WITH_WARNINGS)
        assert res.canonical_id is not None
        ref_ctx.register(tenant_id=TENANT_ID, ref_type="EMAIL_THREAD", identifier=thread["thread_id"], canonical_id=res.canonical_id)
        if thread.get("scenario_id"):
            scenarios_seen.add(thread["scenario_id"])

    for msg in _load_json("apex_mail/records/messages.json"):
        res = registry.normalize(
            source_system=SourceProviderCode.APEX_MAIL,
            entity_type=CanonicalEntityType.EMAIL_MESSAGE,
            payload=msg,
            tenant_id=TENANT_ID,
            ref_ctx=ref_ctx,
            ledger=ledger,
        )
        assert res.outcome in (NormalizationOutcome.NORMALIZED, NormalizationOutcome.NORMALIZED_WITH_WARNINGS)
        assert res.canonical_id is not None
        ref_ctx.register(tenant_id=TENANT_ID, ref_type="EMAIL_MESSAGE", identifier=msg["message_id"], canonical_id=res.canonical_id)

    for att in _load_json("apex_mail/records/attachments.json"):
        res = registry.normalize(
            source_system=SourceProviderCode.APEX_MAIL,
            entity_type=CanonicalEntityType.EMAIL_ATTACHMENT_METADATA,
            payload=att,
            tenant_id=TENANT_ID,
            ref_ctx=ref_ctx,
            ledger=ledger,
        )
        assert res.outcome == NormalizationOutcome.NORMALIZED

    # Verify all 11 synthetic scenarios were exercised!
    expected_11 = {f"SCN-{i:02d}" for i in range(1, 12)}
    assert expected_11.issubset(scenarios_seen)


# ── Test 2: Financial Integrity, Decimal Precision, Currency & Timezone ──────


def test_02_decimal_precision_currency_preservation_and_utc_timezone_normalization():
    registry = build_default_normalization_registry()

    # Exact Decimal precision (0.1 + 0.2 style float trap avoided) & non-USD currency preserved
    po_payload = {
        "tenant_id": TENANT_ID,
        "source_system_code": "APEX_ERP",
        "po_number": "PO-DEC-9901",
        "supplier_code": "SUP-1001",
        "order_date": "2026-02-15",
        "currency": "EUR",
        "total_amount": "123456.7895",
        "updated_at": "2026-02-15T14:30:00+05:30",
        "lines": [
            {
                "line_id": "L1",
                "line_number": 1,
                "sku_code": "SKU-1",
                "ordered_qty": "10.2500",
                "uom": "KGM",
                "unit_price": "12044.5648",
                "line_amount": "123456.7895",
                "currency": "EUR",
            }
        ],
    }
    res = registry.normalize(
        source_system=SourceProviderCode.APEX_ERP,
        entity_type=CanonicalEntityType.PURCHASE_ORDER,
        payload=po_payload,
        tenant_id=TENANT_ID,
    )
    assert res.canonical_payload is not None
    assert res.canonical_payload["currency"] == "EUR"
    assert res.canonical_payload["total_amount"] == "123456.7895"
    assert res.canonical_payload["lines"][0]["canonical_uom"] == "KG"
    assert res.canonical_payload["lines"][0]["source_uom"] == "KGM"
    # +05:30 normalized to UTC (09:00:00Z) while preserving source timezone
    assert res.provenance.source_updated_at_utc == "2026-02-15T09:00:00Z"
    assert res.provenance.source_timezone == "UTC+05:30"

    # Missing currency MUST reject (never assumes USD)
    no_cur = deepcopy(po_payload)
    del no_cur["currency"]
    res_no_cur = registry.normalize(
        source_system=SourceProviderCode.APEX_ERP,
        entity_type=CanonicalEntityType.PURCHASE_ORDER,
        payload=no_cur,
        tenant_id=TENANT_ID,
    )
    assert res_no_cur.outcome == NormalizationOutcome.REJECTED
    assert any(i.code == NormalizationErrorCode.INVALID_CURRENCY for i in res_no_cur.issues)

    # Line currency mismatch MUST reject
    mismatch = deepcopy(po_payload)
    mismatch["lines"][0]["currency"] = "USD"
    res_mm = registry.normalize(
        source_system=SourceProviderCode.APEX_ERP,
        entity_type=CanonicalEntityType.PURCHASE_ORDER,
        payload=mismatch,
        tenant_id=TENANT_ID,
    )
    assert res_mm.outcome == NormalizationOutcome.REJECTED
    assert any(i.code == NormalizationErrorCode.CURRENCY_MISMATCH for i in res_mm.issues)


# ── Test 3: Validation Errors, Unsupported Schema, Missing/Null/Invalid ──────


def test_03_validation_errors_unsupported_schema_and_unsupported_fields():
    registry = build_default_normalization_registry()

    # Unsupported schema version
    res_schema = registry.normalize(
        source_system=SourceProviderCode.APEX_ERP,
        entity_type=CanonicalEntityType.SUPPLIER,
        payload={"supplier_code": "SUP-1", "legal_name": "Acme"},
        tenant_id=TENANT_ID,
        schema_version="9.9",
    )
    assert res_schema.outcome == NormalizationOutcome.UNSUPPORTED_SCHEMA
    assert res_schema.canonical_payload is None

    # Invalid date, negative quantity, invalid monetary value, malformed nested lines
    bad_po = {
        "tenant_id": TENANT_ID,
        "source_system_code": "APEX_ERP",
        "po_number": None,
        "supplier_code": "SUP-1",
        "order_date": "2026-13-45",
        "currency": "XYZ",
        "total_amount": "NOT_A_NUMBER",
        "lines": "not-a-list",
    }
    res_bad = registry.normalize(
        source_system=SourceProviderCode.APEX_ERP,
        entity_type=CanonicalEntityType.PURCHASE_ORDER,
        payload=bad_po,
        tenant_id=TENANT_ID,
    )
    assert res_bad.outcome == NormalizationOutcome.REJECTED
    codes = {i.code for i in res_bad.issues}
    assert NormalizationErrorCode.MISSING_MANDATORY_IDENTIFIER in codes
    assert NormalizationErrorCode.INVALID_DATE in codes
    assert NormalizationErrorCode.INVALID_CURRENCY in codes
    assert NormalizationErrorCode.INVALID_MONETARY_VALUE in codes
    assert NormalizationErrorCode.MALFORMED_NESTED_RECORD in codes

    # Unsupported extra field is surfaced explicitly (never silently dropped)
    sup_extra = {
        "tenant_id": TENANT_ID,
        "source_system_code": "APEX_ERP",
        "supplier_code": "SUP-EXTRA-1",
        "legal_name": "Extra Fields GmbH",
        "default_currency": "EUR",
        "custom_legacy_flag": "LEGACY_99",
    }
    res_extra = registry.normalize(
        source_system=SourceProviderCode.APEX_ERP,
        entity_type=CanonicalEntityType.SUPPLIER,
        payload=sup_extra,
        tenant_id=TENANT_ID,
    )
    assert res_extra.outcome == NormalizationOutcome.NORMALIZED_WITH_WARNINGS
    assert res_extra.unsupported_fields == ["custom_legacy_flag"]
    assert res_extra.original_payload["custom_legacy_flag"] == "LEGACY_99"


# ── Test 4: Duplicates, Updated Versions, Determinism & Tenant Isolation ─────


def test_04_idempotency_duplicates_updated_versions_determinism_and_tenant_isolation():
    registry = build_default_normalization_registry()
    ledger = InMemoryIdempotencyLedger()
    sup = _load_json("apex_erp/records/suppliers.json")[0]

    r1 = registry.normalize(
        source_system=SourceProviderCode.APEX_ERP,
        entity_type=CanonicalEntityType.SUPPLIER,
        payload=sup,
        tenant_id=TENANT_ID,
        ledger=ledger,
    )
    r2 = registry.normalize(
        source_system=SourceProviderCode.APEX_ERP,
        entity_type=CanonicalEntityType.SUPPLIER,
        payload=sup,
        tenant_id=TENANT_ID,
        ledger=ledger,
    )
    assert r1.outcome == NormalizationOutcome.NORMALIZED
    assert r1.change_status == "NEW"
    assert r2.outcome == NormalizationOutcome.DUPLICATE
    assert r2.change_status == "UNCHANGED_DUPLICATE"
    # Deterministic canonical ID & idempotency key
    assert r1.canonical_id == r2.canonical_id
    assert r1.provenance.idempotency_key == r2.provenance.idempotency_key

    # Updated source version is distinguishable & preserves history
    sup_v2 = deepcopy(sup)
    sup_v2["record_version"] = "2.0"
    sup_v2["payment_terms"] = "Net 60"
    r3 = registry.normalize(
        source_system=SourceProviderCode.APEX_ERP,
        entity_type=CanonicalEntityType.SUPPLIER,
        payload=sup_v2,
        tenant_id=TENANT_ID,
        ledger=ledger,
    )
    assert r3.outcome == NormalizationOutcome.NORMALIZED
    assert r3.change_status == "VERSION_UPDATED"
    assert r3.canonical_id == r1.canonical_id
    assert r3.provenance.idempotency_key != r1.provenance.idempotency_key
    assert ledger.version_count(
        tenant_id=TENANT_ID,
        source_system=SourceProviderCode.APEX_ERP,
        entity_type=CanonicalEntityType.SUPPLIER,
        source_record_id=sup["supplier_code"],
    ) == 2

    # Tenant boundary violation MUST reject
    r_cross = registry.normalize(
        source_system=SourceProviderCode.APEX_ERP,
        entity_type=CanonicalEntityType.SUPPLIER,
        payload=sup,
        tenant_id="org-other-tenant-999",
    )
    assert r_cross.outcome == NormalizationOutcome.REJECTED
    assert any(i.code == NormalizationErrorCode.INVALID_TENANT_SOURCE for i in r_cross.issues)


# ── Test 5: Cross-Source Reference Resolution & Identity Ambiguity ───────────


def test_05_broken_references_and_ambiguous_identity_never_auto_merged():
    registry = build_default_normalization_registry()
    ref_ctx = ReferenceContext()

    # Register TWO canonical IDs under the same supplier code to simulate identity collision
    ref_ctx.register(tenant_id=TENANT_ID, ref_type="SUPPLIER", identifier="SUP-AMBIG", canonical_id="canon-1")
    ref_ctx.register(tenant_id=TENANT_ID, ref_type="SUPPLIER", identifier="SUP-AMBIG", canonical_id="canon-2")

    grn_payload = {
        "tenant_id": TENANT_ID,
        "source_system_code": "APEX_ERP",
        "grn_number": "GRN-AMBIG-1",
        "po_number": "PO-MISSING-999",
        "supplier_code": "SUP-AMBIG",
        "receipt_date": "2026-03-01",
        "lines": [
            {
                "grn_line_id": "GL-1",
                "po_line_number": 1,
                "sku_code": "SKU-1",
                "received_qty": "50",
                "uom": "EA",
            }
        ],
    }
    res = registry.normalize(
        source_system=SourceProviderCode.APEX_ERP,
        entity_type=CanonicalEntityType.GOODS_RECEIPT,
        payload=grn_payload,
        tenant_id=TENANT_ID,
        ref_ctx=ref_ctx,
        require_resolved_references=True,
    )
    assert res.outcome == NormalizationOutcome.UNRESOLVED_REFERENCE
    sup_ref = next(r for r in res.references if r.reference_type == "SUPPLIER")
    po_ref = next(r for r in res.references if r.reference_type == "PURCHASE_ORDER")
    assert sup_ref.resolution_status == "AMBIGUOUS"
    assert sup_ref.resolved_canonical_id is None
    assert po_ref.resolution_status == "UNRESOLVED"
    assert any(i.code == NormalizationErrorCode.AMBIGUOUS_IDENTITY_REFERENCE for i in res.issues)
    assert any(i.code == NormalizationErrorCode.BROKEN_SOURCE_REFERENCE for i in res.issues)
