"""Quick system verification."""

from __future__ import annotations

import asyncio
import sys

from sqlalchemy import select

from src.knowledge.db import get_session_factory
from src.knowledge.models import Booking, Doctor, Service


async def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    factory = get_session_factory()
    async with factory() as session:
        print("=== Doctors ===")
        doctors = (await session.execute(select(Doctor))).scalars().all()
        for d in doctors:
            cal = "SET" if d.google_calendar_id else "MISSING"
            print(f"  {d.name_ar}: calendar={cal}")

        print("\n=== Services ===")
        services = (await session.execute(select(Service))).scalars().all()
        for s in services:
            print(f"  {s.name_ar}: {s.duration_minutes} min")

        print("\n=== Bookings ===")
        bookings = (await session.execute(select(Booking))).scalars().all()
        for b in bookings:
            email = "YES" if b.confirmation_email_sent else "NO"
            print(f"  {b.id[:8]} | {b.status.value:15} | {b.client_name} | email={email}")

    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
