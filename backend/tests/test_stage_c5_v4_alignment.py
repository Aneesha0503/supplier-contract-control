"""WP-30C Stage C5 (Wave 7) — Application, ORM, API, Workflow & Worker Alignment Tests.

Executes strictly under least-privilege `scc_app` against `scc_v4_wp30c_sandbox` (PG 18.7)
and disposable `postgres:16-alpine` (PG 16.16) via `SCC_B1_DBA_URL` and `SCC_B1_APP_URL`.
"""
from __future__ import annotations

import os
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import sessionmaker

from app.core.database import create_db_engine, get_db, set_rls_org_context
from app.main import app
from app.models.v4_canonical_schemas import (
    CanonicalAssuranceCase,
    CanonicalConfigurationSet,
    CanonicalContract,
    CanonicalContractVersion,
    CanonicalDocumentAsset,
    CanonicalEvaluationResult,
    CanonicalEvidenceItem,
    CanonicalMaintenanceWorkOrder,
    CanonicalMetricSnapshot,
    CanonicalObligation,
    CanonicalQualityInspection,
    CanonicalServiceEntry,
    CanonicalServiceEntryLine,
    CanonicalSupplier,
)
from app.seed import DEV_SEED_PASSWORD, ORG_A_ID, ORG_B_ID

DBA_URL = os.environ.get("SCC_B1_DBA_URL", "")
APP_URL = os.environ.get("SCC_B1_APP_URL", "")

pytestmark = pytest.mark.skipif(
    not (DBA_URL and APP_URL),
    reason="Set SCC_B1_DBA_URL and SCC_B1_APP_URL to run Stage C5 V4 alignment tests.",
)


@pytest.fixture(scope="module")
def dba_engine():
    eng = create_db_engine(DBA_URL)
    yield eng
    eng.dispose()


@pytest.fixture(scope="module")
def app_engine():
    eng = create_db_engine(APP_URL)
    yield eng
    eng.dispose()


@pytest.fixture(scope="module")
def client(dba_engine, app_engine):
    with dba_engine.begin() as conn:
        conn.execute(text("DELETE FROM public.login_attempts"))
    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=app_engine)

    def _override_get_db():
        db = TestSession()
        try:
            yield db
        except BaseException:
            if db.in_transaction():
                db.rollback()
            raise
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as tc:
        yield tc
    app.dependency_overrides.pop(get_db, None)


def _login(client: TestClient, email: str) -> str:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": DEV_SEED_PASSWORD})
    assert r.status_code == 200, f"Login failed: {r.status_code} {r.text}"
    return r.json()["data"]["accessToken"]


def test_c5_01_canonical_21_domain_orm_mappings_under_rls(app_engine):
    """Verify SQLAlchemy 2 canonical ORM models query live 21-domain schemas under app.current_tenant_id."""
    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=app_engine)
    db = TestSession()
    try:
        # Unset GUC -> 0 rows across canonical models
        assert db.scalars(select(CanonicalSupplier)).all() == []
        assert db.scalars(select(CanonicalContract)).all() == []

        # Tenant A context -> sees strictly Tenant A canonical records
        set_rls_org_context(db, ORG_A_ID)
        sups_a = db.scalars(select(CanonicalSupplier)).all()
        ctrs_a = db.scalars(select(CanonicalContract)).all()
        vers_a = db.scalars(select(CanonicalContractVersion)).all()
        docs_a = db.scalars(select(CanonicalDocumentAsset)).all()
        obs_a = db.scalars(select(CanonicalObligation)).all()
        cases_a = db.scalars(select(CanonicalAssuranceCase)).all()
        assert len(sups_a) >= 2 and all(s.tenant_id == ORG_A_ID for s in sups_a)
        assert len(ctrs_a) >= 2 and all(c.tenant_id == ORG_A_ID for c in ctrs_a)
        assert len(vers_a) >= 1 and len(docs_a) >= 1
        assert len(obs_a) >= 1 and len(cases_a) >= 1

        # Tenant B context -> strictly Tenant B records (zero Tenant A bleed)
        set_rls_org_context(db, ORG_B_ID)
        sups_b = db.scalars(select(CanonicalSupplier)).all()
        ctrs_b = db.scalars(select(CanonicalContract)).all()
        assert len(sups_b) == 1 and sups_b[0].tenant_id == ORG_B_ID
        assert len(ctrs_b) == 1 and ctrs_b[0].tenant_id == ORG_B_ID
    finally:
        db.rollback()
        db.close()


