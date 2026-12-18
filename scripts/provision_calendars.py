"""Create per-doctor/manager calendars owned by the service account.

Why: UI-sharing a secondary calendar to a service account does not grant
reliable Calendar API access (calendars.get returns 404 indefinitely).
A calendar created by the service account is immediately accessible.
The human owner is added via ACL so it is visible in their Google Calendar UI.

Usage:
  python scripts/provision_calendars.py --only sara
  python scripts/provision_calendars.py            # all three
"""

from __future__ import annotations

import argparse
import sys

from src.calendar_int.google_calendar import get_calendar_client

OWNER_EMAIL = "hazemalyassien06@gmail.com"
CALENDARS = {
    "ahmed": "د. أحمد سمير",
    "sara": "د. سارة محمود",
    "khaled": "د. خالد عادل",
    "manager": "مدير العيادة - كل الدكاترة",
}


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=list(CALENDARS))
    ap.add_argument("--share-owner", action="store_true", help="grant OWNER_EMAIL owner ACL")
    args = ap.parse_args()

    svc = get_calendar_client()._svc()
    for key, name in CALENDARS.items():
        if args.only and key != args.only:
            continue
        cal = svc.calendars().insert(body={"summary": name, "timeZone": "Africa/Cairo"}).execute()
        cid = cal["id"]
        print(f"{key}: {cid} ({name})")
        if args.share_owner:
            svc.acl().insert(
                calendarId=cid,
                body={
                    "role": "owner",
                    "scope": {"type": "user", "value": OWNER_EMAIL},
                },
            ).execute()
            print(f"  shared owner -> {OWNER_EMAIL}")
        # verify immediately
        got = svc.calendars().get(calendarId=cid).execute()
        print(f"  verify: OK {got.get('summary')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
