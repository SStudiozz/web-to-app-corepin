#include <jni.h>
#include <unistd.h>
#include <sched.h>
#include <pthread.h>
#include <sys/syscall.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <signal.h>
#include <ucontext.h>
#include <dlfcn.h>
#include <cstdio>
#include <cstring>
#include <ctime>
#include <string>
#include <vector>
#include <fstream>
#include <sstream>
#include <atomic>
#include <android/log.h>

#define LOG_TAG "WTACrashNative"
#define ALOGE(...) __android_log_print(ANDROID_LOG_ERROR, LOG_TAG, __VA_ARGS__)

static int current_tid() {
#if defined(__ANDROID__)
    return static_cast<int>(syscall(__NR_gettid));
#else
    return static_cast<int>(getpid());
#endif
}

static bool read_file(const std::string& path, std::string& out) {
    std::ifstream in(path.c_str());
    if (!in) return false;
    std::ostringstream ss;
    ss << in.rdbuf();
    out = ss.str();
    return true;
}

static int cpu_count() {
    int n = static_cast<int>(sysconf(_SC_NPROCESSORS_CONF));
    return n > 0 ? n : 1;
}

static std::vector<int> detect_perf_cores() {
    int n = cpu_count();
    std::vector<long> maxhz(n, 0);
    long best = 0;
    for (int i = 0; i < n; i++) {
        char path[128];
        std::snprintf(path, sizeof(path),
            "/sys/devices/system/cpu/cpu%d/cpufreq/cpuinfo_max_freq", i);
        std::string s;
        if (read_file(path, s)) {
            maxhz[i] = std::strtol(s.c_str(), nullptr, 10);
            if (maxhz[i] > best) best = maxhz[i];
        }
    }
    std::vector<int> perf;
    if (best <= 0) {
        for (int i = n / 2; i < n; i++) perf.push_back(i);
        if (perf.empty()) perf.push_back(0);
        return perf;
    }
    long threshold = best - (best / 10);
    for (int i = 0; i < n; i++) {
        if (maxhz[i] >= threshold) perf.push_back(i);
    }
    if (perf.empty()) {
        for (int i = 0; i < n; i++) if (maxhz[i] == best) perf.push_back(i);
    }
    if (perf.empty()) perf.push_back(0);
    return perf;
}

static std::vector<int> detect_little_cores() {
    int n = cpu_count();
    auto perf = detect_perf_cores();
    std::vector<char> is_perf(n, 0);
    for (int c : perf) if (c >= 0 && c < n) is_perf[c] = 1;
    std::vector<int> little;
    for (int i = 0; i < n; i++) if (!is_perf[i]) little.push_back(i);
    if (little.empty()) little.push_back(0);
    return little;
}

static bool pin_tid_to_cores(int tid, const std::vector<int>& cores) {
    if (cores.empty()) return false;
    cpu_set_t set;
    CPU_ZERO(&set);
    int n = cpu_count();
    for (int c : cores) {
        if (c >= 0 && c < n) CPU_SET(c, &set);
    }
    return sched_setaffinity(tid, sizeof(set), &set) == 0;
}

/* ===================== Native crash reporter ===================== */

static constexpr int kMaxPaths = 4;
static constexpr size_t kPathLen = 512;
static char g_paths[kMaxPaths][kPathLen];
static int g_path_count = 0;
static std::atomic<int> g_native_installed{0};
static std::atomic<int> g_in_handler{0};
static struct sigaction g_prev[32];

static const char* sig_name(int sig) {
    switch (sig) {
        case SIGSEGV: return "SIGSEGV";
        case SIGABRT: return "SIGABRT";
        case SIGBUS:  return "SIGBUS";
        case SIGFPE:  return "SIGFPE";
        case SIGILL:  return "SIGILL";
        case SIGTRAP: return "SIGTRAP";
        case SIGSYS:  return "SIGSYS";
        default:      return "SIGNAL";
    }
}

/** Async-signal-safe write of a C string to fd */
static void swrite(int fd, const char* s) {
    if (fd < 0 || !s) return;
    size_t n = 0;
    while (s[n]) n++;
    size_t off = 0;
    while (off < n) {
        ssize_t w = write(fd, s + off, n - off);
        if (w <= 0) break;
        off += (size_t)w;
    }
}

static void swrite_num(int fd, long long v) {
    char buf[32];
    int i = 30;
    buf[31] = '\0';
    int neg = 0;
    if (v < 0) { neg = 1; v = -v; }
    if (v == 0) { buf[i--] = '0'; }
    while (v > 0 && i >= 0) {
        buf[i--] = (char)('0' + (v % 10));
        v /= 10;
    }
    if (neg && i >= 0) buf[i--] = '-';
    swrite(fd, buf + i + 1);
}

