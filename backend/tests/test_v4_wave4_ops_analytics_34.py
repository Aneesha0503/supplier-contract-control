"""SCC V4 Wave 4 (Migration 0017) — Durable Assurance Findings & M:N Cases (GAP-03),
A01/X15 Credit Entitlements & Append-Only Applications, Outbound Communication (GAP-07),
Continuous Monitoring (GAP-06), and Governed Spend Facts (GAP-08/D12) Proof Suite.
"""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker

from app.core.database import Base, get_db, set_rls_org_context
from app.core.db_privileges import validate_all_tables_classified
from app.core.security import CurrentUser, get_current_user
from app.main import create_app
from app.models.entities import Organization
from app.models.v4_assurance_ops_analytics import (
    V4CommunicationMessageORM,
    V4CreditApplicationORM,
    V4CreditEntitlementORM,
    V4FindingORM,
    V4MonitoringRuleORM,
    V4SpendFactORM,
)

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _run_alembic(db_url: str, *args: str) -> subprocess.CompletedProcess[str]:
    alembic_exe = Path(sys.executable).parent / ("alembic.exe" if os.name == "nt" else "alembic")
    env = {**os.environ, "DATABASE_URL": db_url}
    return subprocess.run(
        [str(alembic_exe), *args],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _create_ephemeral_db() -> tuple[str, str, str, str]:
    db_name = f"scc_v4w4_{uuid4().hex[:8]}"
    pg_host = os.environ.get("PGHOST", "localhost")
    pg_port = os.environ.get("PGPORT", "5432")
    maint_url = f"postgresql+psycopg://postgres:postgres@{pg_host}:{pg_port}/postgres"
    admin_url = f"postgresql+psycopg://postgres:postgres@{pg_host}:{pg_port}/{db_name}"
    app_url = f"postgresql+psycopg://scc_app:scc_app_password@{pg_host}:{pg_port}/{db_name}"
    eng = create_engine(maint_url, isolation_level="AUTOCOMMIT", future=True)
    with eng.connect() as c:
        c.execute(text(f'CREATE DATABASE "{db_name}" OWNER postgres'))
    eng.dispose()
    return db_name, maint_url, admin_url, app_url


def _drop_ephemeral_db(db_name: str, maint_url: str) -> None:
    eng = create_engine(maint_url, isolation_level="AUTOCOMMIT", future=True)
    with eng.connect() as c:
        c.execute(
            text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = :d AND pid <> pg_backend_pid()"
            ),
            {"d": db_name},
        )
        c.execute(text(f'DROP DATABASE IF EXISTS "{db_name}"'))
    eng.dispose()


@pytest.fixture(scope="module")
def disposable_pg_0017():
    db_name, maint_url, admin_url, app_url = _create_ephemeral_db()
    try:
        r17 = _run_alembic(admin_url, "upgrade", "0017_v4_assurance_ops_analytics")
        assert r17.returncode == 0, f"Upgrade to 0017 failed:\n{r17.stdout}\n{r17.stderr}"
        yield {"admin_url": admin_url, "app_url": app_url}
    finally:
        _drop_ephemeral_db(db_name, maint_url)


def test_01_migration_0017_downgrade_reupgrade_and_108_table_parity(disposable_pg_0017):
    admin_url = disposable_pg_0017["admin_url"]
    r_down = _run_alembic(admin_url, "downgrade", "0016_v4_contracts_docs")
    assert r_down.returncode == 0, f"Downgrade 0017->0016 failed:\n{r_down.stderr}"
    r_reup = _run_alembic(admin_url, "upgrade", "0017_v4_assurance_ops_analytics")
    assert r_reup.returncode == 0, f"Re-upgrade 0016->0017 failed:\n{r_reup.stderr}"

    adm = create_engine(admin_url, future=True)
    with adm.connect() as c:
        tbls = set(
            c.execute(
                text("SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'")
            ).scalars().all()
        )
        specs = validate_all_tables_classified(tbls)
        assert len(specs) == 108, f"Expected 108 classified application tables, got {len(specs)}"
        assert (tbls - {"alembic_version"}).issubset(set(Base.metadata.tables.keys()))
    adm.dispose()


