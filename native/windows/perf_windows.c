/*
 * DopamineBH Windows Performance Backend (x86_64)
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <timeapi.h>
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
