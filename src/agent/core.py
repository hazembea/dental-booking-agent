"""Agent core — typed ReAct loop with explicit budgets and stop conditions.

Stop conditions (all paths terminate):
  - final answer (no tool calls)
  - max_steps reached
  - repeated identical tool call (loop guard)
  - token budget exhausted
  - tool error twice on the same tool
On stop: return the best partial result with a clear reason. Never hang.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import structlog

from src.agent.tools.clinic_tools import build_registry
from src.agent.tools.registry import ToolRegistry
from src.config import get_settings
from src.llm.gateway import LLMError, get_gateway

log = structlog.get_logger()

PROMPTS_DIR = Path(__file__).parent / "prompts"

STOP_REASONS = {
    "final_answer": "أعطى الوكيل جوابًا نهائيًا",
    "max_steps": "انتهت الخطوات المسموحة",
    "repeated_call": "تكرار نفس الاستدعاء — توقف احترازي",
    "token_budget": "انتهت ميزانية التوكنز",
    "tool_error_streak": "أخطاء متكررة من نفس الأداة",
    "llm_error": "خطأ من مزود النموذج",
}


@dataclass
class AgentResult:
    reply: str
    stop_reason: str
    steps_used: int
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latency_s: float = 0.0
    request_id: str = ""
    error: str | None = None


@dataclass
class AgentTurn:
    """One conversation turn request."""

    messages: list[dict[str, Any]]  # full history for this session
    client_name: str = ""
    booking_stage: str = "idle"


def build_system_prompt(client_name: str, booking_stage: str) -> str:
    tpl = (PROMPTS_DIR / "system_ar.md").read_text(encoding="utf-8")
    return tpl.replace("{client_name_placeholder}", client_name or "زائر")
    # booking_stage intentionally unused for now — reserved for Phase 2 state machine


class DentalAgent:
    def __init__(self, registry: ToolRegistry | None = None):
        self.s = get_settings()
        self.registry = registry or build_registry()

    async def run(self, turn: AgentTurn) -> AgentResult:
        rid = uuid.uuid4().hex[:12]
        started = time.monotonic()
        steps = 0
        total_in = 0
        total_out = 0
        total_cost = 0.0
        tool_trace: list[dict[str, Any]] = []
        tool_err_streak: dict[str, int] = {}
        gw = get_gateway()

        messages = list(turn.messages)
        system = build_system_prompt(turn.client_name, turn.booking_stage)
        # system prompt is always message[0]
        if messages and messages[0].get("role") == "system":
            messages[0] = {"role": "system", "content": system}
        else:
            messages.insert(0, {"role": "system", "content": system})

        try:
            while steps < self.s.max_steps_per_turn:
                if total_in + total_out > self.s.max_tokens_per_turn:
                    return AgentResult(
                        reply="وصلنا للحد الأقصى للمحادثة — جرّب من جديد لاحقًا.",
                        stop_reason="token_budget",
                        steps_used=steps,
                        tool_calls=tool_trace,
                        input_tokens=total_in,
                        output_tokens=total_out,
                        cost_usd=total_cost,
                        latency_s=round(time.monotonic() - started, 3),
                        request_id=rid,
                    )

                resp = await gw.chat(
                    messages,
                    tools=self.registry.schemas(),
                    temperature=0.3,
                    max_tokens=1500,
                    request_id=rid,
                )
                total_in += resp.input_tokens
                total_out += resp.output_tokens
                total_cost += resp.cost_usd

                # No tool calls → final answer
                if not resp.tool_calls:
                    return AgentResult(
                        reply=resp.content,
                        stop_reason="final_answer",
                        steps_used=steps,
                        tool_calls=tool_trace,
                        input_tokens=total_in,
                        output_tokens=total_out,
                        cost_usd=total_cost,
                        latency_s=round(time.monotonic() - started, 3),
                        request_id=rid,
                    )

                steps += 1
                messages.append(
                    {
                        "role": "assistant",
                        "content": resp.content or "",
                        "tool_calls": resp.tool_calls,
                    }
                )

                for tc in resp.tool_calls:
                    fn = tc.get("function", {})
                    name = fn.get("name", "")
                    raw_args = fn.get("arguments", "{}")
                    try:
                        args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
                    except json.JSONDecodeError:
                        args = {}

                    if self.registry.is_repeated_call(name, args):
                        tool_trace.append({"tool": name, "args": args, "stopped": "repeated_call"})
                        return AgentResult(
                            reply="لقد حاولت هذا الطلب بالفعل — هل تريد شيئًا آخر؟",
                            stop_reason="repeated_call",
                            steps_used=steps,
                            tool_calls=tool_trace,
                            input_tokens=total_in,
                            output_tokens=total_out,
                            cost_usd=total_cost,
                            latency_s=round(time.monotonic() - started, 3),
                            request_id=rid,
                        )

                    result = await self.registry.execute(name, args)
                    tool_trace.append(
                        {"tool": name, "args": args, "ok": result.ok, "code": result.code}
                    )

                    if not result.ok:
                        tool_err_streak[name] = tool_err_streak.get(name, 0) + 1
                        if tool_err_streak[name] >= 2:
                            return AgentResult(
                                reply="حدثت مشكلة في النظام — جرّب مرة أخرى أو تواصل مع السكرتيرة.",
                                stop_reason="tool_error_streak",
                                steps_used=steps,
                                tool_calls=tool_trace,
                                input_tokens=total_in,
                                output_tokens=total_out,
                                cost_usd=total_cost,
                                latency_s=round(time.monotonic() - started, 3),
                                request_id=rid,
                                error=result.error,
                            )
                    else:
                        tool_err_streak.pop(name, None)

                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.get("id", ""),
                            "content": json.dumps(result.compact(), ensure_ascii=False),
                        }
                    )

            # max steps exhausted
            return AgentResult(
                reply="وصلنا للحد الأقصى من الخطوات — هل يمكنك توضيح طلبك بشكل أبسط؟",
                stop_reason="max_steps",
                steps_used=steps,
                tool_calls=tool_trace,
                input_tokens=total_in,
                output_tokens=total_out,
                cost_usd=total_cost,
                latency_s=round(time.monotonic() - started, 3),
                request_id=rid,
            )

        except LLMError as e:
            log.error("agent_llm_error", code=e.code, request_id=rid)
            return AgentResult(
                reply="الخدمة مشغولة حاليًا — جرّب بعد لحظات.",
                stop_reason="llm_error",
                steps_used=steps,
                tool_calls=tool_trace,
                input_tokens=total_in,
                output_tokens=total_out,
                cost_usd=total_cost,
                latency_s=round(time.monotonic() - started, 3),
                request_id=rid,
                error=e.message,
            )


_agent: DentalAgent | None = None


def get_agent() -> DentalAgent:
    global _agent
    if _agent is None:
        _agent = DentalAgent()
    return _agent
