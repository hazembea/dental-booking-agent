"""Verify full system state: calendar events + DB bookings + bot health."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from src.calendar_int.google_calendar import get_calendar_client
from src.config import get_settings
from src.knowledge.db import get_session_factory, init_db
from src.knowledge.models import Booking


async def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    await init_db()

    # 1) Calendar events next 7 days
    cal = get_calendar_client()
    now = datetime.now(timezone.utc)
    evs = (
        cal._svc()
        .events()
        .list(
            calendarId=get_settings().google_calendar_id_clinic,
            timeMin=now.isoformat(),
            timeMax=(now + timedelta(days=7)).isoformat(),
            maxResults=10,
        )
        .execute()
    )
    items = evs.get("items", [])
    print(f"calendar events (next 7 days): {len(items)}")
    for e in items:
        print(f"  - {e.get('summary')} | {e['start'].get('dateTime', '?')} | id={e['id'][:12]}")

    # 2) DB bookings
    factory = get_session_factory()
    async with factory() as session:
        rows = (
            (await session.execute(select(Booking).order_by(Booking.created_at.desc()).limit(5)))
            .scalars()
            .all()
        )
    print(f"bookings in DB: {len(rows)}")
    for b in rows:
        print(
            f"  - {b.id} | {b.status.value} | {b.client_name} | event={b.google_event_id[:12] or '-'} | email_sent={b.confirmation_email_sent}"
        )

    return 0


if __name__ == "__main__":
    import asyncio

    sys.exit(asyncio.run(main()))
