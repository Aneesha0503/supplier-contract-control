"""Deterministic Service Delivery & Acceptance Reconciliation (Task 2D.2b).

Enforces the Task 2D.2a disjoint line invariant:
  `accepted_qty + rejected_qty + pending_qty = submitted_qty`

Handles:
- Multiple SES per work order, supersession (`is_latest`), and `REVERSED`/`SUPERSEDED` sheets.
- Duplicate SES and duplicate SES line detection (never double-counts accepted qty).
- Milestones (accepted/pending/rejected, missing deliverable evidence).
- Timesheets (approved vs submitted hours, overtime/holiday hours, unapproved count, mismatch).
- Completion certificate / supporting document checks.
- Service period validation against contract effective dates.
- Fixed-fee and milestone-based services without forcing arbitrary unit quantities.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional
from uuid import UUID

from app.core.money import quantize_pct
from app.modules.assurance.models import EvidenceRef, UnresolvedCondition, ZERO
from app.modules.assurance.services.evidence_loader import LoadedServiceEvidence
from app.modules.assurance.services.schemas import (
    ServiceDeliverySummary,
    ServiceLineAcceptance,
)
from app.modules.assurance.services.service_calculator import (
    NON_QUANTITY_BILLING_MODELS,
    TraceCollector,
    clamp_nonnegative,
    dec_qty,
    normalize_uom,
    period_within,
    sum_decimals,
)


@dataclass
class AcceptanceReconciliationOutput:
    summary: ServiceDeliverySummary
    active_lines_by_id: dict[UUID, ServiceLineAcceptance] = field(default_factory=dict)
    duplicate_ses_ids: set[UUID] = field(default_factory=set)
    unresolved_conditions: list[UnresolvedCondition] = field(default_factory=list)
    accepted_qty_by_po_line: dict[UUID, Decimal] = field(default_factory=dict)
    rejected_qty_by_po_line: dict[UUID, Decimal] = field(default_factory=dict)
    pending_qty_by_po_line: dict[UUID, Decimal] = field(default_factory=dict)
    submitted_qty_by_po_line: dict[UUID, Decimal] = field(default_factory=dict)


def reconcile_service_acceptance(
    evidence: LoadedServiceEvidence,
    *,
    trace: TraceCollector,
    governing_currency: str,
    as_of: Optional[datetime] = None,
) -> AcceptanceReconciliationOutput:
    eval_now = as_of or datetime.now(timezone.utc)
    as_of_date = eval_now.date()
    wo = evidence.work_order
    billing_model = wo.billing_model if wo is not None else "TIME_AND_MATERIALS"
    is_qty_based = billing_model not in NON_QUANTITY_BILLING_MODELS

    summary = ServiceDeliverySummary(
        is_quantity_based=is_qty_based,
        billing_model=billing_model,
    )
    out = AcceptanceReconciliationOutput(summary=summary)

    # Index documents linked to SES or WO for completion evidence check
    docs_by_ses: set[UUID] = {d.service_entry_sheet_id for d in evidence.documents if d.service_entry_sheet_id}
    docs_by_wo: set[UUID] = {d.work_order_id for d in evidence.documents if d.work_order_id}
    docs_by_ms: set[UUID] = {d.milestone_id for d in evidence.documents if d.milestone_id}
    doc_ids: set[UUID] = {d.id for d in evidence.documents}

    # Index lines by SES
    lines_by_ses: dict[UUID, list] = {}
    for ln in evidence.entry_lines:
        lines_by_ses.setdefault(ln.service_entry_sheet_id, []).append(ln)

    # Determine superseded IDs explicitly
    superseded_ids: set[UUID] = {
        s.supersedes_ses_id for s in evidence.entry_sheets if s.supersedes_ses_id is not None
    }

    # Filter & detect duplicate SES headers
    seen_ses_keys: dict[tuple, UUID] = {}
    seen_line_keys: dict[tuple, UUID] = {}
    active_uoms: set[str] = set()
    active_hr_submitted = ZERO

    for ses in evidence.entry_sheets:
        ses_ref = EvidenceRef(
            entity_type="SERVICE_ENTRY_SHEET",
            entity_id=str(ses.id),
            reference_code=ses.ses_number,
            source_system_id=str(ses.source_system_id),
            external_record_id=ses.external_record_id,
            evidence_state="VERIFIED" if ses.acceptance_status == "ACCEPTED" else "UNVERIFIED",
        )
        if not ses.is_latest or ses.id in superseded_ids or ses.acceptance_status == "SUPERSEDED":
            summary.superseded_ses_count += 1
            continue
        if ses.acceptance_status == "REVERSED":
            summary.reversed_ses_count += 1
            continue

        # Scope check: when evaluating a single SES, still detect duplicates against siblings,
        # but only accumulate lines belonging to target_entry_sheet (plus flag duplicate if sibling came first)
        is_in_scope = (
            evidence.evaluation_scope != "SERVICE_ENTRY_SHEET"
            or evidence.target_entry_sheet is None
            or ses.id == evidence.target_entry_sheet.id
        )

        # Duplicate SES fingerprint: same supplier, WO, period, and submitted amount
        ses_dup_key = (
            ses.supplier_id,
            ses.work_order_id,
            ses.service_period_start,
            ses.service_period_end,
            str(ses.source_submitted_amount),
        )
        is_dup_ses = False
        dup_of_ses_id: Optional[UUID] = None
        if ses_dup_key in seen_ses_keys and seen_ses_keys[ses_dup_key] != ses.id:
            is_dup_ses = True
            dup_of_ses_id = seen_ses_keys[ses_dup_key]
            out.duplicate_ses_ids.add(ses.id)
            summary.duplicate_ses_count += 1
            out.unresolved_conditions.append(
                UnresolvedCondition(
                    code="COND-SVC-DUPLICATE-SES",
                    category="EVIDENCE",
                    severity="HIGH",
                    classification="FINANCIAL_DISCREPANCY",
                    message=(
                        f"Service entry sheet '{ses.ses_number}' duplicates an earlier active SES "
                        f"for period {ses.service_period_start}..{ses.service_period_end}; "
                        "excluded from accepted quantity totals."
                    ),
                    blocks_payable=False,
                    evidence_refs=[ses_ref],
                )
            )
        else:
            seen_ses_keys[ses_dup_key] = ses.id

        if not is_in_scope:
            continue

        summary.active_ses_count += 1

        # Service period vs contract effective dates
        if evidence.contract is not None and evidence.contract.effective_date:
            c_start: date = evidence.contract.effective_date
            c_end: date = evidence.contract.expiration_date or date.max
            if not period_within(ses.service_period_start, ses.service_period_end, c_start, c_end):
                summary.service_period_mismatch_count += 1
                out.unresolved_conditions.append(
                    UnresolvedCondition(
                        code="COND-SVC-SES-PERIOD-OUTSIDE-CONTRACT",
                        category="CONTRACT",
                        severity="HIGH",
                        classification="FINANCIAL_DISCREPANCY",
                        message=(
                            f"SES '{ses.ses_number}' service period ({ses.service_period_start}.."
                            f"{ses.service_period_end}) falls outside contract term ({c_start}..{c_end})."
                        ),
                        blocks_payable=False,
                        evidence_refs=[ses_ref],
                    )
                )

        # Completion evidence check for accepted SES
        has_cert = (
            (ses.completion_certificate_doc_id is not None and ses.completion_certificate_doc_id in doc_ids)
            or ses.id in docs_by_ses
            or (ses.work_order_id is not None and ses.work_order_id in docs_by_wo)
        )
        if ses.acceptance_status in ("ACCEPTED", "PARTIALLY_ACCEPTED") and not has_cert:
            summary.missing_completion_evidence_count += 1
            out.unresolved_conditions.append(
                UnresolvedCondition(
                    code="COND-SVC-MISSING-COMPLETION-CERT",
                    category="EVIDENCE",
                    severity="MEDIUM",
                    classification="INSUFFICIENT_EVIDENCE",
                    message=f"SES '{ses.ses_number}' is {ses.acceptance_status} without a linked completion certificate or supporting document.",
                    blocks_payable=False,
                    evidence_refs=[ses_ref],
                )
            )

        for ln in lines_by_ses.get(ses.id, []):
            norm_uom = normalize_uom(ln.uom or ln.source_uom)
            sub_q = dec_qty(ln.submitted_qty)
            acc_q = dec_qty(ln.accepted_qty)
            rej_q = dec_qty(ln.rejected_qty)
            pend_q = dec_qty(ln.pending_qty)

            # Defensive check of disjoint partition invariant
            if acc_q + rej_q + pend_q != sub_q:
                out.unresolved_conditions.append(
                    UnresolvedCondition(
                        code="COND-SVC-INVALID-QTY-PARTITION",
                        category="EVIDENCE",
                        severity="CRITICAL",
                        classification="DATA_QUALITY_ISSUE",
                        message=(
                            f"SES '{ses.ses_number}' line {ln.line_number} violates disjoint invariant "
                            f"({acc_q} + {rej_q} + {pend_q} != {sub_q})."
                        ),
                        blocks_payable=True,
                        evidence_refs=[ses_ref],
                    )
                )

            # Duplicate line check (by external_line_id or natural key across distinct SES or duplicate SES)
            line_dup_key = (
                ses.service_period_start,
                ses.service_period_end,
                ln.service_code.strip().upper(),
                norm_uom,
                str(sub_q),
                str(ln.source_unit_rate),
                str(ln.purchase_order_line_id) if ln.purchase_order_line_id else "",
                str(ln.milestone_id) if ln.milestone_id else "",
            )
            is_dup_line = is_dup_ses
            dup_of_line_id: Optional[UUID] = dup_of_ses_id
            if not is_dup_line and line_dup_key in seen_line_keys:
                prev_ses_id, prev_line_id = seen_line_keys[line_dup_key]  # type: ignore[misc]
                if prev_ses_id != ses.id:
                    is_dup_line = True
                    dup_of_line_id = prev_line_id
                    summary.duplicate_ses_line_count += 1
                    out.unresolved_conditions.append(
                        UnresolvedCondition(
                            code="COND-SVC-DUPLICATE-SES-LINE",
                            category="EVIDENCE",
                            severity="HIGH",
                            classification="FINANCIAL_DISCREPANCY",
                            message=(
                                f"SES '{ses.ses_number}' line {ln.line_number} ({ln.service_code}, qty={sub_q}) "
                                "duplicates an active line on another SES for the same period; excluded from totals."
                            ),
                            blocks_payable=False,
                            evidence_refs=[ses_ref],
                        )
                    )
            elif not is_dup_line:
                seen_line_keys[line_dup_key] = (ses.id, ln.id)  # type: ignore[assignment]

            if is_dup_ses:
                summary.duplicate_ses_line_count += 1

            line_ref = EvidenceRef(
                entity_type="SERVICE_ENTRY_LINE",
                entity_id=str(ln.id),
                reference_code=f"{ses.ses_number}#L{ln.line_number}",
                source_system_id=str(ses.source_system_id),
                external_record_id=ln.external_line_id or ses.external_record_id,
                evidence_state="INVALID" if is_dup_line else ("VERIFIED" if acc_q > ZERO else "UNVERIFIED"),
            )
            dto = ServiceLineAcceptance(
                service_entry_sheet_id=ses.id,
                service_entry_line_id=ln.id,
                ses_number=ses.ses_number,
                line_number=ln.line_number,
                service_code=ln.service_code.strip().upper(),
                role_or_skill_tier=ln.role_or_skill_tier,
                uom=norm_uom,
                source_uom=ln.source_uom,
                submitted_qty=sub_q,
                accepted_qty=acc_q,
                rejected_qty=rej_q,
                pending_qty=pend_q,
                source_unit_rate=ln.source_unit_rate,
                normalized_line_amount=ln.normalized_line_amount,
                currency=ln.currency,
                purchase_order_line_id=ln.purchase_order_line_id,
                milestone_id=ln.milestone_id,
                rate_card_id=ln.rate_card_id,
                service_period_start=ses.service_period_start,
                service_period_end=ses.service_period_end,
                is_duplicate=is_dup_line,
                duplicate_of_id=dup_of_line_id,
                evidence_refs=[ses_ref, line_ref],
            )
            summary.lines.append(dto)

            if not is_dup_line:
                out.active_lines_by_id[ln.id] = dto
                active_uoms.add(norm_uom)
                if norm_uom == "HR":
                    active_hr_submitted += sub_q
                summary.submitted_qty += sub_q
                summary.accepted_qty += acc_q
                summary.rejected_qty += rej_q
                summary.pending_qty += pend_q
                if ln.purchase_order_line_id is not None:
                    pid = ln.purchase_order_line_id
                    out.submitted_qty_by_po_line[pid] = out.submitted_qty_by_po_line.get(pid, ZERO) + sub_q
                    out.accepted_qty_by_po_line[pid] = out.accepted_qty_by_po_line.get(pid, ZERO) + acc_q
                    out.rejected_qty_by_po_line[pid] = out.rejected_qty_by_po_line.get(pid, ZERO) + rej_q
                    out.pending_qty_by_po_line[pid] = out.pending_qty_by_po_line.get(pid, ZERO) + pend_q

    summary.submitted_qty = dec_qty(summary.submitted_qty)
    summary.accepted_qty = dec_qty(summary.accepted_qty)
    summary.rejected_qty = dec_qty(summary.rejected_qty)
    summary.pending_qty = dec_qty(summary.pending_qty)

    if len(active_uoms) == 1:
        summary.uom = next(iter(active_uoms))
    elif len(active_uoms) > 1:
        summary.uom = "MIXED"

    # Authorized quantity from linked SERVICE PO line(s) (only for quantity-based billing)
    service_po_lines = [pl for pl in evidence.po_lines if pl.line_type in ("SERVICE", "MIXED") or (wo and wo.purchase_order_line_id == pl.id)]
    if wo and wo.purchase_order_line_id:
        service_po_lines = [pl for pl in service_po_lines if pl.id == wo.purchase_order_line_id]

    if is_qty_based and service_po_lines:
        po_uoms = {normalize_uom(pl.uom) for pl in service_po_lines}
        if len(po_uoms) == 1 and (summary.uom is None or summary.uom == next(iter(po_uoms))):
            auth_q = sum_decimals((pl.ordered_qty for pl in service_po_lines))
            summary.authorized_qty = auth_q
            summary.uom = next(iter(po_uoms))
            summary.remaining_authorized_qty = clamp_nonnegative(auth_q - summary.accepted_qty)
            summary.excess_submitted_qty = clamp_nonnegative(summary.submitted_qty - auth_q)
            if auth_q > ZERO:
                summary.completion_pct = quantize_pct((summary.accepted_qty / auth_q) * Decimal("100"))
        elif len(po_uoms) == 1:
            # UOM differs between PO and SES; track PO authorized qty separately without fabricating completion
            summary.authorized_qty = sum_decimals((pl.ordered_qty for pl in service_po_lines))
    elif is_qty_based and wo is not None and wo.estimated_amount is None and not service_po_lines:
        summary.commitment_unestablished = True

    # Milestones
    for ms in evidence.milestones:
        summary.milestones_total += 1
        ms_has_doc = (ms.deliverable_doc_id is not None and ms.deliverable_doc_id in doc_ids) or ms.id in docs_by_ms
        if ms.acceptance_status == "ACCEPTED" and ms.accepted_at is not None:
            summary.milestones_accepted += 1
            if not ms_has_doc:
                summary.milestones_without_evidence += 1
                out.unresolved_conditions.append(
                    UnresolvedCondition(
                        code="COND-SVC-MILESTONE-NO-EVIDENCE",
                        category="EVIDENCE",
                        severity="MEDIUM",
                        classification="INSUFFICIENT_EVIDENCE",
                        message=f"Milestone '{ms.milestone_code}' is ACCEPTED without linked deliverable document.",
                        blocks_payable=False,
                        evidence_refs=[
                            EvidenceRef(
                                entity_type="SERVICE_MILESTONE",
                                entity_id=str(ms.id),
                                reference_code=ms.milestone_code,
                                evidence_state="UNVERIFIED",
                            )
                        ],
                    )
                )
        elif ms.acceptance_status == "REJECTED":
            summary.milestones_rejected += 1
        elif ms.acceptance_status == "PENDING":
            summary.milestones_pending += 1

        summary.milestone_details.append(
            {
                "milestoneId": str(ms.id),
                "milestoneCode": ms.milestone_code,
                "title": ms.title,
                "plannedAmount": str(ms.planned_amount),
                "currency": ms.currency,
                "milestoneStatus": ms.milestone_status,
                "acceptanceStatus": ms.acceptance_status,
                "acceptedAt": ms.accepted_at.isoformat() if ms.accepted_at else None,
                "hasDeliverableEvidence": ms_has_doc,
            }
        )

    if not is_qty_based and summary.milestones_total > 0:
        summary.completion_pct = quantize_pct(
            (Decimal(summary.milestones_accepted) / Decimal(summary.milestones_total)) * Decimal("100")
        )
    elif not is_qty_based and summary.submitted_qty > ZERO:
        summary.completion_pct = quantize_pct((summary.accepted_qty / summary.submitted_qty) * Decimal("100"))
    elif not is_qty_based and wo is not None and wo.estimated_amount is None and not service_po_lines and summary.milestones_total == 0:
        summary.commitment_unestablished = True

    # Timesheets
    for ts in evidence.timesheets:
        if ts.approval_status == "SUPERSEDED":
            continue
        summary.timesheet_submitted_hours += ts.submitted_hours
        summary.timesheet_overtime_hours += ts.overtime_hours
        summary.timesheet_holiday_hours += ts.holiday_hours
        if ts.approval_status == "APPROVED":
            summary.timesheet_approved_hours += ts.approved_hours
        elif ts.approval_status == "SUBMITTED":
            summary.timesheet_unapproved_count += 1

    summary.timesheet_submitted_hours = dec_qty(summary.timesheet_submitted_hours)
    summary.timesheet_approved_hours = dec_qty(summary.timesheet_approved_hours)
    summary.timesheet_overtime_hours = dec_qty(summary.timesheet_overtime_hours)
    summary.timesheet_holiday_hours = dec_qty(summary.timesheet_holiday_hours)

    if evidence.timesheets and active_hr_submitted > ZERO:
        summary.timesheet_mismatch_hours = dec_qty(abs(active_hr_submitted - summary.timesheet_approved_hours))
        if summary.timesheet_mismatch_hours > ZERO:
            out.unresolved_conditions.append(
                UnresolvedCondition(
                    code="COND-SVC-TIMESHEET-MISMATCH",
                    category="EVIDENCE",
                    severity="HIGH",
                    classification="FINANCIAL_DISCREPANCY",
                    message=(
                        f"SES submitted hours ({active_hr_submitted}) differ from approved timesheet hours "
                        f"({summary.timesheet_approved_hours}) by {summary.timesheet_mismatch_hours} HR."
                    ),
                    blocks_payable=False,
                )
            )

    # F1: Source-backed fulfillment status classification
    overdue_ms = [
        m for m in evidence.milestones
        if m.acceptance_status not in ("ACCEPTED", "WAIVED") and m.planned_due_date < as_of_date
    ]
    open_ms = [m for m in evidence.milestones if m.acceptance_status not in ("ACCEPTED", "WAIVED")]
    summary.overdue_milestone_count = len(overdue_ms)
    has_remaining_qty = summary.remaining_authorized_qty is not None and summary.remaining_authorized_qty > ZERO
    has_open_ms = len(open_ms) > 0

    due_candidates: list[date] = []
    if wo is not None and wo.scheduled_end_at is not None:
        due_candidates.append(wo.scheduled_end_at.date())
    if evidence.purchase_order is not None and evidence.purchase_order.expected_delivery_date is not None:
        due_candidates.append(evidence.purchase_order.expected_delivery_date)
    for pl in service_po_lines:
        if pl.expected_delivery_date is not None:
            due_candidates.append(pl.expected_delivery_date)
    due_date_used = min(due_candidates) if due_candidates else None
    summary.due_date_used = due_date_used
    start_date_used = wo.scheduled_start_at.date() if (wo is not None and wo.scheduled_start_at is not None) else None
    contract_expired = evidence.contract is not None and evidence.contract.expiration_date < as_of_date

    if not has_remaining_qty and not has_open_ms:
        summary.fulfillment_status = "FULFILLED"
    elif contract_expired:
        summary.fulfillment_status = "EXPIRED_SERVICE_COMMITMENT"
    elif overdue_ms:
        summary.fulfillment_status = "CONTRACTUALLY_MISSED_MILESTONE"
        summary.due_date_used = min(m.planned_due_date for m in overdue_ms)
    elif start_date_used is not None and start_date_used > as_of_date and summary.submitted_qty == ZERO:
        summary.fulfillment_status = "WORK_NOT_YET_DUE"
    elif due_date_used is not None:
        summary.fulfillment_status = "OVERDUE_WORK" if due_date_used < as_of_date else "WORK_IN_PROGRESS"
    elif has_open_ms:
        summary.fulfillment_status = "WORK_IN_PROGRESS"
        summary.due_date_used = min(m.planned_due_date for m in open_ms)
    else:
        summary.fulfillment_status = "MISSING_CONTRACTUAL_DEADLINE"

    trace.record(
        formula_id="SVC_ACCEPTANCE_SUMMARY",
        inputs={
            "billingModel": billing_model,
            "isQuantityBased": is_qty_based,
            "authorizedQty": str(summary.authorized_qty) if summary.authorized_qty is not None else None,
            "submittedQty": summary.submitted_qty,
            "acceptedQty": summary.accepted_qty,
            "rejectedQty": summary.rejected_qty,
            "pendingQty": summary.pending_qty,
            "activeSesCount": summary.active_ses_count,
            "duplicateSesCount": summary.duplicate_ses_count,
            "milestonesAccepted": summary.milestones_accepted,
            "milestonesTotal": summary.milestones_total,
        },
        output_amount=summary.accepted_qty,
        currency=governing_currency,
    )
    return out
