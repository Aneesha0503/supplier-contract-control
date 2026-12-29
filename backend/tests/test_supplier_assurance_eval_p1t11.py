"""Phase 1, Task 11 — Read-Only Supplier Assurance Evaluation Engine Test Suite.

Validates all 11 synthetic manufacturing scenarios (SCN-01 through SCN-11) with
explicit Python Decimal financial assertions, signed vs. unsigned amendments,
effective dates, multi-GRN partial deliveries, duplicate invoices, credit/debit
offsets, currency mismatches, missing evidence, conflicting email claims, tenant
isolation, idempotency, version increments, and FastAPI endpoints.
Zero live ingestion, zero operational actions, zero auto-created cases.
"""
from __future__ import annotations

import json
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.v1.supplier_assurance_eval import get_eval_repository
from app.core.security import CurrentUser, get_current_user
from app.main import create_app
from app.modules.assurance.evaluation import (
    CaseReadinessLevel,
    EvaluationScope,
    FindingClassification,
    InMemoryEvaluationRepository,
    SupplierAssuranceEvaluationEngine,
)
from app.modules.correlation import (
    CrossSourceCorrelationEngine,
    InMemoryCorrelationRepository,
)
from app.modules.normalization import (
    CanonicalEntityType,
    NormalizedRecordResult,
    SourceProviderCode,
    build_default_normalization_registry,
)

DEMO_ROOT = Path(__file__).resolve().parents[2] / "data" / "manufacturing_demo"
TENANT_A = str(uuid4())
TENANT_B = str(uuid4())


def _load_json(rel_path: str):
    return json.loads((DEMO_ROOT / rel_path).read_text(encoding="utf-8"))


def _make_user(org_id_str: str, role: str, name: str) -> CurrentUser:
    from uuid import UUID

    uid = UUID(org_id_str)
    return CurrentUser(
        id=uuid4(),
        organization_id=uid,
        home_organization_id=uid,
        email=f"{role.lower()}@test.example",
        full_name=name,
        title=role,
        role=role,
        jti=uuid4(),
        token_exp=datetime.now(timezone.utc) + timedelta(hours=1),
    )


def _load_scenario_records(scenario_id: str, tenant_id: str = TENANT_A) -> list[NormalizedRecordResult]:
    """Load & normalize all synthetic records belonging to a specific scenario (SCN-01..SCN-11)."""
    reg = build_default_normalization_registry()
    out: list[NormalizedRecordResult] = []
    files: list[tuple[SourceProviderCode, CanonicalEntityType, str]] = [
        (SourceProviderCode.APEX_DMS, CanonicalEntityType.SUPPLIER_CONTRACT, "apex_dms/records/contracts.json"),
        (SourceProviderCode.APEX_DMS, CanonicalEntityType.CONTRACT_AMENDMENT, "apex_dms/records/amendments.json"),
        (SourceProviderCode.APEX_DMS, CanonicalEntityType.CONTRACT_VERSION, "apex_dms/records/contract_versions.json"),
        (SourceProviderCode.APEX_ERP, CanonicalEntityType.PURCHASE_ORDER, "apex_erp/records/purchase_orders.json"),
        (SourceProviderCode.APEX_ERP, CanonicalEntityType.GOODS_RECEIPT, "apex_erp/records/goods_receipts.json"),
        (SourceProviderCode.APEX_ERP, CanonicalEntityType.INVOICE, "apex_erp/records/invoices.json"),
        (SourceProviderCode.APEX_ERP, CanonicalEntityType.CREDIT_NOTE, "apex_erp/records/credit_debit_notes.json"),
        (SourceProviderCode.APEX_QMS, CanonicalEntityType.QUALITY_INSPECTION, "apex_qms/records/inspections.json"),
        (SourceProviderCode.APEX_QMS, CanonicalEntityType.DEFECT, "apex_qms/records/defects.json"),
        (SourceProviderCode.APEX_QMS, CanonicalEntityType.NCR, "apex_qms/records/ncrs.json"),
        (SourceProviderCode.APEX_QMS, CanonicalEntityType.CAPA, "apex_qms/records/capas.json"),
        (SourceProviderCode.APEX_QMS, CanonicalEntityType.QUALITY_CERTIFICATE, "apex_qms/records/quality_certificates.json"),
        (SourceProviderCode.APEX_MAIL, CanonicalEntityType.EMAIL_THREAD, "apex_mail/records/threads.json"),
        (SourceProviderCode.APEX_MAIL, CanonicalEntityType.EMAIL_MESSAGE, "apex_mail/records/messages.json"),
    ]

    # Collect contract_numbers referenced by this scenario's POs so parent contract/versions/amendments are included
    scenario_pos = [
        po for po in _load_json("apex_erp/records/purchase_orders.json") if po.get("scenario_id") == scenario_id
    ]
    referenced_contracts = {po.get("contract_number") for po in scenario_pos if po.get("contract_number")}

    for src, etype, rel in files:
        for row in _load_json(rel):
            if rel.endswith("credit_debit_notes.json"):
                eff_type = (
                    CanonicalEntityType.CREDIT_NOTE
                    if row.get("document_type") == "CREDIT_NOTE"
                    else CanonicalEntityType.DEBIT_NOTE
                )
            else:
                eff_type = etype

            match_scenario = row.get("scenario_id") == scenario_id
            match_contract = (
                eff_type
                in (
                    CanonicalEntityType.SUPPLIER_CONTRACT,
                    CanonicalEntityType.CONTRACT_AMENDMENT,
                    CanonicalEntityType.CONTRACT_VERSION,
                )
                and row.get("contract_number") in referenced_contracts
            )
            if not (match_scenario or match_contract):
                continue

            p = deepcopy(row)
            p["tenant_id"] = tenant_id
            p["source_system_code"] = src.value
            res = reg.normalize(source_system=src, entity_type=eff_type, payload=p, tenant_id=tenant_id)
            if res.canonical_payload is not None:
                out.append(res)
    return out


