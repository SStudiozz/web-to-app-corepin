#!/usr/bin/env python3
"""Restore apply_core_pin.py from base64 parts or single sidecar."""
from pathlib import Path
import base64
HERE = Path(__file__).resolve().parent
OUT = HERE / "apply_core_pin.py"
parts = sorted(HERE.glob("apply_part_*.b64"))
if parts:
    b64 = "".join(p.read_text().strip() for p in parts)
    OUT.write_bytes(base64.b64decode(b64.encode()))
    print("decoded from", len(parts), "parts ->", OUT, "bytes", OUT.stat().st_size)
elif (HERE / "apply_core_pin.py.b64").exists():
    OUT.write_bytes(base64.b64decode((HERE / "apply_core_pin.py.b64").read_text().encode()))
    print("decoded sidecar ->", OUT, "bytes", OUT.stat().st_size)
else:
    print("using existing", OUT)
t = OUT.read_text()
assert "patch_webview_renderer_crash" in t
assert "reportWebViewRendererGone" in t
print("apply script ok")
