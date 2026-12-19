"""Check all doctors appointments in their calendars."""

from __future__ import annotations

import asyncio
import sys
from datetime import datetime, timedelta

from sqlalchemy import select

from src.calendar_int.google_calendar import get_calendar_client
from src.config import get_settings
from src.knowledge.db import get_session_factory
from src.knowledge.models import Booking, Doctor


async def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    s = get_settings()
    svc = get_calendar_client()._svc()

    factory = get_session_factory()
    async with factory() as session:
        doctors = (await session.execute(select(Doctor))).scalars().all()

        print("=" * 60)
        print("CHECKING ALL DOCTORS APPOINTMENTS")
        print("=" * 60)

        for doc in doctors:
            cal_id = doc.google_calendar_id or s.google_calendar_id_clinic
            print(f"\n--- {doc.name_ar} ---")
            print(f"Calendar: {cal_id[:40]}...")

            # Get bookings for this doctor
            bookings = (
                await session.execute(select(Booking).where(Booking.doctor_id == doc.id))
            ).scalars().all()
            print(f"Bookings in DB: {len(bookings)}")
            for b in bookings:
                status = b.status.value
                event_id_val = "N/A"
                if b.google_event_id:
                    event_id_val = b.google_event_id[:15] + "..."
                print(f"  - {b.id[:8]} | {status:15} | event: {event_id_val}")

            # Check calendar events
            try:
                now = datetime.now()
                future = now + timedelta(days=14)
                events = (
                    svc.events()
                    .list(
                        calendarId=cal_id,
                        timeMin=now.isoformat() + "Z",
                        timeMax=future.isoformat() + "Z",
                        singleEvents=True,
                        orderBy="startTime",
                    )
                    .execute()
                    .get("items", [])
                )
                print(f"Events next 14 days: {len(events)}")
                for ev in events[:5]:
                    summary = ev.get("summary", "N/A")[:40]
                    start = ev.get("start", {}).get("dateTime", "N/A")
                    print(f"  - {summary} at {start}")
            except Exception as e:
                print(f"ERROR accessing calendar: {e}")

    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
