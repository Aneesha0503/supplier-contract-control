from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.core.database import set_rls_bypass, set_rls_org_context
from app.seed import ORG_A_ID, ORG_B_ID
from tests.conftest import auth_headers


def test_auth_login_rate_limiting_and_logout_token_revocation(client: TestClient):
    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json()["data"]["status"] == "ok"

    # Unauthenticated request returns standardized 401 envelope
    unauth = client.get("/api/v1/suppliers")
    assert unauth.status_code == 401
    assert unauth.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"

    # 5 failed logins trigger HTTP 429 rate limiting on the 6th attempt
    target_email = "d.chen@apex-manufacturing.com"
    for _ in range(5):
        bad = client.post("/api/v1/auth/login", json={"email": target_email, "password": "wrong"})
        assert bad.status_code == 401
        assert bad.json()["error"]["code"] == "INVALID_CREDENTIALS"

    rate_limited = client.post("/api/v1/auth/login", json={"email": target_email, "password": "wrong"})
    assert rate_limited.status_code == 429
    assert rate_limited.json()["error"]["code"] == "LOGIN_RATE_LIMITED"

    # Valid login + /auth/logout immediately revokes token jti
    vp_headers = auth_headers(client, "c.alvarez@apex-manufacturing.com")
    me_before = client.get("/api/v1/auth/me", headers=vp_headers)
    assert me_before.status_code == 200

    logout_res = client.post("/api/v1/auth/logout", headers=vp_headers)
    assert logout_res.status_code == 200
    assert logout_res.json()["data"]["revoked"] is True

    me_after = client.get("/api/v1/auth/me", headers=vp_headers)
    assert me_after.status_code == 401
    assert me_after.json()["error"]["code"] == "TOKEN_REVOKED"


def test_multi_tenant_api_rls_composite_fk_and_platform_admin_audit(
    client: TestClient, db_session: Session
):
    org_a_headers = auth_headers(client, "c.alvarez@apex-manufacturing.com")
    org_b_headers = auth_headers(client, "e.vance@apex-aerospace.com")
    plat_headers = auth_headers(client, "r.verma@apex-manufacturing.com")

    # 1. API-level isolation
    org_a_suppliers = client.get("/api/v1/suppliers", headers=org_a_headers).json()["data"]
    org_b_suppliers = client.get("/api/v1/suppliers", headers=org_b_headers).json()["data"]
    assert {s["code"] for s in org_a_suppliers} == {"SUP-1001", "SUP-1002"}
    assert {s["code"] for s in org_b_suppliers} == {"SUP-AERO-01"}

    org_a_supplier_id = org_a_suppliers[0]["id"]
    assert client.get(f"/api/v1/suppliers/{org_a_supplier_id}", headers=org_b_headers).status_code == 404

    # 2. Non-Platform-Admin attempting X-Target-Organization-Id header -> 403 CROSS_TENANT_FORBIDDEN
    illegal_header = client.get(
        "/api/v1/suppliers",
        headers={**org_a_headers, "X-Target-Organization-Id": str(ORG_B_ID)},
    )
    assert illegal_header.status_code == 403
    assert illegal_header.json()["error"]["code"] == "CROSS_TENANT_FORBIDDEN"

    # 3. Platform Admin cross-tenant access WITHOUT reason -> 400 CROSS_TENANT_REASON_REQUIRED
    no_reason = client.get(
        "/api/v1/suppliers",
        headers={**plat_headers, "X-Target-Organization-Id": str(ORG_B_ID)},
    )
    assert no_reason.status_code == 400
    assert no_reason.json()["error"]["code"] == "CROSS_TENANT_REASON_REQUIRED"

    # 4. Platform Admin cross-tenant access WITH explicit reason -> succeeds & audits in BOTH orgs
    authorized_cross = client.get(
        "/api/v1/suppliers",
        headers={
            **plat_headers,
            "X-Target-Organization-Id": str(ORG_B_ID),
            "X-Cross-Tenant-Reason": "Ticket INC-4821: Verify Tenant B aerospace supplier onboarding",
        },
    )
    assert authorized_cross.status_code == 200
    assert {s["code"] for s in authorized_cross.json()["data"]} == {"SUP-AERO-01"}

    audit_a = client.get("/api/v1/audit-trail", headers=org_a_headers).json()["data"]
    audit_b = client.get("/api/v1/audit-trail", headers=org_b_headers).json()["data"]
    assert any(a["action"] == "PLATFORM_ADMIN_CROSS_TENANT_ACCESS" for a in audit_a)
    assert any(a["action"] == "PLATFORM_ADMIN_CROSS_TENANT_ACCESS" for a in audit_b)

    # 5. PostgreSQL Row-Level Security (RLS) direct SQL enforcement check
    set_rls_org_context(db_session, ORG_B_ID)
    rls_codes = [
        row[0] for row in db_session.execute(text("SELECT code FROM suppliers")).fetchall()
    ]
    assert rls_codes == ["SUP-AERO-01"]

    # 6. PostgreSQL Composite Foreign Key enforcement check (cross-tenant supplier_id on Org B contract)
    set_rls_bypass(db_session, True)
    with pytest.raises(IntegrityError):
        db_session.execute(
            text(
                """
                INSERT INTO contracts (
                    id, organization_id, supplier_id, contract_number, title, contract_type,
                    status, currency, total_contract_value, ytd_invoiced_spend, effective_date,
                    expiration_date, renewal_notice_days, auto_renew, payment_terms,
                    covered_plants, contract_owner, legal_reviewer, compliance_score_pct,
                    price_schedule, sla_terms, summary, monitoring_enabled
                ) VALUES (
                    :id, :org_b, :org_a_supplier, 'FK-CROSS-ERR', 'Cross Tenant FK Test',
                    'Master Supply Agreement', 'Active', 'USD', 10000.0000, 0.0000,
                    '2026-01-01', '2027-01-01', 60, false, 'Net 30',
                    '[]'::jsonb, 'Owner', 'Legal', 98.00, '[]'::jsonb, '[]'::jsonb, '', true
                )
                """
            ),
            {"id": str(uuid4()), "org_b": str(ORG_B_ID), "org_a_supplier": org_a_supplier_id},
        )
        db_session.flush()
    db_session.rollback()
    set_rls_bypass(db_session, False)


