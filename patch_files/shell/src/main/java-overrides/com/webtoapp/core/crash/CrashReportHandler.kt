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
import java.io.RandomAccessFile
import java.io.StringWriter
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

/**
 * Uncaught exception handler for exported shell APKs.
 * Install as early as possible. On crash writes report.txt to Downloads + backups.
 * Intentionally minimal and defensive — never throws out of the handler path.
 */
object CrashReportHandler {
    private const val TAG = "WTACrashReport"
    private const val REPORT_NAME = "report.txt"

    @Volatile private var installed = false
    @Volatile private var appCtx: Context? = null

    /** Call with Application (or base context). Safe to call multiple times. */
    fun install(context: Context?) {
        if (context == null) return
        try {
            // Prefer the Application instance itself; applicationContext can be null in attachBaseContext
            val ctx = try {
                context.applicationContext ?: context
            } catch (_: Throwable) {
                context
            }
            appCtx = ctx
            if (installed) return
            synchronized(this) {
                if (installed) return
                val previous = Thread.getDefaultUncaughtExceptionHandler()
                Thread.setDefaultUncaughtExceptionHandler { thread, throwable ->
                    try {
                        val c = appCtx ?: ctx
                        writeReport(c, thread, throwable)
                    } catch (_: Throwable) {
                        // never throw from crash path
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
                installed = true
                try {
                    Log.e(TAG, "handler installed — will write Downloads/$REPORT_NAME on crash")
                } catch (_: Throwable) {
                }
            }
        } catch (_: Throwable) {
        }
    }

    private fun writeReport(context: Context, thread: Thread, throwable: Throwable) {
        val body = try {
            buildReport(context, thread, throwable)
        } catch (t: Throwable) {
            "CRASH REPORT BUILD FAILED\n${t.message}\n${throwable}\n"
        }
        val bytes = try {
            body.toByteArray(Charsets.UTF_8)
        } catch (_: Throwable) {
            body.toByteArray()
        }

        // Write EVERY candidate path — do not stop at first success.
        // User asked specifically for Downloads/report.txt; private backups are insurance.

        // A) App-private files (always allowed)
        tryWriteFile(File(context.filesDir, REPORT_NAME), bytes)
        try {
            tryWriteFile(File(context.cacheDir, REPORT_NAME), bytes)
        } catch (_: Throwable) {
        }

        // B) MediaStore Downloads (API 29+) — no runtime permission for app-owned inserts
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            try {
                writeViaMediaStore(context, bytes)
            } catch (t: Throwable) {
                try {
                    Log.e(TAG, "MediaStore failed", t)
                } catch (_: Throwable) {
                }
            }
        }

        // C) Legacy public Downloads + /sdcard/Download
        val publicCandidates = ArrayList<File>(4)
        try {
            val d = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS)
            if (d != null) publicCandidates.add(File(d, REPORT_NAME))
        } catch (_: Throwable) {
        }
        try {
            val root = Environment.getExternalStorageDirectory()
            if (root != null) {
                publicCandidates.add(File(root, "Download/$REPORT_NAME"))
                publicCandidates.add(File(root, "Downloads/$REPORT_NAME"))
            }
        } catch (_: Throwable) {
        }
        for (f in publicCandidates) {
            tryWriteFile(f, bytes)
        }

        // D) App-specific external
        try {
            val ext = context.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS)
                ?: context.getExternalFilesDir(null)
            if (ext != null) tryWriteFile(File(ext, REPORT_NAME), bytes)
        } catch (_: Throwable) {
        }

