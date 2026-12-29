"""Task 16B — No-Migration C01 Temporal Contract Price & Case Escalation Proof Suite.

Executes exclusively against a freshly created ephemeral disposable PostgreSQL database
upgraded STRICTLY to revision `0011_scc_app_privilege_parity` (ZERO new migrations).
Never touches `supplier_contract_control` (dev) or `supplier_contract_control_test` (shared test).

Proves all 12 PostgreSQL/domain criteria from Task 16B Section 3.D under the least-privilege
`scc_app` runtime role with PostgreSQL RLS `ENABLE`+`FORCE`.
"""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker

from app.core.database import clear_rls_context, get_db, set_rls_org_context
from app.core.security import CurrentUser, get_current_user
from app.main import create_app
from app.models.canonical import (
    CorrelationLink,
    GoodsReceipt,
    GoodsReceiptLine,
    PurchaseOrder,
    PurchaseOrderLine,
    QualityInspection,
    SourceSystem,
    SupplierInvoice,
    SupplierInvoiceLine,
)
from app.models.entities import (
    AssuranceCase,
    AssuranceCheck,
    AssuranceRun,
    AuditLog,
    EvidenceItem,
    LegalEntity,
    Organization,
    OrganizationSetting,
    Plant,
    Supplier,
    User,
)
from app.modules.assurance.engine import evaluate_purchase_order
from app.modules.cases.escalation import escalate_check_to_case
from app.modules.contracts.knowledge.postgres_repository import PostgresContractKnowledgeRepository
from app.modules.contracts.knowledge.schemas import (
    AmendmentLifecycleState,
    ContractType,
    EvidenceProvenance,
    ExecutionStatus,
    VersionKind,
)
from app.modules.contracts.knowledge.service import ContractKnowledgeService

BACKEND_DIR = Path(__file__).resolve().parent.parent
SHA_BASE = "1" * 64
SHA_AMD1 = "2" * 64
SHA_DRAFT = "3" * 64
SHA_FUTURE = "4" * 64
SHA_CONF_A = "5" * 64
SHA_CONF_B = "6" * 64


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
    db_name = f"scc_t16b_0011_test_{uuid4().hex[:8]}"
    pg_host = os.environ.get("PGHOST", "localhost")
    pg_port = os.environ.get("PGPORT", "5432")
    maint_url = f"postgresql+psycopg://postgres:postgres@{pg_host}:{pg_port}/postgres"
    admin_url = f"postgresql+psycopg://postgres:postgres@{pg_host}:{pg_port}/{db_name}"
    app_url = f"postgresql+psycopg://scc_app:scc_app_password@{pg_host}:{pg_port}/{db_name}"
    eng = create_engine(maint_url, isolation_level="AUTOCOMMIT", future=True)
    with eng.connect() as c:
        c.execute(text(f'CREATE DATABASE "{db_name}"'))
    eng.dispose()
    # Upgrade STRICTLY to 0011_scc_app_privilege_parity (proving ZERO migration 0012+ dependency!)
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
        email=f"{name.lower().replace(' ', '.')}@t16b.example",
        full_name=name,
        title=role,
        role=role,
        jti=uuid4(),
        token_exp=datetime.now(timezone.utc) + timedelta(hours=1),
    )


def _prov(doc_ref: str, sha: str) -> EvidenceProvenance:
    return EvidenceProvenance(
        source_system="APEX_DMS",
        source_record_id=doc_ref,
        document_id=doc_ref,
        document_sha256=sha,
    )


