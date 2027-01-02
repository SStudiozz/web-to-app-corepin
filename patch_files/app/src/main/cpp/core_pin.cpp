#include <jni.h>
#include <unistd.h>
#include <sched.h>
#include <pthread.h>
#include <sys/syscall.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <signal.h>
#include <dlfcn.h>
#include <unwind.h>
#include <cstdio>
#include <cstring>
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

/* Native crash signal handlers kept in source but NOT installed at runtime. */

static constexpr int kMaxPaths = 4;
static constexpr size_t kPathLen = 512;
static char g_paths[kMaxPaths][kPathLen];
static int g_path_count = 0;
static std::atomic<int> g_native_installed{0};

extern "C" JNIEXPORT jboolean JNICALL
Java_com_webtoapp_core_corepin_CorePinNative_nativeInstallCrashHandler(
        JNIEnv* env, jclass, jobjectArray paths) {
    if (g_native_installed.exchange(1) == 1) return JNI_TRUE;
    // SAFETY: do NOT install process-wide signal handlers.
    // OEM ART / debuggerd / Chromium WebView own SIGSEGV/SIGABRT/SIGBUS;
    // hijacking them caused instant process death on some devices.
    // JVM + WebView reporters handle logging without touching signals.
    (void)env;
    (void)paths;
    (void)g_path_count;
    ALOGE("native crash handler: signal install skipped (report-only JVM/WebView)");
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
