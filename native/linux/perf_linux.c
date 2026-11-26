/*
 * DopamineBH Linux Performance Backend (x86_64 & ARM64)
 */
#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif

#include <stdint.h>
#include <stdio.h>
#include <time.h>
#include <unistd.h>
#include <signal.h>
#include <execinfo.h>
#include "../common/dopamine_perf.h"

uint64_t dopamine_platform_now_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ULL + (uint64_t)ts.tv_nsec;
}

void dopamine_platform_sleep_until_ns(uint64_t sleep_target_ns, uint64_t now_ns) {
    (void)now_ns;
    struct timespec ts;
    ts.tv_sec = (time_t)(sleep_target_ns / 1000000000ULL);
    ts.tv_nsec = (long)(sleep_target_ns % 1000000000ULL);
    clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &ts, NULL);
}

double dopamine_platform_default_overshoot_ns(void) {
    return 1000000.0;
}

static void linux_crash_handler(int sig) {
    void *frames[32];
    int n = backtrace(frames, 32);
    fprintf(stderr, "\n=== DOPAMINE CRASH signal %d ===\n", sig);
    backtrace_symbols_fd(frames, n, STDERR_FILENO);
    _exit(128 + sig);
}

int dopamine_platform_boost_thread(int realtime_hint) {
    (void)realtime_hint;
    static int installed_sig = 0;
    if (!installed_sig) {
        installed_sig = 1;
        signal(SIGSEGV, linux_crash_handler);
        signal(SIGBUS, linux_crash_handler);
        signal(SIGILL, linux_crash_handler);
        signal(SIGABRT, linux_crash_handler);
    }
    return 1;
}

int dopamine_platform_tune_socket_extra(int fd) {
    (void)fd;
    return 0;
}

int dopamine_platform_arch_tag(void) {
#if defined(__aarch64__)
    return 4; /* Linux ARM64 */
#else
    return 5; /* Linux x86_64 */
#endif
}
