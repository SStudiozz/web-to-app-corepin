package com.webtoapp.core.crash

import android.content.ContentValues
import android.content.Context
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import android.util.Log
import java.io.File
import java.io.FileOutputStream
import java.io.PrintWriter
import java.io.StringWriter
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

/**
 * Zero-overhead uncaught exception handler for exported shell APKs.
 * Install once at process start; does nothing until a crash happens.
 * On crash, writes a full report.txt to public Downloads (and app-local backup).
 */
object CrashReportHandler {
    private const val TAG = "CrashReport"
    private const val REPORT_NAME = "report.txt"
    @Volatile private var installed = false

    fun install(appContext: Context) {
        if (installed) return
        synchronized(this) {
            if (installed) return
            val ctx = appContext.applicationContext
            val previous = Thread.getDefaultUncaughtExceptionHandler()
            Thread.setDefaultUncaughtExceptionHandler { thread, throwable ->
                try {
                    writeReport(ctx, thread, throwable)
                } catch (t: Throwable) {
                    try {
                        Log.e(TAG, "Failed to write crash report", t)
                    } catch (_: Throwable) {
                    }
                } finally {
                    try {
                        previous?.uncaughtException(thread, throwable)
                    } catch (_: Throwable) {
                        try {
                            // Last resort: kill process so system still records the crash
                            android.os.Process.killProcess(android.os.Process.myPid())
                            System.exit(10)
                        } catch (_: Throwable) {
                        }
                    }
                }
            }
            installed = true
            Log.i(TAG, "Crash report handler installed (Downloads/$REPORT_NAME on failure)")
        }
    }

    private fun writeReport(context: Context, thread: Thread, throwable: Throwable) {
        val body = buildReport(context, thread, throwable)
        val bytes = body.toByteArray(Charsets.UTF_8)

        // 1) Always write app-private backup first (most reliable, no permission)
        try {
            val privateFile = File(context.filesDir, REPORT_NAME)
            FileOutputStream(privateFile).use { out ->
                out.write(bytes)
                out.flush()
                out.fd.sync()
            }
            Log.e(TAG, "Crash report written to ${privateFile.absolutePath}")
        } catch (t: Throwable) {
            Log.e(TAG, "Private report write failed", t)
        }

        // 2) Public Downloads via MediaStore (API 29+) — no runtime permission needed
        var publicOk = false
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            try {
                publicOk = writeViaMediaStore(context, bytes)
            } catch (t: Throwable) {
                Log.e(TAG, "MediaStore Downloads write failed", t)
            }
        }

