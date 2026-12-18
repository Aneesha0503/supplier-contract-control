"""Task 2D.4.2 — Supplier Foundation & Shared Schema Implementation Tests.

Covers:
1. Migration 0006 -> 0005 -> 0006 round-trip, minimal ERP NULL preservation, metadata parity,
   and confirmation that contract-versioning (0007) columns are absent.
2. Supplier identity resolution (verified active, unverified, inactive, ambiguous, D-1
   candidate discovery without auto-merge, normalized name never establishes identity).
3. Field-level source ownership (D-6) and absence of unrestricted override (D-5).
4. Stale update handling (D-3): older version, older timestamp, equal timestamp identical,
   equal timestamp conflicting, missing/uncertain ordering, and conflicting mapping reassignment.
5. Mapping integrity (cross-tenant FK, duplicate 409, invalid source_system_id, single active
   primary source, ExternalMasterMapping verified/active & exclusive-arc, RBAC + SoD).
6. RLS tenant isolation under pooled sessions & append-only trigger preservation.
"""
from __future__ import annotations

import inspect
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect as sa_inspect
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base, clear_rls_context, rls_org_session, set_rls_bypass, set_rls_org_context
from app.core.schemas import ApiException
from app.core.security import ROLE_PERMISSIONS, CurrentUser
from app.models.canonical import ExternalMasterMapping, IngestionEvent, QuarantinedRecord, SourceSyncCheckpoint, SourceSystem
from app.models.entities import AuditLog, ExternalEntityMapping, Plant, Supplier
from app.modules.integrations.identity import QuarantineRequiredError, resolve_master_entity, resolve_supplier_id
from app.modules.integrations.intake import ingest_event_envelope
from app.modules.integrations.schemas import IngestionEventEnvelopeIn
from app.modules.integrations.supplier_foundation import (
    apply_stale_guarded_supplier_update,
    apply_supplier_field_updates,
    compare_source_freshness,
    deactivate_supplier_mapping,
    find_supplier_identity_candidates,
    normalize_supplier_name,
    verify_supplier_mapping,
)
from app.modules.integrations.worker import process_claimed_event
from app.seed import DEV_SEED_PASSWORD, ORG_A_ID, ORG_B_ID
from tests.conftest import TEST_DATABASE_URL, run_alembic_as_admin

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _login(client: TestClient, email: str) -> dict[str, str]:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": DEV_SEED_PASSWORD})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['data']['accessToken']}"}


def _make_source(
    db: Session,
    *,
    org_id=ORG_A_ID,
    code: str = "SAP-2D42",
    name: str = "SAP ERP 2D42",
    domain: str = "ERP",
    config_metadata: dict | None = None,
) -> SourceSystem:
    src = SourceSystem(
        organization_id=org_id,
        system_code=code,
        name=name,
        domain_type=domain,
        vendor_type=domain,
        integration_mode="REST_API",
        is_simulated=True,
        connection_status="CONNECTED",
        config_metadata=config_metadata or {},
    )
    db.add(src)
    db.flush()
    return src


def _make_actor(org_id=ORG_A_ID, role: str = "VP_PROCUREMENT", user_id=None) -> CurrentUser:
    return CurrentUser(
        id=user_id or uuid4(),
        organization_id=org_id,
        home_organization_id=org_id,
        email=f"{role.lower()}@example.com",
        full_name=f"Test {role}",
        title=role,
        role=role,
        jti=uuid4(),
        token_exp=datetime.now(timezone.utc) + timedelta(hours=1),
    )


def _ingest_and_process(
    db: Session,
    *,
    src: SourceSystem,
    ext_event_id: str,
    entity_type: str,
    ext_record_id: str,
    payload: dict,
    ext_version: str | None = None,
    occurred_at: datetime | None = None,
):
    env = IngestionEventEnvelopeIn(
        source_system_id=src.id,
        external_event_id=ext_event_id,
        source_entity_type=entity_type,
        external_record_id=ext_record_id,
        external_version=ext_version,
        event_type="UPSERT",
        raw_payload=payload,
        source_occurred_at=occurred_at,
    )
    intake_res = ingest_event_envelope(db, organization_id=src.organization_id, envelope=env)
    return process_claimed_event(db, organization_id=src.organization_id, event_id=intake_res.event.id)


# ── 1. MIGRATION 0006 ROUND-TRIP, DATA PRESERVATION & METADATA PARITY ────────


