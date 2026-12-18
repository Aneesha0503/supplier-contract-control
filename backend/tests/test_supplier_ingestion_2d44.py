"""Task 2D.4.4 — Supplier Ingestion, Identity Lifecycle & Mapping APIs Test Suite.

Covers all Section 6 & 7 requirements:
1. SUPPLIER entity registration, authoritative ERP create/update, fixture scenarios,
   idempotency, duplicate event, and deactivation without hard delete.
2. Strict identity safeguards: D-1 candidate discovery (name, tax ID, DUNS, code),
   zero auto-merge, conflicting mapping protection, and concurrent pg_advisory_xact_lock creation.
3. Source ownership (D-5/D-6): non-authoritative source blocked from creating or overwriting
   ERP fields; PATCH /api/v1/suppliers/{id} allows governance updates & returns 409
   SOURCE_OWNED_FIELD_LOCKED on ERP-owned field changes (no forceOverride).
4. Stale update (D-3) & equal-timestamp conflict review on SUPPLIER entity events.
5. Mapping lifecycle (POST creates unverified -> PATCH VERIFY/DEACTIVATE/SET_PRIMARY with SoD),
   PATCH /master-mappings/{id} preserving exclusive arc, and GET /mappings/unified facade.
6. Extended quarantine & replay: CREATE_NEW_AND_REPLAY (distinct supplier creation without
   merging), VERIFY_MAPPING_AND_REPLAY (with SoD), ExternalMasterMapping contract resolution
   fix, idempotent replay, cross-tenant RLS isolation, and audit logs.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import clear_rls_context, rls_org_session, set_rls_org_context
from app.models.canonical import ExternalMasterMapping, IngestionEvent, QuarantinedRecord, SourceSystem
from app.models.entities import AuditLog, Contract, ExternalEntityMapping, Plant, Supplier
from app.modules.integrations.intake import ingest_event_envelope
from app.modules.integrations.schemas import SUPPORTED_ENTITY_TYPES, IngestionEventEnvelopeIn
from app.modules.integrations.worker import process_claimed_event
from app.seed import DEV_SEED_PASSWORD, ORG_A_ID, ORG_B_ID

ORG_A_ADMIN_EMAIL = "s.lindholm@apex-manufacturing.com"
ORG_A_VP_EMAIL = "c.alvarez@apex-manufacturing.com"
ORG_A_LEAD_EMAIL = "d.chen@apex-manufacturing.com"
ORG_A_AUDITOR_EMAIL = "m.klein@apex-manufacturing.com"
PLATFORM_ADMIN_EMAIL = "r.verma@apex-manufacturing.com"
ORG_B_VP_EMAIL = "e.vance@apex-aerospace.com"


def _login(client: TestClient, email: str) -> dict[str, str]:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": DEV_SEED_PASSWORD})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['data']['accessToken']}"}


def _create_source(
    client: TestClient,
    headers: dict[str, str],
    *,
    system_code: str,
    name: str,
    domain_type: str = "ERP",
    integration_mode: str = "SIMULATED",
) -> dict:
    r = client.post(
        "/api/v1/integrations/sources",
        headers=headers,
        json={
            "systemCode": system_code,
            "name": name,
            "domainType": domain_type,
            "vendorType": domain_type,
            "integrationMode": integration_mode,
            "isSimulated": True,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()["data"]


def _post_event(
    client: TestClient,
    headers: dict[str, str],
    *,
    source_id: str,
    external_event_id: str,
    external_record_id: str,
    raw_payload: dict,
    source_entity_type: str = "SUPPLIER",
    event_type: str = "SUPPLIER_CREATED",
    external_version: str | None = "v1",
    source_occurred_at: str | None = "2026-12-10T08:00:00Z",
):
    return client.post(
        "/api/v1/integrations/events",
        headers=headers,
        json={
            "envelopeSchemaVersion": "1.0",
            "sourceSystemId": source_id,
            "externalEventId": external_event_id,
            "sourceEntityType": source_entity_type,
            "externalRecordId": external_record_id,
            "externalVersion": external_version,
            "eventType": event_type,
            "rawPayload": raw_payload,
            "sourceOccurredAt": source_occurred_at,
        },
    )


# ── 1. ERP SUPPLIER LIFECYCLE, FIXTURES, STALE & DEACTIVATION ────────────────


def test_01_supplier_ingestion_fixtures_idempotency_stale_and_deactivation(
    client: TestClient, db_session: Session
):
    assert "SUPPLIER" in SUPPORTED_ENTITY_TYPES
    org_admin = _login(client, ORG_A_ADMIN_EMAIL)
    src = _create_source(
        client,
        org_admin,
        system_code="SAP-ERP-SUP-01",
        name="SAP S/4HANA Supplier Master",
        domain_type="ERP",
    )

    # Run fixture scenario: new -> update -> stale update -> deactivation
    r_sync = client.post(
        f"/api/v1/integrations/sources/{src['id']}/sync-fixtures",
        headers=org_admin,
        json={"scenario": "supplier_onboarding_and_updates", "processImmediately": True},
    )
    assert r_sync.status_code == 200, r_sync.text
    sdata = r_sync.json()["data"]
    assert sdata["recordsReceived"] == 4
    assert sdata["recordsApplied"] == 4  # All 4 processed (stale recorded as PROCESSED + STALE_UPDATE_IGNORED)
    assert sdata["recordsQuarantined"] == 0

    # Verify final state of Bavaria Precision Stampings & Tooling GmbH
    r_list = client.get("/api/v1/suppliers", headers=org_admin, params={"search": "SUP-BAV-901"})
    assert r_list.status_code == 200
    rows = r_list.json()["data"]
    assert len(rows) == 1
    sup = rows[0]
    assert sup["legalName"] == "Bavaria Precision Stampings & Tooling GmbH"  # v2 kept; v1 stale did NOT overwrite!
    assert sup["headquarters"] == "Augsburg, Bavaria"
    assert sup["status"] == "Suspended"  # deactivated non-destructively (not deleted)
    assert sup["recordOrigin"] == "INTEGRATED"
    assert sup["sourceSystemId"] == src["id"]
    assert sup["externalRecordId"] == "LIFNR-000990101"
    assert sup["externalVersion"] == "v3"
    assert sup["syncStatus"] == "SYNCED"

    # Duplicate external event check (idempotent 200 DUPLICATE)
    r_dup = _post_event(
        client,
        org_admin,
        source_id=src["id"],
        external_event_id="FIX-EVT-SUP-NEW-001",
        external_record_id="LIFNR-000990101",
        raw_payload={"externalVendorId": "LIFNR-000990101", "supplierCode": "SUP-BAV-901", "legalName": "Ignored"},
    )
    # Verify conflict vs duplicate if same hash is tested separately:
    r_fresh_dup_1 = _post_event(
        client,
        org_admin,
        source_id=src["id"],
        external_event_id="EVT-DUP-SUP-100",
        external_record_id="LIFNR-000990888",
        raw_payload={
            "externalVendorId": "LIFNR-000990888",
            "supplierCode": "SUP-DUP-888",
            "legalName": "Rhine Valley Alloys GmbH",
            "country": "Germany",
        },
    )
    assert r_fresh_dup_1.status_code == 202
    r_fresh_dup_2 = _post_event(
        client,
        org_admin,
        source_id=src["id"],
        external_event_id="EVT-DUP-SUP-100",
        external_record_id="LIFNR-000990888",
        raw_payload={
            "externalVendorId": "LIFNR-000990888",
            "supplierCode": "SUP-DUP-888",
            "legalName": "Rhine Valley Alloys GmbH",
            "country": "Germany",
        },
    )
    assert r_fresh_dup_2.status_code == 200
    assert r_fresh_dup_2.json()["data"]["outcome"] == "DUPLICATE"

    # Check immutable stale event + STALE_UPDATE_IGNORED outcome + deactivation audit log in DB
    set_rls_org_context(db_session, ORG_A_ID)
    stale_ev = db_session.execute(
        select(IngestionEvent).where(
            IngestionEvent.organization_id == ORG_A_ID,
            IngestionEvent.external_event_id == "FIX-EVT-SUP-STALE-003",
        )
    ).scalar_one()
    assert stale_ev.processing_status == "PROCESSED"
    assert stale_ev.processing_outcome == "STALE_UPDATE_IGNORED"
    assert stale_ev.raw_payload["legalName"] == "Bavaria Old Historical Name GmbH"

    deact_audit = db_session.execute(
        select(AuditLog).where(
            AuditLog.organization_id == ORG_A_ID,
            AuditLog.entity_ref == "SUP-BAV-901",
            AuditLog.action == "SUPPLIER_DEACTIVATED_BY_SOURCE",
        )
    ).scalars().all()
    assert len(deact_audit) == 1
    assert r_dup.status_code == 409  # Same externalEventId with different payload triggers 409 conflict


# ── 2. IDENTITY CONFLICTS, NO AUTO-MERGE, EQUAL-TIMESTAMP & CONCURRENCY ───────


def test_02_supplier_identity_conflicts_equal_ts_and_concurrency(
    client: TestClient, db_session: Session, pg_engine
):
    org_admin = _login(client, ORG_A_ADMIN_EMAIL)
    src = _create_source(
        client,
        org_admin,
        system_code="SAP-ERP-SUP-02",
        name="SAP ERP Identity Test",
        domain_type="ERP",
    )

    # Candidate name + tax/DUNS collisions go strictly to quarantine (NEVER auto-merge)
    r_conf = client.post(
        f"/api/v1/integrations/sources/{src['id']}/sync-fixtures",
        headers=org_admin,
        json={"scenario": "supplier_identity_conflicts", "processImmediately": True},
    )
    assert r_conf.status_code == 200
    assert r_conf.json()["data"]["recordsQuarantined"] == 2

    q_rows = client.get("/api/v1/integrations/quarantine", headers=org_admin).json()["data"]
    q_reasons = {q["externalRecordId"]: q["quarantineReasonCode"] for q in q_rows}
    assert q_reasons["LIFNR-000990202"] == "AMBIGUOUS_SUPPLIER_MATCH"
    assert q_reasons["LIFNR-000990303"] == "CONFLICTING_TAX_ID_OR_DUNS"

    # Equal-timestamp conflicting payload on mapped supplier requires review
    ts_eq = "2026-12-14T11:00:00Z"
    assert (
        _post_event(
            client,
            org_admin,
            source_id=src["id"],
            external_event_id="EVT-EQ-1",
            external_record_id="V-EQ-99",
            external_version="v1",
            source_occurred_at=ts_eq,
            raw_payload={"externalVendorId": "V-EQ-99", "supplierCode": "SUP-EQ-99", "legalName": "Alpine Fasteners AG", "country": "Switzerland"},
        ).status_code
        == 202
    )
    r_proc1 = client.post("/api/v1/integrations/worker/process", headers=org_admin, json={"maxEvents": 10})
    assert r_proc1.json()["data"]["processedCount"] == 1

    assert (
        _post_event(
            client,
            org_admin,
            source_id=src["id"],
            external_event_id="EVT-EQ-2",
            external_record_id="V-EQ-99",
            external_version="v1",
            source_occurred_at=ts_eq,
            raw_payload={"externalVendorId": "V-EQ-99", "supplierCode": "SUP-EQ-99", "legalName": "Alpine Fasteners Conflicting AG", "country": "Austria"},
        ).status_code
        == 202
    )
    r_proc2 = client.post("/api/v1/integrations/worker/process", headers=org_admin, json={"maxEvents": 10})
    assert r_proc2.json()["data"]["quarantinedCount"] == 1

    # Verify original supplier name preserved
    eq_sup = client.get("/api/v1/suppliers", headers=org_admin, params={"search": "SUP-EQ-99"}).json()["data"][0]
    assert eq_sup["legalName"] == "Alpine Fasteners AG"

    # Concurrent distinct supplier creation race safety (pg_advisory_xact_lock + unique constraints)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=pg_engine)
    src_uuid = uuid4() if False else src["id"]
    with rls_org_session(ORG_A_ID, session_factory=SessionLocal) as s0:
        from uuid import UUID

        src_obj_id = UUID(src_uuid)
        ev1 = ingest_event_envelope(
            s0,
            organization_id=ORG_A_ID,
            envelope=IngestionEventEnvelopeIn(
                source_system_id=src_obj_id,
                external_event_id="EVT-RACE-SAME-1",
                source_entity_type="SUPPLIER",
                external_record_id="V-RACE-99",
                external_version="v1",
                event_type="SUPPLIER_CREATED",
                raw_payload={"externalVendorId": "V-RACE-99", "supplierCode": "SUP-RACE-99", "legalName": "Concurrent Castings Inc.", "country": "USA"},
                source_occurred_at=datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc),
            ),
        ).event
        ev2 = ingest_event_envelope(
            s0,
            organization_id=ORG_A_ID,
            envelope=IngestionEventEnvelopeIn(
                source_system_id=src_obj_id,
                external_event_id="EVT-RACE-SAME-2",
                source_entity_type="SUPPLIER",
                external_record_id="V-RACE-99",
                external_version="v2",
                event_type="SUPPLIER_UPDATED",
                raw_payload={"externalVendorId": "V-RACE-99", "supplierCode": "SUP-RACE-99", "legalName": "Concurrent Castings Corp.", "country": "USA"},
                source_occurred_at=datetime(2026, 12, 14, 12, 5, tzinfo=timezone.utc),
            ),
        ).event
        ev1_id, ev2_id = ev1.id, ev2.id

    def _run_worker(eid):
        with rls_org_session(ORG_A_ID, session_factory=SessionLocal) as ws:
            return process_claimed_event(ws, organization_id=ORG_A_ID, event_id=eid)

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_run_worker, ev1_id)
        f2 = pool.submit(_run_worker, ev2_id)
        o1 = f1.result()
        o2 = f2.result()

    assert o1.status == "PROCESSED"
    assert o2.status == "PROCESSED"
    with rls_org_session(ORG_A_ID, session_factory=SessionLocal) as scheck:
        race_sups = (
            scheck.execute(
                select(Supplier).where(
                    Supplier.organization_id == ORG_A_ID, Supplier.code == "SUP-RACE-99"
                )
            )
            .scalars()
            .all()
        )
        assert len(race_sups) == 1  # Never creates duplicates!


# ── 3. SOURCE OWNERSHIP & PATCH /api/v1/suppliers/{id} ────────────────────────


def test_03_source_ownership_and_patch_supplier_governance(client: TestClient):
    org_admin = _login(client, ORG_A_ADMIN_EMAIL)
    lead_hdrs = _login(client, ORG_A_LEAD_EMAIL)
    auditor_hdrs = _login(client, ORG_A_AUDITOR_EMAIL)

    erp = _create_source(client, org_admin, system_code="SAP-OWN-API", name="SAP ERP", domain_type="ERP")
    qms = _create_source(client, org_admin, system_code="QMS-OWN-API", name="EtQ QMS", domain_type="QMS")

    # 1. Non-authoritative QMS cannot create a new supplier -> quarantined UNMAPPED_SUPPLIER_NON_AUTHORITATIVE
    assert (
        _post_event(
            client,
            org_admin,
            source_id=qms["id"],
            external_event_id="EVT-QMS-NEW-1",
            external_record_id="QMS-V-999",
            raw_payload={"externalVendorId": "QMS-V-999", "legalName": "QMS Unmapped Vendor", "country": "USA"},
        ).status_code
        == 202
    )
    r_w1 = client.post("/api/v1/integrations/worker/process", headers=org_admin, json={"maxEvents": 5})
    assert r_w1.json()["data"]["quarantinedCount"] == 1
    q_rec = client.get(
        "/api/v1/integrations/quarantine",
        headers=org_admin,
        params={"reason_code": "UNMAPPED_SUPPLIER_NON_AUTHORITATIVE"},
    ).json()["data"]
    assert len(q_rec) == 1

    # 2. Authoritative ERP creates integrated supplier
    assert (
        _post_event(
            client,
            org_admin,
            source_id=erp["id"],
            external_event_id="EVT-ERP-SRC-1",
            external_record_id="ERP-V-700",
            raw_payload={
                "externalVendorId": "ERP-V-700",
                "supplierCode": "SUP-INT-700",
                "legalName": "Integrated Foundry Inc.",
                "taxId": "US-77-7000001",
                "country": "United States",
            },
        ).status_code
        == 202
    )
    assert client.post("/api/v1/integrations/worker/process", headers=org_admin, json={"maxEvents": 5}).json()["data"]["processedCount"] == 1

    sup = client.get("/api/v1/suppliers", headers=org_admin, params={"search": "SUP-INT-700"}).json()["data"][0]
    sup_id = sup["id"]

    # 3. Non-authoritative QMS mapped (by Admin + verified by Auditor) attempts to overwrite legalName -> BLOCKED!
    vp_hdrs = _login(client, "c.alvarez@apex-manufacturing.com")
    r_qm = client.post(
        "/api/v1/integrations/mappings",
        headers=org_admin,
        json={
            "supplierId": sup_id,
            "sourceSystem": "EtQ QMS",
            "sourceSystemId": qms["id"],
            "externalVendorId": "QMS-V-700",
            "businessUnit": "Quality",
        },
    )
    assert r_qm.status_code == 201
    qm_id = r_qm.json()["data"]["id"]
    assert r_qm.json()["data"]["verified"] is False  # Creation & verification separated!

    r_verify = client.patch(
        f"/api/v1/integrations/mappings/{qm_id}",
        headers=vp_hdrs,
        json={"action": "VERIFY", "note": "Auditor verified QMS mapping"},
    )
    assert r_verify.status_code == 200
    assert r_verify.json()["data"]["verified"] is True

    assert (
        _post_event(
            client,
            org_admin,
            source_id=qms["id"],
            external_event_id="EVT-QMS-HIJACK-700",
            external_record_id="QMS-V-700",
            event_type="SUPPLIER_UPDATED",
            raw_payload={"externalVendorId": "QMS-V-700", "legalName": "QMS Hijacked Name", "country": "Spain"},
        ).status_code
        == 202
    )
    assert client.post("/api/v1/integrations/worker/process", headers=org_admin, json={"maxEvents": 5}).json()["data"]["processedCount"] == 1
    sup_after_qms = client.get(f"/api/v1/suppliers/{sup_id}", headers=org_admin).json()["data"]["supplier"]
    assert sup_after_qms["legalName"] == "Integrated Foundry Inc."
    assert sup_after_qms["country"] == "United States"

    # 4. PATCH /api/v1/suppliers/{id}: SCC governance updates succeed; ERP-owned changes return 409!
    assert (
        client.patch(
            f"/api/v1/suppliers/{sup_id}",
            headers=auditor_hdrs,
            json={"notes": "No permission"},
        ).status_code
        == 403
    )

    r_patch_lock = client.patch(
        f"/api/v1/suppliers/{sup_id}",
        headers=org_admin,
        json={"legalName": "Manual Illegal Rename", "notes": "Annotation"},
    )
    assert r_patch_lock.status_code == 409
    assert r_patch_lock.json()["error"]["code"] == "SOURCE_OWNED_FIELD_LOCKED"

    # Permitted governance update works cleanly & is idempotent
    r_patch_ok = client.patch(
        f"/api/v1/suppliers/{sup_id}",
        headers={**lead_hdrs, "Idempotency-Key": "patch-sup-700-gov"},
        json={
            "riskLevel": "High",
            "tier": "Under Watch",
            "notes": "Quarterly quality audit escalation note",
            "monitoringEnabled": True,
        },
    )
    assert r_patch_ok.status_code == 200
    assert r_patch_ok.json()["data"]["riskLevel"] == "High"
    assert r_patch_ok.json()["data"]["tier"] == "Under Watch"
    assert r_patch_ok.json()["data"]["notes"] == "Quarterly quality audit escalation note"
    assert r_patch_ok.json()["data"]["legalName"] == "Integrated Foundry Inc."


# ── 4. MAPPING LIFECYCLE (SoD), MASTER MAPPING & UNIFIED READ ────────────────


def test_04_mapping_lifecycle_sod_master_and_unified_read(client: TestClient, db_session: Session):
    org_admin = _login(client, ORG_A_ADMIN_EMAIL)
    vp_hdrs = _login(client, ORG_A_VP_EMAIL)
    lead_hdrs = _login(client, ORG_A_LEAD_EMAIL)
    auditor_hdrs = _login(client, ORG_A_AUDITOR_EMAIL)

    erp1 = _create_source(client, org_admin, system_code="SAP-MAP-L1", name="SAP L1", domain_type="ERP")
    erp2 = _create_source(client, org_admin, system_code="ORA-MAP-L2", name="Oracle L2", domain_type="ERP")

    sup = client.get("/api/v1/suppliers", headers=org_admin, params={"search": "SUP-1001"}).json()["data"][0]
    sup_id = sup["id"]

    # Create mapping as Admin -> starts UNVERIFIED
    r_c1 = client.post(
        "/api/v1/integrations/mappings",
        headers=org_admin,
        json={
            "supplierId": sup_id,
            "sourceSystem": "SAP L1",
            "sourceSystemId": erp1["id"],
            "externalVendorId": "V-LIFE-1",
            "businessUnit": "NA",
        },
    )
    assert r_c1.status_code == 201
    m1_id = r_c1.json()["data"]["id"]
    assert r_c1.json()["data"]["verified"] is False

    # Creator CANNOT self-verify (SoD 403)
    r_self = client.patch(
        f"/api/v1/integrations/mappings/{m1_id}",
        headers=org_admin,
        json={"action": "VERIFY"},
    )
    assert r_self.status_code == 403
    assert r_self.json()["error"]["code"] == "SOD_SELF_VERIFICATION_PROHIBITED"

    # Procurement Lead CANNOT verify (lacks supplier:verify_mapping permission)
    r_lead_ver = client.patch(
        f"/api/v1/integrations/mappings/{m1_id}",
        headers=lead_hdrs,
        json={"action": "VERIFY"},
    )
    assert r_lead_ver.status_code == 403

    # Cannot promote unverified mapping to primary (409)
    r_premature = client.patch(
        f"/api/v1/integrations/mappings/{m1_id}",
        headers=vp_hdrs,
        json={"action": "SET_PRIMARY"},
    )
    assert r_premature.status_code == 409

    # Auditor (different user with supplier:verify_mapping) verifies mapping
    r_ver1 = client.patch(
        f"/api/v1/integrations/mappings/{m1_id}",
        headers=auditor_hdrs,
        json={"action": "VERIFY", "note": "Verified by second approver"},
    )
    assert r_ver1.status_code == 200
    assert r_ver1.json()["data"]["verified"] is True

    # Set primary source cleanly
    r_prim1 = client.patch(
        f"/api/v1/integrations/mappings/{m1_id}",
        headers=vp_hdrs,
        json={"action": "SET_PRIMARY"},
    )
    assert r_prim1.status_code == 200
    assert r_prim1.json()["data"]["isPrimarySource"] is True

    # Create & verify second mapping then transfer primary atomically
    r_c2 = client.post(
        "/api/v1/integrations/mappings",
        headers=lead_hdrs,
        json={
            "supplierId": sup_id,
            "sourceSystem": "Oracle L2",
            "sourceSystemId": erp2["id"],
            "externalVendorId": "V-LIFE-2",
            "businessUnit": "EU",
        },
    )
    m2_id = r_c2.json()["data"]["id"]
    assert client.patch(f"/api/v1/integrations/mappings/{m2_id}", headers=auditor_hdrs, json={"action": "VERIFY"}).status_code == 200
    r_prim2 = client.patch(f"/api/v1/integrations/mappings/{m2_id}", headers=vp_hdrs, json={"action": "SET_PRIMARY"})
    assert r_prim2.status_code == 200
    assert r_prim2.json()["data"]["isPrimarySource"] is True

    # Deactivate m1 -> inactive mapping cannot be re-verified or resolve events
    assert (
        client.patch(
            f"/api/v1/integrations/mappings/{m1_id}",
            headers=org_admin,
            json={"action": "DEACTIVATE", "reason": "Migrated vendor master to Oracle L2"},
        ).json()["data"]["mappingStatus"]
        == "INACTIVE"
    )
    assert (
        client.patch(
            f"/api/v1/integrations/mappings/{m1_id}",
            headers=auditor_hdrs,
            json={"action": "VERIFY"},
        ).status_code
        == 409
    )

    # Master mapping lifecycle & SoD (preserving exclusive arc)
    set_rls_org_context(db_session, ORG_A_ID)
    plant = db_session.execute(select(Plant).where(Plant.organization_id == ORG_A_ID).limit(1)).scalar_one()
    plant_id = str(plant.id)
    clear_rls_context(db_session)

    r_mm = client.post(
        "/api/v1/integrations/master-mappings",
        headers=org_admin,
        json={
            "sourceSystemId": erp2["id"],
            "entityType": "PLANT",
            "externalEntityId": "ORA-ORG-DET-1",
            "plantId": plant_id,
        },
    )
    assert r_mm.status_code == 201
    mm_id = r_mm.json()["data"]["id"]
    assert r_mm.json()["data"]["verified"] is False

    # Creator self-verify rejected (403 SoD)
    assert (
        client.patch(
            f"/api/v1/integrations/master-mappings/{mm_id}",
            headers=org_admin,
            json={"action": "VERIFY"},
        ).status_code
        == 403
    )
    # Second user verifies & sets primary -> preserves plantId
    r_mm_ver = client.patch(
        f"/api/v1/integrations/master-mappings/{mm_id}",
        headers=auditor_hdrs,
        json={"action": "VERIFY", "note": "Verified plant mapping"},
    )
    assert r_mm_ver.status_code == 200
    assert r_mm_ver.json()["data"]["verified"] is True
    assert r_mm_ver.json()["data"]["plantId"] == plant_id

    # Unified mapping read facade returns both tables without merging them
    r_uni = client.get("/api/v1/integrations/mappings/unified", headers=org_admin)
    assert r_uni.status_code == 200
    uni = r_uni.json()["data"]
    tables_seen = {item["mappingTable"] for item in uni["items"]}
    assert tables_seen == {"external_entity_mappings", "external_master_mappings"}
    r_uni_sup = client.get(
        "/api/v1/integrations/mappings/unified",
        headers=org_admin,
        params={"entity_type": "SUPPLIER", "supplier_id": sup_id},
    )
    assert all(i["mappingTable"] == "external_entity_mappings" for i in r_uni_sup.json()["data"]["items"])


# ── 5. QUARANTINE ACTIONS (CREATE_NEW_AND_REPLAY, VERIFY_MAPPING_AND_REPLAY) ──


def test_05_quarantine_create_new_verify_and_contract_mapping_replay(
    client: TestClient, db_session: Session
):
    org_admin = _login(client, ORG_A_ADMIN_EMAIL)
    lead_hdrs = _login(client, ORG_A_LEAD_EMAIL)
    auditor_hdrs = _login(client, ORG_A_AUDITOR_EMAIL)
    vp_hdrs = _login(client, ORG_A_VP_EMAIL)

    erp = _create_source(client, org_admin, system_code="SAP-Q-TEST", name="SAP Quarantine Test", domain_type="ERP")

    # A. Candidate match quarantined -> CREATE_NEW_AND_REPLAY creates DISTINCT supplier (never merges!)
    _post_event(
        client,
        org_admin,
        source_id=erp["id"],
        external_event_id="EVT-CAND-DISTINCT-1",
        external_record_id="LIFNR-DISTINCT-01",
        raw_payload={
            "externalVendorId": "LIFNR-DISTINCT-01",
            "supplierCode": "SUP-MWA-EU",
            "legalName": "Midwest Precision Alloys LLC",
            "country": "Germany",
        },
    )
    client.post("/api/v1/integrations/worker/process", headers=org_admin, json={"maxEvents": 5})
    q_amb = client.get(
        "/api/v1/integrations/quarantine",
        headers=org_admin,
        params={"reason_code": "AMBIGUOUS_SUPPLIER_MATCH", "status": "OPEN"},
    ).json()["data"][0]

    # Auditor lacks supplier:create -> 403
    assert (
        client.post(
            f"/api/v1/integrations/quarantine/{q_amb['id']}/resolve",
            headers=auditor_hdrs,
            json={"action": "CREATE_NEW_AND_REPLAY", "resolutionNote": "Unauthorized create"},
        ).status_code
        == 403
    )

    # VP lacks mapping:resolve_quarantine -> 403; Admin holds create+review+resolve -> 200
    assert (
        client.post(
            f"/api/v1/integrations/quarantine/{q_amb['id']}/resolve",
            headers=vp_hdrs,
            json={"action": "CREATE_NEW_AND_REPLAY", "resolutionNote": "Missing resolve perm"},
        ).status_code
        == 403
    )

    r_auth = client.post(
        f"/api/v1/integrations/quarantine/{q_amb['id']}/resolve",
        headers=org_admin,
        json={
            "action": "CREATE_NEW_AND_REPLAY",
            "resolutionNote": "Confirmed distinct European subsidiary legal entity.",
        },
    )
    assert r_auth.status_code == 200
    assert r_auth.json()["data"]["resolutionStatus"] == "MAPPED_PENDING_REPLAY"

    r_rep = client.post(
        "/api/v1/integrations/quarantine/replay",
        headers=org_admin,
        json={"recordIds": [q_amb["id"]]},
    )
    assert r_rep.status_code == 200
    assert r_rep.json()["data"]["replayedCount"] == 1

    # Replay again is cleanly a no-op (0 replayed, no duplicates)
    r_rep2 = client.post(
        "/api/v1/integrations/quarantine/replay",
        headers=org_admin,
        json={"recordIds": [q_amb["id"]]},
    )
    assert r_rep2.status_code == 200
    assert r_rep2.json()["data"]["replayedCount"] == 0

    # Verify BOTH original SUP-1001 and new distinct SUP-MWA-EU exist cleanly (no merge!)
    sups = client.get("/api/v1/suppliers", headers=org_admin, params={"search": "Midwest"}).json()["data"]
    assert {s["code"] for s in sups} >= {"SUP-1001", "SUP-MWA-EU"}

    # Cannot re-resolve REPROCESSED ticket -> 409
    assert (
        client.post(
            f"/api/v1/integrations/quarantine/{q_amb['id']}/resolve",
            headers=org_admin,
            json={"action": "SUPPRESS", "resolutionNote": "Too late"},
        ).status_code
        == 409
    )

    # B. Unverified mapping -> quarantined -> VERIFY_MAPPING_AND_REPLAY (SoD enforced!) -> replay succeeds
    plat_hdrs = _login(client, PLATFORM_ADMIN_EMAIL)
    mwa_eu = next(s for s in sups if s["code"] == "SUP-MWA-EU")
    r_unv_map = client.post(
        "/api/v1/integrations/mappings",
        headers=org_admin,
        json={
            "supplierId": mwa_eu["id"],
            "sourceSystem": "SAP Quarantine Test",
            "sourceSystemId": erp["id"],
            "externalVendorId": "V-UNV-REPLAY",
            "businessUnit": "EU",
        },
    )
    assert r_unv_map.status_code == 201
    _post_event(
        client,
        org_admin,
        source_id=erp["id"],
        external_event_id="EVT-UNV-BLK-1",
        external_record_id="V-UNV-REPLAY",
        external_version="v2",
        source_occurred_at="2026-12-15T09:00:00Z",
        event_type="SUPPLIER_UPDATED",
        raw_payload={"externalVendorId": "V-UNV-REPLAY", "headquarters": "Munich, Germany"},
    )
    client.post("/api/v1/integrations/worker/process", headers=org_admin, json={"maxEvents": 5})
    q_unv = client.get(
        "/api/v1/integrations/quarantine",
        headers=org_admin,
        params={"reason_code": "UNVERIFIED_SUPPLIER_MAPPING", "status": "OPEN"},
    ).json()["data"][0]

    # Lead lacks verify permission -> 403
    assert (
        client.post(
            f"/api/v1/integrations/quarantine/{q_unv['id']}/resolve",
            headers=lead_hdrs,
            json={"action": "VERIFY_MAPPING_AND_REPLAY", "resolutionNote": "Lead verify denied"},
        ).status_code
        == 403
    )
    # Creator (org_admin) holds verify perm but CANNOT self-verify -> 403 SOD_SELF_VERIFICATION_PROHIBITED
    r_sod_q = client.post(
        f"/api/v1/integrations/quarantine/{q_unv['id']}/resolve",
        headers=org_admin,
        json={"action": "VERIFY_MAPPING_AND_REPLAY", "resolutionNote": "Self verify denied"},
    )
    assert r_sod_q.status_code == 403
    assert r_sod_q.json()["error"]["code"] == "SOD_SELF_VERIFICATION_PROHIBITED"

    # Second authorized verifier completes VERIFY_MAPPING_AND_REPLAY -> replay succeeds!
    r_ver_q = client.post(
        f"/api/v1/integrations/quarantine/{q_unv['id']}/resolve",
        headers=plat_hdrs,
        json={"action": "VERIFY_MAPPING_AND_REPLAY", "resolutionNote": "Verified by second reviewer"},
    )
    assert r_ver_q.status_code == 200
    assert (
        client.post(
            "/api/v1/integrations/quarantine/replay",
            headers=org_admin,
            json={"recordIds": [q_unv["id"]]},
        ).json()["data"]["replayedCount"]
        == 1
    )
    mwa_after = client.get(f"/api/v1/suppliers/{mwa_eu['id']}", headers=org_admin).json()["data"]["supplier"]
    assert mwa_after["headquarters"] == "Munich, Germany"

    # C. Resolving contract quarantine via MAP_PENDING_REPLAY creates ExternalMasterMapping (fixing 2C.2 gap!)
    set_rls_org_context(db_session, ORG_A_ID)
    ctr = db_session.execute(select(Contract).where(Contract.organization_id == ORG_A_ID).limit(1)).scalar_one()
    ctr_id = str(ctr.id)
    clear_rls_context(db_session)

    # SERVICE_RATE_CARD arrives with unmapped externalContractId -> quarantined as UNMAPPED_CONTRACT ->
    # MAP_PENDING_REPLAY creates verified ExternalMasterMapping -> replay persists ServiceRateCard!
    _post_event(
        client,
        org_admin,
        source_id=erp["id"],
        external_event_id="EVT-RC-CTR-MAP-1",
        external_record_id="SAP-RC-CTRMAP-1",
        source_entity_type="SERVICE_RATE_CARD",
        event_type="RATE_CARD_SYNCED",
        raw_payload={
            "rateCardCode": "RC-CTRMAP-01",
            "externalContractId": "EXT-OA-NEW-777",
            "serviceCode": "SVC-CNC-CAL",
            "billingUnit": "HR",
            "currency": "USD",
            "contractedRate": "150.0000",
            "effectiveFrom": "2026-01-01",
        },
    )
    client.post("/api/v1/integrations/worker/process", headers=org_admin, json={"maxEvents": 5})
    q_ctr = client.get(
        "/api/v1/integrations/quarantine",
        headers=org_admin,
        params={"reason_code": "UNMAPPED_CONTRACT", "status": "OPEN"},
    ).json()["data"][0]

    r_res_ctr = client.post(
        f"/api/v1/integrations/quarantine/{q_ctr['id']}/resolve",
        headers=org_admin,
        json={
            "action": "MAP_PENDING_REPLAY",
            "resolvedContractId": ctr_id,
            "resolutionNote": "Linked external contract ref to MSA",
        },
    )
    assert r_res_ctr.status_code == 200
    assert (
        client.post(
            "/api/v1/integrations/quarantine/replay",
            headers=org_admin,
            json={"recordIds": [q_ctr["id"]]},
        ).json()["data"]["replayedCount"]
        == 1
    )

    set_rls_org_context(db_session, ORG_A_ID)
    mm_created = db_session.execute(
        select(ExternalMasterMapping).where(
            ExternalMasterMapping.organization_id == ORG_A_ID,
            ExternalMasterMapping.external_entity_id == "EXT-OA-NEW-777",
        )
    ).scalar_one()
    assert str(mm_created.contract_id) == ctr_id
    assert mm_created.verified is True


# ── 6. CROSS-TENANT RLS ISOLATION ACROSS NEW ENDPOINTS & INGESTION ───────────


def test_06_cross_tenant_rls_isolation_suppliers_and_mappings(client: TestClient):
    org_a_admin = _login(client, ORG_A_ADMIN_EMAIL)
    org_b_user = _login(client, ORG_B_VP_EMAIL)
    plat_b_hdrs = {
        **_login(client, PLATFORM_ADMIN_EMAIL),
        "X-Target-Organization-Id": str(ORG_B_ID),
        "X-Cross-Tenant-Reason": "Task 2D.4.4 Provision Tenant B ERP Source",
    }

    erp_a = _create_source(client, org_a_admin, system_code="SAP-RLS-A", name="SAP Org A", domain_type="ERP")
    erp_b = _create_source(client, plat_b_hdrs, system_code="SAP-RLS-B", name="SAP Org B", domain_type="ERP")

    # Tenant B ingesting a supplier sharing Org A's tax_id does NOT collide with Org A!
    r_b_sup = _post_event(
        client,
        org_b_user,
        source_id=erp_b["id"],
        external_event_id="EVT-B-NO-COLLIDE-1",
        external_record_id="B-VEND-1",
        raw_payload={
            "externalVendorId": "B-VEND-1",
            "supplierCode": "SUP-B-SHAREDTAX",
            "legalName": "Precision Robotics & CNC Maintenance Ltd.",
            "taxId": "US-41-9981203",  # Same taxId as Org A SUP-1002
            "country": "United States",
        },
    )
    assert r_b_sup.status_code == 202
    assert (
        client.post("/api/v1/integrations/worker/process", headers=org_b_user, json={"maxEvents": 5})
        .json()["data"]["processedCount"]
        == 1
    )

    sup_b = client.get("/api/v1/suppliers", headers=org_b_user, params={"search": "SUP-B-SHAREDTAX"}).json()["data"][0]
    sup_a = client.get("/api/v1/suppliers", headers=org_a_admin, params={"search": "SUP-1001"}).json()["data"][0]

    # Tenant B cannot PATCH Tenant A supplier or read/patch Tenant A unified/vendor mappings -> 404
    assert (
        client.patch(
            f"/api/v1/suppliers/{sup_a['id']}",
            headers=org_b_user,
            json={"notes": "Cross-tenant mutation"},
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/v1/suppliers/{sup_b['id']}",
            headers=org_a_admin,
            json={"notes": "Cross-tenant mutation"},
        ).status_code
        == 404
    )

    r_m_a = client.post(
        "/api/v1/integrations/mappings",
        headers=org_a_admin,
        json={
            "supplierId": sup_a["id"],
            "sourceSystem": "SAP Org A",
            "sourceSystemId": erp_a["id"],
            "externalVendorId": "V-RLS-A-1",
            "businessUnit": "Global",
        },
    )
    m_a_id = r_m_a.json()["data"]["id"]
    assert (
        client.patch(
            f"/api/v1/integrations/mappings/{m_a_id}",
            headers=org_b_user,
            json={"action": "DEACTIVATE", "reason": "Cross tenant hijack"},
        ).status_code
        == 404
    )
    uni_b = client.get("/api/v1/integrations/mappings/unified", headers=org_b_user).json()["data"]["items"]
    assert all(item["externalEntityId"] != "V-RLS-A-1" for item in uni_b)