def test_audit_log_immutability_enforced_by_postgresql_trigger(
    client: TestClient, db_session: Session
):
    org_a_headers = auth_headers(client, "c.alvarez@apex-manufacturing.com")
    audit_rows = client.get("/api/v1/audit-trail", headers=org_a_headers).json()["data"]
    assert len(audit_rows) >= 1
    audit_id = audit_rows[0]["id"]

    # Direct SQL UPDATE on audit_logs MUST be rejected by PostgreSQL trigger
    set_rls_org_context(db_session, ORG_A_ID)
    with pytest.raises(DBAPIError) as update_exc:
        db_session.execute(
            text("UPDATE audit_logs SET details = 'tampered' WHERE id = :id"),
            {"id": audit_id},
        )
        db_session.flush()
    assert "append-only" in str(update_exc.value).lower()
    db_session.rollback()

    # Direct SQL DELETE on audit_logs MUST be rejected by PostgreSQL trigger
    set_rls_org_context(db_session, ORG_A_ID)
    with pytest.raises(DBAPIError) as delete_exc:
        db_session.execute(text("DELETE FROM audit_logs WHERE id = :id"), {"id": audit_id})
        db_session.flush()
    assert "append-only" in str(delete_exc.value).lower()
    db_session.rollback()


def test_rbac_and_obligation_verification_gate(client: TestClient):
    auditor_headers = auth_headers(client, "m.klein@apex-manufacturing.com")
    lead_headers = auth_headers(client, "d.chen@apex-manufacturing.com")

    denied = client.post(
        "/api/v1/suppliers",
        headers=auditor_headers,
        json={
            "legalName": "Unauthorized Vendor LLC",
            "code": "SUP-UNAUTH",
            "dunsNumber": "99-999-9999",
            "taxId": "US-99-9999999",
            "category": "Packaging & Logistics",
            "tier": "Approved",
            "country": "United States",
            "region": "North America",
            "headquarters": "Chicago, IL",
            "plantsServed": ["Detroit Powertrain Plant"],
            "annualContractedSpendUsd": 250000,
            "accountOwner": "Marcus Klein",
            "primaryContact": {
                "name": "Test Contact",
                "role": "Sales",
                "email": "test@vendor.example",
                "phone": "+1-555-0100",
            },
            "isoCertifications": ["ISO 9001"],
        },
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "FORBIDDEN_RBAC"

    contracts = client.get("/api/v1/contracts", headers=lead_headers).json()["data"]
    steel_contract = next(c for c in contracts if c["contractNumber"] == "MSA-2026-0041")
    draft_obl = next(
        o for o in steel_contract["obligations"] if o["activationCode"] == "DRAFT_AI_EXTRACTED"
    )

    assert (
        client.post(
            f"/api/v1/contracts/{steel_contract['id']}/obligations/{draft_obl['id']}/verify",
            headers=auditor_headers,
            json={"verificationNote": "Auditor denied"},
        ).status_code
        == 403
    )

    verified = client.post(
        f"/api/v1/contracts/{steel_contract['id']}/obligations/{draft_obl['id']}/verify",
        headers=lead_headers,
        json={"verificationNote": "Verified clause §7.4 against executed PDF."},
    )
    assert verified.status_code == 200
    assert verified.json()["data"]["activationCode"] == "VERIFIED_ACTIVE"


def test_case_fsm_evidence_insufficient_requires_new_verified_evidence(client: TestClient):
    lead_headers = auth_headers(client, "d.chen@apex-manufacturing.com")
    fin_headers = auth_headers(client, "r.sterling@apex-manufacturing.com")

    contracts = client.get("/api/v1/contracts", headers=lead_headers).json()["data"]
    steel_contract = next(c for c in contracts if c["contractNumber"] == "MSA-2026-0041")

    created = client.post(
        "/api/v1/assurance/cases",
        headers=lead_headers,
        json={
            "title": "Hardened FSM Case — Missing GRN & MTC Evidence",
            "supplierId": steel_contract["supplierId"],
            "contractId": steel_contract["id"],
            "domain": "Goods Assurance",
            "severity": "High",
            "claimAmountUsd": 14250.50,
            "targetResolutionDate": (date.today() + timedelta(days=15)).isoformat(),
            "owner": "David Chen",
            "clauseCitations": ["MSA-2026-0041 §4.2"],
            "nextAction": "Request missing GRN and MTC records",
        },
    )
    assert created.status_code == 201
    case_id = created.json()["data"]["id"]

    # Move into EVIDENCE_INSUFFICIENT
    insuff = client.post(
        f"/api/v1/assurance/cases/{case_id}/transition",
        headers=lead_headers,
        json={"targetState": "EVIDENCE_INSUFFICIENT", "reason": "GRN-9921 missing from WMS"},
    )
    assert insuff.status_code == 200
    assert insuff.json()["data"]["classification"] == "EVIDENCE_INSUFFICIENT"

    # HARD BLOCK 1: Cannot jump directly to CONFIRMED_NON_COMPLIANCE (HTTP 409)
    jump_confirm = client.post(
        f"/api/v1/assurance/cases/{case_id}/transition",
        headers=lead_headers,
        json={"targetState": "CONFIRMED_NON_COMPLIANCE", "reason": "Illegal jump"},
    )
    assert jump_confirm.status_code == 409
    assert jump_confirm.json()["error"]["code"] == "EVIDENCE_INSUFFICIENT_BREACH_BLOCKED"

    # HARD BLOCK 2: Cannot jump directly to RECOVERY_PENDING_APPROVAL (HTTP 409)
    jump_rec = client.post(
        f"/api/v1/assurance/cases/{case_id}/transition",
        headers=lead_headers,
        json={"targetState": "RECOVERY_PENDING_APPROVAL", "reason": "Illegal jump"},
    )
    assert jump_rec.status_code == 409
    assert jump_rec.json()["error"]["code"] == "EVIDENCE_INSUFFICIENT_BREACH_BLOCKED"

    # HARD BLOCK 3: Cannot return to UNDER_INVESTIGATION without NEWLY LINKED & VERIFIED evidence (HTTP 409)
    no_new_ev = client.post(
        f"/api/v1/assurance/cases/{case_id}/transition",
        headers=lead_headers,
        json={"targetState": "UNDER_INVESTIGATION", "reason": "Trying to return without new evidence"},
    )
    assert no_new_ev.status_code == 409
    assert no_new_ev.json()["error"]["code"] == "NEW_VERIFIED_EVIDENCE_REQUIRED"

    # Link new evidence, still unverified -> STILL blocked (HTTP 409)
    ev = client.post(
        f"/api/v1/assurance/cases/{case_id}/evidence",
        headers=lead_headers,
        json={
            "fieldLabel": "WMS Goods Receipt Quantity & Invoice Price",
            "contractExpectation": "$142.50 / EA",
            "observedValue": "$156.75 / EA on INV-99401",
            "sourceSystem": "Manhattan WMS",
            "sourceRef": "GRN-9921",
        },
    ).json()["data"]

    still_unverified = client.post(
        f"/api/v1/assurance/cases/{case_id}/transition",
        headers=lead_headers,
        json={"targetState": "UNDER_INVESTIGATION", "reason": "Linked but not yet verified"},
    )
    assert still_unverified.status_code == 409
    assert still_unverified.json()["error"]["code"] == "NEW_VERIFIED_EVIDENCE_REQUIRED"

    # Human-verify the newly linked evidence -> NOW returning to UNDER_INVESTIGATION succeeds!
    assert (
        client.patch(
            f"/api/v1/assurance/cases/{case_id}/evidence/{ev['id']}",
            headers=lead_headers,
            json={"verified": True},
        ).status_code
        == 200
    )

    back_to_inv = client.post(
        f"/api/v1/assurance/cases/{case_id}/transition",
        headers=lead_headers,
        json={"targetState": "UNDER_INVESTIGATION", "reason": "GRN-9921 linked and human-verified"},
    )
    assert back_to_inv.status_code == 200

    # Complete full lifecycle through CONFIRMED -> RECOVERY_PENDING -> RECOVERY_APPROVED -> RESOLVED -> CLOSED
    assert (
        client.post(
            f"/api/v1/assurance/cases/{case_id}/transition",
            headers=lead_headers,
            json={"targetState": "CONFIRMED_NON_COMPLIANCE", "reason": "Evidence verified"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/assurance/cases/{case_id}/transition",
            headers=lead_headers,
            json={"targetState": "RECOVERY_PENDING_APPROVAL", "reason": "Route to Finance"},
        ).status_code
        == 200
    )

    wf = client.post(
        "/api/v1/workflows/approvals",
        headers=lead_headers,
        json={
            "caseId": case_id,
            "title": "Approve $14,250.50 Credit Note",
            "workflowType": "Recovery Claim Issuance",
            "supplierName": steel_contract["supplierName"],
            "contractNumber": steel_contract["contractNumber"],
            "amountUsd": 14250.50,
            "approverRole": "FINANCE_CONTROLLER",
            "assignedApprover": "Richard Sterling",
        },
    ).json()["data"]

    assert (
        client.patch(
            f"/api/v1/workflows/approvals/{wf['id']}",
            headers=fin_headers,
            json={"status": "Approved", "decisionNote": "Independent finance approval"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/assurance/cases/{case_id}/transition",
            headers=fin_headers,
            json={"targetState": "RECOVERY_APPROVED", "reason": "Finance approved"},
        ).status_code
        == 200
    )

    # Record settlement with exact Decimal + signed negative commercial adjustment
    settlement = client.post(
        f"/api/v1/assurance/cases/{case_id}/settlement",
        headers=fin_headers,
        json={
            "mechanism": "Credit Note",
            "currency": "USD",
            "recoveredAmountUsd": 14000.50,
            "adjustmentAmountUsd": -250.00,
            "settlementRef": "SIM-CM-2026-4401",
            "isSimulated": True,
        },
    )
    assert settlement.status_code == 201
    assert Decimal(settlement.json()["data"]["adjustmentAmountExact"]) == Decimal("-250.0000")
    assert Decimal(settlement.json()["data"]["recoveredAmountExact"]) == Decimal("14000.5000")

    assert (
        client.post(
            f"/api/v1/assurance/cases/{case_id}/transition",
            headers=fin_headers,
            json={"targetState": "RESOLVED", "reason": "Settlement recorded"},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/assurance/cases/{case_id}/capa",
            headers=lead_headers,
            json={"capaCompleted": True},
        ).status_code
        == 200
    )
    closed = client.post(
        f"/api/v1/assurance/cases/{case_id}/transition",
        headers=fin_headers,
        json={"targetState": "CLOSED", "reason": "All 4 Verified Closure Gates satisfied"},
    )
    assert closed.status_code == 200
    assert closed.json()["data"]["lifecycleState"] == "CLOSED"

    # Terminal state rejects transitions with HTTP 409
    assert (
        client.post(
            f"/api/v1/assurance/cases/{case_id}/transition",
            headers=fin_headers,
            json={"targetState": "UNDER_INVESTIGATION", "reason": "Reopen"},
        ).status_code
        == 409
    )


def test_segregation_of_duties_and_idempotency(client: TestClient):
    vp_headers = auth_headers(client, "c.alvarez@apex-manufacturing.com")
    fin_headers = auth_headers(client, "r.sterling@apex-manufacturing.com")

    wf = client.post(
        "/api/v1/workflows/approvals",
        headers=vp_headers,
        json={
            "title": "SoD Hardening Test Workflow",
            "workflowType": "Recovery Claim Issuance",
            "supplierName": "Midwest Precision Alloys Corp.",
            "contractNumber": "MSA-2026-0041",
            "amountUsd": 62000.00,
            "approverRole": "FINANCE_CONTROLLER",
            "assignedApprover": "Richard Sterling",
        },
    ).json()["data"]

    # Self-approval blocked (403 SOD_VIOLATION)
    self_app = client.patch(
        f"/api/v1/workflows/approvals/{wf['id']}",
        headers=vp_headers,
        json={"status": "Approved", "decisionNote": "Self-approval attempt"},
    )
    assert self_app.status_code == 403
    assert self_app.json()["error"]["code"] == "SOD_VIOLATION"

    # Independent Finance Controller approves
    ok = client.patch(
        f"/api/v1/workflows/approvals/{wf['id']}",
        headers=fin_headers,
        json={"status": "Approved", "decisionNote": "Independent sign-off"},
    )
    assert ok.status_code == 200

    # Organization-scoped Idempotency-Key safe replay + 409 conflict
    payload = {
        "legalName": "Great Lakes Precision Castings Inc.",
        "code": "SUP-IDEM-PG1",
        "dunsNumber": "12-345-6789",
        "taxId": "US-38-7654321",
        "category": "Precision Machining & Components",
        "tier": "Preferred",
        "country": "United States",
        "region": "North America",
        "headquarters": "Toledo, OH",
        "plantsServed": ["Ohio Assembly & Stamping"],
        "annualContractedSpendUsd": 1234567.89,
        "accountOwner": "Catherine Alvarez",
        "primaryContact": {
            "name": "Laura Chen",
            "role": "VP Sales",
            "email": "laura@greatlakes.example",
            "phone": "+1-419-555-0199",
        },
        "isoCertifications": ["ISO 9001:2015"],
    }
    idem_headers = {**vp_headers, "Idempotency-Key": "pg-idem-supplier-001"}
    r1 = client.post("/api/v1/suppliers", headers=idem_headers, json=payload)
    r2 = client.post("/api/v1/suppliers", headers=idem_headers, json=payload)
    assert r1.status_code == 201 and r2.status_code == 201
    assert r1.json()["data"]["id"] == r2.json()["data"]["id"]

    r3 = client.post(
        "/api/v1/suppliers",
        headers=idem_headers,
        json={**payload, "legalName": "Altered Name"},
    )
    assert r3.status_code == 409
    assert r3.json()["error"]["code"] == "IDEMPOTENCY_KEY_CONFLICT"
