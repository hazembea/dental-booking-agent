"""Provision calendar for Dr. أحمد سمير and update database."""

from __future__ import annotations

import asyncio
import sys

from sqlalchemy import select

from src.calendar_int.google_calendar import get_calendar_client
from src.knowledge.db import get_session_factory
from src.knowledge.models import Doctor, Booking


async def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    svc = get_calendar_client()._svc()

    # Create calendar for Dr. أحمد سمير
    cal = (
        svc.calendars()
        .insert(body={"summary": "د. أحمد سمير", "timeZone": "Africa/Cairo"})
        .execute()
    )
    cid = cal["id"]
    print(f"Created calendar: {cid}")

    # Share with owner
    svc.acl().insert(
        calendarId=cid,
        body={
            "role": "owner",
            "scope": {"type": "user", "value": "hazemalyassien06@gmail.com"},
        },
    ).execute()
    print("Shared with owner")

    # Verify
    got = svc.calendars().get(calendarId=cid).execute()
    print(f"Verified: {got.get('summary')}")

    # Update database
    factory = get_session_factory()
    async with factory() as session:
        doc = (
            await session.execute(select(Doctor).where(Doctor.name_ar == "د. أحمد سمير"))
        ).scalar_one()
        doc.google_calendar_id = cid
        await session.commit()
        print(f"Updated doctor {doc.name_ar} with calendar {cid[:30]}...")

        b = (
            await session.execute(select(Booking).where(Booking.id == "4c33e30abbff"))
        ).scalar_one()
        doc = (await session.execute(select(Doctor).where(Doctor.id == b.doctor_id))).scalar_one()
        print(f"Booking doctor now has calendar: {doc.google_calendar_id[:30]}...")

    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
