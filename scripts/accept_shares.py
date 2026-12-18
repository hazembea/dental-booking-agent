"""Accept calendar shares programmatically for the Service Account.

Service accounts can't click invitation emails — the standard fix is
calendarList().insert(), which "accepts" an existing share.
"""

from __future__ import annotations

import sys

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
    for name, cid in ids.items():
        if not cid:
            continue
        try:
            cal._svc().calendarList().insert(body={"id": cid, "selected": True}).execute()
            print(f"{name}: accepted ✅")
        except Exception as e:  # noqa: BLE001
            msg = str(e)
            if "409" in msg or "already" in msg.lower():
                print(f"{name}: already in list ✅")
            else:
                print(f"{name}: FAIL {msg[:150]}")

    # verify direct access now
    for name, cid in ids.items():
        try:
            info = cal._svc().calendars().get(calendarId=cid).execute()
            print(f"{name}: access OK '{info.get('summary')}'")
        except Exception as e:  # noqa: BLE001
            print(f"{name}: access FAIL {str(e)[:100]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
