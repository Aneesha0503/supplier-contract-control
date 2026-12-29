"""Comprehensive automated verification for Phase 1, Task 2:
Four Independent Synthetic Enterprise Source Systems (ApexERP, ApexDMS, ApexQMS, ApexMail)
and Read-Only Source Systems Lab.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import inspect as sa_inspect

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from sources.apex_dms.app.main import create_app as create_dms_app  # noqa: E402
from sources.apex_dms.app.models import DmsAccessAuditLog, DmsContract  # noqa: E402
from sources.apex_dms.app.seed import seed_apex_dms  # noqa: E402
from sources.apex_erp.app.main import create_app as create_erp_app  # noqa: E402
from sources.apex_erp.app.models import ErpAccessAuditLog, ErpSupplier  # noqa: E402
from sources.apex_erp.app.seed import seed_apex_erp  # noqa: E402
from sources.apex_mail.app.main import create_app as create_mail_app  # noqa: E402
from sources.apex_mail.app.models import MailAccessAuditLog  # noqa: E402
from sources.apex_mail.app.seed import seed_apex_mail  # noqa: E402
from sources.apex_qms.app.main import create_app as create_qms_app  # noqa: E402
from sources.apex_qms.app.models import QmsAccessAuditLog  # noqa: E402
from sources.apex_qms.app.seed import seed_apex_qms  # noqa: E402
from sources.lab.app.main import create_lab_app  # noqa: E402
from sources.shared.config import SourceSettings  # noqa: E402
from sources.shared.storage import resolve_safe_file  # noqa: E402

DATASET_ROOT = REPO_ROOT / "data" / "manufacturing_demo"
TENANT_ID = "org-helios-mfg-001"


@pytest.fixture(scope="module")
def provider_suite(tmp_path_factory: pytest.TempPathFactory) -> dict:
    db_dir = tmp_path_factory.mktemp("isolated_source_dbs")
    manifest = json.loads((DATASET_ROOT / "scenario_manifest.json").read_text(encoding="utf-8"))

    erp_cfg = SourceSettings(
        source_system_code="APEX_ERP",
        service_name="ApexERP Test Provider",
        database_url=f"sqlite:///{(db_dir / 'apex_erp.db').as_posix()}",
        api_key="test-key-erp-only",
        allowed_tenants=frozenset({TENANT_ID}),
        dataset_root=DATASET_ROOT,
        files_root=DATASET_ROOT / "apex_erp",
    )
    dms_cfg = SourceSettings(
        source_system_code="APEX_DMS",
        service_name="ApexDMS Test Provider",
        database_url=f"sqlite:///{(db_dir / 'apex_dms.db').as_posix()}",
        api_key="test-key-dms-only",
        allowed_tenants=frozenset({TENANT_ID}),
        dataset_root=DATASET_ROOT,
        files_root=DATASET_ROOT / "apex_dms",
    )
    qms_cfg = SourceSettings(
        source_system_code="APEX_QMS",
        service_name="ApexQMS Test Provider",
        database_url=f"sqlite:///{(db_dir / 'apex_qms.db').as_posix()}",
        api_key="test-key-qms-only",
        allowed_tenants=frozenset({TENANT_ID}),
        dataset_root=DATASET_ROOT,
        files_root=DATASET_ROOT / "apex_qms",
    )
    mail_cfg = SourceSettings(
        source_system_code="APEX_MAIL",
        service_name="ApexMail Test Provider",
        database_url=f"sqlite:///{(db_dir / 'apex_mail.db').as_posix()}",
        api_key="test-key-mail-only",
        allowed_tenants=frozenset({TENANT_ID}),
        dataset_root=DATASET_ROOT,
        files_root=DATASET_ROOT / "apex_mail",
    )

    erp_app = create_erp_app(erp_cfg)
    dms_app = create_dms_app(dms_cfg)
    qms_app = create_qms_app(qms_cfg)
    mail_app = create_mail_app(mail_cfg)

    # First seed
    s1 = {
        "erp": seed_apex_erp(erp_app.state.db_handle, DATASET_ROOT),
        "dms": seed_apex_dms(dms_app.state.db_handle, DATASET_ROOT),
        "qms": seed_apex_qms(qms_app.state.db_handle, DATASET_ROOT),
        "mail": seed_apex_mail(mail_app.state.db_handle, DATASET_ROOT),
    }
    # Second seed (idempotency check)
    s2 = {
        "erp": seed_apex_erp(erp_app.state.db_handle, DATASET_ROOT),
        "dms": seed_apex_dms(dms_app.state.db_handle, DATASET_ROOT),
        "qms": seed_apex_qms(qms_app.state.db_handle, DATASET_ROOT),
        "mail": seed_apex_mail(mail_app.state.db_handle, DATASET_ROOT),
    }

    return {
        "manifest": manifest,
        "seed1": s1,
        "seed2": s2,
        "erp": {"app": erp_app, "client": TestClient(erp_app), "headers": {"X-API-Key": erp_cfg.api_key, "X-Tenant-ID": TENANT_ID}},
        "dms": {"app": dms_app, "client": TestClient(dms_app), "headers": {"X-API-Key": dms_cfg.api_key, "X-Tenant-ID": TENANT_ID}},
        "qms": {"app": qms_app, "client": TestClient(qms_app), "headers": {"X-API-Key": qms_cfg.api_key, "X-Tenant-ID": TENANT_ID}},
        "mail": {"app": mail_app, "client": TestClient(mail_app), "headers": {"X-API-Key": mail_cfg.api_key, "X-Tenant-ID": TENANT_ID}},
    }


def test_01_all_four_apps_start_and_connect_only_to_own_db(provider_suite: dict) -> None:
    expected_tables = {
        "erp": {"erp_suppliers", "erp_purchase_orders", "erp_goods_receipts", "erp_invoices", "erp_payments", "erp_documents"},
        "dms": {"dms_contracts", "dms_amendments", "dms_contract_versions", "dms_documents"},
        "qms": {"qms_inspections", "qms_defects", "qms_ncrs", "qms_capas", "qms_certificates", "qms_documents"},
        "mail": {"mail_threads", "mail_messages", "mail_attachments"},
    }
    seen_urls: set[str] = set()
    for key, req_tables in expected_tables.items():
        p = provider_suite[key]
        res = p["client"].get("/health")
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "ok" and body["databaseConnected"] is True

        # OpenAPI docs available independently
        assert p["client"].get("/openapi.json").status_code == 200

        # Distinct DB URL and strictly isolated schema (no cross-system tables)
        db_url = p["app"].state.db_handle.database_url
        assert db_url not in seen_urls
        seen_urls.add(db_url)
        actual_tables = set(sa_inspect(p["app"].state.db_handle.engine).get_table_names())
        assert req_tables.issubset(actual_tables)
        for other_key, other_tables in expected_tables.items():
            if other_key != key:
                assert actual_tables.isdisjoint(other_tables), f"{key} DB unexpectedly contains {other_key} tables!"


def test_02_idempotent_seeding_and_exact_manifest_counts(provider_suite: dict) -> None:
    manifest = provider_suite["manifest"]
    for key in ("erp", "dms", "qms", "mail"):
        assert provider_suite["seed1"][key]["counts"] == provider_suite["seed2"][key]["counts"]

    rec_counts = manifest["record_counts_by_source"]
    assert provider_suite["seed1"]["erp"]["counts"]["suppliers"] == rec_counts["APEX_ERP"]["suppliers"]
    assert provider_suite["seed1"]["erp"]["counts"]["purchase_orders"] == rec_counts["APEX_ERP"]["purchase_orders"]
    assert provider_suite["seed1"]["erp"]["counts"]["goods_receipts"] == rec_counts["APEX_ERP"]["goods_receipts"]
    assert provider_suite["seed1"]["erp"]["counts"]["invoices_and_notes"] == (
        rec_counts["APEX_ERP"]["invoices"] + rec_counts["APEX_ERP"]["credit_debit_notes"]
    )
    assert provider_suite["seed1"]["erp"]["counts"]["payments"] == rec_counts["APEX_ERP"]["payments"]

    assert provider_suite["seed1"]["dms"]["counts"]["contracts"] == rec_counts["APEX_DMS"]["contracts"]
    assert provider_suite["seed1"]["dms"]["counts"]["amendments"] == rec_counts["APEX_DMS"]["amendments"]
    assert provider_suite["seed1"]["dms"]["counts"]["contract_versions"] == rec_counts["APEX_DMS"]["contract_versions"]
    assert provider_suite["seed1"]["dms"]["counts"]["documents"] == rec_counts["APEX_DMS"]["documents"]

    assert provider_suite["seed1"]["qms"]["counts"]["inspections"] == rec_counts["APEX_QMS"]["inspections"]
    assert provider_suite["seed1"]["qms"]["counts"]["defects"] == rec_counts["APEX_QMS"]["defects"]
    assert provider_suite["seed1"]["qms"]["counts"]["ncrs"] == rec_counts["APEX_QMS"]["ncrs"]
    assert provider_suite["seed1"]["qms"]["counts"]["capas"] == rec_counts["APEX_QMS"]["capas"]
    assert provider_suite["seed1"]["qms"]["counts"]["certificates"] == rec_counts["APEX_QMS"]["quality_certificates"]

    assert provider_suite["seed1"]["mail"]["counts"]["threads"] == rec_counts["APEX_MAIL"]["threads"]
    assert provider_suite["seed1"]["mail"]["counts"]["messages"] == rec_counts["APEX_MAIL"]["messages"]
    assert provider_suite["seed1"]["mail"]["counts"]["attachments"] == rec_counts["APEX_MAIL"]["attachments"]


def test_03_cross_system_identifiers_pagination_and_filtering(provider_suite: dict) -> None:
    erp = provider_suite["erp"]
    dms = provider_suite["dms"]
    qms = provider_suite["qms"]
    mail = provider_suite["mail"]

    # Pagination test on ERP POs
    page1 = erp["client"].get("/api/v1/purchase-orders?limit=5&offset=0", headers=erp["headers"]).json()
    page2 = erp["client"].get("/api/v1/purchase-orders?limit=5&offset=5", headers=erp["headers"]).json()
    assert len(page1["data"]) == 5 and page1["pagination"]["hasMore"] is True
    assert len(page2["data"]) == 5 and page2["pagination"]["total"] == 11

    # Filter by supplier_code & cross-system trace on SUP-1001 / PO-2026-1002
    sup = erp["client"].get("/api/v1/suppliers/SUP-1001", headers=erp["headers"]).json()["data"]
    po = erp["client"].get("/api/v1/purchase-orders/PO-2026-1002", headers=erp["headers"]).json()["data"]
    ctr = dms["client"].get(f"/api/v1/contracts/{po['contractNumber']}", headers=dms["headers"]).json()["data"]
    vers = dms["client"].get("/api/v1/contracts/CTR-2025-1002/versions", headers=dms["headers"]).json()["data"]
    ins = qms["client"].get("/api/v1/inspections?po_number=PO-2026-1002", headers=qms["headers"]).json()["data"]
    thr = mail["client"].get("/api/v1/threads?po_number=PO-2026-1002", headers=mail["headers"]).json()["data"]

    assert sup["supplierCode"] == po["supplierCode"] == ctr["supplierCode"] == "SUP-1001"
    assert len(vers) == 2  # v1.0 SUPERSEDED + v2.0 EFFECTIVE
    assert len(ins) == 1 and ins[0]["acceptedQty"] == "560.0000" and ins[0]["rejectedQty"] == "40.0000"
    assert len(thr) == 1 and thr[0]["threadId"] == "THR-2026-002"

    # Credit & Debit note filtering
    notes = erp["client"].get("/api/v1/invoices?document_type=CREDIT_NOTE", headers=erp["headers"]).json()["data"]
    assert len(notes) == 1 and notes[0]["invoiceNumber"] == "CRN-2026-001"


def test_04_authenticated_file_downloads_checksums_and_path_traversal(provider_suite: dict) -> None:
    manifest_by_name = {f["file_name"]: f["sha256"] for f in provider_suite["manifest"]["files"]}

    # 1. ApexDMS PDF & DOCX download checksum match
    dms = provider_suite["dms"]
    docs = dms["client"].get("/api/v1/documents", headers=dms["headers"]).json()["data"]
    for doc in docs[:3]:
        dl = dms["client"].get(doc["downloadPath"], headers=dms["headers"])
        assert dl.status_code == 200
        actual = hashlib.sha256(dl.content).hexdigest()
        assert actual == doc["sha256"] == manifest_by_name[doc["fileName"]]
        assert dl.headers["X-Content-SHA256"] == actual

    # 2. ApexERP XLSX download checksum match
    erp = provider_suite["erp"]
    erp_xlsx = erp["client"].get("/api/v1/documents?file_format=XLSX", headers=erp["headers"]).json()["data"][0]
    dl_erp = erp["client"].get(erp_xlsx["downloadPath"], headers=erp["headers"])
    assert dl_erp.status_code == 200
    assert hashlib.sha256(dl_erp.content).hexdigest() == erp_xlsx["sha256"]

    # 3. ApexQMS PDF download checksum match
    qms = provider_suite["qms"]
    qms_pdf = qms["client"].get("/api/v1/documents?file_format=PDF", headers=qms["headers"]).json()["data"][0]
    dl_qms = qms["client"].get(qms_pdf["downloadPath"], headers=qms["headers"])
    assert dl_qms.status_code == 200
    assert hashlib.sha256(dl_qms.content).hexdigest() == qms_pdf["sha256"]

    # 4. ApexMail EML & PDF Attachment download checksum match
    mail = provider_suite["mail"]
    atts = mail["client"].get("/api/v1/attachments", headers=mail["headers"]).json()["data"]
    assert len(atts) == 5
    dl_att = mail["client"].get(atts[0]["downloadPath"], headers=mail["headers"])
    assert dl_att.status_code == 200
    assert hashlib.sha256(dl_att.content).hexdigest() == atts[0]["sha256"]

    msg = mail["client"].get("/api/v1/messages/THR-2026-001-M01", headers=mail["headers"]).json()["data"]
    dl_eml = mail["client"].get(msg["emlDownloadPath"], headers=mail["headers"])
    assert dl_eml.status_code == 200
    assert hashlib.sha256(dl_eml.content).hexdigest() == msg["emlSha256"]

    # 5. Missing file returns 404; path traversal strictly rejected
    assert dms["client"].get("/api/v1/documents/NON-EXISTENT/download", headers=dms["headers"]).status_code == 404
    for bad_path in ("../scenario_manifest.json", "../../backend/app/main.py", "/etc/passwd", "C:/Windows/win.ini", "doc\x00.pdf"):
        with pytest.raises(HTTPException) as exc:
            resolve_safe_file(DATASET_ROOT / "apex_dms", bad_path)
        assert exc.value.status_code in (400, 403)


def test_05_auth_tenant_isolation_and_audit_logging(provider_suite: dict) -> None:
    erp = provider_suite["erp"]
    dms = provider_suite["dms"]

    # Missing API key -> 401
    assert erp["client"].get("/api/v1/suppliers", headers={"X-Tenant-ID": TENANT_ID}).status_code == 401
    # Cross-system API key (DMS key sent to ERP) -> 401
    assert erp["client"].get("/api/v1/suppliers", headers={"X-API-Key": dms["headers"]["X-API-Key"], "X-Tenant-ID": TENANT_ID}).status_code == 401
    # Missing X-Tenant-ID -> 400
    assert erp["client"].get("/api/v1/suppliers", headers={"X-API-Key": erp["headers"]["X-API-Key"]}).status_code == 400
    # Unauthorized tenant -> 403
    assert erp["client"].get("/api/v1/suppliers", headers={"X-API-Key": erp["headers"]["X-API-Key"], "X-Tenant-ID": "org-other-tenant"}).status_code == 403

    # Verify audit logs captured authorized reads in each independent DB
    for key, audit_cls in [
        ("erp", ErpAccessAuditLog),
        ("dms", DmsAccessAuditLog),
        ("qms", QmsAccessAuditLog),
        ("mail", MailAccessAuditLog),
    ]:
        with provider_suite[key]["app"].state.db_handle.session_factory() as db:
            assert db.query(audit_cls).count() >= 1

    # Insert a synthetic second-tenant row in ERP DB directly and confirm TENANT_ID cannot see it
    with erp["app"].state.db_handle.session_factory() as db:
        db.add(
            ErpSupplier(
                source_record_id="other-tenant-sup-1",
                tenant_id="org-other-tenant",
                scenario_id="SCN-OTHER",
                supplier_code="SUP-9999",
                legal_name="Isolated Other Tenant Supplier",
                tax_id="XX-000",
                duns_number="00-000-0000",
                country="US",
                address="Hidden",
                primary_contact_name="Hidden",
                primary_contact_email="h@other.example",
                payment_terms="NET-30",
                default_currency="USD",
                assigned_plant_code="PLT-99",
                status="ACTIVE",
                record_version="1.0",
                created_at="2026-01-01T00:00:00Z",
                updated_at="2026-01-01T00:00:00Z",
                related_refs={},
            )
        )
        db.commit()
    assert erp["client"].get("/api/v1/suppliers/SUP-9999", headers=erp["headers"]).status_code == 404
    listed = erp["client"].get("/api/v1/suppliers", headers=erp["headers"]).json()["data"]
    assert all(s["supplierCode"] != "SUP-9999" for s in listed)


def test_06_incremental_sync_feeds_return_stable_events_and_cursors(provider_suite: dict) -> None:
    for key in ("erp", "dms", "qms", "mail"):
        p = provider_suite[key]
        r1 = p["client"].get("/api/v1/sync/events?limit=5", headers=p["headers"])
        assert r1.status_code == 200
        b1 = r1.json()
        assert len(b1["data"]) == 5
        assert b1["sync"]["mode"] == "READ_ONLY_INCREMENTAL_FEED"
        next_cursor = b1["sync"]["nextCursor"]
        assert isinstance(next_cursor, int) and next_cursor > 0

        r2 = p["client"].get(f"/api/v1/sync/events?limit=5&cursor={next_cursor}", headers=p["headers"])
        assert r2.status_code == 200
        b2 = r2.json()
        ids1 = {e["eventId"] for e in b1["data"]}
        ids2 = {e["eventId"] for e in b2["data"]}
        assert ids1.isdisjoint(ids2)


def test_07_source_systems_lab_is_strictly_read_only() -> None:
    lab_client = TestClient(create_lab_app())
    assert lab_client.get("/health").json()["readOnly"] is True
    html_res = lab_client.get("/")
    assert html_res.status_code == 200
    assert "SCC Source Systems Lab (Read-Only)" in html_res.text
    assert "<form" not in html_res.text.lower()
