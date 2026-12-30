"""SCC Task 28 (V4 Wave 2) — 3-Tier Supplier Identity, Site Approvals & Merge Queue Proof Suite.

Verifies Migration `0015_v4_supplier_mdm` on an ephemeral disposable PostgreSQL database
under least-privilege `scc_app` + PostgreSQL RLS `ENABLE`+`FORCE` (`app.current_org_id`):
1. Full upgrade (`0001 -> 0015`), downgrade (`0015 -> 0014`), re-upgrade (`0014 -> 0015`), and
   `91/91` `db_privileges.py` table classification parity.
2. Deterministic 3-tier backfill from existing `suppliers` into `v4_supplier_groups` ->
   `v4_supplier_legal_entities` -> `v4_supplier_sites`.
3. X01 multi-country legal entities & sites + Q02 site approval + D02/X07 human merge review
   end-to-end via live FastAPI `/api/v1/v4/suppliers/*` endpoints.
4. Cross-tenant PostgreSQL RLS isolation under `scc_app`.
"""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import sessionmaker

from app.core.database import Base, get_db, set_rls_org_context
from app.core.db_privileges import validate_all_tables_classified
from app.core.security import CurrentUser, get_current_user
from app.main import create_app
from app.models.entities import Organization, Supplier
from app.models.v4_supplier_mdm import (
    V4IdentityMergeCandidateORM,
    V4SupplierGroupORM,
    V4SupplierLegalEntityORM,
    V4SupplierSiteORM,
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
    db_name = f"scc_v4w2_{uuid4().hex[:8]}"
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
def disposable_pg_0015():
    db_name, maint_url, admin_url, app_url = _create_ephemeral_db()
    try:
        r14 = _run_alembic(admin_url, "upgrade", "0014_v4_platform_org_config")
        assert r14.returncode == 0, f"Upgrade to 0014 failed:\n{r14.stderr}"

        # Seed a legacy supplier BEFORE upgrading to 0015 to verify deterministic 3-tier backfill
        adm = create_engine(admin_url, future=True)
        AdmSess = sessionmaker(bind=adm, future=True)
        org_seed = uuid4()
        sup_seed = uuid4()
        with AdmSess() as s:
            s.add(Organization(id=org_seed, name="Backfill OEM", code=f"BF-{org_seed.hex[:6]}"))
            s.flush()
            s.add(
                Supplier(
                    id=sup_seed,
                    organization_id=org_seed,
                    code="SUP-BF-01",
                    legal_name="Legacy Stamping Co",
                    country="US",
                    category="Direct Materials",
                    status="Active",
                )
            )
            s.commit()
        adm.dispose()

        r15 = _run_alembic(admin_url, "upgrade", "0015_v4_supplier_mdm")
        assert r15.returncode == 0, f"Upgrade to 0015 failed:\n{r15.stdout}\n{r15.stderr}"
        yield {"admin_url": admin_url, "app_url": app_url, "org_seed": org_seed, "sup_seed": sup_seed}
    finally:
        _drop_ephemeral_db(db_name, maint_url)


def test_01_migration_0015_backfill_downgrade_reupgrade_and_parity(disposable_pg_0015):
    admin_url = disposable_pg_0015["admin_url"]
    adm = create_engine(admin_url, future=True)
    with adm.connect() as c:
        # Verify deterministic 3-tier backfill of legacy supplier
        assert c.execute(text("SELECT count(*) FROM v4_supplier_groups WHERE group_code = 'GRP-SUP-BF-01'")).scalar() == 1
        assert c.execute(text("SELECT count(*) FROM v4_supplier_legal_entities WHERE entity_code = 'LE-SUP-BF-01'")).scalar() == 1
        assert c.execute(text("SELECT count(*) FROM v4_supplier_sites WHERE site_code = 'SITE-SUP-BF-01'")).scalar() == 1

    r_down = _run_alembic(admin_url, "downgrade", "0014_v4_platform_org_config")
    assert r_down.returncode == 0, f"Downgrade 0015->0014 failed:\n{r_down.stderr}"
    r_reup = _run_alembic(admin_url, "upgrade", "0015_v4_supplier_mdm")
    assert r_reup.returncode == 0, f"Re-upgrade 0014->0015 failed:\n{r_reup.stderr}"

    with adm.connect() as c:
        tbls = set(
            c.execute(
                text("SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'")
            ).scalars().all()
        )
        specs = validate_all_tables_classified(tbls)
        assert len(specs) == 91, f"Expected 91 classified application tables, got {len(specs)}"
        assert (tbls - {"alembic_version"}).issubset(set(Base.metadata.tables.keys()))
    adm.dispose()


def test_02_x01_q02_d02_fastapi_flow_and_rls_isolation(disposable_pg_0015):
    adm = create_engine(disposable_pg_0015["admin_url"], future=True)
    app_eng = create_engine(disposable_pg_0015["app_url"], future=True)
    AdmSess = sessionmaker(bind=adm, future=True)
    AppSess = sessionmaker(bind=app_eng, future=True)

    org_a, org_b = uuid4(), uuid4()
    with AdmSess() as s:
        s.add_all([
            Organization(id=org_a, name="Global OEM A", code=f"OEMA-{org_a.hex[:6]}"),
            Organization(id=org_b, name="Global OEM B", code=f"OEMB-{org_b.hex[:6]}"),
        ])
        s.commit()

    user_a = CurrentUser(
        id=uuid4(),
        organization_id=org_a,
        home_organization_id=org_a,
        email="mdm@oema.local",
        full_name="MDM Steward",
        title="MDM Lead",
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

    # X01: 1 supplier group -> 2 legal entities (US & DE) -> 2 sites + Q02 site approval
    r_grp = client.post("/api/v1/v4/suppliers/groups", json={"group_code": "MAGNA-GRP", "name": "Magna Synthetic Group", "headquarters_country_code": "US"})
    assert r_grp.status_code == 201
    grp_id = r_grp.json()["data"]["id"]

    r_le_us = client.post("/api/v1/v4/suppliers/legal-entities", json={"supplier_group_id": grp_id, "entity_code": "MAGNA-US", "legal_name": "Magna North America Inc.", "country_code": "US"})
    r_le_de = client.post("/api/v1/v4/suppliers/legal-entities", json={"supplier_group_id": grp_id, "entity_code": "MAGNA-DE", "legal_name": "Magna Deutschland GmbH", "country_code": "DE"})
    assert r_le_us.status_code == 201 and r_le_de.status_code == 201
    le_us_id, le_de_id = r_le_us.json()["data"]["id"], r_le_de.json()["data"]["id"]

    r_site = client.post("/api/v1/v4/suppliers/sites", json={"supplier_legal_entity_id": le_de_id, "site_code": "MUC-01", "name": "Munich Chassis Plant", "country_code": "DE", "city": "Munich", "timezone": "Europe/Berlin"})
    assert r_site.status_code == 201
    site_id = r_site.json()["data"]["id"]

    r_app = client.post("/api/v1/v4/suppliers/site-approvals", json={"supplier_site_id": site_id, "approval_scope": "CHASSIS_STAMPING", "certificate_type": "IATF_16949", "certificate_number": "IATF-DE-2026-991", "valid_from": "2026-01-01", "valid_to": "2028-12-31"})
    assert r_app.status_code == 201

    # D02/X07: Human-reviewed merge candidate
    r_mc = client.post("/api/v1/v4/suppliers/merge-candidates", json={"source_entity_id": le_us_id, "target_entity_id": le_de_id, "match_score": "0.8400", "match_reasons": ["SIMILAR_GROUP_NAME"]})
    assert r_mc.status_code == 201
    mc_id = r_mc.json()["data"]["id"]

    r_rev = client.post(f"/api/v1/v4/suppliers/merge-candidates/{mc_id}/review", json={"decision": "REJECTED", "decision_reason": "Distinct US and German legal entities under same group."})
    assert r_rev.status_code == 200
    assert r_rev.json()["data"]["status"] == "REJECTED"

    r_hier = client.get("/api/v1/v4/suppliers/hierarchy")
    assert r_hier.status_code == 200
    assert len(r_hier.json()["data"]["legalEntities"]) == 2
    assert len(r_hier.json()["data"]["siteApprovals"]) == 1

    # Cross-tenant RLS isolation: Tenant B sees 0 records
    with AppSess() as s_b:
        set_rls_org_context(s_b, org_b)
        assert s_b.scalar(select(func.count()).select_from(V4SupplierGroupORM)) == 0
        assert s_b.scalar(select(func.count()).select_from(V4SupplierLegalEntityORM)) == 0
        assert s_b.scalar(select(func.count()).select_from(V4SupplierSiteORM)) == 0
        assert s_b.scalar(select(func.count()).select_from(V4IdentityMergeCandidateORM)) == 0

    adm.dispose()
    app_eng.dispose()
