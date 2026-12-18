"""Assign a Google Calendar ID to a doctor.

Usage:
  python scripts/set_doctor_calendar.py "د. أحمد سمير" <calendar_id>
  python scripts/set_doctor_calendar.py list

Setup for each doctor (5 minutes):
  1. calendar.google.com → + إنشاء تقويم جديد (اسم الدكتور)
  2. إعدادات التقويم → مشاركة مع أشخاص محددين → أضف:
     booking-agent@booking-agent-518016.iam.gserviceaccount.com
     (إجراء تغييرات وعرض جميع تفاصيل الأحداث)
  3. انسخ معرف التقويم (Calendar ID) من إعدادات التقويم
  4. شغّل هذا السكربت
"""

from __future__ import annotations

import asyncio
import sys

from sqlalchemy import select

from src.knowledge.db import get_session_factory, init_db
from src.knowledge.models import Doctor


async def list_doctors() -> None:
    await init_db()
    factory = get_session_factory()
    async with factory() as session:
        rows = (await session.execute(select(Doctor))).scalars().all()
        for d in rows:
            cal = d.google_calendar_id or "(fallback: تقويم العيادة)"
            print(f"{d.name_ar} | calendar: {cal}")


async def assign(name: str, calendar_id: str) -> int:
    await init_db()
    factory = get_session_factory()
    async with factory() as session:
        rows = (await session.execute(select(Doctor))).scalars().all()
        doc = next((d for d in rows if name.lower() in d.name_ar.lower()), None)
        if not doc:
            print(f"لا يوجد دكتور باسم يحتوي: {name}")
            return 1
        doc.google_calendar_id = calendar_id
        await session.commit()
        print(f"✅ {doc.name_ar} → {calendar_id}")
    return 0


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    args = sys.argv[1:]
    if not args or args[0] == "list":
        asyncio.run(list_doctors())
        return 0
    if len(args) < 2:
        print(__doc__)
        return 1
    return asyncio.run(assign(args[0], args[1]))


if __name__ == "__main__":
    sys.exit(main())
