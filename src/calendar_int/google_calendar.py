"""Google Calendar integration — PER-DOCTOR calendars.

Each doctor has their own Google Calendar (shared with the Service Account).
Slot availability and event creation are scoped to the chosen doctor's
calendar, so two doctors can accept patients at the same time.
Doctors without an assigned calendar fall back to the clinic calendar
(GOOGLE_CALENDAR_ID_CLINIC) — safe default, identical to the old behavior.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import structlog
from google.oauth2 import service_account
from googleapiclient.discovery import build

from src.config import get_settings

log = structlog.get_logger()

SCOPES = ["https://www.googleapis.com/auth/calendar"]

CALENDAR_TIMEOUT_S = 15


@dataclass
class Slot:
    start: datetime  # tz-aware, clinic tz
    end: datetime

    def label_ar(self) -> str:
        days = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]
        months = [
            "يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
            "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر",
        ]
        d = self.start
        return f"{days[d.weekday()]} {d.day} {months[d.month - 1]} — {d.strftime('%I:%M %p')}"


class GoogleCalendarClient:
    """Single client, built lazily. All times in the clinic timezone."""

    def __init__(self) -> None:
        self.s = get_settings()
        self._service = None

    def _svc(self):
        if self._service is None:
            sa_path = Path(self.s.google_service_account_file)
            if not sa_path.exists():
                raise FileNotFoundError(f"Service account file missing: {sa_path}")
            creds = service_account.Credentials.from_service_account_file(
                str(sa_path), scopes=SCOPES
            )
            # googleapiclient with google-auth credentials: the timeout is enforced by the
# # async wrappers below (asyncio.wait_for), which bound every call the bot makes.
            self._service = build(
                "calendar", "v3", credentials=creds, cache_discovery=False
            )
        return self._service

    def _tz(self) -> ZoneInfo:
        return ZoneInfo(self.s.timezone)

    def resolve_calendar(self, calendar_id: str | None) -> str:
        """Doctor's calendar if set, otherwise the clinic fallback."""
        cid = (calendar_id or "").strip()
        return cid or self.s.google_calendar_id_clinic

    # ------------------------------------------------------------------
    # Availability (scoped to one calendar = one doctor)
    # ------------------------------------------------------------------

    def get_busy(self, start: datetime, end: datetime, calendar_id: str | None = None) -> list[tuple[datetime, datetime]]:
        """Busy intervals from Google's freebusy API for one calendar."""
        cal = self.resolve_calendar(calendar_id)
        body = {
            "timeMin": start.astimezone(UTC).isoformat(),
            "timeMax": end.astimezone(UTC).isoformat(),
            "items": [{"id": cal}],
        }
        res = self._svc().freebusy().query(body=body).execute()
        busy = res["calendars"][cal].get("busy", [])
        out = []
        for b in busy:
            s = datetime.fromisoformat(b["start"].replace("Z", "+00:00")).astimezone(self._tz())
            e = datetime.fromisoformat(b["end"].replace("Z", "+00:00")).astimezone(self._tz())
            out.append((s, e))
        return out

    def get_available_slots(
        self, days_ahead: int = 7, max_slots: int = 12, calendar_id: str | None = None
    ) -> list[Slot]:
        """Bookable slots in working hours minus busy, Friday off — one calendar."""
        tz = self._tz()
        slot_min = self.s.booking_slot_minutes
        wh_start = self.s.booking_work_start  # "09:00"
        wh_end = self.s.booking_work_end  # "21:00"
        sh, sm = map(int, wh_start.split(":"))
        eh, em = map(int, wh_end.split(":"))
        min_lead = timedelta(hours=self.s.booking_min_lead_hours)

        now = datetime.now(tz)
        day0 = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        end_range = day0 + timedelta(days=days_ahead)

        busy = self.get_busy(day0, end_range, calendar_id)

        slots: list[Slot] = []
        day = day0
        while day < end_range and len(slots) < max_slots:
            if day.weekday() == 4:  # Friday off
                day += timedelta(days=1)
                continue
            cursor = day.replace(hour=sh, minute=sm)
            day_end = day.replace(hour=eh, minute=em)
            while cursor + timedelta(minutes=slot_min) <= day_end and len(slots) < max_slots:
                s_end = cursor + timedelta(minutes=slot_min)
                if cursor > now + min_lead:
                    conflict = any(not (s_end <= bs or cursor >= be) for bs, be in busy)
                    if not conflict:
                        slots.append(Slot(start=cursor, end=s_end))
                cursor += timedelta(minutes=slot_min)
            day += timedelta(days=1)
        return slots

    def is_slot_available(self, start: datetime, calendar_id: str | None = None) -> bool:
        """Check one slot is free, in working hours, not Friday — one calendar."""
        tz = self._tz()
        start = start.astimezone(tz)
        end = start + timedelta(minutes=self.s.booking_slot_minutes)
        now = datetime.now(tz)
        if start < now + timedelta(hours=self.s.booking_min_lead_hours):
            return False
        if start.weekday() == 4:  # Friday
            return False
        sh, sm = map(int, self.s.booking_work_start.split(":"))
        eh, em = map(int, self.s.booking_work_end.split(":"))
        day = start.replace(hour=0, minute=0, second=0, microsecond=0)
        if not (day.replace(hour=sh, minute=sm) <= start and end <= day.replace(hour=eh, minute=em)):
            return False
        busy = self.get_busy(start, end, calendar_id)
        for bs, be in busy:
            if not (end <= bs or start >= be):
                return False
        return True

    # ------------------------------------------------------------------
    # Events (write happens ONLY after secretary approval)
    # ------------------------------------------------------------------

    def create_event(
        self,
        summary: str,
        description: str,
        start: datetime,
        duration_min: int,
        calendar_id: str | None = None,
    ) -> str:
        """Create an event on one calendar; returns event id."""
        tz = self._tz()
        cal = self.resolve_calendar(calendar_id)
        start = start.astimezone(tz)
        end = start + timedelta(minutes=duration_min)
        body = {
            "summary": summary,
            "description": description,
            "start": {"dateTime": start.isoformat(), "timeZone": self.s.timezone},
            "end": {"dateTime": end.isoformat(), "timeZone": self.s.timezone},
        }
        ev = self._svc().events().insert(calendarId=cal, body=body).execute()
        return ev["id"]

    def delete_event(self, event_id: str, calendar_id: str | None = None) -> None:
        cal = self.resolve_calendar(calendar_id)
        self._svc().events().delete(calendarId=cal, eventId=event_id).execute()

    # ------------------------------------------------------------------
    # Async wrappers — the blocking googleapiclient calls run in a worker
    # thread and are bounded by CALENDAR_TIMEOUT_S, so one slow Google
    # response never freezes the bot event loop.
    # ------------------------------------------------------------------

    async def aget_available_slots(
        self, days_ahead: int = 7, max_slots: int = 12, calendar_id: str | None = None
    ) -> list[Slot]:
        return await asyncio.wait_for(
            asyncio.to_thread(self.get_available_slots, days_ahead, max_slots, calendar_id),
            timeout=CALENDAR_TIMEOUT_S,
        )

    async def ais_slot_available(self, start: datetime, calendar_id: str | None = None) -> bool:
        return await asyncio.wait_for(
            asyncio.to_thread(self.is_slot_available, start, calendar_id),
            timeout=CALENDAR_TIMEOUT_S,
        )

    async def acreate_event(
        self,
        summary: str,
        description: str,
        start: datetime,
        duration_min: int,
        calendar_id: str | None = None,
    ) -> str:
        return await asyncio.wait_for(
            asyncio.to_thread(self.create_event, summary, description, start, duration_min, calendar_id),
            timeout=CALENDAR_TIMEOUT_S,
        )

    async def adelete_event(self, event_id: str, calendar_id: str | None = None) -> None:
        return await asyncio.wait_for(
            asyncio.to_thread(self.delete_event, event_id, calendar_id),
            timeout=CALENDAR_TIMEOUT_S,
        )


_client: GoogleCalendarClient | None = None


def get_calendar_client() -> GoogleCalendarClient:
    global _client
    if _client is None:
        _client = GoogleCalendarClient()
    return _client
