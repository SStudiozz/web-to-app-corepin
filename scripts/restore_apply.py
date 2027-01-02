#!/usr/bin/env python3
"""Restore apply_core_pin.py from base64 parts."""
from pathlib import Path
import base64, ast
HERE = Path(__file__).resolve().parent
OUT = HERE / "apply_core_pin.py"
parts = sorted(HERE.glob("apply_part_*.b64"))
if not parts:
    raise SystemExit("no apply_part_*.b64 found")
b64 = "".join(p.read_text().strip() for p in parts)
data = base64.b64decode(b64.encode())
OUT.write_bytes(data)
ast.parse(data.decode())
t = data.decode()
assert "patch_webview_renderer_crash" in t
assert "reportWebViewRendererGone" in t
print("decoded from", len(parts), "parts ->", OUT, "bytes", OUT.stat().st_size)
print("apply script ok")