def _seed_po_grn_qms_invoice(
    db,
    *,
    org_id: UUID,
    src_id: UUID,
    supplier_id: UUID,
    contract_id: UUID,
    plant_id: UUID,
    po_number: str,
    po_date: date,
    sku: str,
    qty: Decimal,
    po_unit_price: Decimal,
    invoice_number: str,
    invoice_date: date,
    billed_unit_price: Decimal,
) -> tuple[PurchaseOrder, SupplierInvoice]:
    po = PurchaseOrder(
        id=uuid4(),
        organization_id=org_id,
        supplier_id=supplier_id,
        contract_id=contract_id,
        plant_id=plant_id,
        source_system_id=src_id,
        external_record_id=f"EXT-{po_number}",
        external_version="1.0",
        po_number=po_number,
        po_status="OPEN",
        order_date=po_date,
        source_currency="USD",
        currency="USD",
        source_total_amount=qty * po_unit_price,
    )
    db.add(po)
    db.flush()

    po_line = PurchaseOrderLine(
        id=uuid4(),
        organization_id=org_id,
        purchase_order_id=po.id,
        line_number=1,
        external_line_id=f"{po_number}-L1",
        material_sku=sku,
        material_description="Precision Forged Alloy Billet",
        source_uom="MT",
        uom="MT",
        uom_conversion_factor=Decimal("1.0000"),
        ordered_qty=qty,
        po_unit_price=po_unit_price,
        source_line_total=qty * po_unit_price,
        currency="USD",
        inspection_required=True,
    )
    db.add(po_line)
    db.flush()

    grn = GoodsReceipt(
        id=uuid4(),
        organization_id=org_id,
        supplier_id=supplier_id,
        purchase_order_id=po.id,
        plant_id=plant_id,
        source_system_id=src_id,
        external_record_id=f"EXT-GRN-{po_number}",
        external_version="1.0",
        grn_number=f"GRN-{po_number}",
        po_number_ref=po_number,
        receipt_date=po_date + timedelta(days=5),
        receipt_status="POSTED",
    )
    db.add(grn)
    db.flush()

    grn_line = GoodsReceiptLine(
        id=uuid4(),
        organization_id=org_id,
        goods_receipt_id=grn.id,
        purchase_order_line_id=po_line.id,
        line_number=1,
        external_line_id=f"GRN-{po_number}-L1",
        material_sku=sku,
        source_uom="MT",
        uom="MT",
        uom_conversion_factor=Decimal("1.0000"),
        received_qty=qty,
        source_reported_accepted_qty=qty,
    )
    db.add(grn_line)
    db.flush()

    qms = QualityInspection(
        id=uuid4(),
        organization_id=org_id,
        supplier_id=supplier_id,
        purchase_order_id=po.id,
        goods_receipt_id=grn.id,
        goods_receipt_line_id=grn_line.id,
        plant_id=plant_id,
        source_system_id=src_id,
        external_record_id=f"EXT-INS-{po_number}",
        external_version="1.0",
        inspection_lot_number=f"INS-{po_number}",
        material_sku=sku,
        source_uom="MT",
        uom="MT",
        inspection_date=po_date + timedelta(days=6),
        disposition="PASSED",
        inspected_qty=qty,
        accepted_qty=qty,
        rejected_qty=Decimal("0.0000"),
        is_latest=True,
    )
    db.add(qms)

    inv_total = qty * billed_unit_price
    inv = SupplierInvoice(
        id=uuid4(),
        organization_id=org_id,
        supplier_id=supplier_id,
        contract_id=contract_id,
        purchase_order_id=po.id,
        source_system_id=src_id,
        external_record_id=f"EXT-{invoice_number}",
        external_version="1.0",
        invoice_number=invoice_number,
        po_number_ref=po_number,
        document_type="INVOICE",
        invoice_date=invoice_date,
        source_currency="USD",
        currency="USD",
        source_subtotal_amount=inv_total,
        source_total_amount=inv_total,
        signed_subtotal_amount=inv_total,
        signed_tax_amount=Decimal("0.0000"),
        signed_total_amount=inv_total,
        source_invoice_status="POSTED",
        duplicate_fingerprint=f"fp-{invoice_number}",
    )
    db.add(inv)
    db.flush()

    inv_line = SupplierInvoiceLine(
        id=uuid4(),
        organization_id=org_id,
        invoice_id=inv.id,
        purchase_order_line_id=po_line.id,
        goods_receipt_line_id=grn_line.id,
        line_number=1,
        external_line_id=f"{invoice_number}-L1",
        charge_type="GOODS",
        material_sku=sku,
        description="Precision Forged Alloy Billet",
        source_uom="MT",
        uom="MT",
        billed_qty=qty,
        billed_unit_price=billed_unit_price,
        source_line_subtotal=inv_total,
        source_line_total=inv_total,
        signed_line_subtotal=inv_total,
        signed_tax_amount=Decimal("0.0000"),
        signed_line_total=inv_total,
    )
    db.add(inv_line)

    # Add a valid canonical correlation link anchored to PO & Contract
    corr = CorrelationLink(
        id=uuid4(),
        organization_id=org_id,
        anchor_po_id=po.id,
        anchor_contract_id=contract_id,
        from_entity_type="CONTRACT",
        from_entity_id=contract_id,
        to_entity_type="PURCHASE_ORDER",
        to_entity_id=po.id,
        relationship_type="GOVERNS",
        match_method="EXACT_REF_ID",
        confidence_score=Decimal("1.0000"),
        verification_status="VERIFIED",
        evidence_note=f"Contract governs {po_number}",
    )
    db.add(corr)
    db.flush()
    return po, inv


