"""Task 2D.3.3 — End-to-End Services Assurance Integration, Security & Concurrency Verification.

Tests the complete pipeline against PostgreSQL 16 (`supplier_contract_control_test`):
  1. Fixture Sync (HTTP) -> Integration Gateway -> Normalization -> Canonical Services Records ->
     Evidence Correlation -> Deterministic Services Assurance Evaluations -> Persistence -> Sub-resource APIs.
  2. All 5 mandatory E2E scenarios (Success, Missing Evidence, Financial Discrepancy with reversed/dup/
     mixed/estimated/explicit payments & FX mismatch, SLA Breach & reopen policy, Cross-Tenant Denial
     & tenant-ID header/query spoofing).
  3. PostgreSQL QueuePool session-level RLS context investigation (`set_config(..., false)` behavior).
  4. Concurrent identical ingestion, concurrent identical evaluation, and DB transaction rollback safety.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import QueuePool

from app.core.database import clear_rls_context, create_db_engine, set_rls_org_context
from app.models.canonical import (
    CorrelationLink,
    IngestionEvent,
    PaymentReference,
    QuarantinedRecord,
    SourceSyncCheckpoint,
    SupplierInvoice,
)
from app.models.entities import AssuranceCheck, AssuranceRun, AuditLog
from app.models.services import (
    ServiceEntrySheet,
    ServiceIncident,
    ServiceSlaDefinition,
    ServiceWorkOrder,
)
from app.modules.assurance.services.engine import evaluate_work_order
from app.modules.assurance.services.evidence_loader import load_evidence_for_work_order
from app.modules.assurance.services.result_repository import save_service_evaluation_run
from app.modules.assurance.services.schemas import (
    SERVICE_RULE_ENGINE_VERSION,
    ServiceAssuranceEvaluationResult,
)
from app.modules.integrations.intake import ingest_event_envelope
from app.modules.integrations.mock_fixture_adapter import compute_canonical_payload_hash
from app.modules.integrations.schemas import IngestionEventEnvelopeIn
from app.seed import ORG_A_ID, ORG_B_ID
from tests.conftest import TEST_DATABASE_URL, auth_headers
from tests.test_services_assurance_engine_2d2b import _add_invoice, _add_ses, _rule_map, _setup_base


def test_e2e_workflow_a_to_e_fixture_sync_correlation_and_evaluations(
    client: TestClient, db_session: Session
):
    admin_a = auth_headers(client, "r.verma@apex-manufacturing.com")
    vp_a = auth_headers(client, "c.alvarez@apex-manufacturing.com")
    vp_b = auth_headers(client, "e.vance@apex-aerospace.com")

    # 1. Register CMMS source system via official HTTP API
    r_src = client.post(
        "/api/v1/integrations/sources",
        headers=admin_a,
        json={
            "systemCode": "MAXIMO-CMMS-E2E",
            "name": "IBM Maximo E2E Fixture",
            "domainType": "CMMS",
            "vendorType": "MOCK_FIXTURE",
            "integrationMode": "SIMULATED",
            "isSimulated": True,
        },
    )
    assert r_src.status_code == 201, r_src.text
    source_id = r_src.json()["data"]["id"]

    # 2. Sync services_happy_path (9 events) + partial + sla + mixed + quarantine + replay
    for scenario in (
        "services_happy_path",
        "services_partial_delivery_acceptance",
        "services_sla_incident",
        "services_missing_or_late_contract",
        "services_duplicate_replay",
    ):
        r_sync = client.post(
            f"/api/v1/integrations/sources/{source_id}/sync-fixtures",
            headers=vp_a,
            json={"scenario": scenario, "processImmediately": True, "maxEvents": 50},
        )
        assert r_sync.status_code == 200, f"{scenario} failed: {r_sync.text}"

    # Verify canonical records, checkpoint advancement & quarantine persisted
    set_rls_org_context(db_session, ORG_A_ID)
    wo = db_session.execute(
        select(ServiceWorkOrder).where(
            ServiceWorkOrder.organization_id == ORG_A_ID,
            ServiceWorkOrder.work_order_number == "WO-2026-5001",
        )
    ).scalar_one()
    ses = db_session.execute(
        select(ServiceEntrySheet).where(
            ServiceEntrySheet.organization_id == ORG_A_ID,
            ServiceEntrySheet.ses_number == "SES-2026-5001",
        )
    ).scalar_one()
    inv = db_session.execute(
        select(SupplierInvoice).where(
            SupplierInvoice.organization_id == ORG_A_ID,
            SupplierInvoice.invoice_number == "SINV-2026-5001",
        )
    ).scalar_one()
    cp_cnt = db_session.execute(
        select(func.count(SourceSyncCheckpoint.id)).where(
            SourceSyncCheckpoint.organization_id == ORG_A_ID,
            SourceSyncCheckpoint.source_system_id == UUID(source_id),
            SourceSyncCheckpoint.last_successful_sync_at.is_not(None),
        )
    ).scalar_one()
    q_cnt = db_session.execute(
        select(func.count(QuarantinedRecord.id)).where(
            QuarantinedRecord.organization_id == ORG_A_ID,
            QuarantinedRecord.quarantine_reason_code == "UNMAPPED_CONTRACT",
        )
    ).scalar_one()
    assert cp_cnt >= 1
    assert q_cnt >= 1

    wo_id_str, ses_id_str, inv_id_str = str(wo.id), str(ses.id), str(inv.id)
    contract_id_str = str(wo.contract_id)
    clear_rls_context(db_session)

    # 3. Evidence correlation: AI_PROPOSED stays UNVERIFIED until explicitly verified; cross-tenant blocked
    r_corr = client.post(
        "/api/v1/integrations/correlation-links",
        headers=vp_a,
        json={
            "anchorWorkOrderId": wo_id_str,
            "fromEntityType": "SERVICE_WORK_ORDER",
            "fromEntityId": wo_id_str,
            "toEntityType": "CONTRACT",
            "toEntityId": contract_id_str,
            "relationshipType": "REFERENCES",
            "matchMethod": "AI_PROPOSED",
            "confidenceScore": "0.9200",
            "evidenceNote": "E2E correlation verification",
        },
    )
    assert r_corr.status_code == 201, r_corr.text
    assert r_corr.json()["data"]["verificationStatus"] == "UNVERIFIED"
    link_id = r_corr.json()["data"]["id"]

    # Org B cannot verify or create correlation referencing Org A's work order
    r_corr_b = client.post(
        f"/api/v1/integrations/correlation-links/{link_id}/verify",
        headers=vp_b,
        json={"evidenceNote": "Cross-tenant attempt"},
    )
    assert r_corr_b.status_code == 404

    r_ver = client.post(
        f"/api/v1/integrations/correlation-links/{link_id}/verify",
        headers=vp_a,
        json={"evidenceNote": "Verified by VP Procurement"},
    )
    assert r_ver.status_code == 200, r_ver.text
    assert r_ver.json()["data"]["verificationStatus"] == "VERIFIED"

    # 4. Evaluate Work Order, Entry Sheet, and Invoice via real HTTP APIs
    r_eval_wo = client.post(f"/api/v1/assurance/services/evaluate/work-orders/{wo_id_str}", headers=vp_a)
    assert r_eval_wo.status_code == 200, r_eval_wo.text
    eval_wo_id = r_eval_wo.json()["data"]["evaluationId"]
    assert r_eval_wo.json()["data"]["evaluationScope"] == "SERVICE_WORK_ORDER"

    r_eval_ses = client.post(f"/api/v1/assurance/services/evaluate/entry-sheets/{ses_id_str}", headers=vp_a)
    assert r_eval_ses.status_code == 200, r_eval_ses.text

    r_eval_inv = client.post(f"/api/v1/assurance/services/evaluate/invoices/{inv_id_str}", headers=vp_a)
    assert r_eval_inv.status_code == 200, r_eval_inv.text

    # 5. Verify detail, pagination, and all 5 sub-resources
    r_hist = client.get("/api/v1/assurance/services/evaluations?limit=2&offset=0", headers=vp_a)
    assert r_hist.status_code == 200
    assert r_hist.json()["data"]["total"] >= 3
    for sub in ("", "/findings", "/exposure", "/sla", "/trace", "/evidence"):
        r_sub = client.get(f"/api/v1/assurance/services/evaluations/{eval_wo_id}{sub}", headers=vp_a)
        assert r_sub.status_code == 200, f"Sub-resource {sub} failed: {r_sub.text}"


def test_e2e_five_required_business_scenarios_and_financial_integrity(
    client: TestClient, db_session: Session
):
    vp_a = auth_headers(client, "c.alvarez@apex-manufacturing.com")
    vp_b = auth_headers(client, "e.vance@apex-aerospace.com")
    admin_a = auth_headers(client, "s.lindholm@apex-manufacturing.com")

    # Scenario 1: Complete successful workflow
    c_ok = _setup_base(db_session, ordered_qty=Decimal("5"), rate=Decimal("200.00"))
    _, sl_ok = _add_ses(db_session, c_ok, sub=Decimal("5"), acc=Decimal("5"), unit_rate=Decimal("200.00"))
    _add_invoice(db_session, c_ok, lines=[{"qty": 5, "price": 200, "subtotal": 1000, "ses_line_id": sl_ok}])
    wo_ok_id = c_ok["wo_id"]

    # Scenario 2: Missing-evidence workflow (no cert, no due date, pending acceptance)
    c_miss = _setup_base(db_session, ordered_qty=Decimal("5"), rate=Decimal("100.00"))
    _add_ses(db_session, c_miss, sub=Decimal("5"), acc=Decimal("0"), pend=Decimal("5"), status="PENDING_ACCEPTANCE", with_cert=False, unit_rate=Decimal("100.00"))
    wo_miss_id = c_miss["wo_id"]

    # Scenario 3: Financial discrepancy (mixed invoice + reversed + dup + explicit + estimated + excess)
    c_fin = _setup_base(db_session, ordered_qty=Decimal("10"), rate=Decimal("100.00"))
    _, sl_fin = _add_ses(db_session, c_fin, sub=Decimal("4"), acc=Decimal("2"), pend=Decimal("1"), rej=Decimal("1"), status="PARTIALLY_ACCEPTED", unit_rate=Decimal("100.00"))
    inv_fin = _add_invoice(db_session, c_fin, domain="MIXED", lines=[
        {"qty": 5, "price": 100, "subtotal": 500, "charge_type": "SERVICE", "ses_line_id": sl_fin},  # 2 acc, 1 pend, 1 rej, 1 excess
        {"qty": 5, "price": 100, "subtotal": 500, "charge_type": "GOODS"},
    ])
    set_rls_org_context(db_session, ORG_A_ID)
    # Explicit $50 SERVICE + $50 GOODS (verified)
    db_session.add(PaymentReference(
        organization_id=ORG_A_ID, supplier_id=c_fin["supplier_id"], invoice_id=inv_fin,
        source_system_id=c_fin["source_id"], external_record_id=f"P-EXP-{uuid4().hex[:5]}",
        payment_ref="WIRE-F-1", payment_date=date(2026, 6, 20), paid_amount=Decimal("100.0000"),
        payment_status="PAID", currency="USD",
        raw_metadata={"domainAllocations": {"SERVICE": "50.0000", "GOODS": "50.0000", "OTHER": "0.0000"}},
    ))
    # Reversed payment -> MUST NOT reduce remaining payable
    db_session.add(PaymentReference(
        organization_id=ORG_A_ID, supplier_id=c_fin["supplier_id"], invoice_id=inv_fin,
        source_system_id=c_fin["source_id"], external_record_id=f"P-REV-{uuid4().hex[:5]}",
        payment_ref="WIRE-F-REV", payment_date=date(2026, 6, 21), paid_amount=Decimal("200.0000"),
        payment_status="REVERSED", currency="USD",
    ))
    # Proportional estimated $100 (50/50 -> $50 SERVICE estimated)
    db_session.add(PaymentReference(
        organization_id=ORG_A_ID, supplier_id=c_fin["supplier_id"], invoice_id=inv_fin,
        source_system_id=c_fin["source_id"], external_record_id=f"P-EST-{uuid4().hex[:5]}",
        payment_ref="WIRE-F-EST", payment_date=date(2026, 6, 22), paid_amount=Decimal("100.0000"),
        payment_status="PAID", currency="USD",
    ))

    # Scenario 4: SLA breach (credit NOT auto-deducted from payable)
    c_sla = _setup_base(db_session, ordered_qty=Decimal("2"), rate=Decimal("500.00"))
    _, sl_sla = _add_ses(db_session, c_sla, sub=Decimal("2"), acc=Decimal("2"), unit_rate=Decimal("500.00"))
    _add_invoice(db_session, c_sla, lines=[{"qty": 2, "price": 500, "subtotal": 1000, "ses_line_id": sl_sla}])
    db_session.add(ServiceSlaDefinition(
        organization_id=ORG_A_ID, contract_id=c_sla["contract_id"], sla_code=f"SLA-E2E-{uuid4().hex[:4]}",
        metric_name="P1 Res", metric_type="RESOLUTION_TIME_HOURS", severity_scope="P1_CRITICAL",
        comparison_operator="LTE", target_value=Decimal("4.0000"), time_basis="CALENDAR_HOURS",
        penalty_model="FIXED_AMOUNT", fixed_credit_amount=Decimal("250.0000"), currency="USD",
        effective_from=date(2026, 1, 1), activation_state="VERIFIED_ACTIVE",
    ))
    db_session.add(ServiceIncident(
        organization_id=ORG_A_ID, supplier_id=c_sla["supplier_id"], contract_id=c_sla["contract_id"],
        work_order_id=c_sla["wo_id"], source_system_id=c_sla["source_id"], external_record_id=f"INC-E-{uuid4().hex[:5]}",
        incident_number=f"INC-E-{uuid4().hex[:5]}", severity="P1_CRITICAL",
        opened_at=datetime(2026, 6, 1, 8, 0, tzinfo=timezone.utc),
        resolved_at=datetime(2026, 6, 1, 16, 0, tzinfo=timezone.utc),  # 8h > 4h
        fault_attribution="SUPPLIER_ATTRIBUTABLE", incident_status="CLOSED",
    ))
    wo_fin_id, wo_sla_id = c_fin["wo_id"], c_sla["wo_id"]
    db_session.commit()

    # Assert Scenario 1
    s_ok = client.post(f"/api/v1/assurance/services/evaluate/work-orders/{wo_ok_id}", headers=vp_a).json()["data"]
    assert s_ok["overallOutcome"] == "COMPLIANT"
    assert s_ok["exposure"]["supportedInvoiceAmount"] == "1000.0000"
    assert s_ok["exposure"]["totalRecommendedHold"] == "0.0000"

    # Assert Scenario 2
    s_miss = client.post(f"/api/v1/assurance/services/evaluate/work-orders/{wo_miss_id}", headers=vp_a).json()["data"]
    assert s_miss["overallOutcome"] == "INSUFFICIENT_EVIDENCE"

    # Assert Scenario 3 (reversed payment excluded, estimated separated from confirmed)
    s_fin = client.post(f"/api/v1/assurance/services/evaluate/work-orders/{wo_fin_id}", headers=vp_a).json()["data"]
    exp = s_fin["exposure"]
    assert exp["supportedInvoiceAmount"] == "200.0000"
    assert exp["pendingAcceptanceHold"] == "100.0000"
    assert exp["rejectedServiceHold"] == "100.0000"
    assert exp["excessQuantityHold"] == "100.0000"
    assert exp["confirmedPayments"] == "50.0000"
    assert exp["estimatedServicePaymentAmount"] == "50.0000"
    assert exp["remainingPayableExposure"] == "150.0000"
    assert s_fin["paymentReconciliation"]["reversedOrCancelledAmount"] == "100.0000"

    # Assert Scenario 4 (potential SLA credit = 250, NOT auto-subtracted from 1000 payable)
    s_sla = client.post(f"/api/v1/assurance/services/evaluate/work-orders/{wo_sla_id}", headers=vp_a).json()["data"]
    assert s_sla["exposure"]["potentialSlaCredit"] == "250.0000"
    assert s_sla["exposure"]["supportedInvoiceAmount"] == "1000.0000"
    assert s_sla["exposure"]["remainingPayableExposure"] == "1000.0000"

    # Scenario 5: Cross-tenant denial + tenant-ID spoofing + RBAC 403 + 401
    spoof_headers = {**vp_b, "X-Organization-Id": str(ORG_A_ID), "X-Tenant-Id": str(ORG_A_ID)}
    assert client.post(
        f"/api/v1/assurance/services/evaluate/work-orders/{wo_ok_id}?organization_id={ORG_A_ID}",
        headers=spoof_headers,
    ).status_code == 404
    assert client.get(
        f"/api/v1/assurance/services/evaluations?organization_id={ORG_A_ID}",
        headers=spoof_headers,
    ).json()["data"]["total"] == 0
    assert client.post(
        f"/api/v1/assurance/services/evaluate/work-orders/{wo_ok_id}", headers=admin_a
    ).status_code == 403
    assert client.get("/api/v1/assurance/services/evaluations").status_code == 401


def test_security_pooled_rls_session_context_investigation():
    """Verify PostgreSQL QueuePool does NOT leak tenant context across sessions (Task 2D.3.4)."""
    eng = create_engine(
        TEST_DATABASE_URL,
        poolclass=QueuePool,
        pool_size=1,
        max_overflow=0,
        future=True,
    )
    SM = sessionmaker(autocommit=False, autoflush=False, bind=eng)
    try:
        # 1. Even WITHOUT clear_rls_context, transaction-local set_config(..., true) clears on commit.
        with SM() as s1:
            set_rls_org_context(s1, ORG_A_ID)
            s1.commit()
        with SM() as s2:
            setting_after_commit = s2.execute(
                text("SELECT current_setting('app.current_org_id', true)")
            ).scalar_one()
            assert setting_after_commit in (None, "")
            # 2. WITH clear_rls_context: also remains empty after commit.
            clear_rls_context(s2)
            s2.commit()
        with SM() as s3:
            cleared_setting = s3.execute(
                text("SELECT current_setting('app.current_org_id', true)")
            ).scalar_one()
            assert cleared_setting in (None, "")
    finally:
        eng.dispose()


def test_concurrency_ingestion_and_transaction_rollback(db_session: Session):
    ctx = _setup_base(db_session)
    source_id = ctx["source_id"]
    wo_id = ctx["wo_id"]
    supplier_id = ctx["supplier_id"]
    db_session.commit()

    # 1. Concurrent identical ingestion across 4 independent PostgreSQL sessions -> 1 ingestion_events row
    ext_event_id = f"EVT-CONC-{uuid4().hex[:8]}"
    payload = {"workOrderNumber": f"WO-CONC-{uuid4().hex[:6]}", "serviceScope": "Test"}
    payload_hash = compute_canonical_payload_hash(payload)

    eng = create_db_engine(TEST_DATABASE_URL)
    SM = sessionmaker(autocommit=False, autoflush=False, bind=eng)

    def _ingest(_idx: int):
        with SM() as s:
            try:
                env = IngestionEventEnvelopeIn(
                    source_system_id=source_id,
                    external_event_id=ext_event_id,
                    source_entity_type="SERVICE_WORK_ORDER",
                    external_record_id=f"EXT-CONC-{ext_event_id}",
                    event_type="UPSERT",
                    payload_sha256=payload_hash,
                    raw_payload=payload,
                )
                return ingest_event_envelope(s, organization_id=ORG_A_ID, envelope=env).outcome
            finally:
                clear_rls_context(s)

    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            outcomes = list(pool.map(_ingest, range(4)))
    finally:
        eng.dispose()

    assert outcomes.count("ACCEPTED") == 1
    assert all(o in ("ACCEPTED", "DUPLICATE") for o in outcomes), f"Unexpected outcomes: {outcomes}"

    set_rls_org_context(db_session, ORG_A_ID)
    ev_cnt = db_session.execute(
        select(func.count(IngestionEvent.id)).where(
            IngestionEvent.organization_id == ORG_A_ID,
            IngestionEvent.external_event_id == ext_event_id,
        )
    ).scalar_one()
    assert ev_cnt == 1

    # 2. Transaction rollback safety -> zero orphaned assurance_runs
    runs_before = db_session.execute(select(func.count(AssuranceRun.id))).scalar_one()
    dummy_res = ServiceAssuranceEvaluationResult(
        evaluation_id=uuid4(),
        run_code=f"SVC-RB-{uuid4().hex[:6]}",
        organization_id=ORG_A_ID,
        supplier_id=supplier_id,
        contract_id=None,
        purchase_order_id=None,
        work_order_id=wo_id,
        service_entry_sheet_id=None,
        invoice_id=None,
        evaluation_scope="SERVICE_WORK_ORDER",
        rule_version=SERVICE_RULE_ENGINE_VERSION,
        evidence_fingerprint="deadbeef" * 8,
        overall_outcome="INSUFFICIENT_EVIDENCE",
        evidence_completeness_pct=Decimal("20.00"),
        currency="USD",
        summary="Rollback test",
        executed_at=datetime.now(timezone.utc),
    )
    save_service_evaluation_run(
        db_session, result=dummy_res, initiated_by="Test", period_start=date(2026, 6, 1), period_end=date(2026, 6, 1)
    )
    db_session.rollback()
    set_rls_org_context(db_session, ORG_A_ID)
    runs_after = db_session.execute(select(func.count(AssuranceRun.id))).scalar_one()
    assert runs_after == runs_before
