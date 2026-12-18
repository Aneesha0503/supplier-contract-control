"""Deterministic SLA Clock Calculation & Credit Eligibility Engine (Task 2D.2b).

Exact Clock Calculation Policy:
1. Uses source-recorded UTC-aware timestamps (`opened_at`, `responded_at`, `resolved_at`).
   Never invents missing timestamps; missing required timestamps yield `UNRESOLVED`.
2. Timezone resolution: `Plant.timezone` -> `Organization.default_timezone` -> `"UTC"` via `zoneinfo.ZoneInfo`.
3. `CALENDAR_HOURS`: exact `(end - start)` in seconds divided by `3600` using Python `Decimal`.
4. `BUSINESS_HOURS`: requires explicit `businessCalendar` dict in `sla_def.raw_metadata["businessCalendar"]`
   (e.g. `{"workDays": [0, 1, 2, 3, 4], "startHour": 8, "endHour": 17, "holidays": ["2026-12-25"]}`).
   If absent or invalid, returns `UNRESOLVED` (NEVER silently guesses 9-to-5).
5. Clock pauses (`incident.raw_metadata.get("clockPauses", [])`, items `{pausedAt, resumedAt, approved, reason}`)
   and `excused_downtime_minutes`: validates `pausedAt` and `resumedAt` (`resumedAt >= pausedAt`).
   Invalid/inverted pauses emit `has_invalid_pause=True`. ONLY `approved == True` pauses are subtracted;
   unapproved exclusions are tracked in `unapproved_paused_hours` and NEVER deducted.
6. Preserves original incident timeline and `service_sla_measurements` verbatim.
7. Reopened incidents (`reopen_count > 0` or `incident_status == "REOPENED"`): cumulative resolution
   clock runs from original `opened_at` to final `resolved_at` minus approved pause intervals.
8. Overlapping incidents (same `asset_tag` or `work_order_id` with intersecting active windows) are
   flagged and deduplicated for SLA credit eligibility so overlapping incidents never create duplicate credits.
9. Response and resolution SLAs are evaluated independently.
10. Missing SLA definition yields `UNRESOLVED` (never assumes a default threshold).
11. Compares computed incident metrics against latest source `ServiceSlaMeasurement` and flags conflicts
    exceeding `0.01`. Preserves original measurements even when `WAIVED` or `EXCUSED`.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID
from zoneinfo import ZoneInfo

from app.core.money import LEDGER_QUANT, ROUNDING_MODE, quantize_ledger
from app.models.services import ServiceIncident, ServiceSlaDefinition, ServiceSlaMeasurement
from app.modules.assurance.models import EvidenceRef, UnresolvedCondition, ZERO
from app.modules.assurance.services.evidence_loader import LoadedServiceEvidence
from app.modules.assurance.services.schemas import (
    SERVICE_RULE_ENGINE_VERSION,
    SlaMeasurementResult,
)
from app.modules.assurance.services.service_calculator import (
    TraceCollector,
    clamp_nonnegative,
    parse_iso_datetime,
    safe_decimal,
    sum_decimals,
)

SECONDS_PER_HOUR = Decimal("3600")
MINUTES_PER_HOUR = Decimal("60")
CONFLICT_TOLERANCE = Decimal("0.0100")


@dataclass
class SlaEvaluationOutput:
    measurements: list[SlaMeasurementResult] = field(default_factory=list)
    total_potential_sla_credit: Decimal = ZERO
    missing_sla_definition_count: int = 0
    missing_timestamp_count: int = 0
    missing_measurement_evidence_count: int = 0
    invalid_pause_count: int = 0
    unapproved_exclusion_count: int = 0
    reopened_incident_count: int = 0
    reopen_policy_missing_count: int = 0
    overlapping_incident_count: int = 0
    measurement_conflict_count: int = 0
    credit_unresolved_count: int = 0
    unresolved_conditions: list[UnresolvedCondition] = field(default_factory=list)


VALID_REOPEN_POLICIES: frozenset[str] = frozenset({"CONTINUOUS", "CUMULATIVE_ACTIVE"})


def _parse_reopen_intervals(incident: ServiceIncident) -> Optional[list[tuple[datetime, datetime]]]:
    """Parse explicit active resolution intervals for CUMULATIVE_ACTIVE policy.

    Accepts `raw_metadata["activeIntervals"]` (list of `{openedAt/startAt, resolvedAt/endAt}`)
    or `raw_metadata["reopenHistory"]` (list of `{reopenedAt/openedAt, resolvedAt}` paired with
    `incident.raw_metadata.get("initialResolvedAt")` or `incident.opened_at`).
    Returns None if any interval is missing or invalid (resolvedAt < openedAt).
    """
    meta = incident.raw_metadata if isinstance(incident.raw_metadata, dict) else {}
    raw_active = meta.get("activeIntervals")
    intervals: list[tuple[datetime, datetime]] = []
    if isinstance(raw_active, list) and len(raw_active) > 0:
        for item in raw_active:
            if not isinstance(item, dict):
                return None
            s = parse_iso_datetime(item.get("openedAt") or item.get("startAt"))
            e = parse_iso_datetime(item.get("resolvedAt") or item.get("endAt"))
            if s is None or e is None or e < s:
                return None
            intervals.append((s, e))
        return intervals

    history = meta.get("reopenHistory")
    init_res = parse_iso_datetime(meta.get("initialResolvedAt"))
    if isinstance(history, list) and len(history) > 0 and init_res is not None:
        if init_res < incident.opened_at:
            return None
        intervals.append((incident.opened_at, init_res))
        for item in history:
            if not isinstance(item, dict):
                return None
            s = parse_iso_datetime(item.get("reopenedAt") or item.get("openedAt"))
            e = parse_iso_datetime(item.get("resolvedAt"))
            if s is None or e is None or e < s:
                return None
            intervals.append((s, e))
        return intervals
    return None


def _get_zone(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name)
    except Exception:
        return ZoneInfo("UTC")


def _parse_business_calendar(raw_meta: Any) -> Optional[dict[str, Any]]:
    if not isinstance(raw_meta, dict):
        return None
    cal = raw_meta.get("businessCalendar")
    if not isinstance(cal, dict):
        return None
    work_days = cal.get("workDays")
    start_h = cal.get("startHour")
    end_h = cal.get("endHour")
    if not isinstance(work_days, list) or start_h is None or end_h is None:
        return None
    try:
        wd_set = {int(d) for d in work_days if 0 <= int(d) <= 6}
        sh = int(start_h)
        eh = int(end_h)
        if not wd_set or not (0 <= sh < eh <= 24):
            return None
    except (TypeError, ValueError):
        return None
    holidays_raw = cal.get("holidays", [])
    holidays: set[str] = set()
    if isinstance(holidays_raw, list):
        for h in holidays_raw:
            if isinstance(h, str):
                holidays.add(h.strip())
    return {"workDays": wd_set, "startHour": sh, "endHour": eh, "holidays": holidays}


def compute_elapsed_hours(
    start: datetime,
    end: datetime,
    *,
    time_basis: str,
    tz_name: str,
    business_calendar: Optional[dict[str, Any]] = None,
) -> Optional[Decimal]:
    """Compute exact elapsed hours between `start` and `end` as Decimal (no float)."""
    s_utc = start.astimezone(timezone.utc) if start.tzinfo else start.replace(tzinfo=timezone.utc)
    e_utc = end.astimezone(timezone.utc) if end.tzinfo else end.replace(tzinfo=timezone.utc)
    if e_utc <= s_utc:
        return ZERO

    if time_basis == "CALENDAR_HOURS":
        delta = e_utc - s_utc
        total_seconds = Decimal(delta.days * 86400 + delta.seconds) + (Decimal(delta.microseconds) / Decimal("1000000"))
        return (total_seconds / SECONDS_PER_HOUR).quantize(LEDGER_QUANT, rounding=ROUNDING_MODE)

    if time_basis == "BUSINESS_HOURS":
        if business_calendar is None:
            return None
        tz = _get_zone(tz_name)
        s_loc = s_utc.astimezone(tz)
        e_loc = e_utc.astimezone(tz)
        work_days: set[int] = business_calendar["workDays"]
        sh: int = business_calendar["startHour"]
        eh: int = business_calendar["endHour"]
        holidays: set[str] = business_calendar["holidays"]

        total_seconds = Decimal("0")
        cur_day: date = s_loc.date()
        end_day: date = e_loc.date()
        while cur_day <= end_day:
            if cur_day.weekday() in work_days and cur_day.isoformat() not in holidays:
                win_start = datetime.combine(cur_day, time(sh, 0), tzinfo=tz)
                if eh == 24:
                    win_end = datetime.combine(cur_day + timedelta(days=1), time(0, 0), tzinfo=tz)
                else:
                    win_end = datetime.combine(cur_day, time(eh, 0), tzinfo=tz)
                seg_start = max(s_loc, win_start)
                seg_end = min(e_loc, win_end)
                if seg_end > seg_start:
                    d_utc = seg_end.astimezone(timezone.utc) - seg_start.astimezone(timezone.utc)
                    total_seconds += Decimal(d_utc.days * 86400 + d_utc.seconds) + (
                        Decimal(d_utc.microseconds) / Decimal("1000000")
                    )
            cur_day += timedelta(days=1)
        return (total_seconds / SECONDS_PER_HOUR).quantize(LEDGER_QUANT, rounding=ROUNDING_MODE)

    return None


def _compare_metric(actual: Decimal, operator: str, target: Decimal) -> bool:
    """Return True if SLA target is MET."""
    if operator == "LTE":
        return actual <= target
    if operator == "LT":
        return actual < target
    if operator == "GTE":
        return actual >= target
    if operator == "GT":
        return actual > target
    if operator == "EQ":
        return actual == target
    return False


def _breach_delta(actual: Decimal, operator: str, target: Decimal) -> Decimal:
    if _compare_metric(actual, operator, target):
        return ZERO
    if operator in ("LTE", "LT"):
        return quantize_ledger(actual - target)
    if operator in ("GTE", "GT"):
        return quantize_ledger(target - actual)
    return quantize_ledger(abs(actual - target))


def _evaluate_pauses(
    incident: ServiceIncident,
    *,
    win_start: datetime,
    win_end: datetime,
    time_basis: str,
    tz_name: str,
    business_calendar: Optional[dict[str, Any]],
) -> tuple[Decimal, Decimal, bool, bool]:
    """Returns `(approved_paused_hours, unapproved_paused_hours, has_invalid_pause, has_unapproved_excl)`."""
    meta = incident.raw_metadata if isinstance(incident.raw_metadata, dict) else {}
    pauses = meta.get("clockPauses", [])
    approved_total = ZERO
    unapproved_total = ZERO
    has_invalid = False
    has_unapproved = False

    if isinstance(pauses, list):
        for p in pauses:
            if not isinstance(p, dict):
                has_invalid = True
                continue
            ps = parse_iso_datetime(p.get("pausedAt"))
            pe = parse_iso_datetime(p.get("resumedAt"))
            if ps is None or pe is None or pe < ps:
                has_invalid = True
                continue
            clamped_s = max(ps, win_start)
            clamped_e = min(pe, win_end)
            if clamped_e <= clamped_s:
                continue
            hrs = compute_elapsed_hours(
                clamped_s,
                clamped_e,
                time_basis=time_basis,
                tz_name=tz_name,
                business_calendar=business_calendar,
            )
            if hrs is None:
                continue
            if p.get("approved") is True:
                approved_total += hrs
            else:
                unapproved_total += hrs
                has_unapproved = True

    # Also evaluate excused_downtime_minutes on the canonical column if no duplicate pause covers it
    if incident.excused_downtime_minutes > ZERO and not pauses:
        exc_hrs = (incident.excused_downtime_minutes / MINUTES_PER_HOUR).quantize(
            LEDGER_QUANT, rounding=ROUNDING_MODE
        )
        if meta.get("excusedDowntimeApproved", True) is True:
            approved_total += exc_hrs
        else:
            unapproved_total += exc_hrs
            has_unapproved = True

    return quantize_ledger(approved_total), quantize_ledger(unapproved_total), has_invalid, has_unapproved


def _detect_overlapping_incidents(incidents: list[ServiceIncident]) -> set[UUID]:
    """Identify incidents on the same asset_tag or work_order_id with intersecting active intervals."""
    overlapping: set[UUID] = set()
    active = [i for i in incidents if i.incident_status != "CANCELLED"]
    for idx in range(len(active)):
        a = active[idx]
        a_end = a.resolved_at or a.closed_at
        for jdx in range(idx + 1, len(active)):
            b = active[jdx]
            same_scope = (
                (a.asset_tag and b.asset_tag and a.asset_tag == b.asset_tag)
                or (a.work_order_id and b.work_order_id and a.work_order_id == b.work_order_id)
            )
            if not same_scope:
                continue
            b_end = b.resolved_at or b.closed_at
            # Intersection check (open-ended if unresolved)
            a_before_b_end = True if b_end is None else a.opened_at < b_end
            b_before_a_end = True if a_end is None else b.opened_at < a_end
            if a_before_b_end and b_before_a_end:
                overlapping.add(a.id)
                overlapping.add(b.id)
    return overlapping


def _compute_sla_credit(
    sla_def: ServiceSlaDefinition,
    *,
    breach_duration: Decimal,
    breach_index: int,
    base_fee: Optional[Decimal],
    governing_currency: str,
) -> tuple[Decimal, bool]:
    """Returns `(credit_amount, is_unresolved)`."""
    if sla_def.penalty_model == "NONE":
        return ZERO, False
    if breach_index <= sla_def.grace_breaches_allowed:
        return ZERO, False
    if sla_def.currency != governing_currency:
        return ZERO, True

    raw_credit: Optional[Decimal] = None
    if sla_def.penalty_model == "FIXED_AMOUNT":
        raw_credit = sla_def.fixed_credit_amount
    elif sla_def.penalty_model in ("PCT_OF_WORK_ORDER", "PCT_OF_PERIOD_FEE"):
        if sla_def.credit_rate_pct is None or base_fee is None or base_fee <= ZERO:
            return ZERO, True
        raw_credit = (base_fee * sla_def.credit_rate_pct) / Decimal("100")
    elif sla_def.penalty_model == "TIERED_SCHEDULE":
        sched = sla_def.tiered_credit_schedule if isinstance(sla_def.tiered_credit_schedule, list) else []
        for tier in sched:
            if not isinstance(tier, dict):
                continue
            min_b = safe_decimal(tier.get("minBreach", 0), ZERO)
            max_b_raw = tier.get("maxBreach")
            max_b = safe_decimal(max_b_raw, None) if max_b_raw is not None else None
            if min_b is not None and breach_duration >= min_b and (max_b is None or breach_duration <= max_b):
                if tier.get("fixedAmount") is not None:
                    raw_credit = safe_decimal(tier.get("fixedAmount"), None)
                elif tier.get("creditPct") is not None and base_fee is not None and base_fee > ZERO:
                    pct = safe_decimal(tier.get("creditPct"), ZERO) or ZERO
                    raw_credit = (base_fee * pct) / Decimal("100")
                break
        if raw_credit is None:
            return ZERO, True

    if raw_credit is None:
        return ZERO, True

    credit = quantize_ledger(raw_credit)
    if sla_def.max_credit_cap_pct is not None and base_fee is not None and base_fee > ZERO:
        cap = quantize_ledger((base_fee * sla_def.max_credit_cap_pct) / Decimal("100"))
        if credit > cap:
            credit = cap
    return credit, False


def evaluate_service_slas(
    evidence: LoadedServiceEvidence,
    *,
    tz_name: str,
    governing_currency: str,
    base_fee_for_credits: Optional[Decimal],
    trace: TraceCollector,
    rule_version: str = SERVICE_RULE_ENGINE_VERSION,
) -> SlaEvaluationOutput:
    out = SlaEvaluationOutput()
    active_defs = [sd for sd in evidence.sla_definitions if sd.activation_state == "VERIFIED_ACTIVE"]
    defs_by_id = {sd.id: sd for sd in active_defs}

    # Index latest source SLA measurements by (incident_id, sla_definition_id)
    latest_meas_by_inc_def: dict[tuple[UUID, UUID], ServiceSlaMeasurement] = {}
    periodic_measurements: list[ServiceSlaMeasurement] = []
    for m in evidence.sla_measurements:
        if not m.is_latest or m.verification_status == "SUPERSEDED":
            continue
        if m.incident_id is not None:
            latest_meas_by_inc_def[(m.incident_id, m.sla_definition_id)] = m
        else:
            periodic_measurements.append(m)

    overlapping_ids = _detect_overlapping_incidents(evidence.incidents)
    out.overlapping_incident_count = len(overlapping_ids)

    breach_count_by_def: dict[UUID, int] = {}
    # Deduplicate SLA credits for overlapping incidents sharing the same SLA definition
    overlap_credit_claimed: set[UUID] = set()

    for inc in evidence.incidents:
        if inc.incident_status == "CANCELLED":
            continue
        inc_ref = EvidenceRef(
            entity_type="SERVICE_INCIDENT",
            entity_id=str(inc.id),
            reference_code=inc.incident_number,
            source_system_id=str(inc.source_system_id),
            external_record_id=inc.external_record_id,
            evidence_state="VERIFIED",
            note=f"{inc.severity} / {inc.fault_attribution} / {inc.incident_status}",
        )
        is_reopened = inc.reopen_count > 0 or inc.incident_status == "REOPENED"
        if is_reopened:
            out.reopened_incident_count += 1
        is_overlap = inc.id in overlapping_ids

        # Find matching active SLA definitions for this incident severity & date
        inc_date = inc.opened_at.date()
        matched_defs = [
            sd for sd in active_defs
            if sd.metric_type in ("RESPONSE_TIME_HOURS", "RESOLUTION_TIME_HOURS")
            and sd.severity_scope in ("ALL", inc.severity)
            and sd.effective_from <= inc_date
            and (sd.effective_to is None or inc_date <= sd.effective_to)
        ]

        if not matched_defs:
            out.missing_sla_definition_count += 1
            out.measurements.append(
                SlaMeasurementResult(
                    incident_ref=inc.incident_number,
                    incident_id=inc.id,
                    sla_definition_ref=None,
                    sla_definition_id=None,
                    measurement_type="RESPONSE_AND_RESOLUTION",
                    time_basis="CALENDAR_HOURS",
                    timezone_used=tz_name,
                    start_timestamp=inc.opened_at,
                    end_timestamp=inc.resolved_at,
                    elapsed_hours=None,
                    paused_hours=ZERO,
                    unapproved_paused_hours=ZERO,
                    net_elapsed_hours=None,
                    measured_value=None,
                    measurement_unit="HOURS",
                    applicable_threshold=None,
                    comparison_operator="LTE",
                    breach_status="UNRESOLVED",
                    breach_duration=ZERO,
                    potential_credit_amount=ZERO,
                    credit_currency=governing_currency,
                    is_reopened=is_reopened,
                    is_overlapping=is_overlap,
                    rule_version=rule_version,
                    explanation=f"No active SLA definition matches incident '{inc.incident_number}' ({inc.severity}); no default SLA assumed.",
                    evidence_refs=[inc_ref],
                )
            )
            out.unresolved_conditions.append(
                UnresolvedCondition(
                    code="COND-SVC-MISSING-SLA-DEF",
                    category="CONTRACT",
                    severity="MEDIUM",
                    classification="INSUFFICIENT_EVIDENCE",
                    message=f"No VERIFIED_ACTIVE SLA definition applies to incident '{inc.incident_number}' ({inc.severity}).",
                    blocks_payable=False,
                    evidence_refs=[inc_ref],
                )
            )
            continue

        # Evaluate response and resolution SLAs independently
        for sd in matched_defs:
            sd_ref = EvidenceRef(
                entity_type="SERVICE_SLA_DEFINITION",
                entity_id=str(sd.id),
                reference_code=sd.sla_code,
                evidence_state="VERIFIED",
            )
            refs = [inc_ref, sd_ref]
            src_meas = latest_meas_by_inc_def.get((inc.id, sd.id))
            if src_meas is not None:
                refs.append(
                    EvidenceRef(
                        entity_type="SERVICE_SLA_MEASUREMENT",
                        entity_id=str(src_meas.id),
                        reference_code=src_meas.measurement_code,
                        source_system_id=str(src_meas.source_system_id),
                        external_record_id=src_meas.external_record_id,
                        evidence_state="VERIFIED" if src_meas.verification_status == "VERIFIED" else "UNVERIFIED",
                    )
                )

            end_ts = inc.responded_at if sd.metric_type == "RESPONSE_TIME_HOURS" else inc.resolved_at
            threshold = (
                sd.response_threshold_hours
                if sd.metric_type == "RESPONSE_TIME_HOURS" and sd.response_threshold_hours is not None
                else (
                    sd.resolution_threshold_hours
                    if sd.metric_type == "RESOLUTION_TIME_HOURS" and sd.resolution_threshold_hours is not None
                    else sd.target_value
                )
            )
            threshold = quantize_ledger(threshold)
            biz_cal = _parse_business_calendar(sd.raw_metadata) if sd.time_basis == "BUSINESS_HOURS" else None

            # Missing timestamp or inverted timestamp or missing business calendar
            if end_ts is None:
                out.missing_timestamp_count += 1
                ts_label = "responded_at" if sd.metric_type == "RESPONSE_TIME_HOURS" else "resolved_at"
                out.measurements.append(
                    SlaMeasurementResult(
                        incident_ref=inc.incident_number,
                        incident_id=inc.id,
                        sla_definition_ref=sd.sla_code,
                        sla_definition_id=sd.id,
                        measurement_type=sd.metric_type,
                        time_basis=sd.time_basis,
                        timezone_used=tz_name,
                        start_timestamp=inc.opened_at,
                        end_timestamp=None,
                        elapsed_hours=None,
                        paused_hours=ZERO,
                        unapproved_paused_hours=ZERO,
                        net_elapsed_hours=None,
                        measured_value=None,
                        measurement_unit=sd.measurement_unit,
                        applicable_threshold=threshold,
                        comparison_operator=sd.comparison_operator,
                        breach_status="UNRESOLVED",
                        breach_duration=ZERO,
                        potential_credit_amount=ZERO,
                        credit_currency=sd.currency,
                        is_reopened=is_reopened,
                        is_overlapping=is_overlap,
                        rule_version=rule_version,
                        explanation=f"Missing required timestamp '{ts_label}' on incident '{inc.incident_number}'.",
                        evidence_refs=refs,
                    )
                )
                continue

            if sd.time_basis == "BUSINESS_HOURS" and biz_cal is None:
                out.measurements.append(
                    SlaMeasurementResult(
                        incident_ref=inc.incident_number,
                        incident_id=inc.id,
                        sla_definition_ref=sd.sla_code,
                        sla_definition_id=sd.id,
                        measurement_type=sd.metric_type,
                        time_basis=sd.time_basis,
                        timezone_used=tz_name,
                        start_timestamp=inc.opened_at,
                        end_timestamp=end_ts,
                        elapsed_hours=None,
                        paused_hours=ZERO,
                        unapproved_paused_hours=ZERO,
                        net_elapsed_hours=None,
                        measured_value=None,
                        measurement_unit=sd.measurement_unit,
                        applicable_threshold=threshold,
                        comparison_operator=sd.comparison_operator,
                        breach_status="UNRESOLVED",
                        breach_duration=ZERO,
                        potential_credit_amount=ZERO,
                        credit_currency=sd.currency,
                        is_reopened=is_reopened,
                        is_overlapping=is_overlap,
                        rule_version=rule_version,
                        explanation=f"SLA '{sd.sla_code}' uses BUSINESS_HOURS but has no configured businessCalendar.",
                        evidence_refs=refs,
                    )
                )
                out.unresolved_conditions.append(
                    UnresolvedCondition(
                        code="COND-SVC-MISSING-BUSINESS-CALENDAR",
                        category="CONTRACT",
                        severity="MEDIUM",
                        classification="INSUFFICIENT_EVIDENCE",
                        message=f"SLA '{sd.sla_code}' requires BUSINESS_HOURS without a configured businessCalendar.",
                        blocks_payable=False,
                        evidence_refs=[sd_ref],
                    )
                )
                continue

            # F3: Explicit contract-driven reopen policy for reopened RESOLUTION_TIME_HOURS SLAs
            reopen_policy_applied: Optional[str] = None
            reopen_intervals_out: list[dict[str, Any]] = []
            if is_reopened and sd.metric_type == "RESOLUTION_TIME_HOURS":
                sd_meta = sd.raw_metadata if isinstance(sd.raw_metadata, dict) else {}
                raw_policy = sd_meta.get("reopenPolicy")
                policy_str = str(raw_policy).strip().upper() if raw_policy is not None else ""
                if policy_str not in VALID_REOPEN_POLICIES:
                    reopen_policy_applied = "MISSING_OR_AMBIGUOUS"
                    out.reopen_policy_missing_count += 1
                    out.credit_unresolved_count += 1
                    out.measurements.append(
                        SlaMeasurementResult(
                            incident_ref=inc.incident_number,
                            incident_id=inc.id,
                            sla_definition_ref=sd.sla_code,
                            sla_definition_id=sd.id,
                            measurement_type=sd.metric_type,
                            time_basis=sd.time_basis,
                            timezone_used=tz_name,
                            start_timestamp=inc.opened_at,
                            end_timestamp=end_ts,
                            elapsed_hours=None,
                            paused_hours=ZERO,
                            unapproved_paused_hours=ZERO,
                            net_elapsed_hours=None,
                            measured_value=None,
                            measurement_unit=sd.measurement_unit,
                            applicable_threshold=threshold,
                            comparison_operator=sd.comparison_operator,
                            breach_status="UNRESOLVED",
                            breach_duration=ZERO,
                            potential_credit_amount=ZERO,
                            credit_currency=sd.currency,
                            credit_unresolved=True,
                            is_reopened=True,
                            is_overlapping=is_overlap,
                            reopen_policy_applied=reopen_policy_applied,
                            rule_version=rule_version,
                            explanation=(
                                f"Incident '{inc.incident_number}' was reopened ({inc.reopen_count}x), "
                                f"but SLA '{sd.sla_code}' has no valid contractual reopenPolicy "
                                "(expected CONTINUOUS or CUMULATIVE_ACTIVE). Credit withheld pending review."
                            ),
                            evidence_refs=refs,
                        )
                    )
                    out.unresolved_conditions.append(
                        UnresolvedCondition(
                            code="COND-SVC-SLA-REOPEN-POLICY-MISSING",
                            category="CONTRACT",
                            severity="HIGH",
                            classification="INSUFFICIENT_EVIDENCE",
                            message=(
                                f"SLA '{sd.sla_code}' does not specify a contractual reopenPolicy for reopened "
                                f"incident '{inc.incident_number}'. No authoritative SLA credit calculated."
                            ),
                            blocks_payable=False,
                            evidence_refs=refs,
                        )
                    )
                    continue

                reopen_policy_applied = policy_str
                if policy_str == "CUMULATIVE_ACTIVE":
                    intervals = _parse_reopen_intervals(inc)
                    if intervals is None:
                        out.missing_timestamp_count += 1
                        out.credit_unresolved_count += 1
                        out.measurements.append(
                            SlaMeasurementResult(
                                incident_ref=inc.incident_number,
                                incident_id=inc.id,
                                sla_definition_ref=sd.sla_code,
                                sla_definition_id=sd.id,
                                measurement_type=sd.metric_type,
                                time_basis=sd.time_basis,
                                timezone_used=tz_name,
                                start_timestamp=inc.opened_at,
                                end_timestamp=end_ts,
                                elapsed_hours=None,
                                paused_hours=ZERO,
                                unapproved_paused_hours=ZERO,
                                net_elapsed_hours=None,
                                measured_value=None,
                                measurement_unit=sd.measurement_unit,
                                applicable_threshold=threshold,
                                comparison_operator=sd.comparison_operator,
                                breach_status="UNRESOLVED",
                                breach_duration=ZERO,
                                potential_credit_amount=ZERO,
                                credit_currency=sd.currency,
                                credit_unresolved=True,
                                is_reopened=True,
                                is_overlapping=is_overlap,
                                reopen_policy_applied=reopen_policy_applied,
                                rule_version=rule_version,
                                explanation=(
                                    f"CUMULATIVE_ACTIVE reopenPolicy requires complete activeIntervals/reopenHistory "
                                    f"timestamps for incident '{inc.incident_number}'."
                                ),
                                evidence_refs=refs,
                            )
                        )
                        out.unresolved_conditions.append(
                            UnresolvedCondition(
                                code="COND-SVC-SLA-REOPEN-INTERVALS-MISSING",
                                category="EVIDENCE",
                                severity="MEDIUM",
                                classification="INSUFFICIENT_EVIDENCE",
                                message=f"Incomplete reopening intervals on incident '{inc.incident_number}' under CUMULATIVE_ACTIVE policy.",
                                blocks_payable=False,
                                evidence_refs=refs,
                            )
                        )
                        continue
                    gross_hrs = ZERO
                    appr_pause = ZERO
                    unappr_pause = ZERO
                    inv_pause = False
                    unappr_excl = False
                    for iv_s, iv_e in intervals:
                        iv_gross = compute_elapsed_hours(
                            iv_s, iv_e, time_basis=sd.time_basis, tz_name=tz_name, business_calendar=biz_cal
                        )
                        assert iv_gross is not None
                        iv_ap, iv_up, iv_inv, iv_un = _evaluate_pauses(
                            inc, win_start=iv_s, win_end=iv_e, time_basis=sd.time_basis, tz_name=tz_name, business_calendar=biz_cal
                        )
                        gross_hrs = quantize_ledger(gross_hrs + iv_gross)
                        appr_pause = quantize_ledger(appr_pause + iv_ap)
                        unappr_pause = quantize_ledger(unappr_pause + iv_up)
                        inv_pause = inv_pause or iv_inv
                        unappr_excl = unappr_excl or iv_un
                        reopen_intervals_out.append({
                            "startAt": iv_s.isoformat(),
                            "endAt": iv_e.isoformat(),
                            "grossHours": str(iv_gross),
                            "approvedPausedHours": str(iv_ap),
                        })
                    if inv_pause:
                        out.invalid_pause_count += 1
                    if unappr_excl:
                        out.unapproved_exclusion_count += 1
                else:
                    # CONTINUOUS: original opened_at to final resolved_at (preserving reopen history)
                    hist_ivs = _parse_reopen_intervals(inc)
                    if hist_ivs:
                        reopen_intervals_out = [{"startAt": s.isoformat(), "endAt": e.isoformat()} for s, e in hist_ivs]
                        end_ts = max(end_ts, max(e for _, e in hist_ivs))
                    gross_hrs = compute_elapsed_hours(
                        inc.opened_at, end_ts, time_basis=sd.time_basis, tz_name=tz_name, business_calendar=biz_cal
                    )
                    assert gross_hrs is not None
                    appr_pause, unappr_pause, inv_pause, unappr_excl = _evaluate_pauses(
                        inc, win_start=inc.opened_at, win_end=end_ts, time_basis=sd.time_basis, tz_name=tz_name, business_calendar=biz_cal
                    )
                    if inv_pause:
                        out.invalid_pause_count += 1
                    if unappr_excl:
                        out.unapproved_exclusion_count += 1
            else:
                gross_hrs = compute_elapsed_hours(
                    inc.opened_at,
                    end_ts,
                    time_basis=sd.time_basis,
                    tz_name=tz_name,
                    business_calendar=biz_cal,
                )
                assert gross_hrs is not None
                appr_pause, unappr_pause, inv_pause, unappr_excl = _evaluate_pauses(
                    inc,
                    win_start=inc.opened_at,
                    win_end=end_ts,
                    time_basis=sd.time_basis,
                    tz_name=tz_name,
                    business_calendar=biz_cal,
                )
                if inv_pause:
                    out.invalid_pause_count += 1
                if unappr_excl:
                    out.unapproved_exclusion_count += 1

            net_hrs = clamp_nonnegative(gross_hrs - appr_pause)
            is_met = _compare_metric(net_hrs, sd.comparison_operator, threshold)
            breach_dur = _breach_delta(net_hrs, sd.comparison_operator, threshold)

            # Check fault attribution & existing source waiver
            is_excused_fault = inc.fault_attribution in ("CUSTOMER_ATTRIBUTABLE", "THIRD_PARTY", "FORCE_MAJEURE")
            is_waived = src_meas is not None and src_meas.verification_status == "WAIVED"

            credit_amt = ZERO
            credit_dedup = False
            credit_unres = False
            if is_met:
                breach_status = "MET"
            elif is_excused_fault:
                breach_status = "EXCUSED"
            elif is_waived:
                breach_status = "WAIVED"
            else:
                breach_status = "BREACHED"
                breach_count_by_def[sd.id] = breach_count_by_def.get(sd.id, 0) + 1
                if is_overlap and sd.id in overlap_credit_claimed:
                    credit_dedup = True
                else:
                    credit_amt, credit_unres = _compute_sla_credit(
                        sd,
                        breach_duration=breach_dur,
                        breach_index=breach_count_by_def[sd.id],
                        base_fee=base_fee_for_credits,
                        governing_currency=governing_currency,
                    )
                    if is_overlap and credit_amt > ZERO:
                        overlap_credit_claimed.add(sd.id)
                    if credit_unres:
                        out.credit_unresolved_count += 1
                    out.total_potential_sla_credit += credit_amt

            # Source measurement conflict detection
            has_conflict = False
            src_val: Optional[Decimal] = None
            if src_meas is not None:
                src_val = quantize_ledger(src_meas.measured_value)
                if abs(src_val - net_hrs) > CONFLICT_TOLERANCE:
                    has_conflict = True
                    out.measurement_conflict_count += 1
                    out.unresolved_conditions.append(
                        UnresolvedCondition(
                            code="COND-SVC-SLA-MEASUREMENT-CONFLICT",
                            category="EVIDENCE",
                            severity="MEDIUM",
                            classification="DATA_QUALITY_ISSUE",
                            message=(
                                f"Source SLA measurement '{src_meas.measurement_code}' reports {src_val}h, "
                                f"conflicting with computed {net_hrs}h for incident '{inc.incident_number}'."
                            ),
                            blocks_payable=False,
                            evidence_refs=refs,
                        )
                    )

            trace.record(
                formula_id=f"SVC_SLA_{sd.metric_type}",
                inputs={
                    "incident": inc.incident_number,
                    "slaCode": sd.sla_code,
                    "timeBasis": sd.time_basis,
                    "timezone": tz_name,
                    "grossHours": gross_hrs,
                    "approvedPausedHours": appr_pause,
                    "unapprovedPausedHours": unappr_pause,
                    "netHours": net_hrs,
                    "threshold": threshold,
                    "breachStatus": breach_status,
                    "breachDuration": breach_dur,
                },
                output_amount=net_hrs,
                source_refs=refs,
                currency=governing_currency,
            )
            step_id = trace.entries[-1].step_id

            out.measurements.append(
                SlaMeasurementResult(
                    incident_ref=inc.incident_number,
                    incident_id=inc.id,
                    sla_definition_ref=sd.sla_code,
                    sla_definition_id=sd.id,
                    measurement_type=sd.metric_type,
                    time_basis=sd.time_basis,
                    timezone_used=tz_name,
                    start_timestamp=inc.opened_at,
                    end_timestamp=end_ts,
                    elapsed_hours=gross_hrs,
                    paused_hours=appr_pause,
                    unapproved_paused_hours=unappr_pause,
                    net_elapsed_hours=net_hrs,
                    measured_value=net_hrs,
                    measurement_unit=sd.measurement_unit,
                    applicable_threshold=threshold,
                    comparison_operator=sd.comparison_operator,
                    breach_status=breach_status,
                    breach_duration=breach_dur,
                    potential_credit_amount=credit_amt,
                    credit_currency=sd.currency,
                    credit_deduplicated=credit_dedup,
                    credit_unresolved=credit_unres,
                    is_reopened=is_reopened,
                    is_overlapping=is_overlap,
                    has_invalid_pause=inv_pause,
                    has_unapproved_exclusion=unappr_excl,
                    has_measurement_conflict=has_conflict,
                    source_measurement_value=src_val,
                    reopen_policy_applied=reopen_policy_applied,
                    reopen_intervals=reopen_intervals_out,
                    rule_version=rule_version,
                    explanation=(
                        f"{sd.metric_type} for {inc.incident_number}: net={net_hrs}h "
                        f"(gross={gross_hrs}h, paused={appr_pause}h) vs {sd.comparison_operator} {threshold}h -> {breach_status}."
                    ),
                    evidence_refs=refs,
                    trace_step_ids=[step_id],
                )
            )

    # Periodic (non-incident) SLA measurements
    for pm in periodic_measurements:
        sd = defs_by_id.get(pm.sla_definition_id)
        if sd is None:
            continue
        pm_val = quantize_ledger(pm.measured_value)
        threshold = quantize_ledger(sd.target_value)
        is_met = _compare_metric(pm_val, sd.comparison_operator, threshold)
        b_dur = _breach_delta(pm_val, sd.comparison_operator, threshold)
        if is_met:
            status = "MET"
            credit_amt, credit_unres = ZERO, False
        elif pm.verification_status == "WAIVED":
            status = "WAIVED"
            credit_amt, credit_unres = ZERO, False
        elif pm.verification_status == "EXCUSED":
            status = "EXCUSED"
            credit_amt, credit_unres = ZERO, False
        else:
            status = "BREACHED"
            breach_count_by_def[sd.id] = breach_count_by_def.get(sd.id, 0) + 1
            credit_amt, credit_unres = _compute_sla_credit(
                sd,
                breach_duration=b_dur,
                breach_index=breach_count_by_def[sd.id],
                base_fee=base_fee_for_credits,
                governing_currency=governing_currency,
            )
            if credit_unres:
                out.credit_unresolved_count += 1
            out.total_potential_sla_credit += credit_amt

        out.measurements.append(
            SlaMeasurementResult(
                incident_ref=None,
                incident_id=None,
                sla_definition_ref=sd.sla_code,
                sla_definition_id=sd.id,
                measurement_type=sd.metric_type,
                time_basis=pm.measurement_basis,
                timezone_used=tz_name,
                start_timestamp=None,
                end_timestamp=None,
                elapsed_hours=None,
                paused_hours=ZERO,
                unapproved_paused_hours=ZERO,
                net_elapsed_hours=None,
                measured_value=pm_val,
                measurement_unit=pm.measurement_unit,
                applicable_threshold=threshold,
                comparison_operator=sd.comparison_operator,
                breach_status=status,
                breach_duration=b_dur,
                potential_credit_amount=credit_amt,
                credit_currency=sd.currency,
                credit_unresolved=credit_unres,
                rule_version=rule_version,
                explanation=f"Periodic SLA '{sd.sla_code}': measured={pm_val} vs {sd.comparison_operator} {threshold} -> {status}.",
                evidence_refs=[
                    EvidenceRef(
                        entity_type="SERVICE_SLA_MEASUREMENT",
                        entity_id=str(pm.id),
                        reference_code=pm.measurement_code,
                        evidence_state="VERIFIED" if pm.verification_status == "VERIFIED" else "UNVERIFIED",
                    )
                ],
            )
        )

    out.total_potential_sla_credit = sum_decimals((out.total_potential_sla_credit,))
    return out
