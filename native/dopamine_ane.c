/*
 * DopamineBH Cross-Platform Native Engine Bridge (macOS ARM64/x64, Linux, Windows)
 *
 * Provides all HashLink native bindings expected by the converted Brawlhalla Heaps engine:
 *   - bhsound_* : SoundEngineExtension (in-process OR out-of-process x86_64 Wwise helper on ARM64 macOS),
 *                 AIR-compatible Math, JPEG encoding (stb_image_write), thread CPU/fault probes, shell_open
 *   - ncane_*   : Generic ANE loader (native ARM64 SteamAir.framework on macOS, SteamAir.dll on Windows),
 *                 window/OS/DPI/documents queries, SteamNetworkingMessages bridge, video hooks,
 *                 closure string-arg introspection (arg_is_string)
 */
#if defined(__linux__) && !defined(_GNU_SOURCE)
#define _GNU_SOURCE
#endif

#include <hl.h>
#include <math.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "bhfre.h"

#define STB_IMAGE_WRITE_IMPLEMENTATION
#define STBI_WRITE_NO_STDIO
#define STBIW_ASSERT(x)
#include "third_party/stb_image_write.h"

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shellapi.h>
#include <shlobj.h>
#include <psapi.h>
typedef HMODULE dynlib_t;
#else
#include <dlfcn.h>
#include <unistd.h>
#include <fcntl.h>
#include <signal.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <sys/resource.h>
#include <sys/socket.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <arpa/inet.h>
#include <poll.h>
#include <errno.h>
#include <wchar.h>
#ifdef __APPLE__
#include <mach/mach.h>
#include <mach/thread_info.h>
#include <mach-o/dyld.h>
#include <CoreGraphics/CoreGraphics.h>
#include <spawn.h>
extern char **environ;
#endif
typedef void *dynlib_t;
#endif

/* ============================================================================
 * Shared Arena + FRE Wire Codec
 * ============================================================================ */

typedef struct { void **blocks; int count, capacity; } Arena;

static void *arena_alloc(Arena *a, size_t size) {
    void *p = calloc(1, size);
    if (a->count == a->capacity) {
        a->capacity = a->capacity ? a->capacity * 2 : 32;
        a->blocks = (void **)realloc(a->blocks, sizeof(void *) * a->capacity);
    }
    a->blocks[a->count++] = p;
    return p;
}

static void arena_free(Arena *a) {
    for (int i = 0; i < a->count; i++) free(a->blocks[i]);
    free(a->blocks);
}

static BhFreValue *decode_val(Arena *a, const unsigned char *buf, int len, int *pos) {
    BhFreValue *v;
    if (*pos >= len) return NULL;
    v = (BhFreValue *)arena_alloc(a, sizeof(BhFreValue));
    v->type = buf[(*pos)++];
    switch (v->type) {
    case BHFRE_UINT:
    case NCFRE_INT:
        memcpy(&v->u, buf + *pos, 4);
        *pos += 4;
        break;
    case BHFRE_DOUBLE:
        memcpy(&v->d, buf + *pos, 8);
        *pos += 8;
        break;
    case BHFRE_STRING: {
        uint8_t *s;
        memcpy(&v->length, buf + *pos, 4);
        *pos += 4;
        s = (uint8_t *)arena_alloc(a, v->length + 1);
        memcpy(s, buf + *pos, v->length);
        *pos += (int)v->length;
        v->s = s;
        break;
    }
    case BHFRE_ARRAY:
        memcpy(&v->length, buf + *pos, 4);
        *pos += 4;
        v->items = (BhFreValue **)arena_alloc(a, sizeof(BhFreValue *) * (v->length + 1));
        for (uint32_t i = 0; i < v->length; i++) v->items[i] = decode_val(a, buf, len, pos);
        break;
    case NCFRE_BYTES: {
        uint32_t capacity;
        uint8_t *data;
        memcpy(&v->length, buf + *pos, 4);
        memcpy(&v->u, buf + *pos + 4, 4);
        *pos += 8;
        capacity = v->length < 64 ? 64 : v->length;
        data = (uint8_t *)calloc(1, capacity);
        if (data && v->length > 0) memcpy(data, buf + *pos, v->length);
        *pos += (int)v->length;
        v->s = data;
        v->d = data ? (double)capacity : 0.0;
        if (!data) v->length = 0;
        if (v->u > v->length) v->u = v->length;
        break;
    }
    default:
        v->type = BHFRE_NULL;
        break;
    }
    return v;
}

typedef struct { unsigned char *data; int length, capacity; } OutBuf;

static void out_put(OutBuf *o, const void *bytes, int n) {
    if (o->length + n > o->capacity) {
        int cap = o->capacity ? o->capacity : 256;
        while (cap < o->length + n) cap *= 2;
        o->data = (unsigned char *)realloc(o->data, (size_t)cap);
        o->capacity = cap;
    }
    memcpy(o->data + o->length, bytes, (size_t)n);
    o->length += n;
}

static void out_u8(OutBuf *o, unsigned char b) { out_put(o, &b, 1); }

static void out_text(OutBuf *o, const uint8_t *s) {
    uint32_t n = s ? (uint32_t)strlen((const char *)s) : 0;
    out_put(o, &n, 4);
    if (n > 0) out_put(o, s, (int)n);
}

