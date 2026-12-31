"""Authoritative Canonical 21-Domain V4 Repository (WP-30C Wave 7B).

Provides tenant-isolated (`app.current_tenant_id` forced RLS) CRUD and read
abstractions backed natively by `CanonicalV4Base` across the 13 shared MockEnv
schemas and 8 SCC-owned domain schemas, while enforcing Modified Option A
(`platform.tenants` direct access forbidden) and preserving `ODD-03` coexistence.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID, uuid4

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.database import set_rls_org_context
from app.core.schemas import ApiException
from app.models.v4_canonical_schemas import (
    CANONICAL_21_DOMAIN_SCHEMAS,
    CanonicalAssuranceCase,
    CanonicalConfigurationSet,
    CanonicalContract,
    CanonicalContractAmendment,
    CanonicalContractVersion,
    CanonicalDocumentAsset,
    CanonicalEvaluationResult,
    CanonicalEvaluationRun,
    CanonicalEvidenceItem,
    CanonicalInvoice,
    CanonicalLegalEntity,
    CanonicalMaintenanceWorkOrder,
    CanonicalMetricSnapshot,
    CanonicalObligation,
    CanonicalPurchaseOrder,
    CanonicalQualityInspection,
    CanonicalRiskExposure,
    CanonicalServiceEntry,
    CanonicalSite,
    CanonicalSupplier,
    SCC_8_OWNED_DOMAIN_SCHEMAS,
    SHARED_13_DOMAIN_SCHEMAS,
)


class CanonicalV4Repository:
    """Tenant-scoped canonical 21-domain repository backed by PostgreSQL forced RLS."""

    def __init__(self, db: Session, tenant_id: UUID) -> None:
        self._db = db
        self._tenant_id = tenant_id
        set_rls_org_context(db, tenant_id)

    def get_workflow_overview(self) -> dict[str, Any]:
        """Return live tenant-scoped counts across all 11 SCC V4 canonical business workflows."""
        return {
            "schemaArchitecture": "21-domain-canonical-v4",
            "sharedDomains": list(SHARED_13_DOMAIN_SCHEMAS),
            "sccOwnedDomains": list(SCC_8_OWNED_DOMAIN_SCHEMAS),
            "workflows": {
                "supplierManagement": {
                    "suppliers": self._db.scalar(select(func.count()).select_from(CanonicalSupplier)) or 0,
                    "legalEntities": self._db.scalar(select(func.count()).select_from(CanonicalLegalEntity)) or 0,
                    "sites": self._db.scalar(select(func.count()).select_from(CanonicalSite)) or 0,
                },
                "contractsAndVersioning": {
                    "contracts": self._db.scalar(select(func.count()).select_from(CanonicalContract)) or 0,
                    "contractVersions": self._db.scalar(select(func.count()).select_from(CanonicalContractVersion)) or 0,
                    "contractAmendments": self._db.scalar(select(func.count()).select_from(CanonicalContractAmendment)) or 0,
                    "documentAssets": self._db.scalar(select(func.count()).select_from(CanonicalDocumentAsset)) or 0,
                },
                "obligationsAndEvidence": {
                    "obligations": self._db.scalar(select(func.count()).select_from(CanonicalObligation)) or 0,
                    "evidenceItems": self._db.scalar(select(func.count()).select_from(CanonicalEvidenceItem)) or 0,
                },
                "assuranceAndEvaluation": {
                    "assuranceCases": self._db.scalar(select(func.count()).select_from(CanonicalAssuranceCase)) or 0,
                    "evaluationResults": self._db.scalar(select(func.count()).select_from(CanonicalEvaluationResult)) or 0,
                    "evaluationRuns": self._db.scalar(select(func.count()).select_from(CanonicalEvaluationRun)) or 0,
                },
                "operationsAndFinance": {
                    "purchaseOrders": self._db.scalar(select(func.count()).select_from(CanonicalPurchaseOrder)) or 0,
                    "serviceEntries": self._db.scalar(select(func.count()).select_from(CanonicalServiceEntry)) or 0,
                    "qualityInspections": self._db.scalar(select(func.count()).select_from(CanonicalQualityInspection)) or 0,
                    "maintenanceWorkOrders": self._db.scalar(select(func.count()).select_from(CanonicalMaintenanceWorkOrder)) or 0,
                    "invoices": self._db.scalar(select(func.count()).select_from(CanonicalInvoice)) or 0,
                    "riskExposures": self._db.scalar(select(func.count()).select_from(CanonicalRiskExposure)) or 0,
                },
                "configurationAndAnalytics": {
                    "configurationSets": self._db.scalar(select(func.count()).select_from(CanonicalConfigurationSet)) or 0,
                    "metricSnapshots": self._db.scalar(select(func.count()).select_from(CanonicalMetricSnapshot)) or 0,
                },
            },
        }

    def list_suppliers(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = self._db.scalars(
            select(CanonicalSupplier).order_by(CanonicalSupplier.supplier_number).limit(limit)
        ).all()
        return [
            {
                "id": str(r.id),
                "supplierNumber": r.supplier_number,
                "legalName": r.legal_name,
                "lifecycleStatus": r.lifecycle_status,
                "createdAt": r.created_at.isoformat(),
            }
            for r in rows
        ]

    def list_contracts(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = self._db.scalars(
            select(CanonicalContract).order_by(CanonicalContract.contract_number).limit(limit)
        ).all()
        return [
            {
                "id": str(r.id),
                "contractNumber": r.contract_number,
                "title": r.title,
                "contractFamily": r.contract_family,
                "primarySupplierId": str(r.primary_supplier_id),
                "currency": r.currency,
                "status": r.status,
                "createdAt": r.created_at.isoformat(),
            }
            for r in rows
        ]

    def list_obligations(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = self._db.scalars(select(CanonicalObligation).limit(limit)).all()
        return [
            {
                "id": str(r.id),
                "recordCode": r.record_code,
                "title": r.title,
                "status": r.status,
                "contractId": str(r.contract_id) if r.contract_id else None,
                "contractVersionId": str(r.contract_version_id) if r.contract_version_id else None,
                "clauseRef": r.clause_ref,
                "payload": r.payload_json,
            }
            for r in rows
        ]

    def create_obligation(
        self,
        *,
        record_code: str,
        title: str,
        status: str = "ACTIVE",
        contract_id: Optional[UUID] = None,
        contract_version_id: Optional[UUID] = None,
        clause_ref: Optional[str] = None,
        payload_json: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        obj = CanonicalObligation(
            id=uuid4(),
            tenant_id=self._tenant_id,
            record_code=record_code,
            title=title,
            status=status,
            contract_id=contract_id,
            contract_version_id=contract_version_id,
            clause_ref=clause_ref,
            payload_json=payload_json or {},
        )
        self._db.add(obj)
        self._db.flush()
        return {
            "id": str(obj.id),
            "recordCode": obj.record_code,
            "title": obj.title,
            "status": obj.status,
            "contractId": str(obj.contract_id) if obj.contract_id else None,
            "clauseRef": obj.clause_ref,
        }

    def list_evidence_items(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = self._db.scalars(select(CanonicalEvidenceItem).limit(limit)).all()
        return [
            {
                "id": str(r.id),
                "recordCode": r.record_code,
                "title": r.title,
                "status": r.status,
                "obligationId": str(r.obligation_id) if r.obligation_id else None,
                "provenanceHash": r.provenance_hash,
                "payload": r.payload_json,
            }
            for r in rows
        ]

    def create_evidence_item(
        self,
        *,
        record_code: str,
        title: str,
        status: str = "VERIFIED",
        obligation_id: Optional[UUID] = None,
        provenance_hash: Optional[str] = None,
        payload_json: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        obj = CanonicalEvidenceItem(
            id=uuid4(),
            tenant_id=self._tenant_id,
            record_code=record_code,
            title=title,
            status=status,
            obligation_id=obligation_id,
            provenance_hash=provenance_hash,
            payload_json=payload_json or {},
        )
        self._db.add(obj)
        self._db.flush()
        return {
            "id": str(obj.id),
            "recordCode": obj.record_code,
            "title": obj.title,
            "status": obj.status,
            "obligationId": str(obj.obligation_id) if obj.obligation_id else None,
            "provenanceHash": obj.provenance_hash,
        }

    def list_assurance_cases(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = self._db.scalars(select(CanonicalAssuranceCase).limit(limit)).all()
        return [
            {
                "id": str(r.id),
                "recordCode": r.record_code,
                "title": r.title,
                "status": r.status,
                "supplierId": str(r.supplier_id) if r.supplier_id else None,
                "contractId": str(r.contract_id) if r.contract_id else None,
                "obligationId": str(r.obligation_id) if r.obligation_id else None,
                "claimAmount": str(r.claim_amount) if r.claim_amount is not None else None,
                "payload": r.payload_json,
            }
            for r in rows
        ]

    def create_assurance_case(
        self,
        *,
        record_code: str,
        title: str,
        status: str = "OPEN",
        supplier_id: Optional[UUID] = None,
        contract_id: Optional[UUID] = None,
        obligation_id: Optional[UUID] = None,
        claim_amount: Optional[Decimal] = None,
        payload_json: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        obj = CanonicalAssuranceCase(
            id=uuid4(),
            tenant_id=self._tenant_id,
            record_code=record_code,
            title=title,
            status=status,
            supplier_id=supplier_id,
            contract_id=contract_id,
            obligation_id=obligation_id,
            claim_amount=claim_amount,
            payload_json=payload_json or {},
        )
        self._db.add(obj)
        self._db.flush()
        return {
            "id": str(obj.id),
            "recordCode": obj.record_code,
            "title": obj.title,
            "status": obj.status,
            "supplierId": str(obj.supplier_id) if obj.supplier_id else None,
            "contractId": str(obj.contract_id) if obj.contract_id else None,
            "claimAmount": str(obj.claim_amount) if obj.claim_amount is not None else None,
        }

    def list_canonical_table_rows(self, schema_name: str, table_name: str, limit: int = 100) -> dict[str, Any]:
        """Generic tenant-isolated reader for any of the 21 canonical schemas (blocks platform.tenants)."""
        if schema_name not in CANONICAL_21_DOMAIN_SCHEMAS:
            raise ApiException(status_code=404, code="UNKNOWN_CANONICAL_SCHEMA", message=f"Unknown schema '{schema_name}'")
        if schema_name == "platform" and table_name == "tenants":
            raise ApiException(
                status_code=403,
                code="TENANT_ROOT_ACCESS_RESTRICTED",
                message="Direct access to platform.tenants is forbidden under Modified Option A security policy.",
            )
        exists = self._db.execute(
            text(
                "SELECT 1 FROM information_schema.tables "
                "WHERE table_schema = :s AND table_name = :t AND table_type = 'BASE TABLE'"
            ),
            {"s": schema_name, "t": table_name},
        ).scalar()
        if not exists:
            raise ApiException(status_code=404, code="UNKNOWN_CANONICAL_TABLE", message=f"Table '{schema_name}.{table_name}' not found")
        rows = self._db.execute(
            text(f'SELECT row_to_json(t) FROM "{schema_name}"."{table_name}" t LIMIT :lim'),
            {"lim": limit},
        ).scalars().all()
        return {
            "schema": schema_name,
            "table": table_name,
            "count": len(rows),
            "items": list(rows),
            "retrievedAt": datetime.now(timezone.utc).isoformat(),
        }
