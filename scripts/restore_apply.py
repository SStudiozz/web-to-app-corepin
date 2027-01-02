#!/usr/bin/env python3
"""Download last known-good apply_core_pin.py and inject robust WebView renderer crash hook."""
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
    """Log WebView/GPU renderer death to report.txt — robust match on any body."""
    import re as _re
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
    # Match any onRenderProcessGone override regardless of body whitespace
    pat = _re.compile(
        r"        override fun onRenderProcessGone\\s*\\(\\s*webView:\\s*WebView\\s*,\\s*didCrash:\\s*Boolean\\s*\\)\\s*\\{.*?^\\s*\\}",
        _re.M | _re.S,
    )
    m = pat.search(t)
    if not m:
        # last-resort: inject before the closing of the object if method missing
        if "onRenderProcessGone" not in t:
            anchor = "    }\\n}"
            if anchor in t:
                t = t.replace(anchor, new_body + "\\n    }\\n}", 1)
                p.write_text(t)
                print("webview renderer crash injected (method was missing)")
                return
        print("WARN onRenderProcessGone not found")
        return
    t = pat.sub(new_body, t, count=1)
    p.write_text(t)
    print("webview renderer crash -> report.txt")
'''

def main() -> None:
    data = urllib.request.urlopen(URL, timeout=60).read().decode()
    t = data
    # Always replace or inject the robust version of the function
    if "def patch_webview_renderer_crash" in t:
        t = __import__("re").sub(
            r"\\ndef patch_webview_renderer_crash\\(\\):.*?(?=\\ndef |\\nif __name__|\\Z)",
            "\\n" + FN.strip() + "\\n\\n",
            t,
            count=1,
            flags=__import__("re").S,
        )
    else:
        t = t.replace("def force_ha(manifest: Path):", FN + "\\ndef force_ha(manifest: Path):", 1)
    if "patch_webview_renderer_crash()" not in t:
        t = t.replace(
            "    patch_shell_crash_handler()\\n",
            "    patch_shell_crash_handler()\\n    patch_webview_renderer_crash()\\n",
            1,
        )
    if "com.webtoapp.core.corepin" not in t:
        t = t.replace(
            "-keep class com.webtoapp.core.crash.** { *; }\\n",
            "-keep class com.webtoapp.core.crash.** { *; }\\n"
            "-keep class com.webtoapp.core.corepin.** { *; }\\n"
            "-keepclasseswithmembernames class * { native <methods>; }\\n",
        )
    OUT.write_text(t)
    print("wrote", OUT, "bytes", OUT.stat().st_size)

if __name__ == "__main__":
    main()
