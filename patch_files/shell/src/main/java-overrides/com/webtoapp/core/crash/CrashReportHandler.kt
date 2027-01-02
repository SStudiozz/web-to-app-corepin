package com.webtoapp.core.crash

import android.content.ContentValues
import android.content.Context
import android.os.Build
import android.os.Environment
import android.os.Handler
import android.os.Looper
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
 * Sources:
 *  - JVM uncaught exceptions (Kotlin/Java)
 *  - Native signals (SIGSEGV/SIGABRT/SIGBUS/…) via libcr_core_pin
 *  - WebView renderer / GPU process death (onRenderProcessGone)
 *
 * Writes Downloads/report.txt (+ backups). One successful write is enough
 * (no thrashing). No polling loops after install.
 *
 * Startup window: first 30s is "armed". After 30s of survival we relax soft
 * (non-crash) paths. Hard crashes (JVM uncaught, native signals, didCrash
 * renderer death) always write regardless of the window.
 */
object CrashReportHandler {
    private const val TAG = "WTACrashReport"
    private const val REPORT_NAME = "report.txt"
    private const val STARTUP_WINDOW_MS = 30_000L

    @Volatile private var installed = false
    @Volatile private var appCtx: Context? = null
    @Volatile private var installElapsedRealtime = 0L
    @Volatile private var relaxed = false
    private val wroteOnce = AtomicBoolean(false)

    fun install(context: Context?) {
        if (context == null) return
        try {
            val ctx = try {
                context.applicationContext ?: context
            } catch (_: Throwable) {
                context
            }
            appCtx = ctx
            if (installed) return
            synchronized(this) {
                if (installed) return

                installElapsedRealtime = android.os.SystemClock.elapsedRealtime()
                relaxed = false

                // 1) JVM uncaught — always armed (zero cost until crash)
                val previous = Thread.getDefaultUncaughtExceptionHandler()
                Thread.setDefaultUncaughtExceptionHandler { thread, throwable ->
                    try {
                        reportJvm(appCtx ?: ctx, thread, throwable)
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

                // 2) Native signals — install once with absolute paths prepared now
                try {
                    installNative(ctx)
                } catch (_: Throwable) {
                }

                // 3) One-shot 30s timer: after survival, mark relaxed (no polling)
                try {
                    Handler(Looper.getMainLooper()).postDelayed({
                        if (!wroteOnce.get()) {
                            relaxed = true
                            Log.i(TAG, "startup window closed — soft reporting relaxed")
                        }
                    }, STARTUP_WINDOW_MS)
                } catch (_: Throwable) {
                }

                installed = true
                Log.e(TAG, "handlers on: JVM + native signals + WebView renderer (30s armed)")
            }
        } catch (_: Throwable) {
        }
    }

    /** True while still inside the 30s startup window (or never installed). */
    private fun inStartupWindow(): Boolean {
        if (relaxed) return false
        val start = installElapsedRealtime
        if (start == 0L) return true
        return (android.os.SystemClock.elapsedRealtime() - start) < STARTUP_WINDOW_MS
    }

    /**
     * WebView / GPU renderer process died.
     * Always log when didCrash=true. Soft (non-crash) only during 30s window.
     */
    fun reportWebViewRendererGone(didCrash: Boolean, detail: String? = null) {
        if (!didCrash && !inStartupWindow()) return
        if (!didCrash && detail.isNullOrBlank()) return
        val ctx = appCtx ?: return
        try {
            val body = buildHeader(ctx, "WEBVIEW_RENDERER") +
                "didCrash=$didCrash\n" +
                (detail?.let { "detail=$it\n" } ?: "") +
                "startupWindow=${inStartupWindow()}\n" +
                "\nWebView render process is gone. " +
                "Often GPU/GL driver fault, OOM in renderer, or Chromium crash.\n" +
                "=== End of report ===\n"
            writeAll(ctx, body)
        } catch (_: Throwable) {
        }
    }

    /** Generic non-fatal / fatal event from anywhere. Soft events skip after 30s. */
    fun reportEvent(kind: String, message: String, throwable: Throwable? = null) {
        val hard = throwable != null || kind.contains("FATAL", ignoreCase = true) ||
            kind.contains("NATIVE", ignoreCase = true) || kind.contains("JVM", ignoreCase = true)
        if (!hard && !inStartupWindow()) return
        val ctx = appCtx ?: return
        try {
            val sb = StringBuilder()
            sb.append(buildHeader(ctx, kind))
            sb.append(message).append('\n')
            if (throwable != null) {
                sb.append('\n').append(stackTraceString(throwable))
            }
            sb.append("\n=== End of report ===\n")
            writeAll(ctx, sb.toString())
        } catch (_: Throwable) {
        }
    }

    private fun installNative(ctx: Context) {
        val paths = LinkedHashSet<String>()
        try {
            paths.add(File(ctx.filesDir, REPORT_NAME).absolutePath)
        } catch (_: Throwable) {
        }
        try {
            ctx.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS)?.let {
                paths.add(File(it, REPORT_NAME).absolutePath)
            }
            ctx.getExternalFilesDir(null)?.let {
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
        try {
            Environment.getExternalStorageDirectory()?.let { root ->
                paths.add(File(root, "Download/$REPORT_NAME").absolutePath)
                paths.add(File(root, "Downloads/$REPORT_NAME").absolutePath)
            }
        } catch (_: Throwable) {
        }

        val ok = CorePinNative.installCrashHandler(paths.toTypedArray())
        Log.e(TAG, "native crash handler installed=$ok paths=${paths.size}")
    }

    private fun reportJvm(context: Context, thread: Thread, throwable: Throwable) {
        val body = try {
            buildJvmReport(context, thread, throwable)
        } catch (t: Throwable) {
            "CRASH REPORT BUILD FAILED\n${t.message}\n$throwable\n"
        }
        writeAll(context, body)
    }

    private fun writeAll(context: Context, body: String) {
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
        try {
            tryWriteFile(File(context.cacheDir, REPORT_NAME), bytes)
        } catch (_: Throwable) {
        }

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            try {
                writeViaMediaStore(context, bytes)
            } catch (_: Throwable) {
            }
        }

        try {
            Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS)?.let {
                tryWriteFile(File(it, REPORT_NAME), bytes)
            }
        } catch (_: Throwable) {
        }
        try {
            Environment.getExternalStorageDirectory()?.let { root ->
                tryWriteFile(File(root, "Download/$REPORT_NAME"), bytes)
                tryWriteFile(File(root, "Downloads/$REPORT_NAME"), bytes)
            }
        } catch (_: Throwable) {
        }
        try {
            val ext = context.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS)
                ?: context.getExternalFilesDir(null)
            if (ext != null) tryWriteFile(File(ext, REPORT_NAME), bytes)
        } catch (_: Throwable) {
        }
    }

