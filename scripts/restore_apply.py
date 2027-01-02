#!/usr/bin/env python3
"""Download last known-good apply_core_pin.py and inject WebView renderer crash hook."""
from __future__ import annotations
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "apply_core_pin.py"
URL = (
    "https://raw.githubusercontent.com/SStudiozz/web-to-app-corepin/"
    "af4418609652a01bb7117ac932ba35f2bcc507fd/scripts/apply_core_pin.py"
)

FN = r'''
def patch_webview_renderer_crash():
    p = ROOT / "app/src/main/java/com/webtoapp/ui/shell/ShellWebViewCallbacks.kt"
    if not p.exists():
        print("WARN ShellWebViewCallbacks missing")
        return
    t = p.read_text()
    if "CrashReportHandler.reportWebViewRendererGone" in t:
        print("webview renderer already wired")
        return
    old = """        override fun onRenderProcessGone(webView: WebView, didCrash: Boolean) {
            AppLogger.w("ShellActivity", "Render process gone (crash=$didCrash)")
            updateError(null)
            onWebViewRetired(webView)
        }"""
    new = """        override fun onRenderProcessGone(webView: WebView, didCrash: Boolean) {
            AppLogger.w("ShellActivity", "Render process gone (crash=$didCrash)")
            try {
                com.webtoapp.core.crash.CrashReportHandler.reportWebViewRendererGone(
                    didCrash,
                    "WebView renderer process gone (GPU/GL/Chromium)"
                )
            } catch (_: Throwable) {
            }
            updateError(null)
            onWebViewRetired(webView)
        }"""
    if old not in t:
        print("WARN onRenderProcessGone not found")
        return
    p.write_text(t.replace(old, new, 1))
    print("webview renderer crash -> report.txt")
'''

def main() -> None:
    data = urllib.request.urlopen(URL, timeout=60).read().decode()
    t = data
    if "patch_webview_renderer_crash" not in t:
        t = t.replace("def force_ha(manifest: Path):", FN + "\ndef force_ha(manifest: Path):", 1)
    if "patch_webview_renderer_crash()" not in t:
        t = t.replace(
            "    patch_shell_crash_handler()\n",
            "    patch_shell_crash_handler()\n    patch_webview_renderer_crash()\n",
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
    print("wrote", OUT, "bytes", OUT.stat().st_size)

if __name__ == "__main__":
    main()
