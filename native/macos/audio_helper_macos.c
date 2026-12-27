/*
 * DopamineBH macOS x86_64 Out-of-Process Wwise Audio Helper
 *
 * Brawlhalla's macOS SoundEngineExtension.framework (Audiokinetic Wwise) only ships an x86_64 slice.
 * DopamineBH runs natively on Apple Silicon ARM64 and spawns this lightweight x86_64 helper under
 * Rosetta 2 over dedicated stdin/stdout pipes.
 *
 * STDOUT is duplicated onto a private reply fd and redirected to STDERR before dlopen so any Wwise
 * console diagnostic can never corrupt the framed binary IPC stream.
 */
#include <dlfcn.h>
#include <errno.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include "../common/bhfre.h"
#include "../common/dopamine_ipc.h"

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
    uint8_t out[DOPAMINE_AUDIO_REP_BYTES];
    memcpy(out, &status, 4);
    memcpy(out + 4, &result, 8);
    write_exact(fd, out, sizeof(out));
}

typedef struct {
    char name[48];
    const FRENamedFunction *fn;
} FnCacheEntry;

static const FRENamedFunction *lookup_fn(const FRENamedFunction *functions, uint32_t count,
                                         FnCacheEntry *cache, int *cache_len, const char *name) {
    for (int i = 0; i < *cache_len; i++) {
        if (strcmp(cache[i].name, name) == 0) return cache[i].fn;
    }
    for (uint32_t i = 0; i < count; i++) {
        if (functions[i].name && strcmp((const char *)functions[i].name, name) == 0) {
            if (*cache_len < 32 && strlen(name) < sizeof(cache[0].name)) {
                strcpy(cache[*cache_len].name, name);
                cache[*cache_len].fn = &functions[i];
                (*cache_len)++;
            }
            return &functions[i];
        }
    }
    return NULL;
}

