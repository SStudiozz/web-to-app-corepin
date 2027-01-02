#include <jni.h>
#include <unistd.h>
#include <sched.h>
#include <pthread.h>
#include <sys/syscall.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>
#include <fstream>
#include <sstream>
#include <algorithm>
#include <atomic>
#include <android/log.h>

#define LOG_TAG "WTACorePin"
#define ALOGE(...) __android_log_print(ANDROID_LOG_ERROR, LOG_TAG, __VA_ARGS__)
#define ALOGI(...) __android_log_print(ANDROID_LOG_INFO, LOG_TAG, __VA_ARGS__)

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
    while (!out.empty() && (out.back() == '\n' || out.back() == '\r' || out.back() == ' '))
        out.pop_back();
    return !out.empty();
}

static long read_long(const std::string& path) {
    std::string s;
    if (!read_file(path, s)) return 0;
    return std::strtol(s.c_str(), nullptr, 10);
}

static int cpu_count() {
    int n = static_cast<int>(sysconf(_SC_NPROCESSORS_CONF));
    if (n <= 0) n = static_cast<int>(sysconf(_SC_NPROCESSORS_ONLN));
    return n > 0 ? n : 1;
}

static long max_freq_khz(int cpu) {
    char path[192];
    long v = 0;
    std::snprintf(path, sizeof(path),
        "/sys/devices/system/cpu/cpu%d/cpufreq/cpuinfo_max_freq", cpu);
    v = read_long(path);
    if (v > 0) return v;
    std::snprintf(path, sizeof(path),
        "/sys/devices/system/cpu/cpu%d/cpufreq/scaling_max_freq", cpu);
    v = read_long(path);
    if (v > 0) return v;
    for (int p = 0; p < 8; p++) {
        std::snprintf(path, sizeof(path),
            "/sys/devices/system/cpu/cpufreq/policy%d/related_cpus", p);
        std::string related;
        if (!read_file(path, related)) continue;
        bool mine = false;
        std::istringstream iss(related);
        std::string tok;
        while (iss >> tok) {
            auto dash = tok.find('-');
            if (dash != std::string::npos) {
                int a = std::atoi(tok.c_str());
                int b = std::atoi(tok.c_str() + dash + 1);
                if (cpu >= a && cpu <= b) mine = true;
            } else if (std::atoi(tok.c_str()) == cpu) {
                mine = true;
            }
        }
        if (!mine) continue;
        std::snprintf(path, sizeof(path),
            "/sys/devices/system/cpu/cpufreq/policy%d/cpuinfo_max_freq", p);
        v = read_long(path);
        if (v > 0) return v;
        std::snprintf(path, sizeof(path),
            "/sys/devices/system/cpu/cpufreq/policy%d/scaling_max_freq", p);
        v = read_long(path);
        if (v > 0) return v;
    }
    return 0;
}

static long cpu_capacity(int cpu) {
    char path[128];
    std::snprintf(path, sizeof(path),
        "/sys/devices/system/cpu/cpu%d/cpu_capacity", cpu);
    return read_long(path);
}

struct CoreInfo {
    int id;
    long freq_khz;
    long capacity;
    long strength;
};

static std::vector<CoreInfo> scan_all_cores() {
    int n = cpu_count();
    std::vector<CoreInfo> cores;
    cores.reserve(n);
    int freq_ok = 0;
    int cap_ok = 0;
    for (int i = 0; i < n; i++) {
        CoreInfo c;
        c.id = i;
        c.freq_khz = max_freq_khz(i);
        c.capacity = cpu_capacity(i);
        if (c.freq_khz > 0) freq_ok++;
        if (c.capacity > 0) cap_ok++;
        cores.push_back(c);
    }
    for (auto& c : cores) {
        if (freq_ok > 0 && c.freq_khz > 0)
            c.strength = c.freq_khz;
        else if (cap_ok > 0 && c.capacity > 0)
            c.strength = c.capacity;
        else
            c.strength = 0;
    }
    return cores;
}

static std::vector<int> detect_perf_cores() {
    auto cores = scan_all_cores();
    long best = 0;
    for (auto& c : cores) if (c.strength > best) best = c.strength;

    std::vector<int> perf;
    if (best > 0) {
        long threshold = best - (best / 10);
        if (threshold < 1) threshold = best;
        for (auto& c : cores) {
            if (c.strength >= threshold) perf.push_back(c.id);
        }
    }
    // No Helio-style n/2 fallback — empty means leave scheduler free
    return perf;
}

