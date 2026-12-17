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

double dopamine_platform_cpu_percent(void) {
    static unsigned long long prev_busy = 0;
    static unsigned long long prev_total = 0;
    static int has_prev = 0;

    FILE *f = fopen("/proc/stat", "r");
    if (!f) return -1.0;
    unsigned long long user = 0, nice = 0, sys = 0, idle = 0, iowait = 0, irq = 0, softirq = 0, steal = 0;
    int got = fscanf(f, "cpu %llu %llu %llu %llu %llu %llu %llu %llu",
                     &user, &nice, &sys, &idle, &iowait, &irq, &softirq, &steal);
    fclose(f);
    if (got < 4) return -1.0;

    unsigned long long busy = user + nice + sys + irq + softirq + steal;
    unsigned long long total = busy + idle + iowait;
    if (!has_prev) {
        prev_busy = busy;
        prev_total = total;
        has_prev = 1;
        return 0.0;
    }
    unsigned long long d_busy = busy >= prev_busy ? (busy - prev_busy) : 0;
    unsigned long long d_total = total >= prev_total ? (total - prev_total) : 0;
    prev_busy = busy;
    prev_total = total;
    if (d_total == 0) return 0.0;
    double pct = (double)d_busy * 100.0 / (double)d_total;
    return pct > 100.0 ? 100.0 : pct;
}

double dopamine_platform_gpu_percent(void) {
    /* Standard DRM sysfs counter on AMD (amdgpu) and supported Intel GPUs */
    char path[128];
    for (int card = 0; card < 4; card++) {
        snprintf(path, sizeof(path), "/sys/class/drm/card%d/device/gpu_busy_percent", card);
        FILE *f = fopen(path, "r");
        if (!f) continue;
        int pct = -1;
        int ok = fscanf(f, "%d", &pct);
        fclose(f);
        if (ok == 1 && pct >= 0 && pct <= 100) return (double)pct;
    }
    return -1.0;
}

double dopamine_platform_memory_mb(void) {
    FILE *f = fopen("/proc/self/statm", "r");
    if (!f) return -1.0;
    unsigned long size_pages = 0, rss_pages = 0;
    int got = fscanf(f, "%lu %lu", &size_pages, &rss_pages);
    fclose(f);
    if (got < 2) return -1.0;
    long ps = sysconf(_SC_PAGESIZE);
    if (ps <= 0) ps = 4096;
    return ((double)rss_pages * (double)ps) / (1024.0 * 1024.0);
}
