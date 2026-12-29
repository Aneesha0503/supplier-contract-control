"""Automated quality, consistency, file-validity, checksum, and determinism tests
for the SCC Synthetic Enterprise Data Factory (Phase 1, Task 1).
"""
from __future__ import annotations

import csv
import email
import email.policy
import json
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest

# Make applications/synthetic-data-factory importable without mutating backend/.venv
FACTORY_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = FACTORY_ROOT.parents[1]
if str(FACTORY_ROOT) not in sys.path:
    sys.path.insert(0, str(FACTORY_ROOT))

from factory.config import DEFAULT_SEED, FactoryConfig  # noqa: E402
from factory.exporters.checksums import sha256_bytes, sha256_file  # noqa: E402
from factory.pipeline import run_data_factory  # noqa: E402

DEMO_DIR = REPO_ROOT / "data" / "manufacturing_demo"


def _load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def demo_dataset() -> dict:
    assert (DEMO_DIR / "scenario_manifest.json").exists(), "Run run_factory.py to generate data/manufacturing_demo first."
    return {
        "root": DEMO_DIR,
        "manifest": _load_json(DEMO_DIR / "scenario_manifest.json"),
        "suppliers": _load_json(DEMO_DIR / "apex_erp/records/suppliers.json"),
        "pos": _load_json(DEMO_DIR / "apex_erp/records/purchase_orders.json"),
        "grns": _load_json(DEMO_DIR / "apex_erp/records/goods_receipts.json"),
        "invoices": _load_json(DEMO_DIR / "apex_erp/records/invoices.json"),
        "notes": _load_json(DEMO_DIR / "apex_erp/records/credit_debit_notes.json"),
        "payments": _load_json(DEMO_DIR / "apex_erp/records/payments.json"),
        "contracts": _load_json(DEMO_DIR / "apex_dms/records/contracts.json"),
        "amendments": _load_json(DEMO_DIR / "apex_dms/records/amendments.json"),
        "versions": _load_json(DEMO_DIR / "apex_dms/records/contract_versions.json"),
        "dms_docs": _load_json(DEMO_DIR / "apex_dms/records/documents.json"),
        "inspections": _load_json(DEMO_DIR / "apex_qms/records/inspections.json"),
        "defects": _load_json(DEMO_DIR / "apex_qms/records/defects.json"),
        "ncrs": _load_json(DEMO_DIR / "apex_qms/records/ncrs.json"),
        "capas": _load_json(DEMO_DIR / "apex_qms/records/capas.json"),
        "certs": _load_json(DEMO_DIR / "apex_qms/records/quality_certificates.json"),
        "threads": _load_json(DEMO_DIR / "apex_mail/records/threads.json"),
        "messages": _load_json(DEMO_DIR / "apex_mail/records/messages.json"),
        "attachments": _load_json(DEMO_DIR / "apex_mail/records/attachments.json"),
    }


def test_01_all_source_records_reference_valid_suppliers_and_provenance(demo_dataset: dict) -> None:
    valid_suppliers = {s["supplier_code"] for s in demo_dataset["suppliers"]}
    assert len(valid_suppliers) >= 5

    required_prov = {
        "source_record_id",
        "source_system_code",
        "tenant_id",
        "scenario_id",
        "created_at",
        "updated_at",
        "record_version",
        "related_refs",
    }

    buckets = [
        ("APEX_ERP", demo_dataset["suppliers"]),
        ("APEX_ERP", demo_dataset["pos"]),
        ("APEX_ERP", demo_dataset["grns"]),
        ("APEX_ERP", demo_dataset["invoices"]),
        ("APEX_ERP", demo_dataset["notes"]),
        ("APEX_ERP", demo_dataset["payments"]),
        ("APEX_DMS", demo_dataset["contracts"]),
        ("APEX_DMS", demo_dataset["amendments"]),
        ("APEX_DMS", demo_dataset["versions"]),
        ("APEX_DMS", demo_dataset["dms_docs"]),
        ("APEX_QMS", demo_dataset["inspections"]),
        ("APEX_QMS", demo_dataset["defects"]),
        ("APEX_QMS", demo_dataset["ncrs"]),
        ("APEX_QMS", demo_dataset["capas"]),
        ("APEX_QMS", demo_dataset["certs"]),
        ("APEX_MAIL", demo_dataset["threads"]),
        ("APEX_MAIL", demo_dataset["messages"]),
    ]

    all_record_ids: list[str] = []
    for expected_sys, records in buckets:
        assert len(records) > 0
        for rec in records:
            missing = required_prov - set(rec.keys())
            assert not missing, f"Missing provenance keys {missing} on {rec}"
            assert rec["source_system_code"] == expected_sys
            assert rec["supplier_code"] in valid_suppliers, f"Unknown supplier {rec['supplier_code']}"
            all_record_ids.append(rec["source_record_id"])

    assert len(all_record_ids) == len(set(all_record_ids)), "Duplicate source_record_id detected!"


