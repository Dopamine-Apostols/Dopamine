#ifndef DOPAMINE_IPC_H
#define DOPAMINE_IPC_H

/*
 * Shared framed binary wire protocol between DopamineBH (native/common/dopamine_ane.c)
 * and out-of-process Wwise audio helpers (native/macos/audio_helper_macos.c,
 * native/linux/audio_helper_linux_wine.c).
 *
 *   Request:  uint8_t op | uint8_t sync | uint16_t name_len | uint32_t payload_len
 *             | name[name_len] | payload[payload_len]
 *   Response (sent only when sync != 0): int32_t status | double result (12 bytes)
 */

#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include "bhfre.h"

enum {
    DOPAMINE_AUDIO_OP_LOAD = 1,
    DOPAMINE_AUDIO_OP_CALL = 2,
    DOPAMINE_AUDIO_OP_COUNT = 3,
    DOPAMINE_AUDIO_OP_DISPOSE = 4,
    DOPAMINE_AUDIO_HDR_BYTES = 8,
    DOPAMINE_AUDIO_REP_BYTES = 12,
    DOPAMINE_AUDIO_MAX_NAME = 4096,
    DOPAMINE_AUDIO_MAX_PAYLOAD = (16u << 20)
};

static inline uint8_t dopamine_audio_fn_is_sync(const char *fn) {
    if (!fn) return 0;
    return (strcmp(fn, "Init") == 0 ||
            strcmp(fn, "SetBasePath") == 0 ||
            strcmp(fn, "LoadBank") == 0 ||
            strcmp(fn, "UnloadBank") == 0 ||
            strcmp(fn, "RegisterGameObj") == 0 ||
            strcmp(fn, "PostEvent") == 0) ? 1 : 0;
}

typedef struct {
    void **blocks;
    int count;
    int capacity;
} DopamineArena;

static inline void *dopamine_arena_alloc(DopamineArena *a, size_t size) {
    void *p = calloc(1, size);
    if (!p) return NULL;
    if (a->count == a->capacity) {
        int cap = a->capacity ? a->capacity * 2 : 32;
        void **grown = (void **)realloc(a->blocks, sizeof(void *) * (size_t)cap);
        if (!grown) {
            free(p);
            return NULL;
        }
        a->blocks = grown;
        a->capacity = cap;
    }
    a->blocks[a->count++] = p;
    return p;
}

static inline void dopamine_arena_free(DopamineArena *a) {
    for (int i = 0; i < a->count; i++) free(a->blocks[i]);
    free(a->blocks);
    a->blocks = NULL;
    a->count = 0;
    a->capacity = 0;
}

static inline BhFreValue *dopamine_decode_fre_arg_depth(DopamineArena *a, const unsigned char *buf, int len, int *pos, int depth) {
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
        for (uint32_t i = 0; i < v->length; i++) v->items[i] = dopamine_decode_fre_arg_depth(a, buf, len, pos, depth + 1);
        break;
    }
    case NCFRE_BYTES: {
        if (len - *pos < 8) { v->type = BHFRE_NULL; return v; }
        memcpy(&v->length, buf + *pos, 4);
        memcpy(&v->u, buf + *pos + 4, 4);
        *pos += 8;
        if (v->length > (uint32_t)(len - *pos)) { v->type = BHFRE_NULL; v->length = 0; return v; }
        uint8_t *s = (uint8_t *)dopamine_arena_alloc(a, (size_t)v->length + 1);
        if (!s) { v->type = BHFRE_NULL; v->length = 0; return v; }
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

static inline BhFreValue *dopamine_decode_fre_arg(DopamineArena *a, const unsigned char *buf, int len, int *pos) {
    return dopamine_decode_fre_arg_depth(a, buf, len, pos, 0);
}

#endif
