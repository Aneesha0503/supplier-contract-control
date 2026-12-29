"""SCC Task 16C — Canonical Upsert Adapter & Controlled C01 End-to-End Proof Suite.

Executes exclusively against:
- Real `sources.apex_dms.app.main:create_app` and `sources.apex_erp.app.main:create_app`
  seeded directly from `data/manufacturing_demo/` via `seed_apex_dms` and `seed_apex_erp`
  and accessed over real HTTP/ASGI requests (`X-API-Key` + `X-Tenant-ID`).
- A freshly created ephemeral disposable PostgreSQL database upgraded STRICTLY to
  revision `0011_scc_app_privilege_parity` (ZERO new migrations).
- Runtime operations executed under least-privilege `scc_app` with PostgreSQL RLS
  `ENABLE`+`FORCE`.

Never touches `supplier_contract_control` (dev) or `supplier_contract_control_test` (shared test).
Never modifies `sources/` or `data/manufacturing_demo/`.
"""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import sessionmaker

from app.core.database import clear_rls_context, get_db, set_rls_org_context
from app.core.security import CurrentUser, get_current_user
from app.main import create_app
from app.models.canonical import (
    CorrelationLink,
    ExternalMasterMapping,
    GoodsReceipt,
    IngestionBatch,
    IngestionEvent,
    PurchaseOrder,
    QuarantinedRecord,
    SourceSyncCheckpoint,
    SupplierInvoice,
)
from app.models.entities import (
    AssuranceCase,
    AssuranceCheck,
    AssuranceRun,
    AuditLog,
    Contract,
    ContractAmendment,
    ContractVersion,
    Document,
    EvidenceItem,
    ExternalEntityMapping,
    Organization,
    OrganizationSetting,
    Supplier,
    User,
)
from app.modules.assurance.engine import evaluate_purchase_order
from app.modules.integrations.c01_canonical_upsert import (
    C01CanonicalUpsertAdapter,
    C01UpsertConfig,
    SourceApiError,
    SourceTenantMappingError,
)

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
DATASET_ROOT = REPO_ROOT / "data" / "manufacturing_demo"

# Ensure repo root is importable for `sources.*`
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from sources.apex_dms.app.main import create_app as create_dms_app  # noqa: E402
from sources.apex_dms.app.models import DmsBase, DmsContract, DmsContractVersion  # noqa: E402
from sources.apex_dms.app.seed import seed_apex_dms  # noqa: E402
from sources.apex_erp.app.main import create_app as create_erp_app  # noqa: E402
from sources.apex_erp.app.models import ErpBase, ErpPurchaseOrder  # noqa: E402
from sources.apex_erp.app.seed import seed_apex_erp  # noqa: E402
from sources.shared.config import SourceSettings  # noqa: E402
from sources.shared.database import SourceDatabase  # noqa: E402

DMS_API_KEY = "test-dms-secret-key-16c"
ERP_API_KEY = "test-erp-secret-key-16c"
SOURCE_TENANT_ID = "org-helios-mfg-001"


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


def _create_ephemeral_db_at_0011() -> tuple[str, str, str, str]:
    db_name = f"scc_t16c_0011_test_{uuid4().hex[:8]}"
    pg_host = os.environ.get("PGHOST", "localhost")
    pg_port = os.environ.get("PGPORT", "5432")
    maint_url = f"postgresql+psycopg://postgres:postgres@{pg_host}:{pg_port}/postgres"
    admin_url = f"postgresql+psycopg://postgres:postgres@{pg_host}:{pg_port}/{db_name}"
    app_url = f"postgresql+psycopg://scc_app:scc_app_password@{pg_host}:{pg_port}/{db_name}"
    eng = create_engine(maint_url, isolation_level="AUTOCOMMIT", future=True)
    with eng.connect() as c:
        c.execute(text(f'CREATE DATABASE "{db_name}"'))
    eng.dispose()
    res = _run_alembic(admin_url, "upgrade", "0011_scc_app_privilege_parity")
    assert res.returncode == 0, f"Alembic upgrade to 0011 failed:\n{res.stdout}\n{res.stderr}"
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