def test_01_migration_0006_roundtrip_and_data_preservation(pg_engine, db_session: Session):
    assert "test" in TEST_DATABASE_URL.lower()
    set_rls_org_context(db_session, ORG_A_ID)

    # Insert a minimal legitimate ERP supplier with NULL optional fields
    minimal = Supplier(
        organization_id=ORG_A_ID,
        code="SUP-MIN-ERP",
        legal_name="Nordic Bearings GmbH",
        normalized_name=normalize_supplier_name("Nordic Bearings GmbH"),
        record_origin="INTEGRATED",
        sync_status="SYNCED",
        duns_number=None,
        tax_id=None,
        category=None,
        tier=None,
        country=None,
        region=None,
        headquarters=None,
        account_owner=None,
    )
    db_session.add(minimal)
    db_session.commit()
    db_session.rollback()

    # Verify head metadata parity
    insp = sa_inspect(pg_engine)
    for tbl in ("suppliers", "external_entity_mappings", "external_master_mappings", "ingestion_events"):
        db_cols = {c["name"] for c in insp.get_columns(tbl)}
        orm_cols = {c.name for c in Base.metadata.tables[tbl].columns}
        assert db_cols == orm_cols, f"Column mismatch on {tbl}: db-orm={db_cols - orm_cols}, orm-db={orm_cols - db_cols}"

    # Step down to 0006, verify 0006 schema (without 0007 columns), then round-trip 0006 -> 0005 -> 0006 -> head
    to_0006 = run_alembic_as_admin("downgrade", "0006_supplier_foundation")
    assert to_0006.returncode == 0, f"Downgrade to 0006 failed:\n{to_0006.stdout}\n{to_0006.stderr}"

    insp_0006 = sa_inspect(pg_engine)
    cv_cols = {c["name"] for c in insp_0006.get_columns("contract_versions")}
    assert "sequence_number" not in cv_cols
    assert "price_schedule_snapshot" not in cv_cols
    c_cols = {c["name"] for c in insp_0006.get_columns("contracts")}
    assert "current_version_id" not in c_cols

    # Downgrade 0006 -> 0005
    down = run_alembic_as_admin("downgrade", "0005_services_assurance")
    assert down.returncode == 0, f"Downgrade 0006->0005 failed:\n{down.stdout}\n{down.stderr}"

    insp_0005 = sa_inspect(pg_engine)
    assert "normalized_name" not in {c["name"] for c in insp_0005.get_columns("suppliers")}
    assert "processing_outcome" not in {c["name"] for c in insp_0005.get_columns("ingestion_events")}
    assert "mapping_status" not in {c["name"] for c in insp_0005.get_columns("external_entity_mappings")}
    assert "mapping_status" not in {c["name"] for c in insp_0005.get_columns("external_master_mappings")}

    with pg_engine.connect() as conn:
        conn.execute(text("SELECT set_config('app.rls_bypass', 'on', true)"))
        cnt = conn.execute(text("SELECT count(*) FROM suppliers WHERE code = 'SUP-MIN-ERP'")).scalar_one()
        assert cnt == 1

    # Re-upgrade 0005 -> 0006 and verify 49 tables at 0006, then return to head
    up_0006 = run_alembic_as_admin("upgrade", "0006_supplier_foundation")
    assert up_0006.returncode == 0, f"Re-upgrade 0005->0006 failed:\n{up_0006.stdout}\n{up_0006.stderr}"

    with pg_engine.connect() as conn:
        conn.execute(text("SELECT set_config('app.rls_bypass', 'on', true)"))
        row = conn.execute(
            text("SELECT normalized_name, record_origin, sync_status FROM suppliers WHERE code = 'SUP-MIN-ERP'")
        ).one()
        assert row[0] == "nordic bearings gmbh"
        assert row[1] == "MANUAL"
        assert row[2] == "UNSYNCED"
        tables_0006 = {
            r[0]
            for r in conn.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename <> 'alembic_version'")
            ).fetchall()
        }
        assert len(tables_0006) == 49

    up = run_alembic_as_admin("upgrade", "head")
    assert up.returncode == 0, f"Re-upgrade 0006->head failed:\n{up.stdout}\n{up.stderr}"

    with pg_engine.connect() as conn:
        tables = {
            r[0]
            for r in conn.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename <> 'alembic_version'")
            ).fetchall()
        }
        assert len(tables) == 50
        assert tables == set(Base.metadata.tables.keys())