# ── Test 1: All 11 Synthetic Scenarios (SCN-01 through SCN-11) ───────────────


def test_01_all_11_synthetic_scenarios_deterministic_outcomes():
    repo = InMemoryEvaluationRepository()
    engine = SupplierAssuranceEvaluationEngine(repo)

    # SCN-01: Compliant End-to-End -> NO_DEVIATION, 0 exposure, NO_ACTION_REQUIRED
    r01 = engine.evaluate(
        tenant_id=TENANT_A,
        scope=EvaluationScope.PURCHASE_ORDER,
        target_identifier="SCN-01",
        normalized_records=_load_scenario_records("SCN-01"),
        as_of_date="2026-03-15",
    )
    assert r01.overall_classification == FindingClassification.NO_DEVIATION
    assert r01.financial_summary.confirmed_variance == "0.0000"
    assert r01.case_readiness.readiness_level == CaseReadinessLevel.NO_ACTION_REQUIRED
    assert r01.case_readiness.auto_created_case is False

    # SCN-02: Multi-GRN, Invoice Qty > QMS-Accepted Qty + Credit Note Offset
    r02 = engine.evaluate(
        tenant_id=TENANT_A,
        scope=EvaluationScope.PURCHASE_ORDER,
        target_identifier="SCN-02",
        normalized_records=_load_scenario_records("SCN-02"),
        as_of_date="2026-03-15",
    )
    assert r02.overall_classification == FindingClassification.CONFIRMED_DEVIATION
    assert any(f.rule_id == "EVAL-QTY-03" for f in r02.findings)
    assert Decimal(r02.quantity_summary.rejected_qty) == Decimal("40.0000")
    assert Decimal(r02.financial_summary.credit_debit_offset) == Decimal("-16480.0000")
    assert Decimal(r02.financial_summary.confirmed_variance) > Decimal("0")

    # SCN-03: Invoice Unit Price Exceeding Contract Rate
    r03 = engine.evaluate(
        tenant_id=TENANT_A,
        scope=EvaluationScope.PURCHASE_ORDER,
        target_identifier="SCN-03",
        normalized_records=_load_scenario_records("SCN-03"),
        as_of_date="2026-03-15",
    )
    assert r03.overall_classification == FindingClassification.CONFIRMED_DEVIATION
    assert any(f.rule_id == "EVAL-FIN-01" for f in r03.findings)
    assert Decimal(r03.financial_summary.confirmed_variance) > Decimal("0")

    # SCN-04: Duplicate Invoice Submission
    r04 = engine.evaluate(
        tenant_id=TENANT_A,
        scope=EvaluationScope.PURCHASE_ORDER,
        target_identifier="SCN-04",
        normalized_records=_load_scenario_records("SCN-04"),
        as_of_date="2026-03-15",
    )
    assert r04.overall_classification == FindingClassification.CONFIRMED_DEVIATION
    assert any(f.rule_id == "EVAL-FIN-02" for f in r04.findings)
    assert Decimal(r04.financial_summary.gross_exposure) > Decimal("0")
    assert r04.case_readiness.readiness_level == CaseReadinessLevel.READY_FOR_INVESTIGATION

    # SCN-05: Missing GRN & Quality Evidence -> INSUFFICIENT_EVIDENCE (NOT confirmed breach!)
    r05 = engine.evaluate(
        tenant_id=TENANT_A,
        scope=EvaluationScope.PURCHASE_ORDER,
        target_identifier="SCN-05",
        normalized_records=_load_scenario_records("SCN-05"),
        as_of_date="2026-03-15",
    )
    assert r05.overall_classification == FindingClassification.INSUFFICIENT_EVIDENCE
    assert any(f.rule_id == "EVAL-DEL-01" for f in r05.findings)

    # SCN-06: High-Severity Quality Rejection, NCR, CAPA & Debit Note
    r06 = engine.evaluate(
        tenant_id=TENANT_A,
        scope=EvaluationScope.PURCHASE_ORDER,
        target_identifier="SCN-06",
        normalized_records=_load_scenario_records("SCN-06"),
        as_of_date="2026-03-15",
    )
    assert r06.overall_classification == FindingClassification.CONFIRMED_DEVIATION
    assert any(f.rule_id == "EVAL-QMS-02" for f in r06.findings)
    assert Decimal(r06.financial_summary.credit_debit_offset) == Decimal("-26075.0000")

    # SCN-07: Expired Contract & Unsigned Conflicting Amendment Excluded
    r07 = engine.evaluate(
        tenant_id=TENANT_A,
        scope=EvaluationScope.CONTRACT,
        target_identifier="SCN-07",
        normalized_records=_load_scenario_records("SCN-07"),
        as_of_date="2026-03-15",
    )
    assert len(r07.unsigned_drafts_excluded) >= 1
    assert any(f.rule_id == "EVAL-CTR-01" for f in r07.findings)
    assert any(f.rule_id == "EVAL-CTR-02" for f in r07.findings)

    # SCN-08: Executed Contract Amendment Affecting Order Pricing -> NO_DEVIATION
    r08 = engine.evaluate(
        tenant_id=TENANT_A,
        scope=EvaluationScope.PURCHASE_ORDER,
        target_identifier="SCN-08",
        normalized_records=_load_scenario_records("SCN-08"),
        as_of_date="2026-03-15",
    )
    assert r08.overall_classification == FindingClassification.NO_DEVIATION
    assert r08.unsigned_drafts_excluded == []

    # SCN-09: Supplier Delivery Delay Beyond SLA Grace Window
    r09 = engine.evaluate(
        tenant_id=TENANT_A,
        scope=EvaluationScope.PURCHASE_ORDER,
        target_identifier="SCN-09",
        normalized_records=_load_scenario_records("SCN-09"),
        as_of_date="2026-03-15",
    )
    assert r09.overall_classification == FindingClassification.CONFIRMED_DEVIATION
    assert any(f.rule_id == "EVAL-DEL-02" for f in r09.findings)

    # SCN-10: Missing Supplier Clarification Response -> INSUFFICIENT_EVIDENCE
    r10 = engine.evaluate(
        tenant_id=TENANT_A,
        scope=EvaluationScope.SUPPLIER,
        target_identifier="SCN-10",
        normalized_records=_load_scenario_records("SCN-10"),
        as_of_date="2026-03-15",
    )
    assert any(f.rule_id == "EVAL-EVD-01" and f.classification == FindingClassification.INSUFFICIENT_EVIDENCE for f in r10.findings)

    # SCN-11: Contradictory Evidence & Unverified Supplier Email Claims
    scn11_recs = _load_scenario_records("SCN-11")
    corr_batch = CrossSourceCorrelationEngine(InMemoryCorrelationRepository()).correlate(
        tenant_id=TENANT_A, normalized_records=scn11_recs
    )
    r11 = engine.evaluate(
        tenant_id=TENANT_A,
        scope=EvaluationScope.PURCHASE_ORDER,
        target_identifier="SCN-11",
        normalized_records=scn11_recs,
        correlations=corr_batch.correlations,
        as_of_date="2026-03-15",
    )
    assert any(
        f.classification == FindingClassification.CONFLICTING_EVIDENCE for f in r11.findings
    )


