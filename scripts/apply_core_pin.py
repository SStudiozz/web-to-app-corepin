#!/usr/bin/env python3
"""Patch WebToApp v3.1.1: core-pin, perf options, crash report to Downloads/report.txt."""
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

def patch_models():
    p = ROOT / "app/src/main/java/com/webtoapp/data/model/WebApp.kt"
    t = p.read_text()
    if "enableCorePinning" not in t:
        needle = "    val enableNativeBridge: Boolean = true,\n    val nativeBridgeCapabilities: NativeBridgeCapabilities = NativeBridgeCapabilities(),"
        add = needle + "\n\n    val enableCorePinning: Boolean = true,\n    val hardwareAcceleration: Boolean = true,"
        if needle not in t:
            raise SystemExit("enableNativeBridge missing")
        t = t.replace(needle, add, 1)
    t = t.replace("val performanceOptimization: Boolean = false,", "val performanceOptimization: Boolean = true,")
    if "injectPerformanceScript" not in t:
        old = """data class PerformanceOptimizationConfig(
    val compressImages: Boolean = true,
    val imageQuality: Int = 80,
    val convertToWebP: Boolean = true,
    val minifyCode: Boolean = true,
    val minifySvg: Boolean = true,
    val removeUnusedResources: Boolean = true
)"""
        new = """data class PerformanceOptimizationConfig(
    val compressImages: Boolean = true,
    val imageQuality: Int = 80,
    val convertToWebP: Boolean = true,
    val minifyCode: Boolean = true,
    val minifySvg: Boolean = true,
    val removeUnusedResources: Boolean = true,
    val parallelProcessing: Boolean = true,
    val enableCache: Boolean = true,
    val injectPreloadHints: Boolean = true,
    val injectLazyLoading: Boolean = true,
    val optimizeScripts: Boolean = true,
    val injectDnsPrefetch: Boolean = true,
    val injectPerformanceScript: Boolean = true
)"""
        if old not in t:
            raise SystemExit("PerformanceOptimizationConfig missing")
        t = t.replace(old, new, 1)
    p.write_text(t)
    print("models")