    private fun tryWriteFile(file: File, bytes: ByteArray) {
        try {
            file.parentFile?.mkdirs()
            RandomAccessFile(file, "rw").use { raf ->
                raf.setLength(0)
                raf.write(bytes)
                raf.fd.sync()
            }
            Log.e(TAG, "wrote ${file.absolutePath} (${bytes.size}b)")
        } catch (_: Throwable) {
            try {
                FileOutputStream(file).use { out ->
                    out.write(bytes)
                    out.flush()
                    out.fd.sync()
                }
            } catch (_: Throwable) {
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
        val values = ContentValues().apply {
            put(MediaStore.MediaColumns.DISPLAY_NAME, REPORT_NAME)
            put(MediaStore.MediaColumns.MIME_TYPE, "text/plain")
            put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                put(MediaStore.MediaColumns.IS_PENDING, 1)
            }
        }
        val uri = resolver.insert(collection, values) ?: return false
        try {
            resolver.openOutputStream(uri, "w")?.use { out ->
                out.write(bytes)
                out.flush()
            } ?: return false
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                values.clear()
                values.put(MediaStore.MediaColumns.IS_PENDING, 0)
                resolver.update(uri, values, null, null)
            }
            Log.e(TAG, "MediaStore Downloads/$REPORT_NAME ok")
            return true
        } catch (_: Throwable) {
            try {
                resolver.delete(uri, null, null)
            } catch (_: Throwable) {
            }
            return false
        }
    }

    private fun buildHeader(context: Context, kind: String): String {
        val iso = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss.SSS'Z'", Locale.US).apply {
            timeZone = TimeZone.getTimeZone("UTC")
        }
        val sb = StringBuilder(1024)
        sb.append("=== WebToApp Exported APK Crash Report ===\n")
        sb.append("File: report.txt\n")
        sb.append("Kind: ").append(kind).append('\n')
        sb.append("Time (UTC): ").append(iso.format(Date())).append("\n\n")
        try {
            val pkg = context.packageName
            val pi = if (Build.VERSION.SDK_INT >= 33) {
                context.packageManager.getPackageInfo(pkg, android.content.pm.PackageManager.PackageInfoFlags.of(0))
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
        val sb = StringBuilder(8192)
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
            val sw = StringWriter()
            t.printStackTrace(PrintWriter(sw))
            sw.toString()
        } catch (_: Throwable) {
            t.toString()
        }
    }
}