def test_02_contract_po_grn_invoice_payment_relationships(demo_dataset: dict) -> None:
    valid_contracts = {c["contract_number"] for c in demo_dataset["contracts"]}
    valid_pos = {p["po_number"] for p in demo_dataset["pos"]}
    valid_grns = {g["grn_number"] for g in demo_dataset["grns"]}
    all_invoices = demo_dataset["invoices"] + demo_dataset["notes"]
    valid_invoices = {i["invoice_number"] for i in all_invoices}

    for amd in demo_dataset["amendments"]:
        assert amd["contract_number"] in valid_contracts
    for ver in demo_dataset["versions"]:
        assert ver["contract_number"] in valid_contracts
    for doc in demo_dataset["dms_docs"]:
        if doc["contract_number"]:
            assert doc["contract_number"] in valid_contracts
        if doc["po_number"]:
            assert doc["po_number"] in valid_pos
        if doc["grn_number"]:
            assert doc["grn_number"] in valid_grns

    for po in demo_dataset["pos"]:
        assert po["contract_number"] in valid_contracts
        assert len(po["lines"]) >= 1

    for grn in demo_dataset["grns"]:
        assert grn["po_number"] in valid_pos

    for inv in all_invoices:
        assert inv["po_number"] in valid_pos
        assert inv["contract_number"] in valid_contracts
        for gnum in inv["grn_numbers"]:
            assert gnum in valid_grns
        if inv["related_invoice_number"]:
            assert inv["related_invoice_number"] in valid_invoices

    for pay in demo_dataset["payments"]:
        assert pay["invoice_number"] in valid_invoices


def test_03_qms_inspections_ncrs_capas_and_certs_resolve(demo_dataset: dict) -> None:
    valid_pos = {p["po_number"] for p in demo_dataset["pos"]}
    valid_grns = {g["grn_number"] for g in demo_dataset["grns"]}
    valid_ins = {i["inspection_number"] for i in demo_dataset["inspections"]}
    valid_ncrs = {n["ncr_number"] for n in demo_dataset["ncrs"]}
    valid_capas = {c["capa_number"] for c in demo_dataset["capas"]}

    for ins in demo_dataset["inspections"]:
        assert ins["po_number"] in valid_pos
        assert ins["grn_number"] in valid_grns
    for ncr in demo_dataset["ncrs"]:
        assert ncr["inspection_number"] in valid_ins
        assert ncr["po_number"] in valid_pos
        assert ncr["grn_number"] in valid_grns
        if ncr["capa_number"]:
            assert ncr["capa_number"] in valid_capas
    for d in demo_dataset["defects"]:
        assert d["inspection_number"] in valid_ins
        assert d["ncr_number"] in valid_ncrs
    for capa in demo_dataset["capas"]:
        assert capa["ncr_number"] in valid_ncrs
        assert capa["po_number"] in valid_pos
    for cert in demo_dataset["certs"]:
        assert cert["inspection_number"] in valid_ins
        assert cert["po_number"] in valid_pos
        assert cert["grn_number"] in valid_grns


