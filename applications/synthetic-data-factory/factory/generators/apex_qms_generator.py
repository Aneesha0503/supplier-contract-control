"""ApexQMS Generator — produces inspection/NCR/CAPA/certificate records and PDF/XLSX/CSV/JSON artifacts."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from factory.config import DeterministicIdFactory
from factory.exporters import write_csv_file, write_json_file, write_pdf_file, write_xlsx_file
from factory.scenarios.manufacturing_world import ManufacturingWorld
from factory.schemas.common import GeneratedFileRecord


def generate_apex_qms(world: ManufacturingWorld, output_root: Path) -> dict[str, Any]:
    ids = DeterministicIdFactory(world.config.seed, world.config.tenant_id)
    base = output_root / "apex_qms"
    rec_dir = base / "records"
    doc_dir = base / "documents"
    files: list[GeneratedFileRecord] = []

    def register_file(
        *,
        file_key: str,
        scenario_id: str,
        path: Path,
        fmt: str,
        mime: str,
        size: int,
        digest: str,
        related_refs: dict[str, Any] | None = None,
    ) -> None:
        files.append(
            GeneratedFileRecord(
                file_id=ids.stable_uuid("APEX_QMS:FILE", file_key),
                source_system_code="APEX_QMS",
                tenant_id=world.config.tenant_id,
                scenario_id=scenario_id,
                file_name=path.name,
                relative_path=path.relative_to(output_root).as_posix(),
                file_format=fmt,
                mime_type=mime,
                size_bytes=size,
                sha256=digest,
                record_version="1.0",
                created_at=ids.timestamp(0),
                related_refs=related_refs or {},
            )
        )

    # 1. Structured JSON Records
    history = [
        {
            "inspection_number": ins.inspection_number,
            "scenario_id": ins.scenario_id,
            "supplier_code": ins.supplier_code,
            "po_number": ins.po_number,
            "grn_number": ins.grn_number,
            "inspection_date": ins.inspection_date,
            "inspected_qty": ins.inspected_qty,
            "accepted_qty": ins.accepted_qty,
            "rejected_qty": ins.rejected_qty,
            "disposition": ins.disposition,
        }
        for ins in world.inspections
    ]
    for fname, payload in [
        ("inspections.json", [i.to_dict() for i in world.inspections]),
        ("defects.json", [d.to_dict() for d in world.defects]),
        ("ncrs.json", [n.to_dict() for n in world.ncrs]),
        ("capas.json", [c.to_dict() for c in world.capas]),
        ("quality_certificates.json", [q.to_dict() for q in world.quality_certificates]),
        ("inspection_history.json", history),
    ]:
        p = rec_dir / fname
        size, digest = write_json_file(p, payload)
        register_file(file_key=f"records/{fname}", scenario_id="SCN-ALL", path=p, fmt="JSON", mime="application/json", size=size, digest=digest)

    # 2. CSV Exports
    ins_headers = ["inspection_number", "scenario_id", "supplier_code", "po_number", "grn_number", "sku_code", "inspected_qty", "accepted_qty", "rejected_qty", "disposition", "inspection_date", "certificate_number"]
    ins_rows = [[i.inspection_number, i.scenario_id, i.supplier_code, i.po_number, i.grn_number, i.sku_code, i.inspected_qty, i.accepted_qty, i.rejected_qty, i.disposition, i.inspection_date, i.certificate_number] for i in world.inspections]

    ncr_headers = ["ncr_number", "scenario_id", "inspection_number", "supplier_code", "po_number", "grn_number", "severity", "rejected_qty", "estimated_scrap_amount", "currency", "status", "capa_number"]
    ncr_rows = [[n.ncr_number, n.scenario_id, n.inspection_number, n.supplier_code, n.po_number, n.grn_number, n.severity, n.rejected_qty, n.estimated_scrap_amount, n.currency, n.status, n.capa_number or ""] for n in world.ncrs]

    capa_headers = ["capa_number", "scenario_id", "ncr_number", "supplier_code", "po_number", "owner_name", "due_date", "status", "root_cause_summary"]
    capa_rows = [[c.capa_number, c.scenario_id, c.ncr_number, c.supplier_code, c.po_number, c.owner_name, c.due_date, c.status, c.root_cause_summary] for c in world.capas]

    for fname, hdrs, rows in [
        ("qms_inspections.csv", ins_headers, ins_rows),
        ("qms_ncrs.csv", ncr_headers, ncr_rows),
        ("qms_capas.csv", capa_headers, capa_rows),
    ]:
        p = doc_dir / fname
        size, digest = write_csv_file(p, hdrs, rows)
        register_file(file_key=f"documents/{fname}", scenario_id="SCN-ALL", path=p, fmt="CSV", mime="text/csv", size=size, digest=digest)

    # 3. Multi-sheet XLSX Quality Register
    xlsx_path = doc_dir / "apex_qms_inspection_and_ncr_register.xlsx"
    x_size, x_sha = write_xlsx_file(
        xlsx_path,
        [
            ("Inspections", ins_headers, ins_rows),
            ("NCRs", ncr_headers, ncr_rows),
            ("CAPAs", capa_headers, capa_rows),
        ],
    )
    register_file(
        file_key="documents/apex_qms_inspection_and_ncr_register.xlsx",
        scenario_id="SCN-ALL",
        path=xlsx_path,
        fmt="XLSX",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        size=x_size,
        digest=x_sha,
    )

    # 4. Individual PDF Inspection Reports & NCRs
    for ins in world.inspections:
        pdf_path = doc_dir / f"{ins.inspection_number}_Report.pdf"
        size, digest, _ = write_pdf_file(
            pdf_path,
            title=f"ApexQMS Inspection Report — {ins.inspection_number}",
            subtitle=f"Lot {ins.lot_number} | Plant {ins.plant_code}",
            metadata=[
                ("Inspection Number", ins.inspection_number),
                ("Scenario ID", ins.scenario_id),
                ("Supplier Code", ins.supplier_code),
                ("Contract / PO / GRN", f"{ins.contract_number} / {ins.po_number} / {ins.grn_number}"),
                ("SKU", f"{ins.sku_code} ({ins.uom})"),
                ("Inspected / Accepted / Rejected", f"{ins.inspected_qty} / {ins.accepted_qty} / {ins.rejected_qty}"),
                ("Disposition", ins.disposition),
                ("Certificate", ins.certificate_number),
                ("Inspector / Date", f"{ins.inspector_name} / {ins.inspection_date}"),
            ],
            sections=[
                ("Metrology & Specification Verification", [f"Required Spec: {ins.required_spec}", f"Measured Result: {ins.measured_spec}", f"Notes: {ins.notes}"]),
            ],
        )
        register_file(
            file_key=f"documents/{pdf_path.name}",
            scenario_id=ins.scenario_id,
            path=pdf_path,
            fmt="PDF",
            mime="application/pdf",
            size=size,
            digest=digest,
            related_refs={"supplier_code": ins.supplier_code, "po_number": ins.po_number, "grn_number": ins.grn_number, "inspection_number": ins.inspection_number},
        )

    for ncr in world.ncrs:
        pdf_path = doc_dir / f"{ncr.ncr_number}_Report.pdf"
        size, digest, _ = write_pdf_file(
            pdf_path,
            title=f"ApexQMS Non-Conformance Report — {ncr.ncr_number}",
            subtitle=f"Severity: {ncr.severity} | Status: {ncr.status}",
            metadata=[
                ("NCR Number", ncr.ncr_number),
                ("Scenario ID", ncr.scenario_id),
                ("Inspection Number", ncr.inspection_number),
                ("Supplier Code", ncr.supplier_code),
                ("PO / GRN", f"{ncr.po_number} / {ncr.grn_number}"),
                ("Rejected Qty", ncr.rejected_qty),
                ("Estimated Scrap Impact", f"{ncr.currency} {ncr.estimated_scrap_amount}"),
                ("Linked CAPA", ncr.capa_number or "N/A"),
            ],
            sections=[("Defect Summary", [ncr.defect_summary])],
        )
        register_file(
            file_key=f"documents/{pdf_path.name}",
            scenario_id=ncr.scenario_id,
            path=pdf_path,
            fmt="PDF",
            mime="application/pdf",
            size=size,
            digest=digest,
            related_refs={"supplier_code": ncr.supplier_code, "po_number": ncr.po_number, "ncr_number": ncr.ncr_number},
        )

    return {
        "source_system_code": "APEX_QMS",
        "record_counts": {
            "inspections": len(world.inspections),
            "defects": len(world.defects),
            "ncrs": len(world.ncrs),
            "capas": len(world.capas),
            "quality_certificates": len(world.quality_certificates),
        },
        "files": files,
    }
