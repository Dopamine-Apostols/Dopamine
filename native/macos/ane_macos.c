/*
 * DopamineBH macOS ANE, SteamAir Safety Probe, and Out-of-Process x86_64 Audio Helper Backend
 */
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <pthread.h>
#include <signal.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <unistd.h>
#include <mach/mach.h>
#include <mach/thread_info.h>
#include <mach-o/dyld.h>
#include <CoreGraphics/CoreGraphics.h>
#include "../common/dopamine_ane.h"
#include "../common/dopamine_ipc.h"

static pid_t g_audio_pid = -1;
static int g_audio_wfd = -1;
static int g_audio_rfd = -1;
static int g_audio_ipc_count = 0;
static int g_audio_atexit_registered = 0;

void *dopamine_platform_dlopen(const char *path, int global_symbols) {
    return dlopen(path, RTLD_NOW | (global_symbols ? RTLD_GLOBAL : RTLD_LOCAL));
}

void *dopamine_platform_dlsym(void *mod, const char *symbol) {
    return dlsym(mod, symbol);
}

const char *dopamine_platform_dlerror(void) {
    const char *e = dlerror();
    return e ? e : "dlopen failed";
}

static void *lookup_steam_sym(void *mod, const char *name) {
    void *sym = mod ? dlsym(mod, name) : NULL;
    if (!sym) sym = dlsym(RTLD_DEFAULT, name);
    return sym;
}

int dopamine_platform_ane_post_init(void *mod, const char *path) {
    if (!path || !strstr(path, "SteamAir")) return 1;

    /*
     * SteamAir.framework calls SteamAPI_Init() inside ContextInitializer, and later
     * SteamAir_GetLanguage() dereferences SteamApps() without a NULL check.
     * Modern libsteam_api.dylib exports C ABI functions SteamAPI_GetHSteamUser /
     * SteamAPI_GetHSteamPipe / SteamAPI_SteamApps_v008 (not C++ inline SteamApps()).
     */
    typedef int32_t (*steam_handle_fn)(void);
    typedef void *(*steam_iface_fn)(void);
    typedef bool (*steam_bool_fn)(void);

    steam_handle_fn get_user = (steam_handle_fn)lookup_steam_sym(mod, "SteamAPI_GetHSteamUser");
    steam_handle_fn get_pipe = (steam_handle_fn)lookup_steam_sym(mod, "SteamAPI_GetHSteamPipe");
    steam_iface_fn get_apps_v8 = (steam_iface_fn)lookup_steam_sym(mod, "SteamAPI_SteamApps_v008");
    steam_iface_fn get_apps_legacy = (steam_iface_fn)lookup_steam_sym(mod, "SteamApps");
    steam_iface_fn get_user_legacy = (steam_iface_fn)lookup_steam_sym(mod, "SteamUser");
    steam_bool_fn is_running = (steam_bool_fn)lookup_steam_sym(mod, "SteamAPI_IsSteamRunning");

    int ok = 1;
    if (get_user && get_user() == 0) ok = 0;
    if (get_pipe && get_pipe() == 0) ok = 0;
    if (get_apps_v8 && get_apps_v8() == NULL) ok = 0;
    if (get_apps_legacy && get_apps_legacy() == NULL) ok = 0;
    if (get_user_legacy && get_user_legacy() == NULL) ok = 0;
    if (is_running && !is_running()) ok = 0;

    if (!ok) {
        fprintf(stderr, "dopamine: SteamAPI_Init did not establish a live Steam session; falling back to offline Steam stub\n");
        return 0;
    }
    return 1;
}

/* ---- Pipe IPC to x86_64 Rosetta Wwise Audio Helper ---- */

static void audio_close_handles(void) {
    if (g_audio_wfd >= 0) close(g_audio_wfd);
    if (g_audio_rfd >= 0 && g_audio_rfd != g_audio_wfd) close(g_audio_rfd);
    g_audio_wfd = -1;
    g_audio_rfd = -1;
}

static int pipe_write_all(int fd, const void *buf, size_t n) {
    const uint8_t *p = (const uint8_t *)buf;
    size_t sent = 0;
    while (sent < n) {
        ssize_t w = write(fd, p + sent, n - sent);
        if (w <= 0) {
            if (w < 0 && errno == EINTR) continue;
            return 0;
        }
        sent += (size_t)w;
    }
    return 1;
}

static int pipe_read_all_timeout(int fd, void *buf, size_t n, int timeout_ms) {
    uint8_t *p = (uint8_t *)buf;
    size_t got = 0;
    while (got < n) {
        if (timeout_ms > 0) {
            struct pollfd pfd = { fd, POLLIN, 0 };
            int pr = poll(&pfd, 1, timeout_ms);
            if (pr < 0) {
                if (errno == EINTR) continue;
                return 0;
            }
            if (pr == 0) return 0;
        }
        ssize_t r = read(fd, p + got, n - got);
        if (r <= 0) {
            if (r < 0 && errno == EINTR) continue;
            return 0;
        }
        got += (size_t)r;
    }
    return 1;
}