# ── Test 2: Exact Decimal Financial Math, QMS-Pending & Currency Mismatch ────


def test_02_exact_decimal_financial_math_quality_pending_and_currency_mismatch():
    """Verify exact Phase 3.1 financial math: 1000 ordered @ $412, GRN1=600 (560 acc / 40 rej),
    GRN2=300 (uninspected -> quality_pending, NOT accepted!), Invoice=900 @ $412 -> excess=340 -> $140,080.0000.
    """
    reg = build_default_normalization_registry()

    def _n(src, et, payload):
        p = dict(payload, tenant_id=TENANT_A, source_system_code=src.value)
        return reg.normalize(source_system=src, entity_type=et, payload=p, tenant_id=TENANT_A)

    po = _n(
        SourceProviderCode.APEX_ERP,
        CanonicalEntityType.PURCHASE_ORDER,
        {
            "po_number": "PO-MATH-1",
            "supplier_code": "SUP-M1",
            "order_date": "2026-01-10",
            "currency": "USD",
            "total_amount": "412000.00",
            "lines": [
                {
                    "line_id": "L1",
                    "line_number": 1,
                    "sku_code": "SKU-M1",
                    "ordered_qty": "1000",
                    "uom": "EA",
                    "unit_price": "412.00",
                    "line_amount": "412000.00",
                    "currency": "USD",
                }
            ],
        },
    )
    grn1 = _n(
        SourceProviderCode.APEX_ERP,
        CanonicalEntityType.GOODS_RECEIPT,
        {
            "grn_number": "GRN-M1",
            "po_number": "PO-MATH-1",
            "supplier_code": "SUP-M1",
            "receipt_date": "2026-01-20",
            "lines": [{"grn_line_id": "GL1", "po_line_number": 1, "sku_code": "SKU-M1", "received_qty": "600", "uom": "EA"}],
        },
    )
    grn2 = _n(
        SourceProviderCode.APEX_ERP,
        CanonicalEntityType.GOODS_RECEIPT,
        {
            "grn_number": "GRN-M2",
            "po_number": "PO-MATH-1",
            "supplier_code": "SUP-M1",
            "receipt_date": "2026-01-25",
            "lines": [{"grn_line_id": "GL2", "po_line_number": 1, "sku_code": "SKU-M1", "received_qty": "300", "uom": "EA"}],
        },
    )
    insp1 = _n(
        SourceProviderCode.APEX_QMS,
        CanonicalEntityType.QUALITY_INSPECTION,
        {
            "inspection_number": "INS-M1",
            "supplier_code": "SUP-M1",
            "po_number": "PO-MATH-1",
            "grn_number": "GRN-M1",
            "inspection_date": "2026-01-21",
            "inspected_qty": "600",
            "accepted_qty": "560",
            "rejected_qty": "40",
            "uom": "EA",
            "disposition": "PARTIAL_ACCEPT",
        },
    )
    inv = _n(
        SourceProviderCode.APEX_ERP,
        CanonicalEntityType.INVOICE,
        {
            "invoice_number": "INV-M1",
            "supplier_code": "SUP-M1",
            "po_number": "PO-MATH-1",
            "invoice_date": "2026-01-26",
            "currency": "EUR",  # Deliberate currency mismatch vs USD PO
            "subtotal_amount": "370800.00",
            "tax_amount": "0.00",
            "total_amount": "370800.00",
            "lines": [
                {
                    "invoice_line_id": "IL1",
                    "line_number": 1,
                    "po_line_number": 1,
                    "sku_code": "SKU-M1",
                    "invoiced_qty": "900",
                    "uom": "EA",
                    "unit_price": "412.00",
                    "line_amount": "370800.00",
                }
            ],
        },
    )

    engine = SupplierAssuranceEvaluationEngine(InMemoryEvaluationRepository())
    res = engine.evaluate(
        tenant_id=TENANT_A,
        scope=EvaluationScope.PURCHASE_ORDER,
        target_identifier="PO-MATH-1",
        normalized_records=[po, grn1, grn2, insp1, inv],
    )
    assert res.quantity_summary.accepted_qty == "560.0000"
    assert res.quantity_summary.rejected_qty == "40.0000"
    assert res.quantity_summary.quality_pending_qty == "300.0000"
    assert res.financial_summary.accepted_payable_value == "230720.0000"
    assert res.financial_summary.rejected_value == "16480.0000"
    assert res.financial_summary.quality_pending_value == "123600.0000"
    assert res.financial_summary.confirmed_variance == "140080.0000"  # 340 * 412
    assert res.financial_summary.currency_mismatch_detected is True
    assert any(f.rule_id == "EVAL-FIN-03" for f in res.findings)
    assert any(f.rule_id == "EVAL-QTY-02" and f.classification == FindingClassification.INSUFFICIENT_EVIDENCE for f in res.findings)


