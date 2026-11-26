/*
 * DopamineBH Windows Performance Backend (x86_64)
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <timeapi.h>
#include <psapi.h>
#include <stdint.h>
#include "../common/dopamine_perf.h"

static LARGE_INTEGER g_qpc_freq = {0};

uint64_t dopamine_platform_now_ns(void) {
    LARGE_INTEGER now;
    if (g_qpc_freq.QuadPart == 0) QueryPerformanceFrequency(&g_qpc_freq);
    QueryPerformanceCounter(&now);
    return (uint64_t)((double)now.QuadPart * (1e9 / (double)g_qpc_freq.QuadPart));
}

void dopamine_platform_sleep_until_ns(uint64_t sleep_target_ns, uint64_t now_ns) {
    static HANDLE timer = NULL;
    if (!timer) {
        timer = CreateWaitableTimerExW(NULL, NULL, CREATE_WAITABLE_TIMER_HIGH_RESOLUTION, TIMER_ALL_ACCESS);
        if (!timer) timer = CreateWaitableTimerW(NULL, TRUE, NULL);
    }
    if (timer && sleep_target_ns > now_ns) {
        LARGE_INTEGER due;
        int64_t wait_100ns = (int64_t)((sleep_target_ns - now_ns) / 100ULL);
        if (wait_100ns > 0) {
            due.QuadPart = -wait_100ns;
            SetWaitableTimer(timer, &due, 0, NULL, NULL, FALSE);
            WaitForSingleObject(timer, INFINITE);
        }
    }
}

double dopamine_platform_default_overshoot_ns(void) {
    return 1000000.0;
}

int dopamine_platform_boost_thread(int realtime_hint) {
    (void)realtime_hint;
    timeBeginPeriod(1);
    return SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_HIGHEST) ? 1 : 0;
}

int dopamine_platform_tune_socket_extra(int fd) {
    (void)fd;
    return 0;
}

int dopamine_platform_arch_tag(void) {
    return 3; /* Windows x64 */
}

static uint64_t ft_to_u64(FILETIME ft) {
    ULARGE_INTEGER u;
    u.LowPart = ft.dwLowDateTime;
    u.HighPart = ft.dwHighDateTime;
    return u.QuadPart;
}

double dopamine_platform_cpu_percent(void) {
    static uint64_t prev_idle = 0, prev_total = 0;
    static int has_prev = 0;

    FILETIME idle_ft, kern_ft, user_ft;
    if (!GetSystemTimes(&idle_ft, &kern_ft, &user_ft)) return -1.0;
    uint64_t idle = ft_to_u64(idle_ft);
    uint64_t total = ft_to_u64(kern_ft) + ft_to_u64(user_ft);
    if (!has_prev) {
        prev_idle = idle;
        prev_total = total;
        has_prev = 1;
        return 0.0;
    }
    uint64_t d_idle = idle >= prev_idle ? (idle - prev_idle) : 0;
    uint64_t d_total = total >= prev_total ? (total - prev_total) : 0;
    prev_idle = idle;
    prev_total = total;
    if (d_total == 0) return 0.0;
    uint64_t d_busy = d_total > d_idle ? (d_total - d_idle) : 0;
    double pct = (double)d_busy * 100.0 / (double)d_total;
    return pct > 100.0 ? 100.0 : pct;
}

double dopamine_platform_gpu_percent(void) {
    /* shortcut: Windows GPU % needs PDH/D3DKMT query, add when tested on a Windows host */
    return -1.0;
}

double dopamine_platform_memory_mb(void) {
    PROCESS_MEMORY_COUNTERS pmc;
    if (!K32GetProcessMemoryInfo(GetCurrentProcess(), &pmc, sizeof(pmc))) return -1.0;
    return (double)pmc.WorkingSetSize / (1024.0 * 1024.0);
}
