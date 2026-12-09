import hashlib
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Header
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import (
    lookup_idempotent_response,
    store_idempotent_response,
    write_audit_log,
)
from app.core.database import get_db
from app.core.schemas import ApiException, ApiModel, make_response
from app.core.security import CurrentUser, get_current_user
from app.models.entities import Contract, Document, Supplier

router = APIRouter(tags=["Document Metadata"])


class RegisterDocumentMetadataRequest(ApiModel):
    document_code: str = Field(min_length=3, max_length=64)
    file_name: str = Field(min_length=3, max_length=255)
    category: str = Field(min_length=2, max_length=100)
    supplier_id: UUID
    contract_id: Optional[UUID] = None
    plant: str = "Global"
    file_size_kb: int = Field(ge=0, default=128)
    version: str = "v1.0"
    sha256_digest: Optional[str] = None
    storage_key: Optional[str] = None


def _serialize_document(doc: Document, supplier_name: str, contract_number: Optional[str]) -> dict:
    return {
        "id": str(doc.id),
        "documentCode": doc.document_code,
        "fileName": doc.file_name,
        "category": doc.category,
        "supplierId": str(doc.supplier_id),
        "supplierName": supplier_name,
        "contractId": str(doc.contract_id) if doc.contract_id else None,
        "contractNumber": contract_number,
        "plant": doc.plant,
        "uploadedBy": doc.uploaded_by,
        "uploadedAt": doc.uploaded_at.isoformat(),
        "fileSizeKb": doc.file_size_kb,
        "version": doc.version,
        "verificationState": doc.verification_state,
        "extractedClausesCount": doc.extracted_clauses_count,
        "sha256Digest": doc.sha256_digest,
        "storageKey": doc.storage_key,
    }


@router.get("/documents")
def list_documents(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(Document, Supplier, Contract)
        .join(Supplier, Document.supplier_id == Supplier.id)
        .outerjoin(Contract, Document.contract_id == Contract.id)
        .where(Document.organization_id == current_user.organization_id)
        .order_by(Document.uploaded_at.desc())
    ).all()

    return make_response(
        [
            _serialize_document(doc, supplier.legal_name, contract.contract_number if contract else None)
            for doc, supplier, contract in rows
        ]
    )


@router.post("/documents", status_code=201)
def register_document_metadata(
    payload: RegisterDocumentMetadataRequest,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    payload_dict = payload.model_dump(mode="json")
    cached = lookup_idempotent_response(
        db,
        organization_id=current_user.organization_id,
        idempotency_key=idempotency_key,
        endpoint="POST /api/v1/documents",
        request_payload=payload_dict,
    )
    if cached is not None:
        return cached

    supplier = db.execute(
        select(Supplier).where(
            Supplier.id == payload.supplier_id,
            Supplier.organization_id == current_user.organization_id,
        )
    ).scalar_one_or_none()
    if supplier is None:
        raise ApiException(
            status_code=404,
            code="SUPPLIER_NOT_FOUND",
            message="Supplier not found in your organization.",
        )

    contract: Optional[Contract] = None
    if payload.contract_id:
        contract = db.execute(
            select(Contract).where(
                Contract.id == payload.contract_id,
                Contract.organization_id == current_user.organization_id,
            )
        ).scalar_one_or_none()
        if contract is None:
            raise ApiException(
                status_code=404,
                code="CONTRACT_NOT_FOUND",
                message="Contract not found in your organization.",
            )

    digest = (
        payload.sha256_digest
        if payload.sha256_digest and len(payload.sha256_digest) == 64
        else hashlib.sha256(
            f"{current_user.organization_id}:{payload.document_code}:{payload.file_name}".encode("utf-8")
        ).hexdigest()
    )
    storage_key = payload.storage_key or f"org/{current_user.organization_id}/docs/{payload.document_code}/{payload.file_name}"

    doc = Document(
        organization_id=current_user.organization_id,
        supplier_id=supplier.id,
        contract_id=contract.id if contract else None,
        document_code=payload.document_code.strip().upper(),
        file_name=payload.file_name.strip(),
        category=payload.category,
        plant=payload.plant,
        uploaded_by=current_user.full_name,
        file_size_kb=payload.file_size_kb,
        version=payload.version,
        verification_state="Pending Extraction",
        extracted_clauses_count=0,
        sha256_digest=digest,
        storage_key=storage_key,
    )
    db.add(doc)
    db.flush()

    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="Contracts",
        action="DOCUMENT_METADATA_REGISTERED",
        entity_type="Document",
        entity_ref=doc.document_code,
        plant=doc.plant,
        details=f"Registered document metadata for {doc.file_name} (SHA-256: {doc.sha256_digest[:12]}...).",
    )

    response = make_response(
        _serialize_document(doc, supplier.legal_name, contract.contract_number if contract else None)
    )
    store_idempotent_response(
        db,
        organization_id=current_user.organization_id,
        idempotency_key=idempotency_key,
        endpoint="POST /api/v1/documents",
        request_payload=payload_dict,
        status_code=201,
        response_body=response,
    )
    db.commit()
    return response


@router.get("/documents/{document_id}/versions")
def get_document_versions(
    document_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.execute(
        select(Document).where(
            Document.id == document_id,
            Document.organization_id == current_user.organization_id,
        )
    ).scalar_one_or_none()
    if doc is None:
        raise ApiException(
            status_code=404,
            code="DOCUMENT_NOT_FOUND",
            message=f"Document '{document_id}' was not found.",
        )

    return make_response(
        [
            {
                "id": str(doc.id),
                "documentId": str(doc.id),
                "version": doc.version,
                "status": "Superseded" if doc.superseded_by_id else "Current Authoritative",
                "uploadedBy": doc.uploaded_by,
                "uploadedAt": doc.uploaded_at.isoformat(),
                "sha256Digest": doc.sha256_digest,
                "changeNote": "Authoritative document metadata registered in PostgreSQL.",
            }
        ]
    )
