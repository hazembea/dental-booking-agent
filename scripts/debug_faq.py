import asyncio

from sqlalchemy import select

from src.agent.tools.clinic_tools import _match_score
from src.knowledge.db import get_session_factory, init_db
from src.knowledge.models import FAQ


async def f():
    await init_db()
    factory = get_session_factory()
    async with factory() as s:
        rows = (await s.execute(select(FAQ))).scalars().all()
    for r in rows:
        print(
            round(_match_score("عندي ألم في سن ماذا أفعل", r.question_ar, r.answer_ar), 2),
            r.question_ar[:70],
        )


asyncio.run(f())
