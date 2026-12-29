"""Contract Price Schedule vs Purchase Order Price Reconciliation (Task 2C.3).

Rules:
- Uses authoritative contract price schedule (`Contract.price_schedule`) where resolved uniquely.
- NEVER invents or guesses a contract price when missing; explicitly uses `PO_PRICE_FALLBACK`
  policy and marks `contract_price_status = 'UNRESOLVED_FALLBACK_TO_PO'` with an unresolved condition.
- Detects conflicting contract price schedule entries for the same SKU and flags `CONFLICTING`.
- Does not automatically declare a PO vs contract variance as supplier wrongdoing (may be an
  approved amendment or variation); classifies as `REVIEW_REQUIRED` / `WARNING`.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID

from app.core.money import quantize_ledger, quantize_pct, to_decimal
from app.modules.assurance.evidence_loader import LoadedAssuranceEvidence
from app.modules.assurance.financial_calculator import (
    TraceCollector,
    compute_percentage_variance,
    compute_variance_amount,
)
from app.modules.assurance.models import (
    EvidenceRef,
    LinePriceReconciliation,
    UnresolvedCondition,
)


@dataclass
class PriceReconciliationOutput:
    lines: list[LinePriceReconciliation] = field(default_factory=list)
    by_po_line_id: dict[UUID, LinePriceReconciliation] = field(default_factory=dict)
    unresolved_conditions: list[UnresolvedCondition] = field(default_factory=list)
    has_conflicting_contract_price: bool = False


def _extract_schedule_unit_price(entry: dict[str, Any]) -> Optional[Decimal]:
    for key in ("contractedUnitPriceUsd", "contractedUnitPrice", "unitPrice", "unit_price"):
        val = entry.get(key)
        if val is not None:
            return quantize_ledger(to_decimal(val, field_name=key))
    return None


def reconcile_prices(
    evidence: LoadedAssuranceEvidence,
    *,
    trace: TraceCollector,
) -> PriceReconciliationOutput:
    output = PriceReconciliationOutput()
    if evidence.purchase_order is None:
        return output

    default_tol_pct = quantize_pct(evidence.org_settings.price_variance_tolerance_pct)
    ta = evidence.temporal_authority

    # Index fallback static contract price schedule entries by normalized SKU code
    schedule_by_sku: dict[str, list[dict[str, Any]]] = {}
    if evidence.contract is not None and isinstance(evidence.contract.price_schedule, list):
        for entry in evidence.contract.price_schedule:
            if not isinstance(entry, dict):
                continue
            sku_raw = entry.get("skuCode") or entry.get("materialSku") or entry.get("sku")
            if sku_raw:
                schedule_by_sku.setdefault(str(sku_raw).strip().upper(), []).append(entry)

    is_authority_conflicted = (
        ta is not None and ta.overall_authority_status == "CONFLICTED"
    )
    non_binding_refs = list(ta.non_binding_amendment_refs) if ta is not None else []

    for po_line in evidence.po_lines:
        sku = po_line.material_sku.strip().upper()
        po_unit_price = quantize_ledger(po_line.po_unit_price)
        po_line_ref = EvidenceRef(
            entity_type="PO_LINE",
            entity_id=str(po_line.id),
            reference_code=f"{evidence.purchase_order.po_number}#L{po_line.line_number}",
            evidence_state="VERIFIED",
            note=f"sku={sku}, poUnitPrice={po_unit_price} {po_line.currency}",
        )
        refs: list[EvidenceRef] = [po_line_ref]

        # Build distinct price candidates from temporal authority (preferred) or legacy static schedule
        distinct_prices: list[tuple[Decimal, dict[str, Any], Optional[Any]]] = []
        seen_price_vals: set[Decimal] = set()
        if ta is not None and not is_authority_conflicted:
            for term in ta.sku_prices.get(sku, []):
                if term.unit_price not in seen_price_vals:
                    seen_price_vals.add(term.unit_price)
                    distinct_prices.append(
                        (
                            term.unit_price,
                            {"maxAllowedVariancePct": term.max_allowed_variance_pct},
                            term,
                        )
                    )
        elif not is_authority_conflicted:
            for entry in schedule_by_sku.get(sku, []):
                p = _extract_schedule_unit_price(entry)
                if p is not None and p not in seen_price_vals:
                    seen_price_vals.add(p)
                    distinct_prices.append((p, entry, None))

        contract_unit_price: Optional[Decimal] = None
        po_vs_contract_delta: Optional[Decimal] = None
        po_vs_contract_pct: Optional[Decimal] = None
        allowed_var_pct = default_tol_pct
        po_exceeds_tol = False

        if is_authority_conflicted:
            # Conflicting / ambiguous executed amendments -> NEVER guess a binding price!
            output.has_conflicting_contract_price = True
            price_basis = "CONFLICTING_CONTRACT_PRICE"
            contract_price_status = "CONFLICTING"
            authoritative_unit_price = po_unit_price
            assert ta is not None
            refs.extend(ta.conflicting_amendment_refs)
            refs.extend(non_binding_refs)
            conflict_detail = "; ".join(ta.conflict_descriptions) or (
                f"Overlapping executed amendments on contract '{ta.contract_number}' as of {ta.transaction_date.isoformat()}."
            )
            output.unresolved_conditions.append(
                UnresolvedCondition(
                    code="COND-CONFLICTING-CONTRACT-AMENDMENT",
                    category="CONTRACT",
                    severity="HIGH",
                    classification="DATA_QUALITY_ISSUE",
                    message=(
                        f"Contract '{ta.contract_number}' has unresolved conflicting executed amendments "
                        f"as of {ta.transaction_date.isoformat()} ({ta.transaction_date_source}): {conflict_detail}"
                    ),
                    blocks_payable=True,
                    evidence_refs=refs,
                )
            )
        elif len(distinct_prices) > 1:
            # Conflicting price sources in contract schedule -> NEVER guess!
            output.has_conflicting_contract_price = True
            price_basis = "CONFLICTING_CONTRACT_PRICE"
            contract_price_status = "CONFLICTING"
            authoritative_unit_price = po_unit_price
            ctr_ref = EvidenceRef(
                entity_type="CONTRACT",
                entity_id=str(evidence.contract.id) if evidence.contract else None,
                reference_code=evidence.contract.contract_number if evidence.contract else "CONTRACT",
                evidence_state="CONTRADICTORY",
                note=f"Multiple conflicting contract prices for SKU {sku}: {[str(p) for p, _, _ in distinct_prices]}",
            )
            refs.append(ctr_ref)
            refs.extend(non_binding_refs)
            output.unresolved_conditions.append(
                UnresolvedCondition(
                    code="COND-CONFLICTING-CONTRACT-PRICE",
                    category="CONTRACT",
                    severity="HIGH",
                    classification="DATA_QUALITY_ISSUE",
                    message=(
                        f"Contract '{evidence.contract.contract_number if evidence.contract else 'N/A'}' "
                        f"contains multiple conflicting unit prices for SKU '{sku}' "
                        f"({', '.join(str(p) for p, _, _ in distinct_prices)})."
                    ),
                    blocks_payable=True,
                    evidence_refs=refs,
                )
            )
        elif len(distinct_prices) == 1:
            contract_unit_price, matched_entry, resolved_term = distinct_prices[0]
            if matched_entry.get("maxAllowedVariancePct") is not None:
                allowed_var_pct = quantize_pct(
                    to_decimal(matched_entry["maxAllowedVariancePct"], field_name="maxAllowedVariancePct")
                )
            if resolved_term is not None and resolved_term.source_kind in ("CONTRACT_AMENDMENT", "CONTRACT_VERSION"):
                price_basis = resolved_term.source_kind
            else:
                price_basis = "CONTRACT_SCHEDULE"
            contract_price_status = "RESOLVED"
            authoritative_unit_price = contract_unit_price
            po_vs_contract_delta = compute_variance_amount(po_unit_price, contract_unit_price)
            po_vs_contract_pct = compute_percentage_variance(po_unit_price, contract_unit_price)
            po_exceeds_tol = abs(po_vs_contract_pct) > allowed_var_pct

            if resolved_term is not None and ta is not None and ta.authority_source == "CONTRACT_KNOWLEDGE_TEMPORAL":
                ctr_ref = EvidenceRef(
                    entity_type=resolved_term.source_entity_type,
                    entity_id=resolved_term.source_entity_id,
                    reference_code=resolved_term.source_reference,
                    evidence_state="VERIFIED",
                    note=(
                        f"Temporally resolved {resolved_term.source_kind} price for {sku}={contract_unit_price} "
                        f"(as_of={ta.transaction_date.isoformat()} via {ta.transaction_date_source}, "
                        f"effective={resolved_term.effective_date.isoformat() if resolved_term.effective_date else 'N/A'}, "
                        f"doc={resolved_term.document_ref or 'N/A'}, tol={allowed_var_pct}%)"
                    ),
                )
                refs.append(ctr_ref)
                # Preserve non-binding drafts / future amendments as visible evidence without altering binding price
                refs.extend(non_binding_refs)
            else:
                ctr_ref = EvidenceRef(
                    entity_type="CONTRACT",
                    entity_id=str(evidence.contract.id) if evidence.contract else None,
                    reference_code=evidence.contract.contract_number if evidence.contract else "CONTRACT",
                    evidence_state="VERIFIED",
                    note=f"Contract schedule price for {sku}={contract_unit_price} (tol={allowed_var_pct}%)",
                )
                refs.append(ctr_ref)

            trace_inputs: dict[str, Any] = {
                "sku": sku,
                "contractUnitPrice": contract_unit_price,
                "poUnitPrice": po_unit_price,
                "allowedVariancePct": allowed_var_pct,
                "variancePct": po_vs_contract_pct,
                "priceBasis": price_basis,
            }
            if ta is not None:
                trace_inputs["transactionDate"] = ta.transaction_date.isoformat()
                trace_inputs["transactionDateSource"] = ta.transaction_date_source
                trace_inputs["contractVersionId"] = (
                    str(ta.authoritative_version_id) if ta.authoritative_version_id else None
                )
                trace_inputs["appliedAmendmentRefs"] = ta.applied_amendment_refs
            trace.record(
                formula_id="PRICE_PO_VS_CONTRACT_V1",
                inputs=trace_inputs,
                output_amount=po_vs_contract_delta,
                source_refs=refs,
                currency=po_line.currency,
            )
        else:
            # No contract price schedule entry for this SKU -> explicit PO_PRICE_FALLBACK policy
            price_basis = "PO_PRICE_FALLBACK"
            contract_price_status = "UNRESOLVED_FALLBACK_TO_PO"
            authoritative_unit_price = po_unit_price
            missing_ref = EvidenceRef(
                entity_type="CONTRACT",
                entity_id=str(evidence.contract.id) if evidence.contract else None,
                reference_code=(
                    f"{evidence.contract.contract_number}:{sku}"
                    if evidence.contract
                    else f"MISSING_CONTRACT:{sku}"
                ),
                evidence_state="MISSING",
                note=f"No contract price schedule entry found for SKU '{sku}'; using PO unit price under PO_PRICE_FALLBACK policy.",
            )
            refs.append(missing_ref)
            refs.extend(non_binding_refs)
            if evidence.contract is not None:
                output.unresolved_conditions.append(
                    UnresolvedCondition(
                        code="COND-MISSING-CONTRACT-PRICE",
                        category="CONTRACT",
                        severity="MEDIUM",
                        classification="INSUFFICIENT_EVIDENCE",
                        message=(
                            f"Contract '{evidence.contract.contract_number}' has no price schedule entry "
                            f"for SKU '{sku}'. Evaluating invoice against PO unit price ({po_unit_price}) "
                            "under explicit PO_PRICE_FALLBACK policy; contract comparison remains unresolved."
                        ),
                        blocks_payable=False,
                        evidence_refs=refs,
                    )
                )

        rec = LinePriceReconciliation(
            po_line_id=po_line.id,
            line_number=po_line.line_number,
            material_sku=sku,
            currency=po_line.currency,
            contract_unit_price=contract_unit_price,
            po_unit_price=po_unit_price,
            authoritative_unit_price=authoritative_unit_price,
            price_basis=price_basis,
            contract_price_status=contract_price_status,
            po_vs_contract_delta=po_vs_contract_delta,
            po_vs_contract_variance_pct=po_vs_contract_pct,
            allowed_variance_pct=allowed_var_pct,
            po_exceeds_contract_tolerance=po_exceeds_tol,
            evidence_refs=refs,
        )
        output.lines.append(rec)
        output.by_po_line_id[po_line.id] = rec

    return output
