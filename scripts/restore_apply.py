#!/usr/bin/env python3
"""Restore apply_core_pin.py from base64 sidecar if present, else keep as-is."""
from pathlib import Path
import base64
HERE = Path(__file__).resolve().parent
OUT = HERE / "apply_core_pin.py"
B64 = HERE / "apply_core_pin.py.b64"
if B64.exists():
    OUT.write_bytes(base64.b64decode(B64.read_text().encode()))
    print("decoded", OUT, "bytes", OUT.stat().st_size)
else:
    print("using existing", OUT, "bytes", OUT.stat().st_size if OUT.exists() else 0)
t = OUT.read_text()
assert "patch_webview_renderer_crash" in t
assert "reportWebViewRendererGone" in t
print("apply script ok")
