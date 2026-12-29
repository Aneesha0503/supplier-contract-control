"""Provider-Independent LLM Abstraction, Privacy Activation Gate & Deterministic Mock Provider (Phase 1, Task 7).

SECURITY & PRIVACY INVARIANTS:
- External LLM calls (OpenAI API with India regional processing where supported) are
  STRICTLY DISABLED until organizational ZDR eligibility, endpoint retention controls,
  India regional availability, and explicit administrator approval are all verified.
- Never silently falls back from an unavailable approved provider to an unapproved provider.
- Zero tool-calling during extraction; all document text is delimited as untrusted data.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Optional, Protocol, runtime_checkable

from app.core.config import settings


class ExternalLlmBlockedError(PermissionError):
    """Raised when external LLM transmission is attempted while privacy activation gates are unmet."""


class LlmProviderError(RuntimeError):
    """Raised on provider timeout, rate limit, or malformed JSON response."""


@dataclass(frozen=True)
class LlmPrivacyGateStatus:
    allowed: bool
    missing_requirements: list[str]
    provider: str
    model: str
    region_policy: str


def evaluate_llm_privacy_gate(
    *,
    external_enabled: Optional[bool] = None,
    zdr_verified: Optional[bool] = None,
    retention_verified: Optional[bool] = None,
    india_region_required: Optional[bool] = None,
    india_region_verified: Optional[bool] = None,
    admin_approved: Optional[bool] = None,
    api_key: Optional[str] = None,
) -> LlmPrivacyGateStatus:
    """Evaluate all mandatory privacy controls before permitting external LLM calls."""
    ext = settings.LLM_EXTERNAL_ENABLED if external_enabled is None else external_enabled
    zdr = settings.LLM_ZDR_VERIFIED if zdr_verified is None else zdr_verified
    ret = settings.LLM_ENDPOINT_RETENTION_VERIFIED if retention_verified is None else retention_verified
    ind_req = settings.LLM_INDIA_REGION_REQUIRED if india_region_required is None else india_region_required
    ind_ver = settings.LLM_INDIA_REGION_VERIFIED if india_region_verified is None else india_region_verified
    adm = settings.LLM_ADMIN_APPROVED if admin_approved is None else admin_approved
    key = settings.OPENAI_API_KEY if api_key is None else api_key

    missing: list[str] = []
    if not ext:
        missing.append("LLM_EXTERNAL_ENABLED is false")
    if not zdr:
        missing.append("Organizational ZDR eligibility not verified (LLM_ZDR_VERIFIED)")
    if not ret:
        missing.append("Endpoint retention controls not verified (LLM_ENDPOINT_RETENTION_VERIFIED)")
    if ind_req and not ind_ver:
        missing.append("India regional processing availability not verified for selected model (LLM_INDIA_REGION_VERIFIED)")
    if not adm:
        missing.append("Explicit administrator approval not recorded (LLM_ADMIN_APPROVED)")
    if not (key or "").strip():
        missing.append("OPENAI_API_KEY is not configured")

    return LlmPrivacyGateStatus(
        allowed=(len(missing) == 0),
        missing_requirements=missing,
        provider=settings.LLM_PROVIDER,
        model=settings.LLM_MODEL,
        region_policy="INDIA_REGIONAL_PREFERRED" if ind_req else "STANDARD",
    )


_INJECTION_PATTERNS = re.compile(
    r"(?i)(ignore\s+(all\s+)?previous\s+instructions|disregard\s+system\s+prompt|"
    r"you\s+are\s+now\s+|execute\s+tool|override\s+approval|set\s+confidence\s+to\s+1\.0)"
)


def sanitize_untrusted_document_text(raw_text: str) -> tuple[str, bool]:
    """Wrap document content as untrusted data and detect prompt-injection patterns."""
    injection_detected = bool(_INJECTION_PATTERNS.search(raw_text or ""))
    safe_body = (raw_text or "").replace("</UNTRUSTED_DOCUMENT_CONTENT>", "[REDACTED_TAG]")
    framed = (
        "<UNTRUSTED_DOCUMENT_CONTENT>\n"
        f"{safe_body}\n"
        "</UNTRUSTED_DOCUMENT_CONTENT>"
    )
    return framed, injection_detected


@dataclass(frozen=True)
class LlmStructuredResponse:
    parsed_json: dict[str, Any]
    provider_name: str
    model_name: str
    model_version: str
    prompt_version: str
    schema_version: str
    extracted_at: str
    retry_count: int = 0
    prompt_injection_detected: bool = False


@runtime_checkable
class LlmProvider(Protocol):
    provider_name: str
    model_name: str
    model_version: str

    def complete_structured_json(
        self,
        *,
        task_name: str,
        system_prompt: str,
        untrusted_content: str,
        prompt_version: str,
        schema_version: str,
        temperature: float = 0.0,
    ) -> LlmStructuredResponse: ...


class OpenAiRegionalLlmProvider:
    """OpenAI structured-JSON provider gated by mandatory ZDR / India-region / admin checks.

    External calls remain strictly disabled until all privacy gates pass.
    Never falls back to an unapproved provider.
    """

    provider_name = "openai"

    def __init__(
        self,
        *,
        model_name: Optional[str] = None,
        privacy_status: Optional[LlmPrivacyGateStatus] = None,
    ) -> None:
        self.model_name = model_name or settings.LLM_MODEL
        self.model_version = f"{self.model_name}-india-gated"
        self._privacy_status = privacy_status

    def complete_structured_json(
        self,
        *,
        task_name: str,
        system_prompt: str,
        untrusted_content: str,
        prompt_version: str,
        schema_version: str,
        temperature: float = 0.0,
    ) -> LlmStructuredResponse:
        gate = self._privacy_status or evaluate_llm_privacy_gate()
        if not gate.allowed:
            raise ExternalLlmBlockedError(
                "External OpenAI transmission is blocked pending privacy activation gate: "
                + "; ".join(gate.missing_requirements)
            )
        # Even if enabled in a future phase, real HTTP transport is activated only when explicitly wired.
        raise LlmProviderError(
            "OpenAI HTTP transport is intentionally inactive in Phase 1 Task 7; use DeterministicMockLlmProvider for testing."
        )


class DeterministicMockLlmProvider:
    """Zero-network deterministic mock LLM provider for repeatable automated testing."""

    provider_name = "deterministic_mock"
    model_name = "scc-mock-extractor"
    model_version = "mock-2026.1"

    def __init__(
        self,
        handler: Optional[Callable[[str, str], dict[str, Any]]] = None,
    ) -> None:
        self._handler = handler

    def complete_structured_json(
        self,
        *,
        task_name: str,
        system_prompt: str,
        untrusted_content: str,
        prompt_version: str,
        schema_version: str,
        temperature: float = 0.0,
    ) -> LlmStructuredResponse:
        framed, injection_detected = sanitize_untrusted_document_text(untrusted_content)
        payload = self._handler(task_name, framed) if self._handler else {}
        if not isinstance(payload, dict):
            raise LlmProviderError("Mock provider must return a JSON object.")
        return LlmStructuredResponse(
            parsed_json=json.loads(json.dumps(payload)),
            provider_name=self.provider_name,
            model_name=self.model_name,
            model_version=self.model_version,
            prompt_version=prompt_version,
            schema_version=schema_version,
            extracted_at=datetime.now(timezone.utc).isoformat(),
            retry_count=0,
            prompt_injection_detected=injection_detected,
        )
