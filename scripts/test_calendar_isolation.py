"""Prove per-doctor calendar isolation:
1) Get slots for doctor A and B (same base, both free)
2) Create an event on A's calendar at A's first slot
3) A loses that slot; B still has it
"""

from __future__ import annotations

import asyncio
import sys

from sqlalchemy import select

from src.calendar_int.google_calendar import get_calendar_client
from src.knowledge.db import get_session_factory, init_db
from src.knowledge.models import Doctor


async def get_doc_cal(name_part: str) -> tuple[str, str]:
    await init_db()
    factory = get_session_factory()
    async with factory() as session:
        rows = (await session.execute(select(Doctor))).scalars().all()
        doc = next(d for d in rows if name_part in d.name_ar)
        return doc.name_ar, doc.google_calendar_id  # may be "" -> fallback


async def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    cal = get_calendar_client()

    name_a, cal_a = await get_doc_cal("سارة")
    name_b, cal_b = await get_doc_cal("خالد")
    print(f"A={name_a} cal={cal_a[:20]}...")
    print(f"B={name_b} cal={cal_b[:20]}...")

    slots_a = cal.get_available_slots(days_ahead=5, max_slots=5, calendar_id=cal_a)
    if not slots_a:
        print("no slots for A — abort")
        return 1
    target = slots_a[0]
    print(f"target slot: {target.label_ar()}")

    # create event on A's calendar at the target slot
    ev = cal.create_event(
        summary="[ISOLATION TEST] حجز د. سارة",
        description="test — will be deleted",
        start=target.start,
        duration_min=30,
        calendar_id=cal_a,
    )
    print(f"created on A: {ev[:12]}...")

    # A should now exclude it
    slots_a2 = cal.get_available_slots(days_ahead=5, max_slots=10, calendar_id=cal_a)
    a_still_has = any(s.start == target.start for s in slots_a2)
    # B should still have it
    slots_b = cal.get_available_slots(days_ahead=5, max_slots=10, calendar_id=cal_b)
    b_still_has = any(s.start == target.start for s in slots_b)

    print(f"A still shows the slot: {a_still_has}  (expected False)")
    print(f"B still shows the slot: {b_still_has}  (expected True)")

    # cleanup
    cal.delete_event(ev, calendar_id=cal_a)
    print("cleanup: event deleted")

    ok = (not a_still_has) and b_still_has
    print("ISOLATION WORKS ✅" if ok else "ISOLATION FAILED ❌")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
