/*
 * DopamineBH Cross-Platform Native Engine Bridge (OS-agnostic HashLink bindings)
 *
 * Delegates all OS-specific dynamic loading, SteamAir validation, out-of-process audio helper IPC,
 * thread profiling, display metrics, and shell helpers to native/{macos,linux,windows}/ane_<os>.c.
 */
#include <hl.h>
#include <limits.h>
#include <math.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "bhfre.h"
#include "dopamine_ipc.h"
#include "dopamine_ane.h"
#include "dopamine_steam.h"
#include "dopamine_fast.h"

#define STB_IMAGE_WRITE_IMPLEMENTATION
#define STBI_WRITE_NO_STDIO
#define STBIW_ASSERT(x)
#include "../third_party/stb_image_write.h"

/* ============================================================================
 * Shared FRE Wire Codec (BytesOutput/BytesInput <-> BhFreValue)
 * ============================================================================ */

static BhFreValue *decode_val_depth(DopamineArena *a, const unsigned char *buf, int len, int *pos, int depth) {
    BhFreValue *v;
    if (!buf || !pos || *pos < 0 || *pos >= len) return NULL;
    v = (BhFreValue *)dopamine_arena_alloc(a, sizeof(BhFreValue));
    if (!v) return NULL;
    if (depth > 16) { v->type = BHFRE_NULL; return v; }
    v->type = buf[(*pos)++];
    switch (v->type) {
    case BHFRE_UINT:
    case NCFRE_INT:
        if (len - *pos < 4) { v->type = BHFRE_NULL; return v; }
        memcpy(&v->u, buf + *pos, 4);
        *pos += 4;
        break;
    case NCFRE_BOOL:
        if (len - *pos < 1) { v->type = BHFRE_NULL; return v; }
        v->u = buf[(*pos)++] ? 1u : 0u;
        break;
    case BHFRE_DOUBLE:
        if (len - *pos < 8) { v->type = BHFRE_NULL; return v; }
        memcpy(&v->d, buf + *pos, 8);
        *pos += 8;
        break;
    case BHFRE_STRING: {
        if (len - *pos < 4) { v->type = BHFRE_NULL; return v; }
        memcpy(&v->length, buf + *pos, 4);
        *pos += 4;
        if (v->length > (uint32_t)(len - *pos)) { v->type = BHFRE_NULL; v->length = 0; return v; }
        uint8_t *s = (uint8_t *)dopamine_arena_alloc(a, (size_t)v->length + 1);
        if (!s) { v->type = BHFRE_NULL; v->length = 0; return v; }
        if (v->length > 0) memcpy(s, buf + *pos, v->length);
        *pos += (int)v->length;
        v->s = s;
        break;
    }
    case BHFRE_ARRAY: {
        if (len - *pos < 4) { v->type = BHFRE_NULL; return v; }
        memcpy(&v->length, buf + *pos, 4);
        *pos += 4;
        if (depth >= 16 || v->length > (uint32_t)(len - *pos)) { v->type = BHFRE_NULL; v->length = 0; return v; }
        v->items = (BhFreValue **)dopamine_arena_alloc(a, sizeof(BhFreValue *) * ((size_t)v->length + 1));
        if (!v->items) { v->type = BHFRE_NULL; v->length = 0; return v; }
        for (uint32_t i = 0; i < v->length; i++) v->items[i] = decode_val_depth(a, buf, len, pos, depth + 1);
        break;
    }
    case NCFRE_BYTES: {
        uint32_t capacity;
        uint8_t *data;
        if (len - *pos < 8) { v->type = BHFRE_NULL; return v; }
        memcpy(&v->length, buf + *pos, 4);
        memcpy(&v->u, buf + *pos + 4, 4);
        *pos += 8;
        if (v->length > (uint32_t)(len - *pos)) { v->type = BHFRE_NULL; v->length = 0; return v; }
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

static BhFreValue *decode_val(DopamineArena *a, const unsigned char *buf, int len, int *pos) {
    return decode_val_depth(a, buf, len, pos, 0);
}

static void free_decoded_bytes(BhFreValue *v, int depth) {
    if (!v || depth > 16) return;
    if (v->type == NCFRE_BYTES && v->s) {
        free((void *)v->s);
        v->s = NULL;
    } else if (v->type == BHFRE_ARRAY && v->items) {
        for (uint32_t i = 0; i < v->length; i++) {
            free_decoded_bytes(v->items[i], depth + 1);
        }
    }
}

typedef struct { unsigned char *data; int length, capacity; } OutBuf;

static void out_put(OutBuf *o, const void *bytes, int n) {
    if (n <= 0 || !bytes) return;
    if (o->length > INT_MAX - n) return;
    if (o->length + n > o->capacity) {
        int cap = o->capacity ? o->capacity : 256;
        while (cap < o->length + n) {
            if (cap > INT_MAX / 2) { cap = o->length + n; break; }
            cap *= 2;
        }
        unsigned char *grown = (unsigned char *)realloc(o->data, (size_t)cap);
        if (!grown) return;
        o->data = grown;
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

static void *g_snd_mod = NULL;
static void *g_snd_data = NULL;
static FREContextFinalizer g_snd_ctx_fin = NULL;
static FREFinalizer g_snd_ext_fin = NULL;
static const FRENamedFunction *g_snd_funcs = NULL;
static uint32_t g_snd_count = 0;
static int g_snd_ctx = 1;

HL_PRIM int bhsound_load(vbyte *dll_path, vbyte *initializer, vbyte *finalizer) {
    const char *path = (const char *)dll_path;
    const char *init_s = (const char *)initializer;
    const char *fin_s = (const char *)finalizer;
    const char *muted = getenv("DOPAMINE_MUTE_AUDIO");
    if (muted && muted[0] == '1') return -5;

    void *m = dopamine_platform_dlopen(path, 0);
    if (!m) {
        return dopamine_platform_audio_helper_start(path, init_s, fin_s);
    }
    FREInitializer init = (FREInitializer)dopamine_platform_dlsym(m, init_s);
    g_snd_ext_fin = (FREFinalizer)dopamine_platform_dlsym(m, fin_s);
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
    if (dopamine_platform_audio_helper_active()) {
        return dopamine_platform_audio_helper_function_count();
    }
    return (int)g_snd_count;
}

static uint32_t g_synth_playing_seq = 0;

static uint32_t next_synth_playing_id(void) {
    uint32_t seq = (++g_synth_playing_seq) & 0x3FFFFFFFu;
    if (seq == 0) seq = ++g_synth_playing_seq & 0x3FFFFFFFu;
    return DOPAMINE_SYNTH_PLAY_MASK | seq;
}

static int post_event_is_music_obj(const void *args, uint32_t args_len) {
    /* SoundEngineExtension.PostEvent(eventName:String, gameObj:UInt): keep gameObj == 2 (music) synchronous so bank-retry logic sees real 0 vs playingId,
     * except *_Stop / Stop_* music stop events whose return value SoundManager.StopMusic() always ignores. */
    if (!args || args_len < 6u) return 1;
    const uint8_t *p = (const uint8_t *)args;
    if (p[0] != BHFRE_STRING) return 1;
    uint32_t slen = 0;
    memcpy(&slen, p + 1, 4);
    if (slen >= args_len - 5u) return 1;
    uint32_t pos = 5u + slen;
    if (slen >= 5u && (memcmp(p + 5u + slen - 5u, "_Stop", 5) == 0 || memcmp(p + 5u, "Stop_", 5) == 0)) return 0;
    uint8_t tag = p[pos++];
    if ((tag == BHFRE_UINT || tag == NCFRE_INT) && pos + 4u <= args_len) {
        uint32_t obj = 0;
        memcpy(&obj, p + pos, 4);
        return obj == 2u;
    }
    if (tag == BHFRE_DOUBLE && pos + 8u <= args_len) {
        double obj = 0.0;
        memcpy(&obj, p + pos, 8);
        return obj == 2.0;
    }
    return 1;
}

static int audio_helper_call_with_async_post(const char *fn, const void *args, uint32_t args_len, double *out_res) {
    uint8_t sync = dopamine_audio_fn_is_sync(fn);
    int32_t st = 0;
    if (!sync && strcmp(fn, "PostEvent") == 0) {
        if (post_event_is_music_obj(args, args_len)) {
            sync = 1;
        } else {
            uint32_t synth_id = next_synth_playing_id();
            uint8_t stack_buf[512];
            size_t need = (size_t)args_len + 5u;
            uint8_t *buf = need <= sizeof(stack_buf) ? stack_buf : (uint8_t *)malloc(need);
            if (!buf) return 0;
            if (args_len > 0 && args) memcpy(buf, args, args_len);
            buf[args_len] = BHFRE_UINT;
            memcpy(buf + args_len + 1, &synth_id, 4);
            double dummy = 0.0;
            int ok = dopamine_platform_audio_helper_call(fn, 0, buf, (uint32_t)need, &st, &dummy);
            if (buf != stack_buf) free(buf);
            if (!ok) return 0;
            *out_res = (double)synth_id;
            return 1;
        }
    }
    double res = sync ? NAN : 1.0;
    if (sync) hl_blocking(true);
    int ok = dopamine_platform_audio_helper_call(fn, sync, args, args_len, &st, &res);
    if (sync) hl_blocking(false);
    if (!ok) return 0;
    *out_res = res;
    return 1;
}

HL_PRIM double bhsound_call(vbyte *name, vbyte *args, int length) {
    const char *fn = (const char *)name;
    if (dopamine_platform_audio_helper_active()) {
        double res = NAN;
        if (!audio_helper_call_with_async_post(fn, args, (uint32_t)(length > 0 ? length : 0), &res)) {
            return NAN;
        }
        return res;
    }
    if (!g_snd_funcs) return NAN;
    DopamineArena arena;
    arena.used = 0;
    arena.overflow = NULL;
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
    for (uint32_t k = 0; k < argc; k++) free_decoded_bytes(argv[k], 0);
    dopamine_arena_free(&arena);
    ncfre_reset();
    return out;
}

HL_PRIM void bhsound_dispose(void) {
    dopamine_platform_audio_helper_shutdown();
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

/* ---- Shell Open & ThreadProbe ---- */
HL_PRIM int bhsound_shell_open(vbyte *path) {
    return dopamine_platform_shell_open((const char *)path);
}

HL_PRIM double bhsound_thread_user_ms(void) { return dopamine_platform_thread_user_ms(); }
HL_PRIM double bhsound_thread_kernel_ms(void) { return dopamine_platform_thread_kernel_ms(); }
HL_PRIM double bhsound_thread_mcycles(void) { return 0.0; }
HL_PRIM int bhsound_page_faults(void) { return dopamine_platform_page_faults(); }

HL_PRIM int bhsound_stall_start(int threshold_ms) { (void)threshold_ms; return 1; }
HL_PRIM void bhsound_stall_frame(int begin) { (void)begin; }
HL_PRIM vbyte *bhsound_stall_take(void) { static const char e[] = ""; return hl_copy_bytes((const vbyte *)e, 1); }

HL_PRIM int bhsound_gpu_choose_adapter(void) { return 0; }
HL_PRIM vbyte *bhsound_gpu_adapter_name(void) {
    const char *s = dopamine_platform_gpu_adapter_name();
    return hl_copy_bytes((const vbyte *)s, (int)strlen(s) + 1);
}
HL_PRIM int bhsound_gpu_trim(void *driver) { return dopamine_platform_gpu_trim(driver); }
HL_PRIM int bhsound_gpu_flush(void *driver) { return dopamine_platform_gpu_flush(driver); }

/* ============================================================================
 * Part 2: ncane_* primitives (SteamAir, SoundEngineExtension, OS/Window, Video)
 * ============================================================================ */

enum { MAX_EXTS = 8, EXT_FN_CACHE = 32 };

typedef struct {
    char name[48];
    const FRENamedFunction *fn;
} NcExtFnCache;

typedef struct {
    void *mod;
    void *data;
    FREContextFinalizer ctx_fin;
    FREFinalizer ext_fin;
    const FRENamedFunction *funcs;
    uint32_t count;
    int token;
    int is_audio_ipc;
    NcExtFnCache fn_cache[EXT_FN_CACHE];
    int fn_cache_len;
} NcExt;

static const FRENamedFunction *ext_find_fn(NcExt *e, const char *name) {
    for (int i = 0; i < e->fn_cache_len; i++) {
        if (strcmp(e->fn_cache[i].name, name) == 0) return e->fn_cache[i].fn;
    }
    for (uint32_t i = 0; i < e->count; i++) {
        if (e->funcs[i].name && strcmp((const char *)e->funcs[i].name, name) == 0) {
            if (e->fn_cache_len < EXT_FN_CACHE && strlen(name) < sizeof(e->fn_cache[0].name)) {
                strcpy(e->fn_cache[e->fn_cache_len].name, name);
                e->fn_cache[e->fn_cache_len].fn = &e->funcs[i];
                e->fn_cache_len++;
            }
            return &e->funcs[i];
        }
    }
    return NULL;
}

static NcExt g_exts[MAX_EXTS];
static int g_ext_count = 0;
static int g_atexit_registered = 0;

HL_PRIM void ncane_dispose(int handle);

static void ncane_atexit_cleanup(void) {
    for (int i = g_ext_count - 1; i >= 0; i--) {
        ncane_dispose(i);
    }
    bhsound_dispose();
}

HL_PRIM int ncane_load(vbyte *dll_path, vbyte *search_dir, vbyte *initializer, vbyte *finalizer) {
    (void)search_dir;
    const char *path = (const char *)dll_path;
    const char *init_s = (const char *)initializer;
    const char *fin_s = (const char *)finalizer;
    if (g_ext_count >= MAX_EXTS) return -1;
    if (!g_atexit_registered) {
        g_atexit_registered = 1;
        atexit(ncane_atexit_cleanup);
    }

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
    e->mod = dopamine_platform_dlopen(path, 1);
    if (!e->mod) {
        if (strstr(path, "SoundEngineExtension")) {
            if (dopamine_platform_audio_helper_start(path, init_s, fin_s) == 0) {
                e->is_audio_ipc = 1;
                e->count = (uint32_t)dopamine_platform_audio_helper_function_count();
                e->token = g_ext_count + 1;
                return g_ext_count++;
            }
        }
        fprintf(stderr, "dopamine ncane_load(%s): %s\n", path, dopamine_platform_dlerror());
        return -3;
    }
    FREInitializer init = (FREInitializer)dopamine_platform_dlsym(e->mod, init_s);
    e->ext_fin = (FREFinalizer)dopamine_platform_dlsym(e->mod, fin_s);
    if (!init) return -4;
    FREContextInitializer ctx_init = NULL;
    init(&e->data, &ctx_init, &e->ctx_fin);
    if (!ctx_init) return -4;
    e->token = g_ext_count + 1;
    ctx_init(e->data, (const uint8_t *)"", &e->token, &e->count, &e->funcs);
    ncfre_reset();

    if (!dopamine_platform_ane_post_init(e->mod, path)) {
        if (e->ctx_fin) { e->ctx_fin(&e->token); e->ctx_fin = NULL; }
        if (e->ext_fin) { e->ext_fin(e->data); e->ext_fin = NULL; }
        e->count = 0;
        return -5;
    }
    return g_ext_count++;
}

HL_PRIM int ncane_function_count(int handle) {
    return (handle >= 0 && handle < g_ext_count) ? (int)g_exts[handle].count : 0;
}

HL_PRIM int ncane_call_void(int handle, vbyte *name) {
    if (handle < 0 || handle >= g_ext_count) return -1;
    NcExt *e = &g_exts[handle];
    const char *fn = (const char *)name;
    if (e->is_audio_ipc) {
        if (!dopamine_platform_audio_helper_active()) return 0;
        double res = 0.0;
        if (!audio_helper_call_with_async_post(fn, NULL, 0, &res)) return 0;
        return (int)res;
    }
    const FRENamedFunction *entry = ext_find_fn(e, fn);
    if (!entry) return -1;
    BhFreValue *val = (BhFreValue *)entry->function(&e->token, entry->functionData, 0, NULL);
    int ret = 0;
    if (val) {
        if (val->type == BHFRE_UINT || val->type == NCFRE_INT || val->type == NCFRE_BOOL) ret = (int)val->u;
        else if (val->type == BHFRE_DOUBLE) ret = (int)val->d;
    }
    ncfre_reset();
    return ret;
}

HL_PRIM vbyte *ncane_call(int handle, vbyte *name, vbyte *args, int length, int *out_length) {
    DopamineArena arena;
    arena.used = 0;
    arena.overflow = NULL;
    BhFreValue *argv[64];
    uint32_t argc = 0;
    int pos = 0;
    OutBuf out = {0};
    vbyte *result = NULL;
    *out_length = -1;
    if (handle < 0 || handle >= g_ext_count) return NULL;
    NcExt *e = &g_exts[handle];

    if (e->is_audio_ipc) {
        const char *fn = (const char *)name;
        double res = 0.0;
        if (dopamine_platform_audio_helper_active()) {
            if (!audio_helper_call_with_async_post(fn, args, (uint32_t)(length > 0 ? length : 0), &res)) {
                res = 0.0;
            }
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

    const FRENamedFunction *entry = ext_find_fn(e, (const char *)name);
    if (entry) {
        while (pos < length && argc < 64) argv[argc++] = decode_val(&arena, args, length, &pos);
        BhFreValue *val = (BhFreValue *)entry->function(&e->token, entry->functionData, argc, (FREObject *)argv);
        encode_val(&out, val, 0);
        for (uint32_t k = 0; k < argc; k++) {
            if (argv[k] && argv[k]->type == NCFRE_BYTES) encode_val(&out, argv[k], 0);
        }
    }
    for (uint32_t k = 0; k < argc; k++) {
        free_decoded_bytes(argv[k], 0);
    }
    dopamine_arena_free(&arena);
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
    if (e->is_audio_ipc) {
        dopamine_platform_audio_helper_shutdown();
        e->is_audio_ipc = 0;
    }
    if (e->funcs) {
        for (uint32_t i = 0; i < e->count; i++) {
            if (e->funcs[i].name && strcmp((const char *)e->funcs[i].name, "Dna_TerminateDnaManager") == 0) {
                BhFreValue arg_true;
                memset(&arg_true, 0, sizeof(arg_true));
                arg_true.type = NCFRE_BOOL;
                arg_true.u = 1;
                FREObject argv[1] = { (FREObject)&arg_true };
                e->funcs[i].function(&e->token, e->funcs[i].functionData, 1, argv);
                ncfre_reset();
                break;
            }
        }
    }
    if (e->ctx_fin) { e->ctx_fin(&e->token); e->ctx_fin = NULL; }
    if (e->ext_fin) { e->ext_fin(e->data); e->ext_fin = NULL; }
    e->funcs = NULL;
    e->count = 0;
    e->fn_cache_len = 0;
}

HL_PRIM bool ncane_arg_is_string(vdynamic *fn, int index) {
    vclosure *c = (vclosure *)fn;
    if (!c || !c->t || c->t->kind != HFUN || !c->t->fun) return false;
    if (index < 0 || index >= c->t->fun->nargs) return false;
    hl_type *arg = c->t->fun->args[index];
    if (!arg || arg->kind != HOBJ || !arg->obj || !arg->obj->name) return false;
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
HL_PRIM int ncane_screen_width(void) { return dopamine_platform_screen_width(); }
HL_PRIM int ncane_screen_height(void) { return dopamine_platform_screen_height(); }

HL_PRIM bool ncane_clipboard_bitmap(vbyte *pixels, int width, int height) {
    (void)pixels; (void)width; (void)height;
    return false;
}

HL_PRIM vbyte *ncane_documents_directory(int *out_length) {
    char buf[1024];
    int n = dopamine_platform_documents_dir(buf, sizeof(buf));
    if (n <= 0) { *out_length = 0; return NULL; }
    if (n >= (int)sizeof(buf)) {
        n = (int)sizeof(buf) - 1;
        buf[n] = '\0';
    }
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

/* ---- Steam P2P Networking & Friends (Online Training Mode) ---- */
static vbyte *ncane_steam_str(char *buf, int *n);

HL_PRIM int ncane_steam_open(void) {
    return dopamine_steam_p2p_open();
}
HL_PRIM vbyte *ncane_steam_status(int *n) {
    char b[768];
    b[0] = 0;
    if (!dopamine_steam_p2p_status(b, sizeof b)) { *n = 0; return NULL; }
    return ncane_steam_str(b, n);
}
HL_PRIM vbyte *ncane_steam_link(vbyte *id, int *n) {
    char b[512];
    b[0] = 0;
    if (!id || !dopamine_steam_p2p_link((const char *)id, b, sizeof b)) { *n = 0; return NULL; }
    return ncane_steam_str(b, n);
}
HL_PRIM void ncane_steam_pump(void) {
    dopamine_steam_p2p_pump();
}
HL_PRIM vbyte *ncane_steam_me(int *n) {
    char b[512];
    b[0] = 0;
    if (!dopamine_steam_p2p_me(b, sizeof b)) { *n = 0; return NULL; }
    return ncane_steam_str(b, n);
}
HL_PRIM vbyte *ncane_steam_friends(int *n) {
    int len = 0;
    char *s = dopamine_steam_p2p_friends(&len);
    *n = 0;
    if (!s) return NULL;
    vbyte *out = hl_copy_bytes((const vbyte *)s, len + 1);
    free(s);
    if (out) *n = len;
    return out;
}
HL_PRIM vbyte *ncane_steam_avatar(vbyte *id, int *w, int *h) {
    int aw = 0, ah = 0;
    *w = 0;
    *h = 0;
    if (!id) return NULL;
    uint8_t *rgba = dopamine_steam_p2p_avatar((const char *)id, &aw, &ah);
    if (!rgba || aw <= 0 || ah <= 0) { free(rgba); return NULL; }
    int nbytes = aw * ah * 4;
    vbyte *out = (vbyte *)hl_gc_alloc_noptr(nbytes);
    if (out) {
        memcpy(out, rgba, (size_t)nbytes);
        *w = aw;
        *h = ah;
    }
    free(rgba);
    return out;
}
HL_PRIM int ncane_steam_send(vbyte *id, vbyte *d, int l, int ch, bool rel) {
    if (!id || !d) return -1;
    return dopamine_steam_p2p_send((const char *)id, d, l, ch, rel ? 1 : 0);
}
HL_PRIM vbyte *ncane_steam_receive(int ch, int *n) {
    int len = 0;
    *n = 0;
    uint8_t *buf = dopamine_steam_p2p_receive(ch, &len);
    if (!buf || len <= 0) { free(buf); return NULL; }
    vbyte *out = (vbyte *)hl_gc_alloc_noptr(len);
    if (out) {
        memcpy(out, buf, (size_t)len);
        *n = len;
    }
    free(buf);
    return out;
}
HL_PRIM vbyte *ncane_steam_request(int *n) {
    char b[64];
    b[0] = 0;
    if (!dopamine_steam_p2p_request(b, sizeof b)) { *n = 0; return NULL; }
    return ncane_steam_str(b, n);
}
HL_PRIM bool ncane_steam_accept(vbyte *id) {
    return id && dopamine_steam_p2p_accept((const char *)id) != 0;
}
HL_PRIM bool ncane_steam_close(vbyte *id) {
    return id && dopamine_steam_p2p_close((const char *)id) != 0;
}
HL_PRIM int ncane_steam_state(vbyte *id) {
    return id ? dopamine_steam_p2p_state((const char *)id) : -1;
}

/* ---- Steam EncryptedAppTicket (official file-content attestation) ---- */
HL_PRIM int ncane_steam_ticket_start(void) {
    return (dopamine_steam_init() && dopamine_steam_request()) ? 1 : 0;
}
HL_PRIM void ncane_steam_ticket_pump(void) { dopamine_steam_pump(); }
HL_PRIM int ncane_steam_ticket_state(void) { return dopamine_steam_state(); }
HL_PRIM int ncane_steam_ticket_event(void) { return dopamine_steam_take_event(); }

static vbyte *ncane_steam_str(char *buf, int *n) {
    int len = (int)strlen(buf);
    if (len <= 0) { *n = 0; return NULL; }
    vbyte *out = hl_copy_bytes((const vbyte *)buf, len + 1);
    *n = out ? len : 0;
    return out;
}

HL_PRIM vbyte *ncane_steam_ticket_bytes(int *n) {
    const uint8_t *b = NULL;
    int len = 0;
    *n = 0;
    if (!dopamine_steam_ticket(&b, &len) || len <= 0) return NULL;
    vbyte *out = hl_alloc_bytes(len);
    if (!out) return NULL;
    memcpy(out, b, (size_t)len);
    *n = len;
    return out;
}
HL_PRIM vbyte *ncane_steam_persona(int *n) {
    char b[256];
    dopamine_steam_persona(b, sizeof b);
    return ncane_steam_str(b, n);
}
HL_PRIM vbyte *ncane_steam_persona_id(int *n) {
    char b[128];
    dopamine_steam_persona_id(b, sizeof b);
    return ncane_steam_str(b, n);
}
HL_PRIM vbyte *ncane_steam_steam_id(int *n) {
    char b[64];
    dopamine_steam_steam_id(b, sizeof b);
    return ncane_steam_str(b, n);
}
HL_PRIM vbyte *ncane_steam_language(int *n) {
    char b[64];
    dopamine_steam_language(b, sizeof b);
    return ncane_steam_str(b, n);
}

HL_PRIM int ncane_swz_xor(vbyte *buf, int len, vbyte *state_bytes, int index) {
    if (!buf || len <= 0 || !state_bytes) return index;
    return dopamine_swz_xor_bytes((uint8_t *)buf, len, (uint32_t *)state_bytes, index);
}

HL_PRIM void ncane_sha256_bytes(vbyte *data, int len, vbyte *out_hex) {
    if (!out_hex) return;
    dopamine_sha256_bytes_hex((const uint8_t *)data, len > 0 ? (size_t)len : 0u, (char *)out_hex);
}

HL_PRIM void ncane_sha256_words(vbyte *words, int word_count, vbyte *out_hex) {
    if (!out_hex) return;
    dopamine_sha256_words_hex((const uint32_t *)words, word_count, (char *)out_hex);
}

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
DEFINE_PRIM(_I32, gpu_trim, _ABSTRACT(dx_driver));
DEFINE_PRIM(_I32, gpu_flush, _ABSTRACT(dx_driver));
#undef HL_NAME

#define HL_NAME(n) ncane_##n
DEFINE_PRIM(_I32, load, _BYTES _BYTES _BYTES _BYTES);
DEFINE_PRIM(_I32, function_count, _I32);
DEFINE_PRIM(_BYTES, call, _I32 _BYTES _BYTES _I32 _REF(_I32));
DEFINE_PRIM(_I32, call_void, _I32 _BYTES);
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
DEFINE_PRIM(_I32, steam_ticket_start, _NO_ARG);
DEFINE_PRIM(_VOID, steam_ticket_pump, _NO_ARG);
DEFINE_PRIM(_I32, steam_ticket_state, _NO_ARG);
DEFINE_PRIM(_I32, steam_ticket_event, _NO_ARG);
DEFINE_PRIM(_BYTES, steam_ticket_bytes, _REF(_I32));
DEFINE_PRIM(_BYTES, steam_persona, _REF(_I32));
DEFINE_PRIM(_BYTES, steam_persona_id, _REF(_I32));
DEFINE_PRIM(_BYTES, steam_steam_id, _REF(_I32));
DEFINE_PRIM(_BYTES, steam_language, _REF(_I32));
DEFINE_PRIM(_I32, swz_xor, _BYTES _I32 _BYTES _I32);
DEFINE_PRIM(_VOID, sha256_bytes, _BYTES _I32 _BYTES);
DEFINE_PRIM(_VOID, sha256_words, _BYTES _I32 _BYTES);
#undef HL_NAME