        // 3) Legacy public Downloads path (works when WRITE_EXTERNAL_STORAGE is granted / pre-Q)
        if (!publicOk) {
            try {
                val dir = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS)
                if (dir != null) {
                    if (!dir.exists()) dir.mkdirs()
                    val file = File(dir, REPORT_NAME)
                    FileOutputStream(file).use { out ->
                        out.write(bytes)
                        out.flush()
                        out.fd.sync()
                    }
                    publicOk = true
                    Log.e(TAG, "Crash report written to ${file.absolutePath}")
                }
            } catch (t: Throwable) {
                Log.e(TAG, "Legacy Downloads write failed", t)
            }
        }

        // 4) App external files Downloads-style fallback
        if (!publicOk) {
            try {
                val ext = context.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS)
                    ?: context.getExternalFilesDir(null)
                if (ext != null) {
                    if (!ext.exists()) ext.mkdirs()
                    val file = File(ext, REPORT_NAME)
                    FileOutputStream(file).use { out ->
                        out.write(bytes)
                        out.flush()
                        out.fd.sync()
                    }
                    Log.e(TAG, "Crash report written to ${file.absolutePath}")
                }
            } catch (t: Throwable) {
                Log.e(TAG, "External files report write failed", t)
            }
        }
    }

    private fun writeViaMediaStore(context: Context, bytes: ByteArray): Boolean {
        val resolver = context.contentResolver

        // Remove any previous report.txt in Downloads so the name stays exact
        try {
            val collection = MediaStore.Downloads.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY)
            resolver.delete(
                collection,
                "${MediaStore.Downloads.DISPLAY_NAME}=?",
                arrayOf(REPORT_NAME)
            )
        } catch (_: Throwable) {
        }

        val values = ContentValues().apply {
            put(MediaStore.Downloads.DISPLAY_NAME, REPORT_NAME)
            put(MediaStore.Downloads.MIME_TYPE, "text/plain")
            put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS)
            put(MediaStore.Downloads.IS_PENDING, 1)
        }

        val collection = MediaStore.Downloads.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY)
        val uri = resolver.insert(collection, values) ?: return false
        try {
            resolver.openOutputStream(uri, "w")?.use { out ->
                out.write(bytes)
                out.flush()
            } ?: return false
            values.clear()
            values.put(MediaStore.Downloads.IS_PENDING, 0)
            resolver.update(uri, values, null, null)
            Log.e(TAG, "Crash report written to Downloads/$REPORT_NAME via MediaStore ($uri)")
            return true
        } catch (t: Throwable) {
            try {
                resolver.delete(uri, null, null)
            } catch (_: Throwable) {
            }
            throw t
        }
    }

    private fun buildReport(context: Context, thread: Thread, throwable: Throwable): String {
        val sb = StringBuilder(8192)
        val iso = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss.SSS'Z'", Locale.US).apply {
            timeZone = TimeZone.getTimeZone("UTC")
        }

        sb.appendLine("=== WebToApp Exported APK Crash Report ===")
        sb.appendLine("File: report.txt")
        sb.appendLine("Time (UTC): ${iso.format(Date())}")
        sb.appendLine()

        // App / package
        try {
            val pm = context.packageManager
            val pkg = context.packageName
            val pi = if (Build.VERSION.SDK_INT >= 33) {
                pm.getPackageInfo(pkg, android.content.pm.PackageManager.PackageInfoFlags.of(0))
            } else {
                @Suppress("DEPRECATION")
                pm.getPackageInfo(pkg, 0)
            }
            val versionName = pi.versionName ?: "?"
            val versionCode = if (Build.VERSION.SDK_INT >= 28) pi.longVersionCode else {
                @Suppress("DEPRECATION")
                pi.versionCode.toLong()
            }
            sb.appendLine("Package: $pkg")
            sb.appendLine("Version: $versionName ($versionCode)")
        } catch (t: Throwable) {
            sb.appendLine("Package: ${context.packageName} (info unavailable: ${t.message})")
        }

        // Process / thread
        try {
            val processName = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                android.app.Application.getProcessName()
            } else {
                "?"
            }
            sb.appendLine("Process: $processName (pid=${android.os.Process.myPid()})")
        } catch (_: Throwable) {
            sb.appendLine("Process: pid=${android.os.Process.myPid()}")
        }
        sb.appendLine("Thread: ${thread.name} (id=${thread.id}, state=${thread.state})")
        sb.appendLine()

        // Device
        sb.appendLine("--- Device ---")
        sb.appendLine("Manufacturer: ${Build.MANUFACTURER}")
        sb.appendLine("Brand: ${Build.BRAND}")
        sb.appendLine("Model: ${Build.MODEL}")
        sb.appendLine("Device: ${Build.DEVICE}")
        sb.appendLine("Product: ${Build.PRODUCT}")
        sb.appendLine("Hardware: ${Build.HARDWARE}")
        sb.appendLine("Board: ${Build.BOARD}")
        sb.appendLine("Android: ${Build.VERSION.RELEASE} (SDK ${Build.VERSION.SDK_INT})")
        sb.appendLine("Incremental: ${Build.VERSION.INCREMENTAL}")
        sb.appendLine("Supported ABIs: ${Build.SUPPORTED_ABIS.joinToString()}")
        sb.appendLine()

        // Memory snapshot
        try {
            val rt = Runtime.getRuntime()
            val used = (rt.totalMemory() - rt.freeMemory()) / 1024
            val total = rt.totalMemory() / 1024
            val max = rt.maxMemory() / 1024
            sb.appendLine("--- Memory (KB) ---")
            sb.appendLine("Used: $used  Total: $total  Max: $max")
            sb.appendLine()
        } catch (_: Throwable) {
        }

        // Full exception chain
        sb.appendLine("--- Exception ---")
        sb.appendLine(throwable.javaClass.name + ": " + (throwable.message ?: ""))
        sb.appendLine()
        sb.appendLine(stackTraceString(throwable))

        var cause = throwable.cause
        var depth = 0
        while (cause != null && depth < 8) {
            sb.appendLine()
            sb.appendLine("--- Caused by (${depth + 1}) ---")
            sb.appendLine(cause.javaClass.name + ": " + (cause.message ?: ""))
            sb.appendLine(stackTraceString(cause))
            cause = cause.cause
            depth++
        }

        // Suppressed
        try {
            val suppressed = throwable.suppressed
            if (suppressed.isNotEmpty()) {
                sb.appendLine()
                sb.appendLine("--- Suppressed ---")
                for (s in suppressed) {
                    sb.appendLine(s.javaClass.name + ": " + (s.message ?: ""))
                    sb.appendLine(stackTraceString(s))
                }
            }
        } catch (_: Throwable) {
        }

        sb.appendLine()
        sb.appendLine("=== End of report ===")
        return sb.toString()
    }

    private fun stackTraceString(t: Throwable): String {
        val sw = StringWriter()
        t.printStackTrace(PrintWriter(sw))
        return sw.toString()
    }
}