def _make_user(org_id: UUID, user_id: UUID, role: str, name: str) -> CurrentUser:
    return CurrentUser(
        id=user_id,
        organization_id=org_id,
        home_organization_id=org_id,
        email=f"{name.lower().replace(' ', '.')}@scc.local",
        full_name=name,
        title=role,
        role=role,
        jti=uuid4().hex,
        token_exp=datetime.now(timezone.utc) + timedelta(hours=1),
    )


def _build_source_apps(tmp_path: Path):
    """Instantiate REAL ApexDMS and ApexERP FastAPI apps seeded from data/manufacturing_demo/."""
    dms_db_path = tmp_path / "apex_dms_16c.db"
    erp_db_path = tmp_path / "apex_erp_16c.db"

    dms_cfg = SourceSettings(
        source_system_code="APEX_DMS",
        service_name="ApexDMS Document Management",
        database_url=f"sqlite:///{dms_db_path.as_posix()}",
        api_key=DMS_API_KEY,
        allowed_tenants=frozenset({SOURCE_TENANT_ID}),
        dataset_root=DATASET_ROOT,
        files_root=DATASET_ROOT / "apex_dms",
    )
    erp_cfg = SourceSettings(
        source_system_code="APEX_ERP",
        service_name="ApexERP Enterprise Resource Planning",
        database_url=f"sqlite:///{erp_db_path.as_posix()}",
        api_key=ERP_API_KEY,
        allowed_tenants=frozenset({SOURCE_TENANT_ID}),
        dataset_root=DATASET_ROOT,
        files_root=DATASET_ROOT / "apex_erp",
    )

    dms_db = SourceDatabase(dms_cfg.database_url, DmsBase)
    erp_db = SourceDatabase(erp_cfg.database_url, ErpBase)
    seed_apex_dms(dms_db, DATASET_ROOT)
    seed_apex_erp(erp_db, DATASET_ROOT)

    dms_app = create_dms_app(settings=dms_cfg)
    erp_app = create_erp_app(settings=erp_cfg)

    dms_client = TestClient(dms_app)
    erp_client = TestClient(erp_app)
    return dms_db, erp_db, dms_client, erp_client


