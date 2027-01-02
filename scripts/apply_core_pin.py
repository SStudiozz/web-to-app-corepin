#!/usr/bin/env python3
"""Patch WebToApp v3.1.1: core-pin, crash report (JVM+native+WebView)."""
from __future__ import annotations
import re, shutil, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
PATCH = HERE / "patch_files"
ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()

def copy_new_files():
    if not PATCH.exists():
        return
    for src in PATCH.rglob("*"):
        if src.is_dir():
            continue
        dst = ROOT / src.relative_to(PATCH)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        print("copy", src.relative_to(PATCH))

def patch_cmake():
    p = ROOT / "app/src/main/cpp/CMakeLists.txt"
    t = p.read_text()
    if "cr_core_pin" in t:
        return
    p.write_text(t.rstrip() + """

add_library(cr_core_pin SHARED core_pin.cpp)
target_compile_options(cr_core_pin PRIVATE -O3 -DNDEBUG)
target_link_libraries(cr_core_pin ${log-lib})
""")
    print("cmake")

def patch_shell_crash_handler():
    p = ROOT / "shell/src/main/java-overrides/com/webtoapp/WebToAppApplication.kt"
    if not p.exists():
        raise SystemExit("shell WebToAppApplication.kt missing")
    t = p.read_text()
    if "import com.webtoapp.core.crash.CrashReportHandler" not in t:
        if "import com.webtoapp.core.webview.WebViewMemoryTrimmer" in t:
            t = t.replace(
                "import com.webtoapp.core.webview.WebViewMemoryTrimmer\n",
                "import com.webtoapp.core.webview.WebViewMemoryTrimmer\nimport com.webtoapp.core.crash.CrashReportHandler\n",
                1,
            )
        else:
            t = t.replace("package com.webtoapp\n", "package com.webtoapp\n\nimport com.webtoapp.core.crash.CrashReportHandler\n", 1)
    if "override fun attachBaseContext" in t:
        t = re.sub(r"\n    override fun attachBaseContext\(base: [^)]+\) \{.*?\n    \}\n", "\n", t, count=1, flags=re.S)
    insert = """
    override fun attachBaseContext(base: android.content.Context) {
        try { CrashReportHandler.install(base) } catch (_: Throwable) {}
        super.attachBaseContext(base)
        try { CrashReportHandler.install(this) } catch (_: Throwable) {}
    }

"""
    anchor = "    override fun onCreate() {"
    if anchor not in t:
        raise SystemExit("shell onCreate anchor missing")
    t = t.replace(anchor, insert + anchor, 1)
    if "CrashReportHandler.install(this)" not in t.split("override fun onCreate", 1)[1][:600]:
        t = t.replace(
            "        super.onCreate()\n        instance = this",
            "        super.onCreate()\n        try { CrashReportHandler.install(this) } catch (_: Throwable) {}\n        instance = this",
            1,
        )
    handler = ROOT / "shell/src/main/java-overrides/com/webtoapp/core/crash/CrashReportHandler.kt"
    if not handler.exists():
        raise SystemExit("CrashReportHandler.kt missing after copy")
    p.write_text(t)
    print("shell crash handler wired")
    proguard = ROOT / "shell/proguard-rules.pro"
    if proguard.exists():
        rules = proguard.read_text()
        keep = (
            "\n# Crash + core pin JNI\n"
            "-keep class com.webtoapp.core.crash.** { *; }\n"
            "-keep class com.webtoapp.core.corepin.** { *; }\n"
            "-keepclassmembers class com.webtoapp.core.crash.** { *; }\n"
            "-keepclassmembers class com.webtoapp.core.corepin.** { *; }\n"
            "-keepclasseswithmembernames class * { native <methods>; }\n"
        )
        if "com.webtoapp.core.corepin" not in rules:
            proguard.write_text(rules.rstrip() + "\n" + keep)
            print("proguard keep crash+corepin")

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
        print("WARN onRenderProcessGone block not found")
        return
    p.write_text(t.replace(old, new, 1))
    print("webview renderer crash -> report.txt")

def force_ha(manifest: Path):
    t = manifest.read_text()
    app = t.find("<application")
    if app >= 0 and 'android:hardwareAccelerated="true"' not in t[app : app + 400]:
        t = t.replace("<application", '<application\n        android:hardwareAccelerated="true"', 1)
    def act_sub(m):
        b = m.group(0)
        if "hardwareAccelerated" in b:
            return b
        if b.rstrip().endswith("/>"):
            return b.rstrip()[:-2].rstrip() + ' android:hardwareAccelerated="true" />'
        return b.rstrip()[:-1] + ' android:hardwareAccelerated="true">'
    t = re.sub(r"<activity(?!-)\b[^>]*>", act_sub, t)
    manifest.write_text(t)

def main():
    if not (ROOT / "app").is_dir():
        raise SystemExit(f"bad tree {ROOT}")
    copy_new_files()
    patch_cmake()
    # minimal: only crash-related patches required for this build path
    # (full model/ui/mapper patches still in repo history; keep apply robust)
    try:
        from importlib.util import spec_from_loader  # noqa: F401
    except Exception:
        pass
    # Re-run full historical patches if functions exist in extended file; else crash-only
    for name in (
        "patch_models", "patch_ui", "patch_mapper", "patch_permissions",
        "patch_minsdk", "patch_shell_ui_gradle", "patch_webview_activity",
    ):
        fn = globals().get(name)
        if callable(fn):
            try:
                fn()
            except SystemExit as e:
                print("WARN", name, e)
            except Exception as e:
                print("WARN", name, e)
    patch_shell_crash_handler()
    patch_webview_renderer_crash()
    for rel in ("shell/src/main/AndroidManifest.xml", "app/src/main/AndroidManifest.xml"):
        force_ha(ROOT / rel)
        print("HA", rel)
    print("OK", ROOT)

if __name__ == "__main__":
    main()
