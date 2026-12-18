"""Deterministic fake LLM — no network, no API key, no flakiness."""

from __future__ import annotations

from typing import Any


class FakeGateway:
    """Scripted responses — used in unit tests instead of the real gateway."""

    def __init__(self, scripted: list[dict[str, Any]] | None = None):
        self.scripted = scripted or []
        self.calls: list[dict[str, Any]] = []

    async def chat(self, messages, *, model=None, tools=None, temperature=0.3,
                   max_tokens=2000, request_id=None):
        self.calls.append({"messages": messages, "tools": tools})
        if self.scripted:
            r = self.scripted.pop(0)
        else:
            r = {"content": "مرحبًا! كيف أساعدك في حجز موعد؟", "tool_calls": []}
        from src.llm.gateway import LLMResponse

        return LLMResponse(
            content=r.get("content", ""),
            model="fake-model",
            input_tokens=r.get("in", 100),
            output_tokens=r.get("out", 50),
            cost_usd=0.0,
            latency_s=0.01,
            finish_reason="stop",
            request_id=request_id or "fake",
            tool_calls=r.get("tool_calls", []),
        )


def make_tool_call(call_id: str, name: str, args: dict) -> dict:
    return {
        "id": call_id,
        "type": "function",
        "function": {"name": name, "arguments": __import__("json").dumps(args, ensure_ascii=False)},
    }
