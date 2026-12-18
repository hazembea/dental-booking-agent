"""Probe freebusy for new calendars — distinguishes freebusy-only vs no access."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone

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
        "dentist(control)": s.google_calendar_id_clinic,
    }
    now = datetime.now(timezone.utc)
    for name, cid in ids.items():
        if not cid:
            continue
        try:
            res = (
                cal._svc()
                .freebusy()
                .query(
                    body={
                        "timeMin": now.isoformat(),
                        "timeMax": (now + timedelta(days=1)).isoformat(),
                        "items": [{"id": cid}],
                    }
                )
                .execute()
            )
            entry = res["calendars"][cid]
            print(f"{name}: freebusy OK busy={len(entry.get('busy', []))} errors={entry.get('errors')}")
        except Exception as e:  # noqa: BLE001
            print(f"{name}: freebusy FAIL {str(e)[:120]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