        try {
            Log.e(TAG, "crash report write pass finished")
        } catch (_: Throwable) {
        }
    }

    private fun tryWriteFile(file: File, bytes: ByteArray) {
        try {
            val parent = file.parentFile
            if (parent != null && !parent.exists()) parent.mkdirs()
            // RandomAccessFile + fd.sync is more reliable mid-crash than streams alone
            RandomAccessFile(file, "rw").use { raf ->
                raf.setLength(0)
                raf.write(bytes)
                raf.fd.sync()
            }
            try {
                Log.e(TAG, "wrote ${file.absolutePath} (${bytes.size} bytes)")
            } catch (_: Throwable) {
            }
        } catch (t: Throwable) {
            try {
                // second attempt with plain FOS
                FileOutputStream(file).use { out ->
                    out.write(bytes)
                    out.flush()
                    out.fd.sync()
                }
                Log.e(TAG, "wrote(fos) ${file.absolutePath}")
            } catch (t2: Throwable) {
                try {
                    Log.e(TAG, "write failed ${file.absolutePath}: ${t2.message}")
                } catch (_: Throwable) {
                }
            }
        }
    }

    private fun writeViaMediaStore(context: Context, bytes: ByteArray): Boolean {
        val resolver = context.contentResolver
        try {
            val collection = MediaStore.Downloads.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY)
            // delete prior report.txt so name stays exact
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
                } ?: run {
                    resolver.delete(uri, null, null)
                    return false
                }
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                    values.clear()
                    values.put(MediaStore.MediaColumns.IS_PENDING, 0)
                    resolver.update(uri, values, null, null)
                }
                Log.e(TAG, "MediaStore Downloads/$REPORT_NAME ok uri=$uri")
                return true
            } catch (t: Throwable) {
                try {
                    resolver.delete(uri, null, null)
                } catch (_: Throwable) {
                }
                throw t
            }
        } catch (t: Throwable) {
            Log.e(TAG, "MediaStore path failed", t)
            return false
        }
    }

    private fun buildReport(context: Context, thread: Thread, throwable: Throwable): String {
        val sb = StringBuilder(8192)
        val iso = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss.SSS'Z'", Locale.US).apply {
            timeZone = TimeZone.getTimeZone("UTC")
        }
        sb.append("=== WebToApp Exported APK Crash Report ===\n")
        sb.append("File: report.txt\n")
        sb.append("Time (UTC): ").append(iso.format(Date())).append('\n').append('\n')

        try {
            val pkg = context.packageName
            val pm = context.packageManager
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
            sb.append("Package: ").append(pkg).append('\n')
            sb.append("Version: ").append(versionName).append(" (").append(versionCode).append(")\n")
        } catch (t: Throwable) {
            sb.append("Package: ").append(context.packageName)
                .append(" (info unavailable: ").append(t.message).append(")\n")
        }

        try {
            val processName = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                android.app.Application.getProcessName()
            } else "?"
            sb.append("Process: ").append(processName)
                .append(" (pid=").append(android.os.Process.myPid()).append(")\n")
        } catch (_: Throwable) {
            sb.append("Process: pid=").append(android.os.Process.myPid()).append('\n')
        }
        sb.append("Thread: ").append(thread.name)
            .append(" (id=").append(thread.id)
            .append(", state=").append(thread.state).append(")\n\n")

        sb.append("--- Device ---\n")
        sb.append("Manufacturer: ").append(Build.MANUFACTURER).append('\n')
        sb.append("Brand: ").append(Build.BRAND).append('\n')
        sb.append("Model: ").append(Build.MODEL).append('\n')
        sb.append("Device: ").append(Build.DEVICE).append('\n')
        sb.append("Product: ").append(Build.PRODUCT).append('\n')
        sb.append("Hardware: ").append(Build.HARDWARE).append('\n')
        sb.append("Android: ").append(Build.VERSION.RELEASE)
            .append(" (SDK ").append(Build.VERSION.SDK_INT).append(")\n")
        sb.append("ABIs: ").append(Build.SUPPORTED_ABIS.joinToString()).append("\n\n")

        try {
            val rt = Runtime.getRuntime()
            sb.append("--- Memory (KB) ---\n")
            sb.append("Used: ").append((rt.totalMemory() - rt.freeMemory()) / 1024)
            sb.append("  Total: ").append(rt.totalMemory() / 1024)
            sb.append("  Max: ").append(rt.maxMemory() / 1024).append("\n\n")
        } catch (_: Throwable) {
        }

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

        try {
            val suppressed = throwable.suppressed
            if (suppressed.isNotEmpty()) {
                sb.append("\n--- Suppressed ---\n")
                for (s in suppressed) {
                    sb.append(s.javaClass.name).append(": ").append(s.message ?: "").append('\n')
                    sb.append(stackTraceString(s))
                }
            }
        } catch (_: Throwable) {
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
