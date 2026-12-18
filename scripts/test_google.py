"""Verify Google Service Account + Calendar API access. Prints only non-secret IDs."""

from __future__ import annotations

import sys

from google.oauth2 import service_account
from googleapiclient.discovery import build


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    creds = service_account.Credentials.from_service_account_file(
        "secrets/google-sa.json", scopes=["https://www.googleapis.com/auth/calendar"]
    )
    try:
        svc = build("calendar", "v3", credentials=creds, cache_discovery=False)
        cl = svc.calendarList().list().execute()
        items = cl.get("items", [])
        print("GOOGLE CALENDAR API: OK")
        print(f"calendars shared with this SA: {len(items)}")
        for c in items:
            print(f"  - {c['id']} ({c.get('summary', '?')}) role={c.get('accessRole')}")
        if not items:
            print("\n=> لم تشارك أي تقويم مع الحساب بعد.")
            print("   شارك تقويمك مع هذا الإيميل (من client_email في JSON):")
            print(f"   {creds.service_account_email}")
        return 0
    except Exception as e:
        print(f"GOOGLE ERROR: {type(e).__name__}: {str(e)[:250]}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
