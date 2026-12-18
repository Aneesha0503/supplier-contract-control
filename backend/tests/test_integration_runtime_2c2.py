"""Task 2C.2 — Comprehensive Enterprise Integration Runtime, Mock Adapter & API Test Suite.

Covers all 7 mandatory Task 2C.2 verification suites against PostgreSQL 16 (`supplier_contract_control_test`):
  1. SourceAdapter protocol & deterministic MockFixtureSourceAdapter (all 13 scenarios, no DB writes).
  2. Event envelope intake, schema/size/hash/tenant validation, idempotent replay (202/200) &
     conflicting payload quarantine + Flagged audit (409 SOURCE_EVENT_CONFLICT), plus Milestone 1
     `/api/v1/integrations/mappings` backward compatibility.
  3. Strict multi-tenant & RLS isolation across sources, events, mappings, quarantine & correlation,
     plus static verification that normal integration services never call `set_rls_bypass`.
  4. Deterministic Decimal normalization & canonical persistence (PO, multi-GRN, UOM conversion,
     QMS + post-CAPA re-inspection, NCR, Invoice/Credit/Debit sign conventions, valid EUR on USD
     contract, invalid currency/UOM quarantine, UNMAPPED_SUPPLIER & AMBIGUOUS_IDENTITY, email +
     attachments, document).
  5. Out-of-order GRN-before-PO quarantine & bounded replay, PostgreSQL `FOR UPDATE SKIP LOCKED`
     concurrent claiming across two live sessions, stale-lease crash recovery, bounded retries +
     exponential backoff + dead-lettering, and checkpoint advancement strictly on committed writes.
  6. Dedicated 6-point `correlation_links` protocol (closed allowlist, RLS existence proof,
     anchor coherence + DISPUTED cross-contract exception, AI_PROPOSED RBAC gate, append-only
     audit, tenant-scoped orphan integrity check).
  7. Migration 0003 immutability trigger (`envelope_schema_version` & `trace_id` frozen) and
     isolated test-DB `downgrade 0002_canonical_transactions` -> `upgrade head` round-trip.
"""
from __future__ import annotations

import inspect
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

import app.modules.integrations.correlation as mod_correlation
import app.modules.integrations.identity as mod_identity
import app.modules.integrations.intake as mod_intake
import app.modules.integrations.normalizer as mod_normalizer
import app.modules.integrations.quarantine as mod_quarantine
import app.modules.integrations.registry as mod_registry
import app.modules.integrations.worker as mod_worker
from app.core.database import clear_rls_context, set_rls_org_context
from app.models.canonical import (
    CorrelationLink,
    EmailAttachment,
    GoodsReceipt,
    GoodsReceiptLine,
    IngestionEvent,
    NonConformanceReport,
    PaymentReference,
    PurchaseOrder,
    PurchaseOrderLine,
    QualityInspection,
    QuarantinedRecord,
    SourceSyncCheckpoint,
    SourceSystem,
    SupplierEmailMessage,
    SupplierInvoice,
)
from app.models.entities import AuditLog, Contract, ExternalEntityMapping, Supplier
from app.modules.integrations.adapter import SourceAdapter
from app.modules.integrations.mock_fixture_adapter import (
    MockFixtureSourceAdapter,
    compute_canonical_payload_hash,
)
from app.modules.integrations.worker import (
    MAX_RETRIES,
    claim_next_events,
    compute_backoff_seconds,
    process_claimed_event,
)
from app.seed import ORG_A_ID, ORG_B_ID
from tests.conftest import BACKEND_DIR, TEST_DATABASE_URL, auth_headers, run_alembic_as_admin


# ── Helpers ───────────────────────────────────────────────────────────────────


def _create_simulated_source(
    client: TestClient,
    headers: dict[str, str],
    system_code: str = "SIM-ERP-01",
    domain_type: str = "ERP",
) -> dict:
    res = client.post(
        "/api/v1/integrations/sources",
        headers=headers,
        json={
            "systemCode": system_code,
            "name": f"Simulated {system_code}",
            "domainType": domain_type,
            "vendorType": "MOCK_FIXTURE",
            "integrationMode": "SIMULATED",
            "isSimulated": True,
        },
    )
    assert res.status_code == 201, res.text
    return res.json()["data"]


def _envelope_body(
    source_system_id: str,
    *,
    external_event_id: str,
    source_entity_type: str,
    external_record_id: str,
    event_type: str,
    raw_payload: dict,
    schema_version: str = "1.0",
    trace_id: str | None = "trc_test_001",
    organization_id: str | None = None,
    payload_sha256: str | None = None,
) -> dict:
    body: dict = {
        "envelopeSchemaVersion": schema_version,
        "traceId": trace_id,
        "sourceSystemId": source_system_id,
        "externalEventId": external_event_id,
        "sourceEntityType": source_entity_type,
        "externalRecordId": external_record_id,
        "eventType": event_type,
        "rawPayload": raw_payload,
        "sourceOccurredAt": "2026-12-15T10:00:00Z",
    }
    if organization_id is not None:
        body["organizationId"] = organization_id
    if payload_sha256 is not None:
        body["payloadSha256"] = payload_sha256
    return body


# ═════════════════════════════════════════════════════════════════════════════
# SUITE 1 — ADAPTER CONTRACT & DETERMINISTIC MOCK FIXTURE ADAPTER
# ═════════════════════════════════════════════════════════════════════════════


def test_01_adapter_protocol_and_deterministic_fixtures(db_session: Session):
    src_id = uuid4()
    adapter = MockFixtureSourceAdapter()
    assert isinstance(adapter, SourceAdapter)

    caps = adapter.get_capabilities()
    assert caps.supports_incremental_watermark is True
    assert caps.supports_cursor_pagination is True
    assert "PURCHASE_ORDER" in caps.supported_entities

    health = adapter.get_health(source_system_id=src_id, system_code="SIM-ERP-FIX")
    assert health.status == "CONNECTED"
    assert health.is_simulated is True

    # Deterministic repeated fetch returns identical canonical payload hashes and event IDs
    run_1 = adapter.fetch_events(
        organization_id=ORG_A_ID,
        source_system_id=src_id,
        scenario_or_entity="full_happy_path",
    )
    run_2 = adapter.fetch_events(
        organization_id=ORG_A_ID,
        source_system_id=src_id,
        scenario_or_entity="full_happy_path",
    )
    assert len(run_1.events) >= 10
    assert [(e.external_event_id, e.payload_sha256) for e in run_1.events] == [
        (e.external_event_id, e.payload_sha256) for e in run_2.events
    ]

    # All required fixture scenario families are loadable server-side without browser localStorage
    for scenario in (
        "master_records",
        "full_happy_path",
        "duplicate_event",
        "conflicting_event_hash",
        "missing_parent_grn_before_po",
        "late_parent_po_for_replay",
        "error_quarantine_cases",
    ):
        res = adapter.fetch_events(
            organization_id=ORG_A_ID,
            source_system_id=src_id,
            scenario_or_entity=scenario,
        )
        assert len(res.events) >= 1, f"Scenario '{scenario}' returned no envelopes"

    # Adapter NEVER writes directly to canonical tables
    set_rls_org_context(db_session, ORG_A_ID)
    po_count = len(db_session.execute(select(PurchaseOrder)).scalars().all())
    assert po_count == 0