def test_04_email_threads_messages_and_attachments_resolve(demo_dataset: dict) -> None:
    root: Path = demo_dataset["root"]
    valid_pos = {p["po_number"] for p in demo_dataset["pos"]}
    valid_grns = {g["grn_number"] for g in demo_dataset["grns"]}
    valid_contracts = {c["contract_number"] for c in demo_dataset["contracts"]}
    valid_invoices = {i["invoice_number"] for i in demo_dataset["invoices"] + demo_dataset["notes"]}
    msg_by_id = {m["message_id"]: m for m in demo_dataset["messages"]}
    rfc_ids = {m["rfc_message_id"] for m in demo_dataset["messages"]}

    for thr in demo_dataset["threads"]:
        assert len(thr["message_ids"]) >= 1
        for mid in thr["message_ids"]:
            assert mid in msg_by_id
            assert msg_by_id[mid]["thread_id"] == thr["thread_id"]

    for msg in demo_dataset["messages"]:
        if msg["contract_number"]:
            assert msg["contract_number"] in valid_contracts
        if msg["po_number"]:
            assert msg["po_number"] in valid_pos
        if msg["grn_number"]:
            assert msg["grn_number"] in valid_grns
        if msg["invoice_number"]:
            assert msg["invoice_number"] in valid_invoices
        if msg["in_reply_to"]:
            assert msg["in_reply_to"] in rfc_ids

        # Verify EML exists, parses cleanly, and contains matching embedded PDF attachment bytes
        eml_path = root / msg["eml_relative_path"]
        assert eml_path.exists()
        assert sha256_file(eml_path) == msg["eml_sha256"]
        parsed = email.message_from_bytes(eml_path.read_bytes(), policy=email.policy.default)
        assert parsed["Message-ID"] == msg["rfc_message_id"]
        assert parsed["X-Thread-ID"] == msg["thread_id"]
        assert parsed["X-Scenario-ID"] == msg["scenario_id"]

        embedded_pdfs = {
            part.get_filename(): part.get_payload(decode=True)
            for part in parsed.iter_attachments()
        }
        for att in msg["attachments"]:
            att_path = root / att["relative_path"]
            assert att_path.exists(), f"Missing attachment file {att_path}"
            disk_bytes = att_path.read_bytes()
            assert len(disk_bytes) == att["size_bytes"]
            assert sha256_bytes(disk_bytes) == att["sha256"]
            assert att["file_name"] in embedded_pdfs
            assert sha256_bytes(embedded_pdfs[att["file_name"]]) == att["sha256"]


def test_05_all_manifest_files_exist_checksums_match_and_formats_are_valid(demo_dataset: dict) -> None:
    root: Path = demo_dataset["root"]
    manifest = demo_dataset["manifest"]
    files = manifest["files"]
    assert len(files) == manifest["total_generated_files"]
    assert len({f["file_id"] for f in files}) == len(files)
    assert len({f["relative_path"] for f in files}) == len(files)

    formats_seen: set[str] = set()
    for entry in files:
        fpath = root / entry["relative_path"]
        assert fpath.exists(), f"Manifest file missing on disk: {fpath}"
        raw = fpath.read_bytes()
        assert len(raw) == entry["size_bytes"]
        assert sha256_bytes(raw) == entry["sha256"]
        fmt = entry["file_format"]
        formats_seen.add(fmt)

        if fmt == "PDF":
            assert raw.startswith(b"%PDF-1.4")
            assert b"xref" in raw and b"startxref" in raw and raw.rstrip().endswith(b"%%EOF")
        elif fmt == "JSON":
            parsed = json.loads(raw.decode("utf-8"))
            assert parsed is not None
        elif fmt == "CSV":
            rows = list(csv.reader(raw.decode("utf-8").splitlines()))
            assert len(rows) >= 2
        elif fmt == "XLSX":
            with zipfile.ZipFile(fpath, "r") as zf:
                names = set(zf.namelist())
                assert {"[Content_Types].xml", "xl/workbook.xml", "xl/worksheets/sheet1.xml"}.issubset(names)
                ET.fromstring(zf.read("xl/workbook.xml"))
                ET.fromstring(zf.read("xl/worksheets/sheet1.xml"))
        elif fmt == "DOCX":
            with zipfile.ZipFile(fpath, "r") as zf:
                names = set(zf.namelist())
                assert {"[Content_Types].xml", "word/document.xml"}.issubset(names)
                doc_xml = ET.fromstring(zf.read("word/document.xml"))
                assert doc_xml.tag.endswith("document")
        elif fmt == "EML":
            parsed = email.message_from_bytes(raw, policy=email.policy.default)
            assert parsed["From"] and parsed["To"] and parsed["Subject"] and parsed["Message-ID"]
        elif fmt == "HTML":
            text = raw.decode("utf-8")
            assert text.startswith("<!DOCTYPE html>") and "</html>" in text
        else:
            pytest.fail(f"Unexpected file format: {fmt}")

    assert formats_seen == {"PDF", "JSON", "CSV", "XLSX", "DOCX", "EML", "HTML"}


