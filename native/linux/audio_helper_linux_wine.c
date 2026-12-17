/*
 * DopamineBH Linux Winelib Wine64 Out-of-Process Wwise Audio Helper
 *
 * Compiled via winegcc (-m64) to load the Linux Steam depot's Windows x86_64
 * SoundEngineExtension.dll alongside our Winelib Adobe AIR.dll FRE shim over loopback TCP,
 * outputting live WASAPI -> PipeWire/PulseAudio audio without running the game under Wine.
 */
#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <objbase.h>

#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../common/bhfre.h"
#include "../common/dopamine_ipc.h"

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
    uint8_t out[DOPAMINE_AUDIO_REP_BYTES];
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
        uint8_t hdr[DOPAMINE_AUDIO_HDR_BYTES];
        if (!sock_read_exact(sock, hdr, sizeof(hdr))) break;
        uint8_t op = hdr[0];
        uint8_t sync = hdr[1];
        uint16_t name_len = 0;
        uint32_t payload_len = 0;
        memcpy(&name_len, hdr + 2, 2);
        memcpy(&payload_len, hdr + 4, 4);

        if (name_len > DOPAMINE_AUDIO_MAX_NAME || payload_len > DOPAMINE_AUDIO_MAX_PAYLOAD) break;

        char *name = (char *)malloc((size_t)name_len + 1);
        uint8_t *payload = payload_len ? (uint8_t *)malloc((size_t)payload_len + 1) : NULL;
        if (!name || (payload_len && !payload)) { free(name); free(payload); break; }

        if (name_len && !sock_read_exact(sock, name, name_len)) { free(name); free(payload); break; }
        name[name_len] = 0;
        if (payload_len && !sock_read_exact(sock, payload, payload_len)) { free(name); free(payload); break; }
        if (payload) payload[payload_len] = 0;

        if (op == DOPAMINE_AUDIO_OP_LOAD) {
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
        } else if (op == DOPAMINE_AUDIO_OP_CALL) {
            double res = NAN;
            int32_t found = -1;
            if (functions) {
                DopamineArena arena = {0};
                BhFreValue *fargv[32];
                uint32_t fargc = 0;
                int pos = 0;
                while (pos < (int)payload_len && fargc < 32) {
                    fargv[fargc++] = dopamine_decode_fre_arg(&arena, payload, (int)payload_len, &pos);
                }
                if ((strcmp(name, "Init") == 0 || strcmp(name, "SetBasePath") == 0) &&
                    fargc >= 1 && fargv[0] && fargv[0]->type == BHFRE_STRING &&
                    fargv[0]->s && fargv[0]->s[0] == '/') {
                    size_t need = (size_t)fargv[0]->length + 4;
                    char *converted = (char *)dopamine_arena_alloc(&arena, need);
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
                dopamine_arena_free(&arena);
                if (fre_reset) fre_reset();
            }
            if (sync) send_reply_sock(sock, found, res);
        } else if (op == DOPAMINE_AUDIO_OP_COUNT) {
            if (sync) send_reply_sock(sock, (int32_t)function_count, (double)function_count);
        } else if (op == DOPAMINE_AUDIO_OP_DISPOSE) {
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
    }
    closesocket(sock);
    if (SUCCEEDED(com_hr)) CoUninitialize();
    WSACleanup();
    return 0;
}
