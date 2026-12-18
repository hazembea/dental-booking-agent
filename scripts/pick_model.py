"""Compare candidate models: basic chat + tool-call + Arabic reply. Never prints the key."""

from __future__ import annotations

import sys

import httpx

CANDIDATES = [
    "nvidia/nemotron-3.5-bolt-e4b",
    "z-ai/glm-5.3-flash",
    "nvidia/nemotron-3.5-lightning-30b-a3b",
]

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "search_services",
            "description": "بحث في خدمات العيادة والأسعار",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "كلمة البحث"}},
                "required": [],
                "additionalProperties": False,
            },
        },
    }
]

SYSTEM = "أنت مساعد حجز مواعيد لعيادة أسنان. أجب بالعربية بجملة قصيرة."
USER = "كم سعر التنظيف؟"


def main() -> int:
    # Windows console: force UTF-8 so Arabic replies print
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    key = sys.argv[1]
    client = httpx.Client(
        base_url="https://integrate.api.nvidia.com/v1",
        headers={"Authorization": f"Bearer {key}"},
        timeout=90,
    )
    results = {}
    for model in CANDIDATES:
        print(f"\n=== {model} ===")
        # 1) plain chat with Arabic
        try:
            r = client.post(
                "/chat/completions",
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": SYSTEM},
                        {"role": "user", "content": USER},
                    ],
                    "temperature": 0.2,
                    "max_tokens": 200,
                },
            )
            if r.status_code != 200:
                print(f"  chat: HTTP {r.status_code}: {r.text[:120]}")
                results[model] = {"chat": False, "tools": False}
                continue
            try:
                content = r.json()["choices"][0]["message"].get("content", "") or ""
            except (KeyError, IndexError, TypeError):
                print(f"  chat: unexpected shape: {r.text[:200]}")
                results[model] = {"chat": False, "tools": False}
                continue
            print(f"  chat ok: {content[:100]!r}")
            arabic_ok = any("\u0600" <= ch <= "\u06FF" for ch in content)
            print(f"  arabic: {arabic_ok}")
        except Exception as e:
            print(f"  chat ERROR: {e}")
            results[model] = {"chat": False, "tools": False}
            continue

        # 2) tool calling
        try:
            r = client.post(
                "/chat/completions",
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": SYSTEM + " استخدم الأدوات للأسعار."},
                        {"role": "user", "content": USER},
                    ],
                    "tools": TOOLS,
                    "tool_choice": "auto",
                    "temperature": 0.2,
                    "max_tokens": 300,
                },
            )
            if r.status_code != 200:
                print(f"  tools: HTTP {r.status_code}: {r.text[:120]}")
                results[model] = {"chat": True, "tools": False, "arabic": arabic_ok}
                continue
            msg = r.json()["choices"][0]["message"]
            tcs = msg.get("tool_calls") or []
            if tcs:
                fn = tcs[0]["function"]
                print(f"  tools ok: called {fn['name']} args={fn['arguments'][:80]}")
                results[model] = {"chat": True, "tools": True, "arabic": arabic_ok}
            else:
                print("  tools: no tool_call (content only)")
                results[model] = {"chat": True, "tools": False, "arabic": arabic_ok}
        except Exception as e:
            print(f"  tools ERROR: {e}")
            results[model] = {"chat": True, "tools": False, "arabic": arabic_ok}

    print("\n=== SUMMARY ===")
    for m, r in results.items():
        print(f"  {m}: {r}")
    # pick
    for m in CANDIDATES:
        r = results.get(m, {})
        if r.get("chat") and r.get("tools") and r.get("arabic"):
            print(f"\nRECOMMENDED: {m}")
            return 0
    print("\nNO model passed all checks — review manually")
    return 1


if __name__ == "__main__":
    sys.exit(main())
