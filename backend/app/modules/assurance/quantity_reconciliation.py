"""Line-Level Quantity Reconciliation & QMS Re-Inspection Lineage Engine (Task 2C.3).

Core invariants:
- For every PO line, `accepted_qty + rejected_qty + quality_pending_qty + undelivered_qty == ordered_qty`.
- `over_delivered_qty = max(0, received_qty - ordered_qty)` is tracked separately and NEVER
  included in the ordered-quantity partition or treated as automatically payable.
- Uninspected GRN deliveries remain strictly in `quality_pending_qty` (NEVER counted as accepted).
- Valid QMS re-inspections (`supersedes_inspection_id` / `is_latest=False` / `SUPERSEDED`) never
  double-count the same lot. Ambiguous overlapping inspections without lineage route to unresolved
  quality pending rather than inventing numbers.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from uuid import UUID

from app.modules.assurance.evidence_loader import LoadedAssuranceEvidence
from app.modules.assurance.financial_calculator import TraceCollector, clamp_nonnegative, dec_qty
from app.modules.assurance.models import (
    ZERO,
    EvidenceRef,
    LineQuantityReconciliation,
    UnresolvedCondition,
)
from app.modules.integrations.normalizer import EXACT_UOM_CONVERSIONS


@dataclass
class QuantityReconciliationOutput:
    lines: list[LineQuantityReconciliation] = field(default_factory=list)
    by_po_line_id: dict[UUID, LineQuantityReconciliation] = field(default_factory=dict)
    unresolved_conditions: list[UnresolvedCondition] = field(default_factory=list)
    total_posted_grns: int = 0
    fully_inspected_grns: int = 0
    has_uom_mismatch: bool = False
    has_ambiguous_lineage: bool = False


def reconcile_quantities(
    evidence: LoadedAssuranceEvidence,
    *,
    trace: TraceCollector,
) -> QuantityReconciliationOutput:
    output = QuantityReconciliationOutput()
    if evidence.purchase_order is None:
        return output

    grn_by_id = {g.id: g for g in evidence.goods_receipts}
    posted_grns = [g for g in evidence.goods_receipts if g.receipt_status == "POSTED"]
    output.total_posted_grns = len(posted_grns)

    # Index GRN lines per GRN and per PO line
    grn_lines_by_grn: dict[UUID, list] = {}
    grn_lines_by_po_line: dict[UUID, list] = {}
    for gl in evidence.grn_lines:
        grn_lines_by_grn.setdefault(gl.goods_receipt_id, []).append(gl)
        grn_lines_by_po_line.setdefault(gl.purchase_order_line_id, []).append(gl)

    # Identify all superseded inspection IDs cleanly across the PO
    superseded_ids: set[UUID] = {
        q.supersedes_inspection_id
        for q in evidence.quality_inspections
        if q.supersedes_inspection_id is not None
    }

    inspections_by_grn_line: dict[UUID, list] = {}
    grn_level_inspections: dict[UUID, list] = {}
    for q in evidence.quality_inspections:
        if q.goods_receipt_line_id is not None:
            inspections_by_grn_line.setdefault(q.goods_receipt_line_id, []).append(q)
        else:
            grn_level_inspections.setdefault(q.goods_receipt_id, []).append(q)

    ncrs_by_grn_id: dict[UUID, list] = {}
    for ncr in evidence.ncrs:
        if ncr.goods_receipt_id is not None:
            ncrs_by_grn_id.setdefault(ncr.goods_receipt_id, []).append(ncr)

    fully_inspected_grn_ids: set[UUID] = set()
    grn_pending_flag: dict[UUID, bool] = {g.id: False for g in posted_grns}

    for po_line in evidence.po_lines:
        po_line_ref = EvidenceRef(
            entity_type="PO_LINE",
            entity_id=str(po_line.id),
            reference_code=f"{evidence.purchase_order.po_number}#L{po_line.line_number}",
            evidence_state="VERIFIED",
            note=f"{po_line.material_sku} ordered={po_line.ordered_qty} {po_line.uom}",
        )
        line_refs: list[EvidenceRef] = [po_line_ref]

        ordered_qty = dec_qty(po_line.ordered_qty)
        total_received = ZERO
        raw_accepted = ZERO
        raw_rejected = ZERO
        raw_pending = ZERO
        posted_grn_ids_for_line: set[UUID] = set()
        inspected_grn_ids_for_line: set[UUID] = set()
        superseded_count = 0
        ambiguous_lineage = False
        uom_mismatch = False

        for gl in grn_lines_by_po_line.get(po_line.id, []):
            grn = grn_by_id.get(gl.goods_receipt_id)
            if grn is None or grn.receipt_status != "POSTED":
                continue

            posted_grn_ids_for_line.add(grn.id)
            grn_line_qty = dec_qty(gl.received_qty)

            # Verify UOM compatibility without inventing unknown conversion factors
            if gl.uom != po_line.uom:
                factor = EXACT_UOM_CONVERSIONS.get((gl.uom, po_line.uom))
                if factor is not None:
                    grn_line_qty = dec_qty(gl.received_qty * factor)
                else:
                    uom_mismatch = True
                    output.has_uom_mismatch = True
                    grn_pending_flag[grn.id] = True
                    bad_ref = EvidenceRef(
                        entity_type="GRN_LINE",
                        entity_id=str(gl.id),
                        reference_code=f"{grn.grn_number}#L{gl.line_number}",
                        source_system_id=str(grn.source_system_id),
                        external_record_id=grn.external_record_id,
                        evidence_state="INVALID",
                        note=f"Incompatible UOM '{gl.uom}' vs PO UOM '{po_line.uom}'",
                    )
                    line_refs.append(bad_ref)
                    output.unresolved_conditions.append(
                        UnresolvedCondition(
                            code="COND-UOM-MISMATCH",
                            category="QUALITY",
                            severity="HIGH",
                            classification="DATA_QUALITY_ISSUE",
                            message=(
                                f"GRN '{grn.grn_number}' line {gl.line_number} UOM '{gl.uom}' cannot be "
                                f"converted deterministically to PO line UOM '{po_line.uom}'."
                            ),
                            blocks_payable=True,
                            evidence_refs=[po_line_ref, bad_ref],
                        )
                    )
                    continue

            total_received += grn_line_qty
            grn_ref = EvidenceRef(
                entity_type="GRN_LINE",
                entity_id=str(gl.id),
                reference_code=f"{grn.grn_number}#L{gl.line_number}",
                source_system_id=str(grn.source_system_id),
                external_record_id=grn.external_record_id,
                evidence_state="VERIFIED",
                note=f"received={grn_line_qty} {po_line.uom}",
            )
            line_refs.append(grn_ref)

            # Collect inspections tied to this GRN line (or GRN-level if single-line GRN)
            candidate_lots = list(inspections_by_grn_line.get(gl.id, []))
            if not candidate_lots and len(grn_lines_by_grn.get(grn.id, [])) == 1:
                candidate_lots = list(grn_level_inspections.get(grn.id, []))

            active_lots = []
            for lot in candidate_lots:
                if lot.id in superseded_ids or lot.disposition == "SUPERSEDED" or not lot.is_latest:
                    superseded_count += 1
                else:
                    active_lots.append(lot)

            # Re-inspection lineage safety check: never blindly sum overlapping active lots without supersession
            if len(active_lots) > 1:
                combined_inspected = sum((dec_qty(l.inspected_qty) for l in active_lots), ZERO)
                if combined_inspected > grn_line_qty:
                    ambiguous_lineage = True
                    output.has_ambiguous_lineage = True
                    grn_pending_flag[grn.id] = True
                    raw_pending += grn_line_qty
                    lot_refs = [
                        EvidenceRef(
                            entity_type="QUALITY_INSPECTION",
                            entity_id=str(l.id),
                            reference_code=l.inspection_lot_number,
                            source_system_id=str(l.source_system_id),
                            external_record_id=l.external_record_id,
                            evidence_state="CONTRADICTORY",
                            note=f"inspected={l.inspected_qty}, accepted={l.accepted_qty}, rejected={l.rejected_qty}",
                        )
                        for l in active_lots
                    ]
                    line_refs.extend(lot_refs)
                    output.unresolved_conditions.append(
                        UnresolvedCondition(
                            code="COND-AMBIGUOUS-INSPECTION-LINEAGE",
                            category="QUALITY",
                            severity="HIGH",
                            classification="DATA_QUALITY_ISSUE",
                            message=(
                                f"Multiple active QMS inspection lots on '{grn.grn_number}' exceed received "
                                f"quantity ({combined_inspected} > {grn_line_qty}) without supersession lineage. "
                                "Classified as quality-pending rather than double counting."
                            ),
                            blocks_payable=False,
                            evidence_refs=[grn_ref, *lot_refs],
                        )
                    )
                    continue

            completed_lots = [l for l in active_lots if l.disposition != "PENDING_INSPECTION"]
            if not completed_lots:
                if not po_line.inspection_required and grn.source_inspection_status == "NOT_REQUIRED":
                    raw_accepted += grn_line_qty
                    inspected_grn_ids_for_line.add(grn.id)
                else:
                    # Strictly quality-pending — NEVER count uninspected GRN delivery as accepted!
                    raw_pending += grn_line_qty
                    grn_pending_flag[grn.id] = True
                    missing_qms_ref = EvidenceRef(
                        entity_type="QUALITY_INSPECTION",
                        entity_id=None,
                        reference_code=f"PENDING_QMS:{grn.grn_number}",
                        evidence_state="MISSING",
                        note=f"No completed QMS inspection recorded for {grn.grn_number} ({grn_line_qty} {po_line.uom}).",
                    )
                    line_refs.append(missing_qms_ref)
                    output.unresolved_conditions.append(
                        UnresolvedCondition(
                            code="COND-QUALITY-INSPECTION-PENDING",
                            category="QUALITY",
                            severity="MEDIUM",
                            classification="INSUFFICIENT_EVIDENCE",
                            message=(
                                f"GRN '{grn.grn_number}' ({grn_line_qty} {po_line.uom}) is awaiting QMS "
                                "quality inspection; quantity held as quality-pending."
                            ),
                            blocks_payable=False,
                            evidence_refs=[grn_ref, missing_qms_ref],
                        )
                    )
                continue

            # Valid completed QMS inspection(s) — verify UOM & accumulate without exceeding grn_line_qty
            lot_acc_sum = ZERO
            lot_rej_sum = ZERO
            for lot in completed_lots:
                lot_factor = Decimal("1")
                if lot.uom != po_line.uom:
                    exact_f = EXACT_UOM_CONVERSIONS.get((lot.uom, po_line.uom))
                    if exact_f is None:
                        uom_mismatch = True
                        output.has_uom_mismatch = True
                        grn_pending_flag[grn.id] = True
                        raw_pending += grn_line_qty
                        output.unresolved_conditions.append(
                            UnresolvedCondition(
                                code="COND-UOM-MISMATCH",
                                category="QUALITY",
                                severity="HIGH",
                                classification="DATA_QUALITY_ISSUE",
                                message=(
                                    f"QMS lot '{lot.inspection_lot_number}' UOM '{lot.uom}' is incompatible "
                                    f"with PO line UOM '{po_line.uom}'."
                                ),
                                blocks_payable=True,
                                evidence_refs=[grn_ref],
                            )
                        )
                        lot_acc_sum = ZERO
                        lot_rej_sum = ZERO
                        break
                    lot_factor = exact_f

                lot_acc_sum += dec_qty(lot.accepted_qty * lot_factor)
                lot_rej_sum += dec_qty(lot.rejected_qty * lot_factor)
                line_refs.append(
                    EvidenceRef(
                        entity_type="QUALITY_INSPECTION",
                        entity_id=str(lot.id),
                        reference_code=lot.inspection_lot_number,
                        source_system_id=str(lot.source_system_id),
                        external_record_id=lot.external_record_id,
                        evidence_state="VERIFIED",
                        note=(
                            f"disposition={lot.disposition}, accepted={lot.accepted_qty}, "
                            f"rejected={lot.rejected_qty}"
                        ),
                    )
                )

            if uom_mismatch:
                continue

            bounded_acc = min(lot_acc_sum, grn_line_qty)
            bounded_rej = min(lot_rej_sum, clamp_nonnegative(grn_line_qty - bounded_acc))
            bounded_pend = clamp_nonnegative(grn_line_qty - bounded_acc - bounded_rej)

            raw_accepted += bounded_acc
            raw_rejected += bounded_rej
            raw_pending += bounded_pend

            if bounded_pend > ZERO:
                grn_pending_flag[grn.id] = True
            else:
                inspected_grn_ids_for_line.add(grn.id)

            for ncr in ncrs_by_grn_id.get(grn.id, []):
                line_refs.append(
                    EvidenceRef(
                        entity_type="NCR",
                        entity_id=str(ncr.id),
                        reference_code=ncr.ncr_number,
                        source_system_id=str(ncr.source_system_id),
                        external_record_id=ncr.external_record_id,
                        evidence_state="VERIFIED",
                        note=f"severity={ncr.severity}, rejected={ncr.rejected_qty}",
                    )
                )

        # Disjoint partition of ordered_qty with separate over_delivered_qty
        total_received = dec_qty(total_received)
        over_delivered = dec_qty(clamp_nonnegative(total_received - ordered_qty))
        undelivered = dec_qty(clamp_nonnegative(ordered_qty - total_received))

        within_ordered = min(total_received, ordered_qty)
        accepted_within_ordered = dec_qty(min(raw_accepted, within_ordered))
        rem_within = clamp_nonnegative(within_ordered - accepted_within_ordered)
        rejected_within_ordered = dec_qty(min(raw_rejected, rem_within))
        rem_within = clamp_nonnegative(rem_within - rejected_within_ordered)
        pending_within_ordered = dec_qty(rem_within)

        # Mathematical safety assertion: ordered == accepted + rejected + pending + undelivered
        assert (
            accepted_within_ordered + rejected_within_ordered + pending_within_ordered + undelivered
            == ordered_qty
        ), "Quantity partition invariant violated"

        rec = LineQuantityReconciliation(
            po_line_id=po_line.id,
            line_number=po_line.line_number,
            material_sku=po_line.material_sku,
            uom=po_line.uom,
            ordered_qty=ordered_qty,
            received_qty=total_received,
            accepted_qty=accepted_within_ordered,
            rejected_qty=rejected_within_ordered,
            quality_pending_qty=pending_within_ordered,
            undelivered_qty=undelivered,
            over_delivered_qty=over_delivered,
            total_qms_accepted_qty=dec_qty(raw_accepted),
            total_qms_rejected_qty=dec_qty(raw_rejected),
            posted_grn_count=len(posted_grn_ids_for_line),
            inspected_grn_count=len(inspected_grn_ids_for_line),
            superseded_inspection_count=superseded_count,
            ambiguous_inspection_lineage=ambiguous_lineage,
            uom_mismatch_detected=uom_mismatch,
            evidence_refs=line_refs,
        )
        output.lines.append(rec)
        output.by_po_line_id[po_line.id] = rec

        trace.record(
            formula_id="QTY_PARTITION_V1",
            inputs={
                "poLineNumber": po_line.line_number,
                "sku": po_line.material_sku,
                "orderedQty": ordered_qty,
                "receivedQty": total_received,
                "acceptedQty": accepted_within_ordered,
                "rejectedQty": rejected_within_ordered,
                "qualityPendingQty": pending_within_ordered,
                "undeliveredQty": undelivered,
                "overDeliveredQty": over_delivered,
            },
            output_amount=accepted_within_ordered,
            source_refs=line_refs,
            currency=po_line.uom,
            precision="QUANTITY(18,4)",
        )

    for g in posted_grns:
        if not grn_pending_flag.get(g.id, True) and len(grn_lines_by_grn.get(g.id, [])) > 0:
            fully_inspected_grn_ids.add(g.id)
    output.fully_inspected_grns = len(fully_inspected_grn_ids)

    return output
