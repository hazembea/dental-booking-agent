"""Direct SendGrid test — sends one real confirmation email to the verified sender."""

from __future__ import annotations

import sys
from datetime import datetime

from src.email_srv.sendgrid_client import send_confirmation


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ok, msg = send_confirmation(
        to_email="hazemalyassien06@gmail.com",
        client_name="وليد تجربة النظام",
        service_name="تنظيف وتلميع",
        slot_start=datetime(2026, 12, 19, 9, 0),
        booking_id="672567ae8cdf",
    )
    print(f"email ok: {ok} | {msg}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