def test_c01_canonical_upsert_end_to_end_and_restart_recovery_16c(tmp_path: Path):
    """Proves real ApexDMS + ApexERP HTTP sync -> SCC 0011 canonical upsert ->
    idempotent re-run -> immutable version evolution -> Task 16B temporal price evaluation
    (SCN-03 overcharge + SCN-08 executed amendment + SCN-07 unsigned draft) ->
    idempotent case escalation -> full restart recovery -> UI/API visibility -> RLS isolation.
    """
    dms_db, erp_db, dms_client, erp_client = _build_source_apps(tmp_path)
    db_name, maint_url, admin_url, app_url = _create_ephemeral_db_at_0011()

    try:
        # Bootstrap two tenants (Tenant A + Tenant B) using postgres admin
        admin_eng = create_engine(admin_url, future=True)
        AdminSession = sessionmaker(bind=admin_eng, future=True)
        org_a_id = uuid4()
        org_b_id = uuid4()
        analyst_a_id = uuid4()
        analyst_b_id = uuid4()

        with AdminSession() as adb:
            adb.add_all(
                [
                    Organization(id=org_a_id, name="Helios Automotive Manufacturing (Tenant A)", code="HELIOS-A"),
                    Organization(id=org_b_id, name="Other OEM Corp (Tenant B)", code="OTHER-B"),
                ]
            )
            adb.flush()
            adb.add_all(
                [
                    OrganizationSetting(
                        organization_id=org_a_id,
                        price_variance_tolerance_pct=Decimal("1.5000"),
                        quantity_shortfall_tolerance_pct=Decimal("2.0000"),
                    ),
                    OrganizationSetting(
                        organization_id=org_b_id,
                        price_variance_tolerance_pct=Decimal("1.5000"),
                        quantity_shortfall_tolerance_pct=Decimal("2.0000"),
                    ),
                    User(
                        id=analyst_a_id,
                        organization_id=org_a_id,
                        email="analyst.a@scc.local",
                        full_name="Analyst A",
                        title="Procurement Lead",
                        role="Procurement Lead",
                        password_hash="not-used",
                    ),
                    User(
                        id=analyst_b_id,
                        organization_id=org_b_id,
                        email="analyst.b@scc.local",
                        full_name="Analyst B",
                        title="Procurement Lead",
                        role="Procurement Lead",
                        password_hash="not-used",
                    ),
                ]
            )
            adb.commit()
        admin_eng.dispose()

        # Runtime engine strictly as least-privilege `scc_app`
        app_eng = create_engine(app_url, future=True)
        AppSession = sessionmaker(bind=app_eng, future=True)

        cfg = C01UpsertConfig(
            source_tenant_id=SOURCE_TENANT_ID,
            tenant_mapping={SOURCE_TENANT_ID: org_a_id},
            dms_client=dms_client,
            erp_client=erp_client,
            dms_api_key=DMS_API_KEY,
            erp_api_key=ERP_API_KEY,
            scenario_ids=frozenset({"SCN-03", "SCN-08", "SCN-07"}),
            default_inspection_required=False,
        )

        # ── 1. Initial Controlled Sync from REAL ApexDMS & ApexERP APIs ─────
        with AppSession() as db:
            adapter = C01CanonicalUpsertAdapter(db, cfg)
            res1 = adapter.sync_all()

            assert res1.suppliers_upserted >= 2
            assert "CTR-2025-1002" in res1.contract_ids_by_number
            assert "CTR-2023-1004" in res1.contract_ids_by_number
            assert "PO-2026-1003" in res1.po_ids_by_number
            assert "PO-2026-1008" in res1.po_ids_by_number
            assert "PO-2026-1007" in res1.po_ids_by_number
            assert "INV-2026-1003" in res1.invoice_ids_by_number
            assert "INV-2026-1008" in res1.invoice_ids_by_number
            assert "INV-2026-1007" in res1.invoice_ids_by_number
            assert res1.contract_versions_inserted >= 2
            assert res1.contract_amendments_upserted >= 2
            assert res1.documents_upserted >= 2
            assert res1.correlation_links_upserted >= 6
            assert res1.records_quarantined == 0
            assert res1.dms_cursor_after is not None
            assert res1.erp_cursor_after is not None

            # Verify canonical DB counts
            set_rls_org_context(db, org_a_id)
            sup_count_1 = db.execute(select(func.count(Supplier.id))).scalar_one()
            ctr_count_1 = db.execute(select(func.count(Contract.id))).scalar_one()
            ver_count_1 = db.execute(select(func.count(ContractVersion.id))).scalar_one()
            amd_count_1 = db.execute(select(func.count(ContractAmendment.id))).scalar_one()
            po_count_1 = db.execute(select(func.count(PurchaseOrder.id))).scalar_one()
            grn_count_1 = db.execute(select(func.count(GoodsReceipt.id))).scalar_one()
            inv_count_1 = db.execute(select(func.count(SupplierInvoice.id))).scalar_one()
            link_count_1 = db.execute(select(func.count(CorrelationLink.id))).scalar_one()
            ext_sup_map_count = db.execute(select(func.count(ExternalEntityMapping.id))).scalar_one()
            ext_master_map_count = db.execute(select(func.count(ExternalMasterMapping.id))).scalar_one()
            cp_count = db.execute(select(func.count(SourceSyncCheckpoint.id))).scalar_one()
            assert ext_sup_map_count == sup_count_1
            assert ext_master_map_count == ctr_count_1
            assert cp_count == 2

            # Verify CTR-2025-1002 has immutable v1.0 (SUPERSEDED) and v2.0 (EFFECTIVE, is_current=True)
            ctr_1002_id = res1.contract_ids_by_number["CTR-2025-1002"]
            ctr_versions = list(
                db.execute(
                    select(ContractVersion)
                    .where(ContractVersion.contract_id == ctr_1002_id)
                    .order_by(ContractVersion.sequence_number.asc())
                ).scalars()
            )
            assert [v.version_number for v in ctr_versions] == ["v1.0", "v2.0"]
            assert ctr_versions[0].version_status == "SUPERSEDED"
            assert ctr_versions[0].is_current is False
            assert ctr_versions[1].version_status == "EFFECTIVE"
            assert ctr_versions[1].is_current is True
            v1_id = ctr_versions[0].id
            v2_id = ctr_versions[1].id

            # Verify executed vs unsigned draft amendment preservation
            amds = list(db.execute(select(ContractAmendment)).scalars())
            amd_by_code = {a.amendment_code: a for a in amds}
            assert amd_by_code["AMD-2026-001"].amendment_state == "EXECUTED"
            assert amd_by_code["AMD-2026-001"].executed_document_id is not None
            assert amd_by_code["AMD-2026-DRAFT-004"].amendment_state == "DRAFT"
            assert amd_by_code["AMD-2026-DRAFT-004"].executed_document_id is None

        # ── 2. Idempotent Re-Run (Zero Duplicates) ──────────────────────────
        with AppSession() as db:
            res2 = C01CanonicalUpsertAdapter(db, cfg).sync_all()
            assert res2.contract_versions_inserted == 0
            assert res2.contract_versions_skipped_immutable >= 2
            assert res2.events_skipped_duplicate > 0
            assert res2.correlation_links_upserted == 0

            set_rls_org_context(db, org_a_id)
            assert db.execute(select(func.count(Supplier.id))).scalar_one() == sup_count_1
            assert db.execute(select(func.count(Contract.id))).scalar_one() == ctr_count_1
            assert db.execute(select(func.count(ContractVersion.id))).scalar_one() == ver_count_1
            assert db.execute(select(func.count(ContractAmendment.id))).scalar_one() == amd_count_1
            assert db.execute(select(func.count(PurchaseOrder.id))).scalar_one() == po_count_1
            assert db.execute(select(func.count(GoodsReceipt.id))).scalar_one() == grn_count_1
            assert db.execute(select(func.count(SupplierInvoice.id))).scalar_one() == inv_count_1
            assert db.execute(select(func.count(CorrelationLink.id))).scalar_one() == link_count_1

        # ── 3. Changed Source Record & New Future Version (Immutability Test) ─
        with dms_db.session_factory() as sdb:
            dms_ctr = sdb.execute(
                select(DmsContract).where(DmsContract.contract_number == "CTR-2025-1002")
            ).scalar_one()
            dms_ctr.title = "Master Specialty Alloys Supply Agreement (Revised)"
            dms_ctr.current_version = "v3.0"
            sdb.add(
                DmsContractVersion(
                    source_record_id=f"ver-1002-v3-{uuid4().hex[:8]}",
                    tenant_id=SOURCE_TENANT_ID,
                    scenario_id="SCN-08",
                    version_id="VER-CTR-2025-1002-V3",
                    contract_number="CTR-2025-1002",
                    supplier_code="SUP-1002",
                    sequence_number=3,
                    version_label="v3.0",
                    version_status="EFFECTIVE",
                    effective_from="2027-09-01",
                    effective_to="2028-08-31",
                    executed_document_id="DMS-AMD-2026-001",
                    commercial_schedule=[
                        {
                            "sku_code": "SKU-AL-7075",
                            "description": "7075-T6 Aerospace Aluminum Plate",
                            "uom": "MT",
                            "unit_price": "3900.0000",
                            "currency": "USD",
                        },
                        {
                            "sku_code": "SKU-SS-316L",
                            "description": "316L Stainless Steel Coil",
                            "uom": "MT",
                            "unit_price": "2750.0000",
                            "currency": "USD",
                        },
                    ],
                    record_version="1.0",
                    created_at="2026-05-01T10:00:00Z",
                    updated_at="2026-05-01T10:00:00Z",
                    related_refs={},
                )
            )
            sdb.commit()

        with AppSession() as db:
            res3 = C01CanonicalUpsertAdapter(db, cfg).sync_all()
            assert res3.contract_versions_inserted == 1
            assert res3.contract_versions_skipped_immutable >= 2

            set_rls_org_context(db, org_a_id)
            updated_ctr = db.execute(
                select(Contract).where(Contract.id == ctr_1002_id)
            ).scalar_one()
            assert updated_ctr.title == "Master Specialty Alloys Supply Agreement (Revised)"
            vers_after = list(
                db.execute(
                    select(ContractVersion)
                    .where(ContractVersion.contract_id == ctr_1002_id)
                    .order_by(ContractVersion.sequence_number.asc())
                ).scalars()
            )
            assert [v.version_number for v in vers_after] == ["v1.0", "v2.0", "v3.0"]
            # v1.0 & v2.0 preserved immutably; v2.0 cleanly superseded by 0008 procedure; v3.0 is current
            assert vers_after[0].id == v1_id and vers_after[0].version_status == "SUPERSEDED"
            assert vers_after[1].id == v2_id and vers_after[1].version_status == "SUPERSEDED"
            assert vers_after[2].version_status == "EFFECTIVE" and vers_after[2].is_current is True
            assert updated_ctr.current_version_id == vers_after[2].id

        # ── 4. Task 16B Temporal Authority & Deterministic Price Evaluation ──
        user_a = _make_user(org_a_id, analyst_a_id, "VP_PROCUREMENT", "Analyst A")
        with AppSession() as db:
            set_rls_org_context(db, org_a_id)

            # 4A. SCN-03: PO-2026-1003 (2026-01-23) -> resolves historical v1.0 ($3,840.00/MT)
            #     INV-2026-1003 bills 50 MT @ $4,032.00/MT -> exact +$9,600.0000 price overcharge!
            eval_scn03 = evaluate_purchase_order(
                db,
                organization_id=org_a_id,
                po_id=res1.po_ids_by_number["PO-2026-1003"],
                actor=user_a,
                persist=True,
            )

            assert eval_scn03["evaluationId"] is not None
            assert eval_scn03["contractVersionId"] == str(v1_id)
            fin_03 = eval_scn03["exposure"]
            assert Decimal(str(fin_03["priceVarianceHold"])) == Decimal("9600.0000")
            assert Decimal(str(fin_03["supportedPayable"])) == Decimal("192000.0000")
            assert Decimal(str(fin_03["netInvoicedBaseAmount"])) == Decimal("201600.0000")
            failed_price_rules = [
                r for r in eval_scn03["ruleResults"]
                if r["ruleFamily"] == "PRICE" and r["status"] == "FAIL"
            ]
            assert len(failed_price_rules) >= 1
            assert any(Decimal(str(r["calculatedExposure"])) == Decimal("9600.0000") for r in failed_price_rules)

            # Verify persisted AssuranceRun.contract_version_id
            run_03 = db.execute(
                select(AssuranceRun).where(AssuranceRun.id == UUID(eval_scn03["evaluationId"]))
            ).scalar_one()
            assert run_03.contract_version_id == v1_id
            chk_03_row = db.execute(
                select(AssuranceCheck).where(
                    AssuranceCheck.run_id == run_03.id,
                    AssuranceCheck.decision_outcome == "FAIL",
                    AssuranceCheck.calculated_exposure == Decimal("9600.0000"),
                )
            ).scalars().first()
            assert chk_03_row is not None
            scn03_run_id = run_03.id
            scn03_check_id = chk_03_row.id

            # 4B. SCN-08: PO-2026-1008 (2026-03-10) -> resolves v2.0 + executed AMD-2026-001 ($2,810.00/MT)
            #     (ignores future v3.0 effective 2027-09-01!) -> COMPLIANT, $0.0000 variance!
            eval_scn08 = evaluate_purchase_order(
                db,
                organization_id=org_a_id,
                po_id=res1.po_ids_by_number["PO-2026-1008"],
                actor=user_a,
                persist=True,
            )

            assert eval_scn08["contractVersionId"] == str(v2_id)
            fin_08 = eval_scn08["exposure"]
            assert Decimal(str(fin_08["priceVarianceHold"])) == Decimal("0.0000")
            assert Decimal(str(fin_08["supportedPayable"])) == Decimal("112400.0000")
            assert all(r["status"] == "PASS" for r in eval_scn08["ruleResults"] if r["ruleFamily"] == "PRICE")

            # 4C. SCN-07: PO-2026-1007 -> unsigned AMD-2026-DRAFT-004 is non-binding evidence only!
            eval_scn07 = evaluate_purchase_order(
                db,
                organization_id=org_a_id,
                po_id=res1.po_ids_by_number["PO-2026-1007"],
                actor=user_a,
                persist=True,
            )
            assert eval_scn07["temporalAuthority"] is not None
            non_binding_codes = [nb["referenceCode"] for nb in eval_scn07["temporalAuthority"]["nonBindingAmendments"]]
            assert "AMD-2026-DRAFT-004" in non_binding_codes

        # ── 5. Idempotent Case Escalation via FastAPI Endpoint ──────────────
        app1 = create_app()
        user_a = _make_user(org_a_id, analyst_a_id, "VP_PROCUREMENT", "Analyst A")

        def _override_db_1():
            s = AppSession()
            try:
                set_rls_org_context(s, user_a.organization_id)
                yield s
            finally:
                clear_rls_context(s)
                s.close()

        app1.dependency_overrides[get_db] = _override_db_1
        app1.dependency_overrides[get_current_user] = lambda: user_a

        with TestClient(app1) as client1:
            esc1 = client1.post(
                f"/api/v1/assurance/evaluations/{scn03_run_id}/checks/{scn03_check_id}/escalate",
                json={"rationale": "C01 price overcharge from ApexERP INV-2026-1003 vs ApexDMS CTR-2025-1002 v1.0"},
            )
            assert esc1.status_code == 200, esc1.text
            esc1_body = esc1.json()["data"]
            assert esc1_body["created"] is True
            assert Decimal(str(esc1_body["claimAmount"])) == Decimal("9600.0000")
            assert esc1_body["linkedCorrelationCount"] >= 3
            case_id = esc1_body["id"]

            # Repeat escalation -> strictly idempotent (same case_id, created=False)
            esc2 = client1.post(
                f"/api/v1/assurance/evaluations/{scn03_run_id}/checks/{scn03_check_id}/escalate",
                json={"rationale": "Duplicate click"},
            )
            assert esc2.status_code == 200
            assert esc2.json()["data"]["created"] is False
            assert esc2.json()["data"]["id"] == case_id

        # ── 6. FULL RESTART RECOVERY & EXISTING UI/API VISIBILITY ───────────
        app_eng.dispose()
        app_eng_restarted = create_engine(app_url, future=True)
        AppSessionRestarted = sessionmaker(bind=app_eng_restarted, future=True)

        app2 = create_app()
        active_user = {"user": user_a}

        def _override_db_2():
            s = AppSessionRestarted()
            try:
                set_rls_org_context(s, active_user["user"].organization_id)
                yield s
            finally:
                clear_rls_context(s)
                s.close()

        app2.dependency_overrides[get_db] = _override_db_2
        app2.dependency_overrides[get_current_user] = lambda: active_user["user"]

        with TestClient(app2) as client2:
            # Existing Contracts UI endpoint
            r_ctrs = client2.get("/api/v1/contracts")
            assert r_ctrs.status_code == 200
            ctr_payload = r_ctrs.json().get("data", r_ctrs.json())
            ctr_items = ctr_payload["items"] if isinstance(ctr_payload, dict) and "items" in ctr_payload else ctr_payload
            ctr_nums = [c["contractNumber"] for c in ctr_items]
            assert "CTR-2025-1002" in ctr_nums

            # Existing Contract Knowledge UI endpoint
            r_ck = client2.get(f"/api/v1/contract-knowledge/contracts/{ctr_1002_id}")
            assert r_ck.status_code == 200
            ck_body = r_ck.json().get("data", r_ck.json())
            ck_contract = ck_body.get("contract", ck_body)
            assert ck_contract["contract_reference"] == "CTR-2025-1002"

            # Existing Assurance Evaluation UI endpoint
            r_eval = client2.get(f"/api/v1/assurance/evaluations/{scn03_run_id}")
            assert r_eval.status_code == 200
            eval_body = r_eval.json().get("data", r_eval.json())
            assert Decimal(str(eval_body["exposure"]["priceVarianceHold"])) == Decimal("9600.0000")

            # Existing Case Management UI endpoint
            r_case = client2.get(f"/api/v1/assurance/cases/{case_id}")
            assert r_case.status_code == 200
            case_body = r_case.json().get("data", r_case.json())
            assert case_body["assuranceCase"]["id"] == case_id
            assert len(case_body["evidenceComparisons"]) >= 1

        # ── 7. Cross-Tenant Isolation under `scc_app` + RLS ENABLE/FORCE ────
        user_b = _make_user(org_b_id, analyst_b_id, "VP_PROCUREMENT", "Analyst B")
        active_user["user"] = user_b
        with TestClient(app2) as client_b:
            rb_ctrs = client_b.get("/api/v1/contracts").json()
            rb_payload = rb_ctrs.get("data", rb_ctrs)
            rb_items = rb_payload["items"] if isinstance(rb_payload, dict) and "items" in rb_payload else rb_payload
            assert rb_items == []
            assert client_b.get(f"/api/v1/contract-knowledge/contracts/{ctr_1002_id}").status_code == 404
            assert client_b.get(f"/api/v1/assurance/evaluations/{scn03_run_id}").status_code == 404
            assert client_b.get(f"/api/v1/assurance/cases/{case_id}").status_code == 404

        app_eng_restarted.dispose()
    finally:
        _drop_ephemeral_db(db_name, maint_url)
        dms_client.close()
        erp_client.close()
        dms_db.engine.dispose()
        erp_db.engine.dispose()


