"""Deterministic Services Assurance Normalization & Persistence Helpers (Task 2D.2a).

Extends the central `normalizer.py` pipeline without creating a parallel ingestion runtime:
- Python `Decimal` exclusively (NEVER IEEE-754 floating-point math).
- Actual active ISO-4217 validation (`normalize_currency`).
- Explicit UN/ECE Rec 20 UOM normalization (`normalize_uom`) without inventing conversions.
- Strict tenant-scoped parent resolution and `MISSING_PARENT` / `UNMAPPED_*` quarantine routing.
- Transactional overlap prevention for active `service_rate_cards` sharing the same
  `(organization_id, contract_id, service_code, billing_unit, plant_id)` scope.
- Disjoint quantity invariant on `service_entry_lines`:
  `accepted_qty + rejected_qty + pending_qty = submitted_qty`.
- Zero payable, hold, penalty, or SLA credit liability calculation (belongs to Task 2D.2b).
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Callable, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.canonical import (
    IngestionEvent,
    PurchaseOrder,
    PurchaseOrderLine,
    SourceSystem,
)
from app.models.entities import Contract, Document, Obligation
from app.models.services import (
    ServiceEntryLine,
    ServiceEntrySheet,
    ServiceIncident,
    ServiceMilestone,
    ServiceRateCard,
    ServiceSlaDefinition,
    ServiceSlaMeasurement,
    ServiceTimesheet,
    ServiceWorkOrder,
)
from app.modules.integrations.identity import (
    QuarantineRequiredError,
    resolve_master_entity,
    resolve_supplier_id,
)

QTY_QUANT = Decimal("0.0001")
MONEY_QUANT = Decimal("0.0001")
HOURS_QUANT = Decimal("0.0001")
PCT_QUANT = Decimal("0.0001")
MULT_QUANT = Decimal("0.0001")


def _resolve_contract_id(
    db: Session,
    *,
    organization_id: UUID,
    source_system_id: UUID,
    payload: dict[str, Any],
    required: bool,
) -> Optional[UUID]:
    """Resolve governing contract via ExternalMasterMapping or explicit contractNumber."""
    ext_ctr = payload.get("externalContractId")
    if ext_ctr:
        target = resolve_master_entity(
            db,
            organization_id=organization_id,
            source_system_id=source_system_id,
            entity_type="CONTRACT",
            external_entity_id=str(ext_ctr),
            required=True,
        )
        assert target is not None
        return target.contract_id

    ctr_num = str(payload.get("contractNumber") or "").strip().upper()
    if ctr_num:
        ctr = db.execute(
            select(Contract).where(
                Contract.organization_id == organization_id,
                Contract.contract_number == ctr_num,
            )
        ).scalar_one_or_none()
        if ctr is None:
            raise QuarantineRequiredError(
                "MISSING_PARENT",
                f"Contract '{ctr_num}' not found in organization.",
                validation_errors=[{"code": "MISSING_PARENT", "parentType": "CONTRACT", "parentRef": ctr_num}],
            )
        return ctr.id

    if required:
        raise QuarantineRequiredError(
            "UNMAPPED_CONTRACT",
            "Incoming service record requires externalContractId or contractNumber.",
        )
    return None


def _resolve_service_code(
    db: Session,
    *,
    organization_id: UUID,
    source_system_id: UUID,
    payload: dict[str, Any],
    required: bool = False,
) -> Optional[str]:
    """Resolve external service code through ExternalMasterMapping(SERVICE_CODE) or direct serviceCode."""
    ext_svc = payload.get("externalServiceCode")
    if ext_svc:
        target = resolve_master_entity(
            db,
            organization_id=organization_id,
            source_system_id=source_system_id,
            entity_type="SERVICE_CODE",
            external_entity_id=str(ext_svc),
            required=True,
        )
        assert target is not None and target.internal_service_code is not None
        return target.internal_service_code

    direct = str(payload.get("serviceCode") or "").strip().upper()
    if direct:
        return direct
    if required:
        raise QuarantineRequiredError(
            "UNMAPPED_SERVICE_CODE",
            "Missing required serviceCode or externalServiceCode.",
        )
    return None


def _dates_overlap(
    start_a: date,
    end_a: Optional[date],
    start_b: date,
    end_b: Optional[date],
) -> bool:
    """Inclusive date-range overlap check supporting open-ended (`None`) end dates."""
    if end_a is not None and start_b > end_a:
        return False
    if end_b is not None and start_a > end_b:
        return False
    return True


def _check_rate_card_overlap(
    db: Session,
    *,
    organization_id: UUID,
    contract_id: UUID,
    service_code: str,
    billing_unit: str,
    plant_id: Optional[UUID],
    effective_from: date,
    effective_to: Optional[date],
    exclude_id: Optional[UUID] = None,
) -> None:
    """Transactional invariant: prevent overlapping VERIFIED_ACTIVE rate cards for same scope."""
    stmt = select(ServiceRateCard).where(
        ServiceRateCard.organization_id == organization_id,
        ServiceRateCard.contract_id == contract_id,
        ServiceRateCard.service_code == service_code,
        ServiceRateCard.billing_unit == billing_unit,
        ServiceRateCard.activation_state == "VERIFIED_ACTIVE",
    )
    if plant_id is None:
        stmt = stmt.where(ServiceRateCard.plant_id.is_(None))
    else:
        stmt = stmt.where(ServiceRateCard.plant_id == plant_id)

    peers = db.execute(stmt).scalars().all()
    for peer in peers:
        if exclude_id is not None and peer.id == exclude_id:
            continue
        if _dates_overlap(effective_from, effective_to, peer.effective_from, peer.effective_to):
            raise QuarantineRequiredError(
                "OVERLAPPING_RATE_CARD",
                (
                    f"Active ServiceRateCard '{peer.rate_card_code}' ({peer.effective_from}..{peer.effective_to or 'OPEN'}) "
                    f"overlaps effective dates {effective_from}..{effective_to or 'OPEN'} for "
                    f"service '{service_code}' ({billing_unit})."
                ),
            )


def persist_service_rate_card(
    db: Session,
    event: IngestionEvent,
    source_system: SourceSystem,
    *,
    parse_decimal: Callable[..., Decimal],
    parse_date: Callable[..., date],
    normalize_currency: Callable[[Any], tuple[str, str]],
    normalize_uom: Callable[..., tuple[str, str, Decimal]],
    result_cls: type[Any],
) -> Any:
    p = event.raw_payload
    contract_id = _resolve_contract_id(
        db,
        organization_id=event.organization_id,
        source_system_id=source_system.id,
        payload=p,
        required=True,
    )
    assert contract_id is not None

    plant_target = resolve_master_entity(
        db,
        organization_id=event.organization_id,
        source_system_id=source_system.id,
        entity_type="PLANT",
        external_entity_id=p.get("externalPlantId"),
        required=False,
    )
    plant_id = plant_target.plant_id if plant_target else None

    service_code = _resolve_service_code(
        db,
        organization_id=event.organization_id,
        source_system_id=source_system.id,
        payload=p,
        required=True,
    )
    assert service_code is not None

    rate_card_code = str(p.get("rateCardCode") or "").strip().upper()
    if not rate_card_code:
        raise QuarantineRequiredError("INVALID_ENVELOPE", "SERVICE_RATE_CARD missing rateCardCode.")

    _, billing_unit, _ = normalize_uom(p.get("billingUnit") or "HR")
    src_ccy, norm_ccy = normalize_currency(p.get("currency"))
    contracted_rate = parse_decimal(p.get("contractedRate"), "contractedRate", MONEY_QUANT)
    if contracted_rate < Decimal("0"):
        raise QuarantineRequiredError("INVALID_ENVELOPE", "contractedRate cannot be negative.")
    ot_mult = parse_decimal(p.get("overtimeMultiplier", "1.0000"), "overtimeMultiplier", MULT_QUANT)
    wknd_mult = parse_decimal(
        p.get("weekendHolidayMultiplier", "1.0000"), "weekendHolidayMultiplier", MULT_QUANT
    )
    tol_pct = parse_decimal(p.get("maxTolerancePct", "0.0000"), "maxTolerancePct", PCT_QUANT)
    nte_cap = (
        parse_decimal(p["nteCapAmount"], "nteCapAmount", MONEY_QUANT)
        if p.get("nteCapAmount") is not None
        else None
    )
    eff_from = parse_date(p.get("effectiveFrom"), "effectiveFrom")
    eff_to = parse_date(p["effectiveTo"], "effectiveTo") if p.get("effectiveTo") else None
    if eff_to is not None and eff_to < eff_from:
        raise QuarantineRequiredError("INVALID_ENVELOPE", "effectiveTo cannot precede effectiveFrom.")

    pricing_model = str(p.get("pricingModel") or "HOURLY").strip().upper()
    activation_state = str(p.get("activationState") or "DRAFT_AI_EXTRACTED").strip().upper()

    existing = db.execute(
        select(ServiceRateCard).where(
            ServiceRateCard.organization_id == event.organization_id,
            ServiceRateCard.source_system_id == source_system.id,
            ServiceRateCard.external_record_id == event.external_record_id,
        )
    ).scalar_one_or_none()

    if activation_state == "VERIFIED_ACTIVE":
        _check_rate_card_overlap(
            db,
            organization_id=event.organization_id,
            contract_id=contract_id,
            service_code=service_code,
            billing_unit=billing_unit,
            plant_id=plant_id,
            effective_from=eff_from,
            effective_to=eff_to,
            exclude_id=existing.id if existing else None,
        )

    now = datetime.now(timezone.utc)
    if existing is not None:
        existing.contract_id = contract_id
        existing.plant_id = plant_id
        existing.service_code = service_code
        existing.service_category = str(p.get("serviceCategory") or existing.service_category).upper()
        existing.description = str(p.get("description") or existing.description)
        existing.role_or_skill_tier = p.get("roleOrSkillTier") or existing.role_or_skill_tier
        existing.pricing_model = pricing_model
        existing.billing_unit = billing_unit
        existing.source_currency = src_ccy
        existing.currency = norm_ccy
        existing.contracted_rate = contracted_rate
        existing.overtime_multiplier = ot_mult
        existing.weekend_holiday_multiplier = wknd_mult
        existing.max_tolerance_pct = tol_pct
        existing.nte_cap_amount = nte_cap
        existing.effective_from = eff_from
        existing.effective_to = eff_to
        existing.activation_state = activation_state
        existing.external_version = event.external_version
        existing.source_updated_at = event.source_occurred_at
        existing.last_synced_at = now
        existing.ingested_event_id = event.id
        existing.raw_metadata = p
        existing.updated_at = now
        db.flush()
        return result_cls("SERVICE_RATE_CARD", existing.id, "UPDATED", unblocks_parent_ref=rate_card_code)

    rec = ServiceRateCard(
        organization_id=event.organization_id,
        contract_id=contract_id,
        plant_id=plant_id,
        source_system_id=source_system.id,
        ingested_event_id=event.id,
        external_record_id=event.external_record_id,
        external_version=event.external_version,
        rate_card_code=rate_card_code,
        service_code=service_code,
        service_category=str(p.get("serviceCategory") or "EQUIPMENT_MAINTENANCE").upper(),
        description=str(p.get("description") or f"Service Rate {rate_card_code}"),
        role_or_skill_tier=p.get("roleOrSkillTier"),
        pricing_model=pricing_model,
        billing_unit=billing_unit,
        source_currency=src_ccy,
        currency=norm_ccy,
        contracted_rate=contracted_rate,
        overtime_multiplier=ot_mult,
        weekend_holiday_multiplier=wknd_mult,
        max_tolerance_pct=tol_pct,
        nte_cap_amount=nte_cap,
        effective_from=eff_from,
        effective_to=eff_to,
        activation_state=activation_state,
        source_updated_at=event.source_occurred_at,
        last_synced_at=now,
        raw_metadata=p,
    )
    db.add(rec)
    db.flush()
    return result_cls("SERVICE_RATE_CARD", rec.id, "INSERTED", unblocks_parent_ref=rate_card_code)


def persist_service_sla_definition(
    db: Session,
    event: IngestionEvent,
    source_system: SourceSystem,
    *,
    parse_decimal: Callable[..., Decimal],
    parse_date: Callable[..., date],
    normalize_currency: Callable[[Any], tuple[str, str]],
    result_cls: type[Any],
) -> Any:
    p = event.raw_payload
    contract_id = _resolve_contract_id(
        db,
        organization_id=event.organization_id,
        source_system_id=source_system.id,
        payload=p,
        required=True,
    )
    assert contract_id is not None

    sla_code = str(p.get("slaCode") or "").strip().upper()
    if not sla_code:
        raise QuarantineRequiredError("INVALID_ENVELOPE", "SERVICE_SLA_DEFINITION missing slaCode.")

    obligation_id: Optional[UUID] = None
    if p.get("obligationClauseRef"):
        obl = db.execute(
            select(Obligation).where(
                Obligation.organization_id == event.organization_id,
                Obligation.contract_id == contract_id,
                Obligation.clause_ref == str(p["obligationClauseRef"]).strip(),
            )
        ).scalars().first()
        obligation_id = obl.id if obl else None

    _, norm_ccy = normalize_currency(p.get("currency") or "USD")
    target_val = parse_decimal(p.get("targetValue"), "targetValue", MONEY_QUANT)
    resp_hrs = (
        parse_decimal(p["responseThresholdHours"], "responseThresholdHours", HOURS_QUANT)
        if p.get("responseThresholdHours") is not None
        else None
    )
    res_hrs = (
        parse_decimal(p["resolutionThresholdHours"], "resolutionThresholdHours", HOURS_QUANT)
        if p.get("resolutionThresholdHours") is not None
        else None
    )
    credit_pct = (
        parse_decimal(p["creditRatePct"], "creditRatePct", PCT_QUANT)
        if p.get("creditRatePct") is not None
        else None
    )
    fixed_credit = (
        parse_decimal(p["fixedCreditAmount"], "fixedCreditAmount", MONEY_QUANT)
        if p.get("fixedCreditAmount") is not None
        else None
    )
    max_cap_pct = (
        parse_decimal(p["maxCreditCapPct"], "maxCreditCapPct", PCT_QUANT)
        if p.get("maxCreditCapPct") is not None
        else None
    )
    eff_from = parse_date(p.get("effectiveFrom"), "effectiveFrom")
    eff_to = parse_date(p["effectiveTo"], "effectiveTo") if p.get("effectiveTo") else None
    if eff_to is not None and eff_to < eff_from:
        raise QuarantineRequiredError("INVALID_ENVELOPE", "effectiveTo cannot precede effectiveFrom.")

    existing = db.execute(
        select(ServiceSlaDefinition).where(
            ServiceSlaDefinition.organization_id == event.organization_id,
            ServiceSlaDefinition.source_system_id == source_system.id,
            ServiceSlaDefinition.external_record_id == event.external_record_id,
        )
    ).scalar_one_or_none()

    now = datetime.now(timezone.utc)
    if existing is not None:
        existing.metric_name = str(p.get("metricName") or existing.metric_name)
        existing.target_value = target_val
        existing.response_threshold_hours = resp_hrs
        existing.resolution_threshold_hours = res_hrs
        existing.credit_rate_pct = credit_pct
        existing.fixed_credit_amount = fixed_credit
        existing.max_credit_cap_pct = max_cap_pct
        existing.effective_to = eff_to
        existing.external_version = event.external_version
        existing.source_updated_at = event.source_occurred_at
        existing.last_synced_at = now
        existing.ingested_event_id = event.id
        existing.raw_metadata = p
        existing.updated_at = now
        db.flush()
        return result_cls("SERVICE_SLA_DEFINITION", existing.id, "UPDATED", unblocks_parent_ref=sla_code)

    rec = ServiceSlaDefinition(
        organization_id=event.organization_id,
        contract_id=contract_id,
        obligation_id=obligation_id,
        source_system_id=source_system.id,
        ingested_event_id=event.id,
        external_record_id=event.external_record_id,
        external_version=event.external_version,
        sla_code=sla_code,
        metric_name=str(p.get("metricName") or sla_code),
        metric_type=str(p.get("metricType") or "RESPONSE_TIME_HOURS").upper(),
        severity_scope=str(p.get("severityScope") or "ALL").upper(),
        comparison_operator=str(p.get("comparisonOperator") or "LTE").upper(),
        target_value=target_val,
        measurement_unit=str(p.get("measurementUnit") or "HOURS").upper(),
        measurement_window=str(p.get("measurementWindow") or "MONTHLY").upper(),
        time_basis=str(p.get("timeBasis") or "CALENDAR_HOURS").upper(),
        response_threshold_hours=resp_hrs,
        resolution_threshold_hours=res_hrs,
        applicable_service_scope=str(p.get("applicableServiceScope") or ""),
        exclusion_policy_ref=p.get("exclusionPolicyRef"),
        penalty_model=str(p.get("penaltyModel") or "NONE").upper(),
        credit_rate_pct=credit_pct,
        fixed_credit_amount=fixed_credit,
        currency=norm_ccy,
        max_credit_cap_pct=max_cap_pct,
        grace_breaches_allowed=int(p.get("graceBreachesAllowed") or 0),
        tiered_credit_schedule=list(p.get("tieredCreditSchedule") or []),
        effective_from=eff_from,
        effective_to=eff_to,
        activation_state=str(p.get("activationState") or "DRAFT_AI_EXTRACTED").upper(),
        source_updated_at=event.source_occurred_at,
        last_synced_at=now,
        raw_metadata=p,
    )
    db.add(rec)
    db.flush()
    return result_cls("SERVICE_SLA_DEFINITION", rec.id, "INSERTED", unblocks_parent_ref=sla_code)


def persist_service_work_order(
    db: Session,
    event: IngestionEvent,
    source_system: SourceSystem,
    *,
    parse_decimal: Callable[..., Decimal],
    parse_datetime: Callable[..., datetime],
    normalize_currency: Callable[[Any], tuple[str, str]],
    result_cls: type[Any],
) -> Any:
    p = event.raw_payload
    supplier_id = resolve_supplier_id(
        db,
        organization_id=event.organization_id,
        source_system=source_system,
        external_vendor_id=p.get("externalVendorId"),
        required=True,
    )
    assert supplier_id is not None

    contract_id = _resolve_contract_id(
        db,
        organization_id=event.organization_id,
        source_system_id=source_system.id,
        payload=p,
        required=bool(p.get("requireContract", False)),
    )

    service_code = _resolve_service_code(
        db,
        organization_id=event.organization_id,
        source_system_id=source_system.id,
        payload=p,
        required=False,
    )

    plant_target = resolve_master_entity(
        db,
        organization_id=event.organization_id,
        source_system_id=source_system.id,
        entity_type="PLANT",
        external_entity_id=p.get("externalPlantId"),
        required=False,
    )

    po_id: Optional[UUID] = None
    po_line_id: Optional[UUID] = None
    if p.get("poNumber"):
        po_num = str(p["poNumber"]).strip().upper()
        po = db.execute(
            select(PurchaseOrder).where(
                PurchaseOrder.organization_id == event.organization_id,
                PurchaseOrder.po_number == po_num,
            )
        ).scalar_one_or_none()
        if po is None:
            raise QuarantineRequiredError(
                "MISSING_PARENT",
                f"Referenced PurchaseOrder '{po_num}' has not been ingested yet for work order.",
                validation_errors=[{"code": "MISSING_PARENT", "parentType": "PURCHASE_ORDER", "parentRef": po_num}],
            )
        po_id = po.id
        if p.get("poLineNumber") is not None:
            pl = db.execute(
                select(PurchaseOrderLine).where(
                    PurchaseOrderLine.organization_id == event.organization_id,
                    PurchaseOrderLine.purchase_order_id == po.id,
                    PurchaseOrderLine.line_number == int(p["poLineNumber"]),
                )
            ).scalar_one_or_none()
            if pl is None:
                raise QuarantineRequiredError(
                    "MISSING_PARENT",
                    f"PO line #{p['poLineNumber']} not found on PurchaseOrder '{po_num}'.",
                )
            po_line_id = pl.id

    parent_wo_id: Optional[UUID] = None
    if p.get("parentWorkOrderNumber"):
        pwo_num = str(p["parentWorkOrderNumber"]).strip().upper()
        pwo = db.execute(
            select(ServiceWorkOrder).where(
                ServiceWorkOrder.organization_id == event.organization_id,
                ServiceWorkOrder.work_order_number == pwo_num,
            )
        ).scalar_one_or_none()
        if pwo is None:
            raise QuarantineRequiredError(
                "MISSING_PARENT",
                f"Parent work order '{pwo_num}' not found yet.",
                validation_errors=[
                    {"code": "MISSING_PARENT", "parentType": "SERVICE_WORK_ORDER", "parentRef": pwo_num}
                ],
            )
        parent_wo_id = pwo.id

    wo_number = str(p.get("workOrderNumber") or "").strip().upper()
    if not wo_number:
        raise QuarantineRequiredError("INVALID_ENVELOPE", "SERVICE_WORK_ORDER missing workOrderNumber.")

    src_ccy, norm_ccy = normalize_currency(p.get("currency") or "USD")
    est_amt = (
        parse_decimal(p["estimatedAmount"], "estimatedAmount", MONEY_QUANT)
        if p.get("estimatedAmount") is not None
        else None
    )
    sched_start = parse_datetime(p["scheduledStartAt"], "scheduledStartAt") if p.get("scheduledStartAt") else None
    sched_end = parse_datetime(p["scheduledEndAt"], "scheduledEndAt") if p.get("scheduledEndAt") else None
    act_start = parse_datetime(p["actualStartAt"], "actualStartAt") if p.get("actualStartAt") else None
    act_comp = parse_datetime(p["actualCompletedAt"], "actualCompletedAt") if p.get("actualCompletedAt") else None

    existing = db.execute(
        select(ServiceWorkOrder).where(
            ServiceWorkOrder.organization_id == event.organization_id,
            ServiceWorkOrder.source_system_id == source_system.id,
            ServiceWorkOrder.external_record_id == event.external_record_id,
        )
    ).scalar_one_or_none()

    now = datetime.now(timezone.utc)
    if existing is not None:
        existing.supplier_id = supplier_id
        existing.contract_id = contract_id or existing.contract_id
        existing.purchase_order_id = po_id or existing.purchase_order_id
        existing.purchase_order_line_id = po_line_id or existing.purchase_order_line_id
        existing.service_code = service_code or existing.service_code
        existing.actual_start_at = act_start or existing.actual_start_at
        existing.actual_completed_at = act_comp or existing.actual_completed_at
        existing.work_order_status = str(p.get("workOrderStatus") or existing.work_order_status).upper()
        existing.estimated_amount = est_amt if est_amt is not None else existing.estimated_amount
        existing.external_version = event.external_version
        existing.source_updated_at = event.source_occurred_at
        existing.last_synced_at = now
        existing.ingested_event_id = event.id
        existing.raw_metadata = p
        existing.updated_at = now
        db.flush()
        return result_cls("SERVICE_WORK_ORDER", existing.id, "UPDATED", unblocks_parent_ref=wo_number)

    wo = ServiceWorkOrder(
        organization_id=event.organization_id,
        supplier_id=supplier_id,
        contract_id=contract_id,
        purchase_order_id=po_id,
        purchase_order_line_id=po_line_id,
        plant_id=plant_target.plant_id if plant_target else None,
        parent_work_order_id=parent_wo_id,
        source_system_id=source_system.id,
        ingested_event_id=event.id,
        external_record_id=event.external_record_id,
        external_version=event.external_version,
        work_order_number=wo_number,
        service_code=service_code,
        service_category=str(p.get("serviceCategory") or "EQUIPMENT_MAINTENANCE").upper(),
        work_order_type=str(p.get("workOrderType") or "PREVENTIVE").upper(),
        billing_model=str(p.get("billingModel") or "TIME_AND_MATERIALS").upper(),
        priority=str(p.get("priority") or "P3_MEDIUM").upper(),
        asset_tag=p.get("assetTag"),
        service_location=p.get("serviceLocation"),
        service_scope=str(p.get("serviceScope") or p.get("description") or wo_number),
        scheduled_start_at=sched_start,
        scheduled_end_at=sched_end,
        actual_start_at=act_start,
        actual_completed_at=act_comp,
        source_currency=src_ccy,
        currency=norm_ccy,
        estimated_amount=est_amt,
        is_rework=bool(p.get("isRework", False)),
        work_order_status=str(p.get("workOrderStatus") or "SCHEDULED").upper(),
        source_updated_at=event.source_occurred_at,
        last_synced_at=now,
        raw_metadata=p,
    )
    db.add(wo)
    db.flush()
    return result_cls("SERVICE_WORK_ORDER", wo.id, "INSERTED", unblocks_parent_ref=wo_number)


def persist_service_milestone(
    db: Session,
    event: IngestionEvent,
    source_system: SourceSystem,
    *,
    parse_decimal: Callable[..., Decimal],
    parse_date: Callable[..., date],
    parse_datetime: Callable[..., datetime],
    normalize_currency: Callable[[Any], tuple[str, str]],
    result_cls: type[Any],
) -> Any:
    p = event.raw_payload
    supplier_id = resolve_supplier_id(
        db,
        organization_id=event.organization_id,
        source_system=source_system,
        external_vendor_id=p.get("externalVendorId"),
        required=True,
    )
    assert supplier_id is not None

    contract_id = _resolve_contract_id(
        db,
        organization_id=event.organization_id,
        source_system_id=source_system.id,
        payload=p,
        required=True,
    )
    assert contract_id is not None

    wo_id: Optional[UUID] = None
    if p.get("workOrderNumber"):
        wo_num = str(p["workOrderNumber"]).strip().upper()
        wo = db.execute(
            select(ServiceWorkOrder).where(
                ServiceWorkOrder.organization_id == event.organization_id,
                ServiceWorkOrder.work_order_number == wo_num,
            )
        ).scalar_one_or_none()
        if wo is None:
            raise QuarantineRequiredError(
                "MISSING_PARENT",
                f"Parent ServiceWorkOrder '{wo_num}' not found for milestone.",
                validation_errors=[
                    {"code": "MISSING_PARENT", "parentType": "SERVICE_WORK_ORDER", "parentRef": wo_num}
                ],
            )
        wo_id = wo.id

    po_id: Optional[UUID] = None
    if p.get("poNumber"):
        po_num = str(p["poNumber"]).strip().upper()
        po = db.execute(
            select(PurchaseOrder).where(
                PurchaseOrder.organization_id == event.organization_id,
                PurchaseOrder.po_number == po_num,
            )
        ).scalar_one_or_none()
        if po is None:
            raise QuarantineRequiredError(
                "MISSING_PARENT", f"Parent PurchaseOrder '{po_num}' not found for milestone."
            )
        po_id = po.id

    doc_id: Optional[UUID] = None
    if p.get("deliverableDocCode"):
        doc = db.execute(
            select(Document).where(
                Document.organization_id == event.organization_id,
                Document.document_code == str(p["deliverableDocCode"]).strip().upper(),
            )
        ).scalar_one_or_none()
        doc_id = doc.id if doc else None

    ms_code = str(p.get("milestoneCode") or "").strip().upper()
    if not ms_code:
        raise QuarantineRequiredError("INVALID_ENVELOPE", "SERVICE_MILESTONE missing milestoneCode.")

    src_ccy, norm_ccy = normalize_currency(p.get("currency") or "USD")
    planned_amt = parse_decimal(p.get("plannedAmount"), "plannedAmount", MONEY_QUANT)
    weight_pct = (
        parse_decimal(p["weightPct"], "weightPct", PCT_QUANT)
        if p.get("weightPct") is not None
        else None
    )
    planned_due = parse_date(p.get("plannedDueDate"), "plannedDueDate")
    actual_deliv = (
        parse_date(p["actualDeliveredDate"], "actualDeliveredDate")
        if p.get("actualDeliveredDate")
        else None
    )
    submitted_at = parse_datetime(p["submittedAt"], "submittedAt") if p.get("submittedAt") else None
    accepted_at = parse_datetime(p["acceptedAt"], "acceptedAt") if p.get("acceptedAt") else None

    # Governance invariant: external completion NEVER auto-accepts without explicit acceptedAt
    acceptance_status = str(p.get("acceptanceStatus") or "PENDING").strip().upper()
    if acceptance_status == "ACCEPTED" and accepted_at is None:
        raise QuarantineRequiredError(
            "INVALID_ENVELOPE",
            "SERVICE_MILESTONE with acceptanceStatus='ACCEPTED' must include acceptedAt timestamp.",
        )

    existing = db.execute(
        select(ServiceMilestone).where(
            ServiceMilestone.organization_id == event.organization_id,
            ServiceMilestone.source_system_id == source_system.id,
            ServiceMilestone.external_record_id == event.external_record_id,
        )
    ).scalar_one_or_none()

    now = datetime.now(timezone.utc)
    if existing is not None:
        existing.work_order_id = wo_id or existing.work_order_id
        existing.deliverable_doc_id = doc_id or existing.deliverable_doc_id
        existing.actual_delivered_date = actual_deliv or existing.actual_delivered_date
        existing.submitted_at = submitted_at or existing.submitted_at
        existing.milestone_status = str(p.get("milestoneStatus") or existing.milestone_status).upper()
        existing.acceptance_status = acceptance_status
        existing.accepted_by_name = p.get("acceptedByName") or existing.accepted_by_name
        existing.accepted_at = accepted_at or existing.accepted_at
        existing.rejection_reason = p.get("rejectionReason") or existing.rejection_reason
        existing.external_version = event.external_version
        existing.source_updated_at = event.source_occurred_at
        existing.last_synced_at = now
        existing.ingested_event_id = event.id
        existing.raw_metadata = p
        existing.updated_at = now
        db.flush()
        return result_cls("SERVICE_MILESTONE", existing.id, "UPDATED", unblocks_parent_ref=ms_code)

    rec = ServiceMilestone(
        organization_id=event.organization_id,
        supplier_id=supplier_id,
        contract_id=contract_id,
        purchase_order_id=po_id,
        work_order_id=wo_id,
        deliverable_doc_id=doc_id,
        source_system_id=source_system.id,
        ingested_event_id=event.id,
        external_record_id=event.external_record_id,
        external_version=event.external_version,
        milestone_code=ms_code,
        title=str(p.get("title") or ms_code),
        description=str(p.get("description") or ""),
        sequence_order=int(p.get("sequenceOrder") or 1),
        planned_due_date=planned_due,
        actual_delivered_date=actual_deliv,
        submitted_at=submitted_at,
        weight_pct=weight_pct,
        source_currency=src_ccy,
        currency=norm_ccy,
        planned_amount=planned_amt,
        milestone_status=str(p.get("milestoneStatus") or "PLANNED").upper(),
        acceptance_status=acceptance_status,
        accepted_by_name=p.get("acceptedByName"),
        accepted_at=accepted_at,
        rejection_reason=p.get("rejectionReason"),
        source_updated_at=event.source_occurred_at,
        last_synced_at=now,
        raw_metadata=p,
    )
    db.add(rec)
    db.flush()
    return result_cls("SERVICE_MILESTONE", rec.id, "INSERTED", unblocks_parent_ref=ms_code)


def persist_service_entry_sheet(
    db: Session,
    event: IngestionEvent,
    source_system: SourceSystem,
    *,
    parse_decimal: Callable[..., Decimal],
    parse_date: Callable[..., date],
    parse_datetime: Callable[..., datetime],
    normalize_currency: Callable[[Any], tuple[str, str]],
    normalize_uom: Callable[..., tuple[str, str, Decimal]],
    result_cls: type[Any],
) -> Any:
    p = event.raw_payload
    supplier_id = resolve_supplier_id(
        db,
        organization_id=event.organization_id,
        source_system=source_system,
        external_vendor_id=p.get("externalVendorId"),
        required=True,
    )
    assert supplier_id is not None

    contract_id = _resolve_contract_id(
        db,
        organization_id=event.organization_id,
        source_system_id=source_system.id,
        payload=p,
        required=False,
    )

    po_id: Optional[UUID] = None
    po_lines_by_num: dict[int, PurchaseOrderLine] = {}
    if p.get("poNumber"):
        po_num = str(p["poNumber"]).strip().upper()
        po = db.execute(
            select(PurchaseOrder).where(
                PurchaseOrder.organization_id == event.organization_id,
                PurchaseOrder.po_number == po_num,
            )
        ).scalar_one_or_none()
        if po is None:
            raise QuarantineRequiredError(
                "MISSING_PARENT",
                f"Parent PurchaseOrder '{po_num}' not found yet for ServiceEntrySheet.",
                validation_errors=[{"code": "MISSING_PARENT", "parentType": "PURCHASE_ORDER", "parentRef": po_num}],
            )
        po_id = po.id
        po_lines_by_num = {
            pl.line_number: pl
            for pl in db.execute(
                select(PurchaseOrderLine).where(
                    PurchaseOrderLine.organization_id == event.organization_id,
                    PurchaseOrderLine.purchase_order_id == po.id,
                )
            ).scalars().all()
        }

    wo_id: Optional[UUID] = None
    if p.get("workOrderNumber"):
        wo_num = str(p["workOrderNumber"]).strip().upper()
        wo = db.execute(
            select(ServiceWorkOrder).where(
                ServiceWorkOrder.organization_id == event.organization_id,
                ServiceWorkOrder.work_order_number == wo_num,
            )
        ).scalar_one_or_none()
        if wo is None:
            raise QuarantineRequiredError(
                "MISSING_PARENT",
                f"Parent ServiceWorkOrder '{wo_num}' not found yet for ServiceEntrySheet.",
                validation_errors=[
                    {"code": "MISSING_PARENT", "parentType": "SERVICE_WORK_ORDER", "parentRef": wo_num}
                ],
            )
        wo_id = wo.id
        if contract_id is None:
            contract_id = wo.contract_id
        if po_id is None:
            po_id = wo.purchase_order_id

    ses_number = str(p.get("sesNumber") or "").strip().upper()
    if not ses_number:
        raise QuarantineRequiredError("INVALID_ENVELOPE", "SERVICE_ENTRY_SHEET missing sesNumber.")

    period_start = parse_date(p.get("servicePeriodStart"), "servicePeriodStart")
    period_end = parse_date(p.get("servicePeriodEnd"), "servicePeriodEnd")
    if period_end < period_start:
        raise QuarantineRequiredError("INVALID_ENVELOPE", "servicePeriodEnd cannot precede servicePeriodStart.")

    src_ccy, norm_ccy = normalize_currency(p.get("currency") or "USD")
    sub_amt = parse_decimal(p.get("sourceSubmittedAmount", "0"), "sourceSubmittedAmount", MONEY_QUANT)
    acc_amt = parse_decimal(p.get("sourceAcceptedAmount", "0"), "sourceAcceptedAmount", MONEY_QUANT)
    rej_amt = parse_decimal(p.get("sourceRejectedAmount", "0"), "sourceRejectedAmount", MONEY_QUANT)
    pend_amt = parse_decimal(p.get("sourcePendingAmount", "0"), "sourcePendingAmount", MONEY_QUANT)

    acceptance_status = str(p.get("acceptanceStatus") or "PENDING_ACCEPTANCE").strip().upper()
    submitted_at = parse_datetime(p["submittedAt"], "submittedAt") if p.get("submittedAt") else None
    accepted_at = parse_datetime(p["acceptedAt"], "acceptedAt") if p.get("acceptedAt") else None
    if acceptance_status == "ACCEPTED" and accepted_at is None:
        raise QuarantineRequiredError(
            "INVALID_ENVELOPE",
            "SERVICE_ENTRY_SHEET with acceptanceStatus='ACCEPTED' requires acceptedAt timestamp.",
        )

    plant_target = resolve_master_entity(
        db,
        organization_id=event.organization_id,
        source_system_id=source_system.id,
        entity_type="PLANT",
        external_entity_id=p.get("externalPlantId"),
        required=False,
    )

    # Validate all lines BEFORE writing header so disjoint invariant is enforced atomically
    normalized_lines: list[dict[str, Any]] = []
    for raw_line in p.get("lines") or []:
        po_line_id: Optional[UUID] = None
        target_uom: Optional[str] = None
        if raw_line.get("poLineNumber") is not None and po_lines_by_num:
            pl = po_lines_by_num.get(int(raw_line["poLineNumber"]))
            if pl is None:
                raise QuarantineRequiredError(
                    "MISSING_PARENT", f"Referenced PO line #{raw_line['poLineNumber']} not found."
                )
            po_line_id = pl.id
            target_uom = pl.uom

        svc_code = _resolve_service_code(
            db,
            organization_id=event.organization_id,
            source_system_id=source_system.id,
            payload=raw_line,
            required=True,
        )
        assert svc_code is not None

        rate_card_id: Optional[UUID] = None
        if raw_line.get("rateCardCode"):
            rc = db.execute(
                select(ServiceRateCard).where(
                    ServiceRateCard.organization_id == event.organization_id,
                    ServiceRateCard.rate_card_code == str(raw_line["rateCardCode"]).strip().upper(),
                )
            ).scalars().first()
            rate_card_id = rc.id if rc else None

        milestone_id: Optional[UUID] = None
        if raw_line.get("milestoneCode"):
            ms = db.execute(
                select(ServiceMilestone).where(
                    ServiceMilestone.organization_id == event.organization_id,
                    ServiceMilestone.milestone_code == str(raw_line["milestoneCode"]).strip().upper(),
                )
            ).scalars().first()
            milestone_id = ms.id if ms else None

        src_uom, norm_uom, uom_factor = normalize_uom(
            raw_line.get("sourceUom") or raw_line.get("uom") or "HR",
            target_uom=target_uom,
            explicit_factor=raw_line.get("uomConversionFactor"),
        )
        sub_qty = (
            parse_decimal(raw_line.get("submittedQty"), "submittedQty", QTY_QUANT) * uom_factor
        ).quantize(QTY_QUANT, rounding=ROUND_HALF_UP)
        acc_qty = (
            parse_decimal(raw_line.get("acceptedQty", "0"), "acceptedQty", QTY_QUANT) * uom_factor
        ).quantize(QTY_QUANT, rounding=ROUND_HALF_UP)
        rej_qty = (
            parse_decimal(raw_line.get("rejectedQty", "0"), "rejectedQty", QTY_QUANT) * uom_factor
        ).quantize(QTY_QUANT, rounding=ROUND_HALF_UP)
        if raw_line.get("pendingQty") is not None:
            pend_qty = (
                parse_decimal(raw_line["pendingQty"], "pendingQty", QTY_QUANT) * uom_factor
            ).quantize(QTY_QUANT, rounding=ROUND_HALF_UP)
        else:
            pend_qty = (sub_qty - acc_qty - rej_qty).quantize(QTY_QUANT, rounding=ROUND_HALF_UP)

        if sub_qty <= Decimal("0") or acc_qty < Decimal("0") or rej_qty < Decimal("0") or pend_qty < Decimal("0"):
            raise QuarantineRequiredError("INVALID_ENVELOPE", "ServiceEntryLine quantities out of bounds.")
        if (acc_qty + rej_qty + pend_qty) != sub_qty:
            raise QuarantineRequiredError(
                "INVALID_ENVELOPE",
                f"ServiceEntryLine #{raw_line['lineNumber']} violates disjoint invariant: "
                f"accepted({acc_qty}) + rejected({rej_qty}) + pending({pend_qty}) != submitted({sub_qty}).",
            )

        unit_rate = parse_decimal(raw_line.get("sourceUnitRate", "0"), "sourceUnitRate", MONEY_QUANT)
        src_line_amt = parse_decimal(
            raw_line.get("sourceLineAmount", sub_qty * unit_rate), "sourceLineAmount", MONEY_QUANT
        )
        norm_line_amt = parse_decimal(
            raw_line.get("normalizedLineAmount", src_line_amt), "normalizedLineAmount", MONEY_QUANT
        )
        normalized_lines.append(
            {
                "purchase_order_line_id": po_line_id,
                "rate_card_id": rate_card_id,
                "milestone_id": milestone_id,
                "line_number": int(raw_line["lineNumber"]),
                "external_line_id": raw_line.get("externalLineId"),
                "service_code": svc_code,
                "role_or_skill_tier": raw_line.get("roleOrSkillTier"),
                "description": str(raw_line.get("description") or svc_code),
                "source_uom": src_uom,
                "uom": norm_uom,
                "uom_conversion_factor": uom_factor,
                "submitted_qty": sub_qty,
                "accepted_qty": acc_qty,
                "rejected_qty": rej_qty,
                "pending_qty": pend_qty,
                "source_unit_rate": unit_rate,
                "source_line_amount": src_line_amt,
                "normalized_line_amount": norm_line_amt,
                "currency": norm_ccy,
                "raw_metadata": raw_line,
            }
        )

    existing = db.execute(
        select(ServiceEntrySheet).where(
            ServiceEntrySheet.organization_id == event.organization_id,
            ServiceEntrySheet.source_system_id == source_system.id,
            ServiceEntrySheet.external_record_id == event.external_record_id,
        )
    ).scalar_one_or_none()

    now = datetime.now(timezone.utc)
    if existing is not None:
        ses = existing
        ses.acceptance_status = acceptance_status
        ses.source_submitted_amount = sub_amt
        ses.source_accepted_amount = acc_amt
        ses.source_rejected_amount = rej_amt
        ses.source_pending_amount = pend_amt
        ses.accepted_by_name = p.get("acceptedByName") or ses.accepted_by_name
        ses.accepted_at = accepted_at or ses.accepted_at
        ses.rejection_reason = p.get("rejectionReason") or ses.rejection_reason
        ses.external_version = event.external_version
        ses.source_updated_at = event.source_occurred_at
        ses.last_synced_at = now
        ses.ingested_event_id = event.id
        ses.raw_metadata = p
        ses.updated_at = now
        action = "UPDATED"
    else:
        ses = ServiceEntrySheet(
            organization_id=event.organization_id,
            supplier_id=supplier_id,
            contract_id=contract_id,
            purchase_order_id=po_id,
            work_order_id=wo_id,
            plant_id=plant_target.plant_id if plant_target else None,
            source_system_id=source_system.id,
            ingested_event_id=event.id,
            external_record_id=event.external_record_id,
            external_version=event.external_version,
            ses_number=ses_number,
            service_period_start=period_start,
            service_period_end=period_end,
            submitted_at=submitted_at,
            acceptance_status=acceptance_status,
            source_currency=src_ccy,
            currency=norm_ccy,
            source_submitted_amount=sub_amt,
            source_accepted_amount=acc_amt,
            source_rejected_amount=rej_amt,
            source_pending_amount=pend_amt,
            accepted_by_name=p.get("acceptedByName"),
            accepted_at=accepted_at,
            rejection_reason=p.get("rejectionReason"),
            is_latest=True,
            source_updated_at=event.source_occurred_at,
            last_synced_at=now,
            raw_metadata=p,
        )
        db.add(ses)
        action = "INSERTED"
    db.flush()

    for nl in normalized_lines:
        existing_line = db.execute(
            select(ServiceEntryLine).where(
                ServiceEntryLine.organization_id == event.organization_id,
                ServiceEntryLine.service_entry_sheet_id == ses.id,
                ServiceEntryLine.line_number == nl["line_number"],
            )
        ).scalar_one_or_none()
        if existing_line is not None:
            for k, v in nl.items():
                setattr(existing_line, k, v)
            existing_line.updated_at = now
        else:
            db.add(
                ServiceEntryLine(
                    organization_id=event.organization_id,
                    service_entry_sheet_id=ses.id,
                    **nl,
                )
            )
    db.flush()
    return result_cls("SERVICE_ENTRY_SHEET", ses.id, action, unblocks_parent_ref=ses_number)


def persist_service_timesheet(
    db: Session,
    event: IngestionEvent,
    source_system: SourceSystem,
    *,
    parse_decimal: Callable[..., Decimal],
    parse_date: Callable[..., date],
    parse_datetime: Callable[..., datetime],
    normalize_uom: Callable[..., tuple[str, str, Decimal]],
    result_cls: type[Any],
) -> Any:
    p = event.raw_payload
    supplier_id = resolve_supplier_id(
        db,
        organization_id=event.organization_id,
        source_system=source_system,
        external_vendor_id=p.get("externalVendorId"),
        required=True,
    )
    assert supplier_id is not None

    contract_id = _resolve_contract_id(
        db,
        organization_id=event.organization_id,
        source_system_id=source_system.id,
        payload=p,
        required=False,
    )

    wo_id: Optional[UUID] = None
    if p.get("workOrderNumber"):
        wo_num = str(p["workOrderNumber"]).strip().upper()
        wo = db.execute(
            select(ServiceWorkOrder).where(
                ServiceWorkOrder.organization_id == event.organization_id,
                ServiceWorkOrder.work_order_number == wo_num,
            )
        ).scalar_one_or_none()
        if wo is None:
            raise QuarantineRequiredError(
                "MISSING_PARENT",
                f"Parent ServiceWorkOrder '{wo_num}' not found yet for timesheet.",
                validation_errors=[
                    {"code": "MISSING_PARENT", "parentType": "SERVICE_WORK_ORDER", "parentRef": wo_num}
                ],
            )
        wo_id = wo.id
        if contract_id is None:
            contract_id = wo.contract_id

    ses_id: Optional[UUID] = None
    ses_line_id: Optional[UUID] = None
    if p.get("sesNumber"):
        ses_num = str(p["sesNumber"]).strip().upper()
        ses = db.execute(
            select(ServiceEntrySheet).where(
                ServiceEntrySheet.organization_id == event.organization_id,
                ServiceEntrySheet.ses_number == ses_num,
            )
        ).scalar_one_or_none()
        if ses is None:
            raise QuarantineRequiredError(
                "MISSING_PARENT",
                f"Parent ServiceEntrySheet '{ses_num}' not found yet for timesheet.",
                validation_errors=[
                    {"code": "MISSING_PARENT", "parentType": "SERVICE_ENTRY_SHEET", "parentRef": ses_num}
                ],
            )
        ses_id = ses.id
        if p.get("sesLineNumber") is not None:
            sl = db.execute(
                select(ServiceEntryLine).where(
                    ServiceEntryLine.organization_id == event.organization_id,
                    ServiceEntryLine.service_entry_sheet_id == ses.id,
                    ServiceEntryLine.line_number == int(p["sesLineNumber"]),
                )
            ).scalar_one_or_none()
            ses_line_id = sl.id if sl else None

    rate_card_id: Optional[UUID] = None
    if p.get("rateCardCode"):
        rc = db.execute(
            select(ServiceRateCard).where(
                ServiceRateCard.organization_id == event.organization_id,
                ServiceRateCard.rate_card_code == str(p["rateCardCode"]).strip().upper(),
            )
        ).scalars().first()
        rate_card_id = rc.id if rc else None

    ts_ref = str(p.get("timesheetRef") or "").strip().upper()
    worker_id = str(p.get("workerExternalId") or "").strip()
    if not ts_ref or not worker_id:
        raise QuarantineRequiredError("INVALID_ENVELOPE", "SERVICE_TIMESHEET requires timesheetRef and workerExternalId.")

    _, billing_unit, _ = normalize_uom(p.get("billingUnit") or "HR")
    reg_h = parse_decimal(p.get("regularHours", "0"), "regularHours", HOURS_QUANT)
    ot_h = parse_decimal(p.get("overtimeHours", "0"), "overtimeHours", HOURS_QUANT)
    hol_h = parse_decimal(p.get("holidayHours", "0"), "holidayHours", HOURS_QUANT)
    sub_h = (reg_h + ot_h + hol_h).quantize(HOURS_QUANT, rounding=ROUND_HALF_UP)
    if p.get("submittedHours") is not None:
        provided_sub = parse_decimal(p["submittedHours"], "submittedHours", HOURS_QUANT)
        if provided_sub != sub_h:
            raise QuarantineRequiredError("INVALID_ENVELOPE", "submittedHours != regular + overtime + holiday.")
    app_h = parse_decimal(p.get("approvedHours", "0"), "approvedHours", HOURS_QUANT)
    if sub_h > Decimal("24.0000") or app_h > sub_h or app_h < Decimal("0"):
        raise QuarantineRequiredError("INVALID_ENVELOPE", "Timesheet hours violate daily cap or approved <= submitted.")

    work_dt = parse_date(p.get("workDate"), "workDate")
    approved_at = parse_datetime(p["approvedAt"], "approvedAt") if p.get("approvedAt") else None

    existing = db.execute(
        select(ServiceTimesheet).where(
            ServiceTimesheet.organization_id == event.organization_id,
            ServiceTimesheet.source_system_id == source_system.id,
            ServiceTimesheet.external_record_id == event.external_record_id,
        )
    ).scalar_one_or_none()

    now = datetime.now(timezone.utc)
    if existing is not None:
        existing.work_order_id = wo_id or existing.work_order_id
        existing.service_entry_sheet_id = ses_id or existing.service_entry_sheet_id
        existing.service_entry_line_id = ses_line_id or existing.service_entry_line_id
        existing.regular_hours = reg_h
        existing.overtime_hours = ot_h
        existing.holiday_hours = hol_h
        existing.submitted_hours = sub_h
        existing.approved_hours = app_h
        existing.approval_status = str(p.get("approvalStatus") or existing.approval_status).upper()
        existing.approved_by_name = p.get("approvedByName") or existing.approved_by_name
        existing.approved_at = approved_at or existing.approved_at
        existing.attendance_evidence_verified = bool(
            p.get("attendanceEvidenceVerified", existing.attendance_evidence_verified)
        )
        existing.external_version = event.external_version
        existing.source_updated_at = event.source_occurred_at
        existing.last_synced_at = now
        existing.ingested_event_id = event.id
        existing.raw_metadata = p
        existing.updated_at = now
        db.flush()
        return result_cls("SERVICE_TIMESHEET", existing.id, "UPDATED")

    rec = ServiceTimesheet(
        organization_id=event.organization_id,
        supplier_id=supplier_id,
        contract_id=contract_id,
        work_order_id=wo_id,
        service_entry_sheet_id=ses_id,
        service_entry_line_id=ses_line_id,
        rate_card_id=rate_card_id,
        source_system_id=source_system.id,
        ingested_event_id=event.id,
        external_record_id=event.external_record_id,
        external_version=event.external_version,
        timesheet_ref=ts_ref,
        worker_external_id=worker_id,
        worker_role_tier=str(p.get("workerRoleTier") or "TECHNICIAN"),
        work_date=work_dt,
        billing_unit=billing_unit,
        regular_hours=reg_h,
        overtime_hours=ot_h,
        holiday_hours=hol_h,
        submitted_hours=sub_h,
        approved_hours=app_h,
        approval_status=str(p.get("approvalStatus") or "SUBMITTED").upper(),
        approved_by_name=p.get("approvedByName"),
        approved_at=approved_at,
        attendance_evidence_verified=bool(p.get("attendanceEvidenceVerified", False)),
        source_updated_at=event.source_occurred_at,
        last_synced_at=now,
        raw_metadata=p,
    )
    db.add(rec)
    db.flush()
    return result_cls("SERVICE_TIMESHEET", rec.id, "INSERTED")


def persist_service_incident(
    db: Session,
    event: IngestionEvent,
    source_system: SourceSystem,
    *,
    parse_decimal: Callable[..., Decimal],
    parse_datetime: Callable[..., datetime],
    result_cls: type[Any],
) -> Any:
    p = event.raw_payload
    supplier_id = resolve_supplier_id(
        db,
        organization_id=event.organization_id,
        source_system=source_system,
        external_vendor_id=p.get("externalVendorId"),
        required=True,
    )
    assert supplier_id is not None

    contract_id = _resolve_contract_id(
        db,
        organization_id=event.organization_id,
        source_system_id=source_system.id,
        payload=p,
        required=False,
    )

    wo_id: Optional[UUID] = None
    if p.get("workOrderNumber"):
        wo_num = str(p["workOrderNumber"]).strip().upper()
        wo = db.execute(
            select(ServiceWorkOrder).where(
                ServiceWorkOrder.organization_id == event.organization_id,
                ServiceWorkOrder.work_order_number == wo_num,
            )
        ).scalar_one_or_none()
        if wo is None:
            raise QuarantineRequiredError(
                "MISSING_PARENT",
                f"Parent ServiceWorkOrder '{wo_num}' not found yet for incident.",
            )
        wo_id = wo.id
        if contract_id is None:
            contract_id = wo.contract_id

    inc_num = str(p.get("incidentNumber") or "").strip().upper()
    if not inc_num:
        raise QuarantineRequiredError("INVALID_ENVELOPE", "SERVICE_INCIDENT missing incidentNumber.")

    opened_at = parse_datetime(p.get("openedAt"), "openedAt")
    ack_at = parse_datetime(p["acknowledgedAt"], "acknowledgedAt") if p.get("acknowledgedAt") else None
    resp_at = parse_datetime(p["respondedAt"], "respondedAt") if p.get("respondedAt") else None
    res_at = parse_datetime(p["resolvedAt"], "resolvedAt") if p.get("resolvedAt") else None
    closed_at = parse_datetime(p["closedAt"], "closedAt") if p.get("closedAt") else None
    dt_mins = parse_decimal(p.get("downtimeMinutes", "0"), "downtimeMinutes", HOURS_QUANT)
    exc_mins = parse_decimal(p.get("excusedDowntimeMinutes", "0"), "excusedDowntimeMinutes", HOURS_QUANT)
    if exc_mins > dt_mins or dt_mins < Decimal("0") or exc_mins < Decimal("0"):
        raise QuarantineRequiredError("INVALID_ENVELOPE", "excusedDowntimeMinutes cannot exceed downtimeMinutes.")

    existing = db.execute(
        select(ServiceIncident).where(
            ServiceIncident.organization_id == event.organization_id,
            ServiceIncident.source_system_id == source_system.id,
            ServiceIncident.external_record_id == event.external_record_id,
        )
    ).scalar_one_or_none()

    now = datetime.now(timezone.utc)
    if existing is not None:
        # Preserve original opened_at / acknowledged_at / responded_at timestamps for SLA traceability
        existing.acknowledged_at = existing.acknowledged_at or ack_at
        existing.responded_at = existing.responded_at or resp_at
        existing.resolved_at = res_at or existing.resolved_at
        existing.closed_at = closed_at or existing.closed_at
        existing.downtime_minutes = dt_mins
        existing.excused_downtime_minutes = exc_mins
        existing.fault_attribution = str(p.get("faultAttribution") or existing.fault_attribution).upper()
        new_status = str(p.get("incidentStatus") or existing.incident_status).upper()
        if new_status == "REOPENED" and existing.incident_status != "REOPENED":
            existing.reopen_count += 1
        existing.incident_status = new_status
        existing.root_cause_summary = str(p.get("rootCauseSummary") or existing.root_cause_summary)
        existing.external_version = event.external_version
        existing.source_updated_at = event.source_occurred_at
        existing.last_synced_at = now
        existing.ingested_event_id = event.id
        existing.raw_metadata = p
        existing.updated_at = now
        db.flush()
        return result_cls("SERVICE_INCIDENT", existing.id, "UPDATED", unblocks_parent_ref=inc_num)

    rec = ServiceIncident(
        organization_id=event.organization_id,
        supplier_id=supplier_id,
        contract_id=contract_id,
        work_order_id=wo_id,
        source_system_id=source_system.id,
        ingested_event_id=event.id,
        external_record_id=event.external_record_id,
        external_version=event.external_version,
        incident_number=inc_num,
        incident_category=str(p.get("incidentCategory") or "EQUIPMENT_BREAKDOWN").upper(),
        asset_tag=p.get("assetTag"),
        service_location=p.get("serviceLocation"),
        severity=str(p.get("severity") or "P2_HIGH").upper(),
        opened_at=opened_at,
        acknowledged_at=ack_at,
        responded_at=resp_at,
        resolved_at=res_at,
        closed_at=closed_at,
        downtime_minutes=dt_mins,
        excused_downtime_minutes=exc_mins,
        fault_attribution=str(p.get("faultAttribution") or "UNASSIGNED").upper(),
        reopen_count=int(p.get("reopenCount") or 0),
        incident_status=str(p.get("incidentStatus") or "OPEN").upper(),
        root_cause_summary=str(p.get("rootCauseSummary") or ""),
        source_updated_at=event.source_occurred_at,
        last_synced_at=now,
        raw_metadata=p,
    )
    db.add(rec)
    db.flush()
    return result_cls("SERVICE_INCIDENT", rec.id, "INSERTED", unblocks_parent_ref=inc_num)


def persist_service_sla_measurement(
    db: Session,
    event: IngestionEvent,
    source_system: SourceSystem,
    *,
    parse_decimal: Callable[..., Decimal],
    parse_date: Callable[..., date],
    result_cls: type[Any],
) -> Any:
    p = event.raw_payload
    supplier_id = resolve_supplier_id(
        db,
        organization_id=event.organization_id,
        source_system=source_system,
        external_vendor_id=p.get("externalVendorId"),
        required=True,
    )
    assert supplier_id is not None

    contract_id = _resolve_contract_id(
        db,
        organization_id=event.organization_id,
        source_system_id=source_system.id,
        payload=p,
        required=True,
    )
    assert contract_id is not None

    sla_code = str(p.get("slaCode") or "").strip().upper()
    if not sla_code:
        raise QuarantineRequiredError("INVALID_ENVELOPE", "SERVICE_SLA_MEASUREMENT missing slaCode.")
    sla_def = db.execute(
        select(ServiceSlaDefinition)
        .where(
            ServiceSlaDefinition.organization_id == event.organization_id,
            ServiceSlaDefinition.contract_id == contract_id,
            ServiceSlaDefinition.sla_code == sla_code,
        )
        .order_by(ServiceSlaDefinition.effective_from.desc())
    ).scalars().first()
    if sla_def is None:
        raise QuarantineRequiredError(
            "MISSING_PARENT",
            f"ServiceSlaDefinition '{sla_code}' not found for contract.",
            validation_errors=[
                {"code": "MISSING_PARENT", "parentType": "SERVICE_SLA_DEFINITION", "parentRef": sla_code}
            ],
        )

    wo_id: Optional[UUID] = None
    if p.get("workOrderNumber"):
        wo_num = str(p["workOrderNumber"]).strip().upper()
        wo = db.execute(
            select(ServiceWorkOrder).where(
                ServiceWorkOrder.organization_id == event.organization_id,
                ServiceWorkOrder.work_order_number == wo_num,
            )
        ).scalar_one_or_none()
        if wo is None:
            raise QuarantineRequiredError("MISSING_PARENT", f"Work order '{wo_num}' not found.")
        wo_id = wo.id

    inc_id: Optional[UUID] = None
    if p.get("incidentNumber"):
        inc_num = str(p["incidentNumber"]).strip().upper()
        inc = db.execute(
            select(ServiceIncident).where(
                ServiceIncident.organization_id == event.organization_id,
                ServiceIncident.incident_number == inc_num,
            )
        ).scalar_one_or_none()
        if inc is None:
            raise QuarantineRequiredError("MISSING_PARENT", f"Incident '{inc_num}' not found.")
        inc_id = inc.id

    meas_code = str(p.get("measurementCode") or "").strip().upper()
    if not meas_code:
        raise QuarantineRequiredError("INVALID_ENVELOPE", "SERVICE_SLA_MEASUREMENT missing measurementCode.")
    period_start = parse_date(p.get("periodStart"), "periodStart")
    period_end = parse_date(p.get("periodEnd"), "periodEnd")
    if period_end < period_start:
        raise QuarantineRequiredError("INVALID_ENVELOPE", "periodEnd cannot precede periodStart.")

    measured_val = parse_decimal(p.get("measuredValue"), "measuredValue", MONEY_QUANT)
    target_snap = (
        parse_decimal(p["targetValueSnapshot"], "targetValueSnapshot", MONEY_QUANT)
        if p.get("targetValueSnapshot") is not None
        else sla_def.target_value
    )

    # Governance invariant: ingested measurements default to UNVERIFIED (never AI-authoritative)
    verif_status = str(p.get("verificationStatus") or "UNVERIFIED").strip().upper()
    if verif_status == "VERIFIED" and bool(p.get("isAiDerived", False)):
        verif_status = "UNVERIFIED"

    existing = db.execute(
        select(ServiceSlaMeasurement).where(
            ServiceSlaMeasurement.organization_id == event.organization_id,
            ServiceSlaMeasurement.source_system_id == source_system.id,
            ServiceSlaMeasurement.external_record_id == event.external_record_id,
        )
    ).scalar_one_or_none()

    now = datetime.now(timezone.utc)
    if existing is not None:
        existing.measured_value = measured_val
        existing.source_reported_result = str(
            p.get("sourceReportedResult") or existing.source_reported_result
        ).upper()
        existing.verification_status = verif_status
        existing.external_version = event.external_version
        existing.source_updated_at = event.source_occurred_at
        existing.last_synced_at = now
        existing.ingested_event_id = event.id
        existing.raw_metadata = p
        existing.updated_at = now
        db.flush()
        return result_cls("SERVICE_SLA_MEASUREMENT", existing.id, "UPDATED")

    rec = ServiceSlaMeasurement(
        organization_id=event.organization_id,
        supplier_id=supplier_id,
        contract_id=contract_id,
        sla_definition_id=sla_def.id,
        work_order_id=wo_id,
        incident_id=inc_id,
        source_system_id=source_system.id,
        ingested_event_id=event.id,
        external_record_id=event.external_record_id,
        external_version=event.external_version,
        measurement_code=meas_code,
        period_start=period_start,
        period_end=period_end,
        measured_value=measured_val,
        target_value_snapshot=target_snap,
        measurement_unit=str(p.get("measurementUnit") or sla_def.measurement_unit).upper(),
        measurement_basis=str(p.get("measurementBasis") or sla_def.time_basis).upper(),
        sample_size=int(p.get("sampleSize") or 1),
        source_reported_result=str(p.get("sourceReportedResult") or "PENDING").upper(),
        verification_status=verif_status,
        is_latest=True,
        source_updated_at=event.source_occurred_at,
        last_synced_at=now,
        raw_metadata=p,
    )
    db.add(rec)
    db.flush()
    return result_cls("SERVICE_SLA_MEASUREMENT", rec.id, "INSERTED")