# ── Test 3: Idempotency, Evaluation Version Increments & Tenant Isolation ────


def test_03_idempotency_version_increments_and_tenant_isolation():
    recs = _load_scenario_records("SCN-03", TENANT_A)
    repo = InMemoryEvaluationRepository()
    engine = SupplierAssuranceEvaluationEngine(repo)

    e1 = engine.evaluate(
        tenant_id=TENANT_A,
        scope=EvaluationScope.PURCHASE_ORDER,
        target_identifier="SCN-03",
        normalized_records=recs,
    )
    e2 = engine.evaluate(
        tenant_id=TENANT_A,
        scope=EvaluationScope.PURCHASE_ORDER,
        target_identifier="SCN-03",
        normalized_records=recs,
    )
    assert e1.change_status == "NEW"
    assert e2.change_status == "UNCHANGED_IDEMPOTENT"
    assert e1.evaluation_id == e2.evaluation_id
    assert e2.provenance.evaluation_version == 1

    # Updated input version -> new evaluation version v2, preserving v1 history
    recs_v2 = deepcopy(recs)
    recs_v2[0].provenance.record_version_fingerprint = "changed-fp-v2"
    e3 = engine.evaluate(
        tenant_id=TENANT_A,
        scope=EvaluationScope.PURCHASE_ORDER,
        target_identifier="SCN-03",
        normalized_records=recs_v2,
    )
    assert e3.change_status == "VERSION_INCREMENTED"
    assert e3.provenance.evaluation_version == 2
    assert e3.evaluation_id != e1.evaluation_id
    assert len(repo.list_history(tenant_id=TENANT_A, target_identifier="SCN-03")) == 2

    # Tenant B sees 0 evaluations and 0 findings
    assert repo.list_history(tenant_id=TENANT_B) == []
    assert repo.get(tenant_id=TENANT_B, evaluation_id=e1.evaluation_id) is None
    assert repo.list_findings(tenant_id=TENANT_B) == []


