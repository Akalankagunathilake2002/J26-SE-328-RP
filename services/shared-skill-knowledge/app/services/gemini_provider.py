from __future__ import annotations

import asyncio
import importlib
import json
import re
from typing import Any, Protocol

from app.services.embedding_generation import sanitize_error_message

_RETRY_AFTER_RE = re.compile(r"retry[-_ ]?(?:after|in)[:=\s]+([0-9]+(?:\.[0-9]+)?)", re.IGNORECASE)


class CandidateAnalysisProviderError(Exception):
    """Base error raised by candidate analysis LLM providers with a sanitized message."""

    def __init__(self, message: str):
        self.sanitized_message = sanitize_error_message(message)
        super().__init__(self.sanitized_message)


class ProviderConfigurationError(CandidateAnalysisProviderError):
    """Raised when required provider credentials or configuration are missing."""


class ProviderQuotaError(CandidateAnalysisProviderError):
    """Raised on HTTP 429 or quota/rate-limit exhaustion."""

    def __init__(self, message: str, *, retry_after_seconds: float | None = None):
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class ProviderTimeoutError(CandidateAnalysisProviderError):
    """Raised when a provider request exceeds the configured timeout."""


class ProviderTransientError(CandidateAnalysisProviderError):
    """Raised on transient network or 5xx upstream provider failures."""


class ProviderResponseFormatError(CandidateAnalysisProviderError):
    """Raised when the provider returns invalid JSON or an unparseable payload."""


class CandidateAnalysisProvider(Protocol):
    """Provider abstraction decoupling candidate analysis logic from specific LLM SDKs."""

    @property
    def model_id(self) -> str: ...

    async def classify_candidate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        timeout_seconds: float,
    ) -> dict[str, Any]: ...


def _extract_retry_after(exc: Exception) -> float | None:
    headers = getattr(getattr(exc, "response", None), "headers", None)
    if headers and isinstance(headers, dict):
        raw = headers.get("retry-after") or headers.get("Retry-After")
        if raw is not None:
            try:
                return max(0.0, float(raw))
            except (TypeError, ValueError):
                pass
    match = _RETRY_AFTER_RE.search(str(exc))
    if match:
        try:
            return max(0.0, float(match.group(1)))
        except ValueError:
            return None
    return None


def _classify_provider_exception(exc: Exception) -> CandidateAnalysisProviderError:
    if isinstance(exc, CandidateAnalysisProviderError):
        return exc

    status_code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    msg = str(exc)
    lower = msg.lower()

    if status_code == 429 or "resource_exhausted" in lower or "quota" in lower or "rate limit" in lower:
        return ProviderQuotaError(
            "Provider quota or rate limit exceeded (HTTP 429)",
            retry_after_seconds=_extract_retry_after(exc),
        )
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError)) or "timeout" in lower or "timed out" in lower:
        return ProviderTimeoutError("Provider request timed out")
    if status_code in (500, 502, 503, 504) or "unavailable" in lower or "connection" in lower:
        return ProviderTransientError(f"Transient provider failure: {sanitize_error_message(msg)}")
    return CandidateAnalysisProviderError(f"Provider request failed: {sanitize_error_message(msg)}")


class GeminiCandidateAnalysisProvider:
    """Google Gemini API provider backed by the google-genai SDK."""

    def __init__(
        self,
        *,
        api_key: str,
        model_id: str,
        client_factory=None,
    ):
        self._api_key = (api_key or "").strip()
        self._model_id = (model_id or "").strip() or "gemini-3.5-flash-lite"
        self._client_factory = client_factory
        self._client: Any = None

    @property
    def model_id(self) -> str:
        return self._model_id

    def _get_client(self) -> tuple[Any, Any]:
        if not self._api_key:
            raise ProviderConfigurationError("GEMINI_API_KEY is not configured")
        genai_mod = importlib.import_module("google.genai")
        types_mod = importlib.import_module("google.genai.types")
        if self._client is None:
            if self._client_factory is not None:
                self._client = self._client_factory(self._api_key)
            else:
                self._client = genai_mod.Client(api_key=self._api_key)
        return self._client, types_mod

    def close(self) -> None:
        if self._client is not None:
            close_fn = getattr(self._client, "close", None)
            if callable(close_fn):
                try:
                    close_fn()
                except Exception:
                    pass
            self._client = None

    def _invoke_sync(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        model_id: str | None = None,
    ) -> str:
        client, types_mod = self._get_client()
        active_model = (model_id or "").strip() or self._model_id
        config = types_mod.GenerateContentConfig(
            temperature=0.1,
            response_mime_type="application/json",
            system_instruction=system_prompt,
        )
        response = client.models.generate_content(
            model=active_model,
            contents=user_prompt,
            config=config,
        )
        text = getattr(response, "text", None)
        if not isinstance(text, str) or not text.strip():
            raise ProviderResponseFormatError("Gemini returned an empty response")
        return text

    async def classify_candidate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        timeout_seconds: float,
        model_id: str | None = None,
    ) -> dict[str, Any]:
        try:
            raw_text = await asyncio.wait_for(
                asyncio.to_thread(
                    self._invoke_sync,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    model_id=model_id,
                ),
                timeout=timeout_seconds,
            )
        except Exception as exc:
            raise _classify_provider_exception(exc) from exc

        cleaned = raw_text.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.DOTALL).strip()
        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise ProviderResponseFormatError("Gemini response is not valid JSON") from exc

        if not isinstance(parsed, dict):
            raise ProviderResponseFormatError("Gemini response JSON must be an object")
        return parsed
