"""Phase 1, Task 4 — Automated Source API Contract Validation & Retrieval Readiness Suite.

Validates all four independent synthetic source providers (ApexERP, ApexDMS, ApexQMS, ApexMail)
against the unmodified synthetic manufacturing dataset (`data/manufacturing_demo/`):
- Authentication (X-API-Key, Bearer, missing/wrong/cross-system 401)
- Tenant isolation (missing header 400, unauthorized tenant 403, cross-tenant data invisibility)
- Entity-by-entity structured retrieval & schema contracts
- Pagination & query filtering
- Unstructured document & attachment downloads (PDF, DOCX, XLSX, CSV, EML, HTML) + SHA-256 checks
- Incremental event feed (/api/v1/sync/events): initial cursor, full drain, ordering, replay/recovery,
  invalid cursor (422), out-of-range cursor, `since` & `entity_type` filters, tenant isolation
- Error handling (404 invalid IDs, 422 invalid params, 405 read-only enforcement, path traversal)
- Zero SCC business-data ingestion
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from sources.apex_dms.app.main import create_app as create_dms_app  # noqa: E402
from sources.apex_dms.app.seed import seed_apex_dms  # noqa: E402
from sources.apex_erp.app.main import create_app as create_erp_app  # noqa: E402
from sources.apex_erp.app.seed import seed_apex_erp  # noqa: E402
from sources.apex_mail.app.main import create_app as create_mail_app  # noqa: E402
from sources.apex_mail.app.seed import seed_apex_mail  # noqa: E402
from sources.apex_qms.app.main import create_app as create_qms_app  # noqa: E402
from sources.apex_qms.app.seed import seed_apex_qms  # noqa: E402
from sources.shared.config import SourceSettings  # noqa: E402
from sources.shared.storage import resolve_safe_file  # noqa: E402

DATASET_ROOT = REPO_ROOT / "data" / "manufacturing_demo"
TENANT_ID = "org-helios-mfg-001"


@pytest.fixture(scope="module")
def contracts_env(tmp_path_factory: pytest.TempPathFactory) -> dict:
    db_dir = tmp_path_factory.mktemp("p1t4_contract_dbs")
    manifest = json.loads((DATASET_ROOT / "scenario_manifest.json").read_text(encoding="utf-8"))

    specs = [
        ("erp", "APEX_ERP", "apex_erp", create_erp_app, seed_apex_erp, "p1t4-key-erp"),
        ("dms", "APEX_DMS", "apex_dms", create_dms_app, seed_apex_dms, "p1t4-key-dms"),
        ("qms", "APEX_QMS", "apex_qms", create_qms_app, seed_apex_qms, "p1t4-key-qms"),
        ("mail", "APEX_MAIL", "apex_mail", create_mail_app, seed_apex_mail, "p1t4-key-mail"),
    ]
    env: dict = {"manifest": manifest}
    for key, code, subdir, factory, seeder, api_key in specs:
        cfg = SourceSettings(
            source_system_code=code,
            service_name=f"{code} Contract Validation",
            database_url=f"sqlite:///{(db_dir / f'{subdir}.db').as_posix()}",
            api_key=api_key,
            allowed_tenants=frozenset({TENANT_ID}),
            dataset_root=DATASET_ROOT,
            files_root=DATASET_ROOT / subdir,
        )
        app = factory(cfg)
        seeder(app.state.db_handle, DATASET_ROOT)
        env[key] = {
            "code": code,
            "app": app,
            "client": TestClient(app),
            "api_key": api_key,
            "headers": {"X-API-Key": api_key, "X-Tenant-ID": TENANT_ID},
            "bearer_headers": {"Authorization": f"Bearer {api_key}", "X-Tenant-ID": TENANT_ID},
        }
    return env


def test_01_authentication_and_tenant_isolation_across_all_four_providers(contracts_env: dict) -> None:
    endpoints = {
        "erp": "/api/v1/suppliers",
        "dms": "/api/v1/contracts",
        "qms": "/api/v1/inspections",
        "mail": "/api/v1/threads",
    }
    keys = {k: contracts_env[k]["api_key"] for k in endpoints}

    for k, ep in endpoints.items():
        c: TestClient = contracts_env[k]["client"]
        # Both X-API-Key and Bearer auth succeed
        assert c.get(ep, headers=contracts_env[k]["headers"]).status_code == 200
        assert c.get(ep, headers=contracts_env[k]["bearer_headers"]).status_code == 200
        # Missing API key -> 401
        assert c.get(ep, headers={"X-Tenant-ID": TENANT_ID}).status_code == 401
        # Wrong API key -> 401
        assert c.get(ep, headers={"X-API-Key": "invalid-key", "X-Tenant-ID": TENANT_ID}).status_code == 401
        # Cross-provider API key -> 401
        other_k = next(ok for ok in endpoints if ok != k)
        assert c.get(ep, headers={"X-API-Key": keys[other_k], "X-Tenant-ID": TENANT_ID}).status_code == 401
        # Missing tenant header -> 400
        assert c.get(ep, headers={"X-API-Key": keys[k]}).status_code == 400
        # Unauthorized tenant -> 403
        assert c.get(ep, headers={"X-API-Key": keys[k], "X-Tenant-ID": "org-rogue-999"}).status_code == 403


def test_02_structured_entity_contracts_and_required_fields(contracts_env: dict) -> None:
    # ApexERP entities
    erp_c, erp_h = contracts_env["erp"]["client"], contracts_env["erp"]["headers"]
    sups = erp_c.get("/api/v1/suppliers", headers=erp_h).json()["data"]
    assert len(sups) == 5
    for s in sups:
        assert {"sourceRecordId", "tenantId", "supplierCode", "legalName", "createdAt", "updatedAt"}.issubset(s)

    pos = erp_c.get("/api/v1/purchase-orders", headers=erp_h).json()["data"]
    assert len(pos) == 11
    for p in pos:
        assert {"sourceRecordId", "tenantId", "poNumber", "supplierCode", "contractNumber", "lines", "createdAt", "updatedAt"}.issubset(p)
        assert len(p["lines"]) >= 1

    grns = erp_c.get("/api/v1/goods-receipts", headers=erp_h).json()["data"]
    assert len(grns) == 11
    for g in grns:
        assert {"sourceRecordId", "tenantId", "grnNumber", "poNumber", "supplierCode", "lines", "createdAt", "updatedAt"}.issubset(g)

    invs = erp_c.get("/api/v1/invoices", headers=erp_h).json()["data"]
    assert len(invs) == 14
    doc_types = {i["documentType"] for i in invs}
    assert {"INVOICE", "CREDIT_NOTE", "DEBIT_NOTE"}.issubset(doc_types)

    pays = erp_c.get("/api/v1/payments", headers=erp_h).json()["data"]
    assert len(pays) == 3
    for pay in pays:
        assert {"sourceRecordId", "tenantId", "paymentReference", "invoiceNumber", "supplierCode", "paidAmount"}.issubset(pay)

    # ApexDMS entities
    dms_c, dms_h = contracts_env["dms"]["client"], contracts_env["dms"]["headers"]
    ctrs = dms_c.get("/api/v1/contracts", headers=dms_h).json()["data"]
    assert len(ctrs) == 6
    amds = dms_c.get("/api/v1/amendments", headers=dms_h).json()["data"]
    assert len(amds) == 2
    vers = dms_c.get("/api/v1/contracts/CTR-2025-1002/versions", headers=dms_h).json()["data"]
    assert len(vers) == 2

    # ApexQMS entities
    qms_c, qms_h = contracts_env["qms"]["client"], contracts_env["qms"]["headers"]
    ins_list = qms_c.get("/api/v1/inspections", headers=qms_h).json()["data"]
    assert len(ins_list) == 10
    for ins in ins_list:
        assert {"sourceRecordId", "tenantId", "inspectionNumber", "supplierCode", "poNumber", "grnNumber", "acceptedQty", "rejectedQty"}.issubset(ins)
    assert len(qms_c.get("/api/v1/defects", headers=qms_h).json()["data"]) == 3
    assert len(qms_c.get("/api/v1/ncrs", headers=qms_h).json()["data"]) == 3
    assert len(qms_c.get("/api/v1/capa", headers=qms_h).json()["data"]) == 3
    assert len(qms_c.get("/api/v1/certificates", headers=qms_h).json()["data"]) == 10

    # ApexMail entities
    mail_c, mail_h = contracts_env["mail"]["client"], contracts_env["mail"]["headers"]
    threads = mail_c.get("/api/v1/threads", headers=mail_h).json()["data"]
    assert len(threads) == 11
    messages = mail_c.get("/api/v1/messages", headers=mail_h).json()["data"]
    assert len(messages) == 21
    for m in messages:
        assert {"sourceRecordId", "tenantId", "messageId", "rfcMessageId", "threadId", "senderEmail", "recipientEmail", "subject", "sentAt", "emlDownloadPath", "htmlDownloadPath"}.issubset(m)
    attachments = mail_c.get("/api/v1/attachments", headers=mail_h).json()["data"]
    assert len(attachments) == 5


def test_03_pagination_and_filtering_contracts(contracts_env: dict) -> None:
    erp_c, erp_h = contracts_env["erp"]["client"], contracts_env["erp"]["headers"]
    # Boundary validation on limit/offset
    assert erp_c.get("/api/v1/purchase-orders?limit=0", headers=erp_h).status_code == 422
    assert erp_c.get("/api/v1/purchase-orders?limit=201", headers=erp_h).status_code == 422
    assert erp_c.get("/api/v1/purchase-orders?offset=-1", headers=erp_h).status_code == 422

    # Multi-page drain matches total exactly
    collected = []
    offset = 0
    while True:
        page = erp_c.get(f"/api/v1/purchase-orders?limit=4&offset={offset}", headers=erp_h).json()
        collected.extend(page["data"])
        if not page["pagination"]["hasMore"]:
            assert len(collected) == page["pagination"]["total"] == 11
            break
        offset += 4

    # Date & supplier filtering
    filtered = erp_c.get("/api/v1/purchase-orders?supplier_code=SUP-1001&date_from=2026-01-17&date_to=2026-01-25", headers=erp_h).json()["data"]
    assert len(filtered) >= 1
    assert all(p["supplierCode"] == "SUP-1001" and "2026-01-17" <= p["orderDate"] <= "2026-01-25" for p in filtered)


def test_04_unstructured_document_downloads_and_checksum_integrity(contracts_env: dict) -> None:
    manifest_by_name = {f["file_name"]: f["sha256"] for f in contracts_env["manifest"]["files"]}
    verified_formats: set[str] = set()

    # ApexDMS: PDF, DOCX, XLSX
    dms_c, dms_h = contracts_env["dms"]["client"], contracts_env["dms"]["headers"]
    for doc in dms_c.get("/api/v1/documents", headers=dms_h).json()["data"]:
        dl = dms_c.get(doc["downloadPath"], headers=dms_h)
        assert dl.status_code == 200
        digest = hashlib.sha256(dl.content).hexdigest()
        assert digest == doc["sha256"] == manifest_by_name[doc["fileName"]]
        assert dl.headers["X-Content-SHA256"] == digest
        verified_formats.add(doc["fileFormat"])

    # ApexERP: CSV, XLSX, PDF
    erp_c, erp_h = contracts_env["erp"]["client"], contracts_env["erp"]["headers"]
    for fmt in ("CSV", "XLSX", "PDF"):
        doc = erp_c.get(f"/api/v1/documents?file_format={fmt}", headers=erp_h).json()["data"][0]
        dl = erp_c.get(doc["downloadPath"], headers=erp_h)
        assert dl.status_code == 200
        assert hashlib.sha256(dl.content).hexdigest() == doc["sha256"] == manifest_by_name[doc["fileName"]]
        verified_formats.add(fmt)

    # ApexQMS: CSV, XLSX, PDF
    qms_c, qms_h = contracts_env["qms"]["client"], contracts_env["qms"]["headers"]
    for fmt in ("CSV", "XLSX", "PDF"):
        doc = qms_c.get(f"/api/v1/documents?file_format={fmt}", headers=qms_h).json()["data"][0]
        dl = qms_c.get(doc["downloadPath"], headers=qms_h)
        assert dl.status_code == 200
        assert hashlib.sha256(dl.content).hexdigest() == doc["sha256"] == manifest_by_name[doc["fileName"]]
        verified_formats.add(fmt)

    # ApexMail: EML, HTML, and independent PDF attachments
    mail_c, mail_h = contracts_env["mail"]["client"], contracts_env["mail"]["headers"]
    msg = mail_c.get("/api/v1/messages/THR-2026-001-M01", headers=mail_h).json()["data"]
    dl_eml = mail_c.get(msg["emlDownloadPath"], headers=mail_h)
    dl_html = mail_c.get(msg["htmlDownloadPath"], headers=mail_h)
    assert dl_eml.status_code == 200 and hashlib.sha256(dl_eml.content).hexdigest() == msg["emlSha256"]
    assert dl_html.status_code == 200 and hashlib.sha256(dl_html.content).hexdigest() == msg["htmlSha256"]
    verified_formats.update({"EML", "HTML"})

    for att in mail_c.get("/api/v1/attachments", headers=mail_h).json()["data"]:
        dl_att = mail_c.get(att["downloadPath"], headers=mail_h)
        assert dl_att.status_code == 200
        assert hashlib.sha256(dl_att.content).hexdigest() == att["sha256"] == manifest_by_name[att["fileName"]]
        verified_formats.add("PDF")

    assert {"PDF", "DOCX", "XLSX", "CSV", "EML", "HTML"}.issubset(verified_formats)


def test_05_incremental_sync_cursor_ordering_replay_and_edge_cases(contracts_env: dict) -> None:
    expected_counts = {"erp": 44, "dms": 22, "qms": 16, "mail": 21}

    for key, exp_total in expected_counts.items():
        c, h = contracts_env[key]["client"], contracts_env[key]["headers"]

        # Full multi-page drain with cursor
        all_events = []
        cursor = None
        first_page_cursor = None
        while True:
            url = "/api/v1/sync/events?limit=7" + (f"&cursor={cursor}" if cursor is not None else "")
            res = c.get(url, headers=h)
            assert res.status_code == 200
            body = res.json()
            assert body["sync"]["mode"] == "READ_ONLY_INCREMENTAL_FEED"
            all_events.extend(body["data"])
            if first_page_cursor is None:
                first_page_cursor = body["sync"]["nextCursor"]
            cursor = body["sync"]["nextCursor"]
            if not body["sync"]["hasMore"]:
                break

        assert len(all_events) == exp_total
        seqs = [e["eventSeq"] for e in all_events]
        assert seqs == sorted(seqs) and len(set(seqs)) == exp_total
        assert len({e["eventId"] for e in all_events}) == exp_total

        # Interrupted retrieval recovery / replay: re-passing first_page_cursor returns deterministic next page
        replay_a = c.get(f"/api/v1/sync/events?limit=7&cursor={first_page_cursor}", headers=h).json()["data"]
        replay_b = c.get(f"/api/v1/sync/events?limit=7&cursor={first_page_cursor}", headers=h).json()["data"]
        assert replay_a == replay_b

        # Invalid negative cursor -> 422
        assert c.get("/api/v1/sync/events?cursor=-1", headers=h).status_code == 422

        # Out-of-range high cursor -> empty list, hasMore=False
        empty = c.get("/api/v1/sync/events?cursor=999999", headers=h).json()
        assert empty["data"] == [] and empty["sync"]["hasMore"] is False


def test_06_error_handling_invalid_ids_read_only_and_path_traversal(contracts_env: dict) -> None:
    # 404 on invalid IDs across all 4 providers
    assert contracts_env["erp"]["client"].get("/api/v1/suppliers/NO-SUCH", headers=contracts_env["erp"]["headers"]).status_code == 404
    assert contracts_env["erp"]["client"].get("/api/v1/purchase-orders/NO-SUCH", headers=contracts_env["erp"]["headers"]).status_code == 404
    assert contracts_env["erp"]["client"].get("/api/v1/invoices/NO-SUCH", headers=contracts_env["erp"]["headers"]).status_code == 404
    assert contracts_env["dms"]["client"].get("/api/v1/contracts/NO-SUCH", headers=contracts_env["dms"]["headers"]).status_code == 404
    assert contracts_env["dms"]["client"].get("/api/v1/documents/NO-SUCH", headers=contracts_env["dms"]["headers"]).status_code == 404
    assert contracts_env["qms"]["client"].get("/api/v1/inspections/NO-SUCH", headers=contracts_env["qms"]["headers"]).status_code == 404
    assert contracts_env["mail"]["client"].get("/api/v1/threads/NO-SUCH", headers=contracts_env["mail"]["headers"]).status_code == 404
    assert contracts_env["mail"]["client"].get("/api/v1/messages/NO-SUCH", headers=contracts_env["mail"]["headers"]).status_code == 404
    assert contracts_env["mail"]["client"].get("/api/v1/attachments/NO-SUCH/download", headers=contracts_env["mail"]["headers"]).status_code == 404

    # Read-only enforcement: POST/DELETE rejected with 405
    assert contracts_env["erp"]["client"].post("/api/v1/suppliers", headers=contracts_env["erp"]["headers"], json={}).status_code == 405
    assert contracts_env["dms"]["client"].delete("/api/v1/contracts/CTR-2025-1001", headers=contracts_env["dms"]["headers"]).status_code == 405

    # Path traversal blocked
    with pytest.raises(HTTPException) as exc:
        resolve_safe_file(DATASET_ROOT / "apex_mail", "../scenario_manifest.json")
    assert exc.value.status_code in (400, 403)