# ═════════════════════════════════════════════════════════════════════════════
# SUITE 2 — EVENT INTAKE, VALIDATION, IDEMPOTENCY & CONFLICT QUARANTINE
# ═════════════════════════════════════════════════════════════════════════════


def test_02_event_intake_idempotency_conflict_and_validation(client: TestClient, db_session: Session):
    admin_hdrs = auth_headers(client, "s.lindholm@apex-manufacturing.com")  # ORG_ADMIN
    src = _create_simulated_source(client, admin_hdrs, "SIM-INTAKE-01")

    payload = {
        "externalVendorId": "LIFNR-000104829",
        "supplierCode": "SUP-1001",
        "businessUnit": "NA Powertrain",
    }
    env = _envelope_body(
        src["id"],
        external_event_id="EVT-IDEM-001",
        source_entity_type="SUPPLIER_REF",
        external_record_id="LIFNR-000104829",
        event_type="SUPPLIER_SYNCED",
        raw_payload=payload,
        payload_sha256=compute_canonical_payload_hash(payload),
    )

    # 1. First delivery -> 202 Accepted
    r1 = client.post(
        "/api/v1/integrations/events",
        headers={**admin_hdrs, "Idempotency-Key": "idem-evt-001"},
        json=env,
    )
    assert r1.status_code == 202, r1.text
    d1 = r1.json()["data"]
    assert d1["outcome"] == "ACCEPTED"
    ev_id = d1["event"]["id"]
    orig_sha = d1["event"]["payloadSha256"]

    # 2. Exact duplicate (different Idempotency-Key, same externalEventId + same hash) -> 200 OK
    r2 = client.post("/api/v1/integrations/events", headers=admin_hdrs, json=env)
    assert r2.status_code == 200, r2.text
    assert r2.json()["data"]["outcome"] == "DUPLICATE"
    assert r2.json()["data"]["event"]["id"] == ev_id

    # 3. Same Idempotency-Key + different request payload -> 409 IDEMPOTENCY_KEY_CONFLICT
    r_idem_conflict = client.post(
        "/api/v1/integrations/events",
        headers={**admin_hdrs, "Idempotency-Key": "idem-evt-001"},
        json={**env, "externalEventId": "EVT-IDEM-DIFFERENT"},
    )
    assert r_idem_conflict.status_code == 409
    assert r_idem_conflict.json()["code"] == "IDEMPOTENCY_KEY_CONFLICT"

    # 4. Same externalEventId + DIFFERENT payload hash -> 409 SOURCE_EVENT_CONFLICT,
    #    preserving original immutable event, quarantining conflict, writing Flagged audit log!
    tampered_payload = {**payload, "businessUnit": "TAMPERED_UNIT"}
    env_conflict = _envelope_body(
        src["id"],
        external_event_id="EVT-IDEM-001",
        source_entity_type="SUPPLIER_REF",
        external_record_id="LIFNR-000104829",
        event_type="SUPPLIER_SYNCED",
        raw_payload=tampered_payload,
    )
    r3 = client.post("/api/v1/integrations/events", headers=admin_hdrs, json=env_conflict)
    assert r3.status_code == 409, r3.text
    assert r3.json()["code"] == "SOURCE_EVENT_CONFLICT"

    # Confirm original immutable event untouched + quarantine record + Flagged audit exist
    set_rls_org_context(db_session, ORG_A_ID)
    orig_ev = db_session.execute(
        select(IngestionEvent).where(IngestionEvent.id == UUID(ev_id))
    ).scalar_one()
    assert orig_ev.payload_sha256 == orig_sha
    assert orig_ev.raw_payload["businessUnit"] == "NA Powertrain"

    q_rows = db_session.execute(
        select(QuarantinedRecord).where(
            QuarantinedRecord.quarantine_reason_code == "SOURCE_EVENT_CONFLICT"
        )
    ).scalars().all()
    assert len(q_rows) == 1

    audit_row = db_session.execute(
        select(AuditLog).where(
            AuditLog.action == "SOURCE_EVENT_PAYLOAD_CONFLICT",
            AuditLog.outcome == "Flagged",
        )
    ).scalar_one_or_none()
    assert audit_row is not None

    # 5. Envelope validation errors: schema version, unsupported entity type, hash mismatch, tenant mismatch, payload >2MB
    r_bad_ver = client.post(
        "/api/v1/integrations/events",
        headers=admin_hdrs,
        json={**env, "externalEventId": "EVT-BAD-VER", "envelopeSchemaVersion": "9.9"},
    )
    assert r_bad_ver.status_code == 422
    assert r_bad_ver.json()["code"] == "UNSUPPORTED_SCHEMA_VERSION"

    r_bad_ent = client.post(
        "/api/v1/integrations/events",
        headers=admin_hdrs,
        json={**env, "externalEventId": "EVT-BAD-ENT", "sourceEntityType": "BOGUS_OBJECT"},
    )
    assert r_bad_ent.status_code == 422
    assert r_bad_ent.json()["code"] == "INVALID_ENVELOPE"

    r_bad_hash = client.post(
        "/api/v1/integrations/events",
        headers=admin_hdrs,
        json={**env, "externalEventId": "EVT-BAD-HASH", "payloadSha256": "0" * 64},
    )
    assert r_bad_hash.status_code == 422
    assert r_bad_hash.json()["code"] == "INVALID_PAYLOAD_HASH"

    r_tenant_mismatch = client.post(
        "/api/v1/integrations/events",
        headers=admin_hdrs,
        json={**env, "externalEventId": "EVT-BAD-ORG", "organizationId": str(ORG_B_ID)},
    )
    assert r_tenant_mismatch.status_code == 403
    assert r_tenant_mismatch.json()["code"] == "TENANT_MISMATCH"

    r_too_large = client.post(
        "/api/v1/integrations/events",
        headers=admin_hdrs,
        json={
            **env,
            "externalEventId": "EVT-TOO-LARGE",
            "payloadSha256": None,
            "rawPayload": {"blob": "X" * (2 * 1024 * 1024 + 256)},
        },
    )
    assert r_too_large.status_code == 413
    assert r_too_large.json()["code"] == "PAYLOAD_TOO_LARGE"

    # 6. Backward compatibility: existing Milestone 1 GET /api/v1/integrations/mappings still works!
    r_legacy = client.get("/api/v1/integrations/mappings", headers=admin_hdrs)
    assert r_legacy.status_code == 200
    assert len(r_legacy.json()["data"]) >= 2


