package com.webtoapp.core.corepin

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
    external fun nativeCpuCount(): Int

    /** Install native signal handlers; paths are absolute report.txt locations. */
    external fun nativeInstallCrashHandler(paths: Array<String>): Boolean

    fun scanOrEmpty(): String {
        if (!ensureLoaded()) return """{"cpuCount":0,"perfCores":[],"littleCores":[],"freqs":[],"available":false}"""
        return try {
            nativeScanCores()
        } catch (_: Throwable) {
            """{"cpuCount":0,"perfCores":[],"littleCores":[],"freqs":[],"available":false}"""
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
