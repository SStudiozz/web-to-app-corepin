#!/usr/bin/env python3
"""Apply core-pin + HA + performance scripts + minSdk 21 (Gecko-friendly) onto WebToApp v3.1.1."""
from __future__ import annotations
import re, shutil, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
PATCH = HERE / "patch_files"
ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()

def copy_new_files():
    for src in PATCH.rglob("*"):
        if src.is_dir():
            continue
        rel = src.relative_to(PATCH)
        dst = ROOT / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        print("copy", rel)

def patch_cmake():
    cmake = ROOT / "app/src/main/cpp/CMakeLists.txt"
    t = cmake.read_text()
    if "cr_core_pin" in t:
        print("cmake already has cr_core_pin")
        return
    t = t.rstrip() + """

# Core pin bridge for exported HTML apps (Android.* JS)
add_library(cr_core_pin SHARED core_pin.cpp)
target_compile_options(cr_core_pin PRIVATE -O3 -ffunction-sections -fdata-sections -DNDEBUG)
target_link_libraries(cr_core_pin ${log-lib})
set_target_properties(cr_core_pin PROPERTIES LINK_FLAGS "-Wl,--gc-sections -Wl,-z,max-page-size=16384")
"""
    cmake.write_text(t)
    print("cmake patched")

def patch_webview_config():
    p = ROOT / "app/src/main/java/com/webtoapp/data/model/WebApp.kt"
    t = p.read_text()
    old = "    val enableNativeBridge: Boolean = true,\n    val nativeBridgeCapabilities: NativeBridgeCapabilities = NativeBridgeCapabilities(),"
    new = """    val enableNativeBridge: Boolean = true,
    val nativeBridgeCapabilities: NativeBridgeCapabilities = NativeBridgeCapabilities(),

    /** Pin heavy native helper threads to performance cores (JNI). Exposed to JS as Android.* */
    val enableCorePinning: Boolean = true,
    /** Prefer GPU composition for WebView / activities when building shell APKs */
    val hardwareAcceleration: Boolean = true,"""
    if "enableCorePinning" not in t:
        if old not in t:
            raise SystemExit("WebApp.kt: enableNativeBridge block not found")
        t = t.replace(old, new, 1)
        print("WebApp.kt core pin fields")
    t2 = t.replace(
        "val performanceOptimization: Boolean = false,",
        "val performanceOptimization: Boolean = true,",
    )
    if t2 != t:
        print("performanceOptimization default -> true")
        t = t2
    p.write_text(t)

def patch_ui():
    p = ROOT / "app/src/main/java/com/webtoapp/ui/screens/CreateAppWebViewCards.kt"
    t = p.read_text()
    if "Inject performance scripts" in t:
        print("UI already has inject performance scripts")
        return
    needle = """                ) {
                    WtaSection(
                        title = Strings.sectionBrowserIdentity,
                        headerStyle = WtaSectionHeaderStyle.Quiet,
                        collapsible = true,
                        initiallyExpanded = false
                    ) {
                        UserAgentControls(config = config, onConfigChange = onConfigChange)
                    }"""
    extra = """                ) {
                    WtaSection(
                        title = "Performance",
                        headerStyle = WtaSectionHeaderStyle.Quiet,
                        collapsible = true,
                        initiallyExpanded = true
                    ) {
                        Column(modifier = Modifier.fillMaxWidth()) {
                            WtaToggleRow(
                                title = "Performance core pin",
                                subtitle = "Pin heavy native work to big CPU cores (JNI). JS: Android.scanCores / autoPinHeavy",
                                checked = config.enableCorePinning,
                                onCheckedChange = { onConfigChange(config.copy(enableCorePinning = it)) }
                            )
                            WtaSectionDivider()
                            WtaToggleRow(
                                title = "Hardware acceleration",
                                subtitle = "GPU composition for WebView / activities",
                                checked = config.hardwareAcceleration,
                                onCheckedChange = { onConfigChange(config.copy(hardwareAcceleration = it)) }
                            )
                            WtaSectionDivider()
                            WtaToggleRow(
                                title = "Inject performance scripts",
                                subtitle = "Inject __perf_start__/__perf_end__ JS (NativePerfEngine) at document start/end",
                                checked = config.performanceOptimization,
                                onCheckedChange = { onConfigChange(config.copy(performanceOptimization = it)) }
                            )
                        }
                    }

                    WtaSection(
                        title = Strings.sectionBrowserIdentity,
                        headerStyle = WtaSectionHeaderStyle.Quiet,
                        collapsible = true,
                        initiallyExpanded = false
                    ) {
                        UserAgentControls(config = config, onConfigChange = onConfigChange)
                    }"""
    if needle not in t:
        raise SystemExit("CreateAppWebViewCards.kt: BrowserAdvanced insert point not found")
    p.write_text(t.replace(needle, extra, 1))
    print("UI Performance section (core pin + HA + inject scripts)")

