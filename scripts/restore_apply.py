#!/usr/bin/env python3
"""Restore full apply_core_pin.py (core pin + minSdk 21 + crash report + toggle)."""
from __future__ import annotations
import re, urllib.request, base64
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "apply_core_pin.py"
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


def patch_webview_manager_crash():
    p = ROOT / "app/src/main/java/com/webtoapp/core/webview/WebViewManager.kt"
    if not p.exists():
        print("WARN WebViewManager missing")
        return
    t = p.read_text()
    if "reportWebViewRendererGone" in t:
        print("WebViewManager crash report already wired")
        return
    needle = "                    callbacks.onRenderProcessGone(view, didCrash)"
    if needle not in t:
        print("WARN WebViewManager call site missing")
        return
    inject = (
        "                    try {\n"
        "                        com.webtoapp.core.crash.CrashReportHandler.reportWebViewRendererGone(\n"
        "                            didCrash,\n"
        "                            \"WebViewManager onRenderProcessGone\"\n"
        "                        )\n"
        "                    } catch (_: Throwable) {\n"
        "                    }\n"
        "                    callbacks.onRenderProcessGone(view, didCrash)"
    )
    p.write_text(t.replace(needle, inject, 1))
    print("WebViewManager crash report wired")


def patch_crash_reporting_config():
    p = ROOT / "app/src/main/java/com/webtoapp/data/model/WebApp.kt"
    t = p.read_text()
    if "enableCrashReporting" not in t:
        if "enableCorePinning" in t:
            t = t.replace(
                "val enableCorePinning: Boolean = true,",
                "val enableCorePinning: Boolean = true,\n"
                "    val enableCrashReporting: Boolean = true,",
                1,
            )
        else:
            needle = (
                "    val enableNativeBridge: Boolean = true,\n"
                "    val nativeBridgeCapabilities: NativeBridgeCapabilities = NativeBridgeCapabilities(),"
            )
            if needle not in t:
                raise SystemExit("enableNativeBridge site missing for crash toggle")
            t = t.replace(needle, needle + "\n\n    val enableCrashReporting: Boolean = true,", 1)
        p.write_text(t)
        print("models enableCrashReporting")
    else:
        print("models enableCrashReporting already present")

    ui = ROOT / "app/src/main/java/com/webtoapp/ui/screens/CreateAppWebViewCards.kt"
    if ui.exists():
        ut = ui.read_text()
        if "enableCrashReporting" not in ut:
            idx = ut.find("Performance core pin")
            marker = "onCheckedChange = { onConfigChange(config.copy(enableCorePinning = it)) }"
            if idx > 0 and marker in ut:
                end = ut.find(")\n", ut.find(marker, idx))
                if end > 0:
                    row = (
                        "\n                            WtaToggleRow(\n"
                        "                                title = \"Crash report logger\",\n"
                        "                                checked = config.enableCrashReporting,\n"
                        "                                onCheckedChange = { onConfigChange(config.copy(enableCrashReporting = it)) }\n"
                        "                            )"
                    )
                    ut = ut[: end + 1] + row + ut[end + 1 :]
                    ui.write_text(ut)
                    print("UI crash report toggle")
                else:
                    print("WARN UI insert end not found")
            else:
                print("WARN UI core pin section missing")
        else:
            print("UI enableCrashReporting already present")

    sw = ROOT / "app/src/main/java/com/webtoapp/ui/shell/ShellWebViewConfig.kt"
    if sw.exists():
        st = sw.read_text()
        if "CrashReportHandler.setEnabled" not in st:
            needle = "fun buildWebViewConfig(config: ShellConfig): WebViewConfig {"
            if needle in st:
                insert = (
                    needle + "\n"
                    "    try {\n"
                    "        val cr = runCatching {\n"
                    "            val f = config.webViewConfig.javaClass.getDeclaredField(\"enableCrashReporting\")\n"
                    "            f.isAccessible = true\n"
                    "            f.get(config.webViewConfig) as? Boolean\n"
                    "        }.getOrNull() ?: true\n"
                    "        com.webtoapp.core.crash.CrashReportHandler.setEnabled(cr)\n"
                    "    } catch (_: Throwable) {\n"
                    "    }\n"
                )
                st = st.replace(needle, insert, 1)
                sw.write_text(st)
                print("shell ShellWebViewConfig crash toggle apply")
            else:
                print("WARN buildWebViewConfig missing")
        else:
            print("shell crash toggle already wired")
"""

def main() -> None:
    # Prefer reconstructed CrashReportHandler from crNN.b64 (enabled gate + setEnabled)
    cr_parts = sorted(HERE.glob("cr[0-9][0-9].b64"))
    if cr_parts:
        raw = "".join(p.read_text().strip() for p in cr_parts)
        data = base64.b64decode(raw)
        dest = HERE.parent / "patch_files/shell/src/main/java-overrides/com/webtoapp/core/crash/CrashReportHandler.kt"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        assert b"setEnabled" in data and b"if (!enabled) return" in data
        print("reconstructed CrashReportHandler from", len(cr_parts), "parts", dest.stat().st_size)

    data = urllib.request.urlopen(URL, timeout=60).read().decode()
    t = data
    if "def ensure_crash_in_app" not in t:
        if "def force_ha(" in t:
            t = t.replace("def force_ha(", EXTRA + "\ndef force_ha(", 1)
        else:
            t = t.replace("def main():", EXTRA + "\ndef main():", 1)
    for call in (
        "ensure_crash_in_app()",
        "patch_webview_renderer_crash()",
        "patch_webview_manager_crash()",
        "patch_crash_reporting_config()",
    ):
        if call not in t.split("def main")[-1]:
            t = t.replace(
                "    patch_shell_crash_handler()\n",
                "    patch_shell_crash_handler()\n    " + call + "\n",
                1,
            )
    while "    patch_shell_crash_handler()\n    patch_shell_crash_handler()\n" in t:
        t = t.replace(
            "    patch_shell_crash_handler()\n    patch_shell_crash_handler()\n",
            "    patch_shell_crash_handler()\n",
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
    assert "patch_webview_manager_crash" in text, "missing manager crash"
    assert "patch_crash_reporting_config" in text, "missing crash config toggle"
    print("wrote", OUT, "bytes", OUT.stat().st_size)
    print("OK full apply: core-pin + minSdk21 + crash + toggle")

if __name__ == "__main__":
    main()