# ═════════════════════════════════════════════════════════════════════════════
# SUITE 3 — MULTI-TENANT & RLS ISOLATION + ZERO RLS_BYPASS IN RUNTIME
# ═════════════════════════════════════════════════════════════════════════════


def test_03_multi_tenant_rls_isolation_and_no_bypass(client: TestClient, db_session: Session):
    # Static check: none of the normal integration services ever invoke set_rls_bypass
    for mod in (
        mod_intake,
        mod_identity,
        mod_normalizer,
        mod_worker,
        mod_quarantine,
        mod_correlation,
        mod_registry,
    ):
        src_text = inspect.getsource(mod)
        assert "set_rls_bypass" not in src_text, f"{mod.__name__} must never call set_rls_bypass!"

    org_a_hdrs = auth_headers(client, "s.lindholm@apex-manufacturing.com")  # Org A ORG_ADMIN
    org_b_vp_hdrs = auth_headers(client, "e.vance@apex-aerospace.com")  # Org B VP_PROCUREMENT

    # Org A registers source & syncs master_records + full_happy_path
    src_a = _create_simulated_source(client, org_a_hdrs, "SIM-ORGA-ISO")
    r_sync_m = client.post(
        f"/api/v1/integrations/sources/{src_a['id']}/sync-fixtures",
        headers=org_a_hdrs,
        json={"scenario": "master_records", "processImmediately": True},
    )
    assert r_sync_m.status_code == 200
    r_sync_hp = client.post(
        f"/api/v1/integrations/sources/{src_a['id']}/sync-fixtures",
        headers=org_a_hdrs,
        json={"scenario": "full_happy_path", "processImmediately": True},
    )
    assert r_sync_hp.status_code == 200
    assert r_sync_hp.json()["data"]["recordsApplied"] >= 10

    # Org B CANNOT list Org A's sources, events, batches, or quarantine
    assert client.get("/api/v1/integrations/sources", headers=org_b_vp_hdrs).json()["data"] == []
    assert client.get("/api/v1/integrations/events", headers=org_b_vp_hdrs).json()["data"] == []
    assert client.get("/api/v1/integrations/batches", headers=org_b_vp_hdrs).json()["data"] == []

    # Org B CANNOT post an event against Org A's source_system_id -> 404
    r_cross_ev = client.post(
        "/api/v1/integrations/events",
        headers=org_b_vp_hdrs,
        json=_envelope_body(
            src_a["id"],
            external_event_id="CROSS-TENANT-EVT",
            source_entity_type="SUPPLIER_REF",
            external_record_id="LIFNR-000104829",
            event_type="SUPPLIER_SYNCED",
            raw_payload={"externalVendorId": "LIFNR-000104829", "supplierCode": "SUP-1001"},
        ),
    )
    assert r_cross_ev.status_code == 404
    assert r_cross_ev.json()["code"] == "SOURCE_SYSTEM_NOT_FOUND"

    # Seed a SourceSystem in Org B directly and verify Org A's supplier mapping LIFNR-000104829
    # does NOT resolve for Org B -> routes to UNMAPPED_SUPPLIER quarantine!
    set_rls_org_context(db_session, ORG_B_ID)
    src_b = SourceSystem(
        organization_id=ORG_B_ID,
        system_code="SIM-ORGB-ISO",
        name="Org B ERP",
        domain_type="ERP",
        vendor_type="MOCK_FIXTURE",
        integration_mode="SIMULATED",
        is_simulated=True,
    )
    db_session.add(src_b)
    db_session.flush()
    src_b_id = str(src_b.id)
    db_session.commit()
    clear_rls_context(db_session)

    r_b_po = client.post(
        "/api/v1/integrations/events",
        headers=org_b_vp_hdrs,
        json=_envelope_body(
            src_b_id,
            external_event_id="ORGB-PO-CROSS-MAP",
            source_entity_type="PURCHASE_ORDER",
            external_record_id="SAP-PO-CROSS-1",
            event_type="PO_CREATED",
            raw_payload={
                "poNumber": "PO-ORGB-0001",
                "externalVendorId": "LIFNR-000104829",  # Mapped ONLY in Org A!
                "currency": "USD",
                "sourceTotalAmount": "1000.0000",
                "orderDate": "2026-12-15",
                "lines": [],
            },
        ),
    )
    assert r_b_po.status_code == 202
    r_b_work = client.post(
        "/api/v1/integrations/worker/process",
        headers=org_b_vp_hdrs,
        json={"maxEvents": 10},
    )
    assert r_b_work.status_code == 200
    assert r_b_work.json()["data"]["quarantinedCount"] == 1
    assert r_b_work.json()["data"]["outcomes"][0]["errorCode"] == "UNMAPPED_SUPPLIER"


# ═════════════════════════════════════════════════════════════════════════════
# SUITE 4 — DETERMINISTIC NORMALIZATION, CURRENCY/UOM, INVOICE SIGN & QUARANTINE
# ═════════════════════════════════════════════════════════════════════════════


