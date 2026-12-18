"""Contract tests — real clinic tool schemas reject bad arguments before execution."""

from __future__ import annotations

import pytest

from src.agent.tools.clinic_tools import build_registry


@pytest.fixture(scope="module")
def reg():
    return build_registry()


# ---------------------------------------------------------------------------
# Schema shape: every tool must be well-formed for the OpenAI tools API
# ---------------------------------------------------------------------------


def test_all_tools_have_valid_schemas(reg):
    import json

    expected = {
        "search_services",
        "search_faq",
        "get_doctor_info",
        "get_available_slots",
        "create_booking",
    }
    assert set(reg.names()) == expected
    for schema in reg.schemas():
        json.dumps(schema)  # serializable
        fn = schema["function"]
        assert fn["name"] and fn["description"]
        assert schema["type"] == "function"
        props = fn["parameters"]["properties"]
        assert isinstance(props, dict)
        assert fn["parameters"].get("additionalProperties") is False
        for req in fn["parameters"].get("required", []):
            assert req in props, f"required '{req}' not in properties"


# ---------------------------------------------------------------------------
# create_booking — the write tool: strictest contract
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_booking_missing_required(reg):
    r = await reg.execute("create_booking", {})
    assert not r.ok and r.code == "invalid_args"
    assert "missing required" in r.error


@pytest.mark.asyncio
async def test_create_booking_wrong_types(reg):
    r = await reg.execute(
        "create_booking",
        {
            "doctor_id": 123,  # int, expects string
            "service_id": "x",
            "slot_start": "2026-12-25T10:00:00+00:00",
            "client_name": "ت",
            "client_email": "a@b.com",
            "client_phone": "+2010000000",
        },
    )
    assert not r.ok and "must be a string" in r.error


@pytest.mark.asyncio
async def test_create_booking_unknown_field_rejected(reg):
    r = await reg.execute(
        "create_booking",
        {
            "doctor_id": "x",
            "service_id": "y",
            "slot_start": "2026-12-25T10:00:00+00:00",
            "client_name": "ت",
            "client_email": "a@b.com",
            "client_phone": "+2010000000",
            "evil_extra": "inject",
        },
    )
    assert not r.ok and "unknown field" in r.error


@pytest.mark.asyncio
async def test_create_booking_invalid_email_format(reg):
    r = await reg.execute(
        "create_booking",
        {
            "doctor_id": "x",
            "service_id": "y",
            "slot_start": "2026-12-25T10:00:00+00:00",
            "client_name": "ت",
            "client_email": "not-an-email",
            "client_phone": "+2010000000",
        },
    )
    assert not r.ok and r.code == "invalid_email"


@pytest.mark.asyncio
async def test_create_booking_short_phone_rejected(reg):
    r = await reg.execute(
        "create_booking",
        {
            "doctor_id": "x",
            "service_id": "y",
            "slot_start": "2026-12-25T10:00:00+00:00",
            "client_name": "ت",
            "client_email": "a@b.com",
            "client_phone": "123",
        },
    )
    assert not r.ok and r.code == "invalid_phone"


@pytest.mark.asyncio
async def test_create_booking_bad_datetime_string(reg):
    r = await reg.execute(
        "create_booking",
        {
            "doctor_id": "x",
            "service_id": "y",
            "slot_start": "not-a-date",
            "client_name": "ت",
            "client_email": "a@b.com",
            "client_phone": "+2010000000",
        },
    )
    assert not r.ok and r.code == "invalid_slot"


# ---------------------------------------------------------------------------
# read-only tools — bad args rejected before hitting the DB
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_search_faq_requires_query(reg):
    r = await reg.execute("search_faq", {})
    assert not r.ok and "missing required" in r.error


@pytest.mark.asyncio
async def test_get_available_slots_requires_doctor(reg):
    r = await reg.execute("get_available_slots", {})
    assert not r.ok and "missing required" in r.error


@pytest.mark.asyncio
async def test_get_available_slots_days_ahead_must_be_int(reg):
    r = await reg.execute("get_available_slots", {"doctor_id": "x", "days_ahead": "many"})
    assert not r.ok and "must be an integer" in r.error


@pytest.mark.asyncio
async def test_unknown_tool_returns_typed_error(reg):
    r = await reg.execute("nonexistent_tool", {})
    assert not r.ok and r.code == "tool_not_found"


@pytest.mark.asyncio
async def test_repeated_identical_call_detected(reg):
    # registry records calls — same (name, args) back-to-back is a loop signal
    import asyncio

    args = {"query": "حشو"}
    await reg.execute("search_services", args)
    assert reg.is_repeated_call("search_services", args) is True
    await asyncio.sleep(0)