int main(int argc, char **argv) {
    int in_fd = STDIN_FILENO;
    int out_fd = -1;
    if (argc >= 3) {
        in_fd = atoi(argv[1]);
        out_fd = atoi(argv[2]);
    } else {
        /* Move reply pipe off fd 1 so stray stdout from Wwise/CoreAudio cannot corrupt binary IPC */
        out_fd = dup(STDOUT_FILENO);
        if (out_fd < 0) return 2;
        dup2(STDERR_FILENO, STDOUT_FILENO);
    }

    void *mod = NULL;
    void *ext_data = NULL;
    FREContextFinalizer ctx_finalizer = NULL;
    FREFinalizer ext_finalizer = NULL;
    const FRENamedFunction *functions = NULL;
    uint32_t function_count = 0;
    int ctx_token = 1;
    int disposed = 0;
    FnCacheEntry fn_cache[32];
    int fn_cache_len = 0;
    DopaminePlayMap play_map;
    memset(&play_map, 0, sizeof(play_map));

    char name_buf[DOPAMINE_AUDIO_MAX_NAME + 1];
    uint8_t *payload_buf = NULL;
    size_t payload_cap = 0;
    DopamineArena arena;
    memset(&arena, 0, sizeof(arena));

    for (;;) {
        uint8_t hdr[DOPAMINE_AUDIO_HDR_BYTES];
        if (!read_exact(in_fd, hdr, sizeof(hdr))) break;
        uint8_t op = hdr[0];
        uint8_t sync = hdr[1];
        uint16_t name_len = 0;
        uint32_t payload_len = 0;
        memcpy(&name_len, hdr + 2, 2);
        memcpy(&payload_len, hdr + 4, 4);

        if (name_len > DOPAMINE_AUDIO_MAX_NAME || payload_len > DOPAMINE_AUDIO_MAX_PAYLOAD) break;

        if (payload_len > 0 && (size_t)payload_len + 1 > payload_cap) {
            size_t want = (size_t)payload_len + 1;
            if (want < 4096) want = 4096;
            uint8_t *grown = (uint8_t *)realloc(payload_buf, want);
            if (!grown) break;
            payload_buf = grown;
            payload_cap = want;
        }

        if (name_len && !read_exact(in_fd, name_buf, name_len)) break;
        name_buf[name_len] = 0;
        if (payload_len && !read_exact(in_fd, payload_buf, payload_len)) break;
        if (payload_len) payload_buf[payload_len] = 0;

        if (op == DOPAMINE_AUDIO_OP_LOAD) {
            const char *init_name = payload_len ? (const char *)payload_buf : "SoundEngineExtInitializer";
            const char *fin_name = "SoundEngineExtFinalizer";
            if (payload_len > 0) {
                size_t l1 = strnlen(init_name, payload_len);
                if (l1 + 1 < payload_len) fin_name = (const char *)(payload_buf + l1 + 1);
            }
            mod = dlopen(name_buf, RTLD_NOW | RTLD_LOCAL);
            if (!mod) {
                fprintf(stderr, "dopamine-audio-helper: dlopen(%s) failed: %s\n", name_buf, dlerror());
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
                        fn_cache_len = 0;
                        dopamine_playmap_clear(&play_map);
                        ncfre_reset();
                        if (sync) send_reply(out_fd, 0, (double)function_count);
                    }
                }
            }
        } else if (op == DOPAMINE_AUDIO_OP_CALL) {
            double res = NAN;
            int32_t found = -1;
            if (functions) {
                BhFreValue *fargv[32];
                uint32_t fargc = 0;
                int pos = 0;
                while (pos < (int)payload_len && fargc < 32) {
                    fargv[fargc++] = dopamine_decode_fre_arg(&arena, payload_buf, (int)payload_len, &pos);
                }
                uint32_t synth_id = 0;
                int skip_call = 0;
                if (strcmp(name_buf, "PostEvent") == 0 && !sync && fargc >= 3 &&
                    fargv[fargc - 1] && fargv[fargc - 1]->type == BHFRE_UINT &&
                    (fargv[fargc - 1]->u & DOPAMINE_SYNTH_PLAY_MASK) != 0) {
                    synth_id = fargv[--fargc]->u;
                } else if (strcmp(name_buf, "StopPlaying") == 0 && fargc >= 1) {
                    if (!dopamine_playmap_rewrite_and_consume(&play_map, fargv[0])) skip_call = 1;
                } else if (strcmp(name_buf, "SetRtpcValueByPlayingID") == 0 && fargc >= 3) {
                    if (!dopamine_playmap_rewrite_arg(&play_map, fargv[2])) skip_call = 1;
                }
                if (skip_call) {
                    found = 0;
                    res = 0.0;
                } else {
                    const FRENamedFunction *entry = lookup_fn(functions, function_count, fn_cache, &fn_cache_len, name_buf);
                    if (entry) {
                        found = 0;
                        BhFreValue *ret = (BhFreValue *)entry->function(
                            &ctx_token, entry->functionData, fargc, (FREObject *)fargv);
                        if (ret) {
                            if (ret->type == BHFRE_UINT) res = (double)ret->u;
                            else if (ret->type == NCFRE_INT) res = (double)(int32_t)ret->u;
                            else if (ret->type == BHFRE_DOUBLE) res = ret->d;
                            else if (ret->type == NCFRE_BOOL) res = ret->u ? 1.0 : 0.0;
                        }
                        if (synth_id != 0 && isfinite(res) && res > 0.0 && res <= 4294967295.0) {
                            dopamine_playmap_put(&play_map, synth_id, (uint32_t)res);
                        }
                    }
                }
                dopamine_arena_free(&arena);
                ncfre_reset();
            }
            if (sync) send_reply(out_fd, found, res);
        } else if (op == DOPAMINE_AUDIO_OP_COUNT) {
            if (sync) send_reply(out_fd, (int32_t)function_count, (double)function_count);
        } else if (op == DOPAMINE_AUDIO_OP_DISPOSE) {
            if (!disposed) {
                if (ctx_finalizer) ctx_finalizer(&ctx_token);
                if (ext_finalizer) ext_finalizer(ext_data);
                disposed = 1;
            }
            if (sync) send_reply(out_fd, 0, 0.0);
            break;
        }
    }

    free(payload_buf);
    if (!disposed) {
        if (ctx_finalizer) ctx_finalizer(&ctx_token);
        if (ext_finalizer) ext_finalizer(ext_data);
    }
    if (out_fd >= 0 && out_fd != STDOUT_FILENO) close(out_fd);
    return 0;
}
