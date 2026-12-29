"""ApexDMS Generator — produces contract/amendment/version records and downloadable PDF/DOCX/XLSX documents."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from factory.config import DeterministicIdFactory
from factory.exporters import write_docx_file, write_json_file, write_pdf_file, write_xlsx_file
from factory.scenarios.manufacturing_world import ManufacturingWorld
from factory.schemas.common import GeneratedFileRecord
from factory.schemas.dms import DmsDocumentMetadata


def generate_apex_dms(world: ManufacturingWorld, output_root: Path) -> dict[str, Any]:
    ids = DeterministicIdFactory(world.config.seed, world.config.tenant_id)
    base = output_root / "apex_dms"
    rec_dir = base / "records"
    doc_dir = base / "documents"
    files: list[GeneratedFileRecord] = []
    dms_documents: list[DmsDocumentMetadata] = []

    # 1. Materialize all downloadable DMS documents (PDF, DOCX, XLSX) and capture exact SHA-256
    for bp in world.dms_doc_blueprints:
        path = doc_dir / bp.file_name
        meta_pairs = [
            ("Document ID", bp.document_id),
            ("Category", bp.document_category),
            ("Scenario ID", bp.scenario_id),
            ("Supplier Code", bp.supplier_code),
            ("Contract Number", bp.contract_number or "N/A"),
            ("Purchase Order", bp.po_number or "N/A"),
            ("GRN Number", bp.grn_number or "N/A"),
            ("Effective Date", bp.effective_date),
            ("Version", bp.record_version),
            ("Status", bp.status),
            ("Owner", bp.owner_name),
        ]
        if bp.file_format == "PDF":
            size, digest, _ = write_pdf_file(
                path,
                title=bp.title,
                subtitle=f"ApexDMS Controlled Repository | {world.buyer_org['legal_name']}",
                metadata=meta_pairs,
                sections=bp.sections,
            )
            mime = "application/pdf"
        elif bp.file_format == "DOCX":
            size, digest = write_docx_file(
                path,
                title=bp.title,
                subtitle=f"ApexDMS Controlled Document | {world.buyer_org['legal_name']}",
                metadata=meta_pairs,
                sections=bp.sections,
            )
            mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        elif bp.file_format == "XLSX":
            size, digest = write_xlsx_file(path, [("CommercialSchedule", bp.table_headers, bp.table_rows)])
            mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        else:
            raise ValueError(f"Unsupported ApexDMS file_format: {bp.file_format}")

        rel_path = path.relative_to(output_root).as_posix()
        rel_refs = {
            "supplier_code": bp.supplier_code,
            "contract_number": bp.contract_number,
            "po_number": bp.po_number,
            "grn_number": bp.grn_number,
            "document_id": bp.document_id,
        }
        dms_documents.append(
            DmsDocumentMetadata(
                source_record_id=ids.stable_uuid("APEX_DMS:DOCUMENT", bp.document_id),
                source_system_code="APEX_DMS",
                tenant_id=world.config.tenant_id,
                scenario_id=bp.scenario_id,
                document_id=bp.document_id,
                document_category=bp.document_category,
                title=bp.title,
                file_name=bp.file_name,
                relative_path=rel_path,
                file_format=bp.file_format,
                mime_type=mime,
                size_bytes=size,
                sha256=digest,
                supplier_code=bp.supplier_code,
                contract_number=bp.contract_number,
                po_number=bp.po_number,
                grn_number=bp.grn_number,
                effective_date=bp.effective_date,
                status=bp.status,
                owner_name=bp.owner_name,
                record_version=bp.record_version,
                created_at=ids.timestamp(bp.days_offset),
                updated_at=ids.timestamp(bp.days_offset),
                related_refs=rel_refs,
            )
        )
        files.append(
            GeneratedFileRecord(
                file_id=ids.stable_uuid("APEX_DMS:FILE", bp.document_id),
                source_system_code="APEX_DMS",
                tenant_id=world.config.tenant_id,
                scenario_id=bp.scenario_id,
                file_name=bp.file_name,
                relative_path=rel_path,
                file_format=bp.file_format,
                mime_type=mime,
                size_bytes=size,
                sha256=digest,
                record_version=bp.record_version,
                created_at=ids.timestamp(bp.days_offset),
                related_refs=rel_refs,
            )
        )

    # 2. Structured JSON records
    for fname, payload in [
        ("contracts.json", [c.to_dict() for c in world.contracts]),
        ("amendments.json", [a.to_dict() for a in world.amendments]),
        ("contract_versions.json", [v.to_dict() for v in world.contract_versions]),
        ("documents.json", [d.to_dict() for d in dms_documents]),
    ]:
        p = rec_dir / fname
        size, digest = write_json_file(p, payload)
        files.append(
            GeneratedFileRecord(
                file_id=ids.stable_uuid("APEX_DMS:FILE", f"records/{fname}"),
                source_system_code="APEX_DMS",
                tenant_id=world.config.tenant_id,
                scenario_id="SCN-ALL",
                file_name=fname,
                relative_path=p.relative_to(output_root).as_posix(),
                file_format="JSON",
                mime_type="application/json",
                size_bytes=size,
                sha256=digest,
                record_version="1.0",
                created_at=ids.timestamp(0),
            )
        )

    return {
        "source_system_code": "APEX_DMS",
        "record_counts": {
            "contracts": len(world.contracts),
            "amendments": len(world.amendments),
            "contract_versions": len(world.contract_versions),
            "documents": len(dms_documents),
        },
        "files": files,
    }