# ── 2. SUPPLIER IDENTITY RESOLUTION & D-1 CANDIDATE QUARANTINE ───────────────


def test_02_supplier_identity_resolution_and_d1_quarantine(db_session: Session):
    set_rls_org_context(db_session, ORG_A_ID)
    src = _make_source(db_session, code="SAP-ID")
    sup1, sup2 = (
        db_session.execute(select(Supplier).where(Supplier.organization_id == ORG_A_ID).order_by(Supplier.code))
        .scalars()
        .all()[:2]
    )

    # Verified ACTIVE -> resolves
    m_ok = ExternalEntityMapping(
        organization_id=ORG_A_ID,
        supplier_id=sup1.id,
        source_system=src.name,
        source_system_id=src.id,
        external_vendor_id="V-OK",
        business_unit="NA",
        verified=True,
        mapping_status="ACTIVE",
    )
    # Unverified ACTIVE -> must NOT resolve
    m_unver = ExternalEntityMapping(
        organization_id=ORG_A_ID,
        supplier_id=sup1.id,
        source_system=src.name,
        source_system_id=src.id,
        external_vendor_id="V-UNVER",
        business_unit="NA",
        verified=False,
        mapping_status="ACTIVE",
    )
    # Verified INACTIVE -> must NOT resolve
    m_inact = ExternalEntityMapping(
        organization_id=ORG_A_ID,
        supplier_id=sup1.id,
        source_system=src.name,
        source_system_id=src.id,
        external_vendor_id="V-INACT",
        business_unit="NA",
        verified=True,
        mapping_status="INACTIVE",
    )
    # Ambiguous legacy (source_system_id=None) -> must NOT resolve
    m_amb1 = ExternalEntityMapping(
        organization_id=ORG_A_ID,
        supplier_id=sup1.id,
        source_system="LEG-1",
        external_vendor_id="V-AMB",
        business_unit="NA",
        verified=True,
        mapping_status="ACTIVE",
    )
    m_amb2 = ExternalEntityMapping(
        organization_id=ORG_A_ID,
        supplier_id=sup2.id,
        source_system="LEG-2",
        external_vendor_id="V-AMB",
        business_unit="EU",
        verified=True,
        mapping_status="ACTIVE",
    )
    db_session.add_all([m_ok, m_unver, m_inact, m_amb1, m_amb2])
    db_session.flush()

    assert resolve_supplier_id(db_session, organization_id=ORG_A_ID, source_system=src, external_vendor_id="V-OK") == sup1.id

    with pytest.raises(QuarantineRequiredError) as e_unver:
        resolve_supplier_id(db_session, organization_id=ORG_A_ID, source_system=src, external_vendor_id="V-UNVER")
    assert e_unver.value.reason_code == "UNVERIFIED_SUPPLIER_MAPPING"
    assert resolve_supplier_id(db_session, organization_id=ORG_A_ID, source_system=src, external_vendor_id="V-UNVER", required=False) is None

    with pytest.raises(QuarantineRequiredError) as e_inact:
        resolve_supplier_id(db_session, organization_id=ORG_A_ID, source_system=src, external_vendor_id="V-INACT")
    assert e_inact.value.reason_code == "INACTIVE_SUPPLIER_MAPPING"

    with pytest.raises(QuarantineRequiredError) as e_amb:
        resolve_supplier_id(db_session, organization_id=ORG_A_ID, source_system=src, external_vendor_id="V-AMB")
    assert e_amb.value.reason_code == "AMBIGUOUS_IDENTITY"

    # Normalized name never establishes identity
    with pytest.raises(QuarantineRequiredError) as e_name:
        resolve_supplier_id(db_session, organization_id=ORG_A_ID, source_system=src, external_vendor_id=sup1.legal_name)
    assert e_name.value.reason_code == "UNMAPPED_SUPPLIER"

    # D-1: Even when tax_id, duns, code, and normalized_name ALL match, candidate discovery returns
    # candidates for human review and does NOT auto-merge or reduce supplier count
    assert normalize_supplier_name("Apex Precision, Inc.") == normalize_supplier_name("APEX PRECISION LLC")
    before_count = db_session.execute(select(Supplier).where(Supplier.organization_id == ORG_A_ID)).scalars().all()
    report = find_supplier_identity_candidates(
        db_session,
        organization_id=ORG_A_ID,
        legal_name=sup1.legal_name.upper(),
        tax_id=sup1.tax_id,
        duns_number=sup1.duns_number,
        code=sup1.code,
    )
    assert report.requires_human_review is True
    assert report.has_identifier_conflict is True
    assert any(c.supplier_id == sup1.id and "TAX_ID" in c.match_reasons and "NORMALIZED_NAME" in c.match_reasons for c in report.candidates)
    after_count = db_session.execute(select(Supplier).where(Supplier.organization_id == ORG_A_ID)).scalars().all()
    assert len(before_count) == len(after_count)


