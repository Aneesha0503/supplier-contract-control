"""Task 2D.2b — Services Assurance FastAPI Endpoints, RBAC, Tenant Isolation & Audit Test Suite.

Covers all 11 endpoints under `/api/v1/assurance/services`:
  - GET  /rules
  - POST /evaluate/work-orders/{work_order_id}
  - POST /evaluate/entry-sheets/{entry_sheet_id}
  - POST /evaluate/invoices/{invoice_id}
  - GET  /evaluations (with limit/offset pagination & total)
  - GET  /evaluations/{evaluation_id}
  - GET  /evaluations/{evaluation_id}/findings
  - GET  /evaluations/{evaluation_id}/exposure
  - GET  /evaluations/{evaluation_id}/sla
  - GET  /evaluations/{evaluation_id}/trace
  - GET  /evaluations/{evaluation_id}/evidence

Also verifies:
  - Unauthenticated 401 and RBAC 403 (`ORG_ADMIN` lacks `investigation:run_on_demand`).
  - Cross-tenant 404 isolation (Org B cannot evaluate or read Org A's evaluations).
  - Append-only audit log written with `SERVICES_ASSURANCE_EVALUATED`.
  - Deterministic repeat evaluation (`reusedExistingRun=True`) & `forceNewRun=True`.
  - Evidence fingerprint change creates a new evaluation run.
  - Zero source-record mutations during evaluation.
  - Unsupported rule version returns 400.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import set_rls_org_context
from app.models.entities import AuditLog
from app.models.services import ServiceWorkOrder
from app.seed import ORG_A_ID
from tests.conftest import auth_headers
from tests.test_services_assurance_engine_2d2b import _add_invoice, _add_ses, _setup_base


def test_services_assurance_api_endpoints_and_pagination(client: TestClient, db_session: Session):
    vp_a = auth_headers(client, "c.alvarez@apex-manufacturing.com")

    # 1. GET /rules
    r_rules = client.get("/api/v1/assurance/services/rules", headers=vp_a)
    assert r_rules.status_code == 200
    assert len(r_rules.json()["data"]) == 61
    r_sla_rules = client.get("/api/v1/assurance/services/rules?category=SLA", headers=vp_a)
    assert r_sla_rules.status_code == 200
    assert len(r_sla_rules.json()["data"]) == 14

    # Seed WO + SES + Invoice
    ctx = _setup_base(db_session, ordered_qty=Decimal("8"), rate=Decimal("100.00"))
    ses_id, sl_id = _add_ses(db_session, ctx, sub=Decimal("8"), acc=Decimal("8"), unit_rate=Decimal("100.00"))
    inv_id = _add_invoice(db_session, ctx, lines=[{"qty": 8, "price": 100, "subtotal": 800, "ses_line_id": sl_id}])
    wo_before = db_session.get(ServiceWorkOrder, ctx["wo_id"])
    assert wo_before is not None
    wo_updated_before = wo_before.updated_at
    wo_status_before = wo_before.work_order_status
    db_session.commit()

    # 2. POST /evaluate/work-orders/{id}
    r_wo = client.post(f"/api/v1/assurance/services/evaluate/work-orders/{ctx['wo_id']}", headers=vp_a)
    assert r_wo.status_code == 200, r_wo.text
    d_wo = r_wo.json()["data"]
    assert d_wo["reusedExistingRun"] is False
    assert d_wo["evaluationScope"] == "SERVICE_WORK_ORDER"
    assert d_wo["overallOutcome"] == "COMPLIANT"
    eval_id = d_wo["evaluationId"]
    fp1 = d_wo["evidenceFingerprint"]

    # Repeat evaluation -> reusedExistingRun=True
    r_wo2 = client.post(f"/api/v1/assurance/services/evaluate/work-orders/{ctx['wo_id']}", headers=vp_a)
    assert r_wo2.status_code == 200
    assert r_wo2.json()["data"]["reusedExistingRun"] is True
    assert r_wo2.json()["data"]["evaluationId"] == eval_id

    # forceNewRun -> new run ID, same fingerprint
    r_wo3 = client.post(
        f"/api/v1/assurance/services/evaluate/work-orders/{ctx['wo_id']}",
        headers=vp_a,
        json={"forceNewRun": True},
    )
    assert r_wo3.status_code == 200
    assert r_wo3.json()["data"]["reusedExistingRun"] is False
    assert r_wo3.json()["data"]["evaluationId"] != eval_id
    assert r_wo3.json()["data"]["evidenceFingerprint"] == fp1

    # Unsupported rule version -> 400
    r_bad = client.post(
        f"/api/v1/assurance/services/evaluate/work-orders/{ctx['wo_id']}",
        headers=vp_a,
        json={"ruleVersion": "99.v9"},
    )
    assert r_bad.status_code == 400

    # 3. POST /evaluate/entry-sheets/{id} & 4. POST /evaluate/invoices/{id}
    r_ses = client.post(f"/api/v1/assurance/services/evaluate/entry-sheets/{ses_id}", headers=vp_a)
    assert r_ses.status_code == 200, r_ses.text
    assert r_ses.json()["data"]["evaluationScope"] == "SERVICE_ENTRY_SHEET"

    r_inv = client.post(f"/api/v1/assurance/services/evaluate/invoices/{inv_id}", headers=vp_a)
    assert r_inv.status_code == 200, r_inv.text
    assert r_inv.json()["data"]["evaluationScope"] == "SERVICE_INVOICE"

    # 5. GET /evaluations with pagination
    r_list = client.get("/api/v1/assurance/services/evaluations?limit=2&offset=0", headers=vp_a)
    assert r_list.status_code == 200
    lst = r_list.json()["data"]
    assert lst["total"] >= 4
    assert len(lst["items"]) == 2
    r_list2 = client.get("/api/v1/assurance/services/evaluations?limit=2&offset=2", headers=vp_a)
    assert len(r_list2.json()["data"]["items"]) == 2
    ids_p1 = {x["evaluationId"] for x in lst["items"]}
    ids_p2 = {x["evaluationId"] for x in r_list2.json()["data"]["items"]}
    assert ids_p1.isdisjoint(ids_p2)

    # 6-11. Sub-resource endpoints
    assert client.get(f"/api/v1/assurance/services/evaluations/{eval_id}", headers=vp_a).status_code == 200
    r_find = client.get(f"/api/v1/assurance/services/evaluations/{eval_id}/findings", headers=vp_a)
    assert r_find.status_code == 200 and len(r_find.json()["data"]) == 61
    r_exp = client.get(f"/api/v1/assurance/services/evaluations/{eval_id}/exposure", headers=vp_a)
    assert r_exp.status_code == 200 and r_exp.json()["data"]["exposure"]["supportedInvoiceAmount"] == "800.0000"
    r_sla = client.get(f"/api/v1/assurance/services/evaluations/{eval_id}/sla", headers=vp_a)
    assert r_sla.status_code == 200 and "slaMeasurements" in r_sla.json()["data"]
    r_tr = client.get(f"/api/v1/assurance/services/evaluations/{eval_id}/trace", headers=vp_a)
    assert r_tr.status_code == 200 and len(r_tr.json()["data"]["calculationTrace"]) >= 3
    r_ev = client.get(f"/api/v1/assurance/services/evaluations/{eval_id}/evidence", headers=vp_a)
    assert r_ev.status_code == 200 and len(r_ev.json()["data"]["evidenceItems"]) >= 3

    # Verify zero source record mutation & audit log entry
    set_rls_org_context(db_session, ORG_A_ID)
    wo_after = db_session.get(ServiceWorkOrder, ctx["wo_id"])
    assert wo_after is not None
    assert wo_after.updated_at == wo_updated_before
    assert wo_after.work_order_status == wo_status_before
    audit_cnt = db_session.execute(
        select(func.count(AuditLog.id)).where(
            AuditLog.organization_id == ORG_A_ID,
            AuditLog.action == "SERVICES_ASSURANCE_EVALUATED",
        )
    ).scalar_one()
    assert audit_cnt >= 4

    # Fingerprint change when source evidence changes
    wo_after.estimated_amount = Decimal("2500.0000")
    db_session.commit()
    r_wo4 = client.post(f"/api/v1/assurance/services/evaluate/work-orders/{ctx['wo_id']}", headers=vp_a)
    assert r_wo4.status_code == 200
    assert r_wo4.json()["data"]["reusedExistingRun"] is False
    assert r_wo4.json()["data"]["evidenceFingerprint"] != fp1


def test_services_assurance_rbac_and_tenant_isolation(client: TestClient, db_session: Session):
    vp_a = auth_headers(client, "c.alvarez@apex-manufacturing.com")
    admin_a = auth_headers(client, "s.lindholm@apex-manufacturing.com")  # ORG_ADMIN -> no investigation:run_on_demand
    vp_b = auth_headers(client, "e.vance@apex-aerospace.com")

    ctx = _setup_base(db_session)
    db_session.commit()

    # Unauthenticated -> 401
    assert client.get("/api/v1/assurance/services/rules").status_code == 401
    assert client.post(f"/api/v1/assurance/services/evaluate/work-orders/{ctx['wo_id']}").status_code == 401

    # RBAC 403 for ORG_ADMIN on POST /evaluate/*
    assert client.post(f"/api/v1/assurance/services/evaluate/work-orders/{ctx['wo_id']}", headers=admin_a).status_code == 403

    # Org A evaluates successfully
    r_ok = client.post(f"/api/v1/assurance/services/evaluate/work-orders/{ctx['wo_id']}", headers=vp_a)
    assert r_ok.status_code == 200
    eval_id = r_ok.json()["data"]["evaluationId"]

    # Org B cross-tenant isolation -> 404 (no record disclosure)
    assert client.post(f"/api/v1/assurance/services/evaluate/work-orders/{ctx['wo_id']}", headers=vp_b).status_code == 404
    assert client.get(f"/api/v1/assurance/services/evaluations/{eval_id}", headers=vp_b).status_code == 404
    assert client.get(f"/api/v1/assurance/services/evaluations/{eval_id}/findings", headers=vp_b).status_code == 404
    assert client.get(f"/api/v1/assurance/services/evaluations/{eval_id}/exposure", headers=vp_b).status_code == 404
    assert client.get(f"/api/v1/assurance/services/evaluations/{eval_id}/sla", headers=vp_b).status_code == 404
    assert client.get(f"/api/v1/assurance/services/evaluations/{eval_id}/trace", headers=vp_b).status_code == 404
    assert client.get(f"/api/v1/assurance/services/evaluations/{eval_id}/evidence", headers=vp_b).status_code == 404
    assert client.get("/api/v1/assurance/services/evaluations", headers=vp_b).json()["data"]["total"] == 0


def test_f6_concurrent_evaluation_repeatability_and_rule_version(db_session: Session, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from sqlalchemy.orm import sessionmaker

    from app.core.database import clear_rls_context, create_db_engine
    from app.models.entities import AssuranceRun
    from app.modules.assurance.services import engine as svc_engine
    from app.modules.assurance.services.engine import evaluate_work_order
    from tests.conftest import TEST_DATABASE_URL

    ctx = _setup_base(db_session, ordered_qty=Decimal("5"), rate=Decimal("100.00"))
    _, sl_id = _add_ses(db_session, ctx, sub=Decimal("5"), acc=Decimal("5"), unit_rate=Decimal("100.00"))
    _add_invoice(db_session, ctx, lines=[{"qty": 5, "price": 100, "subtotal": 500, "ses_line_id": sl_id}])
    wo_id = ctx["wo_id"]
    db_session.commit()

    # 4 truly concurrent independent PostgreSQL sessions using a dedicated disposable engine
    concurrent_engine = create_db_engine(TEST_DATABASE_URL)
    SessionMaker = sessionmaker(autocommit=False, autoflush=False, bind=concurrent_engine)

    def _run_once(_idx: int) -> dict:
        with SessionMaker() as s:
            try:
                return evaluate_work_order(s, organization_id=ORG_A_ID, work_order_id=wo_id, persist=True)
            finally:
                clear_rls_context(s)

    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(_run_once, range(4)))
    finally:
        concurrent_engine.dispose()

    eval_ids = {r["evaluationId"] for r in results}
    assert len(eval_ids) == 1, f"Expected 1 deduplicated evaluationId across concurrent threads, got {eval_ids}"
    fresh_count = sum(1 for r in results if r["reusedExistingRun"] is False)
    reused_count = sum(1 for r in results if r["reusedExistingRun"] is True)
    assert fresh_count == 1 and reused_count == 3

    set_rls_org_context(db_session, ORG_A_ID)
    run_count = db_session.execute(
        select(func.count(AssuranceRun.id)).where(
            AssuranceRun.organization_id == ORG_A_ID,
            AssuranceRun.work_order_id == wo_id,
        )
    ).scalar_one()
    assert run_count == 1

    # Distinct rule version produces a distinct evaluation run
    monkeypatch.setattr(svc_engine, "SUPPORTED_SERVICE_RULE_VERSIONS", ("2d2b.v1", "2d2b.v2-test"))
    r_v2 = evaluate_work_order(
        db_session, organization_id=ORG_A_ID, work_order_id=wo_id, rule_version="2d2b.v2-test", persist=True
    )
    assert r_v2["reusedExistingRun"] is False
    assert r_v2["evaluationId"] not in eval_ids
    assert r_v2["ruleVersion"] == "2d2b.v2-test"