@pytest.fixture(scope="module")
def disposable_pg_0011():
    db_name, maint_url, admin_url, app_url = _create_ephemeral_db_at_0011()
    try:
        org_a, org_b = uuid4(), uuid4()
        lead_a_id, aud_a_id, vp_a_id, vp_b_id = uuid4(), uuid4(), uuid4(), uuid4()
        sup_a_id, le_a_id, plant_a_id, src_a_id = uuid4(), uuid4(), uuid4(), uuid4()

        adm_eng = create_engine(admin_url, future=True)
        AdmSess = sessionmaker(bind=adm_eng, autocommit=False, autoflush=False)
        with AdmSess() as s:
            # Verify strictly at 0011
            assert s.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0011_scc_app_privilege_parity"
            s.execute(text("SELECT set_config('app.rls_bypass', 'on', true)"))
            s.add_all(
                [
                    Organization(id=org_a, code="ORG-16B-A", name="Helios Automotive A"),
                    Organization(id=org_b, code="ORG-16B-B", name="Other Automotive B"),
                ]
            )
            s.flush()
            s.add(
                LegalEntity(
                    id=le_a_id,
                    organization_id=org_a,
                    code="LE-US-01",
                    name="Helios US Corp",
                    country="US",
                    tax_registration="US-EIN-12-3456789",
                )
            )
            s.flush()
            s.add_all(
                [
                    OrganizationSetting(
                        organization_id=org_a,
                        price_variance_tolerance_pct=Decimal("1.50"),
                        quantity_shortfall_tolerance_pct=Decimal("2.00"),
                    ),
                    Plant(id=plant_a_id, organization_id=org_a, legal_entity_id=le_a_id, code="PLT-DET-01", name="Detroit Powertrain"),
                    Supplier(id=sup_a_id, organization_id=org_a, code="SUP-1002", legal_name="Vanguard Forgings Ltd", country="US", category="Metals"),
                    SourceSystem(
                        id=src_a_id,
                        organization_id=org_a,
                        system_code="APEX_ERP",
                        name="ApexERP",
                        domain_type="ERP",
                        vendor_type="APEX_SYNTHETIC",
                        integration_mode="REST_API",
                    ),
                    User(id=lead_a_id, organization_id=org_a, email="lead.a@t16b.example", full_name="Lead A", title="Lead", role="PROCUREMENT_LEAD", password_hash="x"),
                    User(id=aud_a_id, organization_id=org_a, email="aud.a@t16b.example", full_name="Auditor A", title="Auditor", role="COMPLIANCE_AUDITOR", password_hash="x"),
                    User(id=vp_a_id, organization_id=org_a, email="vp.a@t16b.example", full_name="VP A", title="VP", role="VP_PROCUREMENT", password_hash="x"),
                    User(id=vp_b_id, organization_id=org_b, email="vp.b@t16b.example", full_name="VP B", title="VP", role="VP_PROCUREMENT", password_hash="x"),
                ]
            )
            s.commit()
        adm_eng.dispose()

        yield {
            "admin_url": admin_url,
            "app_url": app_url,
            "org_a": org_a,
            "org_b": org_b,
            "lead_a": _make_user(org_a, lead_a_id, "PROCUREMENT_LEAD", "Lead A"),
            "aud_a": _make_user(org_a, aud_a_id, "COMPLIANCE_AUDITOR", "Auditor A"),
            "vp_a": _make_user(org_a, vp_a_id, "VP_PROCUREMENT", "VP A"),
            "vp_b": _make_user(org_b, vp_b_id, "VP_PROCUREMENT", "VP B"),
            "sup_a_id": sup_a_id,
            "plant_a_id": plant_a_id,
            "src_a_id": src_a_id,
        }
    finally:
        _drop_ephemeral_db(db_name, maint_url)