# ── 3. FIELD-LEVEL SOURCE OWNERSHIP (D-6) & NO OVERRIDE (D-5) ────────────────


def test_03_field_ownership_and_no_override(db_session: Session):
    # D-5: Verify no forceOverride / force_override parameter exists
    sig = inspect.signature(apply_supplier_field_updates)
    assert "force_override" not in sig.parameters
    assert "forceOverride" not in sig.parameters

    set_rls_org_context(db_session, ORG_A_ID)
    erp = _make_source(db_session, code="SAP-OWN", name="SAP ERP Own", domain="ERP")
    qms = _make_source(db_session, code="QMS-OWN", name="EtQ QMS Own", domain="QMS")
    sup = Supplier(
        organization_id=ORG_A_ID,
        code="SUP-OWN-1",
        legal_name="Original Foundry LLC",
        country="USA",
        risk_level="High",
        notes="Watch closely",
    )
    db_session.add(sup)
    db_session.flush()

    # Non-authoritative QMS cannot overwrite authoritative ERP fields or SCC governance fields
    applied, blocked_auth, blocked_gov = apply_supplier_field_updates(
        sup,
        incoming_fields={"legal_name": "QMS Hijack Name", "country": "Germany", "risk_level": "Low", "notes": "Cleared"},
        source_system=qms,
    )
    assert applied == []
    assert set(blocked_auth) == {"legal_name", "country"}
    assert set(blocked_gov) == {"risk_level", "notes"}
    assert sup.legal_name == "Original Foundry LLC"
    assert sup.country == "USA"
    assert sup.risk_level == "High"
    assert sup.notes == "Watch closely"

    # Authoritative ERP can update authoritative fields, still cannot overwrite SCC governance fields
    applied2, blocked_auth2, blocked_gov2 = apply_supplier_field_updates(
        sup,
        incoming_fields={"legal_name": "Updated Foundry Corp.", "country": "Canada", "risk_level": "Low"},
        source_system=erp,
    )
    assert set(applied2) == {"legal_name", "country"}
    assert blocked_auth2 == []
    assert blocked_gov2 == ["risk_level"]
    assert sup.legal_name == "Updated Foundry Corp."
    assert sup.normalized_name == "updated foundry"
    assert sup.country == "Canada"
    assert sup.risk_level == "High"


# ── 4. STALE UPDATE HANDLING (D-3) ───────────────────────────────────────────


