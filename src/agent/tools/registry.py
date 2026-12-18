"""Tool registry — every tool has a JSON schema, validation, and a compact result.

Contract: input validated before execution; output is small, typed, with
`ok`, data, and a compact error. Failures never leak stack traces.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import structlog

log = structlog.get_logger()

TOOL_TIMEOUT_S = 15
MAX_OUTPUT_CHARS = 1500


@dataclass
class ToolResult:
    ok: bool
    data: Any = None
    error: str | None = None
    code: str | None = None

    def compact(self) -> dict[str, Any]:
        """Return a compact representation for the model context.

        Truncates long string *values* (never mid-JSON) so the result stays
        valid, parseable JSON with a bounded size.
        """
        out: dict[str, Any] = {"ok": self.ok}
        was_trimmed = False

        def _trim(v: Any) -> Any:
            nonlocal was_trimmed
            if isinstance(v, str) and len(v) > 300:
                was_trimmed = True
                return v[:300] + "…"
            if isinstance(v, dict):
                return {k: _trim(x) for k, x in v.items()}
            if isinstance(v, list):
                if len(v) > 50:
                    was_trimmed = True
                return [_trim(x) for x in v[:50]]
            return v

        if self.ok:
            out["data"] = _trim(self.data)
            if was_trimmed:
                out["truncated"] = True
        else:
            out["error"] = (self.error or "unknown")[:200]
            out["code"] = self.code
        return out


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[..., Awaitable[ToolResult]]
    read_only: bool = True
    approval_required: bool = False
    arg_hash: str = ""

    def schema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


class ToolRegistry:
    """Registry with validation, timeouts, and duplicate-call detection."""

    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}
        self.recent_calls: list[tuple[str, str]] = []  # (name, args_hash) last N

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def schemas(self) -> list[dict[str, Any]]:
        return [t.schema() for t in self._tools.values()]

    def names(self) -> list[str]:
        return list(self._tools)

    @staticmethod
    def _validate_args(tool: Tool, args: dict[str, Any]) -> str | None:
        """Validate required fields and types. Returns error string or None."""
        props = tool.parameters.get("properties", {})
        required = tool.parameters.get("required", [])
        if not isinstance(args, dict):
            return "arguments must be an object"
        for r in required:
            if r not in args or args[r] is None:
                return f"missing required field: {r}"
        for k, v in args.items():
            if k not in props:
                if tool.parameters.get("additionalProperties", True) is False:
                    return f"unknown field: {k}"
                continue
            expected = props[k].get("type")
            if expected == "string" and not isinstance(v, str):
                return f"field {k} must be a string"
            if expected == "integer" and not isinstance(v, int):
                return f"field {k} must be an integer"
            if expected == "number" and not isinstance(v, (int, float)):  # noqa: UP038
                return f"field {k} must be a number"
            if expected == "boolean" and not isinstance(v, bool):
                return f"field {k} must be a boolean"
            if expected == "array" and not isinstance(v, list):
                return f"field {k} must be an array"
        return None

    def _args_hash(self, name: str, args: dict[str, Any]) -> str:
        s = json.dumps({"n": name, "a": args}, sort_keys=True, default=str)
        return hashlib.sha256(s.encode()).hexdigest()[:16]

    def is_repeated_call(self, name: str, args: dict[str, Any]) -> bool:
        """Loop guard.

        Two detectors, because alternating calls (A, B, A, B …) also loop:
        1. the identical call twice in a row;
        2. the identical call twice anywhere inside the retained history
           (catches A -> B -> A oscillation).
        """
        h = self._args_hash(name, args)
        if not self.recent_calls:
            return False
        # 1) immediate repeat
        prev_name, prev_h = self.recent_calls[-1]
        if prev_name == name and prev_h == h:
            return True
        # 2) same call repeated within the window -> A,B,A oscillation
        hits = sum(1 for n, hh in self.recent_calls if n == name and hh == h)
        return hits >= 2

    async def execute(self, name: str, args: dict[str, Any]) -> ToolResult:
        tool = self._tools.get(name)
        if tool is None:
            return ToolResult(ok=False, error=f"unknown tool: {name}", code="tool_not_found")

        err = self._validate_args(tool, args)
        if err:
            log.warning("tool_invalid_args", tool=name, error=err)
            return ToolResult(ok=False, error=err, code="invalid_args")

        h = self._args_hash(name, args)
        self.recent_calls.append((name, h))
        if len(self.recent_calls) > 6:
            self.recent_calls.pop(0)

        start = time.monotonic()
        try:
            result = await asyncio.wait_for(tool.handler(**args), timeout=TOOL_TIMEOUT_S)
        except TimeoutError:
            log.error("tool_timeout", tool=name)
            return ToolResult(
                ok=False,
                error="العملية استغرقت وقتًا أطول من المتوقع — جرّب مرة أخرى",
                code="timeout",
            )
        except TypeError as e:
            return ToolResult(ok=False, error=f"bad arguments: {e}", code="invalid_args")
        except Exception as e:  # noqa: BLE001 — tools return typed results
            log.error("tool_failed", tool=name, error=str(e)[:200])
            return ToolResult(
                ok=False,
                error="حدث خطأ داخلي — جرّب مرة أخرى أو تواصل مع السكرتيرة",
                code="internal",
            )
        log.info(
            "tool_executed",
            tool=name,
            ok=result.ok,
            latency_ms=int((time.monotonic() - start) * 1000),
            read_only=tool.read_only,
        )
        return result
