package com.webtoapp.core.corepin

import android.os.Handler
import android.os.HandlerThread
import android.os.Process
import android.util.Log
import android.webkit.JavascriptInterface
import org.json.JSONObject
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.Executors

/**
 * JS bridge for HTML/game core pinning.
 *
 * Universal: ranks cores by max Hz (or capacity) — no Helio-only assumption.
 * HTML may:
 *  - scanCores() → freqs, ranked, perf/little
 *  - setWorkerPriority(index, priority, role) → heavy roles → strongest cores
 *  - pinWorkerToPerfCore / pinWorkerToLittle / pinWorkerToCore(index, coreId)
 *  - pinCurrentToPerf / pinCurrentToMask / pinCurrentToCore
 *  - autoPinHeavy() / assignWorkersToRanked("0,1,2")
 */
class CrCorePinBridge {
    private val tag = "CrCorePin"
    private val threads = ConcurrentHashMap<Int, HandlerThread>()
    private val handlers = ConcurrentHashMap<Int, Handler>()
    private val pool = Executors.newCachedThreadPool()

    private fun isHeavyRole(role: String?): Boolean {
        val r = (role ?: "").lowercase()
        return r == "job" || r == "cps" || r == "heavy" || r == "main" ||
            r == "render" || r == "game" || r == "audio" || r == "physics" ||
            r.contains("heavy") || r.contains("perf") || r.contains("big")
    }

    private fun isLittleRole(role: String?): Boolean {
        val r = (role ?: "").lowercase()
        return r == "light" || r == "idle" || r == "bg" || r == "background" ||
            r == "little" || r == "small" || r.contains("light")
    }

    private fun parseExplicitCore(role: String?): Int? {
        if (role.isNullOrBlank()) return null
        val r = role.trim().lowercase()
        val m = Regex("""(?:core|cpu)[-_]?(\d+)""").find(r)
        if (m != null) return m.groupValues[1].toIntOrNull()
        if (r.all { it.isDigit() }) return r.toIntOrNull()
        return null
    }

    @JavascriptInterface
    fun scanCores(): String = CorePinNative.scanOrEmpty()

    @JavascriptInterface
    fun cpuCount(): Int = try {
        if (CorePinNative.ensureLoaded()) CorePinNative.nativeCpuCount()
        else Runtime.getRuntime().availableProcessors()
    } catch (_: Throwable) {
        Runtime.getRuntime().availableProcessors()
    }

    @JavascriptInterface
    fun setWorkerPriority(index: Int, priority: Int, role: String?) {
        val p = priority.coerceIn(-20, 19)
        val r = role ?: "worker"
        pool.execute {
            try {
                val ht = threads.getOrPut(index) {
                    HandlerThread("wta-$r-$index", p).also { it.start() }
                }
                try {
                    Process.setThreadPriority(ht.threadId, p)
                } catch (_: Throwable) {
                    try {
                        Process.setThreadPriority(p)
                    } catch (_: Throwable) {
                    }
                }
                handlers[index] = Handler(ht.looper)
                handlers[index]?.post {
                    applyRolePin(r)
                }
                Log.i(tag, "setWorkerPriority idx=$index p=$p role=$r")
            } catch (t: Throwable) {
                Log.w(tag, "setWorkerPriority failed", t)
            }
        }
    }

    private fun applyRolePin(role: String?) {
        if (!CorePinNative.ensureLoaded()) return
        try {
            val explicit = parseExplicitCore(role)
            if (explicit != null) {
                CorePinNative.nativePinCurrentToCore(explicit)
                return
            }
            when {
                isHeavyRole(role) -> CorePinNative.nativePinCurrentToPerf()
                isLittleRole(role) -> CorePinNative.nativePinCurrentToLittle()
                else -> CorePinNative.nativePinCurrentToPerf()
            }
        } catch (t: Throwable) {
            Log.w(tag, "applyRolePin", t)
        }
    }

    @JavascriptInterface
    fun pinWorkerToPerfCore(index: Int, role: String?) {
        val run = Runnable {
            try {
                if (CorePinNative.ensureLoaded()) {
                    val ok = CorePinNative.nativePinCurrentToPerf()
                    Log.i(tag, "pinWorkerToPerfCore idx=$index role=$role ok=$ok")
                }
            } catch (t: Throwable) {
                Log.w(tag, "pinWorkerToPerfCore", t)
            }
        }
        handlers[index]?.post(run) ?: pool.execute {
            try {
                Process.setThreadPriority(Process.THREAD_PRIORITY_MORE_FAVORABLE)
                if (CorePinNative.ensureLoaded()) CorePinNative.nativePinCurrentToPerf()
            } catch (t: Throwable) {
                Log.w(tag, "pin fallback", t)
            }
        }
    }