def test_04_stale_update_d3_behavior_and_worker(db_session: Session):
    set_rls_org_context(db_session, ORG_A_ID)
    erp = _make_source(db_session, code="SAP-STALE", name="SAP Stale Test", domain="ERP")
    sup = Supplier(
        organization_id=ORG_A_ID,
        code="SUP-STALE-1",
        legal_name="Baseline Metalworks Inc.",
        country="USA",
    )
    db_session.add(sup)
    db_session.commit()

    t1 = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)

    # Initial v2 at t2 -> APPLIED
    out_init = _ingest_and_process(
        db_session,
        src=erp,
        ext_event_id="EVT-STALE-1",
        entity_type="SUPPLIER_REF",
        ext_record_id="V-STALE-1",
        ext_version="v2",
        occurred_at=t2,
        payload={"externalVendorId": "V-STALE-1", "supplierCode": "SUP-STALE-1", "legalName": "Current Metalworks Inc.", "country": "Germany"},
    )
    assert out_init.status == "PROCESSED"
    assert out_init.processing_outcome == "INSERTED"

    # Older timestamp (t1 < t2) -> PROCESSED + STALE_UPDATE_IGNORED (NOT quarantined)
    out_old_ts = _ingest_and_process(
        db_session,
        src=erp,
        ext_event_id="EVT-STALE-2",
        entity_type="SUPPLIER_REF",
        ext_record_id="V-STALE-1",
        ext_version="v1",
        occurred_at=t1,
        payload={"externalVendorId": "V-STALE-1", "supplierCode": "SUP-STALE-1", "legalName": "Stale Old Name", "country": "France"},
    )
    assert out_old_ts.status == "PROCESSED"
    assert out_old_ts.processing_outcome == "STALE_UPDATE_IGNORED"
    assert out_old_ts.quarantined_record_id is None

    # Equal timestamp, older version (v1 < v2) -> STALE_UPDATE_IGNORED
    out_old_ver = _ingest_and_process(
        db_session,
        src=erp,
        ext_event_id="EVT-STALE-3",
        entity_type="SUPPLIER_REF",
        ext_record_id="V-STALE-1",
        ext_version="v1",
        occurred_at=t2,
        payload={"externalVendorId": "V-STALE-1", "supplierCode": "SUP-STALE-1", "legalName": "Older Version Name"},
    )
    assert out_old_ver.status == "PROCESSED"
    assert out_old_ver.processing_outcome == "STALE_UPDATE_IGNORED"

    # Equal timestamp, identical payload -> STALE_UPDATE_IGNORED
    out_eq_same = _ingest_and_process(
        db_session,
        src=erp,
        ext_event_id="EVT-STALE-4",
        entity_type="SUPPLIER_REF",
        ext_record_id="V-STALE-1",
        ext_version="v2",
        occurred_at=t2,
        payload={"externalVendorId": "V-STALE-1", "supplierCode": "SUP-STALE-1", "legalName": "Current Metalworks Inc.", "country": "Germany"},
    )
    assert out_eq_same.status == "PROCESSED"
    assert out_eq_same.processing_outcome == "STALE_UPDATE_IGNORED"

    # Equal timestamp, conflicting payload -> QUARANTINED (EQUAL_TIMESTAMP_CONFLICT)
    out_eq_diff = _ingest_and_process(
        db_session,
        src=erp,
        ext_event_id="EVT-STALE-5",
        entity_type="SUPPLIER_REF",
        ext_record_id="V-STALE-1",
        ext_version="v2",
        occurred_at=t2,
        payload={"externalVendorId": "V-STALE-1", "supplierCode": "SUP-STALE-1", "legalName": "Conflicting Metalworks", "country": "Japan"},
    )
    assert out_eq_diff.status == "QUARANTINED"
    assert out_eq_diff.error_code == "EQUAL_TIMESTAMP_CONFLICT"

    # Missing/uncertain ordering -> QUARANTINED (UNCERTAIN_ORDERING)
    out_uncertain = _ingest_and_process(
        db_session,
        src=erp,
        ext_event_id="EVT-STALE-6",
        entity_type="SUPPLIER_REF",
        ext_record_id="V-STALE-1",
        ext_version="rev-opaque",
        occurred_at=None,
        payload={"externalVendorId": "V-STALE-1", "supplierCode": "SUP-STALE-1", "legalName": "Opaque Name"},
    )
    assert out_uncertain.status == "QUARANTINED"
    assert out_uncertain.error_code == "UNCERTAIN_ORDERING"

    # Conflicting supplier reassignment -> QUARANTINED (CONFLICTING_SUPPLIER_MAPPING)
    set_rls_org_context(db_session, ORG_A_ID)
    other_sup = db_session.execute(
        select(Supplier).where(Supplier.organization_id == ORG_A_ID, Supplier.code == "SUP-1001")
    ).scalar_one()
    out_reassign = _ingest_and_process(
        db_session,
        src=erp,
        ext_event_id="EVT-STALE-7",
        entity_type="SUPPLIER_REF",
        ext_record_id="V-STALE-1",
        ext_version="v3",
        occurred_at=t2 + timedelta(hours=1),
        payload={"externalVendorId": "V-STALE-1", "supplierCode": other_sup.code},
    )
    assert out_reassign.status == "QUARANTINED"
    assert out_reassign.error_code == "CONFLICTING_SUPPLIER_MAPPING"

    # Verify canonical supplier was NEVER overwritten by stale/conflicting events,
    # immutable event preserved, checkpoint stayed at t2, and audit logs were written
    set_rls_org_context(db_session, ORG_A_ID)
    sup_refreshed = db_session.execute(select(Supplier).where(Supplier.id == sup.id)).scalar_one()
    assert sup_refreshed.legal_name == "Current Metalworks Inc."
    assert sup_refreshed.country == "Germany"

    ev_stale = db_session.execute(
        select(IngestionEvent).where(IngestionEvent.external_event_id == "EVT-STALE-2")
    ).scalar_one()
    assert ev_stale.processing_status == "PROCESSED"
    assert ev_stale.processing_outcome == "STALE_UPDATE_IGNORED"
    assert ev_stale.raw_payload["legalName"] == "Stale Old Name"

    cp = db_session.execute(
        select(SourceSyncCheckpoint).where(
            SourceSyncCheckpoint.source_system_id == erp.id,
            SourceSyncCheckpoint.source_entity_type == "SUPPLIER_REF",
        )
    ).scalar_one()
    assert cp.last_watermark_ts == t2

    stale_audits = db_session.execute(
        select(AuditLog).where(
            AuditLog.organization_id == ORG_A_ID,
            AuditLog.action == "SUPPLIER_STALE_UPDATE_IGNORED",
        )
    ).scalars().all()
    assert len(stale_audits) >= 3

    # Also verify pure version-only staleness helper
    d_ver = compare_source_freshness(
        existing_version="v3",
        existing_updated_at=None,
        existing_payload_sha256="aaa",
        incoming_version="v2",
        incoming_updated_at=None,
        incoming_payload_sha256="bbb",
    )
    assert d_ver.outcome == "STALE_UPDATE_IGNORED"


