#!/usr/bin/env python3
"""Restore full apply (core pin + minSdk 21 + crash + toggle)."""
from __future__ import annotations
import base64, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "apply_core_pin.py"
URL = (
    "https://raw.githubusercontent.com/SStudiozz/web-to-app-corepin/"
    "af4418609652a01bb7117ac932ba35f2bcc507fd/scripts/apply_core_pin.py"
)

EXTRA = r'''
def ensure_crash_in_app():
    src = ROOT / "shell/src/main/java-overrides/com/webtoapp/core/crash/CrashReportHandler.kt"
    if not src.exists():
        return
    dst = ROOT / "app/src/main/java/com/webtoapp/core/crash/CrashReportHandler.kt"
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not dst.exists() or dst.read_text() != src.read_text():
        dst.write_text(src.read_text())
        print("mirrored CrashReportHandler into app")

def patch_webview_renderer_crash():
    p = ROOT / "app/src/main/java/com/webtoapp/ui/shell/ShellWebViewCallbacks.kt"
    if not p.exists():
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
        return
    depth = 1
    i += 1
    while i < len(t) and depth > 0:
        if t[i] == "{": depth += 1
        elif t[i] == "}": depth -= 1
        i += 1
    p.write_text(t[:start] + new_body + t[i:])
    print("webview renderer crash -> report.txt")

def patch_webview_manager_crash():
    p = ROOT / "app/src/main/java/com/webtoapp/core/webview/WebViewManager.kt"
    if not p.exists():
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

def patch_crash_handler_enabled():
    for rel in (
        "shell/src/main/java-overrides/com/webtoapp/core/crash/CrashReportHandler.kt",
        "app/src/main/java/com/webtoapp/core/crash/CrashReportHandler.kt",
    ):
        p = ROOT / rel
        if not p.exists():
            continue
        t = p.read_text()
        if "fun setEnabled" in t and "if (!enabled) return" in t:
            print("enabled gate ok", rel)
            continue
        if "var enabled" not in t:
            t = t.replace(
                "    @Volatile private var installed = false\n",
                "    @Volatile var enabled: Boolean = true\n\n    @Volatile private var installed = false\n",
                1,
            )
        if "fun setEnabled" not in t:
            t = t.replace(
                "    fun install(context: Context?) {",
                "    fun setEnabled(value: Boolean) {\n"
                "        enabled = value\n"
                "        if (!value) Log.i(TAG, \"crash reporting disabled by config\")\n"
                "    }\n\n    fun install(context: Context?) {",
                1,
            )
        if "if (!enabled) return" not in t:
            t = t.replace(
                "    private fun writeAll(context: Context, body: String) {\n"
                "        if (!wroteOnce.compareAndSet(false, true)) {",
                "    private fun writeAll(context: Context, body: String) {\n"
                "        if (!enabled) return\n"
                "        if (!wroteOnce.compareAndSet(false, true)) {",
                1,
            )
        p.write_text(t)
        print("enabled gate patched", rel)

def patch_crash_reporting_config():
    p = ROOT / "app/src/main/java/com/webtoapp/data/model/WebApp.kt"
    t = p.read_text()
    if "enableCrashReporting" not in t:
        if "enableCorePinning" in t:
            t = t.replace(
                "val enableCorePinning: Boolean = true,",
                "val enableCorePinning: Boolean = true,\n    val enableCrashReporting: Boolean = true,",
                1,
            )
        else:
            needle = "    val enableNativeBridge: Boolean = true,\n    val nativeBridgeCapabilities: NativeBridgeCapabilities = NativeBridgeCapabilities(),"
            if needle not in t:
                raise SystemExit("enableNativeBridge site missing")
            t = t.replace(needle, needle + "\n\n    val enableCrashReporting: Boolean = true,", 1)
        p.write_text(t)
        print("models enableCrashReporting")
    ui = ROOT / "app/src/main/java/com/webtoapp/ui/screens/CreateAppWebViewCards.kt"
    if ui.exists() and "enableCrashReporting" not in ui.read_text():
        ut = ui.read_text()
        idx = ut.find("Performance core pin")
        marker = "onCheckedChange = { onConfigChange(config.copy(enableCorePinning = it)) }"
        if idx > 0 and marker in ut:
            end = ut.find(")\n", ut.find(marker, idx))
            if end > 0:
                row = "\n                            WtaToggleRow(\n                                title = \"Crash report logger\",\n                                checked = config.enableCrashReporting,\n                                onCheckedChange = { onConfigChange(config.copy(enableCrashReporting = it)) }\n                            )"
                ui.write_text(ut[: end + 1] + row + ut[end + 1 :])
                print("UI crash report toggle")
    sw = ROOT / "app/src/main/java/com/webtoapp/ui/shell/ShellWebViewConfig.kt"
    if sw.exists() and "CrashReportHandler.setEnabled" not in sw.read_text():
        st = sw.read_text()
        needle = "fun buildWebViewConfig(config: ShellConfig): WebViewConfig {"
        if needle in st:
            insert = needle + "\n    try {\n        val cr = runCatching {\n            val f = config.webViewConfig.javaClass.getDeclaredField(\"enableCrashReporting\")\n            f.isAccessible = true\n            f.get(config.webViewConfig) as? Boolean\n        }.getOrNull() ?: true\n        com.webtoapp.core.crash.CrashReportHandler.setEnabled(cr)\n    } catch (_: Throwable) {}\n"
            sw.write_text(st.replace(needle, insert, 1))
            print("shell crash toggle apply")
'''

def main() -> None:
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
        "patch_crash_handler_enabled()",
        "patch_crash_reporting_config()",
    ):
        if call not in t.split("def main")[-1]:
            t = t.replace(
                "    patch_shell_crash_handler()\n",
                "    patch_shell_crash_handler()\n    " + call + "\n",
                1,
            )
    OUT.write_text(t)
    text = OUT.read_text()
    assert "patch_minsdk" in text
    assert "enableCorePinning" in text
    assert "patch_crash_handler_enabled" in text
    assert "patch_crash_reporting_config" in text
    print("wrote", OUT, "bytes", OUT.stat().st_size)
    print("OK full apply: core-pin + minSdk21 + crash + toggle")

if __name__ == "__main__":
    main()