static int audio_send_timeout(uint8_t op, uint8_t sync, const char *name, const void *payload, uint32_t payload_len,
                              int timeout_ms, int32_t *out_status, double *out_res) {
    if (g_audio_wfd < 0) return 0;
    uint16_t name_len = name ? (uint16_t)strlen(name) : 0;
    size_t total = (size_t)DOPAMINE_AUDIO_HDR_BYTES + (size_t)name_len + (size_t)payload_len;
    if (total <= 1024) {
        /* Coalesce header + name + payload into a single stack buffer / single write() syscall. */
        uint8_t pkt[1024];
        pkt[0] = op;
        pkt[1] = sync;
        memcpy(pkt + 2, &name_len, 2);
        memcpy(pkt + 4, &payload_len, 4);
        if (name_len) memcpy(pkt + DOPAMINE_AUDIO_HDR_BYTES, name, name_len);
        if (payload_len) memcpy(pkt + DOPAMINE_AUDIO_HDR_BYTES + name_len, payload, payload_len);
        if (!pipe_write_all(g_audio_wfd, pkt, total)) return 0;
    } else {
        uint8_t hdr[DOPAMINE_AUDIO_HDR_BYTES];
        hdr[0] = op;
        hdr[1] = sync;
        memcpy(hdr + 2, &name_len, 2);
        memcpy(hdr + 4, &payload_len, 4);
        if (!pipe_write_all(g_audio_wfd, hdr, sizeof(hdr))) return 0;
        if (name_len && !pipe_write_all(g_audio_wfd, name, name_len)) return 0;
        if (payload_len && !pipe_write_all(g_audio_wfd, payload, payload_len)) return 0;
    }
    if (sync) {
        uint8_t rep[DOPAMINE_AUDIO_REP_BYTES];
        if (!pipe_read_all_timeout(g_audio_rfd, rep, sizeof(rep), timeout_ms)) return 0;
        if (out_status) memcpy(out_status, rep, 4);
        if (out_res) memcpy(out_res, rep + 4, 8);
    }
    return 1;
}

void dopamine_platform_audio_helper_shutdown(void) {
    if (g_audio_wfd >= 0) {
        int32_t st = 0;
        double r = 0.0;
        audio_send_timeout(DOPAMINE_AUDIO_OP_DISPOSE, 1, "", NULL, 0, 2000, &st, &r);
        audio_close_handles();
    }
    if (g_audio_pid > 0) {
        int waited = 0;
        for (int i = 0; i < 50; i++) {
            if (waitpid(g_audio_pid, NULL, WNOHANG) == g_audio_pid) { waited = 1; break; }
            usleep(20000);
        }
        if (!waited) {
            kill(g_audio_pid, SIGTERM);
            for (int i = 0; i < 20; i++) {
                if (waitpid(g_audio_pid, NULL, WNOHANG) == g_audio_pid) { waited = 1; break; }
                usleep(20000);
            }
        }
        if (!waited) {
            kill(g_audio_pid, SIGKILL);
            waitpid(g_audio_pid, NULL, 0);
        }
        g_audio_pid = -1;
    }
    g_audio_ipc_count = 0;
}

static void macos_audio_atexit(void) {
    dopamine_platform_audio_helper_shutdown();
}