def patch_ui():
    p = ROOT / "app/src/main/java/com/webtoapp/ui/screens/CreateAppWebViewCards.kt"
    t = p.read_text()
    if "Performance core pin" not in t:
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
                                checked = config.enableCorePinning,
                                onCheckedChange = { onConfigChange(config.copy(enableCorePinning = it)) }
                            )
                            WtaSectionDivider()
                            WtaToggleRow(
                                title = "Hardware acceleration",
                                checked = config.hardwareAcceleration,
                                onCheckedChange = { onConfigChange(config.copy(hardwareAcceleration = it)) }
                            )
                            WtaSectionDivider()
                            WtaToggleRow(
                                title = "Inject performance scripts",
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
            raise SystemExit("UI insert point missing")
        t = t.replace(needle, extra, 1)
        p.write_text(t)
        print("ui advanced")

    p2 = ROOT / "app/src/main/java/com/webtoapp/ui/screens/CreateAppApkSection.kt"
    t2 = p2.read_text()
    if "injectPerformanceScript" in t2 and "enableCache" in t2:
        print("apk section ok")
        return
    block = """
            WtaToggleRow(
                title = "Smart cache",
                subtitle = "Cache optimized assets (enableCache)",
                checked = config.performanceConfig.enableCache,
                onCheckedChange = { onConfigChange(config.copy(performanceConfig = config.performanceConfig.copy(enableCache = it))) }
            )
            WtaSectionDivider()
            WtaToggleRow(
                title = "Inject performance scripts",
                subtitle = "Inject page performance JS (__perf_start__/__perf_end__)",
                checked = config.performanceConfig.injectPerformanceScript,
                onCheckedChange = { onConfigChange(config.copy(performanceConfig = config.performanceConfig.copy(injectPerformanceScript = it))) }
            )
            WtaSectionDivider()
            WtaToggleRow(
                title = "Preload hints",
                checked = config.performanceConfig.injectPreloadHints,
                onCheckedChange = { onConfigChange(config.copy(performanceConfig = config.performanceConfig.copy(injectPreloadHints = it))) }
            )
            WtaSectionDivider()
            WtaToggleRow(
                title = "Lazy loading",
                checked = config.performanceConfig.injectLazyLoading,
                onCheckedChange = { onConfigChange(config.copy(performanceConfig = config.performanceConfig.copy(injectLazyLoading = it))) }
            )
            WtaSectionDivider()
            WtaToggleRow(
                title = "DNS prefetch",
                checked = config.performanceConfig.injectDnsPrefetch,
                onCheckedChange = { onConfigChange(config.copy(performanceConfig = config.performanceConfig.copy(injectDnsPrefetch = it))) }
            )
"""
    key = "visible = config.performanceOptimization"
    i = t2.find(key)
    if i < 0:
        print("WARN no performanceOptimization visibility block")
        return
    j = t2.find("Column(", i)
    k = t2.find("{", j)
    t2 = t2[: k + 1] + block + t2[k + 1 :]
    p2.write_text(t2)
    print("apk performance sub-options")

def patch_mapper():
    p = ROOT / "app/src/main/java/com/webtoapp/core/apkbuilder/ApkConfigMapper.kt"
    t = p.read_text()

    old_sig = """internal fun buildExportInjectScripts(
    config: com.webtoapp.data.model.WebViewConfig,
    context: Context?
): List<com.webtoapp.data.model.UserScript>"""
    new_sig = """internal fun buildExportInjectScripts(
    config: com.webtoapp.data.model.WebViewConfig,
    context: Context?,
    injectPerformanceScript: Boolean = true
): List<com.webtoapp.data.model.UserScript>"""
    if old_sig in t:
        t = t.replace(old_sig, new_sig, 1)
        print("mapper helper signature")
    elif new_sig not in t:
        raise SystemExit("buildExportInjectScripts signature missing")

    old_gate = 'if (config.performanceOptimization) {\n        add(com.webtoapp.data.model.UserScript(\n            name = "__perf_start__"'
    new_gate = 'if (config.performanceOptimization && injectPerformanceScript) {\n        add(com.webtoapp.data.model.UserScript(\n            name = "__perf_start__"'
    if old_gate in t:
        t = t.replace(old_gate, new_gate, 1)
        print("mapper performance script gate")
    elif new_gate not in t:
        raise SystemExit("performance script gate missing")

    old_webview_sig = "private fun com.webtoapp.data.model.WebViewConfig.toWebViewBlock(context: Context?): WebViewBlock {"
    new_webview_sig = """private fun com.webtoapp.data.model.WebViewConfig.toWebViewBlock(
    context: Context?,
    injectPerformanceScript: Boolean
): WebViewBlock {"""
    if old_webview_sig in t:
        t = t.replace(old_webview_sig, new_webview_sig, 1)
        print("mapper WebViewBlock signature")
    elif new_webview_sig not in t:
        raise SystemExit("toWebViewBlock signature missing")

    old_resolve = "val resolvedInjectScripts = buildExportInjectScripts(this, context)"
    new_resolve = "val resolvedInjectScripts = buildExportInjectScripts(this, context, injectPerformanceScript)"
    if old_resolve in t:
        t = t.replace(old_resolve, new_resolve, 1)
    elif new_resolve not in t:
        raise SystemExit("resolvedInjectScripts call missing")

    old_block = "val block = webViewConfig.toWebViewBlock(context)"
    new_block = "val block = webViewConfig.toWebViewBlock(\n        context,\n        apkExportConfig?.performanceConfig?.injectPerformanceScript ?: true\n    )"
    if old_block in t:
        t = t.replace(old_block, new_block, 1)
    elif new_block not in t:
        raise SystemExit("buildWebViewBlock call missing")

    p.write_text(t)

def patch_permissions():
    p = ROOT / "app/src/main/java/com/webtoapp/data/model/ExportPermissionCatalog.kt"
    t = p.read_text()
    if "feature detection advisory only" in t:
        print("perms already free")
        return
    if "if (perm.feature(this, defaults)) return true" not in t:
        print("WARN feature force line missing")
        return
    t = t.replace(
        "if (perm.feature(this, defaults)) return true\n    return false",
        "// feature detection advisory only — user can freely toggle permissions\n    return false",
        1,
    )
    p.write_text(t)
    print("permissions free toggle")

def patch_minsdk():
    shell_gradle = ROOT / "shell/build.gradle.kts"
    shell_text = shell_gradle.read_text()
    match = re.search(r"(defaultConfig\s*\{.*?\bminSdk\s*=\s*)23(\b)", shell_text, re.S)
    if match:
        shell_text = shell_text[:match.start()] + match.group(1) + "21" + match.group(2) + shell_text[match.end():]
        shell_gradle.write_text(shell_text)
        print("export shell minSdk 21")
        shell_text = shell_text.replace(
            "com.google.android.material:material:1.14.0",
            "com.google.android.material:material:1.13.0",
        )
        shell_text = shell_text.replace(
            "androidx.webkit:webkit:1.15.0",
            "androidx.webkit:webkit:1.14.0",
        )
        shell_gradle.write_text(shell_text)
        print("API 21-compatible Material 1.13.0 and AndroidX WebKit 1.14.0")

    elif not re.search(r"defaultConfig\s*\{.*?\bminSdk\s*=\s*21\b", shell_text, re.S):
        raise SystemExit("shell defaultConfig minSdk 23/21 not found; refusing manifest-only downgrade")

    material3_new = 'implementation("androidx.compose.material3:material3:1.5.0-alpha17")'
    material3_api21 = 'implementation("androidx.compose.material3:material3:1.3.2")'
    if material3_new in shell_text:
        shell_text = shell_text.replace(material3_new, material3_api21, 1)
        print("export shell Material3 1.3.2 (API 21 compatible)")
    elif material3_api21 not in shell_text:
        raise SystemExit("shell Material3 dependency 1.5.0-alpha17/1.3.2 not found; refusing unverified downgrade")

    compose_bom_new = "androidx.compose:compose-bom:2026.06.01"
    compose_bom_api21 = "androidx.compose:compose-bom:2025.04.01"
    if compose_bom_new in shell_text:
        shell_text = shell_text.replace(compose_bom_new, compose_bom_api21, 1)
        print("export shell Compose BOM 2025.04.01 (Material3 1.3.2)")
    elif compose_bom_api21 not in shell_text:
        raise SystemExit("shell Compose BOM 2026.06.01/2025.04.01 not found; refusing unverified downgrade")

    cronet_143 = "org.chromium.net:cronet-embedded:143.7445.0"
    cronet_113 = "org.chromium.net:cronet-embedded:113.5672.61"
    if cronet_143 in shell_text:
        shell_text = shell_text.replace(cronet_143, cronet_113, 1)
        print("export shell Cronet 113.5672.61 (API 21 compatible)")
    elif cronet_113 not in shell_text:
        raise SystemExit("shell Cronet dependency 143/113 not found; refusing unverified downgrade")
    shell_gradle.write_text(shell_text)

    p = ROOT / "app/src/main/java/com/webtoapp/core/apkbuilder/GeneratedSdkLevels.kt"
    t = p.read_text()
    t = t.replace(
        " * The shell template is compiled at minSdk 23 / targetSdk 35 / compileSdk 36.\n"
        " * Export rewrites the packed manifest rather than rebuilding the template.\n"
        " * minSdk may only be raised: the DEX and AndroidX set require API 23, so a\n"
        " * lower manifest value would install on devices that then crash at launch.\n",
        " * The exported shell template is compiled for API 21 / targetSdk 35 / compileSdk 36.\n"
        " * Export may raise minSdk, but never below the template's real runtime floor.\n"
    )
    t = t.replace("const val TEMPLATE_MIN_SDK = 23", "const val TEMPLATE_MIN_SDK = 21")
    t = t.replace(
        "val MIN_SDK_CHOICES = listOf(23, 24, 26, 28, 31, 33, 34, 35, 36)",
        "val MIN_SDK_CHOICES = listOf(21, 22, 23, 24, 26, 28, 31, 33, 34, 35, 36)",
    )
    t = t.replace("    const val GECKO_LOW_MIN_SDK = 21\n", "")
    t = t.replace(
        "val floor = if (minRequested != null && minRequested < TEMPLATE_MIN_SDK) GECKO_LOW_MIN_SDK else TEMPLATE_MIN_SDK\n        val min = (minRequested ?: TEMPLATE_MIN_SDK)\n            .coerceIn(floor, target)",
        "val min = (minRequested ?: TEMPLATE_MIN_SDK)\n            .coerceIn(TEMPLATE_MIN_SDK, target)",
    )
    t = t.replace(
        "val floor = if (requested < TEMPLATE_MIN_SDK) GECKO_LOW_MIN_SDK else TEMPLATE_MIN_SDK\n        return requested.coerceIn(floor, effectiveTargetSdk)",
        "return requested.coerceIn(TEMPLATE_MIN_SDK, effectiveTargetSdk)",
    )
    if "const val TEMPLATE_MIN_SDK = 21" not in t or "listOf(21, 22, 23" not in t:
        raise SystemExit("failed to apply API 21 GeneratedSdkLevels patch")
    p.write_text(t)
    print("export minSdk choices/default 21")

def patch_shell_ui_gradle():
    p = ROOT / "shell/build.gradle.kts"
    t = p.read_text()
    task = """\nval downgradeShellUiForMaterial3Compat by tasks.registering(Exec::class) {\n    description = \"Downgrades generated shell UI sources to the API-compatible Material3 1.3.x surface.\"\n    group = \"build\"\n    dependsOn(syncShellRuntimeSources)\n    workingDir = rootProject.projectDir\n    commandLine(\"python3\", \"scripts/downgrade_shell_ui.py\", layout.buildDirectory.dir(\"generated/shellRuntimeSrc\").get().asFile.absolutePath)\n}\ntasks.named(\"preBuild\") { dependsOn(downgradeShellUiForMaterial3Compat) }\n"""
    if "downgradeShellUiForMaterial3Compat" not in t:
        t = t.rstrip() + "\n" + task + "\n"
        p.write_text(t)
        print("shell-only Material3 UI compatibility task")
    source_helper = HERE / "scripts/downgrade_shell_ui.py"
    helper = ROOT / "scripts/downgrade_shell_ui.py"
    if not source_helper.exists():
        raise SystemExit("scripts/downgrade_shell_ui.py is missing from the patch repository")
    helper.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source_helper, helper)
    print("copied shell UI compatibility transformer")