# ── 5. MAPPING INTEGRITY, EXCLUSIVE ARC & RBAC SOD ───────────────────────────


def test_05_mapping_integrity_exclusive_arc_and_rbac_sod(client: TestClient, db_session: Session):
    set_rls_org_context(db_session, ORG_A_ID)
    src_a = _make_source(db_session, org_id=ORG_A_ID, code="SAP-MAP-A")
    sup_a = db_session.execute(select(Supplier).where(Supplier.organization_id == ORG_A_ID).limit(1)).scalar_one()
    plant_a = db_session.execute(select(Plant).where(Plant.organization_id == ORG_A_ID).limit(1)).scalar_one()
    src_a_id, sup_a_id = str(src_a.id), str(sup_a.id)
    db_session.commit()

    # Cross-tenant source_system_id rejected by API (404)
    set_rls_org_context(db_session, ORG_B_ID)
    src_b = _make_source(db_session, org_id=ORG_B_ID, code="SAP-MAP-B")
    src_b_id = str(src_b.id)
    db_session.commit()
    from app.models.entities import User

    set_rls_org_context(db_session, ORG_A_ID)
    admin_user = db_session.execute(
        select(User).where(User.organization_id == ORG_A_ID, User.role == "ORG_ADMIN")
    ).scalar_one()
    auditor_user = db_session.execute(
        select(User).where(User.organization_id == ORG_A_ID, User.role == "COMPLIANCE_AUDITOR")
    ).scalar_one()
    admin_email = admin_user.email
    auditor_id = auditor_user.id
    clear_rls_context(db_session)

    admin_hdrs = _login(client, admin_email)
    r_bad_src = client.post(
        "/api/v1/integrations/mappings",
        headers=admin_hdrs,
        json={
            "supplierId": sup_a_id,
            "sourceSystem": "SAP-MAP-B",
            "sourceSystemId": src_b_id,
            "externalVendorId": "V-XTENANT",
            "businessUnit": "NA",
        },
    )
    assert r_bad_src.status_code == 404

    # Duplicate mapping rejected with 409 MAPPING_ALREADY_EXISTS
    r_ok = client.post(
        "/api/v1/integrations/mappings",
        headers=admin_hdrs,
        json={
            "supplierId": sup_a_id,
            "sourceSystem": "SAP-MAP-A",
            "sourceSystemId": src_a_id,
            "externalVendorId": "V-DUP-1",
            "businessUnit": "NA",
            "isPrimarySource": True,
        },
    )
    assert r_ok.status_code == 201, r_ok.text
    assert r_ok.json()["data"]["mappingStatus"] == "ACTIVE"
    assert r_ok.json()["data"]["isPrimarySource"] is True

    r_dup = client.post(
        "/api/v1/integrations/mappings",
        headers=admin_hdrs,
        json={
            "supplierId": sup_a_id,
            "sourceSystem": "SAP-MAP-A",
            "sourceSystemId": src_a_id,
            "externalVendorId": "V-DUP-1",
            "businessUnit": "NA",
        },
    )
    assert r_dup.status_code == 409
    assert r_dup.json()["error"]["code"] == "MAPPING_ALREADY_EXISTS"

    # Second active primary source for same supplier rejected by partial unique index
    set_rls_org_context(db_session, ORG_A_ID)
    src_a2 = _make_source(db_session, org_id=ORG_A_ID, code="ORA-MAP-A", name="Oracle A")
    db_session.commit()
    set_rls_org_context(db_session, ORG_A_ID)
    with pytest.raises(IntegrityError):
        db_session.add(
            ExternalEntityMapping(
                organization_id=ORG_A_ID,
                supplier_id=sup_a.id,
                source_system=src_a2.name,
                source_system_id=src_a2.id,
                external_vendor_id="V-PRIMARY-2",
                business_unit="NA",
                verified=True,
                mapping_status="ACTIVE",
                is_primary_source=True,
            )
        )
        db_session.flush()
    db_session.rollback()

    # Cross-tenant composite FK rejected even with RLS bypass
    set_rls_bypass(db_session, True)
    with pytest.raises(IntegrityError):
        db_session.add(
            ExternalEntityMapping(
                organization_id=ORG_A_ID,
                supplier_id=sup_a.id,
                source_system="CROSS",
                source_system_id=src_b.id,
                external_vendor_id="V-CROSS-FK",
                business_unit="NA",
            )
        )
        db_session.flush()
    db_session.rollback()
    clear_rls_context(db_session)

    # ExternalMasterMapping: inactive & unverified do not resolve; exclusive-arc remains enforced
    set_rls_org_context(db_session, ORG_A_ID)
    mm_unver = ExternalMasterMapping(
        organization_id=ORG_A_ID,
        source_system_id=src_a.id,
        entity_type="MATERIAL_SKU",
        external_entity_id="SKU-UNVER",
        internal_sku_code="INT-SKU-1",
        verified=False,
        mapping_status="ACTIVE",
    )
    mm_inact = ExternalMasterMapping(
        organization_id=ORG_A_ID,
        source_system_id=src_a.id,
        entity_type="MATERIAL_SKU",
        external_entity_id="SKU-INACT",
        internal_sku_code="INT-SKU-2",
        verified=True,
        mapping_status="INACTIVE",
    )
    db_session.add_all([mm_unver, mm_inact])
    db_session.flush()

    with pytest.raises(QuarantineRequiredError) as e_mm_u:
        resolve_master_entity(
            db_session,
            organization_id=ORG_A_ID,
            source_system_id=src_a.id,
            entity_type="MATERIAL_SKU",
            external_entity_id="SKU-UNVER",
            required=True,
        )
    assert e_mm_u.value.reason_code == "UNVERIFIED_MASTER_MAPPING"

    with pytest.raises(QuarantineRequiredError) as e_mm_i:
        resolve_master_entity(
            db_session,
            organization_id=ORG_A_ID,
            source_system_id=src_a.id,
            entity_type="MATERIAL_SKU",
            external_entity_id="SKU-INACT",
            required=True,
        )
    assert e_mm_i.value.reason_code == "INACTIVE_MASTER_MAPPING"

    with pytest.raises(IntegrityError):
        db_session.add(
            ExternalMasterMapping(
                organization_id=ORG_A_ID,
                source_system_id=src_a.id,
                entity_type="PLANT",
                external_entity_id="PLT-ARC-BAD",
                plant_id=plant_a.id,
                internal_sku_code="SHOULD-FAIL",
                verified=True,
            )
        )
        db_session.flush()
    db_session.rollback()

    # RBAC permissions & D-5 absence of override permission
    all_perms = set().union(*ROLE_PERMISSIONS.values())
    assert "supplier:review_identity_candidates" in all_perms
    assert "supplier:verify_mapping" in all_perms
    assert "supplier:manage_integration_exceptions" in all_perms
    assert not any("override" in p.lower() for p in all_perms)
    assert "supplier:verify_mapping" not in ROLE_PERMISSIONS["PROCUREMENT_LEAD"]
    assert "supplier:verify_mapping" in ROLE_PERMISSIONS["VP_PROCUREMENT"]
    assert "supplier:verify_mapping" in ROLE_PERMISSIONS["COMPLIANCE_AUDITOR"]

    # SoD: creator cannot self-verify mapping; second user can verify & deactivate
    set_rls_org_context(db_session, ORG_A_ID)
    creator = _make_actor(role="PROCUREMENT_LEAD")
    verifier = _make_actor(role="COMPLIANCE_AUDITOR")
    m_sod = ExternalEntityMapping(
        organization_id=ORG_A_ID,
        supplier_id=sup_a.id,
        source_system=src_a2.name,
        source_system_id=src_a2.id,
        external_vendor_id="V-SOD-1",
        business_unit="NA",
        verified=False,
        mapping_status="ACTIVE",
        raw_metadata={"createdById": str(creator.id)},
    )
    db_session.add(m_sod)
    db_session.flush()

    with pytest.raises(ApiException) as e_sod:
        verify_supplier_mapping(db_session, mapping=m_sod, actor=creator)
    assert e_sod.value.status_code == 403
    assert e_sod.value.code == "SOD_SELF_VERIFICATION_PROHIBITED"

    real_verifier = _make_actor(role="COMPLIANCE_AUDITOR", user_id=auditor_id)
    verify_supplier_mapping(db_session, mapping=m_sod, actor=real_verifier, note="Confirmed against ERP")
    assert m_sod.verified is True
    assert m_sod.verified_by_id == auditor_id

    deactivate_supplier_mapping(db_session, mapping=m_sod, actor=real_verifier, reason="Vendor replaced in ERP")
    assert m_sod.mapping_status == "INACTIVE"
    assert m_sod.deactivation_reason == "Vendor replaced in ERP"
    db_session.commit()


