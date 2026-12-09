from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.schemas import ApiException, make_response

router = APIRouter(tags=["Health"])


@router.get("/health")
def health_check(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        raise ApiException(
            status_code=503,
            code="DATABASE_UNAVAILABLE",
            message=f"PostgreSQL health check failed: {exc}",
        ) from exc

    return make_response(
        {
            "status": "ok",
            "database": "connected",
            "version": settings.APP_VERSION,
            "environment": settings.ENVIRONMENT,
        }
    )
