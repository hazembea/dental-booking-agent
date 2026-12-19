"""Production middleware: request IDs, rate limiting, cost caps, structured logging."""

from __future__ import annotations

import time
import uuid
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from src.config import get_settings

s = get_settings()

# In-memory rate limit store (per user/IP). For multi-node, replace with Redis.
# Key -> list of request timestamps (monotonic seconds).
_rate_store: dict[str, list[float]] = defaultdict(list)

# Per-day cost accumulator (in-memory). Reset at midnight via /admin/reset-costs or Redis.
_cost_store: dict[str, float] = defaultdict(float)

MAX_REQUESTS_PER_MINUTE = 60
MAX_REQUESTS_PER_HOUR = 1000


@dataclass
class Metrics:
    requests_total: int = 0
    requests_error: int = 0
    cost_usd_total: float = 0.0
    tokens_total: int = 0
    tool_calls_total: int = 0
    tool_errors_total: int = 0
    last_reset: float = field(default_factory=time.monotonic)


metrics = Metrics()


class RequestIDMiddleware(BaseHTTPMiddleware):
    """Adds a unique request ID to every request and response header."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        request.state.request_id = rid
        start = time.monotonic()
        try:
            response = await call_next(request)
        except Exception:
            metrics.requests_error += 1
            raise
        response.headers["x-request-id"] = rid
        response.headers["x-process-time"] = f"{time.monotonic() - start:.3f}"
        metrics.requests_total += 1
        return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Simple in-memory rate limiter per client IP.

    Limits: 60 req/min, 1000 req/hour. Returns 429 with Retry-After.
    For production multi-node, back this with Redis.
    """

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        client_ip = request.client.host if request.client else "unknown"
        now = time.monotonic()

        # Clean old entries (> 1 hour)
        window = _rate_store[client_ip]
        _rate_store[client_ip] = [t for t in window if now - t < 3600]
        window = _rate_store[client_ip]

        per_min = sum(1 for t in window if now - t < 60)
        per_hour = len(window)

        if per_hour >= MAX_REQUESTS_PER_HOUR:
            return JSONResponse(
                status_code=429,
                content={
                    "error": "rate_limit_exceeded",
                    "message": "Too many requests per hour.",
                    "retry_after": 3600,
                },
                headers={"Retry-After": "3600"},
            )
        if per_min >= MAX_REQUESTS_PER_MINUTE:
            return JSONResponse(
                status_code=429,
                content={
                    "error": "rate_limit_exceeded",
                    "message": "Too many requests per minute.",
                    "retry_after": 60,
                },
                headers={"Retry-After": "60"},
            )

        window.append(now)
        return await call_next(request)


class CostCapMiddleware(BaseHTTPMiddleware):
    """Enforces daily cost cap per session/user.

    Reads X-Cost-USD header (set by the LLM gateway after each call).
    If daily cap exceeded, returns 402.
    """

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        # Check cost cap before processing (if this is a model-invoking endpoint)
        if s.max_cost_usd_per_day > 0:
            # Use a session identifier from header or IP
            session_id = request.headers.get("x-session-id") or (
                request.client.host if request.client else "unknown"
            )
            today = time.strftime("%Y-%m-%d")
            key = f"{session_id}:{today}"
            if _cost_store[key] >= s.max_cost_usd_per_day:
                return JSONResponse(
                    status_code=402,
                    content={
                        "error": "cost_cap_exceeded",
                        "message": "Daily cost cap reached for this session.",
                        "cap_usd": s.max_cost_usd_per_day,
                    },
                )

        response = await call_next(request)

        # After response, check if LLM gateway reported cost
        cost_header = response.headers.get("x-cost-usd")
        if cost_header:
            try:
                cost = float(cost_header)
                session_id = request.headers.get("x-session-id") or (
                    request.client.host if request.client else "unknown"
                )
                today = time.strftime("%Y-%m-%d")
                key = f"{session_id}:{today}"
                _cost_store[key] += cost
                metrics.cost_usd_total += cost
            except ValueError:
                pass

        return response


def record_cost_usd(amount: float, session_id: str = "default") -> None:
    """Record cost manually (called by LLM gateway or tools)."""
    today = time.strftime("%Y-%m-%d")
    key = f"{session_id}:{today}"
    _cost_store[key] += amount
    metrics.cost_usd_total += amount


def record_tokens(amount: int) -> None:
    metrics.tokens_total += amount


def record_tool_call(ok: bool) -> None:
    metrics.tool_calls_total += 1
    if not ok:
        metrics.tool_errors_total += 1


def get_metrics() -> dict:
    return {
        "requests_total": metrics.requests_total,
        "requests_error": metrics.requests_error,
        "cost_usd_total": round(metrics.cost_usd_total, 4),
        "tokens_total": metrics.tokens_total,
        "tool_calls_total": metrics.tool_calls_total,
        "tool_errors_total": metrics.tool_errors_total,
        "uptime_s": round(time.monotonic() - metrics.last_reset, 1),
    }


def reset_costs() -> None:
    """Reset all cost accumulators (call via admin endpoint or cron at midnight)."""
    _cost_store.clear()
    metrics.cost_usd_total = 0.0
