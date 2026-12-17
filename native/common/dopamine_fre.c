/*
 * DopamineBH Cross-Platform FlashRuntimeExtensions (FRE) ABI Shim
 *
 * Implements the Adobe AIR native extension C API on macOS (ARM64/x86_64), Linux, and Windows
 * so the user's own Brawlhalla native extensions (SteamAir.framework, SoundEngineExtension, etc.)
 * resolve their dynamic imports against this lightweight shim without Adobe AIR installed.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "bhfre.h"

#ifdef _WIN32
#include <windows.h>
typedef CRITICAL_SECTION fre_mutex_t;
static INIT_ONCE event_lock_once = INIT_ONCE_STATIC_INIT;
static fre_mutex_t event_lock;
static BOOL CALLBACK init_event_lock_cb(PINIT_ONCE once, PVOID param, PVOID *ctx) {
    (void)once; (void)param; (void)ctx;
    InitializeCriticalSection(&event_lock);
    return TRUE;
}
static void ensure_lock(void) { InitOnceExecuteOnce(&event_lock_once, init_event_lock_cb, NULL, NULL); }
static void fre_mutex_lock(fre_mutex_t *m) { EnterCriticalSection(m); }
static void fre_mutex_unlock(fre_mutex_t *m) { LeaveCriticalSection(m); }
#else
#include <pthread.h>
typedef pthread_mutex_t fre_mutex_t;
static fre_mutex_t event_lock = PTHREAD_MUTEX_INITIALIZER;
static void ensure_lock(void) {}
static void fre_mutex_lock(fre_mutex_t *m) { pthread_mutex_lock(m); }
static void fre_mutex_unlock(fre_mutex_t *m) { pthread_mutex_unlock(m); }
#endif

static BhFreValue **arena = NULL;
static size_t arena_count = 0, arena_capacity = 0;

typedef struct Event {
    void *ctx;
    char *code;
    char *level;
    struct Event *next;
} Event;

static Event *event_head = NULL, *event_tail = NULL;

static BhFreValue *fresh(int type) {
    BhFreValue *v = (BhFreValue *)calloc(1, sizeof(BhFreValue));
    if (!v) return NULL;
    if (arena_count == arena_capacity) {
        size_t cap = arena_capacity ? arena_capacity * 2 : 256;
        BhFreValue **grown = (BhFreValue **)realloc(arena, sizeof(BhFreValue *) * cap);
        if (!grown) {
            free(v);
            return NULL;
        }
        arena = grown;
        arena_capacity = cap;
    }
    arena[arena_count++] = v;
    v->type = type;
    return v;
}

static char *copy_text(const uint8_t *text, size_t limit) {
    size_t n = 0;
    char *out;
    if (!text) return NULL;
    while (n < limit && text[n] != 0) n++;
    out = (char *)malloc(n + 1);
    if (!out) return NULL;
    memcpy(out, text, n);
    out[n] = 0;
    return out;
}

DOPAMINE_EXPORT void ncfre_reset(void) {
    for (size_t i = 0; i < arena_count; i++) {
        BhFreValue *v = arena[i];
        free((void *)v->s);
        free(v->items);
        free(v);
    }
    arena_count = 0;
}

DOPAMINE_EXPORT int ncfre_pop_event(void **ctx, char **code, char **level) {
    Event *e;
    ensure_lock();
    fre_mutex_lock(&event_lock);
    e = event_head;
    if (e) {
        event_head = e->next;
        if (!event_head) event_tail = NULL;
    }
    fre_mutex_unlock(&event_lock);
    if (!e) return 0;
    *ctx = e->ctx;
    *code = e->code;
    *level = e->level;
    free(e);
    return 1;
}

DOPAMINE_EXPORT void ncfre_free(void *p) {
    free(p);
}

DOPAMINE_EXPORT FREResult FREDispatchStatusEventAsync(FREContext ctx, const uint8_t *code, const uint8_t *level) {
    Event *e;
    if (!code || !level) return FRE_INVALID_ARGUMENT;
    e = (Event *)calloc(1, sizeof(Event));
    if (!e) return FRE_INSUFFICIENT_MEMORY;
    e->ctx = ctx;
    e->code = copy_text(code, (size_t)-1);
    e->level = copy_text(level, (size_t)-1);
    ensure_lock();
    fre_mutex_lock(&event_lock);
    if (event_tail) event_tail->next = e;
    else event_head = e;
    event_tail = e;
    fre_mutex_unlock(&event_lock);
    return FRE_OK;
}

DOPAMINE_EXPORT FREResult FREGetObjectType(FREObject object, FREObjectType *objectType) {
    BhFreValue *v = (BhFreValue *)object;
    if (!objectType) return FRE_INVALID_ARGUMENT;
    if (!v || v->type == BHFRE_NULL) { *objectType = FRE_TYPE_NULL; return FRE_OK; }
    switch (v->type) {
    case BHFRE_UINT:
    case NCFRE_INT:
    case BHFRE_DOUBLE: *objectType = FRE_TYPE_NUMBER; return FRE_OK;
    case NCFRE_BOOL: *objectType = FRE_TYPE_BOOLEAN; return FRE_OK;
    case BHFRE_STRING: *objectType = FRE_TYPE_STRING; return FRE_OK;
    case BHFRE_ARRAY: *objectType = FRE_TYPE_ARRAY; return FRE_OK;
    case NCFRE_BYTES: *objectType = FRE_TYPE_BYTEARRAY; return FRE_OK;
    default: *objectType = FRE_TYPE_OBJECT; return FRE_OK;
    }
}

DOPAMINE_EXPORT FREResult FREGetObjectAsInt32(FREObject object, int32_t *value) {
    BhFreValue *v = (BhFreValue *)object;
    if (!v || !value) return FRE_INVALID_ARGUMENT;
    if (v->type == NCFRE_INT) { *value = (int32_t)v->u; return FRE_OK; }
    if (v->type == BHFRE_UINT && v->u <= 0x7fffffffu) { *value = (int32_t)v->u; return FRE_OK; }
    if (v->type == BHFRE_DOUBLE && v->d >= -2147483648.0 && v->d <= 2147483647.0 && v->d == (double)(int32_t)v->d) {
        *value = (int32_t)v->d;
        return FRE_OK;
    }
    return FRE_TYPE_MISMATCH;
}

DOPAMINE_EXPORT FREResult FREGetObjectAsUint32(FREObject object, uint32_t *value) {
    BhFreValue *v = (BhFreValue *)object;
    if (!v || !value) return FRE_INVALID_ARGUMENT;
    if (v->type == BHFRE_UINT || v->type == NCFRE_INT) { *value = v->u; return FRE_OK; }
    if (v->type == BHFRE_DOUBLE && v->d >= 0 && v->d <= 4294967295.0 && v->d == (double)(uint32_t)v->d) {
        *value = (uint32_t)v->d;
        return FRE_OK;
    }
    return FRE_TYPE_MISMATCH;
}

DOPAMINE_EXPORT FREResult FREGetObjectAsDouble(FREObject object, double *value) {
    BhFreValue *v = (BhFreValue *)object;
    if (!v || !value) return FRE_INVALID_ARGUMENT;
    if (v->type == BHFRE_DOUBLE) { *value = v->d; return FRE_OK; }
    if (v->type == BHFRE_UINT) { *value = (double)v->u; return FRE_OK; }
    if (v->type == NCFRE_INT) { *value = (double)(int32_t)v->u; return FRE_OK; }
    return FRE_TYPE_MISMATCH;
}

DOPAMINE_EXPORT FREResult FREGetObjectAsBool(FREObject object, uint32_t *value) {
    BhFreValue *v = (BhFreValue *)object;
    if (!v || !value) return FRE_INVALID_ARGUMENT;
    switch (v->type) {
    case BHFRE_UINT:
    case NCFRE_BOOL:
    case NCFRE_INT:
        *value = v->u != 0 ? 1 : 0;
        return FRE_OK;
    case BHFRE_DOUBLE:
        *value = v->d != 0 ? 1 : 0;
        return FRE_OK;
    default:
        return FRE_TYPE_MISMATCH;
    }
}

DOPAMINE_EXPORT FREResult FREGetObjectAsUTF8(FREObject object, uint32_t *length, const uint8_t **value) {
    BhFreValue *v = (BhFreValue *)object;
    if (!v || !length || !value) return FRE_INVALID_ARGUMENT;
    if (v->type != BHFRE_STRING) return FRE_TYPE_MISMATCH;
    *length = v->length;
    *value = v->s ? v->s : (const uint8_t *)"";
    return FRE_OK;
}

DOPAMINE_EXPORT FREResult FRENewObjectFromBool(uint32_t value, FREObject *object) {
    BhFreValue *v;
    if (!object) return FRE_INVALID_ARGUMENT;
    v = fresh(NCFRE_BOOL);
    if (!v) return FRE_INSUFFICIENT_MEMORY;
    v->u = value ? 1 : 0;
    *object = v;
    return FRE_OK;
}

DOPAMINE_EXPORT FREResult FRENewObjectFromInt32(int32_t value, FREObject *object) {
    BhFreValue *v;
    if (!object) return FRE_INVALID_ARGUMENT;
    v = fresh(NCFRE_INT);
    if (!v) return FRE_INSUFFICIENT_MEMORY;
    v->u = (uint32_t)value;
    v->d = (double)value;
    *object = v;
    return FRE_OK;
}

DOPAMINE_EXPORT FREResult FRENewObjectFromUint32(uint32_t value, FREObject *object) {
    BhFreValue *v;
    if (!object) return FRE_INVALID_ARGUMENT;
    v = fresh(BHFRE_UINT);
    if (!v) return FRE_INSUFFICIENT_MEMORY;
    v->u = value;
    *object = v;
    return FRE_OK;
}

DOPAMINE_EXPORT FREResult FRENewObjectFromDouble(double value, FREObject *object) {
    BhFreValue *v;
    if (!object) return FRE_INVALID_ARGUMENT;
    v = fresh(BHFRE_DOUBLE);
    if (!v) return FRE_INSUFFICIENT_MEMORY;
    v->d = value;
    *object = v;
    return FRE_OK;
}

DOPAMINE_EXPORT FREResult FRENewObjectFromUTF8(uint32_t length, const uint8_t *value, FREObject *object) {
    BhFreValue *v;
    if (!object || !value) return FRE_INVALID_ARGUMENT;
    v = fresh(BHFRE_STRING);
    if (!v) return FRE_INSUFFICIENT_MEMORY;
    v->s = (const uint8_t *)copy_text(value, length);
    v->length = v->s ? (uint32_t)strlen((const char *)v->s) : 0;
    *object = v;
    return FRE_OK;
}

DOPAMINE_EXPORT FREResult FRENewObject(const uint8_t *className, uint32_t argc, FREObject argv[], FREObject *object,
                                       FREObject *thrownException) {
    BhFreValue *v;
    (void)argc;
    (void)argv;
    if (thrownException) *thrownException = NULL;
    if (!object || !className) return FRE_INVALID_ARGUMENT;
    if (strcmp((const char *)className, "flash.utils.ByteArray") == 0) {
        v = fresh(NCFRE_BYTES);
        if (!v) return FRE_INSUFFICIENT_MEMORY;
        *object = v;
        return FRE_OK;
    }
    v = fresh(BHFRE_ARRAY);
    if (!v) return FRE_INSUFFICIENT_MEMORY;
    v->s = (const uint8_t *)copy_text(className, (size_t)-1);
    *object = v;
    return FRE_OK;
}

static FREResult reserve_items(BhFreValue *v, uint32_t need) {
    enum { MAX_ARRAY_ITEMS = 1u << 24 };
    uint32_t cap = (uint32_t)v->d;
    uint32_t grown = cap ? cap : 16;
    BhFreValue **items;
    if (need > MAX_ARRAY_ITEMS) return FRE_INSUFFICIENT_MEMORY;
    if (need <= cap) return FRE_OK;
    while (grown < need) {
        if (grown > MAX_ARRAY_ITEMS / 2) { grown = need; break; }
        grown *= 2;
    }
    items = (BhFreValue **)realloc(v->items, sizeof(BhFreValue *) * (size_t)grown);
    if (!items) return FRE_INSUFFICIENT_MEMORY;
    memset(items + cap, 0, sizeof(BhFreValue *) * (size_t)(grown - cap));
    v->items = items;
    v->d = (double)grown;
    return FRE_OK;
}

DOPAMINE_EXPORT FREResult FREGetArrayLength(FREObject arrayOrVector, uint32_t *length) {
    BhFreValue *v = (BhFreValue *)arrayOrVector;
    if (!v || !length) return FRE_INVALID_ARGUMENT;
    if (v->type != BHFRE_ARRAY) return FRE_TYPE_MISMATCH;
    *length = v->length;
    return FRE_OK;
}

DOPAMINE_EXPORT FREResult FRESetArrayLength(FREObject arrayOrVector, uint32_t length) {
    BhFreValue *v = (BhFreValue *)arrayOrVector;
    FREResult r;
    if (!v) return FRE_INVALID_ARGUMENT;
    if (v->type != BHFRE_ARRAY) return FRE_TYPE_MISMATCH;
    r = reserve_items(v, length);
    if (r != FRE_OK) return r;
    if (length < v->length) memset(v->items + length, 0, sizeof(BhFreValue *) * (v->length - length));
    v->length = length;
    return FRE_OK;
}

DOPAMINE_EXPORT FREResult FREGetArrayElementAt(FREObject arrayOrVector, uint32_t index, FREObject *value) {
    BhFreValue *v = (BhFreValue *)arrayOrVector;
    if (!v || !value) return FRE_INVALID_ARGUMENT;
    if (v->type != BHFRE_ARRAY) return FRE_TYPE_MISMATCH;
    if (index >= v->length) return FRE_INVALID_ARGUMENT;
    *value = v->items[index];
    return FRE_OK;
}

DOPAMINE_EXPORT FREResult FRESetArrayElementAt(FREObject arrayOrVector, uint32_t index, FREObject value) {
    BhFreValue *v = (BhFreValue *)arrayOrVector;
    FREResult r;
    if (!v || index == 0xffffffffu) return FRE_INVALID_ARGUMENT;
    if (v->type != BHFRE_ARRAY) return FRE_TYPE_MISMATCH;
    r = reserve_items(v, index + 1);
    if (r != FRE_OK) return r;
    v->items[index] = (BhFreValue *)value;
    if (index >= v->length) v->length = index + 1;
    return FRE_OK;
}

static FREResult ensure_byte_capacity(BhFreValue *v, uint32_t need) {
    enum { MAX_BYTE_ARRAY = 256u * 1024u * 1024u };
    uint32_t cap = (uint32_t)v->d;
    uint32_t grown = cap ? cap : 64;
    uint8_t *buf;
    if (need > MAX_BYTE_ARRAY) return FRE_INSUFFICIENT_MEMORY;
    if (need <= cap && v->s != NULL) return FRE_OK;
    while (grown < need) {
        if (grown > MAX_BYTE_ARRAY / 2) { grown = need; break; }
        grown *= 2;
    }
    buf = (uint8_t *)realloc((void *)v->s, (size_t)grown);
    if (!buf) return FRE_INSUFFICIENT_MEMORY;
    if (grown > cap) memset(buf + cap, 0, (size_t)(grown - cap));
    v->s = buf;
    v->d = (double)grown;
    return FRE_OK;
}

DOPAMINE_EXPORT FREResult FREAcquireByteArray(FREObject object, FREByteArray *byteArrayToSet) {
    BhFreValue *v = (BhFreValue *)object;
    if (!v || !byteArrayToSet) return FRE_INVALID_ARGUMENT;
    if (v->type != NCFRE_BYTES) return FRE_TYPE_MISMATCH;
    if (!v->s && v->length > 0) {
        FREResult r = ensure_byte_capacity(v, v->length);
        if (r != FRE_OK) return r;
    }
    byteArrayToSet->length = v->length;
    byteArrayToSet->bytes = (uint8_t *)v->s;
    return FRE_OK;
}

DOPAMINE_EXPORT FREResult FREReleaseByteArray(FREObject object) {
    BhFreValue *v = (BhFreValue *)object;
    if (!v) return FRE_INVALID_ARGUMENT;
    return v->type == NCFRE_BYTES ? FRE_OK : FRE_TYPE_MISMATCH;
}

DOPAMINE_EXPORT FREResult FREGetObjectProperty(FREObject object, const uint8_t *propertyName, FREObject *propertyValue,
                                               FREObject *thrownException) {
    BhFreValue *v = (BhFreValue *)object;
    if (thrownException) *thrownException = NULL;
    if (!v || !propertyName || !propertyValue) return FRE_INVALID_ARGUMENT;
    if (v->type == NCFRE_BYTES) {
        if (strcmp((const char *)propertyName, "length") == 0)
            return FRENewObjectFromUint32(v->length, propertyValue);
        if (strcmp((const char *)propertyName, "position") == 0)
            return FRENewObjectFromUint32(v->u, propertyValue);
        if (strcmp((const char *)propertyName, "bytesAvailable") == 0)
            return FRENewObjectFromUint32(v->length > v->u ? v->length - v->u : 0, propertyValue);
    } else if (v->type == BHFRE_ARRAY && strcmp((const char *)propertyName, "length") == 0) {
        return FRENewObjectFromUint32(v->length, propertyValue);
    }
    *propertyValue = NULL;
    return FRE_NO_SUCH_NAME;
}

DOPAMINE_EXPORT FREResult FRESetObjectProperty(FREObject object, const uint8_t *propertyName, FREObject propertyValue,
                                               FREObject *thrownException) {
    BhFreValue *v = (BhFreValue *)object;
    uint32_t num = 0;
    if (thrownException) *thrownException = NULL;
    if (!v || !propertyName) return FRE_INVALID_ARGUMENT;
    if (v->type == NCFRE_BYTES) {
        if (strcmp((const char *)propertyName, "length") == 0) {
            if (FREGetObjectAsUint32(propertyValue, &num) != FRE_OK) return FRE_TYPE_MISMATCH;
            FREResult r = ensure_byte_capacity(v, num);
            if (r != FRE_OK) return r;
            if (num > v->length) memset((uint8_t *)v->s + v->length, 0, num - v->length);
            v->length = num;
            if (v->u > v->length) v->u = v->length;
            return FRE_OK;
        }
        if (strcmp((const char *)propertyName, "position") == 0) {
            if (FREGetObjectAsUint32(propertyValue, &num) != FRE_OK) return FRE_TYPE_MISMATCH;
            v->u = num;
            return FRE_OK;
        }
    }
    return FRE_OK;
}

DOPAMINE_EXPORT FREResult FRECallObjectMethod(FREObject object, const uint8_t *methodName, uint32_t argc,
                                              FREObject argv[], FREObject *result, FREObject *thrownException) {
    BhFreValue *v = (BhFreValue *)object;
    if (thrownException) *thrownException = NULL;
    if (result) *result = NULL;
    if (!v || !methodName) return FRE_INVALID_ARGUMENT;
    if (v->type == NCFRE_BYTES) {
        if (strcmp((const char *)methodName, "clear") == 0) {
            v->length = 0;
            v->u = 0;
            return FRE_OK;
        }
        if (strcmp((const char *)methodName, "writeBytes") == 0 && argc >= 1) {
            BhFreValue *src = (BhFreValue *)argv[0];
            uint32_t off = 0, len = 0;
            if (!src || src->type != NCFRE_BYTES) return FRE_TYPE_MISMATCH;
            if (argc >= 2) FREGetObjectAsUint32(argv[1], &off);
            if (argc >= 3) FREGetObjectAsUint32(argv[2], &len);
            if (off > src->length) return FRE_INVALID_ARGUMENT;
            if (len == 0 || len > src->length - off) len = src->length - off;
            if (len > UINT32_MAX - v->u) return FRE_INSUFFICIENT_MEMORY;
            FREResult r = ensure_byte_capacity(v, v->u + len);
            if (r != FRE_OK) return r;
            if (len > 0) memcpy((uint8_t *)v->s + v->u, src->s + off, len);
            v->u += len;
            if (v->u > v->length) v->length = v->u;
            return FRE_OK;
        }
    }
    return FRE_NO_SUCH_NAME;
}

DOPAMINE_EXPORT FREResult FREGetContextNativeData(FREContext ctx, void **nativeData) {
    (void)ctx;
    if (nativeData) *nativeData = NULL;
    return FRE_OK;
}

DOPAMINE_EXPORT FREResult FRESetContextNativeData(FREContext ctx, void *nativeData) {
    (void)ctx;
    (void)nativeData;
    return FRE_OK;
}

DOPAMINE_EXPORT FREResult FREGetContextActionScriptData(FREContext ctx, FREObject *actionScriptData) {
    (void)ctx;
    if (actionScriptData) *actionScriptData = NULL;
    return FRE_OK;
}

DOPAMINE_EXPORT FREResult FRESetContextActionScriptData(FREContext ctx, FREObject actionScriptData) {
    (void)ctx;
    (void)actionScriptData;
    return FRE_OK;
}

DOPAMINE_EXPORT FREResult FREAcquireBitmapData2(FREObject object, FREBitmapData2 *descriptorToSet) {
    (void)object;
    if (descriptorToSet) memset(descriptorToSet, 0, sizeof(*descriptorToSet));
    return FRE_INVALID_OBJECT;
}

DOPAMINE_EXPORT FREResult FREReleaseBitmapData(FREObject object) {
    (void)object;
    return FRE_OK;
}

DOPAMINE_EXPORT FREResult FREInvalidateBitmapDataRect(FREObject object, uint32_t x, uint32_t y, uint32_t w, uint32_t h) {
    (void)object; (void)x; (void)y; (void)w; (void)h;
    return FRE_OK;
}
