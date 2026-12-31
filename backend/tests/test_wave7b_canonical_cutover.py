"""WP-30C Wave 7B — Canonical 21-Domain ORM, Repository, API & E2E Workflow Verification.

Runs under least-privilege `scc_app` (`NOBYPASSRLS`) with `app.current_tenant_id` forced RLS.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import sessionmaker

from app.core.database import get_db, set_rls_org_context
from app.core.security import CurrentUser, get_current_user
from app.main import app
from app.models.v4_canonical_schemas import (
    CanonicalAssuranceCase,
    CanonicalConfigurationSet,
    CanonicalContract,
    CanonicalContractAmendment,
    CanonicalContractVersion,
    CanonicalDocumentAsset,
    CanonicalEvaluationResult,
    CanonicalEvaluationRun,
    CanonicalEvidenceItem,
    CanonicalInvoice,
    CanonicalLegalEntity,
    CanonicalMaintenanceWorkOrder,
    CanonicalMetricSnapshot,
    CanonicalObligation,
    CanonicalPurchaseOrder,
    CanonicalQualityInspection,
    CanonicalRiskExposure,
    CanonicalServiceEntry,
    CanonicalServiceEntryLine,
    CanonicalSite,
    CanonicalSupplier,
    CanonicalV4Base,
)
from app.repositories.canonical_v4_repository import CanonicalV4Repository

APP_URL = os.environ.get(
    "SCC_B1_APP_URL",
    "postgresql+psycopg://scc_app:scc_app_password@127.0.0.1:5432/scc_v4_wp30c_sandbox",
)
DBA_URL = os.environ.get(
    "SCC_B1_DBA_URL",
    "postgresql+psycopg://postgres:scc_dev_password@127.0.0.1:5432/scc_v4_wp30c_sandbox",
)


@pytest.fixture(scope="module")
def w7b_ctx():
    dba = create_engine(DBA_URL, future=True)
    app_eng = create_engine(APP_URL, future=True)
    with dba.connect() as conn:
        rows = conn.execute(
            text("SELECT id, name FROM platform.tenants ORDER BY name DESC")
        ).fetchall()
        assert len(rows) >= 2
        tenant_a, tenant_b = rows[0][0], rows[1][0]
        user_a = conn.execute(
            text("SELECT id, email FROM public.users WHERE organization_id = :o LIMIT 1"),
            {"o": tenant_a},
        ).fetchone()
    yield {
        "app_eng": app_eng,
        "tenant_a": tenant_a,
        "tenant_b": tenant_b,
        "user_a_id": user_a[0],
        "user_a_email": user_a[1],
    }
    dba.dispose()
    app_eng.dispose()


def test_w7b_01_all_21_canonical_orm_models_query_under_rls(w7b_ctx):
    """Verify all 21 CanonicalV4Base ORM models query their domain-qualified tables under scc_app RLS."""
    assert len(CanonicalV4Base.metadata.tables) == 21
    SessionLocal = sessionmaker(bind=w7b_ctx["app_eng"], autocommit=False, autoflush=False)
    models = [
        CanonicalSupplier, CanonicalContract, CanonicalContractVersion, CanonicalContractAmendment,
        CanonicalDocumentAsset, CanonicalLegalEntity, CanonicalSite, CanonicalPurchaseOrder,
        CanonicalServiceEntry, CanonicalServiceEntryLine, CanonicalQualityInspection,
        CanonicalMaintenanceWorkOrder, CanonicalInvoice, CanonicalRiskExposure,
        CanonicalObligation, CanonicalEvidenceItem, CanonicalAssuranceCase,
        CanonicalEvaluationResult, CanonicalEvaluationRun, CanonicalConfigurationSet,
        CanonicalMetricSnapshot,
    ]
    with SessionLocal() as db:
        set_rls_org_context(db, w7b_ctx["tenant_a"])
        counts = {m.__tablename__: db.scalar(select(func.count()).select_from(m)) for m in models}
        assert counts["suppliers"] >= 1
        assert counts["contracts"] >= 1
        assert counts["evaluation_results"] >= 1


def test_w7b_02_canonical_repository_overview_and_cross_tenant_isolation(w7b_ctx):
    """Verify CanonicalV4Repository returns live 11-workflow overview and strictly isolates Tenant A vs B."""
    SessionLocal = sessionmaker(bind=w7b_ctx["app_eng"], autocommit=False, autoflush=False)
    with SessionLocal() as db:
        repo_a = CanonicalV4Repository(db, w7b_ctx["tenant_a"])
        ov_a = repo_a.get_workflow_overview()
        assert ov_a["schemaArchitecture"] == "21-domain-canonical-v4"
        assert len(ov_a["sharedDomains"]) == 13
        assert len(ov_a["sccOwnedDomains"]) == 8
        assert ov_a["workflows"]["supplierManagement"]["suppliers"] >= 1

        sup_a_ids = {s["id"] for s in repo_a.list_suppliers()}
        repo_b = CanonicalV4Repository(db, w7b_ctx["tenant_b"])
        sup_b_ids = {s["id"] for s in repo_b.list_suppliers()}
        assert sup_a_ids.isdisjoint(sup_b_ids)


def test_w7b_03_canonical_api_e2e_obligation_evidence_assurance_workflow(w7b_ctx):
    """End-to-end API test: workflows overview -> create obligation -> create evidence -> create assurance case -> 403 platform.tenants."""
    SessionLocal = sessionmaker(bind=w7b_ctx["app_eng"], autocommit=False, autoflush=False)

    def _override_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    def _override_user():
        return CurrentUser(
            id=w7b_ctx["user_a_id"],
            organization_id=w7b_ctx["tenant_a"],
            home_organization_id=w7b_ctx["tenant_a"],
            email=w7b_ctx["user_a_email"],
            full_name="Wave 7B VP",
            title="VP Procurement",
            role="VP_PROCUREMENT",
            jti=uuid4(),
            token_exp=datetime.now(timezone.utc) + timedelta(hours=1),
        )

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_current_user] = _override_user
    try:
        client = TestClient(app)
        # 1. Workflows overview
        r_ov = client.get("/api/v1/v4/domains/canonical/workflows/overview")
        assert r_ov.status_code == 200
        assert r_ov.json()["data"]["workflows"]["contractsAndVersioning"]["contracts"] >= 1

        # 2. List canonical suppliers & contracts
        r_sup = client.get("/api/v1/v4/domains/canonical/suppliers")
        r_ctr = client.get("/api/v1/v4/domains/canonical/contracts")
        assert r_sup.status_code == 200 and r_sup.json()["data"]["total"] >= 1
        assert r_ctr.status_code == 200 and r_ctr.json()["data"]["total"] >= 1
        sup_id = r_sup.json()["data"]["items"][0]["id"]
        ctr_id = r_ctr.json()["data"]["items"][0]["id"]

        # 3. Create canonical obligation -> evidence -> assurance case
        tag = uuid4().hex[:6].upper()
        r_ob = client.post(
            "/api/v1/v4/domains/canonical/obligations",
            json={
                "record_code": f"OBL-W7B-{tag}",
                "title": "Wave 7B Canonical Price Cap Obligation",
                "contract_id": ctr_id,
                "clause_ref": "Section 4.2",
                "payload_json": {"source": "wave7b_e2e"},
            },
        )
        assert r_ob.status_code == 201, r_ob.text
        ob_id = r_ob.json()["data"]["id"]

        r_ev = client.post(
            "/api/v1/v4/domains/canonical/evidence",
            json={
                "record_code": f"EVD-W7B-{tag}",
                "title": "Wave 7B Executed Price Amendment PDF",
                "obligation_id": ob_id,
                "provenance_hash": "a" * 64,
                "payload_json": {"verified": True},
            },
        )
        assert r_ev.status_code == 201, r_ev.text

        r_ac = client.post(
            "/api/v1/v4/domains/canonical/assurance/cases",
            json={
                "record_code": f"CAS-W7B-{tag}",
                "title": "Wave 7B Canonical Price Variance Case",
                "supplier_id": sup_id,
                "contract_id": ctr_id,
                "obligation_id": ob_id,
                "claim_amount": "12500.0000",
                "payload_json": {"scenario": "C01"},
            },
        )
        assert r_ac.status_code == 201, r_ac.text

        # 4. Modified Option A guard: platform.tenants MUST return 403
        r_deny = client.get("/api/v1/v4/domains/canonical/platform/tenants")
        assert r_deny.status_code == 403
    finally:
        app.dependency_overrides.clear()
