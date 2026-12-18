"""Task 2D.4.5C — Step 2: Contract Versioning Backend Services & API Tests.

Verifies all 24 Phase 9 requirements against the isolated PostgreSQL test
database (`supplier_contract_control_test`) using role-separated `scc_app`
runtime connections and the hardened `0008` lifecycle functions.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.database import clear_rls_context, set_rls_org_context
from app.models.entities import (
    AssuranceRun,
    AuditLog,
    Contract,
    ContractVersion,
    Document,
    Supplier,
)
from app.seed import ORG_A_ID, ORG_B_ID
from tests.conftest import auth_headers

EMAIL_VP_A = "c.alvarez@apex-manufacturing.com"
EMAIL_LEAD_A = "d.chen@apex-manufacturing.com"
EMAIL_AUD_A = "m.klein@apex-manufacturing.com"
EMAIL_FIN_A = "r.sterling@apex-manufacturing.com"
EMAIL_ORG_A = "s.lindholm@apex-manufacturing.com"
EMAIL_VP_B = "e.vance@apex-aerospace.com"


@dataclass(frozen=True)
class SeededContractBundle:
    ctr_id: UUID
    v1_id: UUID
    doc_base_id: UUID
    doc_amd_id: UUID
    doc_bad_role_id: UUID


def _org_business_date(db: Session, org_id: UUID) -> date:
    set_rls_org_context(db, org_id)
    return db.execute(
        text(
            "SELECT (CURRENT_TIMESTAMP AT TIME ZONE COALESCE(NULLIF(default_timezone, ''), 'America/Chicago'))::date "
            "FROM public.organizations WHERE id = :org"
        ),
        {"org": org_id},
    ).scalar_one()


def _create_test_contract_and_docs(
    db: Session, *, contract_number: str = "VER-STEP2-01"
) -> SeededContractBundle:
    set_rls_org_context(db, ORG_A_ID)
    sup = db.execute(select(Supplier).where(Supplier.organization_id == ORG_A_ID)).scalars().first()
    assert sup is not None

    ctr = Contract(
        organization_id=ORG_A_ID,
        supplier_id=sup.id,
        contract_number=contract_number,
        title=f"Enterprise Tooling Agreement {contract_number}",
        contract_type="Master Supply Agreement",
        status="Active",
        currency="EUR",
        total_contract_value=Decimal("500000.0000"),
        effective_date=date(2026, 1, 1),
        expiration_date=None,
        payment_terms="Net 45",
        covered_plants=["Detroit Powertrain Plant"],
        price_schedule=[{"skuCode": "CNC-01", "contractedUnitPrice": "412.0000"}],
        sla_terms=[{"slaCode": "SLA-DEL", "target": "99.0%"}],
        summary="Evergreen Step 2 verification contract.",
    )
    db.add(ctr)
    db.flush()

    doc_base = Document(
        organization_id=ORG_A_ID,
        supplier_id=sup.id,
        contract_id=ctr.id,
        document_code=f"DOC-{contract_number}-BASE",
        file_name="base_signed.pdf",
        category="Contract",
        uploaded_by="Legal",
        document_role="EXECUTED_CONTRACT",
        sha256_digest="A" * 64,
        storage_key=f"org_a/{contract_number}_base.pdf",
    )
    doc_amd = Document(
        organization_id=ORG_A_ID,
        supplier_id=sup.id,
        contract_id=ctr.id,
        document_code=f"DOC-{contract_number}-AMD",
        file_name="amd_signed.pdf",
        category="Amendment",
        uploaded_by="Legal",
        document_role="EXECUTED_AMENDMENT",
        sha256_digest="B" * 64,
        storage_key=f"org_a/{contract_number}_amd.pdf",
    )
    doc_bad_role = Document(
        organization_id=ORG_A_ID,
        supplier_id=sup.id,
        contract_id=ctr.id,
        document_code=f"DOC-{contract_number}-NOTE",
        file_name="meeting_notes.pdf",
        category="Other",
        uploaded_by="Buyer",
        document_role="SUPPORTING_EVIDENCE",
        sha256_digest="C" * 64,
        storage_key=f"org_a/{contract_number}_notes.pdf",
    )
    db.add_all([doc_base, doc_amd, doc_bad_role])
    db.flush()

    v1 = ContractVersion(
        organization_id=ORG_A_ID,
        contract_id=ctr.id,
        sequence_number=1,
        version_number="v1.0",
        amendment_code="BASE",
        version_kind="BASE",
        version_status="EFFECTIVE",
        is_current=True,
        title="Executed Base Agreement",
        status="Executed Active",
        effective_from=date(2026, 1, 1),
        effective_to=None,
        commercial_delta=Decimal("0.0000"),
        currency="EUR",
        total_contract_value_snapshot=Decimal("500000.0000"),
        payment_terms_snapshot="Net 45",
        covered_plants_snapshot=["Detroit Powertrain Plant"],
        price_schedule_snapshot=[{"skuCode": "CNC-01", "contractedUnitPrice": "412.0000"}],
        sla_terms_snapshot=[{"slaCode": "SLA-DEL", "target": "99.0%"}],
        snapshot_provenance="SOURCE_VERIFIED",
        executed_document_id=doc_base.id,
        executed_at=datetime(2026, 1, 1, 8, 0, tzinfo=timezone.utc),
    )
    db.add(v1)
    db.flush()
    ctr.current_version_id = v1.id
    bundle = SeededContractBundle(
        ctr_id=ctr.id,
        v1_id=v1.id,
        doc_base_id=doc_base.id,
        doc_amd_id=doc_amd.id,
        doc_bad_role_id=doc_bad_role.id,
    )
    db.commit()
    return bundle


# ── 1-4, 21: RETRIEVAL, HISTORY, AMENDMENT WORKFLOW & DECIMAL/CURRENCY ───────


def test_01_version_retrieval_history_amendment_workflow_and_decimal_fidelity(
    client: TestClient, db_session: Session
):
    b = _create_test_contract_and_docs(db_session, contract_number="API-E2E-01")
    today_org = _org_business_date(db_session, ORG_A_ID)

    lead_hdrs = auth_headers(client, EMAIL_LEAD_A)
    vp_hdrs = auth_headers(client, EMAIL_VP_A)
    fin_hdrs = auth_headers(client, EMAIL_FIN_A)

    # 1. Current version & history retrieval (string decimals, nullable effectiveTo preserved)
    res_cur = client.get(f"/api/v1/contracts/{b.ctr_id}/versions/current", headers=lead_hdrs)
    assert res_cur.status_code == 200
    cur_data = res_cur.json()["data"]
    assert cur_data["id"] == str(b.v1_id)
    assert cur_data["sequenceNumber"] == 1
    assert cur_data["currency"] == "EUR"
    assert cur_data["totalContractValueSnapshot"] == "500000.0000"
    assert cur_data["commercialDelta"] == "0.0000"
    assert cur_data["effectiveTo"] is None
    assert isinstance(cur_data["totalContractValueSnapshot"], str)

    res_ver = client.get(f"/api/v1/contracts/{b.ctr_id}/versions/{b.v1_id}", headers=lead_hdrs)
    assert res_ver.status_code == 200
    assert res_ver.json()["data"]["versionNumber"] == "v1.0"

    # 2. Reject float inputs & unsupported currency at DTO boundary (422)
    bad_float = client.post(
        f"/api/v1/contracts/{b.ctr_id}/amendments",
        headers=lead_hdrs,
        json={
            "amendmentCode": "AMD-FLOAT",
            "proposedVersionNumber": "v2.0",
            "title": "Float Rejection Test",
            "effectiveFrom": today_org.isoformat(),
            "commercialDelta": 1250.75,
            "currency": "EUR",
        },
    )
    assert bad_float.status_code == 422

    bad_ccy = client.post(
        f"/api/v1/contracts/{b.ctr_id}/amendments",
        headers=lead_hdrs,
        json={
            "amendmentCode": "AMD-ZZZ",
            "proposedVersionNumber": "v2.0",
            "title": "Invalid Currency Test",
            "effectiveFrom": today_org.isoformat(),
            "commercialDelta": "1000.0000",
            "currency": "ZZZ",
        },
    )
    assert bad_ccy.status_code == 422

    # 3. Create amendment as Procurement Lead with Idempotency-Key + signed negative Decimal delta
    amd_payload = {
        "amendmentCode": "AMD-REBATE-02",
        "proposedVersionNumber": "v2.0",
        "amendmentKind": "AMENDMENT",
        "originType": "MANUAL_FALLBACK",
        "title": "Annual Volume Rebate Adjustment",
        "changeSummary": "Reduces contract ceiling by EUR 25,000.5000.",
        "targetBaseVersionId": str(b.v1_id),
        "effectiveFrom": today_org.isoformat(),
        "commercialDelta": "-25000.5000",
        "currency": "EUR",
        "modifiedClauses": [{"clauseRef": "§4.1", "change": "Rebate tier"}],
        "proposedTermsDelta": {
            "paymentTerms": "Net 60",
            "priceSchedule": [{"skuCode": "CNC-01", "contractedUnitPrice": "391.4000"}],
        },
        "submitImmediately": False,
    }
    idem_hdrs = {**lead_hdrs, "Idempotency-Key": f"amd-{uuid4()}"}
    res_create = client.post(f"/api/v1/contracts/{b.ctr_id}/amendments", headers=idem_hdrs, json=amd_payload)
    assert res_create.status_code == 201
    amd_data = res_create.json()["data"]
    amd_id = amd_data["id"]
    assert amd_data["amendmentState"] == "DRAFT"
    assert amd_data["commercialDelta"] == "-25000.5000"
    assert amd_data["currency"] == "EUR"

    # Idempotent replay returns identical result
    res_replay = client.post(f"/api/v1/contracts/{b.ctr_id}/amendments", headers=idem_hdrs, json=amd_payload)
    assert res_replay.status_code == 201
    assert res_replay.json()["data"]["id"] == amd_id

    # Idempotency conflict (different payload, same key) -> 409
    res_conflict = client.post(
        f"/api/v1/contracts/{b.ctr_id}/amendments",
        headers=idem_hdrs,
        json={**amd_payload, "commercialDelta": "-100.0000"},
    )
    assert res_conflict.status_code == 409
    assert res_conflict.json()["code"] == "IDEMPOTENCY_KEY_CONFLICT"

    # List & Get amendments
    assert len(client.get(f"/api/v1/contracts/{b.ctr_id}/amendments", headers=lead_hdrs).json()["data"]) == 1
    assert client.get(f"/api/v1/contracts/{b.ctr_id}/amendments/{amd_id}", headers=lead_hdrs).status_code == 200

    # Invalid state transition: DRAFT -> APPROVED skipped UNDER_REVIEW -> 409
    bad_trans = client.post(
        f"/api/v1/contracts/{b.ctr_id}/amendments/{amd_id}/transition",
        headers=vp_hdrs,
        json={"targetState": "APPROVED", "reason": "Skip review"},
    )
    assert bad_trans.status_code == 409
    assert bad_trans.json()["code"] == "INVALID_AMENDMENT_TRANSITION"

    # 4. Submit DRAFT -> UNDER_REVIEW (Lead), Approve UNDER_REVIEW -> APPROVED (VP), Execute (Finance Controller)
    sub_res = client.post(
        f"/api/v1/contracts/{b.ctr_id}/amendments/{amd_id}/transition",
        headers=lead_hdrs,
        json={"targetState": "UNDER_REVIEW", "reason": "Ready for commercial review"},
    )
    assert sub_res.status_code == 200
    assert sub_res.json()["data"]["amendmentState"] == "UNDER_REVIEW"

    appr_res = client.post(
        f"/api/v1/contracts/{b.ctr_id}/amendments/{amd_id}/transition",
        headers=vp_hdrs,
        json={"targetState": "APPROVED", "reason": "Approved by VP", "legalApprover": "M. Klein"},
    )
    assert appr_res.status_code == 200
    assert appr_res.json()["data"]["amendmentState"] == "APPROVED"

    exec_ts = datetime(2026, 6, 15, 14, 0, tzinfo=timezone.utc).isoformat()
    exec_res = client.post(
        f"/api/v1/contracts/{b.ctr_id}/amendments/{amd_id}/execute",
        headers=fin_hdrs,
        json={
            "executedDocumentId": str(b.doc_amd_id),
            "executedAt": exec_ts,
            "legalApprover": "M. Klein",
        },
    )
    assert exec_res.status_code == 200
    exec_body = exec_res.json()["data"]
    assert exec_body["amendment"]["amendmentState"] == "EFFECTIVE"
    assert exec_body["version"]["sequenceNumber"] == 2
    assert exec_body["version"]["versionStatus"] == "EFFECTIVE"
    assert exec_body["version"]["isCurrent"] is True
    assert exec_body["version"]["totalContractValueSnapshot"] == "474999.5000"
    assert exec_body["version"]["executedDocumentSha256"] == "b" * 64
    assert exec_body["version"]["paymentTermsSnapshot"] == "Net 60"

    # Verify history has V1 (SUPERSEDED, closed at today_org) and V2 (EFFECTIVE, isCurrent=True)
    hist = client.get(f"/api/v1/contracts/{b.ctr_id}/versions", headers=lead_hdrs).json()["data"]
    assert [h["sequenceNumber"] for h in hist] == [1, 2]
    assert hist[0]["versionStatus"] == "SUPERSEDED"
    assert hist[0]["isCurrent"] is False
    assert hist[0]["effectiveTo"] == today_org.isoformat()
    assert hist[0]["totalContractValueSnapshot"] == "500000.0000"
    assert hist[1]["versionStatus"] == "EFFECTIVE"
    assert hist[1]["isCurrent"] is True

    # Point-in-time resolution: yesterday -> V1, today -> V2
    res_prev = client.get(
        f"/api/v1/contracts/{b.ctr_id}/versions/resolve?referenceDate={(today_org - timedelta(days=1)).isoformat()}",
        headers=lead_hdrs,
    ).json()["data"]
    assert res_prev["resolutionStatus"] == "RESOLVED"
    assert res_prev["contractVersion"]["id"] == str(b.v1_id)

    res_now = client.get(
        f"/api/v1/contracts/{b.ctr_id}/versions/resolve?referenceDate={today_org.isoformat()}",
        headers=lead_hdrs,
    ).json()["data"]
    assert res_now["resolutionStatus"] == "RESOLVED"
    assert res_now["contractVersion"]["id"] == exec_body["version"]["id"]


# ── 5-9: JWT AUTH, RBAC, SOD, CROSS-TENANT & MISSING CONTEXT ────────────────


def test_02_auth_rbac_sod_cross_tenant_and_missing_context(
    client: TestClient, db_session: Session
):
    b = _create_test_contract_and_docs(db_session, contract_number="SEC-API-02")
    today_org = _org_business_date(db_session, ORG_A_ID)

    lead_hdrs = auth_headers(client, EMAIL_LEAD_A)
    aud_hdrs = auth_headers(client, EMAIL_AUD_A)
    fin_hdrs = auth_headers(client, EMAIL_FIN_A)
    vp_hdrs = auth_headers(client, EMAIL_VP_A)
    org_b_hdrs = auth_headers(client, EMAIL_VP_B)

    # 5. Unauthenticated request -> 401
    assert client.get(f"/api/v1/contracts/{b.ctr_id}/versions/current").status_code == 401
    assert client.post(f"/api/v1/contracts/{b.ctr_id}/versions/{b.v1_id}/terminate", json={}).status_code == 401

    # 6. RBAC rejections:
    assert (
        client.post(
            f"/api/v1/contracts/{b.ctr_id}/amendments",
            headers=aud_hdrs,
            json={
                "amendmentCode": "AMD-RBAC-AUD",
                "proposedVersionNumber": "v2.0",
                "title": "Blocked Auditor Creation",
                "effectiveFrom": today_org.isoformat(),
                "commercialDelta": "0",
                "currency": "EUR",
            },
        ).status_code
        == 403
    )

    vp_amd_res = client.post(
        f"/api/v1/contracts/{b.ctr_id}/amendments",
        headers=vp_hdrs,
        json={
            "amendmentCode": "AMD-SOD-SELF",
            "proposedVersionNumber": "v2.0",
            "title": "VP Self-Approval SoD Check",
            "effectiveFrom": today_org.isoformat(),
            "commercialDelta": "1000.0000",
            "currency": "EUR",
            "submitImmediately": True,
        },
    )
    assert vp_amd_res.status_code == 201
    vp_amd_id = vp_amd_res.json()["data"]["id"]

    # Procurement Lead lacks contract:review_amendment -> 403
    assert (
        client.post(
            f"/api/v1/contracts/{b.ctr_id}/amendments/{vp_amd_id}/transition",
            headers=lead_hdrs,
            json={"targetState": "APPROVED"},
        ).status_code
        == 403
    )

    # 7. Segregation of Duties: VP who submitted CANNOT approve or execute her own amendment -> 403 SOD_VIOLATION
    sod_appr = client.post(
        f"/api/v1/contracts/{b.ctr_id}/amendments/{vp_amd_id}/transition",
        headers=vp_hdrs,
        json={"targetState": "APPROVED"},
    )
    assert sod_appr.status_code == 403
    assert sod_appr.json()["code"] == "SOD_VIOLATION"

    # Finance Controller approves; VP (still submitter!) CANNOT execute -> 403 SOD_VIOLATION
    assert (
        client.post(
            f"/api/v1/contracts/{b.ctr_id}/amendments/{vp_amd_id}/transition",
            headers=fin_hdrs,
            json={"targetState": "APPROVED"},
        ).status_code
        == 200
    )
    sod_exec = client.post(
        f"/api/v1/contracts/{b.ctr_id}/amendments/{vp_amd_id}/execute",
        headers=vp_hdrs,
        json={
            "executedDocumentId": str(b.doc_amd_id),
            "executedAt": datetime.now(timezone.utc).isoformat(),
        },
    )
    assert sod_exec.status_code == 403
    assert sod_exec.json()["code"] == "SOD_VIOLATION"

    # Auditor lacks contract:verify_version -> 403
    assert (
        client.post(
            f"/api/v1/contracts/{b.ctr_id}/amendments/{vp_amd_id}/execute",
            headers=aud_hdrs,
            json={
                "executedDocumentId": str(b.doc_amd_id),
                "executedAt": datetime.now(timezone.utc).isoformat(),
            },
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/contracts/{b.ctr_id}/versions/{b.v1_id}/supersede",
            headers=aud_hdrs,
            json={"effectiveTo": today_org.isoformat()},
        ).status_code
        == 403
    )

    # 8. Cross-tenant access denial
    assert client.get(f"/api/v1/contracts/{b.ctr_id}/versions/current", headers=org_b_hdrs).status_code == 404
    assert (
        client.get(f"/api/v1/contracts/{b.ctr_id}/amendments/{vp_amd_id}", headers=org_b_hdrs).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/contracts/{b.ctr_id}/versions/{b.v1_id}/supersede",
            headers=org_b_hdrs,
            json={"effectiveTo": today_org.isoformat()},
        ).status_code
        == 404
    )
    xt_hdr = {**org_b_hdrs, "X-Target-Organization-Id": str(ORG_A_ID)}
    assert client.get(f"/api/v1/contracts/{b.ctr_id}/versions/current", headers=xt_hdr).status_code == 403

    # 9. Missing tenant context blocked at PostgreSQL boundary
    clear_rls_context(db_session)
    with pytest.raises(DBAPIError) as exc:
        db_session.execute(
            text("SELECT public.scc_supersede_contract_version(:org, :ctr, :ver, :d)"),
            {"org": ORG_A_ID, "ctr": b.ctr_id, "ver": b.v1_id, "d": today_org},
        )
    assert getattr(exc.value.orig, "sqlstate", None) == "42501"
    db_session.rollback()


# ── 10-18, 22: LIFECYCLE INVOCATIONS, DOC VALIDATION, ROLLBACK & CORRECTION ─


def test_03_lifecycle_operations_document_validation_and_rollback(
    client: TestClient, db_session: Session
):
    b = _create_test_contract_and_docs(db_session, contract_number="LIFE-API-03")
    today_org = _org_business_date(db_session, ORG_A_ID)
    future_date = today_org + timedelta(days=30)

    lead_hdrs = auth_headers(client, EMAIL_LEAD_A)
    vp_hdrs = auth_headers(client, EMAIL_VP_A)

    # Verify direct SQL UPDATE as scc_app remains denied
    set_rls_org_context(db_session, ORG_A_ID)
    with pytest.raises(DBAPIError) as exc:
        db_session.execute(
            text("UPDATE contract_versions SET version_status = 'TERMINATED', is_current = FALSE WHERE id = :id"),
            {"id": b.v1_id},
        )
    assert getattr(exc.value.orig, "sqlstate", None) == "42501"
    db_session.rollback()

    # Insert a SCHEDULED V2 without executed_document_id yet
    set_rls_org_context(db_session, ORG_A_ID)
    v2 = ContractVersion(
        organization_id=ORG_A_ID,
        contract_id=b.ctr_id,
        sequence_number=2,
        version_number="v2.0",
        amendment_code="AMD-SCHED",
        version_kind="AMENDMENT",
        version_status="SCHEDULED",
        is_current=False,
        supersedes_version_id=b.v1_id,
        title="Scheduled Future Amendment",
        status="Executed Active",
        effective_from=future_date,
        commercial_delta=Decimal("25000.0000"),
        currency="EUR",
        total_contract_value_snapshot=Decimal("525000.0000"),
        snapshot_provenance="SOURCE_VERIFIED",
    )
    db_session.add(v2)
    db_session.flush()
    v2_id = v2.id
    db_session.commit()

    # 12. Invalid document role attachment -> 409 INVALID_EXECUTED_DOCUMENT (no raw SQL exposed)
    bad_attach = client.post(
        f"/api/v1/contracts/{b.ctr_id}/versions/{v2_id}/attach-document",
        headers=vp_hdrs,
        json={"documentId": str(b.doc_bad_role_id), "executedAt": datetime.now(timezone.utc).isoformat()},
    )
    assert bad_attach.status_code == 409
    assert bad_attach.json()["code"] == "INVALID_EXECUTED_DOCUMENT"
    assert "pg_" not in bad_attach.json()["detail"].lower()
    assert "select " not in bad_attach.json()["detail"].lower()

    # 11. Valid executed document attachment -> populates sha256 & executedAt
    exec_ts = datetime(2026, 12, 17, 10, 0, tzinfo=timezone.utc)
    ok_attach = client.post(
        f"/api/v1/contracts/{b.ctr_id}/versions/{v2_id}/attach-document",
        headers=vp_hdrs,
        json={"documentId": str(b.doc_amd_id), "executedAt": exec_ts.isoformat()},
    )
    assert ok_attach.status_code == 200
    assert ok_attach.json()["data"]["executedDocumentId"] == str(b.doc_amd_id)
    assert ok_attach.json()["data"]["executedDocumentSha256"] == "b" * 64

    # Replacement after attachment -> 409 EXECUTED_DOCUMENT_IMMUTABLE
    dup_attach = client.post(
        f"/api/v1/contracts/{b.ctr_id}/versions/{v2_id}/attach-document",
        headers=vp_hdrs,
        json={"documentId": str(b.doc_amd_id), "executedAt": exec_ts.isoformat()},
    )
    assert dup_attach.status_code == 409
    assert dup_attach.json()["code"] == "EXECUTED_DOCUMENT_IMMUTABLE"

    # Activation rejected while V1 is open
    assert client.post(f"/api/v1/contracts/{b.ctr_id}/versions/{v2_id}/activate", headers=vp_hdrs).status_code == 409

    # 15. Supersede V1 at today_org -> current version cleared (no fake header fallback)
    sup_res = client.post(
        f"/api/v1/contracts/{b.ctr_id}/versions/{b.v1_id}/supersede",
        headers=vp_hdrs,
        json={"effectiveTo": today_org.isoformat(), "reason": "Scheduled transition boundary"},
    )
    assert sup_res.status_code == 200
    assert sup_res.json()["data"]["versionStatus"] == "SUPERSEDED"
    assert sup_res.json()["data"]["effectiveTo"] == today_org.isoformat()
    assert client.get(f"/api/v1/contracts/{b.ctr_id}/versions/current", headers=lead_hdrs).status_code == 404

    # Changing closed effective_to on V1 rejected -> 409
    reclose = client.post(
        f"/api/v1/contracts/{b.ctr_id}/versions/{b.v1_id}/supersede",
        headers=vp_hdrs,
        json={"effectiveTo": future_date.isoformat()},
    )
    assert reclose.status_code == 409

    # 14. Premature activation of V2 rejected -> 409 PREMATURE_ACTIVATION_REJECTED
    premature = client.post(
        f"/api/v1/contracts/{b.ctr_id}/versions/{v2_id}/activate",
        headers=vp_hdrs,
    )
    assert premature.status_code == 409
    assert premature.json()["code"] == "PREMATURE_ACTIVATION_REJECTED"

    # 16. Terminate SCHEDULED V2 -> TERMINATED [future_date, future_date), V1 untouched
    term_sched = client.post(
        f"/api/v1/contracts/{b.ctr_id}/versions/{v2_id}/terminate",
        headers=vp_hdrs,
        json={"reason": "Scheduled amendment cancelled before effective date"},
    )
    assert term_sched.status_code == 200
    assert term_sched.json()["data"]["versionStatus"] == "TERMINATED"
    assert term_sched.json()["data"]["effectiveTo"] == future_date.isoformat()

    # 18. Invalid lifecycle transition: TERMINATED -> EFFECTIVE rejected -> 409
    assert client.post(f"/api/v1/contracts/{b.ctr_id}/versions/{v2_id}/activate", headers=vp_hdrs).status_code == 409

    # 22. Rollback on failure: CORRECTION version with bad doc fails atomically -> NO orphan seq=3 row
    bad_corr = client.post(
        f"/api/v1/contracts/{b.ctr_id}/versions/correction",
        headers=vp_hdrs,
        json={
            "supersedesVersionId": str(b.v1_id),
            "versionNumber": "v3.0-corr",
            "amendmentCode": "CORR-FAIL",
            "title": "Should Roll Back Completely",
            "effectiveFrom": today_org.isoformat(),
            "currency": "EUR",
            "totalContractValueSnapshot": "500000.0000",
            "executedDocumentId": str(b.doc_bad_role_id),
            "executedAt": exec_ts.isoformat(),
        },
    )
    assert bad_corr.status_code == 409
    hist_after_fail = client.get(f"/api/v1/contracts/{b.ctr_id}/versions", headers=lead_hdrs).json()["data"]
    assert len(hist_after_fail) == 2

    # Valid CORRECTION version V3 at today_org succeeds, activates, and becomes current version
    ok_corr = client.post(
        f"/api/v1/contracts/{b.ctr_id}/versions/correction",
        headers=vp_hdrs,
        json={
            "supersedesVersionId": str(b.v1_id),
            "versionNumber": "v3.0-corr",
            "amendmentCode": "CORR-03",
            "title": "Restored Base Schedule Correction",
            "effectiveFrom": today_org.isoformat(),
            "currency": "EUR",
            "totalContractValueSnapshot": "500000.0000",
            "paymentTermsSnapshot": "Net 45",
            "priceScheduleSnapshot": [{"skuCode": "CNC-01", "contractedUnitPrice": "412.0000"}],
            "executedDocumentId": str(b.doc_amd_id),
            "executedAt": exec_ts.isoformat(),
            "reason": "Restores base rate schedule after V2 cancellation",
        },
    )
    assert ok_corr.status_code == 201
    v3_data = ok_corr.json()["data"]
    assert v3_data["sequenceNumber"] == 3
    assert v3_data["versionKind"] == "CORRECTION"
    assert v3_data["versionStatus"] == "EFFECTIVE"
    assert v3_data["isCurrent"] is True
    assert client.get(f"/api/v1/contracts/{b.ctr_id}/versions/current", headers=lead_hdrs).json()["data"]["id"] == v3_data["id"]

    # Point-in-time resolution: yesterday -> V1, today -> V3, pre-contract -> UNRESOLVED_GAP
    assert (
        client.get(
            f"/api/v1/contracts/{b.ctr_id}/versions/resolve?referenceDate={(today_org - timedelta(days=1)).isoformat()}",
            headers=lead_hdrs,
        ).json()["data"]["contractVersion"]["id"]
        == str(b.v1_id)
    )
    assert (
        client.get(
            f"/api/v1/contracts/{b.ctr_id}/versions/resolve?referenceDate={today_org.isoformat()}",
            headers=lead_hdrs,
        ).json()["data"]["contractVersion"]["id"]
        == v3_data["id"]
    )
    pre_start = client.get(
        f"/api/v1/contracts/{b.ctr_id}/versions/resolve?referenceDate=2025-12-31",
        headers=lead_hdrs,
    ).json()["data"]
    assert pre_start["resolutionStatus"] == "UNRESOLVED_GAP"
    assert pre_start["conditionCode"] == "COND-NO-CONTRACT-VERSION-FOR-DATE"
    assert pre_start["contractVersion"] is None

    # 17. Terminate EFFECTIVE V3 -> TERMINATED, /versions/current returns 404
    term_eff = client.post(
        f"/api/v1/contracts/{b.ctr_id}/versions/{v3_data['id']}/terminate",
        headers=vp_hdrs,
        json={"effectiveTo": (today_org + timedelta(days=1)).isoformat(), "reason": "Contract ended"},
    )
    assert term_eff.status_code == 200
    assert term_eff.json()["data"]["versionStatus"] == "TERMINATED"
    assert term_eff.json()["data"]["isCurrent"] is False
    assert client.get(f"/api/v1/contracts/{b.ctr_id}/versions/current", headers=lead_hdrs).status_code == 404


# ── 16b: WITHDRAW SCHEDULED AMENDMENT VIA STATE MACHINE ─────────────────────


def test_04_withdraw_scheduled_amendment_and_ai_review_gate(
    client: TestClient, db_session: Session
):
    b = _create_test_contract_and_docs(db_session, contract_number="WDR-API-04")
    today_org = _org_business_date(db_session, ORG_A_ID)
    future_t = today_org + timedelta(days=20)

    lead_hdrs = auth_headers(client, EMAIL_LEAD_A)
    vp_hdrs = auth_headers(client, EMAIL_VP_A)
    fin_hdrs = auth_headers(client, EMAIL_FIN_A)

    # AI-extracted amendment enters RECEIVED and CANNOT execute directly
    ai_res = client.post(
        f"/api/v1/contracts/{b.ctr_id}/amendments",
        headers=lead_hdrs,
        json={
            "amendmentCode": "AMD-AI-01",
            "proposedVersionNumber": "v2.0",
            "originType": "AI_EXTRACTED",
            "title": "AI Extracted Future Amendment",
            "effectiveFrom": future_t.isoformat(),
            "commercialDelta": "15000.0000",
            "currency": "EUR",
        },
    )
    assert ai_res.status_code == 201
    ai_id = ai_res.json()["data"]["id"]
    assert ai_res.json()["data"]["amendmentState"] == "RECEIVED"

    assert (
        client.post(
            f"/api/v1/contracts/{b.ctr_id}/amendments/{ai_id}/execute",
            headers=fin_hdrs,
            json={
                "executedDocumentId": str(b.doc_amd_id),
                "executedAt": datetime.now(timezone.utc).isoformat(),
            },
        ).status_code
        == 409
    )

    client.post(
        f"/api/v1/contracts/{b.ctr_id}/amendments/{ai_id}/transition",
        headers=lead_hdrs,
        json={"targetState": "UNDER_REVIEW"},
    )
    client.post(
        f"/api/v1/contracts/{b.ctr_id}/amendments/{ai_id}/transition",
        headers=vp_hdrs,
        json={"targetState": "APPROVED"},
    )
    exec_sched = client.post(
        f"/api/v1/contracts/{b.ctr_id}/amendments/{ai_id}/execute",
        headers=fin_hdrs,
        json={
            "executedDocumentId": str(b.doc_amd_id),
            "executedAt": datetime.now(timezone.utc).isoformat(),
        },
    )
    assert exec_sched.status_code == 200
    v2_sched_id = exec_sched.json()["data"]["version"]["id"]
    assert exec_sched.json()["data"]["amendment"]["amendmentState"] == "SCHEDULED"
    assert exec_sched.json()["data"]["version"]["versionStatus"] == "SCHEDULED"

    # Supersede V1 at future_t, then withdraw SCHEDULED amendment -> V2 TERMINATED [future_t, future_t)
    assert (
        client.post(
            f"/api/v1/contracts/{b.ctr_id}/versions/{b.v1_id}/supersede",
            headers=vp_hdrs,
            json={"effectiveTo": future_t.isoformat()},
        ).status_code
        == 200
    )
    wdr = client.post(
        f"/api/v1/contracts/{b.ctr_id}/amendments/{ai_id}/transition",
        headers=vp_hdrs,
        json={"targetState": "WITHDRAWN", "reason": "Withdrawn prior to effective boundary"},
    )
    assert wdr.status_code == 200
    assert wdr.json()["data"]["amendmentState"] == "WITHDRAWN"

    v2_after = client.get(f"/api/v1/contracts/{b.ctr_id}/versions/{v2_sched_id}", headers=lead_hdrs).json()["data"]
    assert v2_after["versionStatus"] == "TERMINATED"
    assert v2_after["effectiveTo"] == future_t.isoformat()
    v1_after = client.get(f"/api/v1/contracts/{b.ctr_id}/versions/{b.v1_id}", headers=lead_hdrs).json()["data"]
    assert v1_after["versionStatus"] == "SUPERSEDED"
    assert v1_after["effectiveTo"] == future_t.isoformat()


# ── 19-20, 23-24: AUDIT TRAIL, IMMUTABILITY, RUN PRESERVATION & LEGACY API ─


def test_05_audit_immutability_historical_runs_and_legacy_contracts_compat(
    client: TestClient, db_session: Session
):
    set_rls_org_context(db_session, ORG_A_ID)
    runs_before = db_session.execute(
        select(
            AssuranceRun.id,
            AssuranceRun.contract_version_id,
            AssuranceRun.evidence_fingerprint,
            AssuranceRun.summary,
        )
        .where(AssuranceRun.organization_id == ORG_A_ID)
        .order_by(AssuranceRun.id)
    ).fetchall()
    assert len(runs_before) >= 1

    b = _create_test_contract_and_docs(db_session, contract_number="COMPAT-API-05")
    today_org = _org_business_date(db_session, ORG_A_ID)
    lead_hdrs = auth_headers(client, EMAIL_LEAD_A)
    vp_hdrs = auth_headers(client, EMAIL_VP_A)

    # 24. Existing /api/v1/contracts and /api/v1/contracts/{id} still work cleanly
    list_res = client.get("/api/v1/contracts", headers=lead_hdrs)
    assert list_res.status_code == 200
    assert any(c["contractNumber"] == "COMPAT-API-05" for c in list_res.json()["data"])

    detail_res = client.get(f"/api/v1/contracts/{b.ctr_id}", headers=lead_hdrs)
    assert detail_res.status_code == 200
    assert detail_res.json()["data"]["daysUntilExpiration"] is None

    # Create + reject amendment + supersede failure to verify audit log capture
    bad_amd = client.post(
        f"/api/v1/contracts/{b.ctr_id}/amendments",
        headers=lead_hdrs,
        json={
            "amendmentCode": "AMD-AUDIT-01",
            "proposedVersionNumber": "v2.0",
            "title": "Audit Coverage Amendment",
            "effectiveFrom": today_org.isoformat(),
            "commercialDelta": "500.0000",
            "currency": "EUR",
            "submitImmediately": True,
        },
    ).json()["data"]

    client.post(
        f"/api/v1/contracts/{b.ctr_id}/amendments/{bad_amd['id']}/transition",
        headers=vp_hdrs,
        json={"targetState": "REJECTED", "reason": "Commercial pricing rejected"},
    )
    client.post(
        f"/api/v1/contracts/{b.ctr_id}/versions/{b.v1_id}/supersede",
        headers=vp_hdrs,
        json={"effectiveTo": "2025-12-01"},
    )

    # 19. Verify append-only audit logs captured all lifecycle & failure actions
    set_rls_org_context(db_session, ORG_A_ID)
    actions = {
        a.action
        for a in db_session.execute(
            select(AuditLog).where(
                AuditLog.organization_id == ORG_A_ID,
                AuditLog.module == "Contracts",
            )
        )
        .scalars()
        .all()
    }
    assert "AMENDMENT_SUBMITTED" in actions
    assert "AMENDMENT_REJECTED" in actions
    assert "CONTRACT_VERSION_SUPERSEDE_FAILED" in actions

    # 20. Audit log rows cannot be modified or deleted (PostgreSQL trigger)
    audit_row = db_session.execute(
        select(AuditLog).where(AuditLog.organization_id == ORG_A_ID, AuditLog.action == "AMENDMENT_SUBMITTED")
    ).scalars().first()
    assert audit_row is not None
    with pytest.raises(DBAPIError) as exc:
        db_session.execute(
            text("UPDATE audit_logs SET details = 'Tampered' WHERE id = :id"), {"id": audit_row.id}
        )
    assert getattr(exc.value.orig, "sqlstate", None) == "55000"
    db_session.rollback()

    # 23. Historical AssuranceRuns remain strictly unchanged
    set_rls_org_context(db_session, ORG_A_ID)
    runs_after = db_session.execute(
        select(
            AssuranceRun.id,
            AssuranceRun.contract_version_id,
            AssuranceRun.evidence_fingerprint,
            AssuranceRun.summary,
        )
        .where(AssuranceRun.organization_id == ORG_A_ID)
        .order_by(AssuranceRun.id)
    ).fetchall()
    assert runs_after == runs_before
