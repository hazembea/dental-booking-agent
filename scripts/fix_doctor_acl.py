"""Add owner ACL to Dr. أحمد سمير calendar."""

from __future__ import annotations

import asyncio
import sys

from sqlalchemy import select

from src.calendar_int.google_calendar import get_calendar_client
from src.knowledge.db import get_session_factory
from src.knowledge.models import Doctor


async def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    svc = get_calendar_client()._svc()

    factory = get_session_factory()
    async with factory() as session:
        doc = (await session.execute(select(Doctor).where(Doctor.name_ar == "د. أحمد سمير"))).scalar_one()

        print("Adding owner ACL to Dr. أحمد سمير calendar...")
        print(f"Calendar ID: {doc.google_calendar_id[:50]}...")

        result = svc.acl().insert(
            calendarId=doc.google_calendar_id,
            body={
                "role": "owner",
                "scope": {"type": "user", "value": "hazemalyassien06@gmail.com"},
            },
        ).execute()
        print(f"ACL added: {result.get('summaryLink', 'N/A')}")

    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