def test_06_positive_and_negative_scenarios_and_uniqueness(demo_dataset: dict) -> None:
    scenarios = demo_dataset["manifest"]["scenarios"]
    scn_ids = [s["scenario_id"] for s in scenarios]
    assert len(scn_ids) == len(set(scn_ids))
    assert set(scn_ids) >= {f"SCN-{i:02d}" for i in range(1, 12)}

    categories = {s["category"] for s in scenarios}
    assert {"COMPLIANT", "NON_COMPLIANT", "EVIDENCE_INSUFFICIENT", "CONFLICTING_EVIDENCE"}.issubset(categories)

    # Verify SCN-05 has intentionally missing GRN, SCN-10 has supplier_responded == False
    scn05 = next(s for s in scenarios if s["scenario_id"] == "SCN-05")
    assert scn05["grn_numbers"] == [] and scn05["inspection_numbers"] == []
    thr10 = next(t for t in demo_dataset["threads"] if t["scenario_id"] == "SCN-10")
    assert thr10["supplier_responded"] is False

    # Uniqueness of business identifiers within each domain
    assert len({p["po_number"] for p in demo_dataset["pos"]}) == len(demo_dataset["pos"])
    assert len({g["grn_number"] for g in demo_dataset["grns"]}) == len(demo_dataset["grns"])
    all_inv = demo_dataset["invoices"] + demo_dataset["notes"]
    assert len({i["invoice_number"] for i in all_inv}) == len(all_inv)
    assert len({i["inspection_number"] for i in demo_dataset["inspections"]}) == len(demo_dataset["inspections"])
    assert len({d["document_id"] for d in demo_dataset["dms_docs"]}) == len(demo_dataset["dms_docs"])


def test_07_deterministic_regeneration_and_configurable_scale(tmp_path: Path) -> None:
    dir_a = tmp_path / "run_a"
    dir_b = tmp_path / "run_b"

    run_data_factory(FactoryConfig(seed=DEFAULT_SEED, scale=1, output_dir=dir_a))
    run_data_factory(FactoryConfig(seed=DEFAULT_SEED, scale=1, output_dir=dir_b))

    man_a = (dir_a / "scenario_manifest.json").read_bytes()
    man_b = (dir_b / "scenario_manifest.json").read_bytes()
    assert man_a == man_b, "Same seed must produce byte-for-byte identical scenario_manifest.json and checksums!"

    # Also verify configurable scale > 1 works without duplicate IDs
    dir_scaled = tmp_path / "run_scaled"
    res_scaled = run_data_factory(FactoryConfig(seed=DEFAULT_SEED, scale=3, output_dir=dir_scaled))
    scaled_manifest = res_scaled["manifest"]
    assert len(scaled_manifest["scenarios"]) == 13
    assert scaled_manifest["record_counts_by_source"]["APEX_ERP"]["purchase_orders"] == 13
    assert len({f["file_id"] for f in scaled_manifest["files"]}) == len(scaled_manifest["files"])
