"""Unit tests for tool registry: validation, compaction, timeouts."""

from __future__ import annotations

import asyncio
import json

import pytest

from src.agent.tools.registry import Tool, ToolRegistry, ToolResult


def make_registry() -> ToolRegistry:
    reg = ToolRegistry()

    async def add(a: int, b: int = 0) -> ToolResult:
        return ToolResult(ok=True, data={"sum": a + b})

    async def slow() -> ToolResult:
        await asyncio.sleep(20)
        return ToolResult(ok=True, data={})

    reg.register(
        Tool(
            name="add",
            description="adds two ints",
            parameters={
                "type": "object",
                "properties": {
                    "a": {"type": "integer"},
                    "b": {"type": "integer"},
                },
                "required": ["a"],
                "additionalProperties": False,
            },
            handler=add,
        )
    )
    reg.register(
        Tool(
            name="slow",
            description="slow tool",
            parameters={"type": "object", "properties": {}, "required": []},
            handler=slow,
        )
    )
    return reg


@pytest.mark.asyncio
async def test_valid_args():
    reg = make_registry()
    r = await reg.execute("add", {"a": 2, "b": 3})
    assert r.ok and r.data == {"sum": 5}


@pytest.mark.asyncio
async def test_missing_required():
    reg = make_registry()
    r = await reg.execute("add", {})
    assert not r.ok
    assert r.code == "invalid_args"
    assert "missing required" in r.error


@pytest.mark.asyncio
async def test_wrong_type():
    reg = make_registry()
    r = await reg.execute("add", {"a": "not_an_int"})
    assert not r.ok
    assert "must be an integer" in r.error


@pytest.mark.asyncio
async def test_unknown_field_rejected():
    reg = make_registry()
    r = await reg.execute("add", {"a": 1, "evil": "x"})
    assert not r.ok
    assert "unknown field" in r.error


@pytest.mark.asyncio
async def test_unknown_tool():
    reg = make_registry()
    r = await reg.execute("nope", {})
    assert not r.ok
    assert r.code == "tool_not_found"


@pytest.mark.asyncio
async def test_timeout():
    reg = make_registry()
    r = await reg.execute("slow", {})
    assert not r.ok
    assert r.code == "timeout"


@pytest.mark.asyncio
async def test_repeated_call_detection():
    reg = make_registry()
    assert reg.is_repeated_call("add", {"a": 1}) is False
    reg.recent_calls.append(("add", reg._args_hash("add", {"a": 1})))
    assert reg.is_repeated_call("add", {"a": 1}) is True
    assert reg.is_repeated_call("add", {"a": 2}) is False


@pytest.mark.asyncio
async def test_compact_output_truncates():
    big = {"x": "y" * 5000}
    r = ToolResult(ok=True, data=big)
    c = r.compact()
    assert c["ok"] is True
    assert len(json.dumps(c["data"])) <= 1600
    assert c.get("truncated") is True


@pytest.mark.asyncio
async def test_schemas_valid_json():
    reg = make_registry()
    for s in reg.schemas():
        json.dumps(s)  # must be serializable
        assert s["type"] == "function"
        assert "name" in s["function"]
