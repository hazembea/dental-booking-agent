"""Backfill FAQ rows added after the local DB was first seeded.

Idempotent: inserts only if a FAQ with the same question does not exist.
"""

from __future__ import annotations

import asyncio
import sys

from sqlalchemy import select

from src.knowledge.db import get_session_factory, init_db
from src.knowledge.models import FAQ

MISSING = [
    FAQ(
        question_ar="عندي ألم في السنان ماذا أفعل؟",
        answer_ar=(
            "اشطف بماء فاتر ملح، وخذ مسكنًا عامًا حسب العبوة (باراسيتامول)، "
            "وتجنب المشروبات ساخنة أو مثلجة. لا تضع أي دواء مباشرة على اللثة. "
            "احجز كشف عاجل إذا استمر الألم أكثر من يوم أو ظهر تورم."
        ),
        category="emergency",
    ),
    FAQ(
        question_ar="ظهر تورم في خدي من داخل، ماذا أفعل؟",
        answer_ar=(
            "التورم في الخد أو اللثة قد يكون خراجًا. لا تنتظر: اتصل بالعيادة أو اذهب لطوارئ "
            "الأسنان اليوم. إذا صاحب التورم صعوبة في البلع أو التنفس → تواصل معنا فورًا كطوارئ."
        ),
        category="emergency",
    ),
]


async def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    await init_db()
    factory = get_session_factory()
    async with factory() as session:
        existing = set((await session.execute(select(FAQ.question_ar))).scalars().all())
        added = 0
        for faq in MISSING:
            if faq.question_ar not in existing:
                session.add(faq)
                added += 1
        await session.commit()
    print(f"added {added} FAQ rows")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