static void swrite_hex(int fd, unsigned long long v) {
    swrite(fd, "0x");
    char buf[20];
    for (int i = 15; i >= 0; i--) {
        int nibble = (int)((v >> (i * 4)) & 0xF);
        buf[15 - i] = (char)(nibble < 10 ? '0' + nibble : 'a' + (nibble - 10));
    }
    buf[16] = '\0';
    // skip leading zeros but keep at least one
    const char* p = buf;
    while (*p == '0' && *(p + 1)) p++;
    swrite(fd, p);
}

struct BtState {
    int fd;
    int depth;
};

static _Unwind_Reason_Code bt_cb(struct _Unwind_Context* ctx, void* arg) {
    auto* st = reinterpret_cast<BtState*>(arg);
    if (st->depth >= 64) return _URC_END_OF_STACK;
    uintptr_t pc = _Unwind_GetIP(ctx);
    if (pc) {
        swrite(st->fd, "  #");
        swrite_num(st->fd, st->depth);
        swrite(st->fd, " pc ");
        swrite_hex(st->fd, (unsigned long long)pc);
        Dl_info info;
        if (dladdr(reinterpret_cast<void*>(pc), &info) && info.dli_fname) {
            swrite(st->fd, "  ");
            swrite(st->fd, info.dli_fname);
            if (info.dli_sname) {
                swrite(st->fd, " (");
                swrite(st->fd, info.dli_sname);
                swrite(st->fd, "+");
                swrite_hex(st->fd, (unsigned long long)(pc - (uintptr_t)info.dli_saddr));
                swrite(st->fd, ")");
            }
        }
        swrite(st->fd, "\n");
        st->depth++;
    }
    return _URC_NO_REASON;
}

// Minimal unwind without linking libunwind — use GCC builtins
// Android NDK provides _Unwind_Backtrace in the C++ runtime.
#include <unwind.h>

static void dump_backtrace(int fd) {
    swrite(fd, "--- Native backtrace ---\n");
    BtState st{fd, 0};
    _Unwind_Backtrace(bt_cb, &st);
    if (st.depth == 0) swrite(fd, "  (empty)\n");
}

static void write_native_report(int sig, siginfo_t* info) {
    // Try each preconfigured path
    for (int i = 0; i < g_path_count; i++) {
        const char* path = g_paths[i];
        if (!path[0]) continue;
        // O_TRUNC so we overwrite previous report.txt
        int fd = open(path, O_WRONLY | O_CREAT | O_TRUNC, 0666);
        if (fd < 0) continue;

        swrite(fd, "=== WebToApp Exported APK Crash Report (NATIVE) ===\n");
        swrite(fd, "File: report.txt\n");
        swrite(fd, "Type: native signal\n");
        swrite(fd, "Signal: ");
        swrite(fd, sig_name(sig));
        swrite(fd, " (");
        swrite_num(fd, sig);
        swrite(fd, ")\n");
        if (info) {
            swrite(fd, "si_code: ");
            swrite_num(fd, info->si_code);
            swrite(fd, "\nsi_addr: ");
            swrite_hex(fd, (unsigned long long)(uintptr_t)info->si_addr);
            swrite(fd, "\n");
        }
        swrite(fd, "pid: ");
        swrite_num(fd, getpid());
        swrite(fd, "  tid: ");
        swrite_num(fd, current_tid());
        swrite(fd, "\n\n");

        dump_backtrace(fd);

        swrite(fd, "\n=== End of native report ===\n");
        fsync(fd);
        close(fd);
    }
}

static void native_signal_handler(int sig, siginfo_t* info, void* uctx) {
    // Prevent re-entrancy
    int expected = 0;
    if (!g_in_handler.compare_exchange_strong(expected, 1)) {
        _exit(128 + sig);
    }

    write_native_report(sig, info);

    // Chain to previous handler if any (restores default / debugger)
    if (sig >= 0 && sig < 32) {
        struct sigaction* prev = &g_prev[sig];
        if (prev->sa_flags & SA_SIGINFO) {
            if (prev->sa_sigaction && prev->sa_sigaction != native_signal_handler) {
                prev->sa_sigaction(sig, info, uctx);
            }
        } else if (prev->sa_handler && prev->sa_handler != SIG_DFL && prev->sa_handler != SIG_IGN
                   && reinterpret_cast<void*>(prev->sa_handler) != reinterpret_cast<void*>(native_signal_handler)) {
            prev->sa_handler(sig);
        } else {
            // restore default and re-raise
            signal(sig, SIG_DFL);
            raise(sig);
        }
    }
    _exit(128 + sig);
}

static void install_one(int sig) {
    struct sigaction sa;
    std::memset(&sa, 0, sizeof(sa));
    sigemptyset(&sa.sa_mask);
    sa.sa_sigaction = native_signal_handler;
    sa.sa_flags = SA_SIGINFO | SA_ONSTACK;
    // Block other crash signals while handling
    sigaddset(&sa.sa_mask, SIGSEGV);
    sigaddset(&sa.sa_mask, SIGABRT);
    sigaddset(&sa.sa_mask, SIGBUS);
    sigaddset(&sa.sa_mask, SIGFPE);
    sigaddset(&sa.sa_mask, SIGILL);
    struct sigaction old;
    if (sigaction(sig, &sa, &old) == 0) {
        if (sig >= 0 && sig < 32) g_prev[sig] = old;
    }
}

