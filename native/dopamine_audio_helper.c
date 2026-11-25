/*
 * DopamineBH Out-of-Process Wwise Audio Helper
 *
 * Bridges Brawlhalla's Audiokinetic Wwise SoundEngineExtension outside the main native process:
 *   - macOS ARM64: runs as an x86_64 binary under Rosetta 2 loading SoundEngineExtension.framework
 *                  over stdin/stdout pipes (or --tcp <port>).
 *   - Linux x86_64: compiled via Winelib (winegcc) loading the Steam depot's Windows x86_64
 *                   SoundEngineExtension.dll with our Adobe AIR.dll FRE shim over loopback TCP
 *                   (--tcp <port>), outputting live WASAPI -> PipeWire/PulseAudio audio.
 *
 * Wire protocol (little-endian framed messages over pipes or TCP socket):
 *   Request:  uint8_t op | uint8_t sync | uint16_t name_len | uint32_t payload_len | name[name_len] | payload[payload_len]
 *   Response (sent only when sync != 0): int32_t status | double result
 *   Ops:
 *     1 = LOAD   (name = extension path, payload = initializer\0finalizer\0)
 *     2 = CALL   (name = FRE function name, payload = serialized BhFreValue args)
 *     3 = COUNT  (returns function count in status)
 *     4 = DISPOSE & EXIT
 */

#if defined(_WIN32) || defined(__WINE__)
#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <objbase.h>
#endif

#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <math.h>
#include "bhfre.h"

#if !defined(_WIN32) && !defined(__WINE__)
#include <unistd.h>
#include <dlfcn.h>
#include <errno.h>
#include <sys/socket.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <arpa/inet.h>
#endif

typedef struct { void **blocks; int count, capacity; } Arena;

static void *arena_alloc(Arena *a, size_t size) {
    void *p = calloc(1, size);
    if (!p) return NULL;
    if (a->count == a->capacity) {
        int cap = a->capacity ? a->capacity * 2 : 32;
        void **grown = (void **)realloc(a->blocks, sizeof(void *) * (size_t)cap);
        if (!grown) { free(p); return NULL; }
        a->blocks = grown;
        a->capacity = cap;
    }
    a->blocks[a->count++] = p;
    return p;
}

static void arena_free(Arena *a) {
    for (int i = 0; i < a->count; i++) free(a->blocks[i]);
    free(a->blocks);
}

static BhFreValue *decode_arg(Arena *a, const unsigned char *buf, int len, int *pos) {
    BhFreValue *v;
    if (*pos >= len) return NULL;
    v = (BhFreValue *)arena_alloc(a, sizeof(BhFreValue));
    if (!v) return NULL;
    v->type = buf[(*pos)++];
    switch (v->type) {
    case BHFRE_UINT:
    case NCFRE_INT:
        if (*pos + 4 > len) { v->type = BHFRE_NULL; return v; }
        memcpy(&v->u, buf + *pos, 4);
        *pos += 4;
        break;
    case NCFRE_BOOL:
        if (*pos + 1 > len) { v->type = BHFRE_NULL; return v; }
        v->u = buf[(*pos)++] ? 1u : 0u;
        break;
    case BHFRE_DOUBLE:
        if (*pos + 8 > len) { v->type = BHFRE_NULL; return v; }
        memcpy(&v->d, buf + *pos, 8);
        *pos += 8;
        break;
    case BHFRE_STRING: {
        if (*pos + 4 > len) { v->type = BHFRE_NULL; return v; }
        memcpy(&v->length, buf + *pos, 4);
        *pos += 4;
        if (*pos + (int)v->length > len) { v->type = BHFRE_NULL; return v; }
        uint8_t *s = (uint8_t *)arena_alloc(a, (size_t)v->length + 1);
        if (!s) { v->type = BHFRE_NULL; return v; }
        if (v->length > 0) memcpy(s, buf + *pos, v->length);
        *pos += (int)v->length;
        v->s = s;
        break;
    }
    case BHFRE_ARRAY: {
        if (*pos + 4 > len) { v->type = BHFRE_NULL; return v; }
        memcpy(&v->length, buf + *pos, 4);
        *pos += 4;
        v->items = (BhFreValue **)arena_alloc(a, sizeof(BhFreValue *) * ((size_t)v->length + 1));
        if (!v->items) { v->type = BHFRE_NULL; return v; }
        for (uint32_t i = 0; i < v->length; i++) v->items[i] = decode_arg(a, buf, len, pos);
        break;
    }
    case NCFRE_BYTES: {
        if (*pos + 8 > len) { v->type = BHFRE_NULL; return v; }
        memcpy(&v->length, buf + *pos, 4);
        memcpy(&v->u, buf + *pos + 4, 4);
        *pos += 8;
        if (*pos + (int)v->length > len) { v->type = BHFRE_NULL; return v; }
        uint8_t *s = (uint8_t *)arena_alloc(a, (size_t)v->length + 1);
        if (!s) { v->type = BHFRE_NULL; return v; }
        if (v->length > 0) memcpy(s, buf + *pos, v->length);
        *pos += (int)v->length;
        v->s = s;
        break;
    }
    default:
        v->type = BHFRE_NULL;
        break;
    }
    return v;
}

