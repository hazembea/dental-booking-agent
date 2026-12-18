"""Unit tests for the agent loop — fake LLM, fake DB, no network."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from fake_llm import FakeGateway, make_tool_call  # noqa: E402

from src.agent.core import AgentTurn, DentalAgent  # noqa: E402
from src.agent.tools.registry import Tool, ToolRegistry, ToolResult  # noqa: E402


@pytest.fixture
def registry() -> ToolRegistry:
    reg = ToolRegistry()

    async def ok_tool() -> ToolResult:
        return ToolResult(ok=True, data={"hello": "world"})

    async def fail_tool() -> ToolResult:
        return ToolResult(ok=False, error="boom", code="test_fail")

    async def echo(text: str) -> ToolResult:
        return ToolResult(ok=True, data={"echo": text})

    async def fail_echo(text: str) -> ToolResult:
        return ToolResult(ok=False, error="boom", code="test_fail")

    reg.register(
        Tool(
            name="ok_tool",
            description="returns ok",
            parameters={"type": "object", "properties": {}, "required": []},
            handler=ok_tool,
        )
    )
    reg.register(
        Tool(
            name="fail_tool",
            description="always fails",
            parameters={"type": "object", "properties": {}, "required": []},
            handler=fail_tool,
        )
    )
    reg.register(
        Tool(
            name="echo",
            description="echoes text",
            parameters={
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
                "additionalProperties": False,
            },
            handler=echo,
        )
    )
    reg.register(
        Tool(
            name="fail_echo",
            description="always fails, takes text",
            parameters={
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
                "additionalProperties": False,
            },
            handler=fail_echo,
        )
    )
    return reg


def make_agent(fake: FakeGateway, reg: ToolRegistry) -> DentalAgent:
    a = DentalAgent(registry=reg)
    # inject fake gateway
    from unittest.mock import patch

    a._gw = fake
    original_run = a.run

    async def patched_run(turn: AgentTurn):
        with patch("src.agent.core.get_gateway", return_value=fake):
            return await original_run(turn)

    a.run = patched_run  # type: ignore[method-assign]
    return a


@pytest.mark.asyncio
async def test_final_answer_no_tools(registry):
    fake = FakeGateway(scripted=[{"content": "أهلًا بك! كيف أساعدك؟", "tool_calls": []}])
    agent = make_agent(fake, registry)
    r = await agent.run(AgentTurn(messages=[{"role": "user", "content": "مرحبا"}]))
    assert r.stop_reason == "final_answer"
    assert "أهلًا" in r.reply or "أساعدك" in r.reply
    assert r.steps_used == 0


@pytest.mark.asyncio
async def test_tool_call_then_answer(registry):
    fake = FakeGateway(
        scripted=[
            {"content": "", "tool_calls": [make_tool_call("c1", "ok_tool", {})]},
            {"content": "تم التنفيذ بنجاح", "tool_calls": []},
        ]
    )
    agent = make_agent(fake, registry)
    r = await agent.run(AgentTurn(messages=[{"role": "user", "content": "نفّذ"}]))
    assert r.stop_reason == "final_answer"
    assert r.steps_used == 1
    assert r.tool_calls[0]["tool"] == "ok_tool"
    assert r.tool_calls[0]["ok"] is True


@pytest.mark.asyncio
async def test_max_steps_stops(registry):
    # echo takes a text arg — vary it each step so the repeated-call guard never fires
    fake = FakeGateway()
    fake.scripted = [
        {
            "content": "",
            "tool_calls": [make_tool_call(f"c{i}", "echo", {"text": f"call-{i}"})],
        }
        for i in range(10)
    ]
    agent = make_agent(fake, registry)
    agent.s.max_steps_per_turn = 4
    r = await agent.run(AgentTurn(messages=[{"role": "user", "content": "كلام"}]))
    assert r.stop_reason == "max_steps"
    assert r.steps_used == 4


@pytest.mark.asyncio
async def test_repeated_call_detected(registry):
    fake = FakeGateway(
        scripted=[
            {"content": "", "tool_calls": [make_tool_call("c1", "ok_tool", {})]},
            {"content": "", "tool_calls": [make_tool_call("c2", "ok_tool", {})]},  # duplicate
        ]
    )
    agent = make_agent(fake, registry)
    r = await agent.run(AgentTurn(messages=[{"role": "user", "content": "نفّذ مرتين"}]))
    assert r.stop_reason == "repeated_call"


@pytest.mark.asyncio
async def test_tool_error_streak_stops(registry):
    # fail_echo takes a text arg → vary it so the repeated-call guard doesn't fire first
    fake = FakeGateway(
        scripted=[
            {"content": "", "tool_calls": [make_tool_call("c1", "fail_echo", {"text": "a"})]},
            {"content": "", "tool_calls": [make_tool_call("c2", "fail_echo", {"text": "b"})]},
        ]
    )
    agent = make_agent(fake, registry)
    r = await agent.run(AgentTurn(messages=[{"role": "user", "content": "حاول"}]))
    assert r.stop_reason == "tool_error_streak"


@pytest.mark.asyncio
async def test_token_budget_stops(registry):
    fake = FakeGateway()
    fake.scripted = [
        {
            "content": "",
            "tool_calls": [make_tool_call(f"c{i}", "echo", {"text": f"t{i}"})],
            "in": 5000,
            "out": 3000,
        }
        for i in range(20)
    ]
    agent = make_agent(fake, registry)
    agent.s.max_tokens_per_turn = 10000
    agent.s.max_steps_per_turn = 20
    r = await agent.run(AgentTurn(messages=[{"role": "user", "content": "حديث"}]))
    assert r.stop_reason == "token_budget"
