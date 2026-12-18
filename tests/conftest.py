"""Shared test fixtures/paths — makes fake_llm importable from all test dirs.

All tests are offline: the Google Calendar client is replaced with a deterministic
fake so no credentials, network, or live side effects are needed.
"""

from __future__ import annotations

import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

# fake_llm lives in tests/unit — make it importable everywhere
sys.path.insert(0, str(Path(__file__).parent / "unit"))

# Safe test defaults (before src.config is imported anywhere)
os.environ.setdefault("SECRET_KEY", "x" * 40)
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///./data/test_clinic.db")


class _FakeSlot:
    def __init__(self, start: datetime):
        self.start = start
        self.end = start + timedelta(minutes=30)

    def label_ar(self) -> str:
        return self.start.strftime("%A %Y-%m-%d %I:%M %p")


class _FakeCalendar:
    """Deterministic calendar fake — no network, no credentials."""

    def get_available_slots(self, days_ahead: int = 5, max_slots: int = 10, calendar_id: str | None = None):
        base = datetime.now(UTC).replace(hour=9, minute=0, second=0, microsecond=0) + timedelta(days=1)
        return [_FakeSlot(base + timedelta(hours=i)) for i in range(min(max(max_slots, 1), 10))]

    def is_slot_available(self, start: datetime, calendar_id: str | None = None) -> bool:
        return True

    def create_event(self, *args, **kwargs):  # pragma: no cover - not used in unit tests
        return {"id": "fake-event"}

    def delete_event(self, *args, **kwargs):  # pragma: no cover
        return None

    # async wrappers, mirroring the real client
    async def aget_available_slots(self, days_ahead: int = 7, max_slots: int = 12, calendar_id=None):
        return self.get_available_slots(days_ahead, max_slots, calendar_id)

    async def ais_slot_available(self, start: datetime, calendar_id=None) -> bool:
        return True

    async def acreate_event(self, *args, **kwargs):
        return "fake-event"

    async def adelete_event(self, *args, **kwargs):
        return None


@pytest.fixture(autouse=True)
def fake_calendar(monkeypatch):
    import src.calendar_int.google_calendar as calmod

    monkeypatch.setattr(calmod, "get_calendar_client", lambda: _FakeCalendar())