#if defined(_WIN32) || defined(__WINE__)

static size_t posix_to_wine_path(const char *in, char *out, size_t out_sz) {
    if (!in || !out || out_sz == 0) return 0;
    size_t pos = 0;
    if (in[0] == '/') {
        if (out_sz < 3) { out[0] = 0; return 0; }
        out[pos++] = 'Z';
        out[pos++] = ':';
        for (const char *p = in; *p && pos + 1 < out_sz; p++) {
            out[pos++] = (*p == '/') ? '\\' : *p;
        }
    } else {
        for (const char *p = in; *p && pos + 1 < out_sz; p++) {
            out[pos++] = *p;
        }
    }
    out[pos] = '\0';
    return pos;
}

static int sock_read_exact(SOCKET s, void *buf, size_t n) {
    char *p = (char *)buf;
    size_t got = 0;
    while (got < n) {
        int r = recv(s, p + got, (int)(n - got), 0);
        if (r <= 0) return 0;
        got += (size_t)r;
    }
    return 1;
}

static int sock_write_exact(SOCKET s, const void *buf, size_t n) {
    const char *p = (const char *)buf;
    size_t sent = 0;
    while (sent < n) {
        int w = send(s, p + sent, (int)(n - sent), 0);
        if (w <= 0) return 0;
        sent += (size_t)w;
    }
    return 1;
}

static void send_reply_sock(SOCKET s, int32_t status, double result) {
    uint8_t out[12];
    memcpy(out, &status, 4);
    memcpy(out + 4, &result, 8);
    sock_write_exact(s, out, sizeof(out));
}