static void encode_val(OutBuf *o, const BhFreValue *v, int depth) {
    if (!v || depth > 16) { out_u8(o, BHFRE_NULL); return; }
    switch (v->type) {
    case BHFRE_UINT:
    case NCFRE_INT:
        out_u8(o, (unsigned char)v->type);
        out_put(o, &v->u, 4);
        break;
    case NCFRE_BOOL:
        out_u8(o, NCFRE_BOOL);
        out_u8(o, v->u ? 1 : 0);
        break;
    case BHFRE_DOUBLE:
        out_u8(o, BHFRE_DOUBLE);
        out_put(o, &v->d, 8);
        break;
    case BHFRE_STRING:
        out_u8(o, BHFRE_STRING);
        out_put(o, &v->length, 4);
        if (v->length > 0) out_put(o, v->s, (int)v->length);
        break;
    case BHFRE_ARRAY:
        out_u8(o, BHFRE_ARRAY);
        out_text(o, v->s);
        out_put(o, &v->length, 4);
        for (uint32_t i = 0; i < v->length; i++) encode_val(o, v->items[i], depth + 1);
        break;
    case NCFRE_BYTES:
        out_u8(o, NCFRE_BYTES);
        out_put(o, &v->length, 4);
        out_put(o, &v->u, 4);
        if (v->length > 0 && v->s) out_put(o, v->s, (int)v->length);
        break;
    default:
        out_u8(o, BHFRE_NULL);
        break;
    }
}

/* ============================================================================
 * Part 1: bhsound_* primitives (Wwise audio, Math, JPEG, ThreadProbe, Shell)
 * ============================================================================ */

static dynlib_t g_snd_mod = NULL;
static void *g_snd_data = NULL;
static FREContextFinalizer g_snd_ctx_fin = NULL;
static FREFinalizer g_snd_ext_fin = NULL;
static const FRENamedFunction *g_snd_funcs = NULL;
static uint32_t g_snd_count = 0;
static int g_snd_ctx = 1;

#ifndef _WIN32
static pid_t g_audio_pid = -1;
static int g_audio_wfd = -1;
static int g_audio_rfd = -1;
static int g_audio_is_socket = 0;
static int g_audio_ipc_count = 0;
static int g_audio_atexit_registered = 0;

static void audio_ipc_close_handles(void) {
    if (g_audio_wfd >= 0) {
        close(g_audio_wfd);
    }
    if (g_audio_rfd >= 0 && g_audio_rfd != g_audio_wfd) {
        close(g_audio_rfd);
    }
    g_audio_wfd = -1;
    g_audio_rfd = -1;
    g_audio_is_socket = 0;
}

static int ipc_write_all(int fd, const void *buf, size_t n) {
    const uint8_t *p = (const uint8_t *)buf;
    size_t sent = 0;
    while (sent < n) {
        ssize_t w;
#ifdef MSG_NOSIGNAL
        if (g_audio_is_socket) {
            w = send(fd, p + sent, n - sent, MSG_NOSIGNAL);
        } else
#endif
        {
            w = write(fd, p + sent, n - sent);
        }
        if (w <= 0) {
            if (w < 0 && errno == EINTR) continue;
            return 0;
        }
        sent += (size_t)w;
    }
    return 1;
}

