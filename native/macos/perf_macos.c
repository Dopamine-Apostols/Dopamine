/*
 * DopamineBH macOS Performance Backend (Apple Silicon ARM64 & Intel x86_64)
 */
#include <stdint.h>
#include <stdio.h>
#include <unistd.h>
#include <signal.h>
#include <execinfo.h>
#include <pthread.h>
#include <sys/socket.h>
#include <mach/mach.h>
#include <mach/mach_time.h>
#include <mach/thread_policy.h>
#include <CoreFoundation/CoreFoundation.h>
#include <IOKit/IOKitLib.h>
#include "../common/dopamine_perf.h"

static mach_timebase_info_data_t g_timebase = {0, 0};
static pthread_once_t g_timebase_once = PTHREAD_ONCE_INIT;

static void init_timebase_once(void) {
    mach_timebase_info(&g_timebase);
}

static inline void init_timebase(void) {
    pthread_once(&g_timebase_once, init_timebase_once);
}

static inline uint64_t ns_to_mach(uint64_t ns) {
    init_timebase();
    return (uint64_t)(((__uint128_t)ns * g_timebase.denom) / g_timebase.numer);
}

uint64_t dopamine_platform_now_ns(void) {
    init_timebase();
    uint64_t t = mach_absolute_time();
    return (uint64_t)(((__uint128_t)t * g_timebase.numer) / g_timebase.denom);
}

static inline void macos_cpu_relax(void) {
#if defined(__aarch64__)
    __asm__ __volatile__("yield");
#elif defined(__x86_64__) || defined(__i386__)
    __asm__ __volatile__("pause");
#endif
}

void dopamine_platform_sleep_until_ns(uint64_t sleep_target_ns, uint64_t now_ns) {
    (void)now_ns;
    mach_wait_until(ns_to_mach(sleep_target_ns));
}

void dopamine_platform_spin_until_ns(uint64_t deadline_ns) {
    uint64_t target_mach = ns_to_mach(deadline_ns);
    while (mach_absolute_time() < target_mach) {
        macos_cpu_relax();
    }
}

double dopamine_platform_default_overshoot_ns(void) {
    /* Interactive QoS / time-constraint threads wake tightly via mach_wait_until */
    return 450000.0;
}

double dopamine_platform_min_tail_ns(void) {
    return 200000.0;
}

double dopamine_platform_max_tail_ns(void) {
    return 1500000.0;
}

static void macos_crash_handler(int sig) {
    void *frames[32];
    int n = backtrace(frames, 32);
    char msg[64] = "\n=== DOPAMINE CRASH signal ";
    size_t pos = 27;
    int s = sig < 0 ? 0 : sig;
    char digits[12];
    int nd = 0;
    do { digits[nd++] = (char)('0' + (s % 10)); s /= 10; } while (s > 0 && nd < 12);
    while (nd > 0 && pos < sizeof(msg) - 6) msg[pos++] = digits[--nd];
    msg[pos++] = ' '; msg[pos++] = '='; msg[pos++] = '='; msg[pos++] = '='; msg[pos++] = '\n';
    (void)!write(STDERR_FILENO, msg, pos);
    backtrace_symbols_fd(frames, n, STDERR_FILENO);
    _exit(128 + sig);
}

int dopamine_platform_boost_thread(int realtime_hint) {
    static int installed_sig = 0;
    if (!installed_sig) {
        installed_sig = 1;
        signal(SIGSEGV, macos_crash_handler);
        signal(SIGBUS, macos_crash_handler);
        signal(SIGILL, macos_crash_handler);
        signal(SIGABRT, macos_crash_handler);
    }
    int rc = pthread_set_qos_class_self_np(QOS_CLASS_USER_INTERACTIVE, 0);
    if (realtime_hint) {
        init_timebase();
        thread_time_constraint_policy_data_t policy;
        policy.period = (uint32_t)ns_to_mach(4166667ULL);       /* 240Hz base cadence */
        policy.computation = (uint32_t)ns_to_mach(1500000ULL);  /* 1.5ms budget */
        policy.constraint = (uint32_t)ns_to_mach(3500000ULL);   /* 3.5ms max deadline */
        policy.preemptible = TRUE;
        kern_return_t kr = thread_policy_set(pthread_mach_thread_np(pthread_self()), THREAD_TIME_CONSTRAINT_POLICY,
                                             (thread_policy_t)&policy, THREAD_TIME_CONSTRAINT_POLICY_COUNT);
        if (kr == KERN_SUCCESS) return 1;
    }
    return rc == 0 ? 1 : 0;
}

void dopamine_platform_set_low_priority(void) {
    pthread_set_qos_class_self_np(QOS_CLASS_BACKGROUND, 0);
}

int dopamine_platform_cpu_count(void) {
    long n = sysconf(_SC_NPROCESSORS_ONLN);
    return n > 0 ? (int)n : 4;
}

