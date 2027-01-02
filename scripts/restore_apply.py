#!/usr/bin/env python3
"""Keep in-repo apply_core_pin.py (no remote overwrite)."""
from pathlib import Path
HERE = Path(__file__).resolve().parent
OUT = HERE / "apply_core_pin.py"
if not OUT.exists():
    raise SystemExit(f"missing {OUT}")
print("using in-repo", OUT, "bytes", OUT.stat().st_size)
t = OUT.read_text()
assert "patch_webview_renderer_crash" in t
assert "reportWebViewRendererGone" in t
print("apply script ok")
