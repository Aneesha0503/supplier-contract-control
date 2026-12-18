"""Typed Pydantic Request Schemas for Task 2C.3 Financial Assurance APIs."""
from __future__ import annotations

from pydantic import Field

from app.core.schemas import ApiModel
from app.modules.assurance.models import RULE_ENGINE_VERSION


class EvaluateAssuranceRequest(ApiModel):
    rule_version: str = Field(default=RULE_ENGINE_VERSION, min_length=2, max_length=32)
    force_new_run: bool = False
