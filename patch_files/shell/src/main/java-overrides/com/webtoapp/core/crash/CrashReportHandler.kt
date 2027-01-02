package com.webtoapp.core.crash

import android.content.ContentValues
import android.content.Context
import android.os.Build
import android.os.Environment
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.provider.MediaStore
import android.util.Log
import com.webtoapp.core.corepin.CorePinNative
import java.io.File
import java.io.FileOutputStream
import java.io.PrintWriter
import java.io.RandomAccessFile
import java.io.StringWriter
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Cheap multi-source crash reporter for exported shell APKs.
 *
 * Sources: JVM uncaught, native signals (libcr_core_pin), WebView renderer death.
 * Writes Downloads/report.txt (+ filesDir backup). One-shot. No polling.
 * 30s soft window; hard crashes always report when enabled.
 *
 * Hot path cost: zero until a crash/report call. Install is O(1) handler wiring.
 */
object CrashReportHandler {
    private const val TAG = "WTACrashReport"
    private const val REPORT_NAME = "report.txt"
    private const val STARTUP_WINDOW_MS = 30_000L

    /** Master switch (enableCrashReporting). Default on. */
    @JvmField @Volatile var enabled: Boolean = true

    @Volatile private var installed = false
    @Volatile private var appCtx: Context? = null
    /** Deadline (elapsedRealtime) after which soft events are ignored. 0 = not armed. */
    @Volatile private var softDeadlineElapsed = 0L
    private val wroteOnce = AtomicBoolean(false)

    fun setEnabled(value: Boolean) {
        enabled = value
    }

    fun install(context: Context?) {
        if (context == null || installed) return
        try {
            val ctx = try {
                context.applicationContext ?: context
            } catch (_: Throwable) {
                context
            }
            appCtx = ctx
            synchronized(this) {
                if (installed) return

                softDeadlineElapsed = SystemClock.elapsedRealtime() + STARTUP_WINDOW_MS

                val previous = Thread.getDefaultUncaughtExceptionHandler()
                Thread.setDefaultUncaughtExceptionHandler { thread, throwable ->
                    try {
                        if (enabled) reportJvm(appCtx ?: ctx, thread, throwable)
                    } catch (_: Throwable) {
                    }
                    try {
                        previous?.uncaughtException(thread, throwable)
                    } catch (_: Throwable) {
                        try {
                            android.os.Process.killProcess(android.os.Process.myPid())
                            kotlin.system.exitProcess(10)
                        } catch (_: Throwable) {
                        }
                    }
                }

                try {
                    installNative(ctx)
                } catch (_: Throwable) {
                }

                try {
                    Handler(Looper.getMainLooper()).postDelayed({
                        softDeadlineElapsed = 0L
                    }, STARTUP_WINDOW_MS)
                } catch (_: Throwable) {
                }

                installed = true
            }
        } catch (_: Throwable) {
        }
    }

    private fun inStartupWindow(): Boolean {
        val d = softDeadlineElapsed
        return d != 0L && SystemClock.elapsedRealtime() < d
    }

    fun reportWebViewRendererGone(didCrash: Boolean, detail: String? = null) {
        if (!enabled) return
        if (!didCrash && !inStartupWindow()) return
        if (!didCrash && detail.isNullOrBlank()) return
        val ctx = appCtx ?: return
        try {
            val body = buildHeader(ctx, "WEBVIEW_RENDERER") +
                "didCrash=$didCrash\n" +
                (if (detail != null) "detail=$detail\n" else "") +
                "startupWindow=${inStartupWindow()}\n" +
                "\nWebView render process is gone. " +
                "Often GPU/GL driver fault, OOM in renderer, or Chromium crash.\n" +
                "=== End of report ===\n"
            writeAll(ctx, body)
        } catch (_: Throwable) {
        }
    }

    fun reportEvent(kind: String, message: String, throwable: Throwable? = null) {
        if (!enabled) return
        val hard = throwable != null ||
            kind.indexOf("FATAL", ignoreCase = true) >= 0 ||
            kind.indexOf("NATIVE", ignoreCase = true) >= 0 ||
            kind.indexOf("JVM", ignoreCase = true) >= 0
        if (!hard && !inStartupWindow()) return
        val ctx = appCtx ?: return
        try {
            val sb = StringBuilder(512)
            sb.append(buildHeader(ctx, kind)).append(message).append('\n')
            if (throwable != null) {
                sb.append('\n').append(stackTraceString(throwable))
            }
            sb.append("\n=== End of report ===\n")
            writeAll(ctx, sb.toString())
        } catch (_: Throwable) {
        }
    }