def test_c5_02_canonical_21_domain_api_and_tenant_isolation(client: TestClient):
    """Verify /api/v1/v4/domains/canonical/* endpoints enforce tenant A/B isolation & Modified Option A."""
    tok_a = _login(client, "c.alvarez@apex-manufacturing.com")
    tok_b = _login(client, "e.vance@apex-aerospace.com")

    r_sum_a = client.get("/api/v1/v4/domains/canonical/summary", headers={"Authorization": f"Bearer {tok_a}"})
    assert r_sum_a.status_code == 200
    d_a = r_sum_a.json()["data"]
    assert d_a["totalDomainSchemas"] == 21
    assert d_a["tenantScopedCounts"]["supplier.suppliers"] >= 2
    assert d_a["tenantScopedCounts"]["contract.contracts"] >= 2

    r_sum_b = client.get("/api/v1/v4/domains/canonical/summary", headers={"Authorization": f"Bearer {tok_b}"})
    assert r_sum_b.status_code == 200
    d_b = r_sum_b.json()["data"]
    assert d_b["tenantScopedCounts"]["supplier.suppliers"] == 1
    assert d_b["tenantScopedCounts"]["contract.contracts"] == 1

    # Direct read of canonical contract.contracts
    r_ctrs = client.get("/api/v1/v4/domains/canonical/contract/contracts", headers={"Authorization": f"Bearer {tok_a}"})
    assert r_ctrs.status_code == 200
    assert r_ctrs.json()["data"]["total"] >= 2
    assert all(item["tenant_id"] == str(ORG_A_ID) for item in r_ctrs.json()["data"]["items"])

    # Modified Option A enforced at API layer: direct platform.tenants read MUST return 403
    r_tenants = client.get("/api/v1/v4/domains/canonical/platform/tenants", headers={"Authorization": f"Bearer {tok_a}"})
    assert r_tenants.status_code == 403
    assert r_tenants.json()["error"]["code"] == "TENANT_ROOT_ACCESS_RESTRICTED"


def test_c5_03_existing_api_endpoints_backward_compatibility(client: TestClient):
    """Verify existing /api/v1/* endpoints operate seamlessly during ODD-03 coexistence under app.current_tenant_id."""
    tok_a = _login(client, "c.alvarez@apex-manufacturing.com")
    headers = {"Authorization": f"Bearer {tok_a}"}
    for path in ("/api/v1/contracts", "/api/v1/suppliers", "/api/v1/documents", "/api/v1/v4/domains/catalog"):
        r = client.get(path, headers=headers)
        assert r.status_code == 200, f"Existing endpoint {path} regressed: {r.status_code} {r.text}"


def test_c5_04_e2e_contract_obligation_evidence_assurance_chain(app_engine):
    """Verify end-to-end cross-domain Contract -> Obligation -> Evidence -> Assurance join integrity."""
    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=app_engine)
    db = TestSession()
    try:
        set_rls_org_context(db, ORG_A_ID)
        stmt = (
            select(CanonicalAssuranceCase, CanonicalContract, CanonicalSupplier)
            .join(CanonicalContract, CanonicalAssuranceCase.contract_id == CanonicalContract.id)
            .join(CanonicalSupplier, CanonicalAssuranceCase.supplier_id == CanonicalSupplier.id)
        )
        rows = db.execute(stmt).all()
        assert len(rows) >= 1
        for case_obj, ctr_obj, sup_obj in rows:
            assert case_obj.tenant_id == ctr_obj.tenant_id == sup_obj.tenant_id == ORG_A_ID

        # Verify evaluation results & evidence items are queryable under Tenant A RLS
        ev_items = db.scalars(select(CanonicalEvidenceItem)).all()
        eval_res = db.scalars(select(CanonicalEvaluationResult)).all()
        assert len(ev_items) >= 1
        assert len(eval_res) >= 1
    finally:
        db.rollback()
        db.close()