static std::vector<int> detect_little_cores() {
    auto cores = scan_all_cores();
    auto perf = detect_perf_cores();
    std::vector<char> is_perf(cores.size(), 0);
    for (int c : perf) {
        if (c >= 0 && c < (int)cores.size()) is_perf[c] = 1;
    }
    std::vector<int> little;
    for (size_t i = 0; i < cores.size(); i++) {
        if (!is_perf[i]) little.push_back((int)i);
    }
    return little;
}

static std::vector<int> detect_ranked_cores() {
    auto cores = scan_all_cores();
    std::sort(cores.begin(), cores.end(), [](const CoreInfo& a, const CoreInfo& b) {
        if (a.strength != b.strength) return a.strength > b.strength;
        return a.id < b.id;
    });
    std::vector<int> ranked;
    ranked.reserve(cores.size());
    for (auto& c : cores) ranked.push_back(c.id);
    return ranked;
}

static bool pin_tid_to_cores(int tid, const std::vector<int>& cores) {
    if (cores.empty()) {
        return true;
    }
    cpu_set_t set;
    CPU_ZERO(&set);
    int n = cpu_count();
    int added = 0;
    for (int c : cores) {
        if (c >= 0 && c < n) {
            CPU_SET(c, &set);
            added++;
        }
    }
    if (added == 0) return false;
    return sched_setaffinity(tid, sizeof(set), &set) == 0;
}

static bool pin_tid_to_single(int tid, int core) {
    if (core < 0 || core >= cpu_count()) return false;
    cpu_set_t set;
    CPU_ZERO(&set);
    CPU_SET(core, &set);
    return sched_setaffinity(tid, sizeof(set), &set) == 0;
}

static std::atomic<int> g_native_installed{0};

extern "C" JNIEXPORT jboolean JNICALL
Java_com_webtoapp_core_corepin_CorePinNative_nativeInstallCrashHandler(
        JNIEnv* env, jclass, jobjectArray paths) {
    if (g_native_installed.exchange(1) == 1) return JNI_TRUE;
    (void)env;
    (void)paths;
    ALOGE("native crash handler: signal install skipped (report-only JVM/WebView)");
    return JNI_TRUE;
}

extern "C" JNIEXPORT jstring JNICALL
Java_com_webtoapp_core_corepin_CorePinNative_nativeScanCores(JNIEnv* env, jclass) {
    auto cores = scan_all_cores();
    auto perf = detect_perf_cores();
    auto little = detect_little_cores();
    auto ranked = detect_ranked_cores();
    int n = (int)cores.size();

    const char* method = "none";
    int freq_hits = 0, cap_hits = 0;
    for (auto& c : cores) {
        if (c.freq_khz > 0) freq_hits++;
        if (c.capacity > 0) cap_hits++;
    }
    if (freq_hits > 0) method = "cpuinfo_max_freq";
    else if (cap_hits > 0) method = "cpu_capacity";
    else method = "unavailable";

    std::ostringstream json;
    json << "{\"cpuCount\":" << n;
    json << ",\"method\":\"" << method << "\"";
    json << ",\"available\":" << (freq_hits > 0 || cap_hits > 0 ? "true" : "false");

    json << ",\"freqs\":[";
    for (int i = 0; i < n; i++) {
        if (i) json << ",";
        json << cores[i].freq_khz;
    }
    json << "],\"capacities\":[";
    for (int i = 0; i < n; i++) {
        if (i) json << ",";
        json << cores[i].capacity;
    }
    json << "],\"perfCores\":[";
    for (size_t i = 0; i < perf.size(); i++) {
        if (i) json << ",";
        json << perf[i];
    }
    json << "],\"littleCores\":[";
    for (size_t i = 0; i < little.size(); i++) {
        if (i) json << ",";
        json << little[i];
    }
    json << "],\"ranked\":[";
    for (size_t i = 0; i < ranked.size(); i++) {
        if (i) json << ",";
        json << ranked[i];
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

extern "C" JNIEXPORT jboolean JNICALL
Java_com_webtoapp_core_corepin_CorePinNative_nativePinCurrentToCore(JNIEnv*, jclass, jint core) {
    return pin_tid_to_single(current_tid(), core) ? JNI_TRUE : JNI_FALSE;
}

extern "C" JNIEXPORT jint JNICALL
Java_com_webtoapp_core_corepin_CorePinNative_nativeCpuCount(JNIEnv*, jclass) {
    return cpu_count();
}
