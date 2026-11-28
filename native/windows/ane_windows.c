/*
 * DopamineBH Windows ANE & Desktop Backend
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <objbase.h>
#include <shellapi.h>
#include <shlobj.h>
#include <psapi.h>
#include <dxgi.h>
#include <d3d11.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../common/dopamine_ane.h"

static _Thread_local char g_dlerror_buf[512] = "LoadLibraryA failed";

static void capture_win32_error(DWORD err) {
    if (err == 0) {
        snprintf(g_dlerror_buf, sizeof(g_dlerror_buf), "no error");
        return;
    }
    char msg[384] = {0};
    DWORD n = FormatMessageA(
        FORMAT_MESSAGE_FROM_SYSTEM | FORMAT_MESSAGE_IGNORE_INSERTS,
        NULL, err, MAKELANGID(LANG_NEUTRAL, SUBLANG_DEFAULT),
        msg, (DWORD)(sizeof(msg) - 1), NULL);
    while (n > 0 && (msg[n - 1] == '\r' || msg[n - 1] == '\n' || msg[n - 1] == ' ')) {
        msg[--n] = '\0';
    }
    if (n > 0) {
        snprintf(g_dlerror_buf, sizeof(g_dlerror_buf), "Win32 error %lu: %s", (unsigned long)err, msg);
    } else {
        snprintf(g_dlerror_buf, sizeof(g_dlerror_buf), "Win32 error %lu", (unsigned long)err);
    }
}

void *dopamine_platform_dlopen(const char *path, int global_symbols) {
    (void)global_symbols;
    if (path && strstr(path, "SoundEngineExtension")) {
        /* Wwise WASAPI/XAudio2 requires COM initialized on the loading thread */
        HRESULT hr = CoInitializeEx(NULL, COINIT_MULTITHREADED);
        (void)hr; /* S_OK, S_FALSE, or RPC_E_CHANGED_MODE are all acceptable */
    }
    HMODULE mod = LoadLibraryA(path);
    if (!mod) {
        capture_win32_error(GetLastError());
    }
    return (void *)mod;
}

void *dopamine_platform_dlsym(void *mod, const char *symbol) {
    void *sym = (void *)GetProcAddress((HMODULE)mod, symbol);
    if (!sym) {
        capture_win32_error(GetLastError());
    }
    return sym;
}

const char *dopamine_platform_dlerror(void) {
    return g_dlerror_buf;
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
    static char adapter_name[256] = {0};
    if (adapter_name[0] != '\0') return adapter_name;

    typedef HRESULT (WINAPI *CreateDXGIFactory1_fn)(REFIID, void **);
    HMODULE dxgi = LoadLibraryA("dxgi.dll");
    if (dxgi) {
        CreateDXGIFactory1_fn p_create = (CreateDXGIFactory1_fn)(void *)GetProcAddress(dxgi, "CreateDXGIFactory1");
        static const GUID kIID_IDXGIFactory1 =
            { 0x770aae78, 0xf26f, 0x4dba, { 0xa8, 0x29, 0x25, 0x3c, 0x83, 0xd1, 0xb3, 0x87 } };
        IDXGIFactory1 *factory = NULL;
        if (p_create && SUCCEEDED(p_create(&kIID_IDXGIFactory1, (void **)&factory)) && factory) {
            IDXGIAdapter1 *adapter = NULL;
            if (SUCCEEDED(factory->lpVtbl->EnumAdapters1(factory, 0, &adapter)) && adapter) {
                DXGI_ADAPTER_DESC1 desc;
                if (SUCCEEDED(adapter->lpVtbl->GetDesc1(adapter, &desc))) {
                    WideCharToMultiByte(CP_UTF8, 0, desc.Description, -1, adapter_name, (int)sizeof(adapter_name), NULL, NULL);
                }
                adapter->lpVtbl->Release(adapter);
            }
            factory->lpVtbl->Release(factory);
        }
        FreeLibrary(dxgi);
    }
    if (adapter_name[0] == '\0') {
        snprintf(adapter_name, sizeof(adapter_name), "Windows GPU (Direct3D 11)");
    }
    return adapter_name;
}

typedef struct {
    ID3D11Device *device;
    ID3D11DeviceContext *context;
} DopamineDxDriverHead;

int dopamine_platform_gpu_trim(void *driver) {
    DopamineDxDriverHead *d = (DopamineDxDriverHead *)driver;
    if (!d || !d->context) return 0;
    d->context->lpVtbl->ClearState(d->context);
    d->context->lpVtbl->Flush(d->context);
    if (d->device) {
        /* IDXGIDevice3::Trim (IID 6007896c-3244-4afd-bf18-a6d3beda5023) */
        static const GUID kIID_IDXGIDevice3 =
            { 0x6007896c, 0x3244, 0x4afd, { 0xbf, 0x18, 0xa6, 0xd3, 0xbe, 0xda, 0x50, 0x23 } };
        void *dxgi3 = NULL;
        if (SUCCEEDED(d->device->lpVtbl->QueryInterface(d->device, &kIID_IDXGIDevice3, &dxgi3)) && dxgi3) {
            typedef void (STDMETHODCALLTYPE *Trim_fn)(void *);
            typedef ULONG (STDMETHODCALLTYPE *Release_fn)(void *);
            void **vtbl = *(void ***)dxgi3;
            /* IDXGIDevice3::Trim is at vtable slot 16 (IUnknown:3 + IDXGIObject:4 + IDXGIDevice:5 + IDXGIDevice1:2 + IDXGIDevice2:2) */
            ((Trim_fn)vtbl[16])(dxgi3);
            ((Release_fn)vtbl[2])(dxgi3);
        }
    }
    return 1;
}

int dopamine_platform_gpu_flush(void *driver) {
    DopamineDxDriverHead *d = (DopamineDxDriverHead *)driver;
    if (!d || !d->context) return 0;
    d->context->lpVtbl->Flush(d->context);
    return 1;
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
    if (!buf || buf_sz == 0) return 0;
    char doc_path[MAX_PATH] = {0};
    if (SUCCEEDED(SHGetFolderPathA(NULL, CSIDL_PERSONAL, NULL, SHGFP_TYPE_CURRENT, doc_path)) && doc_path[0]) {
        return snprintf(buf, buf_sz, "%s", doc_path);
    }
    const char *prof = getenv("USERPROFILE");
    if (!prof) return 0;
    return snprintf(buf, buf_sz, "%s\\Documents", prof);
}
