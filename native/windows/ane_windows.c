/*
 * DopamineBH Windows ANE & Desktop Backend
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shellapi.h>
#include <shlobj.h>
#include <psapi.h>
#include <stdio.h>
#include <stdlib.h>
#include "../common/dopamine_ane.h"

void *dopamine_platform_dlopen(const char *path, int global_symbols) {
    (void)global_symbols;
    return (void *)LoadLibraryA(path);
}

void *dopamine_platform_dlsym(void *mod, const char *symbol) {
    return (void *)GetProcAddress((HMODULE)mod, symbol);
}

const char *dopamine_platform_dlerror(void) {
    return "LoadLibraryA failed";
}

int dopamine_platform_ane_post_init(void *mod, const char *path) {
    (void)mod;
    (void)path;
    return 1;
}

/* Windows loads SoundEngineExtension.dll directly in-process (no helper needed) */
int dopamine_platform_audio_helper_start(const char *ext_path, const char *initializer, const char *finalizer) {
    (void)ext_path; (void)initializer; (void)finalizer;
    return -10;
}

int dopamine_platform_audio_helper_active(void) { return 0; }
int dopamine_platform_audio_helper_function_count(void) { return 0; }

int dopamine_platform_audio_helper_call(const char *fn_name, uint8_t sync, const void *args, uint32_t args_len,
                                        int32_t *out_status, double *out_res) {
    (void)fn_name; (void)sync; (void)args; (void)args_len; (void)out_status; (void)out_res;
    return 0;
}

void dopamine_platform_audio_helper_shutdown(void) {}

int dopamine_platform_shell_open(const char *path) {
    return (int)(INT_PTR)ShellExecuteA(NULL, "open", path, NULL, NULL, SW_SHOWNORMAL);
}

double dopamine_platform_thread_user_ms(void) {
    FILETIME c, e, k, u;
    if (!GetThreadTimes(GetCurrentThread(), &c, &e, &k, &u)) return 0.0;
    ULARGE_INTEGER v;
    v.LowPart = u.dwLowDateTime;
    v.HighPart = u.dwHighDateTime;
    return (double)v.QuadPart / 10000.0;
}

double dopamine_platform_thread_kernel_ms(void) {
    FILETIME c, e, k, u;
    if (!GetThreadTimes(GetCurrentThread(), &c, &e, &k, &u)) return 0.0;
    ULARGE_INTEGER v;
    v.LowPart = k.dwLowDateTime;
    v.HighPart = k.dwHighDateTime;
    return (double)v.QuadPart / 10000.0;
}

int dopamine_platform_page_faults(void) {
    PROCESS_MEMORY_COUNTERS pmc;
    return K32GetProcessMemoryInfo(GetCurrentProcess(), &pmc, sizeof(pmc)) ? (int)pmc.PageFaultCount : 0;
}

const char *dopamine_platform_gpu_adapter_name(void) {
    return "Windows GPU (Direct3D)";
}

int dopamine_platform_screen_width(void) {
    int w = GetSystemMetrics(SM_CXSCREEN);
    return w > 0 ? w : 1920;
}

int dopamine_platform_screen_height(void) {
    int h = GetSystemMetrics(SM_CYSCREEN);
    return h > 0 ? h : 1080;
}

int dopamine_platform_documents_dir(char *buf, size_t buf_sz) {
    const char *prof = getenv("USERPROFILE");
    if (!prof || !buf || buf_sz == 0) return 0;
    return snprintf(buf, buf_sz, "%s\\Documents", prof);
}
