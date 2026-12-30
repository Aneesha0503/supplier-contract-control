"""SCC V4 Wave 5 (Migration 0018) — Global Automotive & EAM Extension Proof Suite
(S07/M01 Assets, G02 Warranty, E03 Tariffs, E04/X11 Append-Only FX Rates, E01/X10 Human-Reviewed Sanctions).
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
from app.models.v4_global_automotive import (
    V4FxRateSetORM,
    V4MaintenanceAssetORM,
    V4SanctionsScreeningORM,
    V4TariffMeasureORM,
)
from app.models.v4_supplier_mdm import V4SupplierGroupORM, V4SupplierLegalEntityORM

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
    db_name = f"scc_v4w5_{uuid4().hex[:8]}"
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
def disposable_pg_0018():
    db_name, maint_url, admin_url, app_url = _create_ephemeral_db()
    try:
        r18 = _run_alembic(admin_url, "upgrade", "0018_v4_global_auto_eam_trade")
        assert r18.returncode == 0, f"Upgrade to 0018 failed:\n{r18.stdout}\n{r18.stderr}"
        yield {"admin_url": admin_url, "app_url": app_url}
    finally:
        _drop_ephemeral_db(db_name, maint_url)


def test_01_migration_0018_downgrade_reupgrade_and_117_table_parity(disposable_pg_0018):
    admin_url = disposable_pg_0018["admin_url"]
    r_down = _run_alembic(admin_url, "downgrade", "0017_v4_assurance_ops_analytics")
    assert r_down.returncode == 0, f"Downgrade 0018->0017 failed:\n{r_down.stderr}"
    r_reup = _run_alembic(admin_url, "upgrade", "0018_v4_global_auto_eam_trade")
    assert r_reup.returncode == 0, f"Re-upgrade 0017->0018 failed:\n{r_reup.stderr}"

    adm = create_engine(admin_url, future=True)
    with adm.connect() as c:
        tbls = set(
            c.execute(
                text("SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'")
            ).scalars().all()
        )
        specs = validate_all_tables_classified(tbls)
        assert len(specs) == 117, f"Expected 117 classified application tables, got {len(specs)}"
        assert set(Base.metadata.tables.keys()) == (tbls - {"alembic_version"})
    adm.dispose()


def test_02_eam_tariffs_immutable_fx_human_sanctions_and_rls(disposable_pg_0018):
    adm = create_engine(disposable_pg_0018["admin_url"], future=True)
    app_eng = create_engine(disposable_pg_0018["app_url"], future=True)
    AdmSess = sessionmaker(bind=adm, future=True)
    AppSess = sessionmaker(bind=app_eng, future=True)

    org_a, org_b = uuid4(), uuid4()
    grp_id, le_id = uuid4(), uuid4()
    with AdmSess() as s:
        s.add_all([
            Organization(id=org_a, name="Global Auto A", code=f"GAA-{org_a.hex[:6]}"),
            Organization(id=org_b, name="Global Auto B", code=f"GAB-{org_b.hex[:6]}"),
        ])
        s.flush()
        s.add(V4SupplierGroupORM(id=grp_id, organization_id=org_a, group_code="GRP-GAA", name="EuroForge Group", headquarters_country_code="DE"))
        s.flush()
        s.add(V4SupplierLegalEntityORM(id=le_id, organization_id=org_a, supplier_group_id=grp_id, entity_code="LE-EF-DE", legal_name="EuroForge GmbH", country_code="DE"))
        s.commit()

    user_a = CurrentUser(
        id=uuid4(),
        organization_id=org_a,
        home_organization_id=org_a,
        email="trade@gaa.local",
        full_name="Trade Compliance Lead",
        title="Compliance",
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

    # S07 Asset
    assert client.post("/api/v1/v4/global-automotive/assets", json={"asset_code": "PRESS-L1-01", "name": "2500T Stamping Press #1"}).status_code == 201

    # E03 Tariff Measure
    r_tar = client.post(
        "/api/v1/v4/global-automotive/tariffs",
        json={
            "measure_code": "US-8708-DE-2026",
            "hs_code": "8708.29",
            "origin_country_code": "DE",
            "destination_country_code": "US",
            "duty_rate_pct": "2.5000",
            "provider_source": "USITC_HTS",
            "source_version": "2026-Rev3",
            "valid_from": "2026-01-01",
        },
    )
    assert r_tar.status_code == 201 and Decimal(r_tar.json()["data"]["dutyRatePct"]) == Decimal("2.5000")

    # E04 / X11 Append-Only FX Rate Set
    r_fx = client.post(
        "/api/v1/v4/global-automotive/fx-rates",
        json={
            "provider_source": "ECB",
            "base_currency_code": "EUR",
            "quote_currency_code": "USD",
            "fixing_date": "2026-07-01",
            "exchange_rate": "1.08450000",
            "source_version": "ECB-2026-07-01-v1",
        },
    )
    assert r_fx.status_code == 201
    fx_id = r_fx.json()["data"]["id"]

    # Append-only trigger on v4_fx_rate_sets MUST reject UPDATE under scc_app!
    with AppSess() as s:
        set_rls_org_context(s, org_a)
        with pytest.raises(DBAPIError):
            s.execute(text("UPDATE v4_fx_rate_sets SET exchange_rate = 1.99 WHERE id = :id"), {"id": fx_id})
            s.commit()
        s.rollback()

    # E01 / X10 Sanctions Screening -> always starts PENDING_HUMAN_REVIEW, then human reviews
    r_sc = client.post(
        "/api/v1/v4/global-automotive/sanctions/screenings",
        json={
            "screening_code": "SANC-2026-001",
            "supplier_legal_entity_id": str(le_id),
            "list_provider": "OFAC_SDN",
            "list_version": "2026-07-01",
            "match_score": "0.7800",
            "matched_name": "EuroForge Similar Name",
        },
    )
    assert r_sc.status_code == 201
    assert r_sc.json()["data"]["reviewStatus"] == "PENDING_HUMAN_REVIEW"
    sc_id = r_sc.json()["data"]["id"]

    r_rev = client.post(
        f"/api/v1/v4/global-automotive/sanctions/screenings/{sc_id}/review",
        json={"review_status": "FALSE_POSITIVE", "review_notes": "Verified distinct German registration & UBO."},
    )
    assert r_rev.status_code == 200 and r_rev.json()["data"]["reviewStatus"] == "FALSE_POSITIVE"

    # Cross-tenant RLS isolation: Tenant B sees 0 records
    with AppSess() as s_b:
        set_rls_org_context(s_b, org_b)
        assert s_b.scalar(select(func.count()).select_from(V4MaintenanceAssetORM)) == 0
        assert s_b.scalar(select(func.count()).select_from(V4TariffMeasureORM)) == 0
        assert s_b.scalar(select(func.count()).select_from(V4FxRateSetORM)) == 0
        assert s_b.scalar(select(func.count()).select_from(V4SanctionsScreeningORM)) == 0

    adm.dispose()
    app_eng.dispose()
