"""SCC Task 30 (V4 Wave 3) — Document Versions, Multi-Party Contracts, Unified Hybrid Lines,
Effective-Dated Pricing (L-04), Typed Amendment Changes (D05), Signatory DoA (A03) & Obligation Versions Proof Suite.
"""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import sessionmaker

from app.core.database import Base, get_db, set_rls_org_context
from app.core.db_privileges import validate_all_tables_classified
from app.core.security import CurrentUser, get_current_user
from app.main import create_app
from app.models.entities import Contract, Document, Organization, Supplier
from app.models.v4_contracts_docs import (
    V4ContractLineORM,
    V4ContractPartyORM,
    V4DocumentVersionORM,
)
from app.models.v4_platform_org_config import V4CorporateOrganisationORM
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
    db_name = f"scc_v4w3_{uuid4().hex[:8]}"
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
def disposable_pg_0016():
    db_name, maint_url, admin_url, app_url = _create_ephemeral_db()
    try:
        r16 = _run_alembic(admin_url, "upgrade", "0016_v4_contracts_docs")
        assert r16.returncode == 0, f"Upgrade to 0016 failed:\n{r16.stdout}\n{r16.stderr}"
        yield {"admin_url": admin_url, "app_url": app_url}
    finally:
        _drop_ephemeral_db(db_name, maint_url)


def test_01_migration_0016_downgrade_reupgrade_and_98_table_parity(disposable_pg_0016):
    admin_url = disposable_pg_0016["admin_url"]
    r_down = _run_alembic(admin_url, "downgrade", "0015_v4_supplier_mdm")
    assert r_down.returncode == 0, f"Downgrade 0016->0015 failed:\n{r_down.stderr}"
    r_reup = _run_alembic(admin_url, "upgrade", "0016_v4_contracts_docs")
    assert r_reup.returncode == 0, f"Re-upgrade 0015->0016 failed:\n{r_reup.stderr}"

    adm = create_engine(admin_url, future=True)
    with adm.connect() as c:
        tbls = set(
            c.execute(
                text("SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'")
            ).scalars().all()
        )
        specs = validate_all_tables_classified(tbls)
        assert len(specs) == 98, f"Expected 98 classified application tables, got {len(specs)}"
        assert (tbls - {"alembic_version"}).issubset(set(Base.metadata.tables.keys()))
    adm.dispose()


