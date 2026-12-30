"""End-to-End Deterministic V4 Domain Rules Verification (C02, C05, P02, Q02) on Live PostgreSQL."""
from __future__ import annotations

from datetime import date
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db, set_rls_org_context
from app.core.security import CurrentUser, get_current_user
from app.main import create_app
from app.models.entities import AuditLog, Organization, User
from app.models.v4_assurance_ops_analytics import V4FindingORM
from app.models.v4_core_domains_complete import V4EvidenceAssessmentsORM


def test_v4_deterministic_rules_c02_c05_p02_q02(db_session: Session) -> None:
    org = db_session.scalar(select(Organization).limit(1))
    assert org is not None
    org_id = org.id
    set_rls_org_context(db_session, org_id)

    vp_id = uuid4()
    db_session.add(
        User(
            id=vp_id,
            organization_id=org_id,
            email=f"vp.rules.{vp_id.hex[:6]}@scc.test",
            full_name="VP Rules Tester",
            title="VP Procurement",
            role="VP_PROCUREMENT",
            password_hash="test_hash",
            is_active=True,
        )
    )
    db_session.flush()

    vp_user = CurrentUser(
        id=vp_id,
        organization_id=org_id,
        home_organization_id=org_id,
        email=f"vp.rules.{vp_id.hex[:6]}@scc.test",
        full_name="VP Rules Tester",
        title="VP Procurement",
        role="VP_PROCUREMENT",
        jti=f"jti_{uuid4().hex[:8]}",
        token_exp=9999999999,
    )

    app = create_app()
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_current_user] = lambda: vp_user
    client = TestClient(app)

    # 1. Seed C02 Volume Rebate Program: spend 1,000,000 >= threshold 500,000, rate 3.5%, credited 10,000 -> leakage 25,000.0000
    r_c02 = client.post(
        "/api/v1/v4/domains/v4_rebate_programs",
        json={
            "record_code": f"REB-{uuid4().hex[:6]}",
            "name": "Annual Tier-1 Steel Rebate",
            "currency_code": "USD",
            "amount_value": "1000000.0000",
            "quantity_value": "500000.0000",
            "rate_or_score": "3.500000",
            "attributes_json": {"credited_rebate_amount": "10000.0000"},
        },
    )
    assert r_c02.status_code == 201, r_c02.text

    # 2. Seed C05 Tooling Amortization Overcharge: cap 10,000 units, billed 12,500 units, surcharge 4.20 -> overcharge 10,500.0000
    r_c05 = client.post(
        "/api/v1/v4/domains/v4_commercial_schedules",
        json={
            "record_code": f"TOOL-{uuid4().hex[:6]}",
            "name": "Die-Cast Tooling Amortization",
            "currency_code": "USD",
            "quantity_value": "10000.0000",
            "rate_or_score": "4.200000",
            "attributes_json": {"billed_units": "12500.0000"},
        },
    )
    assert r_c05.status_code == 201, r_c05.text

    # 3. Seed P02 Late Delivery SLA Penalty: 5 days late on 200,000 @ 0.5%/day -> penalty 5,000.0000
    r_p02 = client.post(
        "/api/v1/v4/domains/v4_purchase_order_schedules",
        json={
            "record_code": f"POSCH-{uuid4().hex[:6]}",
            "name": "Powertrain Axle Delivery",
            "currency_code": "USD",
            "amount_value": "200000.0000",
            "rate_or_score": "0.500000",
            "effective_from": "2026-12-01",
            "effective_to": "2026-12-06",
        },
    )
    assert r_p02.status_code == 201, r_p02.text

    # 4. Seed Q02 Expired IATF Quality Certificate + 40 defective units @ 125.00 -> exposure 5,000.0000
    r_q02 = client.post(
        "/api/v1/v4/domains/v4_quality_certificates",
        json={
            "record_code": f"IATF-{uuid4().hex[:6]}",
            "name": "IATF 16949 Plant Cert",
            "currency_code": "USD",
            "amount_value": "125.0000",
            "quantity_value": "40.0000",
            "effective_to": "2026-11-30",
        },
    )
    assert r_q02.status_code == 201, r_q02.text

    # 5. Execute all 4 deterministic V4 rules via live API
    r_eval = client.post(
        "/api/v1/v4/domains/evaluate/rules",
        json={"as_of_date": date(2026, 12, 30).isoformat(), "scenarios": ["C02", "C05", "P02", "Q02"]},
    )
    assert r_eval.status_code == 201, r_eval.text
    data = r_eval.json()["data"]
    assert data["findingsCount"] == 4
    assert data["totalExposureAmount"] == "45500.0000"  # 25000 + 10500 + 5000 + 5000
    by_scn = {f["scenarioCode"]: f["financialExposureAmount"] for f in data["findings"]}
    assert by_scn == {
        "C02": "25000.0000",
        "C05": "10500.0000",
        "P02": "5000.0000",
        "Q02": "5000.0000",
    }

    # Verify durable PostgreSQL persistence in v4_findings, v4_evidence_assessments, and audit_logs
    persisted_findings = db_session.scalars(
        select(V4FindingORM).where(V4FindingORM.organization_id == org_id)
    ).all()
    assert len(persisted_findings) >= 4
    persisted_ev = db_session.scalars(
        select(V4EvidenceAssessmentsORM).where(V4EvidenceAssessmentsORM.organization_id == org_id)
    ).all()
    assert len(persisted_ev) >= 4
    audit_row = db_session.scalar(
        select(AuditLog).where(
            AuditLog.organization_id == org_id,
            AuditLog.action == "V4_DETERMINISTIC_RULES_EXECUTED",
            AuditLog.entity_ref == data["runCode"],
        )
    )
    assert audit_row is not None