# ── Test 4: FastAPI Read-Only Evaluation Endpoints E2E ───────────────────────


def test_04_fastapi_supplier_assurance_evaluation_endpoints():
    recs = _load_scenario_records("SCN-04", TENANT_A)
    repo = InMemoryEvaluationRepository()
    auditor = _make_user(TENANT_A, "COMPLIANCE_AUDITOR", "Clara Auditor")

    app = create_app()
    app.dependency_overrides[get_eval_repository] = lambda: repo
    app.dependency_overrides[get_current_user] = lambda: auditor
    client = TestClient(app)

    r_rules = client.get("/api/v1/assurance/supplier-evaluations/rules")
    assert r_rules.status_code == 200
    assert len(r_rules.json()["data"]) == 18

    r_eval = client.post(
        "/api/v1/assurance/supplier-evaluations/evaluate/purchase-orders/SCN-04",
        json={"normalized_records": [r.model_dump(mode="json") for r in recs]},
    )
    assert r_eval.status_code == 200
    eval_data = r_eval.json()["data"]
    assert eval_data["read_only_mode"] is True
    assert eval_data["case_readiness"]["auto_created_case"] is False
    eval_id = eval_data["evaluation_id"]
    finding_id = eval_data["findings"][0]["finding_id"]

    assert client.get(f"/api/v1/assurance/supplier-evaluations/{eval_id}").status_code == 200
    assert client.get("/api/v1/assurance/supplier-evaluations/history").status_code == 200
    assert client.get("/api/v1/assurance/supplier-evaluations/findings").status_code == 200
    assert client.get(f"/api/v1/assurance/supplier-evaluations/findings/{finding_id}").status_code == 200
    assert client.get(f"/api/v1/assurance/supplier-evaluations/findings/{finding_id}/evidence").status_code == 200