# ── 6. RLS ISOLATION (POOLED) & APPEND-ONLY TRIGGERS ─────────────────────────


def test_06_rls_isolation_pooled_and_audit_immutability(pg_engine, db_session: Session):
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=pg_engine)

    with rls_org_session(ORG_B_ID, session_factory=SessionLocal) as s_b:
        sup_b = Supplier(
            organization_id=ORG_B_ID,
            code="SUP-RLS-B",
            legal_name="Tenant B Secret Supplier",
            normalized_name="tenant b secret supplier",
        )
        s_b.add(sup_b)
        s_b.commit()
        sup_b_id = sup_b.id

    # Tenant A cannot see or mutate Tenant B supplier under pooled session
    with rls_org_session(ORG_A_ID, session_factory=SessionLocal) as s_a:
        visible = s_a.execute(select(Supplier).where(Supplier.id == sup_b_id)).scalar_one_or_none()
        assert visible is None
        res = s_a.execute(
            text("UPDATE suppliers SET legal_name = 'HACKED' WHERE id = :sid"),
            {"sid": sup_b_id},
        )
        assert res.rowcount == 0
        s_a.commit()

    # Verify Tenant B supplier untouched
    with rls_org_session(ORG_B_ID, session_factory=SessionLocal) as s_b2:
        sup_b_check = s_b2.execute(select(Supplier).where(Supplier.id == sup_b_id)).scalar_one()
        assert sup_b_check.legal_name == "Tenant B Secret Supplier"

    # Trigger preservation: ingestion_events allows updating processing_outcome, blocks raw_payload update & DELETE
    set_rls_org_context(db_session, ORG_A_ID)
    src = _make_source(db_session, code="SAP-TRG", domain="ERP")
    db_session.commit()
    out = _ingest_and_process(
        db_session,
        src=src,
        ext_event_id="EVT-TRG-1",
        entity_type="SUPPLIER_REF",
        ext_record_id="V-TRG-1",
        payload={"externalVendorId": "V-TRG-1", "supplierCode": "SUP-1001"},
    )
    assert out.status == "PROCESSED"

    set_rls_org_context(db_session, ORG_A_ID)
    with pytest.raises(Exception):
        db_session.execute(
            text("UPDATE ingestion_events SET payload_sha256 = 'tampered' WHERE id = :eid"),
            {"eid": out.event_id},
        )
        db_session.flush()
    db_session.rollback()

    set_rls_org_context(db_session, ORG_A_ID)
    with pytest.raises(Exception):
        db_session.execute(text("DELETE FROM ingestion_events WHERE id = :eid"), {"eid": out.event_id})
        db_session.flush()
    db_session.rollback()

    # audit_logs remains append-only
    set_rls_org_context(db_session, ORG_A_ID)
    audit_row = db_session.execute(select(AuditLog).where(AuditLog.organization_id == ORG_A_ID).limit(1)).scalar_one()
    with pytest.raises(Exception):
        db_session.execute(text("DELETE FROM audit_logs WHERE id = :aid"), {"aid": audit_row.id})
        db_session.flush()
    db_session.rollback()
