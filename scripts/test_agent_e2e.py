"""E2E: real model + real tools + seeded DB — a full booking conversation."""

from __future__ import annotations

import asyncio
import os
import sys

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///./data/e2e_test.db")
os.environ.setdefault("SECRET_KEY", "e2e-test-key-0123456789abcdef-0123456789")
sys.path.insert(0, ".")


async def seed() -> None:
    from src.knowledge.db import init_db, seed_fake_data

    await init_db()
    await seed_fake_data()


async def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    from pathlib import Path

    db = Path("./data/e2e_test.db")
    if db.exists():
        db.unlink()
    await seed()

    from src.agent.core import AgentTurn, get_agent

    agent = get_agent()

    # --- Turn 1: price inquiry ---
    msgs: list[dict] = [{"role": "user", "content": "كم سعر تنظيف الأسنان عندكم؟"}]
    r1 = await agent.run(AgentTurn(messages=msgs))
    print("\n[T1] user: كم سعر تنظيف الأسنان عندكم؟")
    print(f"[T1] agent ({r1.stop_reason}, {r1.steps_used} steps, {r1.latency_s}s): {r1.reply[:200]}")
    msgs.append({"role": "user", "content": msgs[-1]["content"]})  # keep
    msgs.append({"role": "assistant", "content": r1.reply})

    # --- Turn 2: booking intent ---
    msgs.append({"role": "user", "content": "تمام، عايز أحجز مع د. أحمد بكره الساعة 10"})
    r2 = await agent.run(AgentTurn(messages=msgs))
    print("\n[T2] user: تمام، عايز أحجز مع د. أحمد بكره الساعة 10")
    print(f"[T2] agent ({r2.stop_reason}, {r2.steps_used} steps, tools={len(r2.tool_calls)}): {r2.reply[:250]}")
    msgs.append({"role": "assistant", "content": r2.reply})

    # --- Turn 3: contact info ---
    msgs.append({"role": "user", "content": "اسمي محمود عبد الله، إيميلي mahmoud@test.com ورقمي 01012345678"})
    r3 = await agent.run(AgentTurn(messages=msgs))
    print("\n[T3] user: بيانات الاتصال...")
    print(f"[T3] agent ({r3.stop_reason}, {r3.steps_used} steps, tools={len(r3.tool_calls)}): {r3.reply[:250]}")
    for tc in r3.tool_calls:
        print(f"[T3] tool: {tc['tool']} ok={tc['ok']}")

    # verdict
    created = any(tc["tool"] == "create_booking" and tc.get("ok") for tc in r3.tool_calls)
    print(f"\n{'='*60}")
    print(f"BOOKING CREATED VIA AGENT: {created}")
    print(f"total cost: ${r1.cost_usd + r2.cost_usd + r3.cost_usd:.6f}")
    return 0 if (r1.reply and r2.reply and r3.reply) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
