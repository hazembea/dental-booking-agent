"""Check clinic calendar for Dr. أحمد سمير events."""

from __future__ import annotations

import asyncio
import sys

from sqlalchemy import select

from src.calendar_int.google_calendar import get_calendar_client
from src.config import get_settings
from src.knowledge.db import get_session_factory
from src.knowledge.models import Booking


async def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    s = get_settings()
    svc = get_calendar_client()._svc()

    factory = get_session_factory()
    async with factory() as session:
        bookings = (
            await session.execute(select(Booking).where(Booking.doctor_id == "e23d016955ed"))
        ).scalars().all()

        print("Checking CLINIC calendar for Dr. أحمد سمير events...")

        for b in bookings:
            if b.google_event_id:
                print(f"\nBooking {b.id[:8]} - status: {b.status.value}")
                print(f"  Event ID: {b.google_event_id}")
                try:
                    ev = svc.events().get(calendarId=s.google_calendar_id_clinic, eventId=b.google_event_id).execute()
                    summary = ev.get("summary", "")
                    start = ev.get("start", {}).get("dateTime", "")
                    print(f"  Found in clinic calendar: {summary}")
                    print(f"  Start: {start}")
                except Exception as e:
                    print(f"  NOT in clinic calendar either: {str(e)[:80]}")

    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
