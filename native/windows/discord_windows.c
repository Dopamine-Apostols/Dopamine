/*
 * DopamineBH Windows Discord IPC Transport (Named Pipe + Win32 threads)
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdint.h>
#include <stdio.h>
#include <wchar.h>

#include "../common/dopamine_discord.h"

static INIT_ONCE g_lock_once = INIT_ONCE_STATIC_INIT;
static CRITICAL_SECTION g_discord_cs;
static HANDLE g_discord_wake_event = NULL;
static HANDLE g_discord_thread = NULL;
static void (*g_discord_entry)(void) = NULL;

static BOOL CALLBACK init_discord_cs(PINIT_ONCE once, PVOID param, PVOID *ctx) {
    (void)once;
    (void)param;
    (void)ctx;
    InitializeCriticalSection(&g_discord_cs);
    g_discord_wake_event = CreateEventW(NULL, FALSE, FALSE, NULL);
    return TRUE;
}

intptr_t dopamine_platform_discord_open(const char *override_base) {
    for (int i = 0; i < 10; i++) {
        wchar_t path[260];
        if (override_base && override_base[0]) {
            wchar_t wbase[240];
            int n = MultiByteToWideChar(CP_UTF8, 0, override_base, -1, wbase, 240);
            if (n <= 0) return (intptr_t)-1;
            _snwprintf(path, 260, L"%ls%d", wbase, i);
        } else {
            _snwprintf(path, 260, L"\\\\?\\pipe\\discord-ipc-%d", i);
        }
        HANDLE h = CreateFileW(path, GENERIC_READ | GENERIC_WRITE, 0, NULL, OPEN_EXISTING, 0, NULL);
        if (h != INVALID_HANDLE_VALUE) return (intptr_t)h;
    }
    return (intptr_t)-1;
}

int dopamine_platform_discord_write_all(intptr_t handle, const void *buf, int len) {
    HANDLE h = (HANDLE)handle;
    const uint8_t *p = (const uint8_t *)buf;
    int left = len;
    while (left > 0) {
        DWORD written = 0;
        if (!WriteFile(h, p, (DWORD)left, &written, NULL) || written == 0) return 0;
        p += written;
        left -= (int)written;
    }
    return 1;
}

int dopamine_platform_discord_read(intptr_t handle, void *buf, int max_len, int timeout_ms) {
    HANDLE h = (HANDLE)handle;
    ULONGLONG deadline = GetTickCount64() + (ULONGLONG)(timeout_ms > 0 ? timeout_ms : 0);
    for (;;) {
        DWORD avail = 0;
        if (!PeekNamedPipe(h, NULL, 0, NULL, &avail, NULL)) return -1;
        if (avail > 0) {
            DWORD want = (DWORD)max_len < avail ? (DWORD)max_len : avail;
            DWORD got = 0;
            if (!ReadFile(h, buf, want, &got, NULL) || got == 0) return -1;
            return (int)got;
        }
        if (timeout_ms <= 0 || GetTickCount64() >= deadline) return 0;
        Sleep(5);
    }
}

void dopamine_platform_discord_close(intptr_t handle) {
    if (handle != (intptr_t)-1) CloseHandle((HANDLE)handle);
}

uint32_t dopamine_platform_discord_pid(void) {
    return (uint32_t)GetCurrentProcessId();
}

void dopamine_platform_discord_sleep_ms(int ms) {
    if (ms > 0) Sleep((DWORD)ms);
}

void dopamine_platform_discord_wait(int timeout_ms) {
    InitOnceExecuteOnce(&g_lock_once, init_discord_cs, NULL, NULL);
    if (g_discord_wake_event) {
        WaitForSingleObject(g_discord_wake_event, timeout_ms < 0 ? INFINITE : (DWORD)timeout_ms);
    } else if (timeout_ms > 0) {
        Sleep((DWORD)timeout_ms);
    }
}

void dopamine_platform_discord_wake(void) {
    InitOnceExecuteOnce(&g_lock_once, init_discord_cs, NULL, NULL);
    if (g_discord_wake_event) SetEvent(g_discord_wake_event);
}

void dopamine_platform_discord_lock(void) {
    InitOnceExecuteOnce(&g_lock_once, init_discord_cs, NULL, NULL);
    EnterCriticalSection(&g_discord_cs);
}

void dopamine_platform_discord_unlock(void) {
    LeaveCriticalSection(&g_discord_cs);
}

static DWORD WINAPI win_discord_thread_trampoline(LPVOID arg) {
    (void)arg;
    if (g_discord_entry) g_discord_entry();
    return 0;
}

int dopamine_platform_discord_start_thread(void (*entry)(void)) {
    g_discord_entry = entry;
    g_discord_thread = CreateThread(NULL, 0, win_discord_thread_trampoline, NULL, 0, NULL);
    return g_discord_thread != NULL ? 1 : 0;
}

void dopamine_platform_discord_join_thread(void) {
    if (g_discord_thread) {
        WaitForSingleObject(g_discord_thread, 3000);
        CloseHandle(g_discord_thread);
        g_discord_thread = NULL;
    }
}
