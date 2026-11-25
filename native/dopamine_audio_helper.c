/*
 * DopamineBH Out-of-Process Wwise Audio Helper (macOS x86_64 bridge for Apple Silicon ARM64)
 *
 * Brawlhalla's macOS SoundEngineExtension.framework (Audiokinetic Wwise) only ships an x86_64 slice.
 * Rather than forcing the entire game engine under Rosetta 2, DopamineBH runs the game natively on
 * ARM64 and spawns this lightweight x86_64 helper connected via a Unix domain socket / pipe pair.
 *
 * Wire protocol (little-endian framed messages over stdin/stdout or socket fd):
 *   Request:  uint8_t op | uint8_t sync | uint16_t name_len | uint32_t payload_len | name[name_len] | payload[payload_len]
 *   Response (sent only when sync != 0): int32_t status | double result
 *   Ops:
 *     1 = LOAD   (name = framework path, payload = initializer\0finalizer\0)
 *     2 = CALL   (name = FRE function name, payload = serialized BhFreValue args)
 *     3 = COUNT  (returns function count in status)
 *     4 = DISPOSE & EXIT
 */
#ifndef _WIN32

#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <unistd.h>
#include <dlfcn.h>
#include <math.h>
#include "bhfre.h"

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

static BhFreValue *decode_arg(Arena *a, const unsigned char *buf, int len, int *pos) {
    BhFreValue *v;
    if (*pos >= len) return NULL;
    v = (BhFreValue *)arena_alloc(a, sizeof(BhFreValue));
    v->type = buf[(*pos)++];
    switch (v->type) {
    case BHFRE_UINT:
    case NCFRE_INT:
        if (*pos + 4 > len) { v->type = BHFRE_NULL; return v; }
        memcpy(&v->u, buf + *pos, 4);
        *pos += 4;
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
        uint8_t *s = (uint8_t *)arena_alloc(a, v->length + 1);
        memcpy(s, buf + *pos, v->length);
        *pos += (int)v->length;
        v->s = s;
        break;
    }
    case BHFRE_ARRAY: {
        if (*pos + 4 > len) { v->type = BHFRE_NULL; return v; }
        memcpy(&v->length, buf + *pos, 4);
        *pos += 4;
        v->items = (BhFreValue **)arena_alloc(a, sizeof(BhFreValue *) * (v->length + 1));
        for (uint32_t i = 0; i < v->length; i++) v->items[i] = decode_arg(a, buf, len, pos);
        break;
    }
    default:
        v->type = BHFRE_NULL;
        break;
    }
    return v;
}

static int read_exact(int fd, void *buf, size_t n) {
    uint8_t *p = (uint8_t *)buf;
    size_t got = 0;
    while (got < n) {
        ssize_t r = read(fd, p + got, n - got);
        if (r <= 0) return 0;
        got += (size_t)r;
    }
    return 1;
}

static int write_exact(int fd, const void *buf, size_t n) {
    const uint8_t *p = (const uint8_t *)buf;
    size_t sent = 0;
    while (sent < n) {
        ssize_t w = write(fd, p + sent, n - sent);
        if (w <= 0) return 0;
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

int main(int argc, char **argv) {
    int in_fd = STDIN_FILENO;
    int out_fd = STDOUT_FILENO;
    if (argc >= 3) {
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
            if (ctx_finalizer) ctx_finalizer(&ctx_token);
            if (ext_finalizer) ext_finalizer(ext_data);
            if (sync) send_reply(out_fd, 0, 0.0);
            free(name);
            free(payload);
            break;
        }

        free(name);
        free(payload);
    }
    return 0;
}
#else
int main(void) { return 0; }
#endif