def patch_webview_activity():
    p = ROOT / "app/src/main/java/com/webtoapp/ui/webview/WebViewActivity.kt"
    t = p.read_text()
    if "CrCorePinBridge" in t:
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
                                                addJavascriptInterface(corePin, com.webtoapp.core.corepin.CrCorePinBridge.JS_INTERFACE_NAME)
                                                try { corePin.autoPinHeavy() } catch (_: Throwable) {}
                                            }
                                            (context as? WebViewActivity)?.nativeBridge = nb"""
    if old not in t:
        raise SystemExit("WebViewActivity site missing")
    p.write_text(t.replace(old, new, 1))
    print("WebViewActivity")

def patch_shell_crash_handler():
    """Install early uncaught-exception reporter in exported shell Application."""
    p = ROOT / "shell/src/main/java-overrides/com/webtoapp/WebToAppApplication.kt"
    if not p.exists():
        raise SystemExit("shell WebToAppApplication.kt missing")
    t = p.read_text()

    # Always re-copy handler from patch (copy_new_files already did), force Application wiring
    if "import com.webtoapp.core.crash.CrashReportHandler" not in t:
        if "import com.webtoapp.core.webview.WebViewMemoryTrimmer" in t:
            t = t.replace(
                "import com.webtoapp.core.webview.WebViewMemoryTrimmer\n",
                "import com.webtoapp.core.webview.WebViewMemoryTrimmer\n"
                "import com.webtoapp.core.crash.CrashReportHandler\n",
                1,
            )
        else:
            t = t.replace(
                "package com.webtoapp\n",
                "package com.webtoapp\n\nimport com.webtoapp.core.crash.CrashReportHandler\n",
                1,
            )

    # Replace any previous attachBaseContext we may have injected with a known-good version
    if "override fun attachBaseContext" in t:
        # strip old attachBaseContext block (simple brace match from override to next override/companion)
        t = re.sub(
            r"\n    override fun attachBaseContext\(base: [^)]+\) \{.*?\n    \}\n",
            "\n",
            t,
            count=1,
            flags=re.S,
        )

    insert = """
    override fun attachBaseContext(base: android.content.Context) {
        // MUST install before super if possible — but Context methods need super first.
        // Install with `base` first, then again with `this` after super.
        try { CrashReportHandler.install(base) } catch (_: Throwable) {}
        super.attachBaseContext(base)
        try { CrashReportHandler.install(this) } catch (_: Throwable) {}
    }