def test_01_temporal_price_base_amendment_future_draft_and_conflict(disposable_pg_0011):
    """Proves Criteria 1-8 on disposable 0011 PostgreSQL DB under `scc_app`."""
    app_url = disposable_pg_0011["app_url"]
    org_a = disposable_pg_0011["org_a"]
    lead_a = disposable_pg_0011["lead_a"]
    aud_a = disposable_pg_0011["aud_a"]
    vp_a = disposable_pg_0011["vp_a"]
    sup_a_id = disposable_pg_0011["sup_a_id"]
    plant_a_id = disposable_pg_0011["plant_a_id"]
    src_a_id = disposable_pg_0011["src_a_id"]

    eng = create_engine(app_url, future=True)
    Sess = sessionmaker(bind=eng, autocommit=False, autoflush=False)
    try:
        with Sess() as db:
            ck = ContractKnowledgeService(repository=PostgresContractKnowledgeRepository(db))

            # Register Contract CTR-16B-001 with base executed v1.0 effective 2026-01-01 ($2,950.00/MT)
            ctr = ck.register_contract(
                actor=vp_a,
                supplier_id=str(sup_a_id),
                supplier_name="Vanguard Forgings Ltd",
                contract_reference="CTR-16B-001",
                title="Forged Alloy Billet Master Supply Agreement",
                contract_type=ContractType.PURCHASE_AGREEMENT,
                effective_date=date(2026, 1, 1),
                execution_status=ExecutionStatus.EXECUTED,
                contract_value=Decimal("2000000.0000"),
                source_record_id="DMS-CTR-16B-001",
                initial_terms_snapshot={
                    "governing_currency": "USD",
                    "price_schedule": [
                        {"skuCode": "SKU-ALLOY-01", "unitPrice": "2950.0000", "maxAllowedVariancePct": "1.50"}
                    ],
                },
                provenance=[_prov("CTR-16B-001_v1.0_Executed.pdf", SHA_BASE)],
            )
            versions = ck.repo.list_versions(tenant_id=str(org_a), contract_id=ctr.contract_id)
            assert len(versions) == 1
            v1_uuid = UUID(versions[0].version_id)

            # Amendment 1: EXECUTED price reduction to $2,810.00/MT effective 2026-03-01
            amd1 = ck.create_amendment(
                actor=lead_a,
                contract_id=ctr.contract_id,
                amendment_reference="AMD-2026-001",
                amendment_number=1,
                title="Q2 Volume Price Reduction",
                effective_date=date(2026, 3, 1),
                changed_clauses=["Clause 4.2 Pricing"],
                original_terms={"unit_prices": {"SKU-ALLOY-01": "2950.0000"}},
                proposed_revised_terms={"unit_prices": {"SKU-ALLOY-01": "2810.0000"}},
                evidence_references=[_prov("AMD-2026-001_Executed.pdf", SHA_AMD1)],
            )
            ck.transition_amendment(actor=lead_a, contract_id=ctr.contract_id, amendment_id=amd1.amendment_id, target_state=AmendmentLifecycleState.SUBMITTED)
            ck.transition_amendment(actor=aud_a, contract_id=ctr.contract_id, amendment_id=amd1.amendment_id, target_state=AmendmentLifecycleState.UNDER_REVIEW)
            ck.transition_amendment(actor=aud_a, contract_id=ctr.contract_id, amendment_id=amd1.amendment_id, target_state=AmendmentLifecycleState.APPROVED)
            ck.transition_amendment(
                actor=vp_a,
                contract_id=ctr.contract_id,
                amendment_id=amd1.amendment_id,
                target_state=AmendmentLifecycleState.EXECUTED,
                executed_document_ref="AMD-2026-001_Executed.pdf",
                executed_document_sha256=SHA_AMD1,
            )

            # Amendment 2: UNSIGNED DRAFT proposing $3,300.00/MT effective 2026-02-01 (MUST NOT override!)
            amd_draft = ck.create_amendment(
                actor=lead_a,
                contract_id=ctr.contract_id,
                amendment_reference="AMD-DRAFT-002",
                amendment_number=2,
                title="Unsigned Supplier Surcharge Draft",
                effective_date=date(2026, 2, 1),
                changed_clauses=["Clause 4.2 Pricing"],
                original_terms={"unit_prices": {"SKU-ALLOY-01": "2950.0000"}},
                proposed_revised_terms={"unit_prices": {"SKU-ALLOY-01": "3300.0000"}},
                evidence_references=[_prov("AMD-DRAFT-002_Unsigned.docx", SHA_DRAFT)],
            )

            # Amendment 3: EXECUTED future amendment ($2,700.00/MT) effective 2026-09-01 (not yet effective in March!)
            amd_future = ck.create_amendment(
                actor=lead_a,
                contract_id=ctr.contract_id,
                amendment_reference="AMD-FUTURE-003",
                amendment_number=3,
                title="Q4 Future Price Stepdown",
                effective_date=date(2026, 9, 1),
                changed_clauses=["Clause 4.2 Pricing"],
                original_terms={"unit_prices": {"SKU-ALLOY-01": "2810.0000"}},
                proposed_revised_terms={"unit_prices": {"SKU-ALLOY-01": "2700.0000"}},
                evidence_references=[_prov("AMD-FUTURE-003_Executed.pdf", SHA_FUTURE)],
            )
            ck.transition_amendment(actor=lead_a, contract_id=ctr.contract_id, amendment_id=amd_future.amendment_id, target_state=AmendmentLifecycleState.SUBMITTED)
            ck.transition_amendment(actor=aud_a, contract_id=ctr.contract_id, amendment_id=amd_future.amendment_id, target_state=AmendmentLifecycleState.UNDER_REVIEW)
            ck.transition_amendment(actor=aud_a, contract_id=ctr.contract_id, amendment_id=amd_future.amendment_id, target_state=AmendmentLifecycleState.APPROVED)
            ck.transition_amendment(
                actor=vp_a,
                contract_id=ctr.contract_id,
                amendment_id=amd_future.amendment_id,
                target_state=AmendmentLifecycleState.EXECUTED,
                executed_document_ref="AMD-FUTURE-003_Executed.pdf",
                executed_document_sha256=SHA_FUTURE,
            )

            # ── Case 1 & 3 & 4: PO on 2026-02-15 (before AMD-1 effective date 2026-03-01, draft active in Feb)
            # Base v1.0 price ($2,950.00) MUST govern; AMD-1 (future on 2026-02-15) & unsigned draft MUST NOT override!
            set_rls_org_context(db, org_a)
            po_feb, _ = _seed_po_grn_qms_invoice(
                db,
                org_id=org_a,
                src_id=src_a_id,
                supplier_id=sup_a_id,
                contract_id=UUID(ctr.contract_id),
                plant_id=plant_a_id,
                po_number="PO-16B-FEB",
                po_date=date(2026, 2, 15),
                sku="SKU-ALLOY-01",
                qty=Decimal("10.0000"),
                po_unit_price=Decimal("2950.0000"),
                invoice_number="INV-16B-FEB",
                invoice_date=date(2026, 2, 20),
                billed_unit_price=Decimal("2950.0000"),
            )
            db.commit()

            res_feb = evaluate_purchase_order(db, organization_id=org_a, po_id=po_feb.id, actor=vp_a, persist=True)
            assert res_feb["overallOutcome"] == "COMPLIANT"
            assert res_feb["contractVersionId"] == str(v1_uuid)
            assert res_feb["linePrices"][0]["contractUnitPrice"] == "2950.0000"
            assert res_feb["linePrices"][0]["priceBasis"] == "CONTRACT_VERSION"
            # Draft & future amendments remain visible as non-binding evidence!
            non_binding_refs = {r["referenceCode"] for r in res_feb["temporalAuthority"]["nonBindingAmendments"]}
            assert amd_draft.amendment_reference in non_binding_refs
            assert amd1.amendment_reference in non_binding_refs
            assert amd_future.amendment_reference in non_binding_refs

            # ── Case 2 & 6 & 7 & 8: PO on 2026-03-10 (AMD-1 $2,810.00 is effective; AMD-3 $2,700.00 is future; draft unsigned)
            # Supplier bills old $2,950.00/MT for 20 MT -> exact $2,800.0000 price variance overcharge!
            set_rls_org_context(db, org_a)
            po_mar, _ = _seed_po_grn_qms_invoice(
                db,
                org_id=org_a,
                src_id=src_a_id,
                supplier_id=sup_a_id,
                contract_id=UUID(ctr.contract_id),
                plant_id=plant_a_id,
                po_number="PO-16B-MAR",
                po_date=date(2026, 3, 10),
                sku="SKU-ALLOY-01",
                qty=Decimal("20.0000"),
                po_unit_price=Decimal("2810.0000"),
                invoice_number="INV-16B-MAR",
                invoice_date=date(2026, 3, 15),
                billed_unit_price=Decimal("2950.0000"),
            )
            db.commit()

            res_mar = evaluate_purchase_order(db, organization_id=org_a, po_id=po_mar.id, actor=vp_a, persist=True)
            assert res_mar["overallOutcome"] == "POTENTIAL_DISCREPANCY"
            assert res_mar["contractVersionId"] == str(v1_uuid)
            assert res_mar["linePrices"][0]["contractUnitPrice"] == "2810.0000"
            assert res_mar["linePrices"][0]["priceBasis"] == "CONTRACT_AMENDMENT"
            assert res_mar["exposure"]["supportedPayable"] == "56200.0000"
            assert res_mar["exposure"]["priceVarianceHold"] == "2800.0000"
            assert res_mar["exposure"]["totalRecommendedHold"] == "2800.0000"
            assert amd1.amendment_reference in res_mar["temporalAuthority"]["appliedAmendmentRefs"]
            # Unsigned draft & future AMD-3 still visible as non-binding!
            mar_non_binding = {r["referenceCode"] for r in res_mar["temporalAuthority"]["nonBindingAmendments"]}
            assert amd_draft.amendment_reference in mar_non_binding
            assert amd_future.amendment_reference in mar_non_binding

            # Verify DB persistence of assurance_runs.contract_version_id on 0011
            set_rls_org_context(db, org_a)
            persisted_run = db.execute(
                select(AssuranceRun).where(AssuranceRun.id == UUID(res_mar["evaluationId"]))
            ).scalar_one()
            assert persisted_run.contract_version_id == v1_uuid

            # ── Case 5: Conflicting same-date executed amendments -> explicit UNRESOLVED/CONFLICTING, NEVER guessed!
            ctr_conf = ck.register_contract(
                actor=vp_a,
                supplier_id=str(sup_a_id),
                supplier_name="Vanguard Forgings Ltd",
                contract_reference="CTR-16B-CONFLICT",
                title="Conflicting Amendment Test Contract",
                contract_type=ContractType.PURCHASE_AGREEMENT,
                effective_date=date(2026, 1, 1),
                execution_status=ExecutionStatus.EXECUTED,
                contract_value=Decimal("500000.0000"),
                source_record_id="DMS-CTR-16B-CONF",
                initial_terms_snapshot={"unit_prices": {"SKU-CONF-01": "100.0000"}},
                provenance=[_prov("CTR-CONF_v1.0.pdf", SHA_BASE)],
            )
            for idx, (price_str, sha) in enumerate((("110.0000", SHA_CONF_A), ("125.0000", SHA_CONF_B)), start=1):
                a = ck.create_amendment(
                    actor=lead_a,
                    contract_id=ctr_conf.contract_id,
                    amendment_reference=f"AMD-CONF-00{idx}",
                    amendment_number=idx,
                    title=f"Conflicting Amendment {idx}",
                    effective_date=date(2026, 4, 1),
                    changed_clauses=["Clause 4.2 Pricing"],
                    original_terms={"unit_prices": {"SKU-CONF-01": "100.0000"}},
                    proposed_revised_terms={"unit_prices": {"SKU-CONF-01": price_str}},
                    evidence_references=[_prov(f"AMD-CONF-{idx}.pdf", sha)],
                )
                ck.transition_amendment(actor=lead_a, contract_id=ctr_conf.contract_id, amendment_id=a.amendment_id, target_state=AmendmentLifecycleState.SUBMITTED)
                ck.transition_amendment(actor=aud_a, contract_id=ctr_conf.contract_id, amendment_id=a.amendment_id, target_state=AmendmentLifecycleState.UNDER_REVIEW)
                ck.transition_amendment(actor=aud_a, contract_id=ctr_conf.contract_id, amendment_id=a.amendment_id, target_state=AmendmentLifecycleState.APPROVED)
                ck.transition_amendment(
                    actor=vp_a,
                    contract_id=ctr_conf.contract_id,
                    amendment_id=a.amendment_id,
                    target_state=AmendmentLifecycleState.EXECUTED,
                    executed_document_ref=f"AMD-CONF-{idx}.pdf",
                    executed_document_sha256=sha,
                )

            set_rls_org_context(db, org_a)
            po_conf, _ = _seed_po_grn_qms_invoice(
                db,
                org_id=org_a,
                src_id=src_a_id,
                supplier_id=sup_a_id,
                contract_id=UUID(ctr_conf.contract_id),
                plant_id=plant_a_id,
                po_number="PO-16B-CONF",
                po_date=date(2026, 4, 15),
                sku="SKU-CONF-01",
                qty=Decimal("10.0000"),
                po_unit_price=Decimal("110.0000"),
                invoice_number="INV-16B-CONF",
                invoice_date=date(2026, 4, 20),
                billed_unit_price=Decimal("110.0000"),
            )
            db.commit()

            res_conf = evaluate_purchase_order(db, organization_id=org_a, po_id=po_conf.id, actor=vp_a, persist=True)
            assert res_conf["linePrices"][0]["priceBasis"] == "CONFLICTING_CONTRACT_PRICE"
            assert res_conf["linePrices"][0]["contractPriceStatus"] == "CONFLICTING"
            assert res_conf["linePrices"][0]["contractUnitPrice"] is None
            cond_codes = {u["code"] for u in res_conf["unresolvedConditions"]}
            assert "COND-CONFLICTING-CONTRACT-AMENDMENT" in cond_codes
            assert res_conf["overallOutcome"] in ("REVIEW_REQUIRED", "POTENTIAL_DISCREPANCY")
    finally:
        eng.dispose()


