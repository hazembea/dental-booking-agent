"""Strip a UTF-8 BOM from a source file (PowerShell's Set-Content adds one)."""

from __future__ import annotations

import sys
from pathlib import Path

path = Path(sys.argv[1])
raw = path.read_bytes()
if raw.startswith(b"\xef\xbb\xbf"):
    path.write_bytes(raw[3:].replace(b"\r\n", b"\n"))
    print(f"BOM stripped: {path}")
else:
    print(f"no BOM: {path}")