def patch_minsdk():
    p = ROOT / "app/src/main/java/com/webtoapp/core/apkbuilder/GeneratedSdkLevels.kt"
    t = p.read_text()
    if "listOf(21, 22, 23" in t:
        print("minSdk already extended")
        return
    t = t.replace(
        "val MIN_SDK_CHOICES = listOf(23, 24, 26, 28, 31, 33, 34, 35, 36)",
        "val MIN_SDK_CHOICES = listOf(21, 22, 23, 24, 26, 28, 31, 33, 34, 35, 36)",
    )
    if "LOW_MIN_SDK" not in t and "GECKO_LOW_MIN_SDK" not in t:
        t = t.replace(
            "const val TEMPLATE_MIN_SDK = 23",
            "const val TEMPLATE_MIN_SDK = 23\n    /** GeckoView-only exports may declare this floor (System WebView still needs 23+). */\n    const val GECKO_LOW_MIN_SDK = 21",
        )
    old_resolve = """        val minRequested = minSdkOverride?.takeIf { it > 0 }
        val min = (minRequested ?: TEMPLATE_MIN_SDK)
            .coerceIn(TEMPLATE_MIN_SDK, target)"""
    new_resolve = """        val minRequested = minSdkOverride?.takeIf { it > 0 }
        // Allow 21-22 when explicitly requested (pair with GeckoView engine for real devices).
        val floor = if (minRequested != null && minRequested < TEMPLATE_MIN_SDK) GECKO_LOW_MIN_SDK else TEMPLATE_MIN_SDK
        val min = (minRequested ?: TEMPLATE_MIN_SDK)
            .coerceIn(floor, target)"""
    if old_resolve not in t:
        raise SystemExit("GeneratedSdkLevels.resolve min block not found")
    t = t.replace(old_resolve, new_resolve, 1)
    old_clamp = """        return requested.coerceIn(TEMPLATE_MIN_SDK, effectiveTargetSdk)"""
    new_clamp = """        val floor = if (requested < TEMPLATE_MIN_SDK) GECKO_LOW_MIN_SDK else TEMPLATE_MIN_SDK
        return requested.coerceIn(floor, effectiveTargetSdk)"""
    if old_clamp in t:
        t = t.replace(old_clamp, new_clamp, 1)
    p.write_text(t)
    print("minSdk 21/22 allowed (use with GeckoView)")

def patch_shell_activity():
    print("ShellActivity: skip corepin inject (shell runtime classpath)")

def patch_webview_activity():
    p = ROOT / "app/src/main/java/com/webtoapp/ui/webview/WebViewActivity.kt"
    t = p.read_text()
    if "CrCorePinBridge" in t:
        print("WebViewActivity already patched")
        return
    old = """                                            addJavascriptInterface(
                                                nb,
                                                com.webtoapp.core.webview.NativeBridge.JS_INTERFACE_NAME
                                            )
                                            (context as? WebViewActivity)?.nativeBridge = nb"""
    new = """                                            addJavascriptInterface(
                                                nb,
                                                com.webtoapp.core.webview.NativeBridge.JS_INTERFACE_NAME
                                            )
                                            if (effectiveWebApp.webViewConfig.enableCorePinning) {
                                                val corePin = com.webtoapp.core.corepin.CrCorePinBridge()
                                                addJavascriptInterface(
                                                    corePin,
                                                    com.webtoapp.core.corepin.CrCorePinBridge.JS_INTERFACE_NAME
                                                )
                                                try { corePin.autoPinHeavy() } catch (_: Throwable) {}
                                            }
                                            (context as? WebViewActivity)?.nativeBridge = nb"""
    if old not in t:
        raise SystemExit("WebViewActivity register site not found")
    p.write_text(t.replace(old, new, 1))
    print("WebViewActivity")

def force_ha(manifest: Path):
    t = manifest.read_text()
    app_i = t.find("<application")
    if app_i >= 0 and 'android:hardwareAccelerated="true"' not in t[app_i:app_i + 500]:
        t = t.replace("<application", '<application\n        android:hardwareAccelerated="true"', 1)
    def act_sub(m):
        block = m.group(0)
        if "hardwareAccelerated" in block:
            return block
        stripped = block.rstrip()
        if stripped.endswith("/>"):
            inner = stripped[:-2].rstrip()
            return inner + ' android:hardwareAccelerated="true" />'
        if stripped.endswith(">"):
            return stripped[:-1] + ' android:hardwareAccelerated="true">'
        return block
    t2 = re.sub(r"<activity(?!-)\b[^>]*>", act_sub, t)
    manifest.write_text(t2)
    print("HA", manifest.relative_to(ROOT))

def main():
    if not (ROOT / "app").is_dir():
        raise SystemExit(f"Not a WebToApp tree: {ROOT}")
    copy_new_files()
    patch_cmake()
    patch_webview_config()
    patch_ui()
    patch_minsdk()
    patch_shell_activity()
    patch_webview_activity()
    for rel in ("shell/src/main/AndroidManifest.xml", "app/src/main/AndroidManifest.xml"):
        force_ha(ROOT / rel)
    print("OK: core-pin + perf scripts + minSdk patch applied to", ROOT)

if __name__ == "__main__":
    main()