"""
    anchor = "    override fun onCreate() {"
    if anchor not in t:
        raise SystemExit("shell onCreate anchor missing")
    t = t.replace(anchor, insert + anchor, 1)

    # Force install at top of onCreate as well
    if "CrashReportHandler.install(this)" not in t.split("override fun onCreate", 1)[1][:600]:
        t = t.replace(
            "        super.onCreate()\n        instance = this",
            "        super.onCreate()\n"
            "        try { CrashReportHandler.install(this) } catch (_: Throwable) {}\n"
            "        instance = this",
            1,
        )
    else:
        # ensure at least one install call remains right after super.onCreate
        pass

    # Verify handler source file exists in tree
    handler = ROOT / "shell/src/main/java-overrides/com/webtoapp/core/crash/CrashReportHandler.kt"
    if not handler.exists():
        raise SystemExit("CrashReportHandler.kt missing after copy — abort")

    p.write_text(t)
    print("shell crash handler wired in Application (attachBaseContext + onCreate)")

    proguard = ROOT / "shell/proguard-rules.pro"
    if proguard.exists():
        rules = proguard.read_text()
        keep = (
            "\n# Crash report handler — must survive minify for exported APKs\n"
            "-keep class com.webtoapp.core.crash.** { *; }\n"
            "-keepclassmembers class com.webtoapp.core.crash.** { *; }\n"
            "-dontwarn com.webtoapp.core.crash.**\n"
        )
        if "com.webtoapp.core.crash" not in rules:
            proguard.write_text(rules.rstrip() + "\n" + keep)
            print("proguard keep crash package")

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
    patch_models()
    patch_ui()
    patch_mapper()
    patch_permissions()
    patch_minsdk()
    patch_shell_ui_gradle()
    patch_webview_activity()
    patch_shell_crash_handler()
    for rel in ("shell/src/main/AndroidManifest.xml", "app/src/main/AndroidManifest.xml"):
        force_ha(ROOT / rel)
        print("HA", rel)
    print("OK", ROOT)

if __name__ == "__main__":
    main()