def test_04_normalization_accounting_uom_currency_and_quarantine(
    client: TestClient, db_session: Session
):
    admin_hdrs = auth_headers(client, "s.lindholm@apex-manufacturing.com")
    src = _create_simulated_source(client, admin_hdrs, "SIM-NORM-01")

    # 1. Sync master_records + full_happy_path
    r_m = client.post(
        f"/api/v1/integrations/sources/{src['id']}/sync-fixtures",
        headers=admin_hdrs,
        json={"scenario": "master_records", "processImmediately": True},
    )
    assert r_m.status_code == 200
    assert r_m.json()["data"]["status"] == "SUCCEEDED"

    r_hp = client.post(
        f"/api/v1/integrations/sources/{src['id']}/sync-fixtures",
        headers=admin_hdrs,
        json={"scenario": "full_happy_path", "processImmediately": True},
    )
    assert r_hp.status_code == 200
    hp_data = r_hp.json()["data"]
    assert hp_data["status"] == "SUCCEEDED", hp_data
    assert hp_data["recordsQuarantined"] == 0

    # Verify canonical records & exact Decimal accounting in PostgreSQL
    set_rls_org_context(db_session, ORG_A_ID)
    po = db_session.execute(
        select(PurchaseOrder).where(PurchaseOrder.po_number == "PO-2026-90001")
    ).scalar_one()
    assert po.source_total_amount == Decimal("412000.0000")
    assert po.currency == "USD"
    po_lines = db_session.execute(
        select(PurchaseOrderLine).where(PurchaseOrderLine.purchase_order_id == po.id)
    ).scalars().all()
    assert len(po_lines) == 1
    assert po_lines[0].source_uom == "PCE"
    assert po_lines[0].uom == "EA"  # Normalized UN/ECE Rec 20

    # Multiple GRNs (partial deliveries) against one PO
    grns = db_session.execute(
        select(GoodsReceipt).where(GoodsReceipt.purchase_order_id == po.id)
    ).scalars().all()
    assert len(grns) == 2

    # Post-CAPA QMS re-inspection superseded prior lot
    lot1 = db_session.execute(
        select(QualityInspection).where(QualityInspection.inspection_lot_number == "LOT-2026-90001")
    ).scalar_one()
    lot1_re = db_session.execute(
        select(QualityInspection).where(
            QualityInspection.inspection_lot_number == "LOT-2026-90001-RE"
        )
    ).scalar_one()
    assert lot1.is_latest is False
    assert lot1.disposition == "SUPERSEDED"
    assert lot1_re.is_latest is True
    assert lot1_re.supersedes_inspection_id == lot1.id
    assert lot1_re.accepted_qty == Decimal("590.0000")
    assert lot1_re.rejected_qty == Decimal("10.0000")

    # NCR persisted
    ncr = db_session.execute(
        select(NonConformanceReport).where(NonConformanceReport.ncr_number == "NCR-2026-90001")
    ).scalar_one()
    assert ncr.rejected_qty == Decimal("40.0000")

    # Unified SupplierInvoice: INVOICE (+), CREDIT_NOTE (- signed, + verbatim source), DEBIT_NOTE (+)
    inv = db_session.execute(
        select(SupplierInvoice).where(SupplierInvoice.invoice_number == "INV-2026-90001")
    ).scalar_one()
    assert inv.document_type == "INVOICE"
    assert inv.signed_total_amount == Decimal("272160.0000")
    assert inv.source_total_amount == Decimal("272160.0000")

    cn = db_session.execute(
        select(SupplierInvoice).where(SupplierInvoice.invoice_number == "CN-2026-90001")
    ).scalar_one()
    assert cn.document_type == "CREDIT_NOTE"
    assert cn.related_invoice_id == inv.id
    assert cn.source_total_amount == Decimal("16200.0000")  # Verbatim positive source figure preserved!
    assert cn.signed_total_amount == Decimal("-16200.0000")  # Normalized negative credit convention!

    dn = db_session.execute(
        select(SupplierInvoice).where(SupplierInvoice.invoice_number == "DN-2026-90001")
    ).scalar_one()
    assert dn.document_type == "DEBIT_NOTE"
    assert dn.related_invoice_id == inv.id
    assert dn.signed_total_amount == Decimal("1500.0000")

    # PaymentReference, Email + Attachments persisted
    pay = db_session.execute(
        select(PaymentReference).where(PaymentReference.payment_ref == "PAY-2026-90001")
    ).scalar_one()
    assert pay.invoice_id == inv.id
    assert pay.paid_amount == Decimal("200000.0000")

    email_msg = db_session.execute(
        select(SupplierEmailMessage).where(SupplierEmailMessage.email_code == "EMAIL-2026-90001")
    ).scalar_one()
    atts = db_session.execute(
        select(EmailAttachment).where(EmailAttachment.email_message_id == email_msg.id)
    ).scalars().all()
    assert len(atts) == 1
    assert atts[0].file_name == "INV-2026-90001.pdf"

    # 2. Seed ambiguous legacy vendor mapping BEFORE running error_quarantine_cases so
    #    FIX-EVT-AMBIGUOUS-ID triggers AMBIGUOUS_IDENTITY alongside UNMAPPED_SUPPLIER,
    #    INVALID_CURRENCY ('ZZZ'), INVALID_UOM ('PALLET_MYSTERY'), and valid EUR invoice!
    sup1, sup2 = db_session.execute(
        select(Supplier).where(Supplier.organization_id == ORG_A_ID).order_by(Supplier.code)
    ).scalars().all()[:2]
    sup1_id = str(sup1.id)
    db_session.add_all(
        [
            ExternalEntityMapping(
                organization_id=ORG_A_ID,
                supplier_id=sup1.id,
                source_system="LEGACY-ERP-A",
                external_vendor_id="AMBIG-VENDOR-SHARED",
                business_unit="BU-1",
                verified=True,
            ),
            ExternalEntityMapping(
                organization_id=ORG_A_ID,
                supplier_id=sup2.id,
                source_system="LEGACY-ERP-B",
                external_vendor_id="AMBIG-VENDOR-SHARED",
                business_unit="BU-2",
                verified=True,
            ),
        ]
    )
    db_session.commit()
    clear_rls_context(db_session)

    r_err = client.post(
        f"/api/v1/integrations/sources/{src['id']}/sync-fixtures",
        headers=admin_hdrs,
        json={"scenario": "error_quarantine_cases", "processImmediately": True},
    )
    assert r_err.status_code == 200
    err_data = r_err.json()["data"]
    assert err_data["status"] == "PARTIAL_SUCCESS"
    assert err_data["recordsApplied"] == 1  # Valid EUR invoice persisted!
    assert err_data["recordsQuarantined"] == 4  # unmapped, ambiguous, invalid currency, invalid UOM

    set_rls_org_context(db_session, ORG_A_ID)
    eur_inv = db_session.execute(
        select(SupplierInvoice).where(SupplierInvoice.invoice_number == "INV-EUR-FX-1")
    ).scalar_one()
    assert eur_inv.currency == "EUR"
    assert eur_inv.source_currency == "EUR"
    assert eur_inv.signed_total_amount == Decimal("14280.0000")

    q_codes = {
        q.quarantine_reason_code
        for q in db_session.execute(select(QuarantinedRecord)).scalars().all()
    }
    assert {"UNMAPPED_SUPPLIER", "AMBIGUOUS_IDENTITY", "INVALID_CURRENCY", "INVALID_UOM"}.issubset(
        q_codes
    )
    clear_rls_context(db_session)

    # 4. Test exact metric UOM conversion (GRN in KG against PO line in MT -> 500 KG = 0.5000 MT)
    r_po_mt = client.post(
        "/api/v1/integrations/events",
        headers=admin_hdrs,
        json=_envelope_body(
            src["id"],
            external_event_id="EVT-PO-MT-1",
            source_entity_type="PURCHASE_ORDER",
            external_record_id="SAP-PO-MT-1",
            event_type="PO_CREATED",
            raw_payload={
                "poNumber": "PO-2026-MT-01",
                "externalVendorId": "LIFNR-000104829",
                "currency": "USD",
                "sourceTotalAmount": "10000.0000",
                "orderDate": "2026-12-15",
                "lines": [
                    {
                        "lineNumber": 10,
                        "materialSku": "STEEL-COIL-MT",
                        "materialDescription": "Steel Coil",
                        "sourceUom": "TNE",
                        "orderedQty": "10.0000",
                        "poUnitPrice": "1000.0000",
                        "sourceLineTotal": "10000.0000",
                    }
                ],
            },
        ),
    )
    assert r_po_mt.status_code == 202
    r_grn_kg = client.post(
        "/api/v1/integrations/events",
        headers=admin_hdrs,
        json=_envelope_body(
            src["id"],
            external_event_id="EVT-GRN-KG-1",
            source_entity_type="GOODS_RECEIPT",
            external_record_id="SAP-GRN-KG-1",
            event_type="GRN_POSTED",
            raw_payload={
                "grnNumber": "GRN-2026-KG-01",
                "poNumber": "PO-2026-MT-01",
                "externalVendorId": "LIFNR-000104829",
                "receiptDate": "2026-12-16",
                "lines": [
                    {
                        "lineNumber": 1,
                        "poLineNumber": 10,
                        "materialSku": "STEEL-COIL-MT",
                        "sourceUom": "KGM",
                        "receivedQty": "500.0000",
                    }
                ],
            },
        ),
    )
    assert r_grn_kg.status_code == 202
    client.post("/api/v1/integrations/worker/process", headers=admin_hdrs, json={"maxEvents": 10})

    set_rls_org_context(db_session, ORG_A_ID)
    grn_mt = db_session.execute(
        select(GoodsReceipt).where(GoodsReceipt.grn_number == "GRN-2026-KG-01")
    ).scalar_one()
    grn_mt_line = db_session.execute(
        select(GoodsReceiptLine).where(GoodsReceiptLine.goods_receipt_id == grn_mt.id)
    ).scalar_one()
    assert grn_mt_line.source_uom == "KGM"
    assert grn_mt_line.uom == "MT"
    assert grn_mt_line.uom_conversion_factor == Decimal("0.001000")
    assert grn_mt_line.received_qty == Decimal("0.5000")

    # 5. Resolve UNMAPPED_SUPPLIER quarantine & replay -> persists PO cleanly!
    unmapped_q = db_session.execute(
        select(QuarantinedRecord).where(
            QuarantinedRecord.quarantine_reason_code == "UNMAPPED_SUPPLIER"
        )
    ).scalar_one()
    unmapped_q_id = str(unmapped_q.id)
    clear_rls_context(db_session)

    r_res = client.post(
        f"/api/v1/integrations/quarantine/{unmapped_q_id}/resolve",
        headers=admin_hdrs,
        json={
            "action": "MAP_PENDING_REPLAY",
            "resolvedSupplierId": sup1_id,
            "resolutionNote": "Verified vendor mapping with procurement lead.",
        },
    )
    assert r_res.status_code == 200, r_res.text
    assert r_res.json()["data"]["resolutionStatus"] == "MAPPED_PENDING_REPLAY"

    r_rep = client.post(
        "/api/v1/integrations/quarantine/replay",
        headers=admin_hdrs,
        json={"recordIds": [unmapped_q_id]},
    )
    assert r_rep.status_code == 200, r_rep.text
    assert r_rep.json()["data"]["replayedCount"] == 1