int dopamine_platform_audio_helper_start(const char *ext_path, const char *initializer, const char *finalizer) {
    char helper_path[1024] = {0};
    const char *env_helper = getenv("DOPAMINE_AUDIO_HELPER");
    if (env_helper && env_helper[0]) {
        snprintf(helper_path, sizeof(helper_path), "%s", env_helper);
    } else {
        uint32_t sz = sizeof(helper_path);
        if (_NSGetExecutablePath(helper_path, &sz) == 0) {
            char *slash = strrchr(helper_path, '/');
            if (slash) snprintf(slash + 1, sizeof(helper_path) - (size_t)(slash + 1 - helper_path), "dopamine-audio-helper");
        }
    }
    if (helper_path[0] == 0 || access(helper_path, X_OK) != 0) return -10;

    /* Ignore SIGPIPE so an unexpected audio helper exit never kills the game process */
    signal(SIGPIPE, SIG_IGN);

    int to_child[2], from_child[2];
    if (pipe(to_child) != 0) return -11;
    if (pipe(from_child) != 0) { close(to_child[0]); close(to_child[1]); return -11; }

    pid_t pid = fork();
    if (pid < 0) {
        close(to_child[0]); close(to_child[1]); close(from_child[0]); close(from_child[1]);
        return -12;
    }
    if (pid == 0) {
        dup2(to_child[0], STDIN_FILENO);
        dup2(from_child[1], STDOUT_FILENO);
        close(to_child[0]); close(to_child[1]);
        close(from_child[0]); close(from_child[1]);
        execl(helper_path, helper_path, (char *)NULL);
        _exit(127);
    }
    close(to_child[0]);
    close(from_child[1]);
    fcntl(to_child[1], F_SETFD, FD_CLOEXEC);
    fcntl(from_child[0], F_SETFD, FD_CLOEXEC);
    g_audio_pid = pid;
    g_audio_wfd = to_child[1];
    g_audio_rfd = from_child[0];

    if (!g_audio_atexit_registered) {
        atexit(macos_audio_atexit);
        g_audio_atexit_registered = 1;
    }

    size_t l1 = strlen(initializer) + 1;
    size_t l2 = strlen(finalizer) + 1;
    char *pay = (char *)malloc(l1 + l2);
    if (!pay) {
        dopamine_platform_audio_helper_shutdown();
        return -13;
    }
    memcpy(pay, initializer, l1);
    memcpy(pay + l1, finalizer, l2);
    int32_t st = -1;
    double cnt = 0.0;
    int ok = audio_send_timeout(DOPAMINE_AUDIO_OP_LOAD, 1, ext_path, pay, (uint32_t)(l1 + l2), 15000, &st, &cnt);
    free(pay);
    if (!ok || st != 0) {
        dopamine_platform_audio_helper_shutdown();
        return st ? st : -13;
    }
    g_audio_ipc_count = (int)cnt;
    return 0;
}

int dopamine_platform_audio_helper_active(void) {
    return g_audio_wfd >= 0 ? 1 : 0;
}

int dopamine_platform_audio_helper_function_count(void) {
    return g_audio_ipc_count;
}

int dopamine_platform_audio_helper_call(const char *fn_name, uint8_t sync, const void *args, uint32_t args_len,
                                        int32_t *out_status, double *out_res) {
    if (!audio_send_timeout(DOPAMINE_AUDIO_OP_CALL, sync, fn_name, args, args_len, 15000, out_status, out_res)) {
        audio_close_handles();
        return 0;
    }
    return 1;
}

/* ---- macOS Desktop / Process Queries ---- */

int dopamine_platform_shell_open(const char *path) {
    pid_t pid = fork();
    if (pid == 0) {
        pid_t gpid = fork();
        if (gpid == 0) {
            execlp("open", "open", path, (char *)NULL);
            _exit(127);
        }
        _exit(0);
    }
    if (pid > 0) {
        waitpid(pid, NULL, 0);
        return 33;
    }
    return 0;
}

double dopamine_platform_thread_user_ms(void) {
    thread_basic_info_data_t info;
    mach_msg_type_number_t count = THREAD_BASIC_INFO_COUNT;
    if (thread_info(pthread_mach_thread_np(pthread_self()), THREAD_BASIC_INFO, (thread_info_t)&info, &count) == KERN_SUCCESS) {
        return (double)info.user_time.seconds * 1000.0 + (double)info.user_time.microseconds * 0.001;
    }
    return 0.0;
}

double dopamine_platform_thread_kernel_ms(void) {
    thread_basic_info_data_t info;
    mach_msg_type_number_t count = THREAD_BASIC_INFO_COUNT;
    if (thread_info(pthread_mach_thread_np(pthread_self()), THREAD_BASIC_INFO, (thread_info_t)&info, &count) == KERN_SUCCESS) {
        return (double)info.system_time.seconds * 1000.0 + (double)info.system_time.microseconds * 0.001;
    }
    return 0.0;
}

int dopamine_platform_page_faults(void) {
    struct rusage ru;
    return getrusage(RUSAGE_SELF, &ru) == 0 ? (int)(ru.ru_minflt + ru.ru_majflt) : 0;
}

const char *dopamine_platform_gpu_adapter_name(void) {
    return "Apple Silicon GPU (OpenGL/Metal)";
}

int dopamine_platform_gpu_trim(void *driver) { (void)driver; return 0; }
int dopamine_platform_gpu_flush(void *driver) { (void)driver; return 0; }

int dopamine_platform_screen_width(void) {
    return (int)CGDisplayPixelsWide(CGMainDisplayID());
}

int dopamine_platform_screen_height(void) {
    return (int)CGDisplayPixelsHigh(CGMainDisplayID());
}

int dopamine_platform_documents_dir(char *buf, size_t buf_sz) {
    const char *home = getenv("HOME");
    if (!home || !buf || buf_sz == 0) return 0;
    return snprintf(buf, buf_sz, "%s/Documents", home);
}
