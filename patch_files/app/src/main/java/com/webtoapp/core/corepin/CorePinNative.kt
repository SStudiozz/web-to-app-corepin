package com.webtoapp.core.corepin

/** JNI to libcr_core_pin.so — universal Hz-based core ranking (any SoC). */
object CorePinNative {
    @Volatile private var loaded = false

    fun ensureLoaded(): Boolean {
        if (loaded) return true
        return try {
            System.loadLibrary("cr_core_pin")
            loaded = true
            true
        } catch (_: Throwable) {
            false
        }
    }

    external fun nativeScanCores(): String
    external fun nativePinCurrentToPerf(): Boolean
    external fun nativePinCurrentToLittle(): Boolean
    external fun nativePinCurrentToMask(mask: Int): Boolean
    external fun nativePinCurrentToCore(core: Int): Boolean
    external fun nativeCpuCount(): Int
    external fun nativeInstallCrashHandler(paths: Array<String>): Boolean

    fun scanOrEmpty(): String {
        if (!ensureLoaded()) return """{"cpuCount":0,"perfCores":[],"littleCores":[],"freqs":[],"ranked":[],"available":false,"method":"unloaded"}"""
        return try {
            nativeScanCores()
        } catch (_: Throwable) {
            """{"cpuCount":0,"perfCores":[],"littleCores":[],"freqs":[],"ranked":[],"available":false,"method":"error"}"""
        }
    }

    fun installCrashHandler(paths: Array<String>): Boolean {
        if (!ensureLoaded()) return false
        return try {
            nativeInstallCrashHandler(paths)
        } catch (_: Throwable) {
            false
        }
    }
}