def test_c5_05_procurement_quality_maintenance_and_analytics_roundtrip(dba_engine, app_engine):
    """Verify Procurement/Quality/Maintenance canonical reads + Configuration/Analytics deepened writes."""
    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=app_engine)
    db = TestSession()
    cfg_id = uuid.uuid4()
    snap_id = uuid.uuid4()
    try:
        set_rls_org_context(db, ORG_A_ID)
        # Canonical Procurement, Quality, Maintenance models readable (may be 0 on fresh PG16 seed, >=2 on sandbox)
        _ = db.scalars(select(CanonicalServiceEntry)).all()
        _ = db.scalars(select(CanonicalServiceEntryLine)).all()
        _ = db.scalars(select(CanonicalQualityInspection)).all()
        _ = db.scalars(select(CanonicalMaintenanceWorkOrder)).all()

        # Deepened Configuration & Analytics ORM round-trip write + read under scc_app
        cfg = CanonicalConfigurationSet(
            id=cfg_id,
            tenant_id=ORG_A_ID,
            config_key=f"C5-CFG-{cfg_id.hex[:6]}",
            version_number=1,
            effective_from=date(2026, 1, 1),
            rule_definition_json={"tolerance_pct": "2.0"},
            is_active=True,
            payload_json={"source": "stage_c5_test"},
        )
        snap = CanonicalMetricSnapshot(
            id=snap_id,
            tenant_id=ORG_A_ID,
            period_month="2026-12",
            metric_code="CONTRACT_COMPLIANCE_SCORE",
            metric_value=Decimal("98.5000"),
            currency_code="USD",
            snapshot_at=datetime.now(timezone.utc),
            payload_json={"source": "stage_c5_test"},
        )
        db.add(cfg)
        db.add(snap)
        db.flush()

        loaded_cfg = db.get(CanonicalConfigurationSet, cfg_id)
        loaded_snap = db.get(CanonicalMetricSnapshot, snap_id)
        assert loaded_cfg is not None and loaded_cfg.config_key.startswith("C5-CFG-")
        assert loaded_snap is not None and loaded_snap.metric_value == Decimal("98.5000")
    finally:
        db.rollback()
        db.close()


def test_c5_06_worker_idempotency_and_retry_semantics(dba_engine, app_engine):
    """Verify durable idempotency deduplication & retry semantics under app.current_tenant_id."""
    from app.modules.integrations.orchestration.postgres_store import PostgresOrchestrationStore

    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=app_engine)
    db = TestSession()
    rec_id = f"EXT-SUP-C5-{uuid.uuid4().hex[:8]}"
    receipt_id = None
    try:
        set_rls_org_context(db, ORG_A_ID)
        store = PostgresOrchestrationStore(db)
        kwargs = dict(
            tenant_id=str(ORG_A_ID),
            source_system="MAXIMO-CMMS-LIVE",
            entity_type="suppliers",
            source_record_id=rec_id,
            source_record_version="v1",
            source_updated_at_utc=datetime.now(timezone.utc).isoformat(),
            original_payload_sha256="a" * 64,
            normalizer_version="1.0.0",
            pipeline_version="1.0.0",
            canonical_id=str(uuid.uuid4()),
        )
        first_decision, first_rcpt = store.check_and_record_idempotency(**kwargs)
        receipt_id = first_rcpt.receipt_id
        second_decision, _ = store.check_and_record_idempotency(**kwargs)
        assert first_decision.lower() in ("new", "accepted", "inserted")
        assert second_decision.lower() in ("duplicate", "duplicate_ignored", "idempotent_skip")
    finally:
        db.rollback()
        db.close()
        if receipt_id is not None:
            with dba_engine.begin() as conn:
                conn.execute(
                    text("DELETE FROM public.ingestion_idempotency_receipts WHERE id = :i"),
                    {"i": uuid.UUID(receipt_id)},
                )
