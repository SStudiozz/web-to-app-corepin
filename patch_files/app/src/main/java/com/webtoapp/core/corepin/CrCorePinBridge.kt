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
 * JS name: "Android"
 * HTML may call setWorkerPriority / pinWorkerToPerfCore / scanCores / autoPinHeavy
 */
class CrCorePinBridge {
    private val tag = "CrCorePin"
    private val threads = ConcurrentHashMap<Int, HandlerThread>()
    private val handlers = ConcurrentHashMap<Int, Handler>()
    private val pool = Executors.newCachedThreadPool()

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
                try { Process.setThreadPriority(ht.threadId, p) } catch (_: Throwable) {
                    Process.setThreadPriority(p)
                }
                handlers[index] = Handler(ht.looper)
                if (r == "job" || r == "cps" || r == "heavy") {
                    if (CorePinNative.ensureLoaded()) CorePinNative.nativePinCurrentToPerf()
                }
                Log.i(tag, "setWorkerPriority idx=$index p=$p role=$r")
            } catch (t: Throwable) {
                Log.w(tag, "setWorkerPriority failed", t)
            }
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
    fun pinCurrentToPerf(): Boolean = try {
        CorePinNative.ensureLoaded() && CorePinNative.nativePinCurrentToPerf()
    } catch (_: Throwable) { false }

    @JavascriptInterface
    fun pinCurrentToMask(mask: Int): Boolean = try {
        CorePinNative.ensureLoaded() && CorePinNative.nativePinCurrentToMask(mask)
    } catch (_: Throwable) { false }

    @JavascriptInterface
    fun autoPinHeavy(): String = try {
        val scan = CorePinNative.scanOrEmpty()
        val ok = CorePinNative.ensureLoaded() && CorePinNative.nativePinCurrentToPerf()
        JSONObject(scan).put("pinned", ok).put("available", CorePinNative.ensureLoaded()).toString()
    } catch (t: Throwable) {
        """{"error":"${t.message}","available":false}"""
    }

    companion object {
        const val JS_INTERFACE_NAME = "Android"
    }
}