    @JavascriptInterface
    fun pinWorkerToLittleCore(index: Int, role: String?) {
        val run = Runnable {
            try {
                if (CorePinNative.ensureLoaded()) {
                    CorePinNative.nativePinCurrentToLittle()
                }
            } catch (t: Throwable) {
                Log.w(tag, "pinWorkerToLittle", t)
            }
        }
        handlers[index]?.post(run) ?: pool.execute(run)
    }

    @JavascriptInterface
    fun pinWorkerToCore(index: Int, coreId: Int) {
        val run = Runnable {
            try {
                if (CorePinNative.ensureLoaded()) {
                    val ok = CorePinNative.nativePinCurrentToCore(coreId)
                    Log.i(tag, "pinWorkerToCore idx=$index core=$coreId ok=$ok")
                }
            } catch (t: Throwable) {
                Log.w(tag, "pinWorkerToCore", t)
            }
        }
        handlers[index]?.post(run) ?: pool.execute(run)
    }

    @JavascriptInterface
    fun pinWorkerToMask(index: Int, mask: Int) {
        val run = Runnable {
            try {
                if (CorePinNative.ensureLoaded()) {
                    CorePinNative.nativePinCurrentToMask(mask)
                }
            } catch (t: Throwable) {
                Log.w(tag, "pinWorkerToMask", t)
            }
        }
        handlers[index]?.post(run) ?: pool.execute(run)
    }

    @JavascriptInterface
    fun pinCurrentToPerf(): Boolean = try {
        CorePinNative.ensureLoaded() && CorePinNative.nativePinCurrentToPerf()
    } catch (_: Throwable) {
        false
    }

    @JavascriptInterface
    fun pinCurrentToLittle(): Boolean = try {
        CorePinNative.ensureLoaded() && CorePinNative.nativePinCurrentToLittle()
    } catch (_: Throwable) {
        false
    }

    @JavascriptInterface
    fun pinCurrentToMask(mask: Int): Boolean = try {
        CorePinNative.ensureLoaded() && CorePinNative.nativePinCurrentToMask(mask)
    } catch (_: Throwable) {
        false
    }

    @JavascriptInterface
    fun pinCurrentToCore(coreId: Int): Boolean = try {
        CorePinNative.ensureLoaded() && CorePinNative.nativePinCurrentToCore(coreId)
    } catch (_: Throwable) {
        false
    }

    @JavascriptInterface
    fun autoPinHeavy(): String = try {
        val scan = CorePinNative.scanOrEmpty()
        val ok = if (CorePinNative.ensureLoaded()) CorePinNative.nativePinCurrentToPerf() else false
        JSONObject(scan).put("pinned", ok).put("available", CorePinNative.ensureLoaded()).toString()
    } catch (t: Throwable) {
        """{"pinned":false,"error":"${t.message}"}"""
    }

    @JavascriptInterface
    fun assignWorkersToRanked(workerIndicesCsv: String): String {
        return try {
            if (!CorePinNative.ensureLoaded()) {
                return """{"ok":false,"reason":"native"}"""
            }
            val scan = JSONObject(CorePinNative.scanOrEmpty())
            val ranked = scan.optJSONArray("ranked")
            if (ranked == null) {
                return """{"ok":false,"reason":"no_ranked"}"""
            }
            val workers = workerIndicesCsv.split(",").mapNotNull { it.trim().toIntOrNull() }
            if (workers.isEmpty()) {
                return """{"ok":false,"reason":"no_workers"}"""
            }
            val assigned = org.json.JSONArray()
            workers.forEachIndexed { i, wIdx ->
                val core = ranked.optInt(i % ranked.length(), 0)
                pinWorkerToCore(wIdx, core)
                assigned.put(JSONObject().put("worker", wIdx).put("core", core))
            }
            JSONObject().put("ok", true).put("assigned", assigned).toString()
        } catch (t: Throwable) {
            """{"ok":false,"error":"${t.message}"}"""
        }
    }

    companion object {
        const val JS_INTERFACE_NAME = "Android"
    }
}
