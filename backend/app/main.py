from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1 import (
    assurance,
    auth,
    cases,
    contract_knowledge,
    contract_versioning,
    contracts,
    correlation,
    documents,
    extraction_review,
    governance,
    health,
    ingestion_orchestration,
    integrations,
    services_assurance,
    supplier_assurance_eval,
    suppliers,
    v4_contracts,
    v4_domains,
    v4_foundation,
    v4_global_automotive,
    v4_operations,
    v4_suppliers,
    workflows,
)
from app.core.config import settings
from app.core.schemas import ApiException


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description=(
            "Enterprise Supplier Contract Control — Milestone 1 FastAPI + PostgreSQL Backend Foundation. "
            "Composite FKs, PostgreSQL RLS, JWT+jti revocation, rate-limiting, RBAC, Segregation of Duties, "
            "Case FSM, Decimal financial integrity, and database-enforced append-only audit trail."
        ),
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(ApiException)
    async def api_exception_handler(request: Request, exc: ApiException):
        request_id = f"req_{uuid4().hex[:10]}"
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "status": exc.status_code,
                    "endpoint": str(request.url.path),
                    "requestId": request_id,
                    "details": exc.details,
                },
                "detail": exc.message,
                "code": exc.code,
                "endpoint": str(request.url.path),
                "details": exc.details,
            },
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        request_id = f"req_{uuid4().hex[:10]}"
        details = [
            {
                "field": ".".join(str(loc) for loc in err.get("loc", [])),
                "message": err.get("msg", "Invalid input"),
                "code": err.get("type", "value_error"),
            }
            for err in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "Request validation failed.",
                    "status": 422,
                    "endpoint": str(request.url.path),
                    "requestId": request_id,
                    "details": details,
                },
                "detail": "Request validation failed.",
                "code": "VALIDATION_ERROR",
                "endpoint": str(request.url.path),
                "details": details,
            },
        )

    prefix = "/api/v1"
    app.include_router(health.router, prefix=prefix)
    app.include_router(auth.router, prefix=prefix)
    app.include_router(suppliers.router, prefix=prefix)
    app.include_router(contracts.router, prefix=prefix)
    app.include_router(contract_versioning.router, prefix=prefix)
    app.include_router(contract_knowledge.router, prefix=prefix)
    app.include_router(correlation.router, prefix=prefix)
    app.include_router(documents.router, prefix=prefix)
    app.include_router(extraction_review.router, prefix=prefix)
    app.include_router(cases.router, prefix=prefix)
    app.include_router(workflows.router, prefix=prefix)
    app.include_router(governance.router, prefix=prefix)
    app.include_router(integrations.router, prefix=prefix)
    app.include_router(ingestion_orchestration.router, prefix=prefix)
    app.include_router(assurance.router, prefix=prefix)
    app.include_router(supplier_assurance_eval.router, prefix=prefix)
    app.include_router(services_assurance.router, prefix=prefix)
    app.include_router(v4_foundation.router, prefix=prefix)
    app.include_router(v4_suppliers.router, prefix=prefix)
    app.include_router(v4_contracts.router, prefix=prefix)
    app.include_router(v4_operations.router, prefix=prefix)
    app.include_router(v4_global_automotive.router, prefix=prefix)
    app.include_router(v4_domains.router, prefix=prefix)

    return app


app = create_app()
