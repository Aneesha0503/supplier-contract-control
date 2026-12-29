"""Task 16B — Temporal Contract Authority Bridge for Deterministic Financial Assurance.

Connects the Goods Financial Assurance Engine (Capability 3) to the persisted
Contract Knowledge Model (Capability 4) using the existing PostgreSQL schema at
migration `0011` — zero database migrations required.

Key guarantees:
- Reuses `PostgresContractKnowledgeRepository` + `AuthorityResolutionEngine` directly.
- Deterministically determines the authoritative transaction date (`PO.order_date`
  -> `Invoice.invoice_date` -> fallback `date.today()`) and records its source.
- Resolves the enforceable executed `contract_version` and effective executed
  `contract_amendments` as of `transaction_date`.
- Preserves unsigned drafts, pending-execution, future (`PENDING_EFFECTIVE_DATE`),
  rejected, and superseded amendments as visible non-binding evidence references
  without ever letting them alter the binding contractual price.
- Flags overlapping/conflicting executed amendments as explicit `CONFLICTED`
  unresolved conditions instead of guessing a price.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.database import set_rls_org_context
from app.core.money import quantize_ledger, quantize_pct, to_decimal
from app.models.canonical import PurchaseOrder, SupplierInvoice
from app.models.entities import Contract
from app.modules.assurance.models import EvidenceRef
from app.modules.contracts.knowledge.authority_engine import ContractAuthorityEngine
from app.modules.contracts.knowledge.postgres_repository import PostgresContractKnowledgeRepository
from app.modules.contracts.knowledge.schemas import (
    AuthorityResolutionResult,
    AuthorityStatus,
    ContractAmendmentRecord,
    ContractVersionRecord,
    ExecutionStatus,
)


@dataclass(frozen=True)
class ResolvedSkuPriceTerm:
    sku: str
    unit_price: Decimal
    currency: Optional[str]
    max_allowed_variance_pct: Optional[Decimal]
    source_kind: str  # CONTRACT_AMENDMENT | CONTRACT_VERSION | STATIC_CONTRACT_SCHEDULE
    source_entity_type: str  # CONTRACT_AMENDMENT | CONTRACT_VERSION | CONTRACT
    source_entity_id: Optional[str]
    source_reference: str
    effective_date: Optional[date] = None
    document_ref: Optional[str] = None
    document_sha256: Optional[str] = None


@dataclass
class TemporalContractAuthorityContext:
    """Resolved temporal authority snapshot attached to `LoadedAssuranceEvidence`."""

    contract_id: UUID
    contract_number: str
    transaction_date: date
    transaction_date_source: str
    overall_authority_status: str  # AUTHORITATIVE | CONFLICTED | PENDING_EFFECTIVE_DATE | EXPIRED | STATIC_FALLBACK | ...
    authoritative_version_id: Optional[UUID]
    authoritative_version_number: Optional[str]
    authority_source: str  # CONTRACT_KNOWLEDGE_TEMPORAL | STATIC_CONTRACT_SCHEDULE_FALLBACK
    applied_amendment_ids: list[str] = field(default_factory=list)
    applied_amendment_refs: list[str] = field(default_factory=list)
    non_binding_amendment_refs: list[EvidenceRef] = field(default_factory=list)
    conflicting_amendment_refs: list[EvidenceRef] = field(default_factory=list)
    conflict_descriptions: list[str] = field(default_factory=list)
    sku_prices: dict[str, list[ResolvedSkuPriceTerm]] = field(default_factory=dict)
    evidence_refs: list[EvidenceRef] = field(default_factory=list)
    reasoning: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "contractId": str(self.contract_id),
            "contractNumber": self.contract_number,
            "transactionDate": self.transaction_date.isoformat(),
            "transactionDateSource": self.transaction_date_source,
            "overallAuthorityStatus": self.overall_authority_status,
            "authoritativeVersionId": str(self.authoritative_version_id) if self.authoritative_version_id else None,
            "authoritativeVersionNumber": self.authoritative_version_number,
            "authoritySource": self.authority_source,
            "appliedAmendmentIds": list(self.applied_amendment_ids),
            "appliedAmendmentRefs": list(self.applied_amendment_refs),
            "nonBindingAmendments": [r.to_dict() for r in self.non_binding_amendment_refs],
            "conflictingAmendments": [r.to_dict() for r in self.conflicting_amendment_refs],
            "conflictDescriptions": list(self.conflict_descriptions),
            "reasoning": list(self.reasoning),
        }


def determine_transaction_date(
    *,
    purchase_order: Optional[PurchaseOrder],
    target_invoice: Optional[SupplierInvoice],
    invoices: list[SupplierInvoice],
) -> tuple[date, str]:
    """Deterministically select the authoritative transaction date and document its source.

    Precedence:
    1. `PurchaseOrder.order_date` — governs contractual pricing when a PO is present.
    2. `target_invoice.invoice_date` — governs invoice-only evaluations.
    3. Earliest active `SupplierInvoice.invoice_date` — fallback when PO is absent.
    4. `date.today()` — explicit fallback when no transaction date exists.
    """
    if purchase_order is not None and purchase_order.order_date is not None:
        return purchase_order.order_date, "PURCHASE_ORDER.order_date"
    if target_invoice is not None and target_invoice.invoice_date is not None:
        return target_invoice.invoice_date, "SUPPLIER_INVOICE.invoice_date"
    active_dates = sorted(
        inv.invoice_date
        for inv in invoices
        if inv.document_type == "INVOICE"
        and inv.source_invoice_status not in ("VOIDED", "CANCELLED")
        and inv.invoice_date is not None
    )
    if active_dates:
        return active_dates[0], "SUPPLIER_INVOICE.invoice_date"
    return date.today(), "EVALUATION_DATE_FALLBACK"


def _extract_unit_price(entry: dict[str, Any]) -> Optional[Decimal]:
    for key in ("contractedUnitPriceUsd", "contractedUnitPrice", "unitPrice", "unit_price"):
        val = entry.get(key)
        if val is not None:
            return quantize_ledger(to_decimal(val, field_name=key))
    return None


def _extract_tol_pct(entry: dict[str, Any]) -> Optional[Decimal]:
    for key in ("maxAllowedVariancePct", "max_allowed_variance_pct", "tolerancePct", "tolerance_pct"):
        val = entry.get(key)
        if val is not None:
            return quantize_pct(to_decimal(val, field_name=key))
    return None


def _parse_terms_dict_to_sku_prices(
    terms: dict[str, Any],
    *,
    source_kind: str,
    source_entity_type: str,
    source_entity_id: Optional[str],
    source_reference: str,
    effective_date: Optional[date] = None,
    document_ref: Optional[str] = None,
    document_sha256: Optional[str] = None,
) -> dict[str, list[ResolvedSkuPriceTerm]]:
    """Extract SKU -> ResolvedSkuPriceTerm entries from a terms snapshot or amendment revised_terms dict."""
    extracted: dict[str, list[ResolvedSkuPriceTerm]] = {}
    if not isinstance(terms, dict):
        return extracted

    # 1. List form: price_schedule / priceSchedule
    sched = terms.get("price_schedule") or terms.get("priceSchedule")
    if isinstance(sched, list):
        for entry in sched:
            if not isinstance(entry, dict):
                continue
            sku_raw = entry.get("skuCode") or entry.get("materialSku") or entry.get("sku") or entry.get("sku_code")
            price = _extract_unit_price(entry)
            if sku_raw and price is not None:
                sku = str(sku_raw).strip().upper()
                extracted.setdefault(sku, []).append(
                    ResolvedSkuPriceTerm(
                        sku=sku,
                        unit_price=price,
                        currency=entry.get("currency"),
                        max_allowed_variance_pct=_extract_tol_pct(entry),
                        source_kind=source_kind,
                        source_entity_type=source_entity_type,
                        source_entity_id=source_entity_id,
                        source_reference=source_reference,
                        effective_date=effective_date,
                        document_ref=document_ref,
                        document_sha256=document_sha256,
                    )
                )

    # 2. Dict form: unit_prices / sku_prices -> {"SKU-100": "425.00" | {"unit_price": "425.00", ...}}
    price_map = terms.get("unit_prices") or terms.get("sku_prices") or terms.get("unitPrices")
    if isinstance(price_map, dict):
        for sku_raw, raw_val in price_map.items():
            sku = str(sku_raw).strip().upper()
            if isinstance(raw_val, dict):
                price = _extract_unit_price(raw_val)
                ccy = raw_val.get("currency")
                tol = _extract_tol_pct(raw_val)
            else:
                price = quantize_ledger(to_decimal(raw_val, field_name=f"unit_prices[{sku}]"))
                ccy = terms.get("currency") or terms.get("governing_currency")
                tol = _extract_tol_pct(terms)
            if price is not None:
                extracted.setdefault(sku, []).append(
                    ResolvedSkuPriceTerm(
                        sku=sku,
                        unit_price=price,
                        currency=ccy,
                        max_allowed_variance_pct=tol,
                        source_kind=source_kind,
                        source_entity_type=source_entity_type,
                        source_entity_id=source_entity_id,
                        source_reference=source_reference,
                        effective_date=effective_date,
                        document_ref=document_ref,
                        document_sha256=document_sha256,
                    )
                )

    # 3. Single-SKU flat form: {"sku": "SKU-100", "unit_price": "425.00"}
    flat_sku = terms.get("sku") or terms.get("skuCode") or terms.get("materialSku") or terms.get("sku_code")
    flat_price = _extract_unit_price(terms)
    if flat_sku and flat_price is not None:
        sku = str(flat_sku).strip().upper()
        extracted.setdefault(sku, []).append(
            ResolvedSkuPriceTerm(
                sku=sku,
                unit_price=flat_price,
                currency=terms.get("currency") or terms.get("governing_currency"),
                max_allowed_variance_pct=_extract_tol_pct(terms),
                source_kind=source_kind,
                source_entity_type=source_entity_type,
                source_entity_id=source_entity_id,
                source_reference=source_reference,
                effective_date=effective_date,
                document_ref=document_ref,
                document_sha256=document_sha256,
            )
        )

    return extracted


def resolve_temporal_contract_authority(
    db: Session,
    *,
    organization_id: UUID,
    contract: Contract,
    transaction_date: date,
    transaction_date_source: str,
) -> TemporalContractAuthorityContext:
    """Resolve enforceable contract version & executed amendments via PostgresContractKnowledgeRepository."""
    set_rls_org_context(db, organization_id)
    tenant_id = str(organization_id)
    contract_id_str = str(contract.id)

    repo = PostgresContractKnowledgeRepository(db)
    ck_contract = repo.get_contract(tenant_id=tenant_id, contract_id=contract_id_str)
    versions: list[ContractVersionRecord] = repo.list_versions(tenant_id=tenant_id, contract_id=contract_id_str)
    amendments: list[ContractAmendmentRecord] = repo.list_amendments(tenant_id=tenant_id, contract_id=contract_id_str)

    # Legacy fallback: contract has neither versions nor amendments in DB (preserves all Task 2C.3 fixtures)
    if ck_contract is None or (not versions and not amendments):
        static_prices = _parse_terms_dict_to_sku_prices(
            {"price_schedule": contract.price_schedule or []},
            source_kind="STATIC_CONTRACT_SCHEDULE",
            source_entity_type="CONTRACT",
            source_entity_id=contract_id_str,
            source_reference=contract.contract_number,
            effective_date=contract.effective_date,
        )
        return TemporalContractAuthorityContext(
            contract_id=contract.id,
            contract_number=contract.contract_number,
            transaction_date=transaction_date,
            transaction_date_source=transaction_date_source,
            overall_authority_status="STATIC_FALLBACK",
            authoritative_version_id=None,
            authoritative_version_number=None,
            authority_source="STATIC_CONTRACT_SCHEDULE_FALLBACK",
            sku_prices=static_prices,
            reasoning=["No contract_versions or contract_amendments rows present; using static Contract.price_schedule."],
        )

    obligations = repo.list_obligations(tenant_id=tenant_id, contract_id=contract_id_str)
    clauses = repo.list_clauses(tenant_id=tenant_id, contract_id=contract_id_str)
    existing_conflicts = repo.list_conflicts(tenant_id=tenant_id, contract_id=contract_id_str)

    engine = ContractAuthorityEngine()
    res: AuthorityResolutionResult = engine.resolve(
        contract=ck_contract,
        versions=versions,
        amendments=amendments,
        obligations=obligations,
        clauses=clauses,
        existing_conflicts=existing_conflicts,
        as_of_date=transaction_date,
    )

    version_by_id = {v.version_id: v for v in versions}
    amd_by_id = {a.amendment_id: a for a in amendments}
    auth_ver_rec = version_by_id.get(res.authoritative_version_id) if res.authoritative_version_id else None
    auth_ver_uuid = UUID(res.authoritative_version_id) if res.authoritative_version_id else None
    effective_overall_status = res.overall_authority_status.value

    # Historical reproducibility: if the latest version is PENDING_EFFECTIVE_DATE on
    # `transaction_date`, a prior executed version that was later superseded may have been
    # the enforceable version on `transaction_date`. Select it deterministically when its
    # effective window covers `transaction_date` and its superseding version starts later.
    if auth_ver_rec is None and versions:
        historical_candidates = [
            v
            for v in sorted(versions, key=lambda x: (x.effective_date, x.sequence_number))
            if v.execution_status in (ExecutionStatus.EXECUTED, ExecutionStatus.SUPERSEDED)
            and v.effective_date <= transaction_date
            and (v.expiry_date is None or transaction_date <= v.expiry_date)
        ]
        valid_historical: list[ContractVersionRecord] = []
        for cand in historical_candidates:
            sup_by = version_by_id.get(cand.superseded_by_version_id) if cand.superseded_by_version_id else None
            if sup_by is None or sup_by.effective_date > transaction_date:
                valid_historical.append(cand)
        if valid_historical:
            auth_ver_rec = valid_historical[-1]
            auth_ver_uuid = UUID(auth_ver_rec.version_id)
            if effective_overall_status in ("PENDING_EFFECTIVE_DATE", "SUPERSEDED", "PENDING_REVIEW"):
                effective_overall_status = "AUTHORITATIVE"
            res.reasoning.append(
                f"Historical executed version selected: {auth_ver_rec.version_number} "
                f"(seq={auth_ver_rec.sequence_number}, effective={auth_ver_rec.effective_date.isoformat()}) "
                f"was enforceable on {transaction_date.isoformat()} prior to subsequent supersession."
            )

    evidence_refs: list[EvidenceRef] = []
    if auth_ver_rec is not None:
        doc_note = (
            f"doc={auth_ver_rec.source_document_ref}"
            if auth_ver_rec.source_document_ref
            else "executed_version"
        )
        evidence_refs.append(
            EvidenceRef(
                entity_type="CONTRACT_VERSION",
                entity_id=auth_ver_rec.version_id,
                reference_code=f"{contract.contract_number}:{auth_ver_rec.version_number}",
                evidence_state="VERIFIED",
                note=(
                    f"Authoritative executed version effective {auth_ver_rec.effective_date.isoformat()} "
                    f"(as_of={transaction_date.isoformat()}, {doc_note})"
                ),
            )
        )

    # Layer 1: Base prices from authoritative version terms_snapshot (falling back to Contract.price_schedule if empty)
    layered_prices: dict[str, list[ResolvedSkuPriceTerm]] = {}
    if auth_ver_rec is not None:
        base_ver_prices = _parse_terms_dict_to_sku_prices(
            auth_ver_rec.terms_snapshot,
            source_kind="CONTRACT_VERSION",
            source_entity_type="CONTRACT_VERSION",
            source_entity_id=auth_ver_rec.version_id,
            source_reference=f"{contract.contract_number}:{auth_ver_rec.version_number}",
            effective_date=auth_ver_rec.effective_date,
            document_ref=auth_ver_rec.source_document_ref,
            document_sha256=auth_ver_rec.document_sha256,
        )
        layered_prices.update(base_ver_prices)

    if not layered_prices and contract.price_schedule:
        static_base = _parse_terms_dict_to_sku_prices(
            {"price_schedule": contract.price_schedule},
            source_kind="CONTRACT_VERSION" if auth_ver_rec else "STATIC_CONTRACT_SCHEDULE",
            source_entity_type="CONTRACT_VERSION" if auth_ver_rec else "CONTRACT",
            source_entity_id=auth_ver_rec.version_id if auth_ver_rec else contract_id_str,
            source_reference=(
                f"{contract.contract_number}:{auth_ver_rec.version_number}"
                if auth_ver_rec
                else contract.contract_number
            ),
            effective_date=auth_ver_rec.effective_date if auth_ver_rec else contract.effective_date,
        )
        layered_prices.update(static_base)

    # Layer 2: Apply executed effective amendments in deterministic (effective_date, amendment_number) order
    applied_refs: list[str] = []
    applied_id_set = set(res.applied_amendment_ids)
    for amd_id in res.applied_amendment_ids:
        amd = amd_by_id.get(amd_id)
        if amd is None:
            continue
        applied_refs.append(amd.amendment_reference)
        amd_prices = _parse_terms_dict_to_sku_prices(
            amd.proposed_revised_terms,
            source_kind="CONTRACT_AMENDMENT",
            source_entity_type="CONTRACT_AMENDMENT",
            source_entity_id=amd.amendment_id,
            source_reference=amd.amendment_reference,
            effective_date=amd.effective_date,
            document_ref=amd.executed_document_ref,
            document_sha256=amd.executed_document_sha256,
        )
        # Executed effective amendment overrides matching SKU prices cleanly
        for sku, terms_list in amd_prices.items():
            layered_prices[sku] = terms_list
        evidence_refs.append(
            EvidenceRef(
                entity_type="CONTRACT_AMENDMENT",
                entity_id=amd.amendment_id,
                reference_code=amd.amendment_reference,
                evidence_state="VERIFIED",
                note=(
                    f"Applied executed amendment effective {amd.effective_date.isoformat()} "
                    f"(doc={amd.executed_document_ref or 'N/A'}, sha256={(amd.executed_document_sha256 or '')[:12]})"
                ),
            )
        )

    # Preserve non-binding (unsigned draft / future / rejected / superseded) & conflicting amendments as visible evidence
    non_binding_refs: list[EvidenceRef] = []
    conflicting_refs: list[EvidenceRef] = []
    conflict_descriptions = [c.description for c in res.conflicts]
    conflicted_ids = {eid for c in res.conflicts for eid in c.conflicting_entity_ids}

    for assessment in res.assessments:
        if assessment.entity_type not in ("AMENDMENT", "SUPPLIER_CLAIM"):
            continue
        if assessment.entity_id in applied_id_set:
            continue
        if assessment.entity_id in conflicted_ids or assessment.authority_status == AuthorityStatus.CONFLICTED:
            ref = EvidenceRef(
                entity_type="CONTRACT_AMENDMENT",
                entity_id=assessment.entity_id,
                reference_code=assessment.reference,
                evidence_state="CONTRADICTORY",
                note=f"CONFLICTED ({assessment.authority_status.value}): {assessment.reason}",
            )
            conflicting_refs.append(ref)
            evidence_refs.append(ref)
        else:
            ref = EvidenceRef(
                entity_type="CONTRACT_AMENDMENT",
                entity_id=assessment.entity_id,
                reference_code=assessment.reference,
                evidence_state="UNVERIFIED",
                note=(
                    f"Non-binding ({assessment.authority_status.value}, "
                    f"effective={assessment.effective_date.isoformat() if assessment.effective_date else 'N/A'}): "
                    f"{assessment.reason}"
                ),
            )
            non_binding_refs.append(ref)
            evidence_refs.append(ref)

    return TemporalContractAuthorityContext(
        contract_id=contract.id,
        contract_number=contract.contract_number,
        transaction_date=transaction_date,
        transaction_date_source=transaction_date_source,
        overall_authority_status=effective_overall_status,
        authoritative_version_id=auth_ver_uuid,
        authoritative_version_number=auth_ver_rec.version_number if auth_ver_rec else None,
        authority_source="CONTRACT_KNOWLEDGE_TEMPORAL",
        applied_amendment_ids=list(res.applied_amendment_ids),
        applied_amendment_refs=applied_refs,
        non_binding_amendment_refs=non_binding_refs,
        conflicting_amendment_refs=conflicting_refs,
        conflict_descriptions=conflict_descriptions,
        sku_prices=layered_prices,
        evidence_refs=evidence_refs,
        reasoning=list(res.reasoning),
    )
