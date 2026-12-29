"""ApexERP Generator — produces structured JSON records and downloadable PDF/CSV/XLSX artifacts."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from factory.config import DeterministicIdFactory
from factory.exporters import write_csv_file, write_json_file, write_pdf_file, write_xlsx_file
from factory.scenarios.manufacturing_world import ManufacturingWorld
from factory.schemas.common import GeneratedFileRecord


def generate_apex_erp(world: ManufacturingWorld, output_root: Path) -> dict[str, Any]:
    ids = DeterministicIdFactory(world.config.seed, world.config.tenant_id)
    base = output_root / "apex_erp"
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
        version: str = "1.0",
        related_refs: dict[str, Any] | None = None,
    ) -> None:
        files.append(
            GeneratedFileRecord(
                file_id=ids.stable_uuid("APEX_ERP:FILE", file_key),
                source_system_code="APEX_ERP",
                tenant_id=world.config.tenant_id,
                scenario_id=scenario_id,
                file_name=path.name,
                relative_path=path.relative_to(output_root).as_posix(),
                file_format=fmt,
                mime_type=mime,
                size_bytes=size,
                sha256=digest,
                record_version=version,
                created_at=ids.timestamp(0),
                related_refs=related_refs or {},
            )
        )

    standard_invoices = [inv for inv in world.invoices if inv.document_type == "INVOICE"]
    credit_debit_notes = [inv for inv in world.invoices if inv.document_type in ("CREDIT_NOTE", "DEBIT_NOTE")]

    # 1. Structured JSON records
    json_exports: list[tuple[str, Any, str]] = [
        ("suppliers.json", [s.to_dict() for s in world.suppliers], "SCN-MASTER"),
        ("purchase_orders.json", [po.to_dict() for po in world.purchase_orders], "SCN-ALL"),
        ("goods_receipts.json", [g.to_dict() for g in world.goods_receipts], "SCN-ALL"),
        ("invoices.json", [inv.to_dict() for inv in standard_invoices], "SCN-ALL"),
        ("credit_debit_notes.json", [n.to_dict() for n in credit_debit_notes], "SCN-ALL"),
        ("payments.json", [p.to_dict() for p in world.payments], "SCN-ALL"),
        (
            "procurement_ledger_export.json",
            {
                "source_system_code": "APEX_ERP",
                "tenant_id": world.config.tenant_id,
                "buyer_organization": world.buyer_org["legal_name"],
                "summary": {
                    "suppliers": len(world.suppliers),
                    "purchase_orders": len(world.purchase_orders),
                    "goods_receipts": len(world.goods_receipts),
                    "invoices": len(standard_invoices),
                    "credit_debit_notes": len(credit_debit_notes),
                    "payments": len(world.payments),
                },
            },
            "SCN-ALL",
        ),
    ]
    for fname, payload, scn in json_exports:
        p = rec_dir / fname
        size, digest = write_json_file(p, payload)
        register_file(file_key=f"records/{fname}", scenario_id=scn, path=p, fmt="JSON", mime="application/json", size=size, digest=digest)

    # 2. CSV Exports
    sup_headers = ["supplier_code", "legal_name", "tax_id", "duns_number", "country", "payment_terms", "default_currency", "assigned_plant_code", "status"]
    sup_rows = [[s.supplier_code, s.legal_name, s.tax_id, s.duns_number, s.country, s.payment_terms, s.default_currency, s.assigned_plant_code, s.status] for s in world.suppliers]

    po_headers = ["po_number", "scenario_id", "supplier_code", "contract_number", "contract_version_ref", "plant_code", "order_date", "promised_delivery_date", "sku_code", "ordered_qty", "uom", "unit_price", "total_amount", "currency", "status"]
    po_rows = [
        [po.po_number, po.scenario_id, po.supplier_code, po.contract_number, po.contract_version_ref, po.plant_code, po.order_date, po.promised_delivery_date, ln.sku_code, ln.ordered_qty, ln.uom, ln.unit_price, po.total_amount, po.currency, po.status]
        for po in world.purchase_orders
        for ln in po.lines
    ]

    grn_headers = ["grn_number", "scenario_id", "po_number", "supplier_code", "plant_code", "receipt_date", "delivery_note_ref", "sku_code", "received_qty", "uom", "status"]
    grn_rows = [
        [g.grn_number, g.scenario_id, g.po_number, g.supplier_code, g.plant_code, g.receipt_date, g.delivery_note_ref, ln.sku_code, ln.received_qty, ln.uom, g.status]
        for g in world.goods_receipts
        for ln in g.lines
    ]

    inv_headers = ["invoice_number", "document_type", "scenario_id", "supplier_code", "po_number", "contract_number", "related_invoice_number", "invoice_date", "due_date", "total_amount", "currency", "status"]
    inv_rows = [
        [i.invoice_number, i.document_type, i.scenario_id, i.supplier_code, i.po_number, i.contract_number, i.related_invoice_number or "", i.invoice_date, i.due_date, i.total_amount, i.currency, i.status]
        for i in world.invoices
    ]

    pay_headers = ["payment_reference", "scenario_id", "invoice_number", "supplier_code", "payment_date", "payment_method", "paid_amount", "currency", "status"]
    pay_rows = [
        [p.payment_reference, p.scenario_id, p.invoice_number, p.supplier_code, p.payment_date, p.payment_method, p.paid_amount, p.currency, p.status]
        for p in world.payments
    ]

    for fname, hdrs, rows in [
        ("erp_suppliers.csv", sup_headers, sup_rows),
        ("erp_purchase_orders.csv", po_headers, po_rows),
        ("erp_goods_receipts.csv", grn_headers, grn_rows),
        ("erp_invoices_and_notes.csv", inv_headers, inv_rows),
        ("erp_payments.csv", pay_headers, pay_rows),
    ]:
        p = doc_dir / fname
        size, digest = write_csv_file(p, hdrs, rows)
        register_file(file_key=f"documents/{fname}", scenario_id="SCN-ALL", path=p, fmt="CSV", mime="text/csv", size=size, digest=digest)

    # 3. Multi-sheet XLSX Ledger Export
    xlsx_path = doc_dir / "apex_erp_procurement_and_ap_ledger.xlsx"
    x_size, x_sha = write_xlsx_file(
        xlsx_path,
        [
            ("Suppliers", sup_headers, sup_rows),
            ("PurchaseOrders", po_headers, po_rows),
            ("GoodsReceipts", grn_headers, grn_rows),
            ("InvoicesAndNotes", inv_headers, inv_rows),
            ("Payments", pay_headers, pay_rows),
        ],
    )
    register_file(
        file_key="documents/apex_erp_procurement_and_ap_ledger.xlsx",
        scenario_id="SCN-ALL",
        path=xlsx_path,
        fmt="XLSX",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        size=x_size,
        digest=x_sha,
    )

    # 4. Individual Printable PDF Documents (POs, GRNs, Invoices/Credit/Debit Notes, Payments)
    for po in world.purchase_orders:
        pdf_path = doc_dir / f"{po.po_number}.pdf"
        size, digest, _ = write_pdf_file(
            pdf_path,
            title=f"ApexERP Purchase Order — {po.po_number}",
            subtitle=f"{world.buyer_org['legal_name']} | Plant {po.plant_code}",
            metadata=[
                ("PO Number", po.po_number),
                ("Scenario ID", po.scenario_id),
                ("Supplier Code", po.supplier_code),
                ("Governing Contract", f"{po.contract_number} ({po.contract_version_ref})"),
                ("Order Date", po.order_date),
                ("Promised Delivery", po.promised_delivery_date),
                ("Total Amount", f"{po.currency} {po.total_amount}"),
                ("Status", po.status),
            ],
            sections=[
                (
                    "Line Items",
                    [
                        f"Line {ln.line_number}: {ln.sku_code} — {ln.description} | Qty: {ln.ordered_qty} {ln.uom} @ {ln.currency} {ln.unit_price} = {ln.currency} {ln.line_amount}"
                        for ln in po.lines
                    ],
                )
            ],
        )
        register_file(
            file_key=f"documents/{pdf_path.name}",
            scenario_id=po.scenario_id,
            path=pdf_path,
            fmt="PDF",
            mime="application/pdf",
            size=size,
            digest=digest,
            related_refs={"supplier_code": po.supplier_code, "contract_number": po.contract_number, "po_number": po.po_number},
        )

    for inv in world.invoices:
        pdf_path = doc_dir / f"{inv.invoice_number}.pdf"
        size, digest, _ = write_pdf_file(
            pdf_path,
            title=f"ApexERP {inv.document_type.replace('_', ' ')} — {inv.invoice_number}",
            subtitle=f"Supplier: {inv.supplier_code} | PO: {inv.po_number}",
            metadata=[
                ("Document Number", inv.invoice_number),
                ("Document Type", inv.document_type),
                ("Scenario ID", inv.scenario_id),
                ("Supplier Code", inv.supplier_code),
                ("Contract Number", inv.contract_number),
                ("Purchase Order", inv.po_number),
                ("Referenced GRNs", ", ".join(inv.grn_numbers) if inv.grn_numbers else "NONE"),
                ("Related Invoice", inv.related_invoice_number or "N/A"),
                ("Invoice Date / Due Date", f"{inv.invoice_date} / {inv.due_date}"),
                ("Total Amount", f"{inv.currency} {inv.total_amount}"),
                ("Status", inv.status),
            ],
            sections=[
                (
                    "Billing Lines",
                    [
                        f"Line {ln.line_number} (PO Line {ln.po_line_number}): {ln.sku_code} | Qty {ln.invoiced_qty} {ln.uom} @ {inv.currency} {ln.unit_price} = {inv.currency} {ln.line_amount}"
                        for ln in inv.lines
                    ],
                ),
                ("Commercial Notes", [inv.notes]),
            ],
        )
        register_file(
            file_key=f"documents/{pdf_path.name}",
            scenario_id=inv.scenario_id,
            path=pdf_path,
            fmt="PDF",
            mime="application/pdf",
            size=size,
            digest=digest,
            related_refs={"supplier_code": inv.supplier_code, "po_number": inv.po_number, "invoice_number": inv.invoice_number},
        )

    return {
        "source_system_code": "APEX_ERP",
        "record_counts": {
            "suppliers": len(world.suppliers),
            "purchase_orders": len(world.purchase_orders),
            "purchase_order_lines": sum(len(po.lines) for po in world.purchase_orders),
            "goods_receipts": len(world.goods_receipts),
            "invoices": len(standard_invoices),
            "credit_debit_notes": len(credit_debit_notes),
            "payments": len(world.payments),
        },
        "files": files,
    }
