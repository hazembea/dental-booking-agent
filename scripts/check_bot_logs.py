"""Check the bot logs for conflicts/errors — one clean command."""

from __future__ import annotations

import sys
from pathlib import Path

LOGS = Path("logs")
BAD = ("Conflict", "Traceback", "error")


def main() -> int:
    logs = {
        "client.out": LOGS / "client.out.log",
        "client.err": LOGS / "client.err.log",
        "secretary.out": LOGS / "secretary.out.log",
        "secretary.err": LOGS / "secretary.err.log",
    }
    issues = 0
    for name, path in logs.items():
        if not path.exists():
            print(f"{name}: (missing)")
            continue
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        problems = [ln for ln in lines if any(tok in ln for tok in BAD)]
        issues += len(problems)
        tail = lines[-3:] if lines else ["(empty)"]
        print(f"--- {name} ({len(lines)} lines, {len(problems)} problems) ---")
        for ln in tail:
            print("   ", ln)
    print()
    print(
        "CLEAN — no conflicts, no tracebacks"
        if issues == 0
        else f"ISSUES: {problems if issues else 0}"
    )
    return 0 if issues == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
