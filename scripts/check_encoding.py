"""Verify source files are valid UTF-8 without mojibake."""

from __future__ import annotations

import sys
from pathlib import Path

BAD = ("\u00c3" + "\u20ac", "\ufffd")  # mojibake marker for UTF-8 em dash


def main() -> int:
    bad: list[str] = []
    for f in sorted(Path("src").rglob("*.py")) + sorted(Path("scripts").rglob("*.py")):
        try:
            text = f.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            bad.append(f"{f} (invalid UTF-8)")
            continue
        if any(token in text for token in BAD):
            bad.append(f"{f} (mojibake)")
    if bad:
        print("ENCODING ISSUES:")
        for b in bad:
            print(" -", b)
        return 1
    print("all source files are clean UTF-8 (no mojibake)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
