"""Model gateway — every LLM call goes through here.

Centralizes: routing, timeouts, retries with jitter, fallback model,
token/cost accounting, request IDs. No module calls the provider directly.
"""

from __future__ import annotations

import asyncio
import json
import random
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

import httpx
import structlog

from src.config import get_settings

log = structlog.get_logger()

# Rough per-model pricing (USD per 1M tokens) — update as needed.
PRICING = {
    "nvidia/llama-3.3-nemotron-super-49b-v1": {"in": 0.0, "out": 0.0},  # free endpoint
    "meta/llama-3.1-8b-instruct": {"in": 0.0, "out": 0.0},
}


@dataclass
class LLMResponse:
    content: str
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    latency_s: float
    finish_reason: str
    request_id: str
    retries: int = 0
    tool_calls: list[dict[str, Any]] = field(default_factory=list)


class LLMError(Exception):
    """Typed LLM failure — never leak raw provider traces."""

    def __init__(self, code: str, message: str, retryable: bool, hint: str = ""):
        self.code = code
        self.message = message
        self.retryable = retryable
        self.hint = hint
        super().__init__(message)


class ModelGateway:
    """Single entry point for all model calls. OpenAI-compatible chat API."""

    def __init__(self, settings=None):
        self.s = settings or get_settings()
        self._client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self.s.llm_base_url,
                headers={
                    "Authorization": f"Bearer {self.s.llm_api_key}",
                    "Content-Type": "application/json",
                },
                timeout=httpx.Timeout(self.s.llm_timeout_s),
            )
        return self._client

    async def close(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    def _cost(self, model: str, in_tok: int, out_tok: int) -> float:
        p = PRICING.get(model, {"in": 1.0, "out": 3.0})
        return (in_tok * p["in"] + out_tok * p["out"]) / 1_000_000

    async def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        model: str | None = None,
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.3,
        max_tokens: int = 2000,
        request_id: str | None = None,
    ) -> LLMResponse:
        """One chat completion with retries + fallback. Typed errors, never hangs."""
        rid = request_id or uuid.uuid4().hex[:12]
        primary = model or self.s.llm_model
        last_err: LLMError | None = None

        attempt_no = 0
        for attempt_model in [primary, self.s.llm_fallback_model]:
            try:
                return await self._call_once(
                    attempt_model, messages, tools, temperature, max_tokens, rid
                )
            except LLMError as e:
                last_err = e
                if not e.retryable:
                    log.error("llm_nonretryable", code=e.code, request_id=rid)
                    raise
                attempt_no += 1
                log.warning(
                    "llm_retry_fallback",
                    model=attempt_model,
                    code=e.code,
                    attempt=attempt_no,
                    request_id=rid,
                )
                # capped exponential backoff with jitter — budgeted, never unbounded
                await asyncio.sleep(min(2**attempt_no + random.random(), 8))  # noqa: S311 jitter

        raise last_err or LLMError("llm_failed", "All model attempts failed", retryable=False)

    async def _call_once(
        self,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        temperature: float,
        max_tokens: int,
        request_id: str,
    ) -> LLMResponse:
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        client = await self._get_client()
        start = time.monotonic()
        retries = 0

        for attempt in range(self.s.llm_max_retries):
            try:
                resp = await client.post("/chat/completions", json=payload)
                if resp.status_code == 429:
                    retries += 1
                    await asyncio.sleep(1.5 * (2**attempt) + random.random())  # noqa: S311 jitter
                    continue
                resp.raise_for_status()
                data = resp.json()
                break
            except httpx.TimeoutException:
                retries += 1
                if attempt == self.s.llm_max_retries - 1:
                    raise LLMError(
                        "llm_timeout",
                        "Model timed out",
                        retryable=True,
                        hint="Try again or use a smaller prompt",
                    ) from None
                await asyncio.sleep(1.0 * (2**attempt))
            except httpx.HTTPStatusError as e:
                raise LLMError(
                    f"llm_http_{e.response.status_code}",
                    f"Provider returned {e.response.status_code}",
                    retryable=e.response.status_code >= 500,
                ) from e
            except json.JSONDecodeError as e:
                raise LLMError("llm_bad_json", "Provider returned invalid JSON", retryable=False) from e
        else:
            # Retry budget exhausted (e.g. sustained 429) — typed error, never UnboundLocalError.
            raise LLMError(
                "llm_rate_limited",
                "Model rate limit reached",
                retryable=True,
                hint="Wait a minute or switch to the fallback model",
            ) from None

        choice = data["choices"][0]
        usage = data.get("usage", {})
        in_tok = usage.get("prompt_tokens", 0)
        out_tok = usage.get("completion_tokens", 0)
        latency = round(time.monotonic() - start, 3)

        msg = choice.get("message", {})
        return LLMResponse(
            content=msg.get("content") or "",
            model=model,
            input_tokens=in_tok,
            output_tokens=out_tok,
            cost_usd=self._cost(model, in_tok, out_tok),
            latency_s=latency,
            finish_reason=choice.get("finish_reason", "unknown"),
            request_id=request_id,
            retries=retries,
            tool_calls=msg.get("tool_calls") or [],
        )


def last_err_retries(e: LLMError) -> int:
    """Retry attempt number carried by the error (0 if not set)."""
    return getattr(e, "attempts", 1)


# Module-level singleton — import and use, never re-instantiate per request.
_gateway: ModelGateway | None = None


def get_gateway() -> ModelGateway:
    global _gateway
    if _gateway is None:
        _gateway = ModelGateway()
    return _gateway