# ═════════════════════════════════════════════════════════════════════════════
# SUITE 5 — OUT-OF-ORDER REPLAY, CONCURRENCY (SKIP LOCKED), CRASH RECOVERY,
#           BOUNDED RETRIES & CHECKPOINT ADVANCEMENT INTEGRITY
# ═════════════════════════════════════════════════════════════════════════════


def test_05_ordering_replay_concurrency_crash_retry_and_checkpoints(
    client: TestClient, db_session: Session, pg_engine
):
    admin_hdrs = auth_headers(client, "s.lindholm@apex-manufacturing.com")
    src = _create_simulated_source(client, admin_hdrs, "SIM-WORK-01")
    client.post(
        f"/api/v1/integrations/sources/{src['id']}/sync-fixtures",
        headers=admin_hdrs,
        json={"scenario": "master_records", "processImmediately": True},
    )

    # 1. Out-of-order GRN arrives before parent PO -> MISSING_PARENT quarantine, NO checkpoint advance!
    r_ooo = client.post(
        f"/api/v1/integrations/sources/{src['id']}/sync-fixtures",
        headers=admin_hdrs,
        json={"scenario": "missing_parent_grn_before_po", "processImmediately": True},
    )
    assert r_ooo.status_code == 200
    assert r_ooo.json()["data"]["recordsQuarantined"] == 1

    # Checkpoint for GOODS_RECEIPT must NOT exist / advance while quarantined!
    cps_before = client.get(
        f"/api/v1/integrations/sources/{src['id']}/checkpoints", headers=admin_hdrs
    ).json()["data"]
    assert not any(c["sourceEntityType"] == "GOODS_RECEIPT" for c in cps_before)

    # Parent PO arrives later
    r_late_po = client.post(
        f"/api/v1/integrations/sources/{src['id']}/sync-fixtures",
        headers=admin_hdrs,
        json={"scenario": "late_parent_po_for_replay", "processImmediately": True},
    )
    assert r_late_po.status_code == 200
    assert r_late_po.json()["data"]["recordsApplied"] == 1

    # Replay quarantined GRN -> persists ONCE without duplicating & advances GOODS_RECEIPT checkpoint!
    r_rep = client.post(
        "/api/v1/integrations/quarantine/replay",
        headers=admin_hdrs,
        json={"maxRecords": 10},
    )
    assert r_rep.status_code == 200
    assert r_rep.json()["data"]["replayedCount"] == 1

    # Re-running replay does not duplicate GRN
    r_rep_2 = client.post(
        "/api/v1/integrations/quarantine/replay",
        headers=admin_hdrs,
        json={"maxRecords": 10},
    )
    assert r_rep_2.json()["data"]["replayedCount"] == 0

    set_rls_org_context(db_session, ORG_A_ID)
    grns_ooo = db_session.execute(
        select(GoodsReceipt).where(GoodsReceipt.grn_number == "GRN-EARLY-77")
    ).scalars().all()
    assert len(grns_ooo) == 1

    cps_after = client.get(
        f"/api/v1/integrations/sources/{src['id']}/checkpoints", headers=admin_hdrs
    ).json()["data"]
    assert any(c["sourceEntityType"] == "GOODS_RECEIPT" for c in cps_after)

    # 2. Simulated worker crash (expired PROCESSING lease) is recovered automatically
    clear_rls_context(db_session)
    r_crash_ev = client.post(
        "/api/v1/integrations/events",
        headers=admin_hdrs,
        json=_envelope_body(
            src["id"],
            external_event_id="EVT-CRASH-RECOVERY-1",
            source_entity_type="SUPPLIER_REF",
            external_record_id="LIFNR-000104829",
            event_type="SUPPLIER_SYNCED",
            raw_payload={"externalVendorId": "LIFNR-000104829", "supplierCode": "SUP-1001"},
        ),
    )
    crash_ev_id = UUID(r_crash_ev.json()["data"]["event"]["id"])
    set_rls_org_context(db_session, ORG_A_ID)
    crash_ev = db_session.execute(
        select(IngestionEvent).where(IngestionEvent.id == crash_ev_id)
    ).scalar_one()
    crash_ev.processing_status = "PROCESSING"
    crash_ev.next_retry_at = datetime.now(timezone.utc) - timedelta(seconds=30)  # Lease expired!
    db_session.commit()
    clear_rls_context(db_session)

    r_rec = client.post(
        "/api/v1/integrations/worker/process", headers=admin_hdrs, json={"maxEvents": 10}
    )
    assert r_rec.status_code == 200
    assert r_rec.json()["data"]["processedCount"] == 1
    assert r_rec.json()["data"]["outcomes"][0]["eventId"] == str(crash_ev_id)

    # 3. Bounded retries + exponential backoff + dead-lettering + checkpoint never advances on failure
    r_retry_ev = client.post(
        "/api/v1/integrations/events",
        headers=admin_hdrs,
        json=_envelope_body(
            src["id"],
            external_event_id="EVT-TRANSIENT-DEADLETTER",
            source_entity_type="SUPPLIER_REF",
            external_record_id="LIFNR-000104829",
            event_type="SUPPLIER_SYNCED",
            raw_payload={"externalVendorId": "LIFNR-000104829", "supplierCode": "SUP-1001"},
        ),
    )
    retry_ev_id = UUID(r_retry_ev.json()["data"]["event"]["id"])

    set_rls_org_context(db_session, ORG_A_ID)
    cp_before_fail = db_session.execute(
        select(SourceSyncCheckpoint).where(
            SourceSyncCheckpoint.source_system_id == UUID(src["id"]),
            SourceSyncCheckpoint.source_entity_type == "SUPPLIER_REF",
        )
    ).scalar_one()
    wm_before_fail = cp_before_fail.last_watermark_ts

    assert compute_backoff_seconds(1) == 5
    assert compute_backoff_seconds(2) == 10
    assert compute_backoff_seconds(3) == 20

    for attempt in range(1, MAX_RETRIES):
        out = process_claimed_event(
            db_session,
            organization_id=ORG_A_ID,
            event_id=retry_ev_id,
            inject_transient_error=f"Simulated transient failure #{attempt}",
        )
        assert out.status == "FAILED"
        ev_check = db_session.execute(
            select(IngestionEvent).where(IngestionEvent.id == retry_ev_id)
        ).scalar_one()
        assert ev_check.retry_count == attempt
        assert ev_check.next_retry_at is not None

    # Final attempt exhausts MAX_RETRIES -> DEAD_LETTERED into quarantined_records
    final_out = process_claimed_event(
        db_session,
        organization_id=ORG_A_ID,
        event_id=retry_ev_id,
        inject_transient_error="Simulated final transient failure",
    )
    assert final_out.status == "DEAD_LETTERED"
    assert final_out.error_code == "MAX_RETRIES_EXCEEDED"
    assert final_out.quarantined_record_id is not None

    db_session.expire_all()
    set_rls_org_context(db_session, ORG_A_ID)
    cp_after_fail = db_session.execute(
        select(SourceSyncCheckpoint).where(
            SourceSyncCheckpoint.source_system_id == UUID(src["id"]),
            SourceSyncCheckpoint.source_entity_type == "SUPPLIER_REF",
        )
    ).scalar_one()
    assert cp_after_fail.last_watermark_ts == wm_before_fail  # Watermark NEVER advanced!
    assert cp_after_fail.consecutive_failures >= MAX_RETRIES
    src_obj = db_session.execute(
        select(SourceSystem).where(SourceSystem.id == UUID(src["id"]))
    ).scalar_one()
    assert src_obj.last_error_code == "MAX_RETRIES_EXCEEDED"
    clear_rls_context(db_session)

    # 4. True PostgreSQL `FOR UPDATE SKIP LOCKED` concurrency across two independent DB sessions
    ev_ids_conc: list[UUID] = []
    for idx in range(2):
        r_c = client.post(
            "/api/v1/integrations/events",
            headers=admin_hdrs,
            json=_envelope_body(
                src["id"],
                external_event_id=f"EVT-CONC-{idx}",
                source_entity_type="SUPPLIER_REF",
                external_record_id="LIFNR-000104829",
                event_type="SUPPLIER_SYNCED",
                raw_payload={"externalVendorId": "LIFNR-000104829", "supplierCode": "SUP-1001"},
            ),
        )
        assert r_c.status_code == 202
        ev_ids_conc.append(UUID(r_c.json()["data"]["event"]["id"]))

    SessionFactory = sessionmaker(autocommit=False, autoflush=False, bind=pg_engine)
    s1 = SessionFactory()
    s2 = SessionFactory()
    try:
        claimed_1 = claim_next_events(s1, organization_id=ORG_A_ID, max_events=1, commit=False)
        claimed_2 = claim_next_events(s2, organization_id=ORG_A_ID, max_events=1, commit=False)
        assert len(claimed_1) == 1
        assert len(claimed_2) == 1
        assert claimed_1[0].id != claimed_2[0].id
        assert {claimed_1[0].id, claimed_2[0].id} == set(ev_ids_conc)
        s1.commit()
        s2.commit()
    finally:
        s1.close()
        s2.close()


