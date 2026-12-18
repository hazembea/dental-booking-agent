"""Verify calendar READ + WRITE access with a harmless test event, then delete it."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone

from google.oauth2 import service_account
from googleapiclient.discovery import build

from src.config import get_settings


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    s = get_settings()
    cal_id = s.google_calendar_id_clinic
    print(f"calendar: {cal_id[:24]}...")

    creds = service_account.Credentials.from_service_account_file(
        s.google_service_account_file, scopes=["https://www.googleapis.com/auth/calendar"]
    )
    svc = build("calendar", "v3", credentials=creds, cache_discovery=False)

    # 1) READ: direct access by calendar ID (calendarList may stay empty for SAs)
    try:
        cal = svc.calendars().get(calendarId=cal_id).execute()
        print(f"direct access: OK — calendar '{cal.get('summary')}' ({cal.get('timeZone')})")
    except Exception as e:
        print(f"direct access: FAILED — {str(e)[:200]}")
        print("=> التقويم غير مشترك أو المعرف خطأ")
        return 1

    # 2) READ: upcoming events
    now = datetime.now(timezone.utc).isoformat()
    try:
        evs = svc.events().list(calendarId=cal_id, timeMin=now, maxResults=5).execute()
        print(f"read events: {len(evs.get('items', []))}")
    except Exception as e:
        print(f"read events: FAILED — {str(e)[:200]}")
        return 1

    # 3) WRITE: create test event
    start = (datetime.now(timezone.utc) + timedelta(days=3)).replace(
        hour=8, minute=0, second=0, microsecond=0
    )
    end = start + timedelta(minutes=30)
    body = {
        "summary": "[TEST] اختبار الوكيل — سيُحذف تلقائياً",
        "description": "Test event created by booking agent smoke test.",
        "start": {"dateTime": start.isoformat(), "timeZone": s.timezone},
        "end": {"dateTime": end.isoformat(), "timeZone": s.timezone},
    }
    try:
        ev = svc.events().insert(calendarId=cal_id, body=body).execute()
        print(f"write: OK — created event {ev['id'][:12]}...")
    except Exception as e:
        print(f"write: FAILED — {str(e)[:200]}")
        print("=> الأذونات الحالية قراءة فقط. غيّرها إلى 'إجراء تغييرات على الأحداث'")
        return 2

    # 4) CLEANUP: delete the test event
    svc.events().delete(calendarId=cal_id, eventId=ev["id"]).execute()
    print("cleanup: test event deleted")
    print("\n✅ CALENDAR FULLY OPERATIONAL (read + write + delete)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
