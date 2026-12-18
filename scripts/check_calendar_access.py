"""Check service-account access to every configured calendar.

Reads doctor calendar IDs from the DB so this stays correct after reassignment.
"""

from __future__ import annotations

import asyncio
import sys

from sqlalchemy import select

from src.calendar_int.google_calendar import get_calendar_client
from src.config import get_settings
from src.knowledge.db import get_session_factory, init_db
from src.knowledge.models import Doctor


async def doctor_calendars() -> dict[str, str]:
    await init_db()
    factory = get_session_factory()
    async with factory() as session:
        rows = (
            (await session.execute(select(Doctor).where(Doctor.is_active.is_(True))))
            .scalars()
            .all()
        )
    return {d.name_ar: d.google_calendar_id or "" for d in rows}


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    cal = get_calendar_client()
    s = get_settings()
    ids: dict[str, str] = {"dentist (clinic)": s.google_calendar_id_clinic}
    ids.update(asyncio.run(doctor_calendars()))
    ids["manager"] = s.google_calendar_id_manager

    try:
        items = cal._svc().calendarList().list().execute().get("items", [])
        print(f"SA calendarList: {[c['id'][:20] for c in items]}")
    except Exception as e:  # noqa: BLE001
        print(f"SA calendarList: FAIL {str(e)[:100]}")

    for name, cid in ids.items():
        if not cid:
            print(f"{name}: (fallback to clinic calendar)")
            continue
        try:
            info = cal._svc().calendars().get(calendarId=cid).execute()
            print(f"{name}: OK '{info.get('summary')}'")
        except Exception as e:  # noqa: BLE001
            print(f"{name}: FAIL {str(e)[:120]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