# ═════════════════════════════════════════════════════════════════════════════
# SUITE 6 — 6-POINT CORRELATION LINK PROTOCOL & ORPHAN INTEGRITY CHECK
# ═════════════════════════════════════════════════════════════════════════════


def test_06_correlation_link_six_point_protocol_and_orphan_check(
    client: TestClient, db_session: Session
):
    admin_hdrs = auth_headers(client, "s.lindholm@apex-manufacturing.com")  # ORG_ADMIN (no verify_evidence)
    auditor_hdrs = auth_headers(client, "m.klein@apex-manufacturing.com")  # COMPLIANCE_AUDITOR (has verify_evidence)

    src = _create_simulated_source(client, admin_hdrs, "SIM-CORR-01")
    client.post(
        f"/api/v1/integrations/sources/{src['id']}/sync-fixtures",
        headers=admin_hdrs,
        json={"scenario": "master_records", "processImmediately": True},
    )
    client.post(
        f"/api/v1/integrations/sources/{src['id']}/sync-fixtures",
        headers=admin_hdrs,
        json={"scenario": "full_happy_path", "processImmediately": True},
    )

    set_rls_org_context(db_session, ORG_A_ID)
    po_id = str(
        db_session.execute(
            select(PurchaseOrder.id).where(PurchaseOrder.po_number == "PO-2026-90001")
        ).scalar_one()
    )
    grn_id = str(
        db_session.execute(
            select(GoodsReceipt.id).where(GoodsReceipt.grn_number == "GRN-2026-90001")
        ).scalar_one()
    )
    email_id = str(
        db_session.execute(
            select(SupplierEmailMessage.id).where(
                SupplierEmailMessage.email_code == "EMAIL-2026-90001"
            )
        ).scalar_one()
    )
    ctr_steel_id = str(
        db_session.execute(
            select(Contract.id).where(Contract.contract_number == "MSA-2026-0041")
        ).scalar_one()
    )
    ctr_other_id = str(
        db_session.execute(
            select(Contract.id).where(Contract.contract_number == "SLA-2026-0118")
        ).scalar_one()
    )

    # Fetch an Org B contract ID for cross-tenant test
    set_rls_org_context(db_session, ORG_B_ID)
    org_b_contract_id = str(
        db_session.execute(
            select(Contract.id).where(Contract.organization_id == ORG_B_ID)
        ).scalars().first()
    )
    assert org_b_contract_id
    clear_rls_context(db_session)

    # Rule 1: Unknown entity type -> 422 INVALID_CORRELATION_ENTITY_TYPE
    r1 = client.post(
        "/api/v1/integrations/correlation-links",
        headers=auditor_hdrs,
        json={
            "fromEntityType": "BOGUS_TYPE",
            "fromEntityId": po_id,
            "toEntityType": "GOODS_RECEIPT",
            "toEntityId": grn_id,
            "relationshipType": "FULFILLS",
            "matchMethod": "EXACT_REF_ID",
        },
    )
    assert r1.status_code == 422
    assert r1.json()["code"] == "INVALID_CORRELATION_ENTITY_TYPE"

    # Rule 2a: Missing endpoint -> 404 CORRELATION_TARGET_NOT_FOUND
    r2a = client.post(
        "/api/v1/integrations/correlation-links",
        headers=auditor_hdrs,
        json={
            "fromEntityType": "PURCHASE_ORDER",
            "fromEntityId": po_id,
            "toEntityType": "GOODS_RECEIPT",
            "toEntityId": str(uuid4()),
            "relationshipType": "FULFILLS",
            "matchMethod": "EXACT_REF_ID",
        },
    )
    assert r2a.status_code == 404
    assert r2a.json()["code"] == "CORRELATION_TARGET_NOT_FOUND"

    # Rule 2b: Cross-tenant endpoint -> 404 CORRELATION_TARGET_NOT_FOUND
    r2b = client.post(
        "/api/v1/integrations/correlation-links",
        headers=auditor_hdrs,
        json={
            "fromEntityType": "CONTRACT",
            "fromEntityId": org_b_contract_id,
            "toEntityType": "PURCHASE_ORDER",
            "toEntityId": po_id,
            "relationshipType": "GOVERNS",
            "matchMethod": "EXACT_REF_ID",
        },
    )
    assert r2b.status_code == 404
    assert r2b.json()["code"] == "CORRELATION_TARGET_NOT_FOUND"

    # Rule 3a: Incoherent anchor_po_id (linked to ctr_steel) vs anchor_contract_id (ctr_other) -> 422
    r3a = client.post(
        "/api/v1/integrations/correlation-links",
        headers=auditor_hdrs,
        json={
            "anchorPoId": po_id,
            "anchorContractId": ctr_other_id,
            "fromEntityType": "PURCHASE_ORDER",
            "fromEntityId": po_id,
            "toEntityType": "GOODS_RECEIPT",
            "toEntityId": grn_id,
            "relationshipType": "FULFILLS",
            "matchMethod": "EXACT_REF_ID",
            "verificationStatus": "UNVERIFIED",
        },
    )
    assert r3a.status_code == 422
    assert r3a.json()["code"] == "CORRELATION_ANCHOR_INCOHERENT"

    # Rule 3b: SAME cross-contract anchor with verificationStatus='DISPUTED' -> 201 Created!
    r3b = client.post(
        "/api/v1/integrations/correlation-links",
        headers=auditor_hdrs,
        json={
            "anchorPoId": po_id,
            "anchorContractId": ctr_other_id,
            "fromEntityType": "CONTRACT",
            "fromEntityId": ctr_other_id,
            "toEntityType": "PURCHASE_ORDER",
            "toEntityId": po_id,
            "relationshipType": "CONTRADICTS",
            "matchMethod": "HUMAN_VERIFIED",
            "verificationStatus": "DISPUTED",
            "evidenceNote": "Supplier referenced SLA contract instead of MSA-2026-0041.",
        },
    )
    assert r3b.status_code == 201, r3b.text
    assert r3b.json()["data"]["verificationStatus"] == "DISPUTED"

    # Rule 4a: AI_PROPOSED CANNOT self-verify -> 422 AI_PROPOSED_CANNOT_SELF_VERIFY
    r4a = client.post(
        "/api/v1/integrations/correlation-links",
        headers=auditor_hdrs,
        json={
            "anchorPoId": po_id,
            "anchorContractId": ctr_steel_id,
            "fromEntityType": "EMAIL_MESSAGE",
            "fromEntityId": email_id,
            "toEntityType": "PURCHASE_ORDER",
            "toEntityId": po_id,
            "relationshipType": "REFERENCES",
            "matchMethod": "AI_PROPOSED",
            "confidenceScore": "0.9400",
            "verificationStatus": "VERIFIED",
        },
    )
    assert r4a.status_code == 422
    assert r4a.json()["code"] == "AI_PROPOSED_CANNOT_SELF_VERIFY"

    # Rule 4b: AI_PROPOSED created as UNVERIFIED succeeds
    r4b = client.post(
        "/api/v1/integrations/correlation-links",
        headers=admin_hdrs,
        json={
            "anchorPoId": po_id,
            "anchorContractId": ctr_steel_id,
            "fromEntityType": "EMAIL_MESSAGE",
            "fromEntityId": email_id,
            "toEntityType": "PURCHASE_ORDER",
            "toEntityId": po_id,
            "relationshipType": "REFERENCES",
            "matchMethod": "AI_PROPOSED",
            "confidenceScore": "0.9400",
            "verificationStatus": "UNVERIFIED",
        },
    )
    assert r4b.status_code == 201, r4b.text
    ai_link_id = r4b.json()["data"]["id"]
    assert r4b.json()["data"]["verificationStatus"] == "UNVERIFIED"
    assert r4b.json()["data"]["verifiedById"] is None

    # Rule 4c: Unauthorized verifier (ORG_ADMIN lacks case:verify_evidence) -> 403 FORBIDDEN_RBAC
    r4c = client.post(
        f"/api/v1/integrations/correlation-links/{ai_link_id}/verify",
        headers=admin_hdrs,
        json={"evidenceNote": "Unauthorized attempt"},
    )
    assert r4c.status_code == 403
    assert r4c.json()["code"] == "FORBIDDEN_RBAC"

    # Rule 4d: Authorized verifier (COMPLIANCE_AUDITOR has case:verify_evidence) -> 200 VERIFIED
    r4d = client.post(
        f"/api/v1/integrations/correlation-links/{ai_link_id}/verify",
        headers=auditor_hdrs,
        json={"evidenceNote": "Confirmed email cites PO-2026-90001."},
    )
    assert r4d.status_code == 200, r4d.text
    assert r4d.json()["data"]["verificationStatus"] == "VERIFIED"
    assert r4d.json()["data"]["verifiedById"] is not None

    # Rule 5: Dispute + verify append-only audit logs recorded
    r5 = client.post(
        f"/api/v1/integrations/correlation-links/{ai_link_id}/dispute",
        headers=auditor_hdrs,
        json={"evidenceNote": "Supplier contested price quote attachment."},
    )
    assert r5.status_code == 200
    assert r5.json()["data"]["verificationStatus"] == "DISPUTED"

    set_rls_org_context(db_session, ORG_A_ID)
    actions = {
        a.action
        for a in db_session.execute(
            select(AuditLog).where(AuditLog.entity_type == "CorrelationLink")
        ).scalars().all()
    }
    assert {
        "CORRELATION_LINK_CREATED",
        "CORRELATION_LINK_VERIFIED",
        "CORRELATION_LINK_DISPUTED",
    }.issubset(actions)
    clear_rls_context(db_session)

    # Rule 6: Tenant-scoped orphan integrity check (healthy first, then detects orphan after endpoint deletion)
    r6_ok = client.get(
        "/api/v1/integrations/correlation-links/integrity-check", headers=auditor_hdrs
    )
    assert r6_ok.status_code == 200
    assert r6_ok.json()["data"]["healthy"] is True
    assert r6_ok.json()["data"]["orphanCount"] == 0

    # Delete the SupplierEmailMessage (not FK-bound to correlation_links) to simulate an orphaned endpoint
    set_rls_org_context(db_session, ORG_A_ID)
    email_to_delete = db_session.execute(
        select(SupplierEmailMessage).where(SupplierEmailMessage.id == UUID(email_id))
    ).scalar_one()
    db_session.delete(email_to_delete)
    db_session.commit()
    clear_rls_context(db_session)

    r6_orphan = client.get(
        "/api/v1/integrations/correlation-links/integrity-check", headers=auditor_hdrs
    )
    assert r6_orphan.status_code == 200
    orphan_data = r6_orphan.json()["data"]
    assert orphan_data["healthy"] is False
    assert orphan_data["orphanCount"] == 1
    assert orphan_data["orphans"][0]["correlationLinkId"] == ai_link_id
    assert orphan_data["orphans"][0]["missingFromEndpoint"] is True


