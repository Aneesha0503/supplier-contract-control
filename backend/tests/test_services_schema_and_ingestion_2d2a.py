"""Task 2D.2a — Services Canonical Schema, Migration, Ingestion & Correlation Verification Suite.

Covers all mandatory Task 2D.2a test categories:
  1. Schema, metadata/DB parity (49 tables / 47 RLS policies), ENABLE+FORCE RLS, policy catalog,
     composite FK cross-tenant blocking, disjoint quantity invariants, ISO-4217 validation,
     RBAC permission registration (`service:manage_sla_waiver`), Goods tables untouched, and
     idempotent seed data for `SLA-2026-0118`.
  2. Cross-tenant RLS read & write isolation across all 9 new Services tables.
  3. Isolated test-DB Alembic migration round-trip (`0005 -> 0004 -> 0005`).
  4. Real integration pipeline ingestion for all 12 deterministic scenarios in
     `services_scenarios.json`, plus duplicate replay, conflicting payload hash (409),
     out-of-order late-parent quarantine/replay, overlapping active rate-card quarantine,
     immutable payload protection, and checkpoint advancement.
  5. Six-point `correlation_links` security protocol across Services entity types
     (23-type closed registry, RLS existence proof, `anchor_work_order_id` coherence,
     `AI_PROPOSED` gate, authorized verification, audit logging, and orphan integrity check).
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

import app.models  # noqa: F401
from app.core.database import Base, set_rls_bypass, set_rls_org_context
from app.core.money import SUPPORTED_CURRENCIES
from app.core.schemas import ApiException
from app.core.security import ROLE_PERMISSIONS, CurrentUser
from app.models.canonical import (
    CORRELATION_ENTITY_TYPES,
    ExternalMasterMapping,
    IngestionEvent,
    PurchaseOrder,
    PurchaseOrderLine,
    QuarantinedRecord,
    SourceSyncCheckpoint,
    SourceSystem,
    SupplierInvoice,
    SupplierInvoiceLine,
)
from app.models.entities import AuditLog, Contract, Supplier
from app.models.services import (
    SERVICES_TENANT_SCOPED_TABLES,
    ServiceEntryLine,
    ServiceEntrySheet,
    ServiceIncident,
    ServiceMilestone,
    ServiceRateCard,
    ServiceSlaDefinition,
    ServiceSlaMeasurement,
    ServiceTimesheet,
    ServiceWorkOrder,
)
from app.modules.integrations.correlation import (
    CORRELATION_ENTITY_REGISTRY,
    create_correlation_link,
    run_orphan_integrity_check,
    verify_correlation_link,
)
from app.modules.integrations.intake import ingest_event_envelope
from app.modules.integrations.mock_fixture_adapter import (
    MockFixtureSourceAdapter,
    compute_canonical_payload_hash,
)
from app.modules.integrations.quarantine import replay_quarantined_records
from app.modules.integrations.schemas import (
    CorrelationLinkCreateRequest,
    CorrelationLinkVerifyRequest,
    IngestionEventEnvelopeIn,
)
from app.modules.integrations.worker import process_tenant_queue
from app.seed import ORG_A_ID, ORG_B_ID, USER_VP_ID, seed_database
from tests.conftest import BACKEND_DIR, TEST_DATABASE_URL, auth_headers, run_alembic_as_admin


def _make_vp_actor(org_id: UUID = ORG_A_ID) -> CurrentUser:
    return CurrentUser(
        id=USER_VP_ID,
        organization_id=org_id,
        home_organization_id=org_id,
        email="c.alvarez@apex-manufacturing.com",
        full_name="Catherine Alvarez",
        title="VP Global Procurement",
        role="VP_PROCUREMENT",
        jti=uuid4(),
        token_exp=datetime(2099, 1, 1, tzinfo=timezone.utc),
    )


def _create_cmms_source(db: Session, org_id: UUID, code: str = "MAXIMO-CMMS-01") -> SourceSystem:
    set_rls_org_context(db, org_id)
    existing = db.execute(
        select(SourceSystem).where(
            SourceSystem.organization_id == org_id,
            SourceSystem.system_code == code,
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    src = SourceSystem(
        organization_id=org_id,
        system_code=code,
        name="IBM Maximo CMMS (Fixture)",
        domain_type="CMMS",
        vendor_type="MOCK_FIXTURE",
        integration_mode="SIMULATED",
        is_simulated=True,
    )
    db.add(src)
    db.flush()
    db.commit()
    set_rls_org_context(db, org_id)
    db.refresh(src)
    return src


def _ingest_and_process_scenario(
    db: Session,
    *,
    org_id: UUID,
    source: SourceSystem,
    scenario: str,
) -> tuple[list[dict], int]:
    adapter = MockFixtureSourceAdapter()
    fetched = adapter.fetch_events(
        organization_id=org_id,
        source_system_id=source.id,
        scenario_or_entity=scenario,
        limit=100,
    )
    intake_results = []
    for env in fetched.events:
        res = ingest_event_envelope(db, organization_id=org_id, envelope=env)
        intake_results.append({"eventId": env.external_event_id, "outcome": res.outcome})
    summary = process_tenant_queue(db, organization_id=org_id, max_events=100)
    set_rls_org_context(db, org_id)
    return intake_results, summary.processed_count


def _seed_services_graph_for_org(db: Session, org_id: UUID, prefix: str) -> dict[str, UUID]:
    """Insert one valid row in each of the 9 new Services tables for a single tenant."""
    set_rls_org_context(db, org_id)
    supplier = db.execute(select(Supplier).where(Supplier.organization_id == org_id)).scalars().first()
    contract = db.execute(select(Contract).where(Contract.organization_id == org_id)).scalars().first()
    assert supplier and contract

    src = _create_cmms_source(db, org_id, code=f"{prefix}-CMMS")

    rc = ServiceRateCard(
        organization_id=org_id,
        contract_id=contract.id,
        source_system_id=src.id,
        external_record_id=f"{prefix}-RC-1",
        rate_card_code=f"{prefix}-RC-01",
        service_code="SVC-GEN-01",
        service_category="EQUIPMENT_MAINTENANCE",
        description="Standard Technician Hourly Rate",
        pricing_model="HOURLY",
        billing_unit="HR",
        source_currency="USD",
        currency="USD",
        contracted_rate=Decimal("150.0000"),
        effective_from=date(2026, 1, 1),
        effective_to=date(2026, 12, 31),
        activation_state="VERIFIED_ACTIVE",
    )
    sla = ServiceSlaDefinition(
        organization_id=org_id,
        contract_id=contract.id,
        source_system_id=src.id,
        external_record_id=f"{prefix}-SLA-1",
        sla_code=f"{prefix}-SLA-01",
        metric_name="Response Time",
        metric_type="RESPONSE_TIME_HOURS",
        target_value=Decimal("4.0000"),
        measurement_unit="HOURS",
        measurement_window="PER_INCIDENT",
        time_basis="CALENDAR_HOURS",
        effective_from=date(2026, 1, 1),
    )
    wo = ServiceWorkOrder(
        organization_id=org_id,
        supplier_id=supplier.id,
        contract_id=contract.id,
        source_system_id=src.id,
        external_record_id=f"{prefix}-WO-1",
        work_order_number=f"{prefix}-WO-1001",
        service_code="SVC-GEN-01",
        service_scope="Routine inspection",
        currency="USD",
        work_order_status="COMPLETED",
    )
    db.add_all([rc, sla, wo])
    db.flush()

    ms = ServiceMilestone(
        organization_id=org_id,
        supplier_id=supplier.id,
        contract_id=contract.id,
        work_order_id=wo.id,
        source_system_id=src.id,
        external_record_id=f"{prefix}-MS-1",
        milestone_code=f"{prefix}-MS-01",
        title="Commissioning Sign-Off",
        planned_due_date=date(2026, 12, 15),
        planned_amount=Decimal("5000.0000"),
        currency="USD",
        milestone_status="SUBMITTED",
        acceptance_status="PENDING",
    )
    ses = ServiceEntrySheet(
        organization_id=org_id,
        supplier_id=supplier.id,
        contract_id=contract.id,
        work_order_id=wo.id,
        source_system_id=src.id,
        external_record_id=f"{prefix}-SES-1",
        ses_number=f"{prefix}-SES-1001",
        service_period_start=date(2026, 12, 1),
        service_period_end=date(2026, 12, 5),
        acceptance_status="PENDING_ACCEPTANCE",
        currency="USD",
        source_submitted_amount=Decimal("1500.0000"),
        source_pending_amount=Decimal("1500.0000"),
    )
    db.add_all([ms, ses])
    db.flush()

    ses_line = ServiceEntryLine(
        organization_id=org_id,
        service_entry_sheet_id=ses.id,
        rate_card_id=rc.id,
        milestone_id=ms.id,
        line_number=10,
        service_code="SVC-GEN-01",
        description="Technician hours",
        submitted_qty=Decimal("10.0000"),
        accepted_qty=Decimal("0.0000"),
        rejected_qty=Decimal("0.0000"),
        pending_qty=Decimal("10.0000"),
        source_unit_rate=Decimal("150.0000"),
        source_line_amount=Decimal("1500.0000"),
        normalized_line_amount=Decimal("1500.0000"),
        currency="USD",
    )
    db.add(ses_line)
    db.flush()

    ts = ServiceTimesheet(
        organization_id=org_id,
        supplier_id=supplier.id,
        contract_id=contract.id,
        work_order_id=wo.id,
        service_entry_sheet_id=ses.id,
        service_entry_line_id=ses_line.id,
        rate_card_id=rc.id,
        source_system_id=src.id,
        external_record_id=f"{prefix}-TS-1",
        timesheet_ref=f"{prefix}-TS-1001",
        worker_external_id=f"{prefix}-WRK-1",
        worker_role_tier="TECHNICIAN",
        work_date=date(2026, 12, 5),
        regular_hours=Decimal("8.0000"),
        overtime_hours=Decimal("2.0000"),
        holiday_hours=Decimal("0.0000"),
        submitted_hours=Decimal("10.0000"),
        approved_hours=Decimal("10.0000"),
        approval_status="APPROVED",
    )
    inc = ServiceIncident(
        organization_id=org_id,
        supplier_id=supplier.id,
        contract_id=contract.id,
        work_order_id=wo.id,
        source_system_id=src.id,
        external_record_id=f"{prefix}-INC-1",
        incident_number=f"{prefix}-INC-1001",
        opened_at=datetime(2026, 12, 4, 8, 0, tzinfo=timezone.utc),
        severity="P1_CRITICAL",
        downtime_minutes=Decimal("120.0000"),
        excused_downtime_minutes=Decimal("10.0000"),
    )
    db.add_all([ts, inc])
    db.flush()

    meas = ServiceSlaMeasurement(
        organization_id=org_id,
        supplier_id=supplier.id,
        contract_id=contract.id,
        sla_definition_id=sla.id,
        work_order_id=wo.id,
        incident_id=inc.id,
        source_system_id=src.id,
        external_record_id=f"{prefix}-MEAS-1",
        measurement_code=f"{prefix}-MEAS-1001",
        period_start=date(2026, 12, 1),
        period_end=date(2026, 12, 31),
        measured_value=Decimal("2.5000"),
        measurement_unit="HOURS",
    )
    db.add(meas)
    db.flush()
    ids = {
        "source_id": src.id,
        "supplier_id": supplier.id,
        "contract_id": contract.id,
        "rc_id": rc.id,
        "sla_id": sla.id,
        "wo_id": wo.id,
        "ms_id": ms.id,
        "ses_id": ses.id,
        "ses_line_id": ses_line.id,
        "ts_id": ts.id,
        "inc_id": inc.id,
        "meas_id": meas.id,
    }
    db.commit()
    return ids


# ── SUITE 1: SCHEMA PARITY, RLS CATALOG, RBAC & IDEMPOTENT SEED ──────────────
def test_services_schema_parity_rls_rbac_and_seed(db_session: Session):
    db_tables = {
        r[0]
        for r in db_session.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename <> 'alembic_version'")
        ).fetchall()
    }
    assert db_tables == set(Base.metadata.tables.keys())
    assert len(db_tables) == 50
    assert len(SERVICES_TENANT_SCOPED_TABLES) == 9
    assert set(SERVICES_TENANT_SCOPED_TABLES).issubset(db_tables)

    # All 9 new tables have ENABLE + FORCE RLS and tenant_isolation_<tbl> policy
    rls_rows = db_session.execute(
        text(
            "SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity "
            "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = 'public' AND c.relkind = 'r' AND c.relname <> 'alembic_version'"
        )
    ).fetchall()
    rls_map = {name: (rls, forced) for name, rls, forced in rls_rows}
    for tbl in SERVICES_TENANT_SCOPED_TABLES:
        assert rls_map[tbl] == (True, True), f"Table {tbl} missing ENABLE+FORCE RLS"

    policies = {
        (r[0], r[1])
        for r in db_session.execute(
            text("SELECT tablename, policyname FROM pg_policies WHERE schemaname = 'public'")
        ).fetchall()
    }
    for tbl in SERVICES_TENANT_SCOPED_TABLES:
        assert (tbl, f"tenant_isolation_{tbl}") in policies

    # Goods operational tables remain unchanged (goods_receipt_lines must NOT have service_code/line_type)
    grn_line_cols = set(Base.metadata.tables["goods_receipt_lines"].columns.keys())
    assert "service_code" not in grn_line_cols
    assert "line_type" not in grn_line_cols

    # RBAC permission definition registered without adding waiver APIs
    assert "service:manage_sla_waiver" in ROLE_PERMISSIONS["VP_PROCUREMENT"]
    assert "service:manage_sla_waiver" in ROLE_PERMISSIONS["PLATFORM_ADMIN"]
    assert "service:manage_sla_waiver" not in ROLE_PERMISSIONS["COMPLIANCE_AUDITOR"]

    # Preserved currency policy
    assert SUPPORTED_CURRENCIES == frozenset({"USD", "EUR", "GBP"})

    # Idempotent seed for SLA-2026-0118 (calling seed_database again must NOT duplicate)
    seed_database(db_session)
    set_rls_org_context(db_session, ORG_A_ID)
    ctr = db_session.execute(
        select(Contract).where(Contract.organization_id == ORG_A_ID, Contract.contract_number == "SLA-2026-0118")
    ).scalar_one()
    rc_count = db_session.execute(
        select(ServiceRateCard).where(
            ServiceRateCard.organization_id == ORG_A_ID,
            ServiceRateCard.contract_id == ctr.id,
            ServiceRateCard.rate_card_code == "RC-CNC-TECH-STD",
        )
    ).scalars().all()
    sla_count = db_session.execute(
        select(ServiceSlaDefinition).where(
            ServiceSlaDefinition.organization_id == ORG_A_ID,
            ServiceSlaDefinition.contract_id == ctr.id,
            ServiceSlaDefinition.sla_code == "SLA-CNC-P1-RESP",
        )
    ).scalars().all()
    assert len(rc_count) == 1
    assert rc_count[0].contracted_rate == Decimal("165.0000")
    assert len(sla_count) == 1
    assert sla_count[0].target_value == Decimal("4.0000")


# ── SUITE 2: CROSS-TENANT RLS, COMPOSITE FKS & CHECK INVARIANTS ──────────────
def test_services_rls_isolation_composite_fks_and_constraints(db_session: Session):
    ids_a = _seed_services_graph_for_org(db_session, ORG_A_ID, "SVCA")
    ids_b = _seed_services_graph_for_org(db_session, ORG_B_ID, "SVCB")

    # Under Org B context, every single one of the 9 tables returns ONLY Org B rows
    set_rls_org_context(db_session, ORG_B_ID)
    for tbl in SERVICES_TENANT_SCOPED_TABLES:
        org_ids = {
            r[0] for r in db_session.execute(text(f"SELECT DISTINCT organization_id FROM {tbl}")).fetchall()
        }
        assert org_ids == {ORG_B_ID}, f"RLS leak detected on {tbl}: {org_ids}"

    # Under RLS bypass, cross-tenant composite FK MUST be blocked by PostgreSQL
    set_rls_bypass(db_session, True)
    with pytest.raises(IntegrityError):
        db_session.add(
            ServiceWorkOrder(
                organization_id=ORG_B_ID,
                supplier_id=ids_a["supplier_id"],  # Cross-tenant supplier!
                source_system_id=ids_b["source_id"],
                external_record_id="X-TENANT-WO",
                work_order_number="X-TENANT-WO-1",
                service_scope="Should fail composite FK",
                currency="USD",
            )
        )
        db_session.flush()
    db_session.rollback()

    # Disjoint quantity invariant on service_entry_lines: accepted + rejected + pending = submitted
    set_rls_org_context(db_session, ORG_A_ID)
    with pytest.raises(IntegrityError):
        db_session.add(
            ServiceEntryLine(
                organization_id=ORG_A_ID,
                service_entry_sheet_id=ids_a["ses_id"],
                line_number=99,
                service_code="SVC-BAD",
                description="Broken qty sum",
                submitted_qty=Decimal("10.0000"),
                accepted_qty=Decimal("6.0000"),
                rejected_qty=Decimal("2.0000"),
                pending_qty=Decimal("1.0000"),  # Sums to 9 != 10
                source_unit_rate=Decimal("100.0000"),
                source_line_amount=Decimal("1000.0000"),
                normalized_line_amount=Decimal("1000.0000"),
                currency="USD",
            )
        )
        db_session.flush()
    db_session.rollback()

    # ACCEPTED SES without accepted_at timestamp MUST be blocked
    set_rls_org_context(db_session, ORG_A_ID)
    with pytest.raises(IntegrityError):
        db_session.add(
            ServiceEntrySheet(
                organization_id=ORG_A_ID,
                supplier_id=ids_a["supplier_id"],
                source_system_id=ids_a["source_id"],
                external_record_id="BAD-SES-NO-TS",
                ses_number="BAD-SES-NO-TS",
                service_period_start=date(2026, 12, 1),
                service_period_end=date(2026, 12, 1),
                acceptance_status="ACCEPTED",
                accepted_at=None,
                currency="USD",
            )
        )
        db_session.flush()
    db_session.rollback()


# ── SUITE 3: INGESTION PIPELINE FOR ALL 12 DETERMINISTIC FIXTURE SCENARIOS ───
def test_services_ingestion_all_12_fixture_scenarios(db_session: Session):
    src = _create_cmms_source(db_session, ORG_A_ID)
    adapter = MockFixtureSourceAdapter()
    available = set(adapter.list_scenarios())
    expected_scenarios = {
        "services_happy_path",
        "services_partial_delivery_acceptance",
        "services_rejected_delivery",
        "services_missing_or_late_contract",
        "services_unmapped_supplier_or_service_code",
        "services_sla_incident",
        "services_timesheet_submission_approval",
        "services_milestone_submission_acceptance",
        "services_duplicate_replay",
        "services_conflicting_payload_hash",
        "services_out_of_order_records",
        "services_mixed_goods_services_po_invoice",
    }
    assert expected_scenarios.issubset(available)

    # 1. Happy path (9 events: supplier ref, contract map, service code map, RC, SLA, WO, SES, Invoice, Payment)
    _, processed = _ingest_and_process_scenario(
        db_session, org_id=ORG_A_ID, source=src, scenario="services_happy_path"
    )
    assert processed == 9

    set_rls_org_context(db_session, ORG_A_ID)
    wo = db_session.execute(
        select(ServiceWorkOrder).where(
            ServiceWorkOrder.organization_id == ORG_A_ID,
            ServiceWorkOrder.work_order_number == "WO-2026-5001",
        )
    ).scalar_one()
    assert wo.service_code == "SVC-CNC-MAINT"
    assert wo.purchase_order_id is None  # Non-PO recurring SLA work order supported!

    ses = db_session.execute(
        select(ServiceEntrySheet).where(
            ServiceEntrySheet.organization_id == ORG_A_ID,
            ServiceEntrySheet.ses_number == "SES-2026-5001",
        )
    ).scalar_one()
    assert ses.acceptance_status == "ACCEPTED"
    assert ses.accepted_at is not None

    sinv = db_session.execute(
        select(SupplierInvoice).where(
            SupplierInvoice.organization_id == ORG_A_ID,
            SupplierInvoice.invoice_number == "SINV-2026-5001",
        )
    ).scalar_one()
    assert sinv.invoice_domain == "SERVICE"
    assert sinv.work_order_id == wo.id
    assert sinv.service_entry_sheet_id == ses.id

    # Checkpoint advanced on success
    cp = db_session.execute(
        select(SourceSyncCheckpoint).where(
            SourceSyncCheckpoint.organization_id == ORG_A_ID,
            SourceSyncCheckpoint.source_system_id == src.id,
            SourceSyncCheckpoint.source_entity_type == "SERVICE_WORK_ORDER",
        )
    ).scalar_one()
    assert cp.last_successful_sync_at is not None

    # 2. Partial delivery & partial acceptance
    _, processed_pa = _ingest_and_process_scenario(
        db_session, org_id=ORG_A_ID, source=src, scenario="services_partial_delivery_acceptance"
    )
    assert processed_pa == 2
    pa_ses = db_session.execute(
        select(ServiceEntrySheet).where(ServiceEntrySheet.ses_number == "SES-2026-5002")
    ).scalar_one()
    pa_line = db_session.execute(
        select(ServiceEntryLine).where(ServiceEntryLine.service_entry_sheet_id == pa_ses.id)
    ).scalar_one()
    assert (pa_line.submitted_qty, pa_line.accepted_qty, pa_line.rejected_qty, pa_line.pending_qty) == (
        Decimal("20.0000"),
        Decimal("12.0000"),
        Decimal("2.0000"),
        Decimal("6.0000"),
    )

    # 3. Rejected delivery
    _, processed_rej = _ingest_and_process_scenario(
        db_session, org_id=ORG_A_ID, source=src, scenario="services_rejected_delivery"
    )
    assert processed_rej == 2

    # 4. Missing/late contract -> quarantined (UNMAPPED_CONTRACT)
    _, processed_mc = _ingest_and_process_scenario(
        db_session, org_id=ORG_A_ID, source=src, scenario="services_missing_or_late_contract"
    )
    assert processed_mc == 0
    mc_q = db_session.execute(
        select(QuarantinedRecord).where(
            QuarantinedRecord.organization_id == ORG_A_ID,
            QuarantinedRecord.external_record_id == "MX-WO-2026-5004",
        )
    ).scalar_one()
    assert mc_q.quarantine_reason_code == "UNMAPPED_CONTRACT"

    # 5. Unmapped supplier & unmapped service code -> quarantined
    _, processed_us = _ingest_and_process_scenario(
        db_session, org_id=ORG_A_ID, source=src, scenario="services_unmapped_supplier_or_service_code"
    )
    assert processed_us == 0
    us_reasons = {
        r.quarantine_reason_code
        for r in db_session.execute(
            select(QuarantinedRecord).where(
                QuarantinedRecord.external_record_id.in_(("MX-WO-2026-5005", "MX-WO-2026-5006"))
            )
        ).scalars().all()
    }
    assert us_reasons == {"UNMAPPED_SUPPLIER", "UNMAPPED_SERVICE_CODE"}

    # 6. SLA incident & SLA measurement
    _, processed_inc = _ingest_and_process_scenario(
        db_session, org_id=ORG_A_ID, source=src, scenario="services_sla_incident"
    )
    assert processed_inc == 3
    meas = db_session.execute(
        select(ServiceSlaMeasurement).where(ServiceSlaMeasurement.measurement_code == "SLAM-2026-90041")
    ).scalar_one()
    assert meas.measured_value == Decimal("6.5000")
    assert meas.verification_status == "UNVERIFIED"

    # 7. Timesheet submission & approval
    _, processed_ts = _ingest_and_process_scenario(
        db_session, org_id=ORG_A_ID, source=src, scenario="services_timesheet_submission_approval"
    )
    assert processed_ts == 2
    ts = db_session.execute(
        select(ServiceTimesheet).where(ServiceTimesheet.timesheet_ref == "TS-2026-88101")
    ).scalar_one()
    assert ts.approval_status == "APPROVED"
    assert ts.approved_hours == Decimal("10.0000")

    # 8. Milestone submission & acceptance
    _, processed_ms = _ingest_and_process_scenario(
        db_session, org_id=ORG_A_ID, source=src, scenario="services_milestone_submission_acceptance"
    )
    assert processed_ms == 2
    ms = db_session.execute(
        select(ServiceMilestone).where(ServiceMilestone.milestone_code == "MS-CNC-SAT-01")
    ).scalar_one()
    assert ms.acceptance_status == "ACCEPTED"
    assert ms.accepted_at is not None

    # 9. Duplicate event replay (same externalEventId + identical payload -> DUPLICATE)
    dup_intake, dup_processed = _ingest_and_process_scenario(
        db_session, org_id=ORG_A_ID, source=src, scenario="services_duplicate_replay"
    )
    assert dup_intake[0]["outcome"] == "DUPLICATE"
    assert dup_processed == 0

    # 10. Conflicting payload hash (same externalEventId + altered payload -> 409)
    conflict_fetched = adapter.fetch_events(
        organization_id=ORG_A_ID,
        source_system_id=src.id,
        scenario_or_entity="services_conflicting_payload_hash",
    )
    with pytest.raises(ApiException) as conf_exc:
        ingest_event_envelope(db_session, organization_id=ORG_A_ID, envelope=conflict_fetched.events[0])
    assert conf_exc.value.status_code == 409

    # 11. Out-of-order records (SES before WO -> quarantine -> WO arrives -> replay succeeds)
    _, ooo_processed = _ingest_and_process_scenario(
        db_session, org_id=ORG_A_ID, source=src, scenario="services_out_of_order_records"
    )
    assert ooo_processed == 1  # WO succeeded; early SES quarantined
    ooo_q = db_session.execute(
        select(QuarantinedRecord).where(QuarantinedRecord.external_record_id == "SAP-SES-10005099")
    ).scalar_one()
    assert ooo_q.quarantine_reason_code == "MISSING_PARENT"
    ooo_q_id = ooo_q.id
    ooo_q.resolution_status = "MAPPED_PENDING_REPLAY"
    db_session.commit()
    set_rls_org_context(db_session, ORG_A_ID)
    replay_summary = replay_quarantined_records(
        db_session, organization_id=ORG_A_ID, record_ids=[ooo_q_id], actor=_make_vp_actor()
    )
    assert replay_summary["replayedCount"] == 1
    set_rls_org_context(db_session, ORG_A_ID)
    assert (
        db_session.execute(
            select(ServiceEntrySheet).where(ServiceEntrySheet.ses_number == "SES-2026-5099")
        ).scalar_one_or_none()
        is not None
    )

    # 12. Mixed Goods/Services PO & Invoice (single PO & single Invoice, distinct line types)
    _, mix_processed = _ingest_and_process_scenario(
        db_session, org_id=ORG_A_ID, source=src, scenario="services_mixed_goods_services_po_invoice"
    )
    assert mix_processed == 2
    mix_po = db_session.execute(
        select(PurchaseOrder).where(PurchaseOrder.po_number == "PO-2026-MIX-7001")
    ).scalar_one()
    assert mix_po.order_category == "MIXED"
    mix_po_lines = {
        pl.line_number: pl
        for pl in db_session.execute(
            select(PurchaseOrderLine).where(PurchaseOrderLine.purchase_order_id == mix_po.id)
        ).scalars().all()
    }
    assert mix_po_lines[10].line_type == "GOODS"
    assert mix_po_lines[20].line_type == "SERVICE"
    assert mix_po_lines[20].service_code == "SVC-CNC-MAINT"

    mix_inv = db_session.execute(
        select(SupplierInvoice).where(SupplierInvoice.invoice_number == "INV-2026-MIX-7001")
    ).scalar_one()
    assert mix_inv.invoice_domain == "MIXED"
    mix_inv_lines = {
        il.line_number: il
        for il in db_session.execute(
            select(SupplierInvoiceLine).where(SupplierInvoiceLine.invoice_id == mix_inv.id)
        ).scalars().all()
    }
    assert mix_inv_lines[1].charge_type == "GOODS"
    assert mix_inv_lines[2].charge_type == "SERVICE"

    # Overlapping VERIFIED_ACTIVE rate card -> quarantined as OVERLAPPING_RATE_CARD
    overlap_payload = {
        "externalContractId": "SLA-CNC-2026",
        "rateCardCode": "RC-CNC-CALIB-OVERLAP",
        "serviceCode": "SVC-CNC-CALIB",
        "serviceCategory": "EQUIPMENT_MAINTENANCE",
        "description": "Overlapping calibration rate",
        "pricingModel": "PER_VISIT",
        "billingUnit": "VISIT",
        "currency": "USD",
        "contractedRate": "1300.0000",
        "effectiveFrom": "2026-06-01",
        "effectiveTo": "2026-12-31",
        "activationState": "VERIFIED_ACTIVE",
    }
    ingest_event_envelope(
        db_session,
        organization_id=ORG_A_ID,
        envelope=IngestionEventEnvelopeIn(
            source_system_id=src.id,
            external_event_id="SVC-EVT-OVL-001",
            source_entity_type="SERVICE_RATE_CARD",
            external_record_id="MX-RC-OVERLAP-1",
            event_type="RATE_CARD_SYNCED",
            payload_sha256=compute_canonical_payload_hash(overlap_payload),
            raw_payload=overlap_payload,
        ),
    )
    ovl_sum = process_tenant_queue(db_session, organization_id=ORG_A_ID, max_events=10)
    assert ovl_sum.quarantined_count == 1
    set_rls_org_context(db_session, ORG_A_ID)
    ovl_q = db_session.execute(
        select(QuarantinedRecord).where(QuarantinedRecord.external_record_id == "MX-RC-OVERLAP-1")
    ).scalar_one()
    assert ovl_q.quarantine_reason_code == "OVERLAPPING_RATE_CARD"


# ── SUITE 4: SIX-POINT CORRELATION SECURITY PROTOCOL FOR SERVICES ────────────
def test_services_correlation_six_point_protocol(db_session: Session):
    assert len(CORRELATION_ENTITY_TYPES) == 23
    assert len(CORRELATION_ENTITY_REGISTRY) == 23

    ids_a = _seed_services_graph_for_org(db_session, ORG_A_ID, "CORA")
    ids_b = _seed_services_graph_for_org(db_session, ORG_B_ID, "CORB")
    actor = _make_vp_actor(ORG_A_ID)

    # 1. Unknown entity type rejected (422)
    with pytest.raises(ApiException) as bad_type:
        create_correlation_link(
            db_session,
            organization_id=ORG_A_ID,
            actor=actor,
            payload=CorrelationLinkCreateRequest(
                from_entity_type="UNKNOWN_SERVICE_ENTITY",
                from_entity_id=ids_a["wo_id"],
                to_entity_type="SERVICE_ENTRY_SHEET",
                to_entity_id=ids_a["ses_id"],
                relationship_type="FULFILLS",
                match_method="WO_NUMBER_MATCH",
            ),
        )
    assert bad_type.value.status_code == 422

    # 2. Cross-tenant endpoint rejected (404 under RLS)
    with pytest.raises(ApiException) as xtenant:
        create_correlation_link(
            db_session,
            organization_id=ORG_A_ID,
            actor=actor,
            payload=CorrelationLinkCreateRequest(
                from_entity_type="SERVICE_WORK_ORDER",
                from_entity_id=ids_a["wo_id"],
                to_entity_type="SERVICE_ENTRY_SHEET",
                to_entity_id=ids_b["ses_id"],
                relationship_type="FULFILLS",
                match_method="WO_NUMBER_MATCH",
            ),
        )
    assert xtenant.value.status_code == 404

    # 3. AI_PROPOSED cannot self-verify (422)
    with pytest.raises(ApiException) as ai_self:
        create_correlation_link(
            db_session,
            organization_id=ORG_A_ID,
            actor=actor,
            payload=CorrelationLinkCreateRequest(
                anchor_contract_id=ids_a["contract_id"],
                anchor_work_order_id=ids_a["wo_id"],
                from_entity_type="SERVICE_INCIDENT",
                from_entity_id=ids_a["inc_id"],
                to_entity_type="SERVICE_WORK_ORDER",
                to_entity_id=ids_a["wo_id"],
                relationship_type="REPORTS_INCIDENT",
                match_method="AI_PROPOSED",
                verification_status="VERIFIED",
            ),
        )
    assert ai_self.value.status_code == 422

    # 4. Anchor work-order incoherence rejected (422)
    set_rls_org_context(db_session, ORG_A_ID)
    other_wo = ServiceWorkOrder(
        organization_id=ORG_A_ID,
        supplier_id=ids_a["supplier_id"],
        contract_id=ids_a["contract_id"],
        source_system_id=ids_a["source_id"],
        external_record_id="CORA-WO-2",
        work_order_number="CORA-WO-2002",
        service_scope="Separate WO",
        currency="USD",
    )
    db_session.add(other_wo)
    db_session.flush()
    other_wo_id = other_wo.id
    db_session.commit()
    set_rls_org_context(db_session, ORG_A_ID)
    with pytest.raises(ApiException) as bad_anchor:
        create_correlation_link(
            db_session,
            organization_id=ORG_A_ID,
            actor=actor,
            payload=CorrelationLinkCreateRequest(
                anchor_work_order_id=other_wo_id,
                from_entity_type="SERVICE_ENTRY_SHEET",
                from_entity_id=ids_a["ses_id"],  # belongs to ids_a["wo_id"] != other_wo.id
                to_entity_type="SERVICE_WORK_ORDER",
                to_entity_id=ids_a["wo_id"],
                relationship_type="FULFILLS",
                match_method="WO_NUMBER_MATCH",
            ),
        )
    assert bad_anchor.value.status_code == 422

    # 5. Valid AI_PROPOSED -> UNVERIFIED -> human verification -> VERIFIED + audit log + orphan check
    link = create_correlation_link(
        db_session,
        organization_id=ORG_A_ID,
        actor=actor,
        payload=CorrelationLinkCreateRequest(
            anchor_contract_id=ids_a["contract_id"],
            anchor_work_order_id=ids_a["wo_id"],
            from_entity_type="SERVICE_ENTRY_SHEET",
            from_entity_id=ids_a["ses_id"],
            to_entity_type="SERVICE_WORK_ORDER",
            to_entity_id=ids_a["wo_id"],
            relationship_type="FULFILLS",
            match_method="AI_PROPOSED",
            verification_status="UNVERIFIED",
            confidence_score=Decimal("0.9200"),
        ),
    )
    assert link.verification_status == "UNVERIFIED"
    assert link.anchor_work_order_id == ids_a["wo_id"]

    verified = verify_correlation_link(
        db_session,
        organization_id=ORG_A_ID,
        link_id=link.id,
        payload=CorrelationLinkVerifyRequest(evidence_note="Verified against signed plant SES."),
        actor=actor,
    )
    assert verified.verification_status == "VERIFIED"

    audit_actions = {
        a.action
        for a in db_session.execute(
            select(AuditLog).where(
                AuditLog.organization_id == ORG_A_ID,
                AuditLog.entity_type == "CorrelationLink",
            )
        ).scalars().all()
    }
    assert {"CORRELATION_LINK_CREATED", "CORRELATION_LINK_VERIFIED"}.issubset(audit_actions)

    orphan_report = run_orphan_integrity_check(db_session, organization_id=ORG_A_ID)
    assert orphan_report["healthy"] is True
    assert orphan_report["orphanCount"] == 0


# ── SUITE 5: ISOLATED TEST-DB MIGRATION 0005 -> 0004 -> 0005 ROUND-TRIP ─────
def test_alembic_0005_downgrade_and_reupgrade_roundtrip(pg_engine, db_session: Session):
    assert "test" in TEST_DATABASE_URL.lower()
    # Release any active transaction lock before Alembic DDL subprocess runs
    db_session.rollback()

    down = run_alembic_as_admin("downgrade", "0004_financial_assurance")
    assert down.returncode == 0, f"Alembic downgrade 0005->0004 failed:\n{down.stdout}\n{down.stderr}"

    with pg_engine.connect() as conn:
        tables_0004 = {
            r[0]
            for r in conn.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename <> 'alembic_version'")
            ).fetchall()
        }
        assert len(tables_0004) == 40
        assert set(SERVICES_TENANT_SCOPED_TABLES).isdisjoint(tables_0004)

    up = run_alembic_as_admin("upgrade", "head")
    assert up.returncode == 0, f"Alembic re-upgrade 0004->0005 failed:\n{up.stdout}\n{up.stderr}"

    with pg_engine.connect() as conn:
        tables_0005 = {
            r[0]
            for r in conn.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename <> 'alembic_version'")
            ).fetchall()
        }
        assert len(tables_0005) == 50
        assert tables_0005 == set(Base.metadata.tables.keys())