def test_c01_security_quarantine_and_mid_batch_rollback_16c(tmp_path: Path):
    """Proves fail-closed tenant mapping, API-key secret redaction, atomic mid-batch
    rollback without advancing checkpoints, and quarantine of unmapped-supplier records.
    """
    dms_db, erp_db, dms_client, erp_client = _build_source_apps(tmp_path)
    db_name, maint_url, admin_url, app_url = _create_ephemeral_db_at_0011()

    try:
        admin_eng = create_engine(admin_url, future=True)
        AdminSession = sessionmaker(bind=admin_eng, future=True)
        org_id = uuid4()
        with AdminSession() as adb:
            adb.add(Organization(id=org_id, name="Helios Security Test Org", code="HELIOS-SEC"))
            adb.commit()
        admin_eng.dispose()

        app_eng = create_engine(app_url, future=True)
        AppSession = sessionmaker(bind=app_eng, future=True)

        # 1. Fail-closed unmapped tenant
        with AppSession() as db:
            bad_tenant_cfg = C01UpsertConfig(
                source_tenant_id="org-unmapped-999",
                tenant_mapping={SOURCE_TENANT_ID: org_id},
                dms_client=dms_client,
                erp_client=erp_client,
                dms_api_key=DMS_API_KEY,
                erp_api_key=ERP_API_KEY,
            )
            with pytest.raises(SourceTenantMappingError):
                C01CanonicalUpsertAdapter(db, bad_tenant_cfg)

        # 2. Invalid API key -> SourceApiError & secret never leaked
        with AppSession() as db:
            bad_key = "super-secret-wrong-key-999"
            bad_key_cfg = C01UpsertConfig(
                source_tenant_id=SOURCE_TENANT_ID,
                tenant_mapping={SOURCE_TENANT_ID: org_id},
                dms_client=dms_client,
                erp_client=erp_client,
                dms_api_key=bad_key,
                erp_api_key=bad_key,
            )
            with pytest.raises(SourceApiError) as exc_info:
                C01CanonicalUpsertAdapter(db, bad_key_cfg).sync_all()
            assert bad_key not in str(exc_info.value)

        # 3. Mid-batch failure -> atomic rollback, ZERO contracts persisted, checkpoint NOT advanced, secret redacted
        with AppSession() as db:
            fail_cfg = C01UpsertConfig(
                source_tenant_id=SOURCE_TENANT_ID,
                tenant_mapping={SOURCE_TENANT_ID: org_id},
                dms_client=dms_client,
                erp_client=erp_client,
                dms_api_key=DMS_API_KEY,
                erp_api_key=ERP_API_KEY,
                scenario_ids=frozenset({"SCN-03"}),
                fail_after_stage="CONTRACTS",
            )
            with pytest.raises(RuntimeError) as err:
                C01CanonicalUpsertAdapter(db, fail_cfg).sync_all()
            assert DMS_API_KEY not in str(err.value)
            assert "[REDACTED]" in str(err.value)

            set_rls_org_context(db, org_id)
            assert db.execute(select(func.count(Contract.id))).scalar_one() == 0
            assert db.execute(select(func.count(PurchaseOrder.id))).scalar_one() == 0
            assert db.execute(select(func.count(SourceSyncCheckpoint.id))).scalar_one() == 0

        # 4. Unmapped supplier PO -> quarantined (never guessed!)
        with erp_db.session_factory() as edb:
            edb.add(
                ErpPurchaseOrder(
                    source_record_id=f"po-unmapped-{uuid4().hex[:8]}",
                    tenant_id=SOURCE_TENANT_ID,
                    scenario_id="SCN-03",
                    po_number="PO-2026-UNMAPPED-999",
                    supplier_code="SUP-9999-UNKNOWN",
                    contract_number="CTR-2025-1002",
                    contract_version_ref="v1.0",
                    plant_code="PLT-MUC-03",
                    buyer_name="Test Buyer",
                    order_date="2026-02-01",
                    promised_delivery_date="2026-02-10",
                    currency="USD",
                    total_amount="1000.0000",
                    status="RELEASED",
                    record_version="1.0",
                    lines=[
                        {
                            "line_number": 1,
                            "sku_code": "SKU-AL-7075",
                            "description": "Test",
                            "ordered_qty": "1.0000",
                            "uom": "MT",
                            "unit_price": "1000.0000",
                            "line_total": "1000.0000",
                        }
                    ],
                    related_refs={},
                    created_at="2026-02-01T10:00:00Z",
                    updated_at="2026-02-01T10:00:00Z",
                )
            )
            edb.commit()

        with AppSession() as db:
            ok_cfg = C01UpsertConfig(
                source_tenant_id=SOURCE_TENANT_ID,
                tenant_mapping={SOURCE_TENANT_ID: org_id},
                dms_client=dms_client,
                erp_client=erp_client,
                dms_api_key=DMS_API_KEY,
                erp_api_key=ERP_API_KEY,
                scenario_ids=frozenset({"SCN-03"}),
            )
            res = C01CanonicalUpsertAdapter(db, ok_cfg).sync_all()
            assert res.records_quarantined == 1
            assert "PO-2026-UNMAPPED-999" not in res.po_ids_by_number
            assert "PO-2026-1003" in res.po_ids_by_number

            set_rls_org_context(db, org_id)
            q_rows = list(db.execute(select(QuarantinedRecord)).scalars())
            assert len(q_rows) == 1
            assert q_rows[0].quarantine_reason_code == "UNMAPPED_SUPPLIER"
            assert q_rows[0].resolution_status == "OPEN"
            assert DMS_API_KEY not in q_rows[0].reason_detail
            assert ERP_API_KEY not in q_rows[0].reason_detail

        app_eng.dispose()
    finally:
        _drop_ephemeral_db(db_name, maint_url)
        dms_client.close()
        erp_client.close()
        dms_db.engine.dispose()
        erp_db.engine.dispose()
