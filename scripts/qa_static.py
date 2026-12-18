"""QA Level 0 — static checks: compile, lint, secret scan, gitignore."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SECRET_PATTERNS = [
    (r"nvapi-[A-Za-z0-9_\-]{20,}", "NVIDIA key"),
    (r"SG\.[A-Za-z0-9_\-]{20,}", "SendGrid key"),
    (r"\b\d{8,10}:AA[A-Za-z0-9_\-]{30,}", "Telegram bot token"),
    ("-----BEGIN " + "PRIVATE KEY-----", "PEM private key"),
]

SKIP_DIRS = {".venv", "__pycache__", "node_modules", ".pytest_cache", ".ruff_cache", ".git", "secrets", "data", "scripts"}


def run(cmd: list[str], name: str) -> bool:
    try:
        r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=300)  # noqa: S603 — fixed args
        ok = r.returncode == 0
        print(f"[{'PASS' if ok else 'FAIL'}] {name}")
        if not ok:
            print((r.stdout + r.stderr)[-800:])
        return ok
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] {name}: {e}")
        return False


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    results: list[bool] = []

    # 1) compileall
    results.append(run([sys.executable, "-m", "compileall", "src", "-q"], "compileall src"))

    # 2) ruff
    results.append(run([sys.executable, "-m", "ruff", "check", "src", "scripts", "tests"], "ruff lint"))

    # 3) secret scan (tracked file types only)
    leaks = 0
    scan_exts = {".py", ".md", ".toml", ".yml", ".yaml", ".json", ".txt", ".cfg", ".ini"}
    for f in ROOT.rglob("*"):
        if not f.is_file() or f.suffix.lower() not in scan_exts:
            continue
        if any(part in SKIP_DIRS for part in f.parts):
            continue
        try:
            text = f.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for pat, label in SECRET_PATTERNS:
            if re.search(pat, text):
                print(f"[FAIL] secret leak ({label}) in {f.relative_to(ROOT)}")
                leaks += 1
    results.append(leaks == 0)
    print(f"[{'PASS' if leaks == 0 else 'FAIL'}] secret scan ({leaks} leaks)")

    # 4) gitignore protection
    ignored = subprocess.run(  # noqa: S603, S607 - fixed args, no untrusted input
        ["git", "check-ignore", ".env", "secrets/google-sa.json"],
        cwd=ROOT, capture_output=True, text=True,
    )
    ok = ignored.returncode == 0
    results.append(ok)
    print(f"[{'PASS' if ok else 'FAIL'}] .env + secrets git-ignored")

    passed = sum(results)
    print(f"\nSTATIC LEVEL: {passed}/{len(results)} passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
