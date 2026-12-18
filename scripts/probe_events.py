"""Probe events().list() directly on the new calendars (different endpoint behavior)."""

from __future__ import annotations

import sys
from datetime import datetime, timezone

from src.calendar_int.google_calendar import get_calendar_client
from src.config import get_settings


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    cal = get_calendar_client()
    s = get_settings()
    ids = {
        "د. سارة": "a8a3d2fbe11be85bad6ac2c7fc05ef15@group.calendar.google.com",
        "د. خالد": "ae675ae5c031d5d793d8b58ef70ada7f@group.calendar.google.com",
        "manager": s.google_calendar_id_manager,
    }
    now = datetime.now(timezone.utc).isoformat()
    for name, cid in ids.items():
        try:
            evs = (
                cal._svc()
                .events()
                .list(calendarId=cid, timeMin=now, maxResults=3)
                .execute()
            )
            print(f"{name}: events OK count={len(evs.get('items', []))}")
        except Exception as e:  # noqa: BLE001
            print(f"{name}: FAIL {str(e)[:130]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
