"""ApexERP Structured Normalizers (Phase 1, Task 9).

Covers all 9 ApexERP canonical entity families:
  1. SUPPLIER -> suppliers
  2. PURCHASE_ORDER -> purchase_orders (with nested lines)
  3. PURCHASE_ORDER_LINE -> purchase_order_lines
  4. GOODS_RECEIPT -> goods_receipts (with nested lines)
  5. INVOICE -> supplier_invoices (document_type=INVOICE)
  6. INVOICE_LINE -> supplier_invoice_lines
  7. CREDIT_NOTE -> supplier_invoices (document_type=CREDIT_NOTE, preserves financial sign semantics)
  8. DEBIT_NOTE -> supplier_invoices (document_type=DEBIT_NOTE, preserves financial sign semantics)
  9. PAYMENT -> payment_references
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from app.modules.normalization.base import BaseEntityNormalizer, ReferenceContext
from app.modules.normalization.errors import (
    IssueSeverity,
    NormalizationErrorCode,
    NormalizationIssue,
)
from app.modules.normalization.registry import NormalizationRegistry
from app.modules.normalization.schemas import (
    CanonicalEntityType,
    CrossSourceReference,
    FieldProvenance,
    SourceProviderCode,
    ValueState,
)
from app.modules.normalization.validators import (
    classify_presence,
    parse_currency_code,
    parse_decimal_money,
    parse_decimal_quantity,
    parse_iso_date,
    parse_required_identifier,
    parse_uom,
)

_COMMON_META = {
    "tenant_id",
    "source_system_code",
    "source_record_id",
    "record_version",
    "scenario_id",
    "related_refs",
    "created_at",
    "updated_at",
}


class ErpSupplierNormalizer(BaseEntityNormalizer):
    source_system = SourceProviderCode.APEX_ERP
    entity_type = CanonicalEntityType.SUPPLIER
    target_canonical_table = "suppliers"
    known_source_fields = _COMMON_META | {
        "supplier_code",
        "legal_name",
        "duns_number",
        "tax_id",
        "country",
        "address",
        "assigned_plant_code",
        "default_currency",
        "payment_terms",
        "primary_contact_name",
        "primary_contact_email",
        "status",
    }

    def _source_record_id_field(self) -> str:
        return "supplier_code"

    def _normalize_body(
        self,
        *,
        payload: dict[str, Any],
        tenant_id: str,
        issues: list[NormalizationIssue],
        mappings: list[FieldProvenance],
        references: list[CrossSourceReference],
        ref_ctx: ReferenceContext,
    ) -> dict[str, Any]:
        sup_code, st_code = parse_required_identifier(payload, "supplier_code", issues)
        legal_name, st_name = parse_required_identifier(payload, "legal_name", issues)
        currency, st_cur = parse_currency_code(payload, "default_currency", issues, required=False)

        self._add_mapping(mappings, "code", "supplier_code", payload.get("supplier_code"), sup_code, st_code)
        self._add_mapping(mappings, "legal_name", "legal_name", payload.get("legal_name"), legal_name, st_name)
        self._add_mapping(mappings, "default_currency", "default_currency", payload.get("default_currency"), currency, st_cur, "ISO_4217")

        return {
            "source_supplier_code": sup_code,
            "legal_name": legal_name,
            "duns_number": payload.get("duns_number"),
            "tax_id": payload.get("tax_id"),
            "country": payload.get("country"),
            "headquarters": payload.get("address"),
            "assigned_plant_code": payload.get("assigned_plant_code"),
            "default_currency": currency,
            "payment_terms": payload.get("payment_terms"),
            "primary_contact": {
                "name": payload.get("primary_contact_name"),
                "email": payload.get("primary_contact_email"),
            },
            "status": payload.get("status"),
            "record_origin": "INTEGRATED",
        }


class ErpPurchaseOrderLineNormalizer(BaseEntityNormalizer):
    source_system = SourceProviderCode.APEX_ERP
    entity_type = CanonicalEntityType.PURCHASE_ORDER_LINE
    target_canonical_table = "purchase_order_lines"
    known_source_fields = _COMMON_META | {
        "line_id",
        "po_number",
        "line_number",
        "sku_code",
        "description",
        "ordered_qty",
        "uom",
        "unit_price",
        "line_amount",
        "currency",
        "contract_number",
        "promised_delivery_date",
    }

    def _source_record_id_field(self) -> str:
        return "line_id"

    def _normalize_body(
        self,
        *,
        payload: dict[str, Any],
        tenant_id: str,
        issues: list[NormalizationIssue],
        mappings: list[FieldProvenance],
        references: list[CrossSourceReference],
        ref_ctx: ReferenceContext,
    ) -> dict[str, Any]:
        line_id, st_lid = parse_required_identifier(payload, "line_id", issues)
        sku, st_sku = parse_required_identifier(payload, "sku_code", issues)
        qty, st_qty = parse_decimal_quantity(payload, "ordered_qty", issues, required=True)
        orig_uom, canon_uom, st_uom = parse_uom(payload, "uom", issues, required=True)
        unit_price, st_up = parse_decimal_money(payload, "unit_price", issues, required=True)
        line_amt, st_la = parse_decimal_money(payload, "line_amount", issues, required=True)
        currency, st_cur = parse_currency_code(payload, "currency", issues, required=True)
        promised, st_pd = parse_iso_date(payload, "promised_delivery_date", issues, required=False)

        if payload.get("po_number"):
            references.append(
                ref_ctx.resolve(
                    tenant_id=tenant_id,
                    ref_type="PURCHASE_ORDER",
                    source_field="po_number",
                    identifier=payload.get("po_number"),
                )
            )
        if payload.get("contract_number"):
            references.append(
                ref_ctx.resolve(
                    tenant_id=tenant_id,
                    ref_type="CONTRACT",
                    source_field="contract_number",
                    identifier=payload.get("contract_number"),
                )
            )

        self._add_mapping(mappings, "source_line_id", "line_id", payload.get("line_id"), line_id, st_lid)
        self._add_mapping(mappings, "sku_code", "sku_code", payload.get("sku_code"), sku, st_sku)
        self._add_mapping(mappings, "ordered_qty", "ordered_qty", payload.get("ordered_qty"), str(qty) if qty is not None else None, st_qty, "DECIMAL")
        self._add_mapping(mappings, "uom", "uom", orig_uom, canon_uom, st_uom, "UOM_SYNONYM")
        self._add_mapping(mappings, "unit_price", "unit_price", payload.get("unit_price"), str(unit_price) if unit_price is not None else None, st_up, "DECIMAL_MONEY")
        self._add_mapping(mappings, "line_amount", "line_amount", payload.get("line_amount"), str(line_amt) if line_amt is not None else None, st_la, "DECIMAL_MONEY")
        self._add_mapping(mappings, "currency", "currency", payload.get("currency"), currency, st_cur, "ISO_4217")
        self._add_mapping(mappings, "promised_delivery_date", "promised_delivery_date", payload.get("promised_delivery_date"), promised, st_pd, "ISO_DATE")

        return {
            "source_line_id": line_id,
            "po_number": payload.get("po_number"),
            "line_number": payload.get("line_number"),
            "sku_code": sku,
            "description": payload.get("description"),
            "ordered_qty": str(qty) if qty is not None else None,
            "source_uom": orig_uom,
            "canonical_uom": canon_uom,
            "unit_price": str(unit_price) if unit_price is not None else None,
            "line_amount": str(line_amt) if line_amt is not None else None,
            "currency": currency,
            "contract_number": payload.get("contract_number"),
            "promised_delivery_date": promised,
        }


class ErpPurchaseOrderNormalizer(BaseEntityNormalizer):
    source_system = SourceProviderCode.APEX_ERP
    entity_type = CanonicalEntityType.PURCHASE_ORDER
    target_canonical_table = "purchase_orders"
    known_source_fields = _COMMON_META | {
        "po_number",
        "supplier_code",
        "contract_number",
        "contract_version_ref",
        "plant_code",
        "buyer_name",
        "order_date",
        "promised_delivery_date",
        "currency",
        "total_amount",
        "status",
        "lines",
    }

    def _source_record_id_field(self) -> str:
        return "po_number"

    def _normalize_body(
        self,
        *,
        payload: dict[str, Any],
        tenant_id: str,
        issues: list[NormalizationIssue],
        mappings: list[FieldProvenance],
        references: list[CrossSourceReference],
        ref_ctx: ReferenceContext,
    ) -> dict[str, Any]:
        po_num, st_po = parse_required_identifier(payload, "po_number", issues)
        sup_code, st_sup = parse_required_identifier(payload, "supplier_code", issues)
        currency, st_cur = parse_currency_code(payload, "currency", issues, required=True)
        total_amt, st_tot = parse_decimal_money(payload, "total_amount", issues, required=True)
        order_date, st_od = parse_iso_date(payload, "order_date", issues, required=True)
        promised_date, st_pd = parse_iso_date(payload, "promised_delivery_date", issues, required=False)

        references.append(
            ref_ctx.resolve(
                tenant_id=tenant_id,
                ref_type="SUPPLIER",
                source_field="supplier_code",
                identifier=sup_code,
                required=True,
                issues=issues,
            )
        )
        references.append(
            ref_ctx.resolve(
                tenant_id=tenant_id,
                ref_type="CONTRACT",
                source_field="contract_number",
                identifier=payload.get("contract_number"),
            )
        )

        # Normalize nested PO lines & verify currency consistency
        raw_lines = payload.get("lines")
        normalized_lines: list[dict[str, Any]] = []
        if raw_lines is not None:
            if not isinstance(raw_lines, list):
                issues.append(
                    NormalizationIssue(
                        code=NormalizationErrorCode.MALFORMED_NESTED_RECORD,
                        severity=IssueSeverity.ERROR,
                        field_path="lines",
                        message="PO 'lines' must be a list of line objects.",
                        original_value=raw_lines,
                        value_state=ValueState.INVALID.value,
                    )
                )
            else:
                for idx, line in enumerate(raw_lines):
                    if not isinstance(line, dict):
                        issues.append(
                            NormalizationIssue(
                                code=NormalizationErrorCode.MALFORMED_NESTED_RECORD,
                                severity=IssueSeverity.ERROR,
                                field_path=f"lines[{idx}]",
                                message="Nested PO line must be a JSON object.",
                                original_value=line,
                                value_state=ValueState.INVALID.value,
                            )
                        )
                        continue
                    l_cur, _ = parse_currency_code(line, "currency", issues, required=True, field_path=f"lines[{idx}].currency")
                    if currency and l_cur and l_cur != currency:
                        issues.append(
                            NormalizationIssue(
                                code=NormalizationErrorCode.CURRENCY_MISMATCH,
                                severity=IssueSeverity.ERROR,
                                field_path=f"lines[{idx}].currency",
                                message=f"Line currency '{l_cur}' does not match PO header currency '{currency}'.",
                                original_value=l_cur,
                                value_state=ValueState.INVALID.value,
                            )
                        )
                    l_qty, _ = parse_decimal_quantity(line, "ordered_qty", issues, required=True, field_path=f"lines[{idx}].ordered_qty")
                    l_ouom, l_cuom, _ = parse_uom(line, "uom", issues, required=True, field_path=f"lines[{idx}].uom")
                    l_up, _ = parse_decimal_money(line, "unit_price", issues, required=True, field_path=f"lines[{idx}].unit_price")
                    l_amt, _ = parse_decimal_money(line, "line_amount", issues, required=True, field_path=f"lines[{idx}].line_amount")
                    l_pd, _ = parse_iso_date(line, "promised_delivery_date", issues, required=False, field_path=f"lines[{idx}].promised_delivery_date")
                    normalized_lines.append(
                        {
                            "source_line_id": line.get("line_id"),
                            "line_number": line.get("line_number"),
                            "sku_code": line.get("sku_code"),
                            "description": line.get("description"),
                            "ordered_qty": str(l_qty) if l_qty is not None else None,
                            "source_uom": l_ouom,
                            "canonical_uom": l_cuom,
                            "unit_price": str(l_up) if l_up is not None else None,
                            "line_amount": str(l_amt) if l_amt is not None else None,
                            "currency": l_cur,
                            "contract_number": line.get("contract_number"),
                            "promised_delivery_date": l_pd,
                        }
                    )

        self._add_mapping(mappings, "po_number", "po_number", payload.get("po_number"), po_num, st_po)
        self._add_mapping(mappings, "supplier_code", "supplier_code", payload.get("supplier_code"), sup_code, st_sup)
        self._add_mapping(mappings, "currency", "currency", payload.get("currency"), currency, st_cur, "ISO_4217")
        self._add_mapping(mappings, "total_amount", "total_amount", payload.get("total_amount"), str(total_amt) if total_amt is not None else None, st_tot, "DECIMAL_MONEY")
        self._add_mapping(mappings, "order_date", "order_date", payload.get("order_date"), order_date, st_od, "ISO_DATE")
        self._add_mapping(mappings, "promised_delivery_date", "promised_delivery_date", payload.get("promised_delivery_date"), promised_date, st_pd, "ISO_DATE")

        return {
            "po_number": po_num,
            "supplier_code": sup_code,
            "contract_number": payload.get("contract_number"),
            "contract_version_ref": payload.get("contract_version_ref"),
            "plant_code": payload.get("plant_code"),
            "buyer_name": payload.get("buyer_name"),
            "order_date": order_date,
            "promised_delivery_date": promised_date,
            "currency": currency,
            "total_amount": str(total_amt) if total_amt is not None else None,
            "status": payload.get("status"),
            "lines": normalized_lines,
        }


class ErpGoodsReceiptNormalizer(BaseEntityNormalizer):
    source_system = SourceProviderCode.APEX_ERP
    entity_type = CanonicalEntityType.GOODS_RECEIPT
    target_canonical_table = "goods_receipts"
    known_source_fields = _COMMON_META | {
        "grn_number",
        "po_number",
        "supplier_code",
        "plant_code",
        "receipt_date",
        "received_by",
        "delivery_note_ref",
        "status",
        "lines",
    }

    def _source_record_id_field(self) -> str:
        return "grn_number"

    def _normalize_body(
        self,
        *,
        payload: dict[str, Any],
        tenant_id: str,
        issues: list[NormalizationIssue],
        mappings: list[FieldProvenance],
        references: list[CrossSourceReference],
        ref_ctx: ReferenceContext,
    ) -> dict[str, Any]:
        grn_num, st_grn = parse_required_identifier(payload, "grn_number", issues)
        po_num, st_po = parse_required_identifier(payload, "po_number", issues)
        sup_code, st_sup = parse_required_identifier(payload, "supplier_code", issues)
        receipt_date, st_rd = parse_iso_date(payload, "receipt_date", issues, required=True)

        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="SUPPLIER", source_field="supplier_code", identifier=sup_code, required=True, issues=issues)
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="PURCHASE_ORDER", source_field="po_number", identifier=po_num, required=True, issues=issues)
        )

        raw_lines = payload.get("lines")
        normalized_lines: list[dict[str, Any]] = []
        if raw_lines is not None:
            if not isinstance(raw_lines, list):
                issues.append(
                    NormalizationIssue(
                        code=NormalizationErrorCode.MALFORMED_NESTED_RECORD,
                        severity=IssueSeverity.ERROR,
                        field_path="lines",
                        message="GRN 'lines' must be a list.",
                        original_value=raw_lines,
                        value_state=ValueState.INVALID.value,
                    )
                )
            else:
                for idx, line in enumerate(raw_lines):
                    if not isinstance(line, dict):
                        issues.append(
                            NormalizationIssue(
                                code=NormalizationErrorCode.MALFORMED_NESTED_RECORD,
                                severity=IssueSeverity.ERROR,
                                field_path=f"lines[{idx}]",
                                message="GRN line must be a JSON object.",
                                original_value=line,
                                value_state=ValueState.INVALID.value,
                            )
                        )
                        continue
                    qty, _ = parse_decimal_quantity(line, "received_qty", issues, required=True, field_path=f"lines[{idx}].received_qty")
                    orig_u, canon_u, _ = parse_uom(line, "uom", issues, required=True, field_path=f"lines[{idx}].uom")
                    normalized_lines.append(
                        {
                            "source_line_id": line.get("grn_line_id"),
                            "po_line_number": line.get("po_line_number"),
                            "sku_code": line.get("sku_code"),
                            "received_qty": str(qty) if qty is not None else None,
                            "source_uom": orig_u,
                            "canonical_uom": canon_u,
                            "warehouse_bin": line.get("warehouse_bin"),
                        }
                    )

        self._add_mapping(mappings, "grn_number", "grn_number", payload.get("grn_number"), grn_num, st_grn)
        self._add_mapping(mappings, "po_number", "po_number", payload.get("po_number"), po_num, st_po)
        self._add_mapping(mappings, "receipt_date", "receipt_date", payload.get("receipt_date"), receipt_date, st_rd, "ISO_DATE")

        return {
            "grn_number": grn_num,
            "po_number": po_num,
            "supplier_code": sup_code,
            "plant_code": payload.get("plant_code"),
            "receipt_date": receipt_date,
            "received_by": payload.get("received_by"),
            "delivery_note_ref": payload.get("delivery_note_ref"),
            "status": payload.get("status"),
            "lines": normalized_lines,
        }


class ErpInvoiceLineNormalizer(BaseEntityNormalizer):
    source_system = SourceProviderCode.APEX_ERP
    entity_type = CanonicalEntityType.INVOICE_LINE
    target_canonical_table = "supplier_invoice_lines"
    known_source_fields = _COMMON_META | {
        "invoice_line_id",
        "invoice_number",
        "line_number",
        "po_line_number",
        "sku_code",
        "invoiced_qty",
        "uom",
        "unit_price",
        "line_amount",
        "currency",
    }

    def _source_record_id_field(self) -> str:
        return "invoice_line_id"

    def _normalize_body(
        self,
        *,
        payload: dict[str, Any],
        tenant_id: str,
        issues: list[NormalizationIssue],
        mappings: list[FieldProvenance],
        references: list[CrossSourceReference],
        ref_ctx: ReferenceContext,
    ) -> dict[str, Any]:
        lid, st_lid = parse_required_identifier(payload, "invoice_line_id", issues)
        qty, st_qty = parse_decimal_quantity(payload, "invoiced_qty", issues, required=True, allow_negative=True)
        orig_u, canon_u, st_u = parse_uom(payload, "uom", issues, required=True)
        up, st_up = parse_decimal_money(payload, "unit_price", issues, required=True, allow_negative=False)
        la, st_la = parse_decimal_money(payload, "line_amount", issues, required=True, allow_negative=True)
        cur, st_cur = parse_currency_code(payload, "currency", issues, required=False)

        if payload.get("invoice_number"):
            references.append(
                ref_ctx.resolve(tenant_id=tenant_id, ref_type="INVOICE", source_field="invoice_number", identifier=payload.get("invoice_number"))
            )

        self._add_mapping(mappings, "source_line_id", "invoice_line_id", payload.get("invoice_line_id"), lid, st_lid)
        self._add_mapping(mappings, "invoiced_qty", "invoiced_qty", payload.get("invoiced_qty"), str(qty) if qty is not None else None, st_qty, "DECIMAL")
        self._add_mapping(mappings, "uom", "uom", orig_u, canon_u, st_u, "UOM_SYNONYM")
        self._add_mapping(mappings, "unit_price", "unit_price", payload.get("unit_price"), str(up) if up is not None else None, st_up, "DECIMAL_MONEY")
        self._add_mapping(mappings, "line_amount", "line_amount", payload.get("line_amount"), str(la) if la is not None else None, st_la, "DECIMAL_MONEY")

        return {
            "source_line_id": lid,
            "invoice_number": payload.get("invoice_number"),
            "line_number": payload.get("line_number"),
            "po_line_number": payload.get("po_line_number"),
            "sku_code": payload.get("sku_code"),
            "invoiced_qty": str(qty) if qty is not None else None,
            "source_uom": orig_u,
            "canonical_uom": canon_u,
            "unit_price": str(up) if up is not None else None,
            "line_amount": str(la) if la is not None else None,
            "currency": cur,
        }


class _BaseErpBillingDocumentNormalizer(BaseEntityNormalizer):
    source_system = SourceProviderCode.APEX_ERP
    target_canonical_table = "supplier_invoices"
    expected_document_type: str = "INVOICE"
    known_source_fields = _COMMON_META | {
        "invoice_number",
        "document_type",
        "supplier_code",
        "po_number",
        "contract_number",
        "grn_numbers",
        "related_invoice_number",
        "invoice_date",
        "due_date",
        "currency",
        "subtotal_amount",
        "tax_amount",
        "total_amount",
        "status",
        "notes",
        "lines",
    }

    def _source_record_id_field(self) -> str:
        return "invoice_number"

    def _normalize_body(
        self,
        *,
        payload: dict[str, Any],
        tenant_id: str,
        issues: list[NormalizationIssue],
        mappings: list[FieldProvenance],
        references: list[CrossSourceReference],
        ref_ctx: ReferenceContext,
    ) -> dict[str, Any]:
        allow_neg = self.expected_document_type in ("CREDIT_NOTE", "DEBIT_NOTE")
        inv_num, st_inv = parse_required_identifier(payload, "invoice_number", issues)
        sup_code, st_sup = parse_required_identifier(payload, "supplier_code", issues)
        currency, st_cur = parse_currency_code(payload, "currency", issues, required=True)
        inv_date, st_id = parse_iso_date(payload, "invoice_date", issues, required=True)
        due_date, st_dd = parse_iso_date(payload, "due_date", issues, required=False)

        src_sub, st_sub = parse_decimal_money(payload, "subtotal_amount", issues, required=True, allow_negative=allow_neg)
        src_tax, st_tax = parse_decimal_money(payload, "tax_amount", issues, required=True, allow_negative=allow_neg)
        src_tot, st_tot = parse_decimal_money(payload, "total_amount", issues, required=True, allow_negative=allow_neg)

        # Preserve verbatim source amounts AND record explicit normalized sign & financial direction
        if self.expected_document_type == "INVOICE":
            norm_tot = src_tot
            direction = "PAYABLE_INCREASE"
        elif self.expected_document_type == "CREDIT_NOTE":
            norm_tot = -abs(src_tot) if src_tot is not None else None
            direction = "PAYABLE_REDUCTION_SUPPLIER_CREDIT"
        else:
            # DEBIT_NOTE: preserve source sign without inverting buyer-claim vs surcharge meaning
            norm_tot = src_tot
            direction = (
                "PAYABLE_REDUCTION_BUYER_DEBIT_CLAIM"
                if (src_tot is not None and src_tot < Decimal("0"))
                else "PAYABLE_ADJUSTMENT_DEBIT_NOTE"
            )

        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="SUPPLIER", source_field="supplier_code", identifier=sup_code, required=True, issues=issues)
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="PURCHASE_ORDER", source_field="po_number", identifier=payload.get("po_number"))
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="CONTRACT", source_field="contract_number", identifier=payload.get("contract_number"))
        )
        for idx, grn_ref in enumerate(payload.get("grn_numbers") or []):
            references.append(
                ref_ctx.resolve(tenant_id=tenant_id, ref_type="GOODS_RECEIPT", source_field=f"grn_numbers[{idx}]", identifier=grn_ref)
            )
        if allow_neg or payload.get("related_invoice_number"):
            references.append(
                ref_ctx.resolve(
                    tenant_id=tenant_id,
                    ref_type="INVOICE",
                    source_field="related_invoice_number",
                    identifier=payload.get("related_invoice_number"),
                    required=allow_neg,
                    issues=issues,
                )
            )

        raw_lines = payload.get("lines")
        normalized_lines: list[dict[str, Any]] = []
        if raw_lines is not None:
            if not isinstance(raw_lines, list):
                issues.append(
                    NormalizationIssue(
                        code=NormalizationErrorCode.MALFORMED_NESTED_RECORD,
                        severity=IssueSeverity.ERROR,
                        field_path="lines",
                        message="Invoice 'lines' must be a list.",
                        original_value=raw_lines,
                        value_state=ValueState.INVALID.value,
                    )
                )
            else:
                for idx, line in enumerate(raw_lines):
                    if not isinstance(line, dict):
                        issues.append(
                            NormalizationIssue(
                                code=NormalizationErrorCode.MALFORMED_NESTED_RECORD,
                                severity=IssueSeverity.ERROR,
                                field_path=f"lines[{idx}]",
                                message="Invoice line must be an object.",
                                original_value=line,
                                value_state=ValueState.INVALID.value,
                            )
                        )
                        continue
                    l_qty, _ = parse_decimal_quantity(line, "invoiced_qty", issues, required=True, allow_negative=allow_neg, field_path=f"lines[{idx}].invoiced_qty")
                    l_ou, l_cu, _ = parse_uom(line, "uom", issues, required=True, field_path=f"lines[{idx}].uom")
                    l_up, _ = parse_decimal_money(line, "unit_price", issues, required=True, allow_negative=False, field_path=f"lines[{idx}].unit_price")
                    l_la, _ = parse_decimal_money(line, "line_amount", issues, required=True, allow_negative=allow_neg, field_path=f"lines[{idx}].line_amount")
                    normalized_lines.append(
                        {
                            "source_line_id": line.get("invoice_line_id"),
                            "line_number": line.get("line_number"),
                            "po_line_number": line.get("po_line_number"),
                            "sku_code": line.get("sku_code"),
                            "invoiced_qty": str(l_qty) if l_qty is not None else None,
                            "source_uom": l_ou,
                            "canonical_uom": l_cu,
                            "unit_price": str(l_up) if l_up is not None else None,
                            "line_amount": str(l_la) if l_la is not None else None,
                        }
                    )

        self._add_mapping(mappings, "invoice_number", "invoice_number", payload.get("invoice_number"), inv_num, st_inv)
        self._add_mapping(mappings, "currency", "currency", payload.get("currency"), currency, st_cur, "ISO_4217")
        self._add_mapping(mappings, "source_subtotal_amount", "subtotal_amount", payload.get("subtotal_amount"), str(src_sub) if src_sub is not None else None, st_sub, "DECIMAL_MONEY")
        self._add_mapping(mappings, "source_tax_amount", "tax_amount", payload.get("tax_amount"), str(src_tax) if src_tax is not None else None, st_tax, "DECIMAL_MONEY")
        self._add_mapping(mappings, "source_total_amount", "total_amount", payload.get("total_amount"), str(src_tot) if src_tot is not None else None, st_tot, "DECIMAL_MONEY")
        self._add_mapping(mappings, "normalized_total_amount", "total_amount", payload.get("total_amount"), str(norm_tot) if norm_tot is not None else None, st_tot, "ACCOUNTING_SIGN_NORMALIZED")
        self._add_mapping(mappings, "invoice_date", "invoice_date", payload.get("invoice_date"), inv_date, st_id, "ISO_DATE")
        self._add_mapping(mappings, "due_date", "due_date", payload.get("due_date"), due_date, st_dd, "ISO_DATE")

        return {
            "invoice_number": inv_num,
            "document_type": self.expected_document_type,
            "accounting_direction": direction,
            "supplier_code": sup_code,
            "po_number": payload.get("po_number"),
            "contract_number": payload.get("contract_number"),
            "grn_numbers": list(payload.get("grn_numbers") or []),
            "related_invoice_number": payload.get("related_invoice_number"),
            "invoice_date": inv_date,
            "due_date": due_date,
            "currency": currency,
            "source_subtotal_amount": str(src_sub) if src_sub is not None else None,
            "source_tax_amount": str(src_tax) if src_tax is not None else None,
            "source_total_amount": str(src_tot) if src_tot is not None else None,
            "normalized_total_amount": str(norm_tot) if norm_tot is not None else None,
            "status": payload.get("status"),
            "notes": payload.get("notes"),
            "lines": normalized_lines,
        }


class ErpInvoiceNormalizer(_BaseErpBillingDocumentNormalizer):
    entity_type = CanonicalEntityType.INVOICE
    expected_document_type = "INVOICE"


class ErpCreditNoteNormalizer(_BaseErpBillingDocumentNormalizer):
    entity_type = CanonicalEntityType.CREDIT_NOTE
    expected_document_type = "CREDIT_NOTE"


class ErpDebitNoteNormalizer(_BaseErpBillingDocumentNormalizer):
    entity_type = CanonicalEntityType.DEBIT_NOTE
    expected_document_type = "DEBIT_NOTE"


class ErpPaymentNormalizer(BaseEntityNormalizer):
    source_system = SourceProviderCode.APEX_ERP
    entity_type = CanonicalEntityType.PAYMENT
    target_canonical_table = "payment_references"
    known_source_fields = _COMMON_META | {
        "payment_reference",
        "invoice_number",
        "supplier_code",
        "payment_date",
        "paid_amount",
        "currency",
        "payment_method",
        "bank_trace_id",
        "status",
    }

    def _source_record_id_field(self) -> str:
        return "payment_reference"

    def _normalize_body(
        self,
        *,
        payload: dict[str, Any],
        tenant_id: str,
        issues: list[NormalizationIssue],
        mappings: list[FieldProvenance],
        references: list[CrossSourceReference],
        ref_ctx: ReferenceContext,
    ) -> dict[str, Any]:
        pay_ref, st_pr = parse_required_identifier(payload, "payment_reference", issues)
        inv_num, st_inv = parse_required_identifier(payload, "invoice_number", issues)
        sup_code, st_sup = parse_required_identifier(payload, "supplier_code", issues)
        paid_amt, st_amt = parse_decimal_money(payload, "paid_amount", issues, required=True)
        currency, st_cur = parse_currency_code(payload, "currency", issues, required=True)
        pay_date, st_pd = parse_iso_date(payload, "payment_date", issues, required=True)

        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="SUPPLIER", source_field="supplier_code", identifier=sup_code, required=True, issues=issues)
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="INVOICE", source_field="invoice_number", identifier=inv_num, required=True, issues=issues)
        )

        self._add_mapping(mappings, "payment_reference", "payment_reference", payload.get("payment_reference"), pay_ref, st_pr)
        self._add_mapping(mappings, "paid_amount", "paid_amount", payload.get("paid_amount"), str(paid_amt) if paid_amt is not None else None, st_amt, "DECIMAL_MONEY")
        self._add_mapping(mappings, "currency", "currency", payload.get("currency"), currency, st_cur, "ISO_4217")
        self._add_mapping(mappings, "payment_date", "payment_date", payload.get("payment_date"), pay_date, st_pd, "ISO_DATE")

        return {
            "payment_reference": pay_ref,
            "invoice_number": inv_num,
            "supplier_code": sup_code,
            "payment_date": pay_date,
            "paid_amount": str(paid_amt) if paid_amt is not None else None,
            "currency": currency,
            "payment_method": payload.get("payment_method"),
            "bank_trace_id": payload.get("bank_trace_id"),
            "status": payload.get("status"),
        }


def register_erp_normalizers(registry: NormalizationRegistry) -> None:
    for cls in (
        ErpSupplierNormalizer,
        ErpPurchaseOrderNormalizer,
        ErpPurchaseOrderLineNormalizer,
        ErpGoodsReceiptNormalizer,
        ErpInvoiceNormalizer,
        ErpInvoiceLineNormalizer,
        ErpCreditNoteNormalizer,
        ErpDebitNoteNormalizer,
        ErpPaymentNormalizer,
    ):
        registry.register(cls())
