"""Verify Dr. أحمد سمير calendar events."""

from __future__ import annotations

import asyncio
import sys

from sqlalchemy import select, text
from src.knowledge.db import get_session_factory
from src.knowledge.models import Doctor, Booking
from src.config import get_settings
from src.calendar_int.google_calendar import get_calendar_client


async def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    s = get_settings()
    svc = get_calendar_client()._svc()

    factory = get_session_factory()
    async with factory() as session:
        doc = (await session.execute(select(Doctor).where(Doctor.name_ar == "د. أحمد سمير"))).scalar_one()

        print("Checking Dr. أحمد سمير booking events...")

        # Get all bookings for this doctor
        bookings = (
            await session.execute(select(Booking).where(Booking.doctor_id == doc.id))
        ).scalars().all()

        for b in bookings:
            if b.google_event_id:
                print(f"\nBooking {b.id[:8]} - status: {b.status.value}")
                print(f"  Event ID: {b.google_event_id}")
                try:
                    ev = (
                        svc.events()
                        .get(calendarId=doc.google_calendar_id, eventId=b.google_event_id)
                        .execute()
                    )
                    summary = ev.get("summary", "")
                    start = ev.get("start", {}).get("dateTime", "")
                    print(f"  Found in calendar: {summary}")
                    print(f"  Start: {start}")
                except Exception as e:
                    print(f"  ERROR: {e}")
            else:
                print(f"\nBooking {b.id[:8]} - no event ID")

    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))