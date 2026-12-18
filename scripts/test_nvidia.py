"""Live smoke test — real NVIDIA endpoint through our gateway. Never prints the key."""

from __future__ import annotations

import asyncio
import sys

sys.path.insert(0, ".")


async def main() -> int:
    from src.config import get_settings
    from src.llm.gateway import LLMError, get_gateway

    s = get_settings()
    print(f"model: {s.llm_model}")
    print(f"key loaded: {'yes' if s.llm_api_key.startswith('nvapi-') else 'NO'}")

    gw = get_gateway()
    try:
        r = await gw.chat(
            [
                {"role": "system", "content": "أنت مساعد مختصر. أجب بجملة واحدة."},
                {"role": "user", "content": "قل أهلاً بالعالم بالعربية"},
            ],
            temperature=0.1,
            max_tokens=100,
        )
        print("status: OK")
        print(f"reply: {r.content[:120]}")
        print(f"model: {r.model} | in={r.input_tokens} out={r.output_tokens} tok | cost=${r.cost_usd:.6f} | {r.latency_s}s")
        return 0
    except LLMError as e:
        print(f"status: FAILED code={e.code} retryable={e.retryable}")
        print(f"message: {e.message}")
        return 1
    finally:
        await gw.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
