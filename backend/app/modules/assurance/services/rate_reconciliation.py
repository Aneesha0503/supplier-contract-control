"""Deterministic Contractual Rate & Pricing Reconciliation (Task 2D.2b).

Resolves rates deterministically by service date, service code, billing unit, billing model,
location (`plant_id`), overtime/holiday multipliers, and tiered schedules.
Reuses `Contract.price_schedule` when no matching `service_rate_cards` exist.
NEVER picks a rate merely because it is the latest record.
Blocks authoritative payable for affected exposure when rates conflict, are missing, expired,
future-effective, or have incompatible UOMs.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID

from app.core.money import quantize_ledger, quantize_pct
from app.models.services import ServiceRateCard
from app.modules.assurance.models import EvidenceRef, PCT_ZERO, UnresolvedCondition, ZERO
from app.modules.assurance.services.acceptance_reconciliation import AcceptanceReconciliationOutput
from app.modules.assurance.services.evidence_loader import LoadedServiceEvidence
from app.modules.assurance.services.schemas import ServiceRateResolution
from app.modules.assurance.services.service_calculator import (
    TraceCollector,
    billing_model_compatible,
    compute_percentage_variance,
    compute_tiered_unit_rate,
    compute_variance_amount,
    convert_unit_rate_exact,
    normalize_uom,
    periods_overlap,
    safe_decimal,
)


@dataclass
class RateReconciliationOutput:
    resolutions: list[ServiceRateResolution] = field(default_factory=list)
    by_ses_line_id: dict[UUID, ServiceRateResolution] = field(default_factory=dict)
    by_invoice_line_id: dict[UUID, ServiceRateResolution] = field(default_factory=dict)
    by_po_line_id: dict[UUID, ServiceRateResolution] = field(default_factory=dict)
    unresolved_conditions: list[UnresolvedCondition] = field(default_factory=list)
    has_overlapping_rate_cards: bool = False
    has_overtime_discrepancy: bool = False
    has_tiered_discrepancy: bool = False
    has_location_discrepancy: bool = False


def _detect_overlapping_rate_cards(rate_cards: list[ServiceRateCard]) -> list[tuple[ServiceRateCard, ServiceRateCard]]:
    active = [rc for rc in rate_cards if rc.activation_state == "VERIFIED_ACTIVE"]
    overlaps: list[tuple[ServiceRateCard, ServiceRateCard]] = []
    for i in range(len(active)):
        a = active[i]
        for j in range(i + 1, len(active)):
            b = active[j]
            if (
                a.service_code.strip().upper() == b.service_code.strip().upper()
                and normalize_uom(a.billing_unit) == normalize_uom(b.billing_unit)
                and a.plant_id == b.plant_id
            ):
                if periods_overlap(
                    a.effective_from,
                    a.effective_to or date.max,
                    b.effective_from,
                    b.effective_to or date.max,
                ):
                    overlaps.append((a, b))
    return overlaps


def _match_price_schedule(
    price_schedule: Any, service_code: str, target_uom: str
) -> list[tuple[Decimal, str, dict[str, Any]]]:
    if not isinstance(price_schedule, list) or not service_code:
        return []
    code_up = service_code.strip().upper()
    hits: list[tuple[Decimal, str, dict[str, Any]]] = []
    for entry in price_schedule:
        if not isinstance(entry, dict):
            continue
        key_raw = (
            entry.get("serviceCode")
            or entry.get("service_code")
            or entry.get("skuCode")
            or entry.get("materialSku")
            or entry.get("sku")
        )
        if not key_raw or str(key_raw).strip().upper() != code_up:
            continue
        price_val = None
        for pk in ("contractedRate", "contractedUnitPriceUsd", "contractedUnitPrice", "unitPrice", "rate"):
            if entry.get(pk) is not None:
                price_val = safe_decimal(entry.get(pk), None)
                if price_val is not None:
                    break
        if price_val is None:
            continue
        entry_uom = normalize_uom(str(entry.get("billingUnit") or entry.get("uom") or target_uom))
        hits.append((quantize_ledger(price_val), entry_uom, entry))
    return hits


def _resolve_single_rate(
    *,
    evidence: LoadedServiceEvidence,
    target_key: str,
    service_code: str,
    service_date: Optional[date],
    target_uom: str,
    billing_model: str,
    plant_id: Optional[UUID],
    governing_currency: str,
    quantity: Decimal,
    explicit_rate_card_id: Optional[UUID],
    source_unit_rate: Optional[Decimal],
    po_unit_rate: Optional[Decimal],
    is_overtime: bool,
    is_holiday: bool,
    unresolved: list[UnresolvedCondition],
) -> ServiceRateResolution:
    code_up = (service_code or "").strip().upper()
    norm_uom = normalize_uom(target_uom)
    default_tol = quantize_pct(evidence.org_settings.price_variance_tolerance_pct)

    res = ServiceRateResolution(
        target_key=target_key,
        service_code=code_up,
        service_date=service_date,
        billing_unit=norm_uom,
        billing_model=billing_model,
        plant_id=plant_id,
        currency=governing_currency,
        resolution_status="MISSING",
        rate_basis="UNRESOLVED",
        authoritative_rate=None,
        max_tolerance_pct=default_tol,
        po_unit_rate=quantize_ledger(po_unit_rate) if po_unit_rate is not None else None,
        source_unit_rate=quantize_ledger(source_unit_rate) if source_unit_rate is not None else None,
        blocks_payable=True,
    )

    # 1. Gather candidate VERIFIED_ACTIVE rate cards
    active_cards = [rc for rc in evidence.rate_cards if rc.activation_state == "VERIFIED_ACTIVE"]
    if explicit_rate_card_id is not None:
        code_matches = [rc for rc in active_cards if rc.id == explicit_rate_card_id]
        if not code_matches:
            # Also check if explicit card exists with same code or is non-active
            all_explicit = [rc for rc in evidence.rate_cards if rc.id == explicit_rate_card_id]
            if all_explicit:
                rc0 = all_explicit[0]
                res.notes.append(f"Explicit rate card '{rc0.rate_card_code}' is {rc0.activation_state}, not VERIFIED_ACTIVE.")
                code_matches = []
    else:
        code_matches = [rc for rc in active_cards if rc.service_code.strip().upper() == code_up] if code_up else []

    if code_matches:
        if service_date is None:
            res.resolution_status = "MISSING"
            res.notes.append("Service date unavailable; cannot validate rate card effective window.")
            unresolved.append(
                UnresolvedCondition(
                    code="COND-SVC-RATE-NO-SERVICE-DATE",
                    category="CONTRACT",
                    severity="HIGH",
                    classification="INSUFFICIENT_EVIDENCE",
                    message=f"Cannot resolve effective rate card for '{code_up}' without a service date.",
                    blocks_payable=True,
                )
            )
            return res

        date_valid = [
            rc for rc in code_matches
            if rc.effective_from <= service_date and (rc.effective_to is None or service_date <= rc.effective_to)
        ]
        if not date_valid:
            if all(rc.effective_to is not None and rc.effective_to < service_date for rc in code_matches):
                res.resolution_status = "EXPIRED"
                res.notes.append(f"All rate cards for '{code_up}' expired prior to {service_date}.")
                unresolved.append(
                    UnresolvedCondition(
                        code="COND-SVC-RATE-CARD-EXPIRED",
                        category="CONTRACT",
                        severity="HIGH",
                        classification="FINANCIAL_DISCREPANCY",
                        message=f"Rate card for '{code_up}' expired before service date {service_date}; payable blocked.",
                        blocks_payable=True,
                    )
                )
            elif all(rc.effective_from > service_date for rc in code_matches):
                res.resolution_status = "FUTURE_EFFECTIVE"
                res.notes.append(f"Rate card(s) for '{code_up}' are not yet effective on {service_date}.")
                unresolved.append(
                    UnresolvedCondition(
                        code="COND-SVC-RATE-CARD-FUTURE",
                        category="CONTRACT",
                        severity="HIGH",
                        classification="FINANCIAL_DISCREPANCY",
                        message=f"Rate card for '{code_up}' is future-effective relative to {service_date}; payable blocked.",
                        blocks_payable=True,
                    )
                )
            else:
                res.resolution_status = "EXPIRED"
                res.notes.append(f"No rate card for '{code_up}' covers service date {service_date}.")
            return res

        # Location specificity: prefer plant-specific card when plant_id is set
        selected_pool = date_valid
        if plant_id is not None:
            plant_matches = [rc for rc in date_valid if rc.plant_id == plant_id]
            global_matches = [rc for rc in date_valid if rc.plant_id is None]
            if plant_matches:
                selected_pool = plant_matches
                res.location_specific = True
            elif global_matches:
                selected_pool = global_matches
            else:
                # Only rate cards for OTHER plants exist
                res.resolution_status = "MISSING"
                res.notes.append(f"Only rate cards for other plants exist for '{code_up}' (target plant={plant_id}).")
                unresolved.append(
                    UnresolvedCondition(
                        code="COND-SVC-RATE-LOCATION-MISMATCH",
                        category="CONTRACT",
                        severity="HIGH",
                        classification="FINANCIAL_DISCREPANCY",
                        message=f"No rate card for '{code_up}' matches plant '{plant_id}'.",
                        blocks_payable=True,
                    )
                )
                return res

        # Filter by exact UOM compatibility
        uom_compat: list[tuple[ServiceRateCard, Decimal, Decimal]] = []
        for rc in selected_pool:
            conv = convert_unit_rate_exact(rc.contracted_rate, rc.billing_unit, norm_uom)
            if conv is not None:
                uom_compat.append((rc, conv[0], conv[1]))

        if not uom_compat:
            res.resolution_status = "UOM_INCOMPATIBLE"
            card_units = sorted({rc.billing_unit for rc in selected_pool})
            res.notes.append(f"Billing unit '{norm_uom}' is incompatible with rate card unit(s) {card_units}.")
            unresolved.append(
                UnresolvedCondition(
                    code="COND-SVC-RATE-UOM-INCOMPATIBLE",
                    category="CONTRACT",
                    severity="HIGH",
                    classification="DATA_QUALITY_ISSUE",
                    message=(
                        f"Service '{code_up}' billed in '{norm_uom}' cannot be exactly converted from "
                        f"rate card unit(s) {card_units}. Payable blocked."
                    ),
                    blocks_payable=True,
                )
            )
            return res

        # Check for conflicting active rate cards (multiple distinct cards at same specificity & UOM)
        if len(uom_compat) > 1:
            distinct_rates = {conv_rate for _, conv_rate, _ in uom_compat}
            if len(distinct_rates) > 1:
                res.resolution_status = "CONFLICTING"
                codes = [rc.rate_card_code for rc, _, _ in uom_compat]
                res.notes.append(f"Conflicting active rate cards for '{code_up}' on {service_date}: {codes}.")
                unresolved.append(
                    UnresolvedCondition(
                        code="COND-SVC-RATE-CARD-CONFLICT",
                        category="CONTRACT",
                        severity="CRITICAL",
                        classification="DATA_QUALITY_ISSUE",
                        message=(
                            f"Multiple conflicting VERIFIED_ACTIVE rate cards ({codes}) cover '{code_up}' "
                            f"on {service_date}. Payable blocked."
                        ),
                        blocks_payable=True,
                    )
                )
                return res

        rc, base_rate, factor = uom_compat[0]
        rc_ref = EvidenceRef(
            entity_type="SERVICE_RATE_CARD",
            entity_id=str(rc.id),
            reference_code=rc.rate_card_code,
            source_system_id=str(rc.source_system_id) if rc.source_system_id else None,
            external_record_id=rc.external_record_id,
            evidence_state="VERIFIED",
        )
        res.evidence_refs.append(rc_ref)
        res.matched_rate_card_id = rc.id
        res.matched_rate_card_code = rc.rate_card_code
        res.uom_conversion_factor = factor
        res.overtime_multiplier = rc.overtime_multiplier
        res.weekend_holiday_multiplier = rc.weekend_holiday_multiplier
        res.max_tolerance_pct = quantize_pct(rc.max_tolerance_pct) if rc.max_tolerance_pct > ZERO else default_tol
        res.nte_cap_amount = rc.nte_cap_amount
        res.currency = rc.currency

        if rc.currency != governing_currency:
            res.resolution_status = "CONFLICTING"
            res.notes.append(f"Rate card currency {rc.currency} differs from governing currency {governing_currency}.")
            res.blocks_payable = True
            return res

        if not billing_model_compatible(rc.pricing_model, billing_model):
            res.resolution_status = "MODEL_MISMATCH"
            res.notes.append(f"Rate card pricing_model '{rc.pricing_model}' conflicts with billing_model '{billing_model}'.")
            res.authoritative_rate = base_rate
            res.rate_basis = "SERVICE_RATE_CARD"
            res.blocks_payable = True
            unresolved.append(
                UnresolvedCondition(
                    code="COND-SVC-BILLING-MODEL-MISMATCH",
                    category="CONTRACT",
                    severity="HIGH",
                    classification="FINANCIAL_DISCREPANCY",
                    message=(
                        f"Rate card '{rc.rate_card_code}' ({rc.pricing_model}) does not match "
                        f"billing model '{billing_model}'."
                    ),
                    blocks_payable=True,
                    evidence_refs=[rc_ref],
                )
            )
            return res

        # Apply tiered pricing if configured
        effective_rate = base_rate
        tiers = rc.raw_metadata.get("tiers") if isinstance(rc.raw_metadata, dict) else None
        if isinstance(tiers, list) and tiers:
            tier_hit = compute_tiered_unit_rate(tiers, quantity)
            if tier_hit is not None:
                effective_rate, tier_obj = tier_hit
                if normalize_uom(rc.billing_unit) != norm_uom:
                    conv_t = convert_unit_rate_exact(effective_rate, rc.billing_unit, norm_uom)
                    if conv_t is not None:
                        effective_rate = conv_t[0]
                res.is_tiered = True
                res.tier_applied = tier_obj

        # Apply overtime / holiday multiplier if explicitly marked
        if is_holiday:
            effective_rate = quantize_ledger(effective_rate * rc.weekend_holiday_multiplier)
        elif is_overtime:
            effective_rate = quantize_ledger(effective_rate * rc.overtime_multiplier)

        res.resolution_status = "RESOLVED_RATE_CARD"
        res.rate_basis = "SERVICE_RATE_CARD"
        res.authoritative_rate = quantize_ledger(effective_rate)
        res.blocks_payable = False
    else:
        # 2. Fallback to Contract.price_schedule (reuse without duplication)
        if evidence.contract is not None and code_up:
            sched_hits = _match_price_schedule(evidence.contract.price_schedule, code_up, norm_uom)
            if len(sched_hits) == 1:
                sp, suom, _ = sched_hits[0]
                conv = convert_unit_rate_exact(sp, suom, norm_uom)
                if conv is None:
                    res.resolution_status = "UOM_INCOMPATIBLE"
                    res.notes.append(f"Contract price_schedule UOM '{suom}' incompatible with '{norm_uom}'.")
                    res.blocks_payable = True
                    return res
                res.resolution_status = "RESOLVED_PRICE_SCHEDULE"
                res.rate_basis = "CONTRACT_PRICE_SCHEDULE"
                res.authoritative_rate = conv[0]
                res.uom_conversion_factor = conv[1]
                res.blocks_payable = False
                res.evidence_refs.append(
                    EvidenceRef(
                        entity_type="CONTRACT",
                        entity_id=str(evidence.contract.id),
                        reference_code=evidence.contract.contract_number,
                        evidence_state="VERIFIED",
                        note=f"price_schedule[{code_up}]={conv[0]}",
                    )
                )
            elif len(sched_hits) > 1:
                distinct = {h[0] for h in sched_hits}
                if len(distinct) > 1:
                    res.resolution_status = "CONFLICTING"
                    res.notes.append(f"Multiple conflicting contract price_schedule entries for '{code_up}'.")
                    res.blocks_payable = True
                    return res
                sp, suom, _ = sched_hits[0]
                conv = convert_unit_rate_exact(sp, suom, norm_uom)
                if conv is not None:
                    res.resolution_status = "RESOLVED_PRICE_SCHEDULE"
                    res.rate_basis = "CONTRACT_PRICE_SCHEDULE"
                    res.authoritative_rate = conv[0]
                    res.uom_conversion_factor = conv[1]
                    res.blocks_payable = False
            else:
                res.resolution_status = "MISSING"
                res.blocks_payable = True
                res.notes.append(f"No verified rate card or contract price_schedule entry found for '{code_up}'.")
                unresolved.append(
                    UnresolvedCondition(
                        code="COND-SVC-MISSING-RATE",
                        category="CONTRACT",
                        severity="HIGH",
                        classification="INSUFFICIENT_EVIDENCE",
                        message=f"No contractual rate card or price_schedule entry exists for service '{code_up}'.",
                        blocks_payable=True,
                    )
                )
        else:
            res.resolution_status = "MISSING"
            res.blocks_payable = True
            res.notes.append("No governing contract available for rate resolution.")

    # Compute deltas against PO and source unit rates when resolved
    if res.authoritative_rate is not None:
        if po_unit_rate is not None:
            res.po_vs_contract_delta = compute_variance_amount(quantize_ledger(po_unit_rate), res.authoritative_rate)
        if source_unit_rate is not None:
            res.source_vs_contract_delta = compute_variance_amount(quantize_ledger(source_unit_rate), res.authoritative_rate)

    return res


def reconcile_service_rates(
    evidence: LoadedServiceEvidence,
    *,
    acceptance: AcceptanceReconciliationOutput,
    trace: TraceCollector,
    governing_currency: str,
) -> RateReconciliationOutput:
    out = RateReconciliationOutput()
    wo = evidence.work_order
    plant_id = evidence.plant.id if evidence.plant else (wo.plant_id if wo else None)
    po_line_map = {pl.id: pl for pl in evidence.po_lines}

    # Check global overlaps among VERIFIED_ACTIVE rate cards on the contract
    overlaps = _detect_overlapping_rate_cards(evidence.rate_cards)
    if overlaps:
        out.has_overlapping_rate_cards = True
        for a, b in overlaps:
            out.unresolved_conditions.append(
                UnresolvedCondition(
                    code="COND-SVC-OVERLAPPING-RATE-CARDS",
                    category="CONTRACT",
                    severity="HIGH",
                    classification="DATA_QUALITY_ISSUE",
                    message=(
                        f"Overlapping active rate cards '{a.rate_card_code}' and '{b.rate_card_code}' "
                        f"for service '{a.service_code}' ({a.billing_unit})."
                    ),
                    blocks_payable=False,
                )
            )

    # 1. Resolve for each active non-duplicate SES line
    for ln in acceptance.summary.lines:
        if ln.is_duplicate:
            continue
        pl = po_line_map.get(ln.purchase_order_line_id) if ln.purchase_order_line_id else None
        raw_ln = next((x for x in evidence.entry_lines if x.id == ln.service_entry_line_id), None)
        meta = raw_ln.raw_metadata if raw_ln and isinstance(raw_ln.raw_metadata, dict) else {}
        is_ot = bool(meta.get("isOvertime")) or (ln.role_or_skill_tier is not None and "OVERTIME" in ln.role_or_skill_tier.upper())
        is_hol = bool(meta.get("isHoliday") or meta.get("isWeekend"))

        res = _resolve_single_rate(
            evidence=evidence,
            target_key=f"SES_LINE:{ln.service_entry_line_id}",
            service_code=ln.service_code,
            service_date=ln.service_period_start,
            target_uom=ln.uom,
            billing_model=acceptance.summary.billing_model,
            plant_id=plant_id,
            governing_currency=governing_currency,
            quantity=ln.submitted_qty,
            explicit_rate_card_id=ln.rate_card_id,
            source_unit_rate=ln.source_unit_rate,
            po_unit_rate=pl.po_unit_price if pl else None,
            is_overtime=is_ot,
            is_holiday=is_hol,
            unresolved=out.unresolved_conditions,
        )
        out.resolutions.append(res)
        out.by_ses_line_id[ln.service_entry_line_id] = res
        if res.source_vs_contract_delta is not None and res.source_vs_contract_delta != ZERO:
            if is_ot:
                out.has_overtime_discrepancy = True
            if res.is_tiered:
                out.has_tiered_discrepancy = True
            if res.location_specific:
                out.has_location_discrepancy = True

        trace.record(
            formula_id="SVC_RATE_RESOLUTION",
            inputs={
                "target": res.target_key,
                "serviceCode": res.service_code,
                "serviceDate": str(res.service_date),
                "status": res.resolution_status,
                "basis": res.rate_basis,
                "rateCard": res.matched_rate_card_code,
                "uom": res.billing_unit,
                "isOvertime": is_ot,
                "isTiered": res.is_tiered,
            },
            output_amount=res.authoritative_rate if res.authoritative_rate is not None else ZERO,
            source_refs=res.evidence_refs,
            currency=res.currency,
        )

    # 2. Resolve for SERVICE PO lines (to surface PO-vs-contract rate drift)
    for pl in evidence.po_lines:
        if pl.line_type not in ("SERVICE", "MIXED") and not (wo and wo.purchase_order_line_id == pl.id):
            continue
        code = pl.service_code or pl.material_sku
        sdate = (
            evidence.purchase_order.order_date
            if evidence.purchase_order
            else (wo.scheduled_start_at.date() if wo and wo.scheduled_start_at else None)
        )
        res = _resolve_single_rate(
            evidence=evidence,
            target_key=f"PO_LINE:{pl.id}",
            service_code=code,
            service_date=sdate,
            target_uom=pl.uom,
            billing_model=pl.billing_model or acceptance.summary.billing_model,
            plant_id=plant_id,
            governing_currency=governing_currency,
            quantity=pl.ordered_qty,
            explicit_rate_card_id=None,
            source_unit_rate=None,
            po_unit_rate=pl.po_unit_price,
            is_overtime=False,
            is_holiday=False,
            unresolved=out.unresolved_conditions,
        )
        out.resolutions.append(res)
        out.by_po_line_id[pl.id] = res

    # 3. Resolve for SERVICE invoice lines not backed by an SES line
    for il in evidence.invoice_lines:
        if il.charge_type != "SERVICE":
            continue
        if il.service_entry_line_id and il.service_entry_line_id in out.by_ses_line_id:
            res_ses = out.by_ses_line_id[il.service_entry_line_id]
            out.by_invoice_line_id[il.id] = res_ses
            if res_ses.authoritative_rate is not None:
                delta = compute_variance_amount(quantize_ledger(il.billed_unit_price), res_ses.authoritative_rate)
                meta_il = il.raw_metadata if isinstance(il.raw_metadata, dict) else {}
                if delta > ZERO:
                    if meta_il.get("isOvertime"):
                        out.has_overtime_discrepancy = True
                    if res_ses.is_tiered:
                        out.has_tiered_discrepancy = True
                    if res_ses.location_specific:
                        out.has_location_discrepancy = True
            continue
        inv = next((i for i in evidence.invoices if i.id == il.invoice_id), None)
        sdate = (inv.service_period_start if inv else None) or (inv.invoice_date if inv else None)
        pl = po_line_map.get(il.purchase_order_line_id) if il.purchase_order_line_id else None
        code = (
            (il.raw_metadata.get("serviceCode") if isinstance(il.raw_metadata, dict) else None)
            or (pl.service_code if pl else None)
            or il.material_sku
            or (wo.service_code if wo else None)
            or ""
        )
        meta_il = il.raw_metadata if isinstance(il.raw_metadata, dict) else {}
        is_ot = bool(meta_il.get("isOvertime"))
        is_hol = bool(meta_il.get("isHoliday") or meta_il.get("isWeekend"))
        if code:
            res = _resolve_single_rate(
                evidence=evidence,
                target_key=f"INV_LINE:{il.id}",
                service_code=str(code),
                service_date=sdate,
                target_uom=il.uom,
                billing_model=acceptance.summary.billing_model,
                plant_id=plant_id,
                governing_currency=governing_currency,
                quantity=il.billed_qty,
                explicit_rate_card_id=il.rate_card_id,
                source_unit_rate=il.billed_unit_price,
                po_unit_rate=pl.po_unit_price if pl else None,
                is_overtime=is_ot,
                is_holiday=is_hol,
                unresolved=out.unresolved_conditions,
            )
            out.resolutions.append(res)
            out.by_invoice_line_id[il.id] = res
            if res.source_vs_contract_delta is not None and res.source_vs_contract_delta > ZERO:
                if is_ot:
                    out.has_overtime_discrepancy = True
                if res.is_tiered:
                    out.has_tiered_discrepancy = True
                if res.location_specific:
                    out.has_location_discrepancy = True

    return out
