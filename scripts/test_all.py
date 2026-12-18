"""Verify Telegram bots + SendGrid sender/key. Prints bot names + sender status only."""

from __future__ import annotations

import sys

import httpx

from src.config import get_settings


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    s = get_settings()

    # 1) Telegram: both bots alive?
    for label, token in [("client", s.client_bot_token), ("secretary", s.secretary_bot_token)]:
        try:
            r = httpx.get(f"https://api.telegram.org/bot{token}/getMe", timeout=15)
            if r.status_code == 200:
                me = r.json()["result"]
                print(f"telegram/{label}: OK @{me['username']} (id={me['id']})")
            else:
                print(f"telegram/{label}: HTTP {r.status_code} {r.text[:120]}")
        except Exception as e:
            print(f"telegram/{label}: ERROR {e}")

    # 2) SendGrid: key valid + which senders are verified?
    try:
        r = httpx.get(
            "https://api.sendgrid.com/v3/verified_senders",
            headers={"Authorization": f"Bearer {s.sendgrid_api_key}"},
            timeout=15,
        )
        if r.status_code == 200:
            senders = r.json().get("results", [])
            print(f"sendgrid key: OK — verified senders: {len(senders)}")
            for snd in senders:
                print(f"  - {snd.get('from_email')} (verified={snd.get('verified')})")
        else:
            print(f"sendgrid key: HTTP {r.status_code} {r.text[:150]}")
    except Exception as e:
        print(f"sendgrid: ERROR {e}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
