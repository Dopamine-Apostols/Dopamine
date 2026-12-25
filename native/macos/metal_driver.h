#ifndef DOPAMINE_METAL_DRIVER_H
#define DOPAMINE_METAL_DRIVER_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/*
 * Pixel format IDs shared between Haxe MetalDriver.hx and native/macos/metal_driver.m.
 */
enum DopamineMetalPixelFormat {
    DMTL_FMT_RGBA8       = 0,
    DMTL_FMT_BGRA8       = 1,
    DMTL_FMT_SRGB_ALPHA  = 2,
    DMTL_FMT_R8          = 3,
    DMTL_FMT_RG8         = 4,
    DMTL_FMT_R16F        = 5,
    DMTL_FMT_RG16F       = 6,
    DMTL_FMT_RGBA16F     = 7,
    DMTL_FMT_R32F        = 8,
    DMTL_FMT_RG32F       = 9,
    DMTL_FMT_RGBA32F     = 10,
    DMTL_FMT_R16U        = 11,
    DMTL_FMT_RG16U       = 12,
    DMTL_FMT_RGBA16U     = 13,
    DMTL_FMT_RGB10A2     = 14,
    DMTL_FMT_RG11B10F    = 15,
    DMTL_FMT_BC1         = 16,
    DMTL_FMT_BC2         = 17,
    DMTL_FMT_BC3         = 18,
    DMTL_FMT_BC4         = 19,
    DMTL_FMT_BC5         = 20,
    DMTL_FMT_BC6H        = 21,
    DMTL_FMT_BC7         = 22,
    DMTL_FMT_ABGR4       = 26,
    DMTL_FMT_DEPTH16     = 30,
    DMTL_FMT_DEPTH32F    = 31,
    DMTL_FMT_DEPTH32F_S8 = 32
};

/*
 * Runs an offscreen native Metal self-test (device init, MSL compilation,
 * texture upload, render pass draw, stencil write/test, dynamic buffer
 * versioning, and pixel readback).
 * Returns:
 *   0  -> all checks passed
 *   1  -> no Metal device available (e.g. headless/sandboxed environment)
 *  <0  -> test failure code
 */
int dopamine_metal_self_test(void);

#ifdef __cplusplus
}
#endif

#endif /* DOPAMINE_METAL_DRIVER_H */