static int ipc_read_all_timeout(int fd, void *buf, size_t n, int timeout_ms) {
    uint8_t *p = (uint8_t *)buf;
    size_t got = 0;
    while (got < n) {
        if (timeout_ms > 0) {
            struct pollfd pfd;
            pfd.fd = fd;
            pfd.events = POLLIN;
            pfd.revents = 0;
            int pr = poll(&pfd, 1, timeout_ms);
            if (pr < 0) {
                if (errno == EINTR) continue;
                return 0;
            }
            if (pr == 0) return 0; /* timed out */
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

static int audio_ipc_send_timeout(uint8_t op, uint8_t sync, const char *name, const void *payload, uint32_t payload_len,
                                  int timeout_ms, int32_t *out_status, double *out_res) {
    if (g_audio_wfd < 0) return 0;
    uint16_t name_len = name ? (uint16_t)strlen(name) : 0;
    uint8_t hdr[8];
    hdr[0] = op;
    hdr[1] = sync;
    memcpy(hdr + 2, &name_len, 2);
    memcpy(hdr + 4, &payload_len, 4);
    if (!ipc_write_all(g_audio_wfd, hdr, sizeof(hdr))) return 0;
    if (name_len && !ipc_write_all(g_audio_wfd, name, name_len)) return 0;
    if (payload_len && !ipc_write_all(g_audio_wfd, payload, payload_len)) return 0;
    if (sync) {
        uint8_t rep[12];
        if (!ipc_read_all_timeout(g_audio_rfd, rep, sizeof(rep), timeout_ms)) return 0;
        if (out_status) memcpy(out_status, rep, 4);
        if (out_res) memcpy(out_res, rep + 4, 8);
    }
    return 1;
}

static int audio_ipc_send(uint8_t op, uint8_t sync, const char *name, const void *payload, uint32_t payload_len,
                          int32_t *out_status, double *out_res) {
    return audio_ipc_send_timeout(op, sync, name, payload, payload_len, 15000, out_status, out_res);
}

static uint8_t audio_ipc_fn_is_sync(const char *fn) {
    return (strcmp(fn, "Init") == 0 ||
            strcmp(fn, "SetBasePath") == 0 ||
            strcmp(fn, "LoadBank") == 0 ||
            strcmp(fn, "UnloadBank") == 0 ||
            strcmp(fn, "RegisterGameObj") == 0 ||
            strcmp(fn, "PostEvent") == 0) ? 1 : 0;
}

static void audio_ipc_shutdown(void) {
    if (g_audio_wfd >= 0) {
        int32_t st = 0;
        double r = 0.0;
        audio_ipc_send_timeout(4, 1, "", NULL, 0, 2000, &st, &r);
        audio_ipc_close_handles();
    }
    if (g_audio_pid > 0) {
        int waited = 0;
        for (int i = 0; i < 100; i++) {
            if (waitpid(g_audio_pid, NULL, WNOHANG) == g_audio_pid) {
                waited = 1;
                break;
            }
            usleep(20000);
        }
        if (!waited) {
            kill(g_audio_pid, SIGTERM);
            for (int i = 0; i < 25; i++) {
                if (waitpid(g_audio_pid, NULL, WNOHANG) == g_audio_pid) {
                    waited = 1;
                    break;
                }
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

static void audio_ipc_atexit(void) {
    audio_ipc_shutdown();
}

static int try_spawn_audio_helper(const char *fw_path, const char *initializer, const char *finalizer) {
    char helper_path[1024] = {0};
    const char *env_helper = getenv("DOPAMINE_AUDIO_HELPER");
    if (env_helper && env_helper[0]) {
        snprintf(helper_path, sizeof(helper_path), "%s", env_helper);
    } else {
#ifdef __APPLE__
        uint32_t sz = sizeof(helper_path);
        if (_NSGetExecutablePath(helper_path, &sz) == 0) {
            char *slash = strrchr(helper_path, '/');
            if (slash) snprintf(slash + 1, sizeof(helper_path) - (size_t)(slash + 1 - helper_path), "dopamine-audio-helper");
        }
#elif defined(__linux__)
        ssize_t n = readlink("/proc/self/exe", helper_path, sizeof(helper_path) - 1);
        if (n > 0) {
            helper_path[n] = '\0';
            char *slash = strrchr(helper_path, '/');
            if (slash) snprintf(slash + 1, sizeof(helper_path) - (size_t)(slash + 1 - helper_path), "dopamine-audio-helper");
        }
#endif
    }
    if (helper_path[0] == 0 || access(helper_path, X_OK) != 0) return -10;

#ifdef __linux__
    /* On Linux, communicate with the Wine64 Wwise audio helper over loopback TCP so Wine
     * stdout/stderr messages never corrupt the binary protocol and EOF triggers clean exit. */
    int lfd = socket(AF_INET, SOCK_STREAM, 0);
    if (lfd < 0) return -11;
    int one = 1;
    setsockopt(lfd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));
    struct sockaddr_in addr;
    memset(&addr, 0, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    addr.sin_port = 0;
    if (bind(lfd, (struct sockaddr *)&addr, sizeof(addr)) != 0 || listen(lfd, 1) != 0) {
        close(lfd);
        return -11;
    }
    socklen_t alen = sizeof(addr);
    if (getsockname(lfd, (struct sockaddr *)&addr, &alen) != 0) {
        close(lfd);
        return -11;
    }
    int port = (int)ntohs(addr.sin_port);
    char port_str[16];
    snprintf(port_str, sizeof(port_str), "%d", port);

    pid_t pid = fork();
    if (pid < 0) {
        close(lfd);
        return -12;
    }
    if (pid == 0) {
        close(lfd);
        int devnull = open("/dev/null", O_RDWR);
        if (devnull >= 0) {
            dup2(devnull, STDIN_FILENO);
            dup2(devnull, STDOUT_FILENO);
            if (devnull > STDERR_FILENO) close(devnull);
        }
        execl(helper_path, helper_path, "--tcp", port_str, (char *)NULL);
        _exit(127);
    }

    int conn_fd = -1;
    /* Allow up to 25s for first-time Wine prefix initialization, while failing immediately if child exits */
    for (int elapsed_ms = 0; elapsed_ms < 25000; elapsed_ms += 100) {
        struct pollfd pfd;
        pfd.fd = lfd;
        pfd.events = POLLIN;
        pfd.revents = 0;
        int pr = poll(&pfd, 1, 100);
        if (pr > 0 && (pfd.revents & POLLIN)) {
            conn_fd = accept(lfd, NULL, NULL);
            break;
        }
        int wst = 0;
        if (waitpid(pid, &wst, WNOHANG) == pid) {
            pid = -1;
            break;
        }
    }
    close(lfd);
    if (conn_fd < 0) {
        if (pid > 0) {
            kill(pid, SIGTERM);
            waitpid(pid, NULL, 0);
        }
        return -13;
    }
    setsockopt(conn_fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof(one));
    g_audio_pid = pid;
    g_audio_wfd = conn_fd;
    g_audio_rfd = conn_fd;
    g_audio_is_socket = 1;
#else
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
    g_audio_pid = pid;
    g_audio_wfd = to_child[1];
    g_audio_rfd = from_child[0];
    g_audio_is_socket = 0;
#endif

    if (!g_audio_atexit_registered) {
        atexit(audio_ipc_atexit);
        g_audio_atexit_registered = 1;
    }

    size_t l1 = strlen(initializer) + 1;
    size_t l2 = strlen(finalizer) + 1;
    char *pay = (char *)malloc(l1 + l2);
    if (!pay) {
        audio_ipc_shutdown();
        return -13;
    }
    memcpy(pay, initializer, l1);
    memcpy(pay + l1, finalizer, l2);
    int32_t st = -1;
    double cnt = 0.0;
    int ok = audio_ipc_send_timeout(1, 1, fw_path, pay, (uint32_t)(l1 + l2), 15000, &st, &cnt);
    free(pay);
    if (!ok || st != 0) {
        audio_ipc_shutdown();
        return st ? st : -13;
    }
    g_audio_ipc_count = (int)cnt;
    return 0;
}
#endif

HL_PRIM int bhsound_load(vbyte *dll_path, vbyte *initializer, vbyte *finalizer) {
    const char *path = (const char *)dll_path;
    const char *init_s = (const char *)initializer;
    const char *fin_s = (const char *)finalizer;
    const char *muted = getenv("DOPAMINE_MUTE_AUDIO");
    if (muted && muted[0] == '1') return -5;
#ifdef _WIN32
    HMODULE m = LoadLibraryA(path);
    if (!m) return -1;
    FREInitializer init = (FREInitializer)GetProcAddress(m, init_s);
    g_snd_ext_fin = (FREFinalizer)GetProcAddress(m, fin_s);
#else
    void *m = dlopen(path, RTLD_NOW | RTLD_LOCAL);
    if (!m) {
        /* On Apple Silicon ARM64 & Linux, bridge Wwise SoundEngineExtension via out-of-process audio helper */
        int ipc_rc = try_spawn_audio_helper(path, init_s, fin_s);
        return ipc_rc;
    }
    FREInitializer init = (FREInitializer)dlsym(m, init_s);
    g_snd_ext_fin = (FREFinalizer)dlsym(m, fin_s);
#endif
    if (!init) return -2;
    FREContextInitializer ctx_init = NULL;
    init(&g_snd_data, &ctx_init, &g_snd_ctx_fin);
    if (!ctx_init) return -3;
    g_snd_mod = m;
    ctx_init(g_snd_data, (const uint8_t *)"", &g_snd_ctx, &g_snd_count, &g_snd_funcs);
    ncfre_reset();
    return 0;
}

HL_PRIM int bhsound_function_count(void) {
#ifndef _WIN32
    if (g_audio_wfd >= 0) return g_audio_ipc_count;
#endif
    return (int)g_snd_count;
}

HL_PRIM double bhsound_call(vbyte *name, vbyte *args, int length) {
    const char *fn = (const char *)name;
#ifndef _WIN32
    if (g_audio_wfd >= 0) {
        /* Non-blocking fire-and-forget for hot per-frame audio events so Wwise never stalls rendering */
        uint8_t sync = audio_ipc_fn_is_sync(fn);
        int32_t st = 0;
        double res = sync ? NAN : 1.0;
        if (!audio_ipc_send(2, sync, fn, args, (uint32_t)(length > 0 ? length : 0), &st, &res)) {
            audio_ipc_close_handles();
            return NAN;
        }
        return res;
    }
#endif
    if (!g_snd_funcs) return NAN;
    Arena arena = {0};
    BhFreValue *argv[32];
    uint32_t argc = 0;
    int pos = 0;
    while (pos < length && argc < 32) argv[argc++] = decode_val(&arena, args, length, &pos);
    double out = NAN;
    for (uint32_t i = 0; i < g_snd_count; i++) {
        if (strcmp((const char *)g_snd_funcs[i].name, fn) == 0) {
            BhFreValue *ret = (BhFreValue *)g_snd_funcs[i].function(
                &g_snd_ctx, g_snd_funcs[i].functionData, argc, (FREObject *)argv);
            if (ret) {
                if (ret->type == BHFRE_UINT) out = (double)ret->u;
                else if (ret->type == NCFRE_INT) out = (double)(int32_t)ret->u;
                else if (ret->type == BHFRE_DOUBLE) out = ret->d;
                else if (ret->type == NCFRE_BOOL) out = ret->u ? 1.0 : 0.0;
            }
            break;
        }
    }
    arena_free(&arena);
    ncfre_reset();
    return out;
}

HL_PRIM void bhsound_dispose(void) {
#ifndef _WIN32
    audio_ipc_shutdown();
#endif
    if (g_snd_ctx_fin) { g_snd_ctx_fin(&g_snd_ctx); g_snd_ctx_fin = NULL; }
    if (g_snd_ext_fin) { g_snd_ext_fin(g_snd_data); g_snd_ext_fin = NULL; }
    g_snd_funcs = NULL;
    g_snd_count = 0;
}

HL_PRIM vbyte *bhsound_redirect_note(void) {
    static const char empty[] = "";
    return hl_copy_bytes((const vbyte *)empty, 1);
}

/* ---- Math ---- */
HL_PRIM double bhsound_math1(int op, double x) {
    switch (op) {
    case 0: return sin(x);
    case 1: return cos(x);
    case 2: return tan(x);
    case 3: return asin(x);
    case 4: return acos(x);
    case 5: return atan(x);
    case 6: return exp(x);
    case 7: return log(x);
    default: return x;
    }
}

HL_PRIM double bhsound_math2(int op, double x, double y) {
    return op == 0 ? atan2(x, y) : pow(x, y);
}

HL_PRIM int bhsound_math_source(void) { return 0; }

/* ---- JPEG Encode ---- */
typedef struct { unsigned char *out; int cap; int size; } JpegSink;

static void jpeg_put(void *ctx, void *data, int size) {
    JpegSink *s = (JpegSink *)ctx;
    if (s->size < 0 || s->size + size > s->cap) { s->size = -1; return; }
    memcpy(s->out + s->size, data, (size_t)size);
    s->size += size;
}

HL_PRIM int bhsound_jpeg_encode(vbyte *words, int stride, int x, int y, int width, int height, int quality,
                                vbyte *out, int cap) {
    JpegSink sink = {(unsigned char *)out, cap, 0};
    if (width <= 0 || height <= 0) return -1;
    unsigned char *rgb = (unsigned char *)malloc((size_t)width * (size_t)height * 3);
    if (!rgb) return -1;
    for (int row = 0; row < height; row++) {
        const unsigned int *src = (const unsigned int *)words + (size_t)(y + row) * (size_t)stride + x;
        unsigned char *dst = rgb + (size_t)row * (size_t)width * 3;
        for (int col = 0; col < width; col++) {
            unsigned int c = src[col];
            dst[0] = (unsigned char)(c >> 16);
            dst[1] = (unsigned char)(c >> 8);
            dst[2] = (unsigned char)c;
            dst += 3;
        }
    }
    int ok = stbi_write_jpg_to_func(jpeg_put, &sink, width, height, 3, rgb, quality);
    free(rgb);
    return ok ? sink.size : -1;
}

/* ---- Shell Open ---- */
HL_PRIM int bhsound_shell_open(vbyte *path) {
#ifdef _WIN32
    return (int)(INT_PTR)ShellExecuteW(NULL, L"open", (LPCWSTR)path, NULL, NULL, SW_SHOWNORMAL);
#elif defined(__APPLE__)
    pid_t pid = fork();
    if (pid == 0) { execlp("open", "open", (const char *)path, (char *)NULL); _exit(127); }
    return pid > 0 ? 33 : 0;
#else
    pid_t pid = fork();
    if (pid == 0) { execlp("xdg-open", "xdg-open", (const char *)path, (char *)NULL); _exit(127); }
    return pid > 0 ? 33 : 0;
#endif
}

/* ---- ThreadProbe (macOS mach thread_info + POSIX rusage) ---- */
HL_PRIM double bhsound_thread_user_ms(void) {
#ifdef __APPLE__
    thread_basic_info_data_t info;
    mach_msg_type_number_t count = THREAD_BASIC_INFO_COUNT;
    if (thread_info(mach_thread_self(), THREAD_BASIC_INFO, (thread_info_t)&info, &count) == KERN_SUCCESS) {
        return (double)info.user_time.seconds * 1000.0 + (double)info.user_time.microseconds * 0.001;
    }
    return 0.0;
#elif defined(_WIN32)
    FILETIME c, e, k, u;
    if (!GetThreadTimes(GetCurrentThread(), &c, &e, &k, &u)) return 0.0;
    ULARGE_INTEGER v; v.LowPart = u.dwLowDateTime; v.HighPart = u.dwHighDateTime;
    return (double)v.QuadPart / 10000.0;
#else
    struct rusage ru;
    if (getrusage(RUSAGE_SELF, &ru) == 0)
        return (double)ru.ru_utime.tv_sec * 1000.0 + (double)ru.ru_utime.tv_usec * 0.001;
    return 0.0;
#endif
}

HL_PRIM double bhsound_thread_kernel_ms(void) {
#ifdef __APPLE__
    thread_basic_info_data_t info;
    mach_msg_type_number_t count = THREAD_BASIC_INFO_COUNT;
    if (thread_info(mach_thread_self(), THREAD_BASIC_INFO, (thread_info_t)&info, &count) == KERN_SUCCESS) {
        return (double)info.system_time.seconds * 1000.0 + (double)info.system_time.microseconds * 0.001;
    }
    return 0.0;
#elif defined(_WIN32)
    FILETIME c, e, k, u;
    if (!GetThreadTimes(GetCurrentThread(), &c, &e, &k, &u)) return 0.0;
    ULARGE_INTEGER v; v.LowPart = k.dwLowDateTime; v.HighPart = k.dwHighDateTime;
    return (double)v.QuadPart / 10000.0;
#else
    struct rusage ru;
    if (getrusage(RUSAGE_SELF, &ru) == 0)
        return (double)ru.ru_stime.tv_sec * 1000.0 + (double)ru.ru_stime.tv_usec * 0.001;
    return 0.0;
#endif
}

HL_PRIM double bhsound_thread_mcycles(void) { return 0.0; }

HL_PRIM int bhsound_page_faults(void) {
#ifdef _WIN32
    PROCESS_MEMORY_COUNTERS pmc;
    return K32GetProcessMemoryInfo(GetCurrentProcess(), &pmc, sizeof(pmc)) ? (int)pmc.PageFaultCount : 0;
#else
    struct rusage ru;
    return getrusage(RUSAGE_SELF, &ru) == 0 ? (int)(ru.ru_minflt + ru.ru_majflt) : 0;
#endif
}

HL_PRIM int bhsound_stall_start(int threshold_ms) { (void)threshold_ms; return 1; }
HL_PRIM void bhsound_stall_frame(int begin) { (void)begin; }
HL_PRIM vbyte *bhsound_stall_take(void) { static const char e[] = ""; return hl_copy_bytes((const vbyte *)e, 1); }

HL_PRIM int bhsound_gpu_choose_adapter(void) { return 0; }
HL_PRIM vbyte *bhsound_gpu_adapter_name(void) {
#ifdef __APPLE__
    static const char s[] = "Apple Silicon GPU (OpenGL/Metal)";
#else
    static const char s[] = "Native GPU";
#endif
    return hl_copy_bytes((const vbyte *)s, (int)sizeof(s));
}

/* ============================================================================
 * Part 2: ncane_* primitives (SteamAir native ARM64/x64, OS/Window, Video)
 * ============================================================================ */

enum { MAX_EXTS = 8 };

typedef struct {
    dynlib_t mod;
    void *data;
    FREContextFinalizer ctx_fin;
    FREFinalizer ext_fin;
    const FRENamedFunction *funcs;
    uint32_t count;
    int token;
    int is_audio_ipc;
} NcExt;

static NcExt g_exts[MAX_EXTS];
static int g_ext_count = 0;

HL_PRIM int ncane_load(vbyte *dll_path, vbyte *search_dir, vbyte *initializer, vbyte *finalizer) {
    (void)search_dir;
    const char *path = (const char *)dll_path;
    const char *init_s = (const char *)initializer;
    const char *fin_s = (const char *)finalizer;
    if (g_ext_count >= MAX_EXTS) return -1;
    /* In explicit offline mode, let BuiltinExtensions handle SteamAir cleanly */
    const char *offline = getenv("BH_PORT_OFFLINE");
    if (offline && offline[0] == '1' && strstr(path, "SteamAir")) {
        return -5;
    }
    const char *muted = getenv("DOPAMINE_MUTE_AUDIO");
    if (muted && muted[0] == '1' && strstr(path, "SoundEngineExtension")) {
        return -5;
    }
    NcExt *e = &g_exts[g_ext_count];
    memset(e, 0, sizeof(*e));
#ifdef _WIN32
    e->mod = LoadLibraryA(path);
    if (!e->mod) return -3;
    FREInitializer init = (FREInitializer)GetProcAddress(e->mod, init_s);
    e->ext_fin = (FREFinalizer)GetProcAddress(e->mod, fin_s);
#else
    e->mod = dlopen(path, RTLD_NOW | RTLD_GLOBAL);
    if (!e->mod) {
        /* On Apple Silicon ARM64, bridge x86_64 SoundEngineExtension via out-of-process helper */
        if (strstr(path, "SoundEngineExtension")) {
            if (try_spawn_audio_helper(path, init_s, fin_s) == 0) {
                e->is_audio_ipc = 1;
                e->count = (uint32_t)g_audio_ipc_count;
                e->token = g_ext_count + 1;
                return g_ext_count++;
            }
        }
        fprintf(stderr, "dopamine ncane_load(%s): %s\n", path, dlerror());
        return -3;
    }
    FREInitializer init = (FREInitializer)dlsym(e->mod, init_s);
    e->ext_fin = (FREFinalizer)dlsym(e->mod, fin_s);
#endif
    if (!init) return -4;
    FREContextInitializer ctx_init = NULL;
    init(&e->data, &ctx_init, &e->ctx_fin);
    if (!ctx_init) return -4;
    e->token = g_ext_count + 1;
    ctx_init(e->data, (const uint8_t *)"", &e->token, &e->count, &e->funcs);
    ncfre_reset();
#ifndef _WIN32
    /* SteamAir.framework dereferences SteamApps() without a NULL check if Steam is not running */
    if (strstr(path, "SteamAir")) {
        typedef void *(*steam_iface_fn)(void);
        steam_iface_fn steam_apps = (steam_iface_fn)dlsym(RTLD_DEFAULT, "SteamApps");
        steam_iface_fn steam_user = (steam_iface_fn)dlsym(RTLD_DEFAULT, "SteamUser");
        if ((steam_apps && !steam_apps()) || (steam_user && !steam_user())) {
            fprintf(stderr, "dopamine: Steam client not running; falling back to offline Steam stub\n");
            if (e->ctx_fin) { e->ctx_fin(&e->token); e->ctx_fin = NULL; }
            if (e->ext_fin) { e->ext_fin(e->data); e->ext_fin = NULL; }
            e->count = 0;
            return -5;
        }
    }
#endif
    return g_ext_count++;
}

HL_PRIM int ncane_function_count(int handle) {
    return (handle >= 0 && handle < g_ext_count) ? (int)g_exts[handle].count : 0;
}

HL_PRIM vbyte *ncane_call(int handle, vbyte *name, vbyte *args, int length, int *out_length) {
    Arena arena = {0};
    BhFreValue *argv[64];
    uint32_t argc = 0;
    int pos = 0;
    OutBuf out = {0};
    vbyte *result = NULL;
    *out_length = -1;
    if (handle < 0 || handle >= g_ext_count) return NULL;
    NcExt *e = &g_exts[handle];
#ifndef _WIN32
    if (e->is_audio_ipc) {
        const char *fn = (const char *)name;
        uint8_t sync = audio_ipc_fn_is_sync(fn);
        int32_t st = 0;
        double res = sync ? 0.0 : 1.0;
        if (g_audio_wfd >= 0) {
            if (!audio_ipc_send(2, sync, fn, args, (uint32_t)(length > 0 ? length : 0), &st, &res)) {
                /* Do not crash gameplay if the out-of-process audio helper exits unexpectedly */
                audio_ipc_close_handles();
                res = 0.0;
            }
        } else {
            res = 0.0;
        }
        BhFreValue rv;
        memset(&rv, 0, sizeof(rv));
        if (isfinite(res) && res >= 0.0 && res <= 4294967295.0 && floor(res) == res) {
            rv.type = BHFRE_UINT;
            rv.u = (uint32_t)res;
        } else {
            rv.type = BHFRE_DOUBLE;
            rv.d = res;
        }
        encode_val(&out, &rv, 0);
        result = hl_alloc_bytes(out.length);
        memcpy(result, out.data, (size_t)out.length);
        *out_length = out.length;
        free(out.data);
        return result;
    }
#endif
    for (uint32_t i = 0; i < e->count; i++) {
        if (strcmp((const char *)e->funcs[i].name, (const char *)name) != 0) continue;
        while (pos < length && argc < 64) argv[argc++] = decode_val(&arena, args, length, &pos);
        BhFreValue *val = (BhFreValue *)e->funcs[i].function(&e->token, e->funcs[i].functionData, argc, (FREObject *)argv);
        encode_val(&out, val, 0);
        for (uint32_t k = 0; k < argc; k++) {
            if (argv[k] && argv[k]->type == NCFRE_BYTES) encode_val(&out, argv[k], 0);
        }
        break;
    }
    for (uint32_t k = 0; k < argc; k++) {
        if (argv[k] && argv[k]->type == NCFRE_BYTES && argv[k]->s) {
            free((void *)argv[k]->s);
            argv[k]->s = NULL;
        }
    }
    arena_free(&arena);
    ncfre_reset();
    if (out.length > 0) {
        result = hl_alloc_bytes(out.length);
        memcpy(result, out.data, (size_t)out.length);
        *out_length = out.length;
    }
    free(out.data);
    return result;
}

HL_PRIM vbyte *ncane_pop_event(int *out_handle, int *out_length) {
    void *ctx = NULL;
    char *code = NULL, *level = NULL;
    *out_handle = -1;
    *out_length = 0;
    if (!ncfre_pop_event(&ctx, &code, &level)) return NULL;
    for (int i = 0; i < g_ext_count; i++) {
        if ((void *)&g_exts[i].token == ctx) *out_handle = i;
    }
    size_t cl = code ? strlen(code) : 0;
    size_t ll = level ? strlen(level) : 0;
    vbyte *res = hl_alloc_bytes((int)(cl + ll + 2));
    memcpy(res, code ? code : "", cl + 1);
    memcpy(res + cl + 1, level ? level : "", ll + 1);
    *out_length = (int)(cl + ll + 2);
    ncfre_free(code);
    ncfre_free(level);
    return res;
}

HL_PRIM void ncane_dispose(int handle) {
    if (handle < 0 || handle >= g_ext_count) return;
    NcExt *e = &g_exts[handle];
#ifndef _WIN32
    if (e->is_audio_ipc) {
        audio_ipc_shutdown();
        e->is_audio_ipc = 0;
    }
#endif
    if (e->ctx_fin) { e->ctx_fin(&e->token); e->ctx_fin = NULL; }
    if (e->ext_fin) { e->ext_fin(e->data); e->ext_fin = NULL; }
    e->count = 0;
}

HL_PRIM bool ncane_arg_is_string(vdynamic *fn, int index) {
    vclosure *c = (vclosure *)fn;
    if (!c || !c->t || c->t->kind != HFUN || !c->t->fun) return false;
    if (index < 0 || index >= c->t->fun->nargs) return false;
    hl_type *arg = c->t->fun->args[index];
    if (!arg || arg->kind != HOBJ || !arg->obj || !arg->obj->name) return false;
    /* HashLink uchar is UTF-16 (uint16_t) on all platforms */
    static const uchar kString[] = { 'S', 't', 'r', 'i', 'n', 'g', 0 };
    const uchar *s = arg->obj->name;
    for (int i = 0; i < 7; i++) {
        if (s[i] != kString[i]) return false;
    }
    return true;
}

/* ---- Window & OS Helpers ---- */
HL_PRIM void ncane_window_flash(void) {}
HL_PRIM bool ncane_window_foreground(void) { return true; }
HL_PRIM int ncane_os_version(void) { return (15 << 24); }
HL_PRIM int ncane_screen_dpi(void) { return 144; }

HL_PRIM int ncane_screen_width(void) {
#ifdef __APPLE__
    return (int)CGDisplayPixelsWide(CGMainDisplayID());
#else
    return 1920;
#endif
}

HL_PRIM int ncane_screen_height(void) {
#ifdef __APPLE__
    return (int)CGDisplayPixelsHigh(CGMainDisplayID());
#else
    return 1080;
#endif
}

HL_PRIM bool ncane_clipboard_bitmap(vbyte *pixels, int width, int height) {
    (void)pixels; (void)width; (void)height;
    return false;
}

HL_PRIM vbyte *ncane_documents_directory(int *out_length) {
    const char *home = getenv("HOME");
    char buf[1024];
    if (!home) { *out_length = 0; return NULL; }
    int n = snprintf(buf, sizeof(buf), "%s/Documents", home);
    vbyte *res = hl_alloc_bytes(n + 1);
    memcpy(res, buf, (size_t)n + 1);
    *out_length = n;
    return res;
}

HL_PRIM vbyte *ncane_file_version(vbyte *path, int *out_length) {
    (void)path;
    static const char ver[] = "51,1,1,4";
    int n = (int)sizeof(ver) - 1;
    vbyte *res = hl_alloc_bytes(n + 1);
    memcpy(res, ver, (size_t)n + 1);
    *out_length = n;
    return res;
}

/* ---- Video & Steam P2P stubs (safe cross-platform fallbacks) ---- */
HL_PRIM int ncane_video_open(vbyte *u) { (void)u; return -1; }
HL_PRIM int ncane_video_poll(int h) { (void)h; return 0; }
HL_PRIM int ncane_video_error(int h) { (void)h; return 1; }
HL_PRIM int ncane_video_width(int h) { (void)h; return 0; }
HL_PRIM int ncane_video_height(int h) { (void)h; return 0; }
HL_PRIM double ncane_video_duration(int h) { (void)h; return 0.0; }
HL_PRIM double ncane_video_time(int h) { (void)h; return 0.0; }
HL_PRIM bool ncane_video_tick(int h) { (void)h; return false; }
HL_PRIM bool ncane_video_copy(int h, vbyte *b, int w, int ht) { (void)h; (void)b; (void)w; (void)ht; return false; }
HL_PRIM void ncane_video_volume(int h, double v) { (void)h; (void)v; }
HL_PRIM void ncane_video_pause(int h, bool p) { (void)h; (void)p; }
HL_PRIM void ncane_video_seek(int h, double t) { (void)h; (void)t; }
HL_PRIM void ncane_video_close(int h) { (void)h; }

HL_PRIM int ncane_steam_open(void) { return -1; }
HL_PRIM vbyte *ncane_steam_status(int *n) { *n = 0; return NULL; }
HL_PRIM vbyte *ncane_steam_link(vbyte *id, int *n) { (void)id; *n = 0; return NULL; }
HL_PRIM void ncane_steam_pump(void) {}
HL_PRIM vbyte *ncane_steam_me(int *n) { *n = 0; return NULL; }
HL_PRIM vbyte *ncane_steam_friends(int *n) { *n = 0; return NULL; }
HL_PRIM vbyte *ncane_steam_avatar(vbyte *id, int *w, int *h) { (void)id; *w = 0; *h = 0; return NULL; }
HL_PRIM int ncane_steam_send(vbyte *id, vbyte *d, int l, int ch, bool rel) { (void)id; (void)d; (void)l; (void)ch; (void)rel; return -1; }
HL_PRIM vbyte *ncane_steam_receive(int ch, int *n) { (void)ch; *n = 0; return NULL; }
HL_PRIM vbyte *ncane_steam_request(int *n) { *n = 0; return NULL; }
HL_PRIM bool ncane_steam_accept(vbyte *id) { (void)id; return false; }
HL_PRIM bool ncane_steam_close(vbyte *id) { (void)id; return false; }
HL_PRIM int ncane_steam_state(vbyte *id) { (void)id; return 0; }

/* ---- HashLink DEFINE_PRIM declarations ---- */
#undef HL_NAME
#define HL_NAME(n) bhsound_##n
DEFINE_PRIM(_I32, load, _BYTES _BYTES _BYTES);
DEFINE_PRIM(_I32, function_count, _NO_ARG);
DEFINE_PRIM(_F64, call, _BYTES _BYTES _I32);
DEFINE_PRIM(_VOID, dispose, _NO_ARG);
DEFINE_PRIM(_BYTES, redirect_note, _NO_ARG);
DEFINE_PRIM(_F64, math1, _I32 _F64);
DEFINE_PRIM(_F64, math2, _I32 _F64 _F64);
DEFINE_PRIM(_I32, math_source, _NO_ARG);
DEFINE_PRIM(_I32, jpeg_encode, _BYTES _I32 _I32 _I32 _I32 _I32 _I32 _BYTES _I32);
DEFINE_PRIM(_I32, shell_open, _BYTES);
DEFINE_PRIM(_F64, thread_user_ms, _NO_ARG);
DEFINE_PRIM(_F64, thread_kernel_ms, _NO_ARG);
DEFINE_PRIM(_F64, thread_mcycles, _NO_ARG);
DEFINE_PRIM(_I32, page_faults, _NO_ARG);
DEFINE_PRIM(_I32, stall_start, _I32);
DEFINE_PRIM(_VOID, stall_frame, _I32);
DEFINE_PRIM(_BYTES, stall_take, _NO_ARG);
DEFINE_PRIM(_I32, gpu_choose_adapter, _NO_ARG);
DEFINE_PRIM(_BYTES, gpu_adapter_name, _NO_ARG);
#undef HL_NAME

#define HL_NAME(n) ncane_##n
DEFINE_PRIM(_I32, load, _BYTES _BYTES _BYTES _BYTES);
DEFINE_PRIM(_I32, function_count, _I32);
DEFINE_PRIM(_BYTES, call, _I32 _BYTES _BYTES _I32 _REF(_I32));
DEFINE_PRIM(_BYTES, pop_event, _REF(_I32) _REF(_I32));
DEFINE_PRIM(_VOID, dispose, _I32);
DEFINE_PRIM(_BOOL, arg_is_string, _DYN _I32);
DEFINE_PRIM(_VOID, window_flash, _NO_ARG);
DEFINE_PRIM(_BOOL, window_foreground, _NO_ARG);
DEFINE_PRIM(_I32, os_version, _NO_ARG);
DEFINE_PRIM(_I32, screen_dpi, _NO_ARG);
DEFINE_PRIM(_I32, screen_width, _NO_ARG);
DEFINE_PRIM(_I32, screen_height, _NO_ARG);
DEFINE_PRIM(_BOOL, clipboard_bitmap, _BYTES _I32 _I32);
DEFINE_PRIM(_BYTES, documents_directory, _REF(_I32));
DEFINE_PRIM(_BYTES, file_version, _BYTES _REF(_I32));
DEFINE_PRIM(_I32, video_open, _BYTES);
DEFINE_PRIM(_I32, video_poll, _I32);
DEFINE_PRIM(_I32, video_error, _I32);
DEFINE_PRIM(_I32, video_width, _I32);
DEFINE_PRIM(_I32, video_height, _I32);
DEFINE_PRIM(_F64, video_duration, _I32);
DEFINE_PRIM(_F64, video_time, _I32);
DEFINE_PRIM(_BOOL, video_tick, _I32);
DEFINE_PRIM(_BOOL, video_copy, _I32 _BYTES _I32 _I32);
DEFINE_PRIM(_VOID, video_volume, _I32 _F64);
DEFINE_PRIM(_VOID, video_pause, _I32 _BOOL);
DEFINE_PRIM(_VOID, video_seek, _I32 _F64);
DEFINE_PRIM(_VOID, video_close, _I32);
DEFINE_PRIM(_I32, steam_open, _NO_ARG);
DEFINE_PRIM(_BYTES, steam_status, _REF(_I32));
DEFINE_PRIM(_BYTES, steam_link, _BYTES _REF(_I32));
DEFINE_PRIM(_VOID, steam_pump, _NO_ARG);
DEFINE_PRIM(_BYTES, steam_me, _REF(_I32));
DEFINE_PRIM(_BYTES, steam_friends, _REF(_I32));
DEFINE_PRIM(_BYTES, steam_avatar, _BYTES _REF(_I32) _REF(_I32));
DEFINE_PRIM(_I32, steam_send, _BYTES _BYTES _I32 _I32 _BOOL);
DEFINE_PRIM(_BYTES, steam_receive, _I32 _REF(_I32));
DEFINE_PRIM(_BYTES, steam_request, _REF(_I32));
DEFINE_PRIM(_BOOL, steam_accept, _BYTES);
DEFINE_PRIM(_BOOL, steam_close, _BYTES);
DEFINE_PRIM(_I32, steam_state, _BYTES);
#undef HL_NAME
