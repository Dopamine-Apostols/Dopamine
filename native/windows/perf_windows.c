/*
 * DopamineBH Windows Performance Backend (x86_64)
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <timeapi.h>
#include <psapi.h>
#include <stdint.h>
#include <stdlib.h>
#include "../common/dopamine_perf.h"

#ifndef CREATE_WAITABLE_TIMER_HIGH_RESOLUTION
#define CREATE_WAITABLE_TIMER_HIGH_RESOLUTION 0x00000002
#endif

static LARGE_INTEGER g_qpc_freq = {0};

uint64_t dopamine_platform_now_ns(void) {
    LARGE_INTEGER now;
    if (g_qpc_freq.QuadPart == 0) QueryPerformanceFrequency(&g_qpc_freq);
    QueryPerformanceCounter(&now);
    uint64_t freq = (uint64_t)g_qpc_freq.QuadPart;
    uint64_t ticks = (uint64_t)now.QuadPart;
    return (ticks / freq) * 1000000000ULL + ((ticks % freq) * 1000000000ULL) / freq;
}

void dopamine_platform_sleep_until_ns(uint64_t sleep_target_ns, uint64_t now_ns) {
    static _Thread_local HANDLE timer = NULL;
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
    /* Windows waitable timers (even with timeBeginPeriod(1) / HIGH_RESOLUTION) can overshoot
     * by 1-2ms under scheduler/VM contention; a 2.0ms initial EMA gives a 2.4ms spin cushion. */
    return 2000000.0;
}

int dopamine_platform_boost_thread(int realtime_hint) {
    if (!realtime_hint) {
        return 1;
    }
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

/* ---- Windows GPU Utilization via PDH (\GPU Engine(*engtype_3D)\Utilization Percentage) ---- */

typedef LONG PDH_STATUS_T;
typedef HANDLE PDH_HQUERY_T;
typedef HANDLE PDH_HCOUNTER_T;

typedef struct {
    DWORD CStatus;
    union {
        LONG     longValue;
        double   doubleValue;
        LONGLONG largeValue;
        LPCSTR   AnsiStringValue;
        LPCWSTR  WideStringValue;
    };
} DOPAMINE_PDH_FMT_COUNTERVALUE;

typedef struct {
    LPWSTR szName;
    DOPAMINE_PDH_FMT_COUNTERVALUE FmtValue;
} DOPAMINE_PDH_FMT_COUNTERVALUE_ITEM_W;

#define DOPAMINE_PDH_FMT_DOUBLE   0x00000200UL
#define DOPAMINE_PDH_MORE_DATA    ((PDH_STATUS_T)0x800007D2L)

typedef PDH_STATUS_T (WINAPI *PdhOpenQueryW_fn)(LPCWSTR, DWORD_PTR, PDH_HQUERY_T *);
typedef PDH_STATUS_T (WINAPI *PdhAddEnglishCounterW_fn)(PDH_HQUERY_T, LPCWSTR, DWORD_PTR, PDH_HCOUNTER_T *);
typedef PDH_STATUS_T (WINAPI *PdhCollectQueryData_fn)(PDH_HQUERY_T);
typedef PDH_STATUS_T (WINAPI *PdhGetFormattedCounterArrayW_fn)(
    PDH_HCOUNTER_T, DWORD, LPDWORD, LPDWORD, DOPAMINE_PDH_FMT_COUNTERVALUE_ITEM_W *);
typedef PDH_STATUS_T (WINAPI *PdhCloseQuery_fn)(PDH_HQUERY_T);

double dopamine_platform_gpu_percent(void) {
    static int init_state = 0; /* 0 = uninit, 1 = ready, -1 = unavailable */
    static PDH_HQUERY_T query = NULL;
    static PDH_HCOUNTER_T counter = NULL;
    static PdhCollectQueryData_fn p_collect = NULL;
    static PdhGetFormattedCounterArrayW_fn p_get_arr = NULL;

    if (init_state == -1) return -1.0;
    if (init_state == 0) {
        HMODULE pdh = LoadLibraryA("pdh.dll");
        if (!pdh) { init_state = -1; return -1.0; }
        PdhOpenQueryW_fn p_open = (PdhOpenQueryW_fn)(void *)GetProcAddress(pdh, "PdhOpenQueryW");
        PdhAddEnglishCounterW_fn p_add = (PdhAddEnglishCounterW_fn)(void *)GetProcAddress(pdh, "PdhAddEnglishCounterW");
        PdhCloseQuery_fn p_close = (PdhCloseQuery_fn)(void *)GetProcAddress(pdh, "PdhCloseQuery");
        p_collect = (PdhCollectQueryData_fn)(void *)GetProcAddress(pdh, "PdhCollectQueryData");
        p_get_arr = (PdhGetFormattedCounterArrayW_fn)(void *)GetProcAddress(pdh, "PdhGetFormattedCounterArrayW");
        if (!p_open || !p_add || !p_collect || !p_get_arr) {
            init_state = -1;
            return -1.0;
        }
        if (p_open(NULL, 0, &query) != 0) {
            init_state = -1;
            return -1.0;
        }
        if (p_add(query, L"\\GPU Engine(*engtype_3D)\\Utilization Percentage", 0, &counter) != 0) {
            if (p_close && query) p_close(query);
            query = NULL;
            init_state = -1;
            return -1.0;
        }
        if (p_collect(query) != 0) {
            if (p_close && query) p_close(query);
            query = NULL;
            init_state = -1;
            return -1.0;
        }
        init_state = 1;
        return 0.0; /* Baseline primed; next sample has real delta */
    }

    if (p_collect(query) != 0) return -1.0;

    DWORD buf_sz = 0, item_cnt = 0;
    PDH_STATUS_T st = p_get_arr(counter, DOPAMINE_PDH_FMT_DOUBLE, &buf_sz, &item_cnt, NULL);
    if (st != DOPAMINE_PDH_MORE_DATA || buf_sz == 0) {
        return -1.0;
    }

    DOPAMINE_PDH_FMT_COUNTERVALUE_ITEM_W *items = (DOPAMINE_PDH_FMT_COUNTERVALUE_ITEM_W *)malloc(buf_sz);
    if (!items) return -1.0;

    double total = 0.0;
    int valid = 0;
    st = p_get_arr(counter, DOPAMINE_PDH_FMT_DOUBLE, &buf_sz, &item_cnt, items);
    if (st == 0) {
        for (DWORD i = 0; i < item_cnt; i++) {
            if (items[i].FmtValue.CStatus == 0 || items[i].FmtValue.CStatus == 1) {
                double v = items[i].FmtValue.doubleValue;
                if (v >= 0.0) {
                    total += v;
                    valid++;
                }
            }
        }
    }
    free(items);
    if (valid == 0) return -1.0;
    return total > 100.0 ? 100.0 : total;
}

double dopamine_platform_memory_mb(void) {
    PROCESS_MEMORY_COUNTERS pmc;
    if (!K32GetProcessMemoryInfo(GetCurrentProcess(), &pmc, sizeof(pmc))) return -1.0;
    return (double)pmc.WorkingSetSize / (1024.0 * 1024.0);
}
