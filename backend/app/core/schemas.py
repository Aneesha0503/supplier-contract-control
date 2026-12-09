from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Generic, Optional, TypeVar
from uuid import uuid4

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

T = TypeVar("T")


class ApiModel(BaseModel):
    """Base DTO automatically serializing snake_case Python fields to camelCase JSON."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        from_attributes=True,
    )


class ApiMeta(ApiModel):
    request_id: str
    timestamp: str
    source: str = "fastapi"


class ApiResponse(ApiModel, Generic[T]):
    data: T
    meta: ApiMeta


class ApiErrorDetail(ApiModel):
    field: Optional[str] = None
    message: str
    code: Optional[str] = None


class ApiException(Exception):
    def __init__(
        self,
        *,
        status_code: int,
        code: str,
        message: str,
        details: Optional[list[dict[str, Any]]] = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details


def make_response(data: T, request_id: Optional[str] = None) -> dict[str, Any]:
    return {
        "data": data,
        "meta": {
            "requestId": request_id or f"req_{uuid4().hex[:10]}",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "source": "fastapi",
        },
    }
