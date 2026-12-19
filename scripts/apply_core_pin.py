#!/usr/bin/env python3
"""Apply performance core-pin + HA patch onto a clean WebToApp v3.1.1 tree."""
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
    if old not in t:
        raise SystemExit("WebApp.kt: enableNativeBridge block not found")
    p.write_text(t.replace(old, new, 1))
    print("WebApp.kt config fields")

def patch_ui():
    p = ROOT / "app/src/main/java/com/webtoapp/ui/screens/CreateAppWebViewCards.kt"
    t = p.read_text()
    needle = """SpecialAdvancedRow(
                            title = Strings.nativeBridgeTitle,
                            subtitle = Strings.nativeBridgeDesc.ifDescriptionsShown(),
                            icon = Icons.Outlined.Api,
                            checked = config.enableNativeBridge,
                            onCheckedChange = { onConfigChange(config.copy(enableNativeBridge = it)) }
                        )"""
    extra = """SpecialAdvancedRow(
                            title = "Performance core pin",
                            subtitle = "Pin heavy native work to big cores (JNI). JS: Android.scanCores / autoPinHeavy".ifDescriptionsShown(),
                            icon = Icons.Outlined.Memory,
                            checked = config.enableCorePinning,
                            onCheckedChange = { onConfigChange(config.copy(enableCorePinning = it)) }
                        )
                        SpecialAdvancedRow(
                            title = "Hardware acceleration",
                            subtitle = "GPU composition for the app shell (exported APK + preview)".ifDescriptionsShown(),
                            icon = Icons.Outlined.Speed,
                            checked = config.hardwareAcceleration,
                            onCheckedChange = { onConfigChange(config.copy(hardwareAcceleration = it)) }
                        )
                        """
    if "enableCorePinning" in t:
        print("UI already patched")
        return
    if needle not in t:
        raise SystemExit("CreateAppWebViewCards.kt: native bridge row not found")
    p.write_text(t.replace(needle, extra + needle, 1))
    print("UI toggles")

def patch_shell_activity():
    p = ROOT / "app/src/main/java/com/webtoapp/ui/shell/ShellActivity.kt"
    t = p.read_text()
    if "CrCorePinBridge" in t:
        print("ShellActivity already patched")
        return
    old = """wv.addJavascriptInterface(nativeBridge, com.webtoapp.core.webview.NativeBridge.JS_INTERFACE_NAME)
                            nativeBridge.installDirectoryHelper(wv)"""
    new = """wv.addJavascriptInterface(nativeBridge, com.webtoapp.core.webview.NativeBridge.JS_INTERFACE_NAME)
                            if (config.webViewConfig.enableCorePinning) {
                                val corePin = com.webtoapp.core.corepin.CrCorePinBridge()
                                wv.addJavascriptInterface(corePin, com.webtoapp.core.corepin.CrCorePinBridge.JS_INTERFACE_NAME)
                                try { corePin.autoPinHeavy() } catch (_: Throwable) {}
                            }
                            nativeBridge.installDirectoryHelper(wv)"""
    if old not in t:
        raise SystemExit("ShellActivity register site not found")
    p.write_text(t.replace(old, new, 1))
    print("ShellActivity")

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
    """Add hardwareAccelerated=true without breaking self-closing tags or activity-alias."""
    t = manifest.read_text()
    # application
    app_i = t.find("<application")
    if app_i >= 0 and 'android:hardwareAccelerated="true"' not in t[app_i:app_i + 500]:
        t = t.replace("<application", '<application\n        android:hardwareAccelerated="true"', 1)

    def act_sub(m):
        block = m.group(0)
        if "hardwareAccelerated" in block:
            return block
        # Self-closing: <activity ... />
        stripped = block.rstrip()
        if stripped.endswith("/>"):
            inner = stripped[:-2].rstrip()
            return inner + ' android:hardwareAccelerated="true" />'
        # Normal open tag: <activity ...>
        if stripped.endswith(">"):
            return stripped[:-1] + ' android:hardwareAccelerated="true">'
        return block

    # Only real <activity ...>, not <activity-alias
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
    patch_shell_activity()
    patch_webview_activity()
    for rel in ("shell/src/main/AndroidManifest.xml", "app/src/main/AndroidManifest.xml"):
        force_ha(ROOT / rel)
    print("OK: core-pin patch applied to", ROOT)

if __name__ == "__main__":
    main()