def test_02_a01_credit_recovery_findings_comm_monitoring_spend_and_rls(disposable_pg_0017):
    adm = create_engine(disposable_pg_0017["admin_url"], future=True)
    app_eng = create_engine(disposable_pg_0017["app_url"], future=True)
    AdmSess = sessionmaker(bind=adm, future=True)
    AppSess = sessionmaker(bind=app_eng, future=True)

    org_a, org_b = uuid4(), uuid4()
    with AdmSess() as s:
        s.add_all([
            Organization(id=org_a, name="OEM Ops A", code=f"OPSA-{org_a.hex[:6]}"),
            Organization(id=org_b, name="OEM Ops B", code=f"OPSB-{org_b.hex[:6]}"),
        ])
        s.commit()

    user_a = CurrentUser(
        id=uuid4(),
        organization_id=org_a,
        home_organization_id=org_a,
        email="controller@opsa.local",
        full_name="Plant Controller",
        title="Controller",
        role="ADMIN",
        jti=uuid4().hex,
        token_exp=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    api = create_app()

    def _override_db():
        with AppSess() as sess:
            yield sess

    api.dependency_overrides[get_db] = _override_db
    api.dependency_overrides[get_current_user] = lambda: user_a
    client = TestClient(api)

    # 1. Durable V4 Finding (GAP-03)
    r_f = client.post(
        "/api/v1/v4/operations/findings",
        json={
            "run_code": "RUN-2026-C01-01",
            "finding_code": "FND-2026-0001",
            "rule_id": "RULE-C01-PRICE",
            "scenario_code": "C01",
            "severity": "CRITICAL",
            "financial_exposure_amount": "15000.0000",
            "currency_code": "USD",
            "explanation": "Invoice billed at pre-amendment rate; $15,000 overcharge.",
        },
    )
    assert r_f.status_code == 201
    finding_id = r_f.json()["data"]["id"]

    # 2. A01 / X15 Credit Entitlement + Partial Application + Over-application rejection
    r_ce = client.post(
        "/api/v1/v4/operations/credit-entitlements",
        json={
            "entitlement_code": "CRED-2026-001",
            "entitled_amount": "15000.0000",
            "currency_code": "USD",
            "due_date": "2026-08-31",
            "finding_id": finding_id,
        },
    )
    assert r_ce.status_code == 201
    ce_id = r_ce.json()["data"]["id"]

    r_app1 = client.post(
        f"/api/v1/v4/operations/credit-entitlements/{ce_id}/apply",
        json={"credit_note_number": "CN-9001", "applied_amount": "6000.0000"},
    )
    assert r_app1.status_code == 201
    assert r_app1.json()["data"]["status"] == "PARTIALLY_APPLIED"
    assert Decimal(r_app1.json()["data"]["remainingAmount"]) == Decimal("9000.0000")
    app1_id = r_app1.json()["data"]["applicationId"]

    # Over-applying (> $9,000 remaining) MUST fail 422!
    r_over = client.post(
        f"/api/v1/v4/operations/credit-entitlements/{ce_id}/apply",
        json={"credit_note_number": "CN-9002", "applied_amount": "10000.0000"},
    )
    assert r_over.status_code == 422

    # Append-only trigger on v4_credit_applications MUST reject UPDATE under scc_app!
    with AppSess() as s:
        set_rls_org_context(s, org_a)
        with pytest.raises(DBAPIError):
            s.execute(text("UPDATE v4_credit_applications SET applied_amount = 1 WHERE id = :id"), {"id": app1_id})
            s.commit()
        s.rollback()

    # 3. Outbound Communication (GAP-07)
    r_comm = client.post(
        "/api/v1/v4/operations/communications/outbound",
        json={
            "thread_code": "THR-2026-001",
            "subject": "Credit Note Balance Clarification — CRED-2026-001",
            "recipient_addresses": ["ar@supplier.example"],
            "body_text": "Please confirm credit note issuance for remaining $9,000.00 balance.",
        },
    )
    assert r_comm.status_code == 201 and r_comm.json()["data"]["direction"] == "OUTBOUND"

    # 4. Continuous Monitoring Rule (GAP-06)
    r_mon = client.post(
        "/api/v1/v4/operations/monitoring/rules",
        json={"rule_code": "MON-CERT-30D", "name": "IATF 16949 30-Day Expiry Alert", "monitor_type": "CERT_EXPIRY", "lead_time_days": 30, "severity": "HIGH"},
    )
    assert r_mon.status_code == 201

    # 5. Governed Spend Fact (GAP-08 / D12)
    r_sf = client.post(
        "/api/v1/v4/operations/analytics/spend-facts",
        json={
            "period_month": "2026-07",
            "currency_code": "USD",
            "po_committed_amount": "120000.0000",
            "grn_accepted_amount": "115000.0000",
            "invoiced_amount": "115000.0000",
            "credited_amount": "6000.0000",
            "paid_amount": "109000.0000",
        },
    )
    assert r_sf.status_code == 201
    assert Decimal(r_sf.json()["data"]["netReconciledSpend"]) == Decimal("109000.0000")

    # Cross-tenant RLS isolation: Tenant B sees 0 records across all Wave 4 tables
    with AppSess() as s_b:
        set_rls_org_context(s_b, org_b)
        assert s_b.scalar(select(func.count()).select_from(V4FindingORM)) == 0
        assert s_b.scalar(select(func.count()).select_from(V4CreditEntitlementORM)) == 0
        assert s_b.scalar(select(func.count()).select_from(V4CreditApplicationORM)) == 0
        assert s_b.scalar(select(func.count()).select_from(V4CommunicationMessageORM)) == 0
        assert s_b.scalar(select(func.count()).select_from(V4MonitoringRuleORM)) == 0
        assert s_b.scalar(select(func.count()).select_from(V4SpendFactORM)) == 0

    adm.dispose()
    app_eng.dispose()
