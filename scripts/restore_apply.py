#!/usr/bin/env python3
"""Restore full apply_core_pin.py (core pin + minSdk 21 + crash report)."""
from __future__ import annotations
import re, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "apply_core_pin.py"
# Known-good full apply with core pin + minSdk 21 + models/ui/mapper
URL = (
    "https://raw.githubusercontent.com/SStudiozz/web-to-app-corepin/"
    "af4418609652a01bb7117ac932ba35f2bcc507fd/scripts/apply_core_pin.py"
)

EXTRA = r"""
def ensure_crash_in_app():
    src = ROOT / "shell/src/main/java-overrides/com/webtoapp/core/crash/CrashReportHandler.kt"
    if not src.exists():
        print("WARN crash handler missing for app mirror")
        return
    dst = ROOT / "app/src/main/java/com/webtoapp/core/crash/CrashReportHandler.kt"
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not dst.exists() or dst.read_text() != src.read_text():
        dst.write_text(src.read_text())
        print("mirrored CrashReportHandler into app")
    src2 = ROOT / "shell/src/main/java-overrides/com/webtoapp/core/corepin/CorePinNative.kt"
    if src2.exists():
        dst2 = ROOT / "app/src/main/java/com/webtoapp/core/corepin/CorePinNative.kt"
        dst2.parent.mkdir(parents=True, exist_ok=True)
        if not dst2.exists():
            dst2.write_text(src2.read_text())
            print("mirrored CorePinNative into app")


def patch_webview_renderer_crash():
    p = ROOT / "app/src/main/java/com/webtoapp/ui/shell/ShellWebViewCallbacks.kt"
    if not p.exists():
        print("WARN ShellWebViewCallbacks missing")
        return
    t = p.read_text()
    if "CrashReportHandler.reportWebViewRendererGone" in t:
        print("webview renderer already wired")
        return
    new_body = (
        "        override fun onRenderProcessGone(webView: WebView, didCrash: Boolean) {\n"
        "            AppLogger.w(\"ShellActivity\", \"Render process gone (crash=$didCrash)\")\n"
        "            try {\n"
        "                com.webtoapp.core.crash.CrashReportHandler.reportWebViewRendererGone(\n"
        "                    didCrash,\n"
        "                    \"WebView renderer process gone (GPU/GL/Chromium)\"\n"
        "                )\n"
        "            } catch (_: Throwable) {\n"
        "            }\n"
        "            updateError(null)\n"
        "            onWebViewRetired(webView)\n"
        "        }"
    )
    marker = "override fun onRenderProcessGone"
    idx = t.find(marker)
    if idx < 0:
        print("WARN onRenderProcessGone not found")
        return
    start = t.rfind("\n", 0, idx) + 1
    i = t.find("{", idx)
    if i < 0:
        print("WARN no brace")
        return
    depth = 1
    i += 1
    while i < len(t) and depth > 0:
        if t[i] == "{":
            depth += 1
        elif t[i] == "}":
            depth -= 1
        i += 1
    t = t[:start] + new_body + t[i:]
    p.write_text(t)
    print("webview renderer crash -> report.txt")
"""

def main() -> None:
    data = urllib.request.urlopen(URL, timeout=60).read().decode()
    t = data
    # Inject robust webview + app mirror if missing
    if "def ensure_crash_in_app" not in t:
        if "def force_ha(" in t:
            t = t.replace("def force_ha(", EXTRA + "\ndef force_ha(", 1)
        else:
            t = t.replace("def main():", EXTRA + "\ndef main():", 1)
    # Wire calls in main
    if "patch_webview_renderer_crash()" not in t:
        t = t.replace(
            "    patch_shell_crash_handler()\n",
            "    patch_shell_crash_handler()\n    ensure_crash_in_app()\n    patch_webview_renderer_crash()\n",
            1,
        )
    elif "ensure_crash_in_app()" not in t:
        t = t.replace(
            "    patch_shell_crash_handler()\n",
            "    patch_shell_crash_handler()\n    ensure_crash_in_app()\n",
            1,
        )
    if "com.webtoapp.core.corepin" not in t:
        t = t.replace(
            "-keep class com.webtoapp.core.crash.** { *; }\n",
            "-keep class com.webtoapp.core.crash.** { *; }\n"
            "-keep class com.webtoapp.core.corepin.** { *; }\n"
            "-keepclasseswithmembernames class * { native <methods>; }\n",
        )
    OUT.write_text(t)
    text = OUT.read_text()
    assert "patch_minsdk" in text, "missing minSdk patch"
    assert "enableCorePinning" in text, "missing core pin"
    assert "patch_shell_crash_handler" in text, "missing crash handler"
    assert "patch_webview_renderer_crash" in text, "missing webview crash"
    print("wrote", OUT, "bytes", OUT.stat().st_size)
    print("OK full apply: core-pin + minSdk21 + crash")

if __name__ == "__main__":
    main()
