"""Verify per-doctor calendar scoping — each doctor resolves their own calendar."""

from __future__ import annotations

import asyncio
import sys

from src.agent.tools.clinic_tools import get_available_slots
from src.knowledge.db import init_db, seed_fake_data


async def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    await init_db()
    await seed_fake_data()
    for name in ["د. أحمد سمير", "د. سارة محمود", "د. خالد عادل"]:
        r = await get_available_slots(name, days_ahead=3)
        if r.ok:
            print(f"{name}: ok slots={r.data['count']}")
        else:
            print(f"{name}: ERROR {r.code} — {r.error}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
