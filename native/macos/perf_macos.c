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
#include "../common/dopamine_perf.h"

static mach_timebase_info_data_t g_timebase = {0, 0};

static inline void init_timebase(void) {
    if (g_timebase.denom == 0) mach_timebase_info(&g_timebase);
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

void dopamine_platform_sleep_until_ns(uint64_t sleep_target_ns, uint64_t now_ns) {
    (void)now_ns;
    mach_wait_until(ns_to_mach(sleep_target_ns));
}

double dopamine_platform_default_overshoot_ns(void) {
    /* macOS timer coalescing adds ~1.2-1.8ms slack on normal QoS threads */
    return 1800000.0;
}

static void macos_crash_handler(int sig) {
    void *frames[32];
    int n = backtrace(frames, 32);
    fprintf(stderr, "\n=== DOPAMINE CRASH signal %d ===\n", sig);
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
        thread_policy_set(mach_thread_self(), THREAD_TIME_CONSTRAINT_POLICY,
                          (thread_policy_t)&policy, THREAD_TIME_CONSTRAINT_POLICY_COUNT);
    }
    return rc == 0 ? 1 : 0;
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
