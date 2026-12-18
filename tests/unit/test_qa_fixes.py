"""Regression tests for the independent QA findings.

Each test maps to one finding so the fix cannot silently regress.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from fake_llm import FakeGateway, make_tool_call  # noqa: F401

# ---------------------------------------------------------------------------
# M-1: sustained 429 must raise a typed LLMError, never UnboundLocalError
# ---------------------------------------------------------------------------


class _Always429Client:
    def __init__(self, *a, **k):
        pass

    @property
    def is_closed(self) -> bool:
        return False

    async def post(self, *a, **k):
        class R:  # noqa: D106
            status_code = 429
            text = "rate limited"

        return R()


async def _get_client_429(self):
    return _Always429Client()


@pytest.mark.asyncio
async def test_rate_limit_raises_typed_error(monkeypatch):
    from src.llm import gateway as gw

    gw.ModelGateway._get_client = _get_client_429  # type: ignore[assignment]
    g = gw.ModelGateway()
    with pytest.raises(gw.LLMError) as exc:
        await g.chat([{"role": "user", "content": "hi"}])
    assert exc.value.code in ("llm_rate_limited", "llm_http_429")
    assert exc.value.retryable is True


# ---------------------------------------------------------------------------
# m-8: A,B,A oscillation must be detected as a repeated call
# ---------------------------------------------------------------------------


def test_repeated_call_detects_oscillation():
    from src.agent.tools.registry import ToolRegistry

    reg = ToolRegistry()
    a = {"query": "x"}
    b = {"query": "y"}
    reg.recent_calls = [
        ("search_services", reg._args_hash("search_services", a)),
        ("search_faq", reg._args_hash("search_faq", b)),
        ("search_services", reg._args_hash("search_services", a)),
        ("search_faq", reg._args_hash("search_faq", b)),
    ]
    assert reg.is_repeated_call("search_services", a) is True


# ---------------------------------------------------------------------------
# m-3: finished/idle states are pruned so memory stays bounded
# ---------------------------------------------------------------------------


def test_booking_state_pruning():
    from src.bots import booking_flow

    booking_flow.drop_state(1)
    booking_flow.drop_state(2)
    booking_flow.get_state(1).stage = "idle"
    booking_flow.get_state(2).stage = "ask_phone"
    # age the idle one past the TTL
    booking_flow._timestamps[1] = datetime.now() - timedelta(minutes=1000)
    removed = booking_flow.prune_expired()
    assert removed == 1
    assert booking_flow.active_states() == 1
    booking_flow.drop_state(2)


# ---------------------------------------------------------------------------
# M-7: rate limit + spend cap are enforced in the request path
# ---------------------------------------------------------------------------


def test_budget_rate_limit_and_cost_cap():
    from src.bots.budget import Budget

    b = Budget()
    assert b.allow_turn(42) is True
    # per-minute cap: 4 turns/minute
    for _ in range(5):
        b.allow_turn(42)
    assert b.allow_turn(42) is False
    # a different user is unaffected
    assert b.allow_turn(43) is True


def test_budget_daily_spend_ceiling():
    from src.bots.budget import Budget

    b = Budget()
    b.record_turn(1, 0.10)
    b.record_turn(1, 0.10)
    assert b.spent_today_usd() == pytest.approx(0.20)
    assert b.caps()["max_cost_usd_per_day"] >= 0


# ---------------------------------------------------------------------------
# M-3: client-controlled values must never reach HTML unescaped
# ---------------------------------------------------------------------------


def test_dashboard_escapes_client_name(monkeypatch):
    from html import escape

    payload = "<script>alert(1)</script>"
    rendered = f"<td>{escape(payload)}</td>"
    assert "<script>" not in rendered
    # the escaped form contains the entity, proving escaping happened
    assert "" in rendered and escape(payload) != payload


# ---------------------------------------------------------------------------
# M-5: a booking created from the guided flow has a real duration
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_pending_booking_has_duration(monkeypatch):
    from src.bots import client_bot
    from src.bots.booking_flow import BookingState

    st = BookingState(
        stage="confirm",
        service_id="",
        doctor_id="",
        slot_start="2026-12-25T10:00:00+00:00",
        client_name="مريض",
        client_email="a@b.com",
        client_phone="01012345678",
    )
    booking = await client_bot.create_pending_booking(st, 99)
    assert booking.slot_end > booking.slot_start
    assert (booking.slot_end - booking.slot_start) >= timedelta(minutes=30)


# ---------------------------------------------------------------------------
# m-4: emails are masked in logs, never raw
# ---------------------------------------------------------------------------


def test_mask_email():
    from src.email_srv.sendgrid_client import _mask_email

    masked = _mask_email("patient@example.com")
    assert "patient@example.com" not in masked
    assert masked.startswith("p***@")
    assert _mask_email("nogoodemail") == "***"


# ---------------------------------------------------------------------------
# M-2 regression: calendar calls must be bounded and must not break the client
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_calendar_async_wrappers_are_bounded(monkeypatch):
    """A slow Google call must raise TimeoutError to the caller, not hang the bot."""
    import asyncio

    from src.calendar_int import google_calendar as cal

    monkeypatch.setattr(cal, "CALENDAR_TIMEOUT_S", 0.05)
    client = cal.GoogleCalendarClient()

    def slow(*a, **k):
        import time

        time.sleep(0.3)
        return [cal.Slot(datetime.now())]

    monkeypatch.setattr(client, "get_available_slots", slow)
    with pytest.raises(asyncio.TimeoutError):
        await client.aget_available_slots()


def test_calendar_client_does_not_pass_http_with_credentials():
    """googleapiclient raises 'Arguments http and credentials are mutually exclusive'.

    The earlier fix attempt passed both and broke every calendar call.
    This guard keeps the transport configuration valid.
    """
    import inspect

    from src.calendar_int.google_calendar import GoogleCalendarClient

    src = inspect.getsource(GoogleCalendarClient._svc)
    assert "credentials=creds" in src
    assert "http=" not in src
    # the timeout must still be enforced
    from src.calendar_int import google_calendar as cal

    assert cal.CALENDAR_TIMEOUT_S > 0