def test_02_case_escalation_idempotency_tx_rollback_restart_and_rls(disposable_pg_0011):
    """Proves Criteria 9, 10, 11, 12 on disposable 0011 PostgreSQL DB under `scc_app`."""
    app_url = disposable_pg_0011["app_url"]
    org_a = disposable_pg_0011["org_a"]
    org_b = disposable_pg_0011["org_b"]
    vp_a = disposable_pg_0011["vp_a"]
    vp_b = disposable_pg_0011["vp_b"]

    # ── Process 1: Locate March C01 evaluation & failing price check, test rollback + idempotent escalation ──
    eng1 = create_engine(app_url, future=True)
    Sess1 = sessionmaker(bind=eng1, autocommit=False, autoflush=False)
    with Sess1() as db:
        set_rls_org_context(db, org_a)
        mar_run = db.execute(
            select(AssuranceRun).where(
                AssuranceRun.organization_id == org_a,
                AssuranceRun.outcome == "POTENTIAL_DISCREPANCY",
                AssuranceRun.recommended_hold == Decimal("2800.0000"),
            )
        ).scalar_one()
        price_check = db.execute(
            select(AssuranceCheck).where(
                AssuranceCheck.organization_id == org_a,
                AssuranceCheck.run_id == mar_run.id,
                AssuranceCheck.decision_outcome == "FAIL",
            )
        ).scalars().first()
        assert price_check is not None
        eval_id = mar_run.id
        check_id = price_check.id
        expected_cv_id = mar_run.contract_version_id
        assert expected_cv_id is not None

        # Criterion 10: Transactional rollback safety (failure mid-escalation leaves ZERO orphan case or evidence!)
        def _boom():
            raise RuntimeError("Simulated DB failure after AssuranceCase insert")

        with pytest.raises(RuntimeError, match="Simulated DB failure"):
            escalate_check_to_case(
                db,
                actor=vp_a,
                evaluation_id=eval_id,
                check_id=check_id,
                _post_case_hook=_boom,
            )
        db.rollback()
        set_rls_org_context(db, org_a)
        assert db.execute(select(AssuranceCase).where(AssuranceCase.check_id == check_id)).scalar_one_or_none() is None

        # Criterion 9: First escalation creates Case + EvidenceItem + links CorrelationLink + writes AuditLog
        esc1 = escalate_check_to_case(db, actor=vp_a, evaluation_id=eval_id, check_id=check_id)
        assert esc1.created is True
        assert esc1.contract_version_id == expected_cv_id
        assert esc1.claim_amount == Decimal("2800.0000")
        assert esc1.currency == "USD"
        assert esc1.evidence_count == 1
        assert esc1.linked_correlation_count >= 1
        saved_case_id = esc1.case_id
        saved_case_number = esc1.case_number

        # Criterion 9: Repeated escalation is strictly idempotent (reuses existing case, zero duplicates!)
        esc2 = escalate_check_to_case(db, actor=vp_a, evaluation_id=eval_id, check_id=check_id)
        assert esc2.created is False
        assert esc2.case_id == saved_case_id
        assert esc2.case_number == saved_case_number
        assert (
            len(db.execute(select(AssuranceCase).where(AssuranceCase.check_id == check_id)).scalars().all())
            == 1
        )
        assert (
            len(db.execute(select(EvidenceItem).where(EvidenceItem.case_id == saved_case_id)).scalars().all())
            == 1
        )
        assert (
            len(
                db.execute(
                    select(AuditLog).where(
                        AuditLog.organization_id == org_a,
                        AuditLog.action == "ASSURANCE_CHECK_ESCALATED_TO_CASE",
                        AuditLog.entity_ref == saved_case_number,
                    )
                )
                .scalars()
                .all()
            )
            == 1
        )

    # Dispose Process 1 engine completely to simulate full application restart!
    eng1.dispose()

    # ── Process 2 (Fresh Engine + Fresh FastAPI App): Criterion 11 (Restart) + Criterion 12 (RLS Isolation) ──
    eng2 = create_engine(app_url, future=True)
    Sess2 = sessionmaker(bind=eng2, autocommit=False, autoflush=False)
    app = create_app()

    active_user = {"u": vp_a}

    def _override_db():
        s = Sess2()
        try:
            set_rls_org_context(s, active_user["u"].organization_id)
            yield s
        finally:
            clear_rls_context(s)
            s.close()

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_current_user] = lambda: active_user["u"]

    try:
        with TestClient(app) as client:
            # Verify persisted evaluation survives restart with contractVersionId & temporalAuthority
            r_eval = client.get(f"/api/v1/assurance/evaluations/{eval_id}")
            assert r_eval.status_code == 200
            ebody = r_eval.json()["data"]
            assert ebody["contractVersionId"] == str(expected_cv_id)
            assert ebody["exposure"]["priceVarianceHold"] == "2800.0000"

            # Verify persisted case & evidence survive restart
            r_case = client.get(f"/api/v1/assurance/cases/{saved_case_id}")
            assert r_case.status_code == 200
            cbody = r_case.json()["data"]
            assert cbody["assuranceCase"]["caseNumber"] == saved_case_number
            assert len(cbody["evidenceComparisons"]) == 1
            assert "2810.0000" in cbody["evidenceComparisons"][0]["contractExpectation"]

            # Verify HTTP escalate endpoint is idempotent after restart
            r_esc = client.post(f"/api/v1/assurance/evaluations/{eval_id}/checks/{check_id}/escalate")
            assert r_esc.status_code == 200
            assert r_esc.json()["data"]["created"] is False
            assert r_esc.json()["data"]["id"] == str(saved_case_id)

            # Criterion 12: Cross-tenant access DENIED under scc_app + PostgreSQL RLS
            active_user["u"] = vp_b
            assert client.get(f"/api/v1/assurance/evaluations/{eval_id}").status_code == 404
            assert client.get(f"/api/v1/assurance/cases/{saved_case_id}").status_code == 404
            assert (
                client.post(f"/api/v1/assurance/evaluations/{eval_id}/checks/{check_id}/escalate").status_code
                == 404
            )
    finally:
        eng2.dispose()