static SOCKET connect_loopback_tcp(int port) {
    SOCKET s = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (s == INVALID_SOCKET) return INVALID_SOCKET;
    int one = 1;
    setsockopt(s, IPPROTO_TCP, TCP_NODELAY, (const char *)&one, sizeof(one));

    struct sockaddr_in addr;
    memset(&addr, 0, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    addr.sin_port = htons((uint16_t)port);

    for (int attempt = 0; attempt < 20; attempt++) {
        if (connect(s, (struct sockaddr *)&addr, sizeof(addr)) == 0) {
            return s;
        }
        Sleep(10);
    }
    closesocket(s);
    return INVALID_SOCKET;
}

typedef void (DOPAMINE_FRE_CALL *ncfre_reset_fn_t)(void);

int main(int argc, char **argv) {
    int tcp_port = 0;
    for (int i = 1; i + 1 < argc; i++) {
        if (strcmp(argv[i], "--tcp") == 0) {
            tcp_port = atoi(argv[i + 1]);
            break;
        }
    }
    if (tcp_port <= 0 || tcp_port > 65535) {
        fprintf(stderr, "dopamine-audio-helper: usage: --tcp <port>\n");
        return 2;
    }

    WSADATA wsa;
    if (WSAStartup(MAKEWORD(2, 2), &wsa) != 0) {
        fprintf(stderr, "dopamine-audio-helper: WSAStartup failed\n");
        return 3;
    }
    HRESULT com_hr = CoInitializeEx(NULL, COINIT_MULTITHREADED);

    SOCKET sock = connect_loopback_tcp(tcp_port);
    if (sock == INVALID_SOCKET) {
        fprintf(stderr, "dopamine-audio-helper: failed to connect to 127.0.0.1:%d\n", tcp_port);
        if (SUCCEEDED(com_hr)) CoUninitialize();
        WSACleanup();
        return 4;
    }

    /* Preload Adobe AIR.dll shim so SoundEngineExtension.dll resolves FRE* imports */
    HMODULE air_mod = LoadLibraryA("Adobe AIR.dll");
    ncfre_reset_fn_t fre_reset = air_mod ? (ncfre_reset_fn_t)GetProcAddress(air_mod, "ncfre_reset") : NULL;
    if (!air_mod) {
        fprintf(stderr, "dopamine-audio-helper: LoadLibraryA(Adobe AIR.dll) failed (err=%lu)\n", GetLastError());
    }

    HMODULE mod = NULL;
    void *ext_data = NULL;
    FREContextFinalizer ctx_finalizer = NULL;
    FREFinalizer ext_finalizer = NULL;
    const FRENamedFunction *functions = NULL;
    uint32_t function_count = 0;
    int ctx_token = 1;
    int disposed = 0;

    for (;;) {
        uint8_t hdr[8];
        if (!sock_read_exact(sock, hdr, sizeof(hdr))) break;
        uint8_t op = hdr[0];
        uint8_t sync = hdr[1];
        uint16_t name_len = 0;
        uint32_t payload_len = 0;
        memcpy(&name_len, hdr + 2, 2);
        memcpy(&payload_len, hdr + 4, 4);

        if (name_len > 4096 || payload_len > (16u << 20)) break;

        char *name = (char *)malloc((size_t)name_len + 1);
        uint8_t *payload = payload_len ? (uint8_t *)malloc(payload_len) : NULL;
        if (!name || (payload_len && !payload)) { free(name); free(payload); break; }

        if (name_len && !sock_read_exact(sock, name, name_len)) { free(name); free(payload); break; }
        name[name_len] = 0;
        if (payload_len && !sock_read_exact(sock, payload, payload_len)) { free(name); free(payload); break; }

        if (op == 1) {
            /* LOAD */
            const char *init_name = payload ? (const char *)payload : "SoundEngineExtInitializer";
            const char *fin_name = "SoundEngineExtFinalizer";
            if (payload && payload_len > 0) {
                size_t l1 = strnlen(init_name, payload_len);
                if (l1 + 1 < payload_len) fin_name = (const char *)(payload + l1 + 1);
            }
            char win_path[4096];
            posix_to_wine_path(name, win_path, sizeof(win_path));
            mod = LoadLibraryA(win_path);
            if (!mod) {
                fprintf(stderr, "dopamine-audio-helper: LoadLibraryA(%s) failed (err=%lu)\n", win_path, GetLastError());
                if (sync) send_reply_sock(sock, -3, NAN);
            } else {
                FREInitializer init = (FREInitializer)GetProcAddress(mod, init_name);
                ext_finalizer = (FREFinalizer)GetProcAddress(mod, fin_name);
                FREContextInitializer ctx_init = NULL;
                if (!init) {
                    fprintf(stderr, "dopamine-audio-helper: GetProcAddress(%s) failed\n", init_name);
                    if (sync) send_reply_sock(sock, -4, NAN);
                } else {
                    init(&ext_data, &ctx_init, &ctx_finalizer);
                    if (!ctx_init) {
                        if (sync) send_reply_sock(sock, -5, NAN);
                    } else {
                        ctx_init(ext_data, (const uint8_t *)"", &ctx_token, &function_count, &functions);
                        if (fre_reset) fre_reset();
                        if (sync) send_reply_sock(sock, 0, (double)function_count);
                    }
                }
            }
        } else if (op == 2) {
            /* CALL */
            double res = NAN;
            int32_t found = -1;
            if (functions) {
                Arena arena = {0};
                BhFreValue *fargv[32];
                uint32_t fargc = 0;
                int pos = 0;
                while (pos < (int)payload_len && fargc < 32) {
                    fargv[fargc++] = decode_arg(&arena, payload, (int)payload_len, &pos);
                }
                /* Translate POSIX audio base path (/...) to Wine Z:\... for Wwise Init & SetBasePath */
                if ((strcmp(name, "Init") == 0 || strcmp(name, "SetBasePath") == 0) &&
                    fargc >= 1 && fargv[0] && fargv[0]->type == BHFRE_STRING &&
                    fargv[0]->s && fargv[0]->s[0] == '/') {
                    size_t need = (size_t)fargv[0]->length + 4;
                    char *converted = (char *)arena_alloc(&arena, need);
                    if (converted) {
                        size_t new_len = posix_to_wine_path((const char *)fargv[0]->s, converted, need);
                        fargv[0]->s = (const uint8_t *)converted;
                        fargv[0]->length = (uint32_t)new_len;
                    }
                }
                for (uint32_t i = 0; i < function_count; i++) {
                    if (strcmp((const char *)functions[i].name, name) == 0) {
                        found = 0;
                        BhFreValue *ret = (BhFreValue *)functions[i].function(
                            &ctx_token, functions[i].functionData, fargc, (FREObject *)fargv);
                        if (ret) {
                            if (ret->type == BHFRE_UINT) res = (double)ret->u;
                            else if (ret->type == NCFRE_INT) res = (double)(int32_t)ret->u;
                            else if (ret->type == BHFRE_DOUBLE) res = ret->d;
                            else if (ret->type == NCFRE_BOOL) res = ret->u ? 1.0 : 0.0;
                        }
                        break;
                    }
                }
                arena_free(&arena);
                if (fre_reset) fre_reset();
            }
            if (sync) send_reply_sock(sock, found, res);
        } else if (op == 3) {
            if (sync) send_reply_sock(sock, (int32_t)function_count, (double)function_count);
        } else if (op == 4) {
            if (!disposed) {
                if (ctx_finalizer) ctx_finalizer(&ctx_token);
                if (ext_finalizer) ext_finalizer(ext_data);
                disposed = 1;
            }
            if (sync) send_reply_sock(sock, 0, 0.0);
            free(name);
            free(payload);
            break;
        }

        free(name);
        free(payload);
    }

    if (!disposed) {
        if (ctx_finalizer) ctx_finalizer(&ctx_token);
        if (ext_finalizer) ext_finalizer(ext_data);
        disposed = 1;
    }
    closesocket(sock);
    if (SUCCEEDED(com_hr)) CoUninitialize();
    WSACleanup();
    return 0;
}

#else

static int read_exact(int fd, void *buf, size_t n) {
    uint8_t *p = (uint8_t *)buf;
    size_t got = 0;
    while (got < n) {
        ssize_t r = read(fd, p + got, n - got);
        if (r <= 0) {
            if (r < 0 && errno == EINTR) continue;
            return 0;
        }
        got += (size_t)r;
    }
    return 1;
}

static int write_exact(int fd, const void *buf, size_t n) {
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

static void send_reply(int fd, int32_t status, double result) {
    uint8_t out[12];
    memcpy(out, &status, 4);
    memcpy(out + 4, &result, 8);
    write_exact(fd, out, sizeof(out));
}

static int connect_loopback_posix(int port) {
    int fd = socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0) return -1;
    int one = 1;
    setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof(one));
    struct sockaddr_in addr;
    memset(&addr, 0, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    addr.sin_port = htons((uint16_t)port);
    if (connect(fd, (struct sockaddr *)&addr, sizeof(addr)) != 0) {
        close(fd);
        return -1;
    }
    return fd;
}

int main(int argc, char **argv) {
    int in_fd = STDIN_FILENO;
    int out_fd = STDOUT_FILENO;
    int sock_fd = -1;
    if (argc >= 3 && strcmp(argv[1], "--tcp") == 0) {
        int port = atoi(argv[2]);
        sock_fd = connect_loopback_posix(port);
        if (sock_fd < 0) return 4;
        in_fd = out_fd = sock_fd;
    } else if (argc >= 3) {
        in_fd = atoi(argv[1]);
        out_fd = atoi(argv[2]);
    }

    void *mod = NULL;
    void *ext_data = NULL;
    FREContextFinalizer ctx_finalizer = NULL;
    FREFinalizer ext_finalizer = NULL;
    const FRENamedFunction *functions = NULL;
    uint32_t function_count = 0;
    int ctx_token = 1;
    int disposed = 0;

    for (;;) {
        uint8_t hdr[8];
        if (!read_exact(in_fd, hdr, sizeof(hdr))) break;
        uint8_t op = hdr[0];
        uint8_t sync = hdr[1];
        uint16_t name_len = 0;
        uint32_t payload_len = 0;
        memcpy(&name_len, hdr + 2, 2);
        memcpy(&payload_len, hdr + 4, 4);

        if (name_len > 4096 || payload_len > (16u << 20)) break;

        char *name = (char *)malloc((size_t)name_len + 1);
        uint8_t *payload = payload_len ? (uint8_t *)malloc(payload_len) : NULL;
        if (!name || (payload_len && !payload)) { free(name); free(payload); break; }

        if (name_len && !read_exact(in_fd, name, name_len)) { free(name); free(payload); break; }
        name[name_len] = 0;
        if (payload_len && !read_exact(in_fd, payload, payload_len)) { free(name); free(payload); break; }

        if (op == 1) {
            /* LOAD */
            const char *init_name = payload ? (const char *)payload : "SoundEngineExtInitializer";
            const char *fin_name = "SoundEngineExtFinalizer";
            if (payload && payload_len > 0) {
                size_t l1 = strnlen(init_name, payload_len);
                if (l1 + 1 < payload_len) fin_name = (const char *)(payload + l1 + 1);
            }
            mod = dlopen(name, RTLD_NOW | RTLD_LOCAL);
            if (!mod) {
                fprintf(stderr, "dopamine-audio-helper: dlopen(%s) failed: %s\n", name, dlerror());
                if (sync) send_reply(out_fd, -3, NAN);
            } else {
                FREInitializer init = (FREInitializer)dlsym(mod, init_name);
                ext_finalizer = (FREFinalizer)dlsym(mod, fin_name);
                FREContextInitializer ctx_init = NULL;
                if (!init) {
                    if (sync) send_reply(out_fd, -4, NAN);
                } else {
                    init(&ext_data, &ctx_init, &ctx_finalizer);
                    if (!ctx_init) {
                        if (sync) send_reply(out_fd, -5, NAN);
                    } else {
                        ctx_init(ext_data, (const uint8_t *)"", &ctx_token, &function_count, &functions);
                        if (sync) send_reply(out_fd, 0, (double)function_count);
                    }
                }
            }
        } else if (op == 2) {
            /* CALL */
            double res = NAN;
            int32_t found = -1;
            if (functions) {
                Arena arena = {0};
                BhFreValue *fargv[32];
                uint32_t fargc = 0;
                int pos = 0;
                while (pos < (int)payload_len && fargc < 32) {
                    fargv[fargc++] = decode_arg(&arena, payload, (int)payload_len, &pos);
                }
                for (uint32_t i = 0; i < function_count; i++) {
                    if (strcmp((const char *)functions[i].name, name) == 0) {
                        found = 0;
                        BhFreValue *ret = (BhFreValue *)functions[i].function(
                            &ctx_token, functions[i].functionData, fargc, (FREObject *)fargv);
                        if (ret) {
                            if (ret->type == BHFRE_UINT) res = (double)ret->u;
                            else if (ret->type == NCFRE_INT) res = (double)(int32_t)ret->u;
                            else if (ret->type == BHFRE_DOUBLE) res = ret->d;
                            else if (ret->type == NCFRE_BOOL) res = ret->u ? 1.0 : 0.0;
                        }
                        break;
                    }
                }
                arena_free(&arena);
                ncfre_reset();
            }
            if (sync) send_reply(out_fd, found, res);
        } else if (op == 3) {
            if (sync) send_reply(out_fd, (int32_t)function_count, (double)function_count);
        } else if (op == 4) {
            if (!disposed) {
                if (ctx_finalizer) ctx_finalizer(&ctx_token);
                if (ext_finalizer) ext_finalizer(ext_data);
                disposed = 1;
            }
            if (sync) send_reply(out_fd, 0, 0.0);
            free(name);
            free(payload);
            break;
        }

        free(name);
        free(payload);
    }

    if (!disposed) {
        if (ctx_finalizer) ctx_finalizer(&ctx_token);
        if (ext_finalizer) ext_finalizer(ext_data);
        disposed = 1;
    }
    if (sock_fd >= 0) close(sock_fd);
    return 0;
}
#endif