int dopamine_platform_tune_socket_extra(int fd) {
#if defined(SO_NET_SERVICE_TYPE) && defined(NET_SERVICE_TYPE_RV)
    int svc = NET_SERVICE_TYPE_RV;
    if (setsockopt(fd, SOL_SOCKET, SO_NET_SERVICE_TYPE, &svc, sizeof(svc)) == 0) return 16;
#else
    (void)fd;
#endif
    return 0;
}

int dopamine_platform_arch_tag(void) {
#if defined(__aarch64__)
    return 1; /* macOS Apple Silicon ARM64 native */
#else
    return 2; /* macOS x86_64 */
#endif
}

double dopamine_platform_cpu_percent(void) {
    static uint64_t prev_busy = 0;
    static uint64_t prev_total = 0;
    static int has_prev = 0;

    host_cpu_load_info_data_t info;
    mach_msg_type_number_t count = HOST_CPU_LOAD_INFO_COUNT;
    if (host_statistics(mach_host_self(), HOST_CPU_LOAD_INFO, (host_info_t)&info, &count) != KERN_SUCCESS) {
        return -1.0;
    }
    uint64_t busy = (uint64_t)info.cpu_ticks[CPU_STATE_USER]
                  + (uint64_t)info.cpu_ticks[CPU_STATE_SYSTEM]
                  + (uint64_t)info.cpu_ticks[CPU_STATE_NICE];
    uint64_t total = busy + (uint64_t)info.cpu_ticks[CPU_STATE_IDLE];
    if (!has_prev) {
        prev_busy = busy;
        prev_total = total;
        has_prev = 1;
        return 0.0;
    }
    uint64_t d_busy = busy >= prev_busy ? (busy - prev_busy) : 0;
    uint64_t d_total = total >= prev_total ? (total - prev_total) : 0;
    prev_busy = busy;
    prev_total = total;
    if (d_total == 0) return 0.0;
    double pct = (double)d_busy * 100.0 / (double)d_total;
    return pct > 100.0 ? 100.0 : pct;
}

double dopamine_platform_gpu_percent(void) {
    static io_service_t g_accel = 0;
    static int g_probed = 0;

    if (!g_probed) {
        g_probed = 1;
        CFMutableDictionaryRef matching = IOServiceMatching("IOAccelerator");
        if (matching) {
            io_iterator_t iter = 0;
            if (IOServiceGetMatchingServices(0, matching, &iter) == KERN_SUCCESS) {
                io_service_t svc;
                while ((svc = IOIteratorNext(iter)) != 0) {
                    CFTypeRef stats = IORegistryEntryCreateCFProperty(svc, CFSTR("PerformanceStatistics"), kCFAllocatorDefault, 0);
                    if (stats) {
                        int has_util = 0;
                        if (CFGetTypeID(stats) == CFDictionaryGetTypeID()) {
                            CFDictionaryRef dict = (CFDictionaryRef)stats;
                            if (CFDictionaryGetValue(dict, CFSTR("Device Utilization %")) ||
                                CFDictionaryGetValue(dict, CFSTR("Renderer Utilization %"))) {
                                has_util = 1;
                            }
                        }
                        CFRelease(stats);
                        if (has_util) {
                            g_accel = svc;
                            break;
                        }
                    }
                    IOObjectRelease(svc);
                }
                IOObjectRelease(iter);
            }
        }
    }
    if (!g_accel) return -1.0;

    double result = -1.0;
    CFTypeRef stats = IORegistryEntryCreateCFProperty(g_accel, CFSTR("PerformanceStatistics"), kCFAllocatorDefault, 0);
    if (stats && CFGetTypeID(stats) == CFDictionaryGetTypeID()) {
        CFDictionaryRef dict = (CFDictionaryRef)stats;
        CFTypeRef val = CFDictionaryGetValue(dict, CFSTR("Device Utilization %"));
        if (!val) val = CFDictionaryGetValue(dict, CFSTR("Renderer Utilization %"));
        if (val && CFGetTypeID(val) == CFNumberGetTypeID()) {
            double pct = -1.0;
            if (CFNumberGetValue((CFNumberRef)val, kCFNumberDoubleType, &pct) && pct >= 0.0) {
                result = pct > 100.0 ? 100.0 : pct;
            }
        }
    }
    if (stats) CFRelease(stats);
    return result;
}

double dopamine_platform_memory_mb(void) {
    task_vm_info_data_t vm_info;
    mach_msg_type_number_t count = TASK_VM_INFO_COUNT;
    if (task_info(mach_task_self(), TASK_VM_INFO, (task_info_t)&vm_info, &count) == KERN_SUCCESS && vm_info.phys_footprint > 0) {
        return (double)vm_info.phys_footprint / (1024.0 * 1024.0);
    }
    mach_task_basic_info_data_t basic;
    count = MACH_TASK_BASIC_INFO_COUNT;
    if (task_info(mach_task_self(), MACH_TASK_BASIC_INFO, (task_info_t)&basic, &count) == KERN_SUCCESS) {
        return (double)basic.resident_size / (1024.0 * 1024.0);
    }
    return -1.0;
}
