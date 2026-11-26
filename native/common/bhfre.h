#ifndef DOPAMINE_BHFRE_H
#define DOPAMINE_BHFRE_H

#include <stdint.h>

typedef void *FREContext;
typedef void *FREObject;

typedef enum {
    FRE_OK = 0,
    FRE_NO_SUCH_NAME = 1,
    FRE_INVALID_OBJECT = 2,
    FRE_TYPE_MISMATCH = 3,
    FRE_ACTIONSCRIPT_ERROR = 4,
    FRE_INVALID_ARGUMENT = 5,
    FRE_READ_ONLY = 6,
    FRE_WRONG_THREAD = 7,
    FRE_ILLEGAL_STATE = 8,
    FRE_INSUFFICIENT_MEMORY = 9,
    FREResult_ENUMPADDING = 0xfffff
} FREResult;

typedef enum {
    FRE_TYPE_OBJECT = 0,
    FRE_TYPE_NUMBER = 1,
    FRE_TYPE_STRING = 2,
    FRE_TYPE_BYTEARRAY = 3,
    FRE_TYPE_ARRAY = 4,
    FRE_TYPE_VECTOR = 5,
    FRE_TYPE_BITMAPDATA = 6,
    FRE_TYPE_BOOLEAN = 7,
    FRE_TYPE_NULL = 8
} FREObjectType;

typedef struct {
    uint32_t length;
    uint8_t *bytes;
} FREByteArray;

typedef struct {
    uint32_t width;
    uint32_t height;
    uint32_t hasAlpha;
    uint32_t isPremultiplied;
    uint32_t lineStride32;
    uint32_t isInvertedY;
    uint32_t *bits32;
} FREBitmapData2;

#if defined(__WINE__) && defined(__x86_64__)
#define DOPAMINE_FRE_CALL __attribute__((ms_abi))
#define DOPAMINE_EXPORT __attribute__((visibility("default"), ms_abi))
#elif defined(__WINE__)
#define DOPAMINE_FRE_CALL
#define DOPAMINE_EXPORT __attribute__((visibility("default")))
#elif defined(_WIN32)
#define DOPAMINE_FRE_CALL
#define DOPAMINE_EXPORT __declspec(dllexport)
#else
#define DOPAMINE_FRE_CALL
#define DOPAMINE_EXPORT __attribute__((visibility("default")))
#endif

typedef FREObject (DOPAMINE_FRE_CALL *FREFunction)(FREContext ctx, void *functionData, uint32_t argc, FREObject argv[]);

typedef struct {
    const uint8_t *name;
    void *functionData;
    FREFunction function;
} FRENamedFunction;

typedef void (DOPAMINE_FRE_CALL *FREContextInitializer)(void *extData, const uint8_t *ctxType, FREContext ctx,
                                                        uint32_t *numFunctionsToSet, const FRENamedFunction **functionsToSet);
typedef void (DOPAMINE_FRE_CALL *FREContextFinalizer)(FREContext ctx);
typedef void (DOPAMINE_FRE_CALL *FREInitializer)(void **extDataToSet, FREContextInitializer *ctxInitializerToSet,
                                                 FREContextFinalizer *ctxFinalizerToSet);
typedef void (DOPAMINE_FRE_CALL *FREFinalizer)(void *extData);

enum {
    BHFRE_UINT = 0,
    BHFRE_DOUBLE = 1,
    BHFRE_STRING = 2,
    BHFRE_ARRAY = 3,
    BHFRE_NULL = 4,
    NCFRE_BOOL = 5,
    NCFRE_INT = 6,
    NCFRE_BYTES = 7
};

typedef struct BhFreValue {
    int type;
    uint32_t u;
    double d;
    const uint8_t *s;
    uint32_t length;
    struct BhFreValue **items;
} BhFreValue;

#if defined(__STDC_VERSION__) && __STDC_VERSION__ >= 201112L
_Static_assert(sizeof(FREResult) == 4, "FREResult must match Adobe AIR 32-bit enum ABI");
_Static_assert(sizeof(FREBitmapData2) == 24 + sizeof(uint32_t *), "FREBitmapData2 layout mismatch");
#endif

#ifdef __cplusplus
extern "C" {
#endif

DOPAMINE_EXPORT void ncfre_reset(void);
DOPAMINE_EXPORT int ncfre_pop_event(void **ctx, char **code, char **level);
DOPAMINE_EXPORT void ncfre_free(void *p);

#ifdef __cplusplus
}
#endif

#endif
