#!/usr/bin/env python3
"""Restore apply_core_pin.py from apNN.b64 parts only."""
from pathlib import Path
import base64, ast, re
HERE = Path(__file__).resolve().parent
OUT = HERE / "apply_core_pin.py"
parts = sorted(
    p for p in HERE.glob("ap*.b64")
    if re.fullmatch(r"ap\d+\.b64", p.name)
)
if not parts:
    raise SystemExit("no apNN.b64 found")
b64 = "".join(p.read_text().strip() for p in parts)
data = base64.b64decode(b64.encode())
OUT.write_bytes(data)
ast.parse(data.decode())
t = data.decode()
assert "patch_webview_renderer_crash" in t
assert "reportWebViewRendererGone" in t
print("decoded from", len(parts), "parts ->", OUT, "bytes", len(data))
print("apply script ok")