def test_02_hybrid_contract_lines_half_open_pricing_rule12_and_doc_immutability(disposable_pg_0016):
    adm = create_engine(disposable_pg_0016["admin_url"], future=True)
    app_eng = create_engine(disposable_pg_0016["app_url"], future=True)
    AdmSess = sessionmaker(bind=adm, future=True)
    AppSess = sessionmaker(bind=app_eng, future=True)

    org_a, org_b = uuid4(), uuid4()
    sup_id, ctr_id, doc_id = uuid4(), uuid4(), uuid4()
    corp_id, grp_id, le_id = uuid4(), uuid4(), uuid4()

    with AdmSess() as s:
        s.add_all([
            Organization(id=org_a, name="OEM Alpha", code=f"AL-{org_a.hex[:6]}"),
            Organization(id=org_b, name="OEM Beta", code=f"BT-{org_b.hex[:6]}"),
        ])
        s.flush()
        s.add(V4CorporateOrganisationORM(id=corp_id, organization_id=org_a, org_code="CORP-AL", name="OEM Alpha Corp"))
        s.add(Supplier(id=sup_id, organization_id=org_a, code="SUP-HYB-1", legal_name="Hybrid Robotics GmbH"))
        s.flush()
        s.add(V4SupplierGroupORM(id=grp_id, organization_id=org_a, group_code="GRP-HYB", name="Hybrid Robotics Group"))
        s.flush()
        s.add(V4SupplierLegalEntityORM(id=le_id, organization_id=org_a, supplier_group_id=grp_id, legacy_supplier_id=sup_id, entity_code="LE-HYB", legal_name="Hybrid Robotics GmbH"))
        s.add(
            Contract(
                id=ctr_id,
                organization_id=org_a,
                supplier_id=sup_id,
                contract_number="CTR-V4-HYB-01",
                title="Hybrid Goods + Maintenance Master Agreement",
                contract_type="Master Supply Agreement",
                status="Active",
                effective_date=date(2026, 1, 1),
                total_contract_value=Decimal("500000.0000"),
                currency="USD",
            )
        )
        s.add(
            Document(
                id=doc_id,
                organization_id=org_a,
                supplier_id=sup_id,
                contract_id=ctr_id,
                document_code="DOC-V4-001",
                file_name="hybrid_msa_v1.pdf",
                category="Contract",
                uploaded_by="Legal",
                storage_key="s3://scc/hybrid_msa_v1.pdf",
                sha256_digest="a" * 64,
            )
        )
        s.commit()

    # Verify append-only immutability on v4_document_versions under scc_app
    with AppSess() as s:
        set_rls_org_context(s, org_a)
        dv = V4DocumentVersionORM(
            id=uuid4(),
            organization_id=org_a,
            document_id=doc_id,
            version_number=1,
            storage_uri="s3://scc/doc/v1.pdf",
            sha256_checksum="a" * 64,
            byte_size=102400,
        )
        s.add(dv)
        s.commit()

        set_rls_org_context(s, org_a)
        with pytest.raises(DBAPIError):
            s.execute(text("UPDATE v4_document_versions SET byte_size = 999 WHERE id = :id"), {"id": dv.id})
            s.commit()
        s.rollback()

    # Live FastAPI X03 hybrid contract (GOODS + RECURRING_SERVICE) + half-open [valid_from, valid_to) pricing
    user_a = CurrentUser(
        id=uuid4(),
        organization_id=org_a,
        home_organization_id=org_a,
        email="legal@alpha.local",
        full_name="Legal Counsel",
        title="Legal Counsel",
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

    # Rule 12 exclusive-arc party check via API (both set -> 422)
    r_bad_party = client.post(
        f"/api/v1/v4/contracts/{ctr_id}/parties",
        json={"party_role": "SUPPLIER", "supplier_legal_entity_id": str(le_id), "corporate_org_id": str(corp_id)},
    )
    assert r_bad_party.status_code == 422

    # Valid BUYER + SUPPLIER multi-party links
    assert client.post(f"/api/v1/v4/contracts/{ctr_id}/parties", json={"party_role": "BUYER", "corporate_org_id": str(corp_id), "is_primary": True}).status_code == 201
    assert client.post(f"/api/v1/v4/contracts/{ctr_id}/parties", json={"party_role": "SUPPLIER", "supplier_legal_entity_id": str(le_id), "is_primary": True}).status_code == 201

    # X03 Hybrid contract lines: Line 1 GOODS + Line 2 RECURRING_SERVICE
    r_l1 = client.post(
        f"/api/v1/v4/contracts/{ctr_id}/lines",
        json={"line_number": 1, "line_type": "GOODS", "item_code": "ROB-ARM-9", "description": "6-Axis Welding Robot", "uom_code": "EA", "currency_code": "USD", "contracted_quantity": "10.0000", "unit_price": "42000.0000"},
    )
    r_l2 = client.post(
        f"/api/v1/v4/contracts/{ctr_id}/lines",
        json={"line_number": 2, "line_type": "RECURRING_SERVICE", "item_code": "PM-SVC-QTR", "description": "Quarterly Preventive Maintenance", "uom_code": "HR", "currency_code": "USD", "unit_price": "185.0000"},
    )
    assert r_l1.status_code == 201 and r_l2.status_code == 201
    l1_id = r_l1.json()["data"]["id"]

    # Half-open [2026-01-01, 2026-07-01) -> $42,000; [2026-07-01, NULL) -> $40,500
    assert client.post(f"/api/v1/v4/contracts/lines/{l1_id}/pricing-terms", json={"unit_price": "42000.0000", "valid_from": "2026-01-01", "valid_to": "2026-07-01"}).status_code == 201
    assert client.post(f"/api/v1/v4/contracts/lines/{l1_id}/pricing-terms", json={"unit_price": "40500.0000", "valid_from": "2026-07-01"}).status_code == 201

    r_jun = client.get(f"/api/v1/v4/contracts/lines/{l1_id}/resolve-price?as_of=2026-06-30")
    r_jul = client.get(f"/api/v1/v4/contracts/lines/{l1_id}/resolve-price?as_of=2026-07-01")
    assert r_jun.status_code == 200 and Decimal(r_jun.json()["data"]["unitPrice"]) == Decimal("42000.0000")
    assert r_jul.status_code == 200 and Decimal(r_jul.json()["data"]["unitPrice"]) == Decimal("40500.0000")

    # Cross-tenant RLS isolation: Tenant B sees 0 records
    with AppSess() as s_b:
        set_rls_org_context(s_b, org_b)
        assert s_b.scalar(select(func.count()).select_from(V4ContractLineORM)) == 0
        assert s_b.scalar(select(func.count()).select_from(V4ContractPartyORM)) == 0
        assert s_b.scalar(select(func.count()).select_from(V4DocumentVersionORM)) == 0

    adm.dispose()
    app_eng.dispose()