# ═════════════════════════════════════════════════════════════════════════════
# SUITE 7 — MIGRATION 0003 IMMUTABILITY TRIGGER & UPGRADE/DOWNGRADE ROUND-TRIP
# ═════════════════════════════════════════════════════════════════════════════


def test_07_migration_0003_trigger_and_roundtrip(client: TestClient, db_session: Session, pg_engine):
    admin_hdrs = auth_headers(client, "s.lindholm@apex-manufacturing.com")
    src = _create_simulated_source(client, admin_hdrs, "SIM-MIG-03")
    r_ev = client.post(
        "/api/v1/integrations/events",
        headers=admin_hdrs,
        json=_envelope_body(
            src["id"],
            external_event_id="EVT-IMMUT-003",
            source_entity_type="SUPPLIER_REF",
            external_record_id="LIFNR-000104829",
            event_type="SUPPLIER_SYNCED",
            raw_payload={"externalVendorId": "LIFNR-000104829", "supplierCode": "SUP-1001"},
            trace_id="trc_frozen_003",
        ),
    )
    assert r_ev.status_code == 202
    ev_id = UUID(r_ev.json()["data"]["event"]["id"])

    # Verify Migration 0003 trigger freezes trace_id & envelope_schema_version
    set_rls_org_context(db_session, ORG_A_ID)
    with pytest.raises(DBAPIError, match="immutable"):
        db_session.execute(
            text("UPDATE ingestion_events SET trace_id = 'tampered' WHERE id = :id"),
            {"id": ev_id},
        )
        db_session.flush()
    db_session.rollback()

    set_rls_org_context(db_session, ORG_A_ID)
    with pytest.raises(DBAPIError, match="immutable"):
        db_session.execute(
            text("UPDATE ingestion_events SET envelope_schema_version = '2.0' WHERE id = :id"),
            {"id": ev_id},
        )
        db_session.flush()
    db_session.rollback()

    # Verify Alembic downgrade 0003 -> 0002 -> upgrade head round-trip on isolated test DB
    down = run_alembic_as_admin("downgrade", "0002_canonical_transactions")
    assert down.returncode == 0, f"Downgrade to 0002 failed:\n{down.stdout}\n{down.stderr}"

    # Verify only 0003 columns were dropped and 0002 tables remain intact
    with pg_engine.connect() as conn:
        cols_after_down = {
            row[0]
            for row in conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = 'public' AND table_name = 'ingestion_events'"
                )
            ).all()
        }
        assert "envelope_schema_version" not in cols_after_down
        assert "trace_id" not in cols_after_down
        assert "payload_sha256" in cols_after_down  # 0002 column intact!

    up = run_alembic_as_admin("upgrade", "head")
    assert up.returncode == 0, f"Re-upgrade to head failed:\n{up.stdout}\n{up.stderr}"

    with pg_engine.connect() as conn:
        cols_after_up = {
            row[0]
            for row in conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = 'public' AND table_name = 'ingestion_events'"
                )
            ).all()
        }
        assert "envelope_schema_version" in cols_after_up
        assert "trace_id" in cols_after_up
