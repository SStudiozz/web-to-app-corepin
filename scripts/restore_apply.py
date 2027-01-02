#!/usr/bin/env python3
"""Restore apply_core_pin.py from apXX.b64 parts."""
from pathlib import Path
import base64, ast
HERE = Path(__file__).resolve().parent
OUT = HERE / "apply_core_pin.py"
parts = sorted(HERE.glob("ap*.b64"))
if not parts:
    raise SystemExit("no ap*.b64 found")
b64 = "".join(p.read_text().strip() for p in parts)
data = base64.b64decode(b64.encode())
OUT.write_bytes(data)
ast.parse(data.decode())
t = data.decode()
assert "patch_webview_renderer_crash" in t
assert "reportWebViewRendererGone" in t
print("decoded from", len(parts), "parts ->", OUT, "bytes", len(data))
print("apply script ok")