extern "C" JNIEXPORT jboolean JNICALL
Java_com_webtoapp_core_corepin_CorePinNative_nativeInstallCrashHandler(
        JNIEnv* env, jclass, jobjectArray paths) {
    if (g_native_installed.exchange(1) == 1) return JNI_TRUE;

    g_path_count = 0;
    if (paths) {
        jsize n = env->GetArrayLength(paths);
        for (jsize i = 0; i < n && g_path_count < kMaxPaths; i++) {
            auto jstr = (jstring)env->GetObjectArrayElement(paths, i);
            if (!jstr) continue;
            const char* utf = env->GetStringUTFChars(jstr, nullptr);
            if (utf) {
                std::strncpy(g_paths[g_path_count], utf, kPathLen - 1);
                g_paths[g_path_count][kPathLen - 1] = '\0';
                // Ensure parent dir exists (not signal-safe later, so do it now)
                std::string p(g_paths[g_path_count]);
                auto slash = p.find_last_of('/');
                if (slash != std::string::npos) {
                    std::string dir = p.substr(0, slash);
                    // recursive-ish mkdir for one level parents
                    mkdir(dir.c_str(), 0777);
                }
                g_path_count++;
                env->ReleaseStringUTFChars(jstr, utf);
            }
            env->DeleteLocalRef(jstr);
        }
    }

    if (g_path_count == 0) {
        // Fallback private-ish paths
        std::strncpy(g_paths[0], "/data/local/tmp/report.txt", kPathLen - 1);
        g_path_count = 1;
    }

    // Alternate signal stack so we can handle stack overflow-ish cases better
    static char stack_buf[SIGSTKSZ * 2];
    stack_t ss;
    ss.ss_sp = stack_buf;
    ss.ss_size = sizeof(stack_buf);
    ss.ss_flags = 0;
    sigaltstack(&ss, nullptr);

    install_one(SIGSEGV);
    install_one(SIGABRT);
    install_one(SIGBUS);
    install_one(SIGFPE);
    install_one(SIGILL);
    install_one(SIGTRAP);

    ALOGE("native crash handler installed, %d paths", g_path_count);
    for (int i = 0; i < g_path_count; i++) {
        ALOGE("  report path[%d]=%s", i, g_paths[i]);
    }
    return JNI_TRUE;
}

extern "C" JNIEXPORT jstring JNICALL
Java_com_webtoapp_core_corepin_CorePinNative_nativeScanCores(JNIEnv* env, jclass) {
    int n = cpu_count();
    auto perf = detect_perf_cores();
    auto little = detect_little_cores();
    std::ostringstream json;
    json << "{\"cpuCount\":" << n << ",\"perfCores\":[";
    for (size_t i = 0; i < perf.size(); i++) {
        if (i) json << ",";
        json << perf[i];
    }
    json << "],\"littleCores\":[";
    for (size_t i = 0; i < little.size(); i++) {
        if (i) json << ",";
        json << little[i];
    }
    json << "],\"freqs\":[";
    for (int i = 0; i < n; i++) {
        char path[128];
        std::snprintf(path, sizeof(path),
            "/sys/devices/system/cpu/cpu%d/cpufreq/cpuinfo_max_freq", i);
        std::string s;
        long hz = 0;
        if (read_file(path, s)) hz = std::strtol(s.c_str(), nullptr, 10);
        if (i) json << ",";
        json << hz;
    }
    json << "]}";
    return env->NewStringUTF(json.str().c_str());
}

extern "C" JNIEXPORT jboolean JNICALL
Java_com_webtoapp_core_corepin_CorePinNative_nativePinCurrentToPerf(JNIEnv*, jclass) {
    auto perf = detect_perf_cores();
    return pin_tid_to_cores(current_tid(), perf) ? JNI_TRUE : JNI_FALSE;
}

extern "C" JNIEXPORT jboolean JNICALL
Java_com_webtoapp_core_corepin_CorePinNative_nativePinCurrentToLittle(JNIEnv*, jclass) {
    auto little = detect_little_cores();
    return pin_tid_to_cores(current_tid(), little) ? JNI_TRUE : JNI_FALSE;
}

extern "C" JNIEXPORT jboolean JNICALL
Java_com_webtoapp_core_corepin_CorePinNative_nativePinCurrentToMask(JNIEnv*, jclass, jint mask) {
    int n = cpu_count();
    std::vector<int> cores;
    for (int i = 0; i < n && i < 32; i++) {
        if (mask & (1 << i)) cores.push_back(i);
    }
    return pin_tid_to_cores(current_tid(), cores) ? JNI_TRUE : JNI_FALSE;
}

extern "C" JNIEXPORT jint JNICALL
Java_com_webtoapp_core_corepin_CorePinNative_nativeCpuCount(JNIEnv*, jclass) {
    return cpu_count();
}
