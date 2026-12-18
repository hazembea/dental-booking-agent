"""End-to-end verification of one booking: DB -> doctor calendar -> manager calendar -> email."""

from __future__ import annotations

import asyncio
import sys

from sqlalchemy import select

from src.calendar_int.google_calendar import get_calendar_client
from src.config import get_settings
from src.knowledge.db import get_session_factory, init_db
from src.knowledge.models import Booking, Doctor, Service


async def main(booking_id: str) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    await init_db()
    s = get_settings()
    cal = get_calendar_client()
    svc = cal._svc()

    factory = get_session_factory()
    async with factory() as session:
        b = (
            await session.execute(select(Booking).where(Booking.id == booking_id))
        ).scalar_one_or_none()
        if not b:
            print(f"booking {booking_id} not found")
            return 1
        doc = (
            await session.execute(select(Doctor).where(Doctor.id == b.doctor_id))
        ).scalar_one_or_none()
        service = (
            await session.execute(select(Service).where(Service.id == b.service_id))
        ).scalar_one_or_none()

    print(f"booking      : {b.id}  status={b.status.value}")
    print(f"client       : {b.client_name}  slot={b.slot_start}  end={b.slot_end}")
    print(f"doctor       : {doc.name_ar}  calendar={doc.google_calendar_id or '(clinic fallback)'}")
    print(f"service      : {service.name_ar if service else '?'} ({service.duration_minutes if service else '?'} min)")
    print(f"email_sent   : {b.confirmation_email_sent}")

    for label, cid in (
        ("doctor", doc.google_calendar_id or s.google_calendar_id_clinic),
        ("manager", s.google_calendar_id_manager),
    ):
        if not cid:
            print(f"{label:8s}: (not configured)")
            continue
        found = None
        try:
            ev = svc.events().get(calendarId=cid, eventId=b.google_event_id).execute()
            found = f"event {ev['id']} summary={ev['summary']} start={ev['start'].get('dateTime')}"
        except Exception as e:  # noqa: BLE001
            # the manager copy has its own event id, so a direct lookup can fail
            found = None
            print(f"   ({label} lookup by id failed: {str(e)[:70]})")
        if found is None:
            try:
                items = (
                    svc.events()
                    .list(calendarId=cid, maxResults=20, singleEvents=True, orderBy="startTime")
                    .execute()
                    .get("items", [])
                )
                match = next((i for i in items if b.client_name in (i.get("summary") or "")), None)
                found = (
                    f"found {match['id']} {match['summary']} start={match['start'].get('dateTime')}"
                    if match
                    else "NOT FOUND on this calendar"
                )
            except Exception as e:  # noqa: BLE001
                found = f"scan failed: {str(e)[:80]}"
        print(f"{label:8s}: {found}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1])))
