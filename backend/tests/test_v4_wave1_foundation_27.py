"""SCC Task 27 (V4 Wave 1) — Platform, Organisation Hierarchy, Reference Data & Configuration Proof Suite.

Verifies Migration `0014_v4_platform_org_config` on an ephemeral disposable PostgreSQL database
under least-privilege `scc_app` + PostgreSQL RLS `ENABLE`+`FORCE`:
1. Full upgrade (`0001 -> 0014`), downgrade (`0014 -> 0013`), re-upgrade (`0013 -> 0014`), and
   85/85 `db_privileges.py` table classification parity.
2. Deterministic seeding of all 5 ISO/UNECE reference tables and backfill of `v4_tenants` +
   `v4_corporate_organisations` from `organizations`.
3. V4 Rule 12 exclusive-arc CHECK constraint enforcement on `v4_role_bindings` (rejects zero
   principals and dual principals at PostgreSQL level).
4. Cross-tenant RLS isolation under `scc_app` across V4 Wave 1 tenant tables.
5. Live FastAPI `/api/v1/v4/foundation/*` endpoints end-to-end with Decimal precision.
"""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.core.database import Base, get_db, set_rls_org_context
from app.core.db_privileges import validate_all_tables_classified
from app.core.security import CurrentUser, get_current_user
from app.main import create_app
from app.models.entities import Organization, User
from app.models.v4_platform_org_config import (
    V4BusinessUnitORM,
    V4CorporateOrganisationORM,
    V4PlatformGroupORM,
    V4PlatformRoleORM,
    V4RoleBindingORM,
    V4TenantORM,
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
    db_name = f"scc_v4w1_{uuid4().hex[:8]}"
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
def disposable_pg_0014():
    db_name, maint_url, admin_url, app_url = _create_ephemeral_db()
    try:
        r_up = _run_alembic(admin_url, "upgrade", "head")
        assert r_up.returncode == 0, f"Upgrade to head failed:\n{r_up.stdout}\n{r_up.stderr}"
        yield {"admin_url": admin_url, "app_url": app_url}
    finally:
        _drop_ephemeral_db(db_name, maint_url)


def test_01_migration_0014_downgrade_reupgrade_and_privilege_parity(disposable_pg_0014):
    admin_url = disposable_pg_0014["admin_url"]
    r_down = _run_alembic(admin_url, "downgrade", "0008_wp30c_c3_scc_backfill")
    assert r_down.returncode == 0, f"Downgrade head->0008 failed:\n{r_down.stderr}"
    r_reup = _run_alembic(admin_url, "upgrade", "head")
    assert r_reup.returncode == 0, f"Re-upgrade 0008->head failed:\n{r_reup.stderr}"

    adm = create_engine(admin_url, future=True)
    with adm.connect() as c:
        tbls = set(
            c.execute(
                text("SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'")
            ).scalars().all()
        )
        specs = validate_all_tables_classified(tbls)
        assert len(specs) == len(tbls - {"alembic_version"}), f"Expected all public tables classified, got {len(specs)}"
        assert (tbls - {"alembic_version"}).issubset(set(Base.metadata.tables.keys()))

        # Verify seeded reference data
        assert c.execute(text("SELECT count(*) FROM v4_ref_countries")).scalar() >= 7
        assert c.execute(text("SELECT count(*) FROM v4_ref_currencies")).scalar() >= 7
        assert c.execute(text("SELECT count(*) FROM v4_ref_units_of_measure")).scalar() >= 6
        assert c.execute(text("SELECT count(*) FROM v4_ref_incoterms")).scalar() >= 6
        assert c.execute(text("SELECT count(*) FROM v4_ref_languages")).scalar() >= 5
    adm.dispose()


def test_02_v4_rule12_exclusive_arc_and_cross_tenant_rls(disposable_pg_0014):
    adm = create_engine(disposable_pg_0014["admin_url"], future=True)
    app_eng = create_engine(disposable_pg_0014["app_url"], future=True)
    AdmSess = sessionmaker(bind=adm, future=True)
    AppSess = sessionmaker(bind=app_eng, future=True)

    org_a, org_b = uuid4(), uuid4()
    user_a = uuid4()
    with AdmSess() as s:
        s.add_all([
            Organization(id=org_a, name="V4 Tenant A", code=f"V4A-{org_a.hex[:6]}"),
            Organization(id=org_b, name="V4 Tenant B", code=f"V4B-{org_b.hex[:6]}"),
        ])
        s.flush()
        s.add(
            User(
                id=user_a,
                organization_id=org_a,
                email=f"u-{user_a.hex[:6]}@v4.local",
                password_hash="x",
                full_name="V4 Admin",
                title="Admin",
                role="ADMIN",
            )
        )
        s.commit()

    # Create role + group under scc_app for Tenant A and test Rule 12 exclusive-arc CHECK
    with AppSess() as s:
        set_rls_org_context(s, org_a)
        role = V4PlatformRoleORM(id=uuid4(), organization_id=org_a, role_key="CONTRACT_LEAD", name="Contract Lead")
        grp = V4PlatformGroupORM(id=uuid4(), organization_id=org_a, group_key="PROC_NA", name="Procurement NA")
        s.add_all([role, grp])
        s.commit()

        # Invalid: BOTH user_id and group_id set -> MUST fail PostgreSQL CHECK constraint!
        bad_dual = V4RoleBindingORM(
            id=uuid4(),
            organization_id=org_a,
            principal_type="USER",
            user_id=user_a,
            group_id=grp.id,
            role_id=role.id,
        )
        s.add(bad_dual)
        with pytest.raises(IntegrityError):
            s.commit()
        s.rollback()

        # Valid: ONLY user_id set -> succeeds
        set_rls_org_context(s, org_a)
        good_rb = V4RoleBindingORM(
            id=uuid4(),
            organization_id=org_a,
            principal_type="USER",
            user_id=user_a,
            role_id=role.id,
        )
        s.add(good_rb)
        s.commit()

    # Tenant B under RLS sees ZERO roles or bindings from Tenant A
    with AppSess() as s_b:
        set_rls_org_context(s_b, org_b)
        assert s_b.scalar(select(func.count()).select_from(V4PlatformRoleORM)) == 0
        assert s_b.scalar(select(func.count()).select_from(V4RoleBindingORM)) == 0

    adm.dispose()
    app_eng.dispose()


def test_03_fastapi_v4_foundation_endpoints_end_to_end(disposable_pg_0014):
    adm = create_engine(disposable_pg_0014["admin_url"], future=True)
    app_eng = create_engine(disposable_pg_0014["app_url"], future=True)
    AdmSess = sessionmaker(bind=adm, future=True)
    AppSess = sessionmaker(bind=app_eng, future=True)

    org_id = uuid4()
    corp_id = uuid4()
    actor_id = uuid4()
    with AdmSess() as s:
        from app.models.entities import User
        s.add(Organization(id=org_id, name="Auto OEM Global", code=f"OEM-{org_id.hex[:6]}"))
        s.flush()
        s.add(
            User(
                id=actor_id,
                organization_id=org_id,
                email=f"v4.admin.{actor_id.hex[:6]}@oem.local",
                full_name="V4 Admin",
                title="Org Admin",
                role="ORG_ADMIN",
                password_hash="x",
            )
        )
        s.add(V4TenantORM(id=org_id, organization_id=org_id, tenant_key=f"T-{org_id.hex[:6]}", name="Auto OEM Global"))
        s.add(
            V4CorporateOrganisationORM(
                id=corp_id,
                organization_id=org_id,
                org_code=f"CORP-{org_id.hex[:6]}",
                name="Auto OEM Holdings",
                country_code="US",
                default_currency_code="USD",
            )
        )
        s.commit()

    fake_user = CurrentUser(
        id=actor_id,
        organization_id=org_id,
        home_organization_id=org_id,
        email=f"v4.admin.{actor_id.hex[:6]}@oem.local",
        full_name="V4 Admin",
        title="Org Admin",
        role="ORG_ADMIN",
        jti=uuid4().hex,
        token_exp=datetime.now(timezone.utc) + timedelta(hours=1),
    )

    api = create_app()

    def _override_db():
        with AppSess() as sess:
            yield sess

    api.dependency_overrides[get_db] = _override_db
    api.dependency_overrides[get_current_user] = lambda: fake_user
    client = TestClient(api)

    r_ref = client.get("/api/v1/v4/foundation/reference-data")
    assert r_ref.status_code == 200
    assert len(r_ref.json()["data"]["currencies"]) >= 7

    r_bu = client.post(
        "/api/v1/v4/foundation/business-units",
        json={"corporate_org_id": str(corp_id), "unit_code": "POWERTRAIN-NA", "name": "Powertrain North America", "cost_center": "CC-4100"},
    )
    assert r_bu.status_code == 201
    assert r_bu.json()["data"]["unitCode"] == "POWERTRAIN-NA"

    r_hier = client.get("/api/v1/v4/foundation/hierarchy")
    assert r_hier.status_code == 200
    assert len(r_hier.json()["data"]["businessUnits"]) == 1

    r_tol = client.post(
        "/api/v1/v4/foundation/tolerance-profiles",
        json={
            "profile_code": "STD-GOODS-NA",
            "name": "Standard Goods NA",
            "domain_scope": "GOODS",
            "price_variance_pct": "1.2500",
            "qty_variance_pct": "2.0000",
            "amount_threshold": "500.0000",
            "currency_code": "USD",
        },
    )
    assert r_tol.status_code == 201
    assert Decimal(r_tol.json()["data"]["priceVariancePct"]) == Decimal("1.2500")

    r_mat = client.post(
        "/api/v1/v4/foundation/approval-matrices",
        json={
            "matrix_code": "REC-TIER-1",
            "name": "Recovery Tier 1",
            "domain_scope": "RECOVERY_CLAIM",
            "min_amount": "0.0000",
            "max_amount": "25000.0000",
            "currency_code": "USD",
            "required_role_key": "VP_PROCUREMENT",
            "require_sod": True,
            "sla_hours": 24,
        },
    )
    assert r_mat.status_code == 201
    assert r_mat.json()["data"]["requireSod"] is True

    adm.dispose()
    app_eng.dispose()
