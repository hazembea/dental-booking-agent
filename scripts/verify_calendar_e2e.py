"""Verify calendar functionality end-to-end."""

from __future__ import annotations

import asyncio
import sys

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

    print("=" * 60)
    print("CALENDAR VERIFICATION")
    print("=" * 60)

    # Check all calendars are accessible
    calendar_ids = [
        ("dentist", s.google_calendar_id_clinic),
        ("manager", s.google_calendar_id_manager),
    ]

    factory = get_session_factory()
    async with factory() as session:
        doctors = (await session.execute(select(Doctor))).scalars().all()
        for d in doctors:
            if d.google_calendar_id:
                calendar_ids.append((d.name_ar, d.google_calendar_id))

        print("\nChecking calendar access...")
        for name, cid in calendar_ids:
            try:
                cal = svc.calendars().get(calendarId=cid).execute()
                summary = cal.get("summary", "")
                print(f"  ✓ {name}: {cid[:40]}... ({summary})")
            except Exception as e:
                print(f"  ✗ {name}: FAILED - {str(e)[:60]}")

        print("\nChecking event creation...")

        # Check specific booking events
        for booking_id in ["29f33f3a2cff", "4c33e30abbff"]:
            b = (await session.execute(select(Booking).where(Booking.id == booking_id))).scalar_one()
            if b and b.google_event_id:
                doc = (
                    await session.execute(select(Doctor).where(Doctor.id == b.doctor_id))
                ).scalar_one()
                doctor_cal = doc.google_calendar_id or s.google_calendar_id_clinic

                try:
                    ev = (
                        svc.events().get(calendarId=doctor_cal, eventId=b.google_event_id).execute()
                    )
                    summary = ev.get("summary", "")
                    start = ev.get("start", {}).get("dateTime", "")
                    print(f"  ✓ Booking {booking_id}: event found on doctor calendar")
                    print(f'    Summary: {summary}')
                    print(f"    Start: {start}")
                except Exception as e:
                    print(f"  ✗ Booking {booking_id}: event NOT FOUND - {str(e)[:60]}")
            else:
                print(f"  - Booking {booking_id}: no event yet or canceled")

    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