    private fun installNative(ctx: Context) {
        val paths = ArrayList<String>(4)
        try {
            paths.add(File(ctx.filesDir, REPORT_NAME).absolutePath)
        } catch (_: Throwable) {
        }
        try {
            ctx.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS)?.let {
                paths.add(File(it, REPORT_NAME).absolutePath)
            }
        } catch (_: Throwable) {
        }
        try {
            Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS)?.let {
                paths.add(File(it, REPORT_NAME).absolutePath)
            }
        } catch (_: Throwable) {
        }
        if (paths.isEmpty()) return
        try {
            CorePinNative.installCrashHandler(paths.toTypedArray())
        } catch (_: Throwable) {
        }
    }

    private fun reportJvm(context: Context, thread: Thread, throwable: Throwable) {
        if (!enabled) return
        val body = try {
            buildJvmReport(context, thread, throwable)
        } catch (t: Throwable) {
            "CRASH REPORT BUILD FAILED\n${t.message}\n$throwable\n"
        }
        writeAll(context, body)
    }

    private fun writeAll(context: Context, body: String) {
        if (!enabled) return
        if (!wroteOnce.compareAndSet(false, true)) {
            try {
                val f = File(context.filesDir, REPORT_NAME)
                if (!f.exists() || f.length() == 0L) {
                    tryWriteFile(f, body.toByteArray(Charsets.UTF_8))
                }
            } catch (_: Throwable) {
            }
            return
        }
        val bytes = try {
            body.toByteArray(Charsets.UTF_8)
        } catch (_: Throwable) {
            body.toByteArray()
        }

        tryWriteFile(File(context.filesDir, REPORT_NAME), bytes)

        var visible = false
        try {
            Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS)?.let {
                if (tryWriteFile(File(it, REPORT_NAME), bytes)) visible = true
            }
        } catch (_: Throwable) {
        }
        if (!visible && Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            try {
                if (writeViaMediaStore(context, bytes)) visible = true
            } catch (_: Throwable) {
            }
        }
        if (!visible) {
            try {
                val ext = context.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS)
                    ?: context.getExternalFilesDir(null)
                if (ext != null) tryWriteFile(File(ext, REPORT_NAME), bytes)
            } catch (_: Throwable) {
            }
        }
    }

    private fun tryWriteFile(file: File, bytes: ByteArray): Boolean {
        return try {
            file.parentFile?.mkdirs()
            RandomAccessFile(file, "rw").use { raf ->
                raf.setLength(0)
                raf.write(bytes)
                raf.fd.sync()
            }
            true
        } catch (_: Throwable) {
            try {
                FileOutputStream(file).use { out ->
                    out.write(bytes)
                    out.flush()
                    out.fd.sync()
                }
                true
            } catch (_: Throwable) {
                false
            }
        }
    }

    private fun writeViaMediaStore(context: Context, bytes: ByteArray): Boolean {
        val resolver = context.contentResolver
        val collection = MediaStore.Downloads.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY)
        try {
            resolver.delete(
                collection,
                "${MediaStore.MediaColumns.DISPLAY_NAME}=?",
                arrayOf(REPORT_NAME)
            )
        } catch (_: Throwable) {
        }
        val values = ContentValues(4)
        values.put(MediaStore.MediaColumns.DISPLAY_NAME, REPORT_NAME)
        values.put(MediaStore.MediaColumns.MIME_TYPE, "text/plain")
        values.put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            values.put(MediaStore.MediaColumns.IS_PENDING, 1)
        }
        val uri = resolver.insert(collection, values) ?: return false
        return try {
            resolver.openOutputStream(uri, "w")?.use { out ->
                out.write(bytes)
                out.flush()
            } ?: return false
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                values.clear()
                values.put(MediaStore.MediaColumns.IS_PENDING, 0)
                resolver.update(uri, values, null, null)
            }
            true
        } catch (_: Throwable) {
            try {
                resolver.delete(uri, null, null)
            } catch (_: Throwable) {
            }
            false
        }
    }

    private fun buildHeader(context: Context, kind: String): String {
        val iso = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss.SSS'Z'", Locale.US).apply {
            timeZone = TimeZone.getTimeZone("UTC")
        }
        val sb = StringBuilder(384)
        sb.append("=== WebToApp Exported APK Crash Report ===\n")
        sb.append("File: report.txt\n")
        sb.append("Kind: ").append(kind).append('\n')
        sb.append("Time (UTC): ").append(iso.format(Date())).append("\n\n")
        try {
            val pkg = context.packageName
            val pi = if (Build.VERSION.SDK_INT >= 33) {
                context.packageManager.getPackageInfo(
                    pkg,
                    android.content.pm.PackageManager.PackageInfoFlags.of(0)
                )
            } else {
                @Suppress("DEPRECATION")
                context.packageManager.getPackageInfo(pkg, 0)
            }
            val vc = if (Build.VERSION.SDK_INT >= 28) pi.longVersionCode else {
                @Suppress("DEPRECATION")
                pi.versionCode.toLong()
            }
            sb.append("Package: ").append(pkg).append('\n')
            sb.append("Version: ").append(pi.versionName ?: "?").append(" (").append(vc).append(")\n")
        } catch (_: Throwable) {
            sb.append("Package: ").append(context.packageName).append('\n')
        }
        sb.append("Process: pid=").append(android.os.Process.myPid()).append('\n')
        sb.append("Device: ").append(Build.MANUFACTURER).append(' ').append(Build.MODEL)
            .append(" Android ").append(Build.VERSION.RELEASE)
            .append(" (SDK ").append(Build.VERSION.SDK_INT).append(")\n\n")
        return sb.toString()
    }

    private fun buildJvmReport(context: Context, thread: Thread, throwable: Throwable): String {
        val sb = StringBuilder(2048)
        sb.append(buildHeader(context, "JVM_UNCAUGHT"))
        sb.append("Thread: ").append(thread.name)
            .append(" (id=").append(thread.id).append(")\n\n")
        sb.append("--- Exception ---\n")
        sb.append(throwable.javaClass.name).append(": ").append(throwable.message ?: "").append("\n\n")
        sb.append(stackTraceString(throwable))
        var cause = throwable.cause
        var depth = 0
        while (cause != null && depth < 8) {
            sb.append("\n--- Caused by (").append(depth + 1).append(") ---\n")
            sb.append(cause.javaClass.name).append(": ").append(cause.message ?: "").append('\n')
            sb.append(stackTraceString(cause))
            cause = cause.cause
            depth++
        }
        sb.append("\n=== End of report ===\n")
        return sb.toString()
    }

    private fun stackTraceString(t: Throwable): String {
        return try {
            val sw = StringWriter(512)
            t.printStackTrace(PrintWriter(sw))
            sw.toString()
        } catch (_: Throwable) {
            t.toString()
        }
    }
}
