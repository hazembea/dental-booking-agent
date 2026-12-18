"""Fetch chat IDs that /start-ed the secretary bot (and client bot). No tokens printed."""

from __future__ import annotations

import sys

import httpx

from src.config import get_settings


def fetch(label: str, token: str) -> None:
    try:
        r = httpx.get(f"https://api.telegram.org/bot{token}/getUpdates", timeout=15)
        data = r.json()
    except Exception as e:
        print(f"{label}: HTTP error {e}")
        return
    upd = data.get("result", [])
    seen: set[int] = set()
    print(f"{label}: {len(upd)} updates")
    for u in upd:
        msg = u.get("message") or u.get("edited_message") or {}
        ch = msg.get("chat") or {}
        cid = ch.get("id")
        if cid and cid not in seen:
            seen.add(cid)
            name = ch.get("first_name") or ch.get("title") or "?"
            print(f"  chat_id={cid} type={ch.get('type')} name={name}")
    if not seen:
        print("  (لا تحديثات — افتح البوت واضغط Start ثم أعد المحاولة بعد 5 ثوانٍ)")


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    s = get_settings()
    fetch("secretary-bot", s.secretary_bot_token)
    fetch("client-bot", s.client_bot_token)
    return 0


if __name__ == "__main__":
    sys.exit(main())
