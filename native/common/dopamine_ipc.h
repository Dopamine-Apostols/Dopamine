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
            strcmp(fn, "RegisterGameObj") == 0) ? 1 : 0;
}

/* Synthetic playing IDs (bit 30 set) allow async PostEvent while StopPlaying / SetRtpcValueByPlayingID resolve in O(1). */
#define DOPAMINE_SYNTH_PLAY_MASK 0x40000000u
#define DOPAMINE_PLAYMAP_SIZE    2048u
#define DOPAMINE_PLAYMAP_PROBE   8u

typedef struct {
    uint32_t synth[DOPAMINE_PLAYMAP_SIZE];
    uint32_t real[DOPAMINE_PLAYMAP_SIZE];
    uint32_t next_slot;
} DopaminePlayMap;

static inline void dopamine_playmap_clear(DopaminePlayMap *m) {
    memset(m, 0, sizeof(*m));
}

static inline void dopamine_playmap_put(DopaminePlayMap *m, uint32_t synth_id, uint32_t real_id) {
    if (synth_id == 0u || real_id == 0u) return;
    uint32_t base = synth_id & (DOPAMINE_PLAYMAP_SIZE - 1u);
    /* Prefer updating an existing entry or taking a freed empty slot before overwriting. */
    for (uint32_t p = 0; p < DOPAMINE_PLAYMAP_PROBE; p++) {
        uint32_t idx = (base + p) & (DOPAMINE_PLAYMAP_SIZE - 1u);
        if (m->synth[idx] == 0u || m->synth[idx] == synth_id) {
            m->synth[idx] = synth_id;
            m->real[idx] = real_id;
            return;
        }
    }
    m->synth[base] = synth_id;
    m->real[base] = real_id;
}

static inline uint32_t dopamine_playmap_resolve(const DopaminePlayMap *m, uint32_t id) {
    if ((id & DOPAMINE_SYNTH_PLAY_MASK) == 0u) return id;
    uint32_t base = id & (DOPAMINE_PLAYMAP_SIZE - 1u);
    for (uint32_t p = 0; p < DOPAMINE_PLAYMAP_PROBE; p++) {
        uint32_t idx = (base + p) & (DOPAMINE_PLAYMAP_SIZE - 1u);
        if (m->synth[idx] == id) return m->real[idx];
    }
    return 0u;
}

static inline uint32_t dopamine_playmap_take(DopaminePlayMap *m, uint32_t id) {
    if ((id & DOPAMINE_SYNTH_PLAY_MASK) == 0u) return id;
    uint32_t base = id & (DOPAMINE_PLAYMAP_SIZE - 1u);
    for (uint32_t p = 0; p < DOPAMINE_PLAYMAP_PROBE; p++) {
        uint32_t idx = (base + p) & (DOPAMINE_PLAYMAP_SIZE - 1u);
        if (m->synth[idx] == id) {
            uint32_t r = m->real[idx];
            m->synth[idx] = 0u;
            m->real[idx] = 0u;
            return r;
        }
    }
    return 0u;
}

/* Returns 1 if the Wwise call should proceed, 0 if a synthetic playing ID was unknown/evicted and must be skipped. */
static inline int dopamine_playmap_rewrite_arg(const DopaminePlayMap *m, BhFreValue *v) {
    if (!v) return 1;
    if (v->type == BHFRE_UINT || v->type == NCFRE_INT) {
        uint32_t raw = v->u;
        if ((raw & DOPAMINE_SYNTH_PLAY_MASK) == 0u) return 1;
        uint32_t resolved = dopamine_playmap_resolve(m, raw);
        v->u = resolved;
        return resolved != 0u ? 1 : 0;
    } else if (v->type == BHFRE_DOUBLE && v->d >= (double)DOPAMINE_SYNTH_PLAY_MASK && v->d <= 4294967295.0) {
        uint32_t raw = (uint32_t)v->d;
        uint32_t resolved = dopamine_playmap_resolve(m, raw);
        v->d = (double)resolved;
        return resolved != 0u ? 1 : 0;
    }
    return 1;
}

static inline int dopamine_playmap_rewrite_and_consume(DopaminePlayMap *m, BhFreValue *v) {
    if (!v) return 1;
    if (v->type == BHFRE_UINT || v->type == NCFRE_INT) {
        uint32_t raw = v->u;
        if ((raw & DOPAMINE_SYNTH_PLAY_MASK) == 0u) return 1;
        uint32_t resolved = dopamine_playmap_take(m, raw);
        v->u = resolved;
        return resolved != 0u ? 1 : 0;
    } else if (v->type == BHFRE_DOUBLE && v->d >= (double)DOPAMINE_SYNTH_PLAY_MASK && v->d <= 4294967295.0) {
        uint32_t raw = (uint32_t)v->d;
        uint32_t resolved = dopamine_playmap_take(m, raw);
        v->d = (double)resolved;
        return resolved != 0u ? 1 : 0;
    }
    return 1;
}

/* Aligned 4 KiB inline bump arena (zero malloc/free on typical IPC calls), with overflow list for huge payloads. */
#define DOPAMINE_ARENA_SLAB_BYTES 4096u

typedef struct DopamineArenaChunk {
    struct DopamineArenaChunk *next;
} DopamineArenaChunk;

typedef struct {
    size_t used;
    DopamineArenaChunk *overflow;
    uint64_t slab[DOPAMINE_ARENA_SLAB_BYTES / sizeof(uint64_t)];
} DopamineArena;

static inline void *dopamine_arena_alloc(DopamineArena *a, size_t size) {
    if (size == 0) size = 1;
    size_t aligned = (size + 7u) & ~(size_t)7u;
    if (aligned <= DOPAMINE_ARENA_SLAB_BYTES - a->used) {
        uint8_t *p = ((uint8_t *)a->slab) + a->used;
        a->used += aligned;
        memset(p, 0, size);
        return p;
    }
    DopamineArenaChunk *chunk = (DopamineArenaChunk *)calloc(1, sizeof(DopamineArenaChunk) + aligned);
    if (!chunk) return NULL;
    chunk->next = a->overflow;
    a->overflow = chunk;
    return (void *)(chunk + 1);
}

static inline void dopamine_arena_free(DopamineArena *a) {
    DopamineArenaChunk *c = a->overflow;
    while (c) {
        DopamineArenaChunk *next = c->next;
        free(c);
        c = next;
    }
    a->overflow = NULL;
    a->used = 0;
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
