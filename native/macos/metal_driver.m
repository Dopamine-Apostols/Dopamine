/*
 * DopamineBH Native Apple Metal Graphics Driver (macOS / Apple Silicon)
 *
 * Implements a zero-translation-layer Metal 2.4+ backend behind Heaps'
 * h3d.impl.Driver interface:
 *   - Direct MTLDevice + CAMetalLayer via SDL_Metal_CreateView / SDL_Metal_GetLayer
 *   - Triple-buffered presentation with configurable displaySyncEnabled (vsync)
 *   - Lazy render pass coalescing with TBDR-friendly MTLLoadActionClear
 *   - Partial clear support (e.g. stencil-only clear preserving color target)
 *   - Race-free dynamic buffer versioning (orphan + serial-tracked reuse pool)
 *   - Hazard-free in-flight texture uploads via MTLBlitCommandEncoder staging
 *   - Direct unified-memory readback (capturePixels) without staging textures
 *   - Native Apple Silicon Depth32Float_Stencil8 for Depth24Stencil8 targets
 *   - Cached MTLRenderPipelineState, MTLDepthStencilState, and MTLSamplerState
 */
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#import <QuartzCore/CAMetalLayer.h>
#import <TargetConditionals.h>

#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include <stdatomic.h>
#include <mach/mach.h>

#include "metal_driver.h"

#ifdef DOPAMINE_HL_NATIVE
#define HL_NAME(n) dopamine_metal_##n
#include <hl.h>
#include <SDL2/SDL.h>
#include <SDL2/SDL_metal.h>
#endif

/* ========================================================================= */
/* Constants & Limits                                                        */
/* ========================================================================= */

/* 2 in-flight frames caps CPU->GPU queue latency to 1 frame ahead without starving Apple Silicon. */
#define DMTL_MAX_IN_FLIGHT     2
#define DMTL_MAX_TARGETS       8
#define DMTL_MAX_VBUFFERS      8
#define DMTL_MAX_VATTRIBS      16
#define DMTL_MAX_TEX_SLOTS     32
#define DMTL_MAX_UBO_SLOTS     8
#define DMTL_INLINE_BYTES_MAX  4096
#define DMTL_UBO_BASE_SLOT     10   /* buffer(0..7)=VB, buffer(8)=globals, buffer(9)=params, buffer(10+)=UBO/SSBO */
#define DMTL_RING_CAPACITY     (4u * 1024u * 1024u)
#define DMTL_RING_MAX_ALLOC    (512u * 1024u)

#define DMTL_CLEAR_COLOR       1
#define DMTL_CLEAR_DEPTH       2
#define DMTL_CLEAR_STENCIL     4

/* ========================================================================= */
/* Resource Wrapper Types                                                    */
/* ========================================================================= */

typedef struct {
    id<MTLBuffer> buf;
    id<MTLBuffer> active_buf;
    uint32_t active_offset;
    uint32_t valid_len;
    uint32_t size;
    uint32_t flags; /* bit 0: dynamic, bit 1: index */
    uint64_t last_used_serial;
    int alive;
} DmtlBuffer;

typedef struct {
    id<MTLBuffer> buf;
    uint32_t size;
    uint64_t retire_serial;
} DmtlRetiredBuf;

typedef struct {
    id<MTLTexture> tex;
    MTLPixelFormat mtl_fmt;
    int fmt_id;
    int width;
    int height;
    int layers;
    int mip_levels;
    int is_depth;
    int has_stencil;
    int is_cube;
    int is_array;
    int is_3d;
    int is_compressed;
    int is_target;
    int is_private;
    uint64_t last_used_serial;
    int alive;
} DmtlTexture;

typedef struct {
    id<MTLFunction> vert_fn;
    id<MTLFunction> frag_fn;
    int alive;
} DmtlShader;

typedef struct {
    uint8_t attr_index;
    uint8_t buf_index;
    uint8_t fmt_code;   /* 1=F1,2=F2,3=F3,4=F4, 5=H2,6=H4, 7=U8N4,8=S8N4, 9=H1, 10=U8N1..3 */
    uint8_t pad;
    uint16_t offset;
    uint16_t stride;
    uint8_t step_rate;  /* 0=perVertex, >0=perInstance(step_rate) */
    uint8_t pad2[3];
} DmtlAttrDesc;

typedef struct {
    int num_attrs;
    DmtlAttrDesc attrs[DMTL_MAX_VATTRIBS];
    int num_bufs;
    uint16_t buf_strides[DMTL_MAX_VBUFFERS];
    uint8_t  buf_step_rate[DMTL_MAX_VBUFFERS];
} DmtlVertexLayout;

typedef struct {
    int shader_id;
    uint32_t blend_bits;      /* blendSrc/Dst/AlphaSrc/AlphaDst/Op/AlphaOp */
    uint32_t color_mask;      /* 4 bits per RT */
    uint8_t  num_targets;
    uint16_t color_fmts[DMTL_MAX_TARGETS];
    uint16_t depth_fmt;
    uint16_t stencil_fmt;
    DmtlVertexLayout vlayout;
} DmtlPsoKey;

typedef struct {
    DmtlPsoKey key;
    uint64_t hash;
    id<MTLRenderPipelineState> pso;
} DmtlPsoEntry;

typedef struct {
    uint8_t  depth_write;
    uint8_t  depth_cmp;
    uint8_t  stencil_en;
    uint8_t  read_mask;
    uint8_t  write_mask;
    uint32_t stencil_op_bits;
} DmtlDssKey;

typedef struct {
    DmtlDssKey key;
    id<MTLDepthStencilState> dss;
} DmtlDssEntry;

typedef struct {
    id<MTLRenderPipelineState> pso;
    id<MTLDepthStencilState> dss;
    uint32_t stencil_ref;
    int winding;
    int fill_mode;
    int cull_mode;
    int depth_clip;
    float depth_bias;
    float depth_slope_bias;
    int raster_valid;
    id<MTLBuffer> vb_buf[DMTL_MAX_VBUFFERS];
    uint32_t vb_off[DMTL_MAX_VBUFFERS];
    id<MTLBuffer> v_ubo[DMTL_MAX_UBO_SLOTS];
    uint32_t v_ubo_off[DMTL_MAX_UBO_SLOTS];
    id<MTLBuffer> f_ubo[DMTL_MAX_UBO_SLOTS];
    uint32_t f_ubo_off[DMTL_MAX_UBO_SLOTS];
    id<MTLTexture> v_tex[DMTL_MAX_TEX_SLOTS];
    int v_samp[DMTL_MAX_TEX_SLOTS];
    id<MTLTexture> f_tex[DMTL_MAX_TEX_SLOTS];
    int f_samp[DMTL_MAX_TEX_SLOTS];
    int dirty_v_globals;
    int dirty_v_params;
    int dirty_f_globals;
    int dirty_f_params;
} DmtlEncShadow;

/* ========================================================================= */
/* Global Driver State                                                       */
/* ========================================================================= */

typedef struct {
    int initialized;
    int disposed;
    int is_apple_gpu;
    id<MTLDevice> device;
    id<MTLCommandQueue> queue;
#ifdef DOPAMINE_HL_NATIVE
    SDL_Window *sdl_win;
    SDL_MetalView metal_view;
#endif
    CAMetalLayer *layer;
    char device_name[256];

    int width;
    int height;
    int vsync;

    /* Deferred offscreen Private backbuffer + lazy depth/stencil */
    id<MTLTexture> bb_color;
    int bb_color_w;
    int bb_color_h;
    int bb_has_drawn;
    int bb_needs_depth;
    int bb_pending_clear_mask;
    float bb_clear_r, bb_clear_g, bb_clear_b, bb_clear_a;
    double bb_clear_depth;
    uint32_t bb_clear_stencil;
    id<MTLRenderPipelineState> present_pso;

    /* Default backbuffer depth+stencil (lazy-allocated only when actually used) */
    id<MTLTexture> default_depth;
    int default_depth_w;
    int default_depth_h;
    int default_depth_memoryless;
    int default_depth_cleared;

    /* Frame / command buffer lifecycle */
    dispatch_semaphore_t in_flight_sem;
    int sem_acquired;
    uint64_t next_serial;
    _Atomic uint64_t completed_serial;

    id<MTLCommandBuffer> cmd_buf;
    id<MTLRenderCommandEncoder> encoder;
    id<CAMetalDrawable> drawable;

    /* Active render pass attachment metadata (authoritative for PSO/DSS) */
    int pass_num_targets;
    uint16_t pass_color_fmts[DMTL_MAX_TARGETS];
    uint16_t pass_depth_fmt;
    uint16_t pass_stencil_fmt;
    int pass_has_depth;
    int pass_has_stencil;

    /* Encoder state shadow (reset on each render pass open) */
    DmtlEncShadow enc;

    /* Active render target state */
    int is_backbuffer;
    int cur_target_count;
    int cur_target_ids[DMTL_MAX_TARGETS];
    int cur_target_layer;
    int cur_target_mip;
    int cur_depth_id;
    int cur_depth_binding; /* 0=ReadWrite, 1=ReadOnly, 2=DepthOnly, 3=NotBound */
    int cur_rt_w;
    int cur_rt_h;

    /* Pending clears (applied via MTLLoadActionClear when opening encoder) */
    int pending_clear_mask;
    float clear_r, clear_g, clear_b, clear_a;
    double clear_depth;
    uint32_t clear_stencil;

    /* Viewport & Scissor */
    int scissor_enabled;
    int scissor_x, scissor_y, scissor_w, scissor_h;

    /* Pipeline & Rasterizer state */
    int cur_shader_id;
    uint32_t cur_blend_bits;
    uint32_t cur_color_mask;
    int cur_cull_mode;      /* 0=None, 1=Back, 2=Front, 3=Both */
    int cur_wireframe;
    int cur_right_handed;
    int cur_depth_write;
    int cur_depth_cmp;
    int cur_stencil_en;
    uint32_t cur_stencil_op_bits;
    uint8_t cur_stencil_read_mask;
    uint8_t cur_stencil_write_mask;
    uint32_t cur_stencil_ref;

    /* PSO fast-path dirty bit + MRU cache */
    int pso_dirty;
    id<MTLRenderPipelineState> last_pso;
    int dss_dirty;
    id<MTLDepthStencilState> last_dss;

    /* Bound vertex layout & buffers */
    DmtlVertexLayout cur_vlayout;
    int cur_vb_ids[DMTL_MAX_VBUFFERS];
    int cur_vb_count;

    /* Uniforms (copied into CPU staging & uploaded via setVertexBytes/setFragmentBytes or transient MTLBuffer) */
    uint8_t *v_globals; uint32_t v_globals_len; uint32_t v_globals_cap;
    uint8_t *v_params;  uint32_t v_params_len;  uint32_t v_params_cap;
    uint8_t *f_globals; uint32_t f_globals_len; uint32_t f_globals_cap;
    uint8_t *f_params;  uint32_t f_params_len;  uint32_t f_params_cap;

    /* Bound textures & samplers */
    int v_tex_ids[DMTL_MAX_TEX_SLOTS];
    int v_samp_keys[DMTL_MAX_TEX_SLOTS];
    int v_tex_count;
    int f_tex_ids[DMTL_MAX_TEX_SLOTS];
    int f_samp_keys[DMTL_MAX_TEX_SLOTS];
    int f_tex_count;

    /* Bound UBO/SSBO buffers */
    int v_ubo_ids[DMTL_MAX_UBO_SLOTS];
    int v_ubo_count;
    int f_ubo_ids[DMTL_MAX_UBO_SLOTS];
    int f_ubo_count;

    /* Depth bias / clamp */
    float depth_bias;
    float depth_slope_bias;
    int depth_clamp;

    /* Resource tables (1-based IDs) */
    DmtlBuffer *buffers;   int buffers_cap;
    DmtlTexture *textures; int textures_cap;
    DmtlShader *shaders;   int shaders_cap;

    /* Retired dynamic buffer recycle pool */
    DmtlRetiredBuf *retired;
    int retired_count;
    int retired_cap;

    /* Caches */
    id<MTLSamplerState> samplers[12];
    id<MTLDepthStencilState> no_depth_dss;
    DmtlPsoEntry *pso_cache; int pso_count; int pso_cap;
    int *pso_ht; int pso_ht_cap;
    DmtlDssEntry *dss_cache; int dss_count; int dss_cap;

    /* Disk-persisted MTLBinaryArchive (macOS 11+) */
    id binary_archive; /* id<MTLBinaryArchive> stored untyped for macOS 10.15 header compat */
    char archive_path[1024];
    int archive_dirty;
    int archive_hits;
    int archive_compiled;

    /* Last error message (UTF-8) */
    char last_error[2048];
} DmtlState;

static DmtlState G = {0};
static char g_pending_archive_path[1024] = {0};

static MTLRenderPipelineDescriptor *dmtl_build_pso_descriptor(const DmtlPsoKey *key);

static void dmtl_open_binary_archive(const char *path) {
    if (!path || !path[0]) return;
    if (path != g_pending_archive_path) {
        snprintf(g_pending_archive_path, sizeof(g_pending_archive_path), "%s", path);
    }
    if (!G.initialized || !G.device) return;
    if (@available(macOS 11.0, *)) {
        @autoreleasepool {
            if (path != G.archive_path) {
                snprintf(G.archive_path, sizeof(G.archive_path), "%s", path);
            }
            NSURL *url = [NSURL fileURLWithPath:[NSString stringWithUTF8String:path]];
            MTLBinaryArchiveDescriptor *adesc = [MTLBinaryArchiveDescriptor new];
            NSError *err = nil;
            id<MTLBinaryArchive> arch = nil;
            if ([[NSFileManager defaultManager] fileExistsAtPath:url.path]) {
                adesc.url = url;
                arch = [G.device newBinaryArchiveWithDescriptor:adesc error:&err];
            }
            if (!arch) {
                adesc.url = nil;
                err = nil;
                arch = [G.device newBinaryArchiveWithDescriptor:adesc error:&err];
            }
            G.binary_archive = arch;
            G.archive_dirty = 0;
        }
    }
}

static void dmtl_flush_binary_archive(void) {
    if (!G.initialized || !G.binary_archive || !G.archive_dirty || !G.archive_path[0]) return;
    if (@available(macOS 11.0, *)) {
        @autoreleasepool {
            id<MTLBinaryArchive> arch = (id<MTLBinaryArchive>)G.binary_archive;
            char tmp_path[1040];
            snprintf(tmp_path, sizeof(tmp_path), "%s.tmp", G.archive_path);
            NSURL *tmpUrl = [NSURL fileURLWithPath:[NSString stringWithUTF8String:tmp_path]];
            NSError *err = nil;
            BOOL ok = [arch serializeToURL:tmpUrl error:&err];
            if (!ok) {
                /* Incremental re-serialization of URL-loaded archives can fail in Apple gpuarchiver
                 * and drop prior entries; rebuild a clean archive from all live cached PSOs. */
                remove(tmp_path);
                MTLBinaryArchiveDescriptor *adesc = [MTLBinaryArchiveDescriptor new];
                NSError *ferr = nil;
                id<MTLBinaryArchive> fresh = [G.device newBinaryArchiveWithDescriptor:adesc error:&ferr];
                if (fresh) {
                    int added = 0;
                    for (int i = 0; i < G.pso_count; i++) {
                        MTLRenderPipelineDescriptor *pdesc = dmtl_build_pso_descriptor(&G.pso_cache[i].key);
                        if (!pdesc) continue;
                        NSError *aerr = nil;
                        if ([fresh addRenderPipelineFunctionsWithDescriptor:pdesc error:&aerr]) added++;
                    }
                    if (added > 0) {
                        ferr = nil;
                        ok = [fresh serializeToURL:tmpUrl error:&ferr];
                        if (ok) G.binary_archive = fresh;
                    }
                }
            }
            if (ok) {
                if (rename(tmp_path, G.archive_path) != 0) remove(tmp_path);
            } else {
                remove(tmp_path);
                G.binary_archive = nil;
            }
            G.archive_dirty = 0;
        }
    }
}

/* ========================================================================= */
/* Helpers: Format & Enum Mapping                                            */
/* ========================================================================= */

static MTLPixelFormat dmtl_to_mtl_format(int fmt_id) {
    switch (fmt_id) {
        case DMTL_FMT_RGBA8:       return MTLPixelFormatRGBA8Unorm;
        case DMTL_FMT_BGRA8:       return MTLPixelFormatBGRA8Unorm;
        case DMTL_FMT_SRGB_ALPHA:  return MTLPixelFormatRGBA8Unorm_sRGB;
        case DMTL_FMT_R8:          return MTLPixelFormatR8Unorm;
        case DMTL_FMT_RG8:         return MTLPixelFormatRG8Unorm;
        case DMTL_FMT_R16F:        return MTLPixelFormatR16Float;
        case DMTL_FMT_RG16F:       return MTLPixelFormatRG16Float;
        case DMTL_FMT_RGBA16F:     return MTLPixelFormatRGBA16Float;
        case DMTL_FMT_R32F:        return MTLPixelFormatR32Float;
        case DMTL_FMT_RG32F:       return MTLPixelFormatRG32Float;
        case DMTL_FMT_RGBA32F:     return MTLPixelFormatRGBA32Float;
        case DMTL_FMT_R16U:        return MTLPixelFormatR16Unorm;
        case DMTL_FMT_RG16U:       return MTLPixelFormatRG16Unorm;
        case DMTL_FMT_RGBA16U:     return MTLPixelFormatRGBA16Unorm;
        case DMTL_FMT_RGB10A2:     return MTLPixelFormatRGB10A2Unorm;
        case DMTL_FMT_RG11B10F:    return MTLPixelFormatRG11B10Float;
        case DMTL_FMT_BC1:         return MTLPixelFormatBC1_RGBA;
        case DMTL_FMT_BC2:         return MTLPixelFormatBC2_RGBA;
        case DMTL_FMT_BC3:         return MTLPixelFormatBC3_RGBA;
        case DMTL_FMT_BC4:         return MTLPixelFormatBC4_RUnorm;
        case DMTL_FMT_BC5:         return MTLPixelFormatBC5_RGUnorm;
        case DMTL_FMT_BC6H:        return MTLPixelFormatBC6H_RGBUfloat;
        case DMTL_FMT_BC7:         return MTLPixelFormatBC7_RGBAUnorm;
        case DMTL_FMT_ABGR4:       return G.is_apple_gpu ? MTLPixelFormatABGR4Unorm : MTLPixelFormatRGBA8Unorm;
        case DMTL_FMT_DEPTH16:     return MTLPixelFormatDepth16Unorm;
        case DMTL_FMT_DEPTH32F:    return MTLPixelFormatDepth32Float;
        case DMTL_FMT_DEPTH32F_S8: return MTLPixelFormatDepth32Float_Stencil8;
        default:                   return MTLPixelFormatRGBA8Unorm;
    }
}

static int dmtl_format_is_compressed(int fmt_id) {
    return fmt_id >= DMTL_FMT_BC1 && fmt_id <= DMTL_FMT_BC7;
}

static int dmtl_format_bpp(int fmt_id) {
    switch (fmt_id) {
        case DMTL_FMT_R8:          return 1;
        case DMTL_FMT_RG8:
        case DMTL_FMT_R16F:
        case DMTL_FMT_R16U:
        case DMTL_FMT_DEPTH16:     return 2;
        case DMTL_FMT_ABGR4:       return G.is_apple_gpu ? 2 : 4;
        case DMTL_FMT_RGBA8:
        case DMTL_FMT_BGRA8:
        case DMTL_FMT_SRGB_ALPHA:
        case DMTL_FMT_RG16F:
        case DMTL_FMT_RG16U:
        case DMTL_FMT_R32F:
        case DMTL_FMT_RGB10A2:
        case DMTL_FMT_RG11B10F:
        case DMTL_FMT_DEPTH32F:    return 4;
        case DMTL_FMT_RGBA16F:
        case DMTL_FMT_RGBA16U:
        case DMTL_FMT_RG32F:
        case DMTL_FMT_DEPTH32F_S8: return 8;
        case DMTL_FMT_RGBA32F:     return 16;
        default:                   return 4;
    }
}

static MTLBlendFactor dmtl_blend_factor(int idx, int is_alpha) {
    switch (idx) {
        case 0:  return MTLBlendFactorOne;
        case 1:  return MTLBlendFactorZero;
        case 2:  return MTLBlendFactorSourceAlpha;
        case 3:  return is_alpha ? MTLBlendFactorSourceAlpha : MTLBlendFactorSourceColor;
        case 4:  return MTLBlendFactorDestinationAlpha;
        case 5:  return is_alpha ? MTLBlendFactorDestinationAlpha : MTLBlendFactorDestinationColor;
        case 6:  return MTLBlendFactorOneMinusSourceAlpha;
        case 7:  return is_alpha ? MTLBlendFactorOneMinusSourceAlpha : MTLBlendFactorOneMinusSourceColor;
        case 8:  return MTLBlendFactorOneMinusDestinationAlpha;
        case 9:  return is_alpha ? MTLBlendFactorOneMinusDestinationAlpha : MTLBlendFactorOneMinusDestinationColor;
        case 10: return MTLBlendFactorBlendColor;
        case 11: return MTLBlendFactorBlendAlpha;
        case 12: return MTLBlendFactorOneMinusBlendColor;
        case 13: return MTLBlendFactorOneMinusBlendAlpha;
        case 14: return MTLBlendFactorSourceAlphaSaturated;
        default: return MTLBlendFactorOne;
    }
}

static MTLBlendOperation dmtl_blend_op(int idx) {
    switch (idx) {
        case 0:  return MTLBlendOperationAdd;
        case 1:  return MTLBlendOperationSubtract;
        case 2:  return MTLBlendOperationReverseSubtract;
        case 3:  return MTLBlendOperationMin;
        case 4:  return MTLBlendOperationMax;
        default: return MTLBlendOperationAdd;
    }
}

static MTLCompareFunction dmtl_compare(int idx) {
    switch (idx) {
        case 0:  return MTLCompareFunctionAlways;
        case 1:  return MTLCompareFunctionNever;
        case 2:  return MTLCompareFunctionEqual;
        case 3:  return MTLCompareFunctionNotEqual;
        case 4:  return MTLCompareFunctionGreater;
        case 5:  return MTLCompareFunctionGreaterEqual;
        case 6:  return MTLCompareFunctionLess;
        case 7:  return MTLCompareFunctionLessEqual;
        default: return MTLCompareFunctionAlways;
    }
}

static MTLStencilOperation dmtl_stencil_op(int idx) {
    switch (idx) {
        case 0:  return MTLStencilOperationKeep;
        case 1:  return MTLStencilOperationZero;
        case 2:  return MTLStencilOperationReplace;
        case 3:  return MTLStencilOperationIncrementClamp;
        case 4:  return MTLStencilOperationIncrementWrap;
        case 5:  return MTLStencilOperationDecrementClamp;
        case 6:  return MTLStencilOperationDecrementWrap;
        case 7:  return MTLStencilOperationInvert;
        default: return MTLStencilOperationKeep;
    }
}

static MTLVertexFormat dmtl_vertex_format(int code) {
    switch (code) {
        case 1:  return MTLVertexFormatFloat;
        case 2:  return MTLVertexFormatFloat2;
        case 3:  return MTLVertexFormatFloat3;
        case 4:  return MTLVertexFormatFloat4;
        case 5:  return MTLVertexFormatHalf2;
        case 6:  return MTLVertexFormatHalf4;
        case 7:  return MTLVertexFormatUChar4Normalized;
        case 8:  return MTLVertexFormatChar4Normalized;
        case 9:  return MTLVertexFormatHalf;
        case 10: return MTLVertexFormatUCharNormalized;
        case 11: return MTLVertexFormatUChar2Normalized;
        case 12: return MTLVertexFormatUChar3Normalized;
        case 13: return MTLVertexFormatCharNormalized;
        case 14: return MTLVertexFormatChar2Normalized;
        case 15: return MTLVertexFormatChar3Normalized;
        case 16: return MTLVertexFormatHalf3;
        default: return MTLVertexFormatFloat4;
    }
}

static uint64_t dmtl_fnv1a(const void *data, size_t len) {
    const uint8_t *p = (const uint8_t *)data;
    uint64_t h = 14695981039346656037ULL;
    for (size_t i = 0; i < len; i++) {
        h ^= p[i];
        h *= 1099511628211ULL;
    }
    return h;
}

static void dmtl_set_error(const char *msg) {
    if (!msg) msg = "unknown error";
    snprintf(G.last_error, sizeof(G.last_error), "%s", msg);
}

/* ========================================================================= */
/* Dynamic Buffer Pool & Retired Resource Recycling                          */
/* ========================================================================= */

static void dmtl_retire_buffer(id<MTLBuffer> buf, uint32_t size, uint64_t serial) {
    if (!buf) return;
    if (G.retired_count >= G.retired_cap) {
        int ncap = G.retired_cap ? G.retired_cap * 2 : 64;
        DmtlRetiredBuf *n = (DmtlRetiredBuf *)calloc((size_t)ncap, sizeof(DmtlRetiredBuf));
        if (G.retired) {
            for (int i = 0; i < G.retired_count; i++) {
                n[i] = G.retired[i];
                G.retired[i].buf = nil;
            }
            free(G.retired);
        }
        G.retired = n;
        G.retired_cap = ncap;
    }
    G.retired[G.retired_count].buf = buf;
    G.retired[G.retired_count].size = size;
    G.retired[G.retired_count].retire_serial = serial;
    G.retired_count++;
}

static id<MTLBuffer> dmtl_acquire_mtl_buffer(uint32_t size) NS_RETURNS_RETAINED;
static id<MTLBuffer> dmtl_acquire_mtl_buffer(uint32_t size) {
    if (size == 0) size = 16;
    uint64_t done = atomic_load_explicit(&G.completed_serial, memory_order_acquire);
    int best = -1;
    uint32_t best_sz = 0xFFFFFFFFu;
    for (int i = 0; i < G.retired_count; i++) {
        if (G.retired[i].retire_serial <= done &&
            G.retired[i].size >= size &&
            G.retired[i].size <= size * 2 &&
            G.retired[i].size < best_sz) {
            best = i;
            best_sz = G.retired[i].size;
        }
    }
    if (best >= 0) {
        id<MTLBuffer> reuse = G.retired[best].buf;
        G.retired[best].buf = nil;
        if (best < G.retired_count - 1) {
            G.retired[best] = G.retired[G.retired_count - 1];
            G.retired[G.retired_count - 1].buf = nil;
        }
        G.retired_count--;
        return reuse;
    }
    return [G.device newBufferWithLength:size options:MTLResourceStorageModeShared];
}

static void dmtl_prune_retired(void) {
    uint64_t done = atomic_load_explicit(&G.completed_serial, memory_order_acquire);
    int keep = 0;
    int keep_done = 0;
    uint64_t keep_bytes = 0;
    const int max_keep = 48;
    const uint64_t max_keep_bytes = 32ULL * 1024ULL * 1024ULL;
    for (int i = 0; i < G.retired_count; i++) {
        int is_done = (G.retired[i].retire_serial <= done);
        if (is_done && (keep_done >= max_keep || keep_bytes + G.retired[i].size > max_keep_bytes)) {
            G.retired[i].buf = nil;
        } else {
            if (is_done) {
                keep_done++;
                keep_bytes += G.retired[i].size;
            }
            if (keep != i) {
                G.retired[keep] = G.retired[i];
                G.retired[i].buf = nil;
            }
            keep++;
        }
    }
    G.retired_count = keep;
}

/* ========================================================================= */
/* Command Buffer & Render Pass Management                                   */
/* ========================================================================= */

static void dmtl_reset_enc_shadow(void) {
    G.enc.pso = nil;
    G.enc.dss = nil;
    G.enc.stencil_ref = 0xFFFFFFFFu;
    G.enc.raster_valid = 0;
    for (int i = 0; i < DMTL_MAX_VBUFFERS; i++) { G.enc.vb_buf[i] = nil; G.enc.vb_off[i] = 0xFFFFFFFFu; }
    for (int i = 0; i < DMTL_MAX_UBO_SLOTS; i++) {
        G.enc.v_ubo[i] = nil; G.enc.v_ubo_off[i] = 0xFFFFFFFFu;
        G.enc.f_ubo[i] = nil; G.enc.f_ubo_off[i] = 0xFFFFFFFFu;
    }
    for (int i = 0; i < DMTL_MAX_TEX_SLOTS; i++) {
        G.enc.v_tex[i] = nil; G.enc.v_samp[i] = -1;
        G.enc.f_tex[i] = nil; G.enc.f_samp[i] = -1;
    }
    G.enc.dirty_v_globals = 1;
    G.enc.dirty_v_params  = 1;
    G.enc.dirty_f_globals = 1;
    G.enc.dirty_f_params  = 1;
}

static void dmtl_ensure_bb_color(int w, int h) {
    if (w < 1) w = 1;
    if (h < 1) h = 1;
    if (G.bb_color && G.bb_color_w == w && G.bb_color_h == h) return;
    @autoreleasepool {
        MTLTextureDescriptor *desc = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatBGRA8Unorm
                                                                                        width:(NSUInteger)w
                                                                                       height:(NSUInteger)h
                                                                                    mipmapped:NO];
        desc.storageMode = MTLStorageModePrivate;
        desc.usage = MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead;
        G.bb_color = [G.device newTextureWithDescriptor:desc];
        G.bb_color_w = w;
        G.bb_color_h = h;
    }
}

static void dmtl_ensure_default_depth(int w, int h) {
    if (w < 1) w = 1;
    if (h < 1) h = 1;
    if (G.default_depth && G.default_depth_w == w && G.default_depth_h == h) return;
    @autoreleasepool {
        MTLTextureDescriptor *desc = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatDepth32Float_Stencil8
                                                                                        width:(NSUInteger)w
                                                                                       height:(NSUInteger)h
                                                                                    mipmapped:NO];
        /* Always Private so depth/stencil survives backbuffer render pass splits; lazy-allocated so 0 bytes if unused. */
        desc.storageMode = MTLStorageModePrivate;
        G.default_depth_memoryless = 0;
        desc.usage = MTLTextureUsageRenderTarget;
        G.default_depth = [G.device newTextureWithDescriptor:desc];
        G.default_depth_w = w;
        G.default_depth_h = h;
        G.default_depth_cleared = 0;
    }
}

static void dmtl_ensure_cmdbuf(void) {
    if (G.cmd_buf) return;
    @autoreleasepool {
        G.cmd_buf = [G.queue commandBuffer];
    }
}

static void dmtl_end_encoder(void) {
    if (G.encoder) {
        [G.encoder endEncoding];
        G.encoder = nil;
        dmtl_reset_enc_shadow();
    }
}

static void dmtl_promote_texture_rt(DmtlTexture *t) {
    if (!t || !t->tex || t->is_target || t->is_compressed || t->is_depth) return;
    @autoreleasepool {
        MTLTextureDescriptor *desc = [MTLTextureDescriptor new];
        desc.pixelFormat = t->mtl_fmt;
        desc.width = (NSUInteger)t->width;
        desc.height = (NSUInteger)t->height;
        desc.mipmapLevelCount = (NSUInteger)t->mip_levels;
        if (t->is_3d) { desc.textureType = MTLTextureType3D; desc.depth = (NSUInteger)t->layers; }
        else if (t->is_cube && t->is_array) { desc.textureType = MTLTextureTypeCubeArray; desc.arrayLength = (NSUInteger)(t->layers / 6 > 0 ? t->layers / 6 : 1); }
        else if (t->is_cube) { desc.textureType = MTLTextureTypeCube; }
        else if (t->is_array) { desc.textureType = MTLTextureType2DArray; desc.arrayLength = (NSUInteger)t->layers; }
        else { desc.textureType = MTLTextureType2D; }
        desc.storageMode = MTLStorageModePrivate;
        desc.usage = MTLTextureUsageShaderRead | MTLTextureUsageRenderTarget;
        id<MTLTexture> nt = [G.device newTextureWithDescriptor:desc];
        if (!nt) return;
        dmtl_end_encoder();
        dmtl_ensure_cmdbuf();
        if (G.cmd_buf) {
            id<MTLBlitCommandEncoder> blit = [G.cmd_buf blitCommandEncoder];
            [blit copyFromTexture:t->tex toTexture:nt];
            [blit endEncoding];
        }
        t->tex = nt;
        t->is_target = 1;
        t->is_private = 1;
    }
}

static void dmtl_prepare_dss(int has_depth_att, int has_stencil_att) {
    if (!has_depth_att && !has_stencil_att) {
        G.last_dss = G.no_depth_dss;
        return;
    }
    DmtlDssKey key;
    memset(&key, 0, sizeof(key));
    key.depth_write = has_depth_att ? (uint8_t)G.cur_depth_write : 0;
    key.depth_cmp   = has_depth_att ? (uint8_t)G.cur_depth_cmp   : 0; /* Always */
    key.stencil_en  = (has_stencil_att && G.cur_stencil_en) ? 1 : 0;
    if (key.stencil_en) {
        key.read_mask       = G.cur_stencil_read_mask;
        key.write_mask      = G.cur_stencil_write_mask;
        key.stencil_op_bits = G.cur_stencil_op_bits;
    }

    for (int i = 0; i < G.dss_count; i++) {
        if (memcmp(&G.dss_cache[i].key, &key, sizeof(key)) == 0) {
            G.last_dss = G.dss_cache[i].dss;
            return;
        }
    }

    @autoreleasepool {
        MTLDepthStencilDescriptor *desc = [MTLDepthStencilDescriptor new];
        desc.depthWriteEnabled = key.depth_write ? YES : NO;
        desc.depthCompareFunction = dmtl_compare(key.depth_cmp);
        if (key.stencil_en) {
            /*
             * Match Heaps Stencil.hx @:bits(opBits) packing order:
             *   frontTest(3), frontPass(3), frontSTfail(3), frontDPfail(3),
             *   backTest(3),  backPass(3),  backSTfail(3),  backDPfail(3)
             */
            uint32_t op = key.stencil_op_bits;
            MTLStencilDescriptor *front = [MTLStencilDescriptor new];
            front.stencilCompareFunction    = dmtl_compare((op >> 0) & 7);
            front.depthStencilPassOperation = dmtl_stencil_op((op >> 3) & 7);
            front.stencilFailureOperation   = dmtl_stencil_op((op >> 6) & 7);
            front.depthFailureOperation     = dmtl_stencil_op((op >> 9) & 7);
            front.readMask  = key.read_mask;
            front.writeMask = key.write_mask;
            desc.frontFaceStencil = front;

            MTLStencilDescriptor *back = [MTLStencilDescriptor new];
            back.stencilCompareFunction    = dmtl_compare((op >> 12) & 7);
            back.depthStencilPassOperation = dmtl_stencil_op((op >> 15) & 7);
            back.stencilFailureOperation   = dmtl_stencil_op((op >> 18) & 7);
            back.depthFailureOperation     = dmtl_stencil_op((op >> 21) & 7);
            back.readMask  = key.read_mask;
            back.writeMask = key.write_mask;
            desc.backFaceStencil = back;
        }

        id<MTLDepthStencilState> dss = [G.device newDepthStencilStateWithDescriptor:desc];
        if (G.dss_count >= G.dss_cap) {
            int ncap = G.dss_cap ? G.dss_cap * 2 : 32;
            DmtlDssEntry *n = (DmtlDssEntry *)calloc((size_t)ncap, sizeof(DmtlDssEntry));
            if (G.dss_cache) {
                for (int i = 0; i < G.dss_count; i++) {
                    n[i] = G.dss_cache[i];
                    G.dss_cache[i].dss = nil;
                }
                free(G.dss_cache);
            }
            G.dss_cache = n;
            G.dss_cap = ncap;
        }
        G.dss_cache[G.dss_count].key = key;
        G.dss_cache[G.dss_count].dss = dss;
        G.dss_count++;
        G.last_dss = dss;
    }
}

static int dmtl_ensure_sampler(int key) {
    if (key < 0 || key >= 12) key = 0;
    if (G.samplers[key]) return key;
    int wrap   = (key / 6) & 1;   /* 0=Clamp, 1=Repeat */
    int filter = (key / 3) & 1;   /* 0=Nearest, 1=Linear */
    int mip    = key % 3;         /* 0=None, 1=Nearest, 2=Linear */

    @autoreleasepool {
        MTLSamplerDescriptor *sd = [MTLSamplerDescriptor new];
        sd.minFilter = filter ? MTLSamplerMinMagFilterLinear : MTLSamplerMinMagFilterNearest;
        sd.magFilter = filter ? MTLSamplerMinMagFilterLinear : MTLSamplerMinMagFilterNearest;
        sd.mipFilter = (mip == 0) ? MTLSamplerMipFilterNotMipmapped
                     : (mip == 1) ? MTLSamplerMipFilterNearest
                                  : MTLSamplerMipFilterLinear;
        MTLSamplerAddressMode am = wrap ? MTLSamplerAddressModeRepeat : MTLSamplerAddressModeClampToEdge;
        sd.sAddressMode = am;
        sd.tAddressMode = am;
        sd.rAddressMode = am;
        sd.lodMinClamp = 0.0f;
        sd.lodMaxClamp = (mip == 0) ? 0.0f : FLT_MAX;
        G.samplers[key] = [G.device newSamplerStateWithDescriptor:sd];
    }
    return key;
}

static int dmtl_open_render_pass(void) {
    if (G.encoder) return 1;
    @autoreleasepool {
        dmtl_ensure_cmdbuf();
        if (!G.cmd_buf) return 0;

        MTLRenderPassDescriptor *rpd = [MTLRenderPassDescriptor renderPassDescriptor];
        int rt_w = G.width > 0 ? G.width : 1;
        int rt_h = G.height > 0 ? G.height : 1;

        G.pass_num_targets = 0;
        memset(G.pass_color_fmts, 0, sizeof(G.pass_color_fmts));
        G.pass_depth_fmt = 0;
        G.pass_stencil_fmt = 0;
        G.pass_has_depth = 0;
        G.pass_has_stencil = 0;

        if (G.is_backbuffer) {
            if (G.bb_pending_clear_mask != 0) {
                if ((G.bb_pending_clear_mask & DMTL_CLEAR_COLOR) && !(G.pending_clear_mask & DMTL_CLEAR_COLOR)) {
                    G.clear_r = G.bb_clear_r; G.clear_g = G.bb_clear_g;
                    G.clear_b = G.bb_clear_b; G.clear_a = G.bb_clear_a;
                }
                if ((G.bb_pending_clear_mask & DMTL_CLEAR_DEPTH) && !(G.pending_clear_mask & DMTL_CLEAR_DEPTH)) {
                    G.clear_depth = G.bb_clear_depth;
                }
                if ((G.bb_pending_clear_mask & DMTL_CLEAR_STENCIL) && !(G.pending_clear_mask & DMTL_CLEAR_STENCIL)) {
                    G.clear_stencil = G.bb_clear_stencil;
                }
                G.pending_clear_mask |= G.bb_pending_clear_mask;
                G.bb_pending_clear_mask = 0;
            }
            dmtl_ensure_bb_color(rt_w, rt_h);
            if (!G.bb_color) return 0;
            rt_w = G.bb_color_w;
            rt_h = G.bb_color_h;

            int has_color_clear = (G.pending_clear_mask & DMTL_CLEAR_COLOR) != 0;
            rpd.colorAttachments[0].texture = G.bb_color;
            rpd.colorAttachments[0].loadAction = has_color_clear
                ? MTLLoadActionClear
                : (G.bb_has_drawn ? MTLLoadActionLoad : MTLLoadActionClear);
            rpd.colorAttachments[0].storeAction = MTLStoreActionStore;
            rpd.colorAttachments[0].clearColor = has_color_clear
                ? MTLClearColorMake(G.clear_r, G.clear_g, G.clear_b, G.clear_a)
                : MTLClearColorMake(0.0, 0.0, 0.0, 1.0);
            G.bb_has_drawn = 1;

            G.pass_num_targets = 1;
            G.pass_color_fmts[0] = (uint16_t)MTLPixelFormatBGRA8Unorm;

            int need_ds = (G.cur_depth_binding != 3)
                && (G.bb_needs_depth || G.cur_depth_write != 0 || G.cur_depth_cmp != 0 || G.cur_stencil_en != 0);
            if (need_ds) {
                G.bb_needs_depth = 1;
                dmtl_ensure_default_depth(rt_w, rt_h);
                if (G.default_depth) {
                    int clear_d = !G.default_depth_cleared || G.default_depth_memoryless || (G.pending_clear_mask & DMTL_CLEAR_DEPTH);
                    int clear_s = !G.default_depth_cleared || G.default_depth_memoryless || (G.pending_clear_mask & DMTL_CLEAR_STENCIL);
                    rpd.depthAttachment.texture = G.default_depth;
                    rpd.depthAttachment.loadAction = clear_d ? MTLLoadActionClear : MTLLoadActionLoad;
                    rpd.depthAttachment.storeAction = G.default_depth_memoryless ? MTLStoreActionDontCare : MTLStoreActionStore;
                    rpd.depthAttachment.clearDepth = G.clear_depth;

                    rpd.stencilAttachment.texture = G.default_depth;
                    rpd.stencilAttachment.loadAction = clear_s ? MTLLoadActionClear : MTLLoadActionLoad;
                    rpd.stencilAttachment.storeAction = G.default_depth_memoryless ? MTLStoreActionDontCare : MTLStoreActionStore;
                    rpd.stencilAttachment.clearStencil = G.clear_stencil;
                    G.default_depth_cleared = 1;

                    G.pass_depth_fmt = (uint16_t)MTLPixelFormatDepth32Float_Stencil8;
                    G.pass_stencil_fmt = (uint16_t)MTLPixelFormatDepth32Float_Stencil8;
                    G.pass_has_depth = 1;
                    G.pass_has_stencil = 1;
                }
            } else {
                /* Preserve unconsumed backbuffer depth/stencil clear for any later depth-enabled pass in this frame. */
                int ds_pending = G.pending_clear_mask & (DMTL_CLEAR_DEPTH | DMTL_CLEAR_STENCIL);
                if (ds_pending != 0) {
                    G.bb_pending_clear_mask |= ds_pending;
                    if (ds_pending & DMTL_CLEAR_DEPTH) G.bb_clear_depth = G.clear_depth;
                    if (ds_pending & DMTL_CLEAR_STENCIL) G.bb_clear_stencil = G.clear_stencil;
                }
            }
        } else {
            int got_size = 0;
            G.pass_num_targets = G.cur_target_count;
            for (int i = 0; i < G.cur_target_count && i < DMTL_MAX_TARGETS; i++) {
                int tid = G.cur_target_ids[i];
                if (tid <= 0 || tid >= G.textures_cap || !G.textures[tid].alive) continue;
                DmtlTexture *t = &G.textures[tid];
                if (!t->is_target) dmtl_promote_texture_rt(t);
                t->last_used_serial = G.next_serial;
                rpd.colorAttachments[i].texture = t->tex;
                rpd.colorAttachments[i].level = (NSUInteger)G.cur_target_mip;
                rpd.colorAttachments[i].slice = (NSUInteger)G.cur_target_layer;
                rpd.colorAttachments[i].loadAction = (G.pending_clear_mask & DMTL_CLEAR_COLOR) ? MTLLoadActionClear : MTLLoadActionLoad;
                rpd.colorAttachments[i].storeAction = MTLStoreActionStore;
                rpd.colorAttachments[i].clearColor = MTLClearColorMake(G.clear_r, G.clear_g, G.clear_b, G.clear_a);
                G.pass_color_fmts[i] = (uint16_t)t->mtl_fmt;
                if (!got_size) {
                    rt_w = t->width >> G.cur_target_mip;  if (rt_w < 1) rt_w = 1;
                    rt_h = t->height >> G.cur_target_mip; if (rt_h < 1) rt_h = 1;
                    got_size = 1;
                }
            }
            if (G.cur_depth_id > 0 && G.cur_depth_id < G.textures_cap && G.textures[G.cur_depth_id].alive && G.cur_depth_binding != 3) {
                DmtlTexture *dt = &G.textures[G.cur_depth_id];
                dt->last_used_serial = G.next_serial;
                rpd.depthAttachment.texture = dt->tex;
                rpd.depthAttachment.loadAction = (G.pending_clear_mask & DMTL_CLEAR_DEPTH) ? MTLLoadActionClear : MTLLoadActionLoad;
                rpd.depthAttachment.storeAction = MTLStoreActionStore;
                rpd.depthAttachment.clearDepth = G.clear_depth;
                G.pass_depth_fmt = (uint16_t)dt->mtl_fmt;
                G.pass_has_depth = 1;
                if (dt->has_stencil) {
                    rpd.stencilAttachment.texture = dt->tex;
                    rpd.stencilAttachment.loadAction = (G.pending_clear_mask & DMTL_CLEAR_STENCIL) ? MTLLoadActionClear : MTLLoadActionLoad;
                    rpd.stencilAttachment.storeAction = MTLStoreActionStore;
                    rpd.stencilAttachment.clearStencil = G.clear_stencil;
                    G.pass_stencil_fmt = (uint16_t)dt->mtl_fmt;
                    G.pass_has_stencil = 1;
                }
                if (!got_size) {
                    rt_w = dt->width > 0 ? dt->width : 1;
                    rt_h = dt->height > 0 ? dt->height : 1;
                }
            }
        }

        G.cur_rt_w = rt_w;
        G.cur_rt_h = rt_h;
        G.pending_clear_mask = 0;

        G.encoder = [G.cmd_buf renderCommandEncoderWithDescriptor:rpd];
        if (!G.encoder) return 0;

        dmtl_reset_enc_shadow();
        G.pso_dirty = 1;
        G.dss_dirty = 1;

        MTLViewport vp = { 0.0, 0.0, (double)rt_w, (double)rt_h, 0.0, 1.0 };
        [G.encoder setViewport:vp];

        MTLScissorRect sc;
        if (G.scissor_enabled) {
            int sx = G.scissor_x < 0 ? 0 : G.scissor_x;
            int sy = G.scissor_y < 0 ? 0 : G.scissor_y;
            int sw = G.scissor_w;
            int sh = G.scissor_h;
            if (sx + sw > rt_w) sw = rt_w - sx;
            if (sy + sh > rt_h) sh = rt_h - sy;
            if (sw < 0) sw = 0;
            if (sh < 0) sh = 0;
            if (sx >= rt_w) { sx = 0; sw = 0; }
            if (sy >= rt_h) { sy = 0; sh = 0; }
            sc.x = (NSUInteger)sx; sc.y = (NSUInteger)sy;
            sc.width = (NSUInteger)sw; sc.height = (NSUInteger)sh;
        } else {
            sc.x = 0; sc.y = 0; sc.width = (NSUInteger)rt_w; sc.height = (NSUInteger)rt_h;
        }
        [G.encoder setScissorRect:sc];
        return 1;
    }
}

static void dmtl_flush_pending_clear(void) {
    if (G.pending_clear_mask != 0 && !G.encoder) {
        if (dmtl_open_render_pass()) {
            dmtl_end_encoder();
        }
    }
}

static void dmtl_flush_and_wait(void) {
    dmtl_flush_pending_clear();
    dmtl_end_encoder();
    if (!G.cmd_buf) return;
    uint64_t serial = G.next_serial++;
    id<MTLCommandBuffer> cb = G.cmd_buf;
    G.cmd_buf = nil;
    [cb commit];
    [cb waitUntilCompleted];
    uint64_t prev = atomic_load_explicit(&G.completed_serial, memory_order_relaxed);
    if (serial > prev) {
        atomic_store_explicit(&G.completed_serial, serial, memory_order_release);
    }
    dmtl_prune_retired();
}

static void dmtl_pso_ht_rehash(int new_cap) {
    int *ht = (int *)malloc((size_t)new_cap * sizeof(int));
    if (!ht) return;
    for (int i = 0; i < new_cap; i++) ht[i] = -1;
    int mask = new_cap - 1;
    for (int i = 0; i < G.pso_count; i++) {
        int slot = (int)(G.pso_cache[i].hash & (uint64_t)mask);
        while (ht[slot] >= 0) slot = (slot + 1) & mask;
        ht[slot] = i;
    }
    free(G.pso_ht);
    G.pso_ht = ht;
    G.pso_ht_cap = new_cap;
}

static MTLRenderPipelineDescriptor *dmtl_build_pso_descriptor(const DmtlPsoKey *key) {
    if (!key || key->shader_id <= 0 || key->shader_id >= G.shaders_cap || !G.shaders[key->shader_id].alive) {
        return nil;
    }
    DmtlShader *sh = &G.shaders[key->shader_id];
    MTLRenderPipelineDescriptor *desc = [MTLRenderPipelineDescriptor new];
    desc.vertexFunction = sh->vert_fn;
    desc.fragmentFunction = sh->frag_fn;

    if (key->vlayout.num_attrs > 0) {
        MTLVertexDescriptor *vd = [MTLVertexDescriptor vertexDescriptor];
        for (int i = 0; i < key->vlayout.num_attrs; i++) {
            const DmtlAttrDesc *a = &key->vlayout.attrs[i];
            vd.attributes[a->attr_index].format = dmtl_vertex_format(a->fmt_code);
            vd.attributes[a->attr_index].offset = a->offset;
            vd.attributes[a->attr_index].bufferIndex = a->buf_index;
        }
        for (int b = 0; b < key->vlayout.num_bufs; b++) {
            if (key->vlayout.buf_strides[b] == 0) continue;
            vd.layouts[b].stride = key->vlayout.buf_strides[b];
            if (key->vlayout.buf_step_rate[b] > 0) {
                vd.layouts[b].stepFunction = MTLVertexStepFunctionPerInstance;
                vd.layouts[b].stepRate = key->vlayout.buf_step_rate[b];
            } else {
                vd.layouts[b].stepFunction = MTLVertexStepFunctionPerVertex;
                vd.layouts[b].stepRate = 1;
            }
        }
        desc.vertexDescriptor = vd;
    }

    /* Decode blend bits packed by MetalDriver.hx:
     * bits 0..3: csrc, 4..7: cdst, 8..11: asrc, 12..15: adst, 16..18: cop, 19..21: aop */
    int csrc = (key->blend_bits >> 0) & 0xF;
    int cdst = (key->blend_bits >> 4) & 0xF;
    int asrc = (key->blend_bits >> 8) & 0xF;
    int adst = (key->blend_bits >> 12) & 0xF;
    int cop  = (key->blend_bits >> 16) & 0x7;
    int aop  = (key->blend_bits >> 19) & 0x7;
    BOOL blend_en = !(csrc == 0 && cdst == 1 && asrc == 0 && adst == 1 && cop == 0 && aop == 0);

    for (int i = 0; i < key->num_targets; i++) {
        MTLRenderPipelineColorAttachmentDescriptor *ca = desc.colorAttachments[i];
        ca.pixelFormat = (MTLPixelFormat)key->color_fmts[i];
        uint32_t m = (i == 0) ? (key->color_mask & 0xF) : ((key->color_mask >> (i * 4)) & 0xF);
        if (i > 0 && (key->color_mask >> 4) == 0) m = key->color_mask & 0xF;
        MTLColorWriteMask wm = MTLColorWriteMaskNone;
        if (m & 1) wm |= MTLColorWriteMaskRed;
        if (m & 2) wm |= MTLColorWriteMaskGreen;
        if (m & 4) wm |= MTLColorWriteMaskBlue;
        if (m & 8) wm |= MTLColorWriteMaskAlpha;
        ca.writeMask = wm;
        ca.blendingEnabled = blend_en;
        if (blend_en) {
            ca.sourceRGBBlendFactor        = dmtl_blend_factor(csrc, 0);
            ca.destinationRGBBlendFactor   = dmtl_blend_factor(cdst, 0);
            ca.rgbBlendOperation           = dmtl_blend_op(cop);
            ca.sourceAlphaBlendFactor      = dmtl_blend_factor(asrc, 1);
            ca.destinationAlphaBlendFactor = dmtl_blend_factor(adst, 1);
            ca.alphaBlendOperation         = dmtl_blend_op(aop);
        }
    }
    if (key->depth_fmt)   desc.depthAttachmentPixelFormat   = (MTLPixelFormat)key->depth_fmt;
    if (key->stencil_fmt) desc.stencilAttachmentPixelFormat = (MTLPixelFormat)key->stencil_fmt;
    return desc;
}

static int dmtl_prepare_pso(int *out_has_depth, int *out_has_stencil) {
    *out_has_depth = G.pass_has_depth;
    *out_has_stencil = G.pass_has_stencil;
    if (!G.pso_dirty && G.last_pso) {
        return 1;
    }
    if (G.cur_shader_id <= 0 || G.cur_shader_id >= G.shaders_cap || !G.shaders[G.cur_shader_id].alive) {
        return 0;
    }
    DmtlPsoKey key;
    memset(&key, 0, sizeof(key));
    key.shader_id   = G.cur_shader_id;
    key.blend_bits  = G.cur_blend_bits;
    key.color_mask  = G.cur_color_mask;
    key.num_targets = (uint8_t)G.pass_num_targets;
    memcpy(key.color_fmts, G.pass_color_fmts, sizeof(key.color_fmts));
    key.depth_fmt   = G.pass_depth_fmt;
    key.stencil_fmt = G.pass_stencil_fmt;
    key.vlayout     = G.cur_vlayout;

    uint64_t h = dmtl_fnv1a(&key, sizeof(key));
    if (G.pso_ht && G.pso_ht_cap > 0) {
        int mask = G.pso_ht_cap - 1;
        int slot = (int)(h & (uint64_t)mask);
        while (G.pso_ht[slot] >= 0) {
            int idx = G.pso_ht[slot];
            if (G.pso_cache[idx].hash == h && memcmp(&G.pso_cache[idx].key, &key, sizeof(key)) == 0) {
                G.last_pso = G.pso_cache[idx].pso;
                G.pso_dirty = 0;
                return 1;
            }
            slot = (slot + 1) & mask;
        }
    }

    @autoreleasepool {
        MTLRenderPipelineDescriptor *desc = dmtl_build_pso_descriptor(&key);
        if (!desc) return 0;

        NSError *err = nil;
        id<MTLRenderPipelineState> pso = nil;
        if (@available(macOS 11.0, *)) {
            if (G.binary_archive) {
                id<MTLBinaryArchive> arch = (id<MTLBinaryArchive>)G.binary_archive;
                desc.binaryArchives = @[arch];
                pso = [G.device newRenderPipelineStateWithDescriptor:desc
                                                             options:MTLPipelineOptionFailOnBinaryArchiveMiss
                                                          reflection:nil
                                                               error:&err];
                if (pso) {
                    G.archive_hits++;
                } else {
                    desc.binaryArchives = nil;
                    err = nil;
                    pso = [G.device newRenderPipelineStateWithDescriptor:desc error:&err];
                    if (pso) {
                        NSError *aerr = nil;
                        if ([arch addRenderPipelineFunctionsWithDescriptor:desc error:&aerr]) {
                            G.archive_dirty = 1;
                        }
                        G.archive_compiled++;
                    }
                }
            }
        }
        if (!pso) {
            err = nil;
            pso = [G.device newRenderPipelineStateWithDescriptor:desc error:&err];
        }
        if (!pso) {
            dmtl_set_error(err ? err.localizedDescription.UTF8String : "failed to create MTLRenderPipelineState");
            fprintf(stderr, "[dopamine-metal] PSO error: %s\n", G.last_error);
            return 0;
        }

        if (G.pso_count >= G.pso_cap) {
            int ncap = G.pso_cap ? G.pso_cap * 2 : 64;
            DmtlPsoEntry *n = (DmtlPsoEntry *)calloc((size_t)ncap, sizeof(DmtlPsoEntry));
            if (G.pso_cache) {
                for (int i = 0; i < G.pso_count; i++) {
                    n[i] = G.pso_cache[i];
                    G.pso_cache[i].pso = nil;
                }
                free(G.pso_cache);
            }
            G.pso_cache = n;
            G.pso_cap = ncap;
        }
        int new_idx = G.pso_count++;
        G.pso_cache[new_idx].key = key;
        G.pso_cache[new_idx].hash = h;
        G.pso_cache[new_idx].pso = pso;

        if (!G.pso_ht || G.pso_count * 2 >= G.pso_ht_cap) {
            dmtl_pso_ht_rehash(G.pso_ht_cap ? G.pso_ht_cap * 2 : 128);
        } else {
            int mask = G.pso_ht_cap - 1;
            int slot = (int)(h & (uint64_t)mask);
            while (G.pso_ht[slot] >= 0) slot = (slot + 1) & mask;
            G.pso_ht[slot] = new_idx;
        }

        G.last_pso = pso;
        G.pso_dirty = 0;
        return 1;
    }
}

static void dmtl_bind_uniform_bytes(int is_frag, int slot, const uint8_t *data, uint32_t len) {
    if (!data || len == 0) return;
    if (len <= DMTL_INLINE_BYTES_MAX) {
        if (is_frag) [G.encoder setFragmentBytes:data length:len atIndex:(NSUInteger)slot];
        else         [G.encoder setVertexBytes:data   length:len atIndex:(NSUInteger)slot];
    } else {
        /* Drain ARC's interior-pointer autorelease on tmp.contents immediately. */
        @autoreleasepool {
            id<MTLBuffer> tmp = dmtl_acquire_mtl_buffer(len);
            if (!tmp) return;
            memcpy(tmp.contents, data, len);
            if (is_frag) [G.encoder setFragmentBuffer:tmp offset:0 atIndex:(NSUInteger)slot];
            else         [G.encoder setVertexBuffer:tmp   offset:0 atIndex:(NSUInteger)slot];
            dmtl_retire_buffer(tmp, (uint32_t)tmp.length, G.next_serial);
        }
    }
}

/* ========================================================================= */
/* Core Internal Operations (shared by HL bindings & self-test)              */
/* ========================================================================= */

static int dmtl_core_init_device(void) {
    @autoreleasepool {
        if (G.initialized) return 1;
        G = (DmtlState){0};
        G.device = MTLCreateSystemDefaultDevice();
        if (!G.device) {
            dmtl_set_error("MTLCreateSystemDefaultDevice returned nil");
            return 0;
        }
        G.queue = [G.device newCommandQueue];
        if (!G.queue) {
            dmtl_set_error("newCommandQueue returned nil");
            return 0;
        }
        snprintf(G.device_name, sizeof(G.device_name), "%s", G.device.name.UTF8String);
        if (@available(macOS 10.15, *)) {
            G.is_apple_gpu = [G.device supportsFamily:MTLGPUFamilyApple1] ? 1 : 0;
        }
        G.in_flight_sem = dispatch_semaphore_create(DMTL_MAX_IN_FLIGHT);
        G.next_serial = 1;
        atomic_store(&G.completed_serial, 0);
        G.is_backbuffer = 1;
        G.clear_depth = 1.0;
        G.bb_clear_depth = 1.0;
        G.cur_color_mask = 15;
        G.cur_depth_cmp = 0;
        G.cur_depth_write = 0;
        G.pso_dirty = 1;
        G.dss_dirty = 1;

        MTLDepthStencilDescriptor *nd = [MTLDepthStencilDescriptor new];
        nd.depthWriteEnabled = NO;
        nd.depthCompareFunction = MTLCompareFunctionAlways;
        G.no_depth_dss = [G.device newDepthStencilStateWithDescriptor:nd];

        /* Compile tiny fullscreen-triangle present shader to copy Private bb_color onto framebufferOnly drawable */
        NSString *presentSrc =
            @"#include <metal_stdlib>\n"
            @"using namespace metal;\n"
            @"struct POut { float4 pos [[position]]; float2 uv; };\n"
            @"vertex POut dmtl_present_vs(uint vid [[vertex_id]]) {\n"
            @"  float2 p = float2((vid == 1) ? 3.0f : -1.0f, (vid == 2) ? -3.0f : 1.0f);\n"
            @"  POut o; o.pos = float4(p, 0.0f, 1.0f); o.uv = float2(p.x * 0.5f + 0.5f, 0.5f - p.y * 0.5f); return o;\n"
            @"}\n"
            @"fragment float4 dmtl_present_fs(POut in [[stage_in]], texture2d<float> tex [[texture(0)]], sampler samp [[sampler(0)]]) {\n"
            @"  return tex.sample(samp, in.uv);\n"
            @"}\n";
        NSError *perr = nil;
        id<MTLLibrary> plib = [G.device newLibraryWithSource:presentSrc options:nil error:&perr];
        if (plib) {
            MTLRenderPipelineDescriptor *pdesc = [MTLRenderPipelineDescriptor new];
            pdesc.vertexFunction = [plib newFunctionWithName:@"dmtl_present_vs"];
            pdesc.fragmentFunction = [plib newFunctionWithName:@"dmtl_present_fs"];
            pdesc.colorAttachments[0].pixelFormat = MTLPixelFormatBGRA8Unorm;
            G.present_pso = [G.device newRenderPipelineStateWithDescriptor:pdesc error:&perr];
        }

        G.initialized = 1;
        G.disposed = 0;
        if (g_pending_archive_path[0]) {
            dmtl_open_binary_archive(g_pending_archive_path);
        }
        return 1;
    }
}

static void dmtl_core_dispose(void) {
    @autoreleasepool {
        if (!G.initialized) return;
        dmtl_flush_binary_archive();
        dmtl_flush_and_wait();
        if (G.queue) {
            id<MTLCommandBuffer> fence = [G.queue commandBuffer];
            if (fence) {
                [fence commit];
                [fence waitUntilCompleted];
            }
        }
        if (G.sem_acquired) {
            dispatch_semaphore_signal(G.in_flight_sem);
            G.sem_acquired = 0;
        }
        if (G.buffers) {
            for (int i = 0; i < G.buffers_cap; i++) {
                G.buffers[i].buf = nil;
                G.buffers[i].active_buf = nil;
            }
            free(G.buffers);
            G.buffers = NULL;
        }
        if (G.textures) {
            for (int i = 0; i < G.textures_cap; i++) G.textures[i].tex = nil;
            free(G.textures);
            G.textures = NULL;
        }
        if (G.shaders) {
            for (int i = 0; i < G.shaders_cap; i++) {
                G.shaders[i].vert_fn = nil;
                G.shaders[i].frag_fn = nil;
            }
            free(G.shaders);
            G.shaders = NULL;
        }
        if (G.retired) {
            for (int i = 0; i < G.retired_count; i++) G.retired[i].buf = nil;
            free(G.retired);
            G.retired = NULL;
        }
        if (G.pso_cache) {
            for (int i = 0; i < G.pso_count; i++) G.pso_cache[i].pso = nil;
            free(G.pso_cache);
            G.pso_cache = NULL;
        }
        free(G.pso_ht);
        G.pso_ht = NULL;
        G.pso_ht_cap = 0;
        if (G.dss_cache) {
            for (int i = 0; i < G.dss_count; i++) G.dss_cache[i].dss = nil;
            free(G.dss_cache);
            G.dss_cache = NULL;
        }
        for (int i = 0; i < 12; i++) G.samplers[i] = nil;
        G.last_pso = nil;
        G.last_dss = nil;
        G.binary_archive = nil;
        G.present_pso = nil;
        G.bb_color = nil;
        G.no_depth_dss = nil;
        G.default_depth = nil;
        dmtl_reset_enc_shadow();
        G.drawable = nil;
        G.encoder = nil;
        G.cmd_buf = nil;
        free(G.v_globals); free(G.v_params); free(G.f_globals); free(G.f_params);
        G.v_globals = G.v_params = G.f_globals = G.f_params = NULL;
#ifdef DOPAMINE_HL_NATIVE
        if (G.metal_view) {
            SDL_Metal_DestroyView(G.metal_view);
            G.metal_view = NULL;
        }
        G.sdl_win = NULL;
#endif
        G.layer = nil;
        G.queue = nil;
        G.device = nil;
        G.initialized = 0;
        G.disposed = 1;
    }
}

static int dmtl_alloc_buffer(int size, int flags) {
    @autoreleasepool {
        if (!G.initialized || size <= 0) return 0;
        int hid = 0;
        for (int i = 1; i < G.buffers_cap; i++) {
            if (!G.buffers[i].alive) { hid = i; break; }
        }
        if (hid == 0) {
            int ncap = G.buffers_cap ? G.buffers_cap * 2 : 128;
            DmtlBuffer *n = (DmtlBuffer *)calloc((size_t)ncap, sizeof(DmtlBuffer));
            if (G.buffers) {
                for (int i = 0; i < G.buffers_cap; i++) {
                    n[i] = G.buffers[i];
                    G.buffers[i].buf = nil;
                    G.buffers[i].active_buf = nil;
                }
                free(G.buffers);
            }
            hid = G.buffers_cap ? G.buffers_cap : 1;
            G.buffers = n;
            G.buffers_cap = ncap;
        }
        id<MTLBuffer> mb = [G.device newBufferWithLength:(NSUInteger)size options:MTLResourceStorageModeShared];
        if (!mb) return 0;
        G.buffers[hid].buf = mb;
        G.buffers[hid].active_buf = mb;
        G.buffers[hid].active_offset = 0;
        G.buffers[hid].valid_len = 0;
        G.buffers[hid].size = (uint32_t)size;
        G.buffers[hid].flags = (uint32_t)flags;
        G.buffers[hid].last_used_serial = 0;
        G.buffers[hid].alive = 1;
        return hid;
    }
}

static void dmtl_dispose_buffer(int hid) {
    if (hid <= 0 || hid >= G.buffers_cap || !G.buffers[hid].alive) return;
    DmtlBuffer *b = &G.buffers[hid];
    uint64_t done = atomic_load_explicit(&G.completed_serial, memory_order_acquire);
    if (b->last_used_serial > done && b->buf) {
        dmtl_retire_buffer(b->buf, b->size, b->last_used_serial);
    }
    b->buf = nil;
    b->active_buf = nil;
    b->active_offset = 0;
    b->valid_len = 0;
    b->alive = 0;
}

static void dmtl_upload_buffer(int hid, int offset, const void *src, int len) {
    /* MTLBuffer.contents is NS_RETURNS_INNER_POINTER; without a local pool ARC pins every uploaded buffer on the main thread until exit. */
    @autoreleasepool {
        if (hid <= 0 || hid >= G.buffers_cap || !G.buffers[hid].alive || !src || len <= 0) return;
        DmtlBuffer *b = &G.buffers[hid];
        if ((uint32_t)offset + (uint32_t)len > b->size) return;

        uint64_t done = atomic_load_explicit(&G.completed_serial, memory_order_acquire);
        if (b->last_used_serial > done) {
            id<MTLBuffer> nb = dmtl_acquire_mtl_buffer(b->size);
            if (!nb) return;
            if (offset > 0) {
                memcpy(nb.contents, b->buf.contents, (size_t)offset);
            }
            memcpy((uint8_t *)nb.contents + offset, src, (size_t)len);
            /* Skip untouched tail copy on full-start dynamic overwrites */
            if (!(offset == 0 && (b->flags & 1u)) && (uint32_t)(offset + len) < b->size) {
                memcpy((uint8_t *)nb.contents + offset + len,
                       (uint8_t *)b->buf.contents + offset + len,
                       (size_t)(b->size - (uint32_t)(offset + len)));
            }
            dmtl_retire_buffer(b->buf, b->size, b->last_used_serial);
            b->buf = nb;
            b->active_buf = nb;
            b->active_offset = 0;
            b->last_used_serial = 0;
        } else {
            memcpy((uint8_t *)b->buf.contents + offset, src, (size_t)len);
            b->active_buf = b->buf;
            b->active_offset = 0;
        }
        if ((uint32_t)(offset + len) > b->valid_len) b->valid_len = (uint32_t)(offset + len);
    }
}

static int dmtl_alloc_texture(int w, int h, int layers, int mips, int fmt_id, int tex_flags) {
    @autoreleasepool {
        if (!G.initialized || w <= 0 || h <= 0) return 0;
        if (layers < 1) layers = 1;
        if (mips < 1) mips = 1;
        int hid = 0;
        for (int i = 1; i < G.textures_cap; i++) {
            if (!G.textures[i].alive) { hid = i; break; }
        }
        if (hid == 0) {
            int ncap = G.textures_cap ? G.textures_cap * 2 : 128;
            DmtlTexture *n = (DmtlTexture *)calloc((size_t)ncap, sizeof(DmtlTexture));
            if (G.textures) {
                for (int i = 0; i < G.textures_cap; i++) {
                    n[i] = G.textures[i];
                    G.textures[i].tex = nil;
                }
                free(G.textures);
            }
            hid = G.textures_cap ? G.textures_cap : 1;
            G.textures = n;
            G.textures_cap = ncap;
        }

        int is_cube   = (tex_flags & 1) != 0;
        int is_array  = (tex_flags & 2) != 0;
        int is_3d     = (tex_flags & 4) != 0;
        int is_target = (tex_flags & 8) != 0;
        int is_depth  = (fmt_id >= DMTL_FMT_DEPTH16);
        int is_comp   = dmtl_format_is_compressed(fmt_id);
        MTLPixelFormat pfmt = dmtl_to_mtl_format(fmt_id);

        MTLTextureDescriptor *desc = [MTLTextureDescriptor new];
        desc.pixelFormat = pfmt;
        desc.width = (NSUInteger)w;
        desc.height = (NSUInteger)h;
        desc.mipmapLevelCount = (NSUInteger)mips;

        if (is_3d) {
            desc.textureType = MTLTextureType3D;
            desc.depth = (NSUInteger)layers;
        } else if (is_cube && is_array) {
            desc.textureType = MTLTextureTypeCubeArray;
            desc.arrayLength = (NSUInteger)(layers / 6 > 0 ? layers / 6 : 1);
        } else if (is_cube) {
            desc.textureType = MTLTextureTypeCube;
        } else if (is_array) {
            desc.textureType = MTLTextureType2DArray;
            desc.arrayLength = (NSUInteger)layers;
        } else {
            desc.textureType = MTLTextureType2D;
        }

        int is_private = 0;
        if (is_depth) {
            desc.storageMode = MTLStorageModePrivate;
            desc.usage = MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead;
            is_private = 1;
        } else if (is_target) {
            desc.storageMode = MTLStorageModePrivate;
            desc.usage = MTLTextureUsageShaderRead | MTLTextureUsageRenderTarget;
            is_private = 1;
        } else if (is_comp) {
            desc.storageMode = MTLStorageModeShared;
            desc.usage = MTLTextureUsageShaderRead;
        } else {
            desc.storageMode = MTLStorageModePrivate;
            desc.usage = MTLTextureUsageShaderRead;
            is_private = 1;
        }

        id<MTLTexture> mt = [G.device newTextureWithDescriptor:desc];
        if (!mt) {
            dmtl_set_error("newTextureWithDescriptor returned nil");
            return 0;
        }

        DmtlTexture *t = &G.textures[hid];
        t->tex = mt;
        t->mtl_fmt = pfmt;
        t->fmt_id = fmt_id;
        t->width = w;
        t->height = h;
        t->layers = layers;
        t->mip_levels = mips;
        t->is_depth = is_depth;
        t->has_stencil = (fmt_id == DMTL_FMT_DEPTH32F_S8);
        t->is_cube = is_cube;
        t->is_array = is_array;
        t->is_3d = is_3d;
        t->is_compressed = is_comp;
        t->is_target = is_target;
        t->is_private = is_private;
        t->last_used_serial = 0;
        t->alive = 1;
        return hid;
    }
}

static void dmtl_dispose_texture(int hid) {
    @autoreleasepool {
        if (hid <= 0 || hid >= G.textures_cap || !G.textures[hid].alive) return;
        G.textures[hid].tex = nil;
        G.textures[hid].alive = 0;
    }
}

static void dmtl_upload_texture(int hid, int mip, int slice, int w, int h, const void *pixels, int bytes_per_row, int total_bytes) {
    @autoreleasepool {
        if (hid <= 0 || hid >= G.textures_cap || !G.textures[hid].alive || !pixels) return;
        DmtlTexture *t = &G.textures[hid];
        if (t->is_depth) return;
        if (bytes_per_row <= 0) bytes_per_row = w * dmtl_format_bpp(t->fmt_id);
        if (total_bytes <= 0) total_bytes = bytes_per_row * h;

        int pack_abgr4 = (t->fmt_id == DMTL_FMT_ABGR4 && G.is_apple_gpu && bytes_per_row >= w * 4);
        int upload_bpr = pack_abgr4 ? (w * 2) : bytes_per_row;
        int upload_total = pack_abgr4 ? (upload_bpr * h) : total_bytes;

        uint64_t done = atomic_load_explicit(&G.completed_serial, memory_order_acquire);
        if (t->is_private || t->last_used_serial > done || pack_abgr4) {
            /* Private or in-flight texture: order upload on GPU via staging blit */
            dmtl_end_encoder();
            dmtl_ensure_cmdbuf();
            id<MTLBuffer> stage = dmtl_acquire_mtl_buffer((uint32_t)upload_total);
            if (!stage) return;
            if (pack_abgr4) {
                const uint8_t *src_rows = (const uint8_t *)pixels;
                uint16_t *dst_px = (uint16_t *)stage.contents;
                for (int y = 0; y < h; y++) {
                    const uint8_t *row = src_rows + (size_t)y * (size_t)bytes_per_row;
                    uint16_t *out_row = dst_px + (size_t)y * (size_t)w;
                    for (int x = 0; x < w; x++) {
                        uint16_t r = (uint16_t)(row[x * 4 + 0] >> 4);
                        uint16_t g = (uint16_t)(row[x * 4 + 1] >> 4);
                        uint16_t b = (uint16_t)(row[x * 4 + 2] >> 4);
                        uint16_t a = (uint16_t)(row[x * 4 + 3] >> 4);
                        out_row[x] = (uint16_t)((r << 12) | (g << 8) | (b << 4) | a);
                    }
                }
            } else {
                memcpy(stage.contents, pixels, (size_t)upload_total);
            }
            id<MTLBlitCommandEncoder> blit = [G.cmd_buf blitCommandEncoder];
            [blit copyFromBuffer:stage
                    sourceOffset:0
               sourceBytesPerRow:(NSUInteger)upload_bpr
             sourceBytesPerImage:(NSUInteger)upload_total
                      sourceSize:MTLSizeMake((NSUInteger)w, (NSUInteger)h, 1)
                       toTexture:t->tex
                destinationSlice:(NSUInteger)(t->is_3d ? 0 : slice)
                destinationLevel:(NSUInteger)mip
               destinationOrigin:MTLOriginMake(0, 0, (NSUInteger)(t->is_3d ? slice : 0))];
            [blit endEncoding];
            dmtl_retire_buffer(stage, (uint32_t)stage.length, G.next_serial);
            t->last_used_serial = G.next_serial;
        } else {
            MTLRegion reg = MTLRegionMake3D(0, 0, (NSUInteger)(t->is_3d ? slice : 0),
                                            (NSUInteger)w, (NSUInteger)h, 1);
            [t->tex replaceRegion:reg
                      mipmapLevel:(NSUInteger)mip
                            slice:(NSUInteger)(t->is_3d ? 0 : slice)
                        withBytes:pixels
                      bytesPerRow:(NSUInteger)bytes_per_row
                    bytesPerImage:(NSUInteger)total_bytes];
        }
    }
}

static void dmtl_generate_mipmaps(int hid) {
    @autoreleasepool {
        if (hid <= 0 || hid >= G.textures_cap || !G.textures[hid].alive) return;
        DmtlTexture *t = &G.textures[hid];
        if (t->mip_levels <= 1 || t->is_compressed || t->is_depth) return;
        dmtl_end_encoder();
        dmtl_ensure_cmdbuf();
        id<MTLBlitCommandEncoder> blit = [G.cmd_buf blitCommandEncoder];
        [blit generateMipmapsForTexture:t->tex];
        [blit endEncoding];
        t->last_used_serial = G.next_serial;
    }
}

static int dmtl_copy_texture(int from_id, int to_id) {
    @autoreleasepool {
        if (from_id <= 0 || from_id >= G.textures_cap || !G.textures[from_id].alive) return 0;
        if (to_id <= 0 || to_id >= G.textures_cap || !G.textures[to_id].alive) return 0;
        DmtlTexture *a = &G.textures[from_id];
        DmtlTexture *b = &G.textures[to_id];
        if (a->width != b->width || a->height != b->height || a->mtl_fmt != b->mtl_fmt || a->layers != b->layers) return 0;
        dmtl_flush_pending_clear();
        dmtl_end_encoder();
        dmtl_ensure_cmdbuf();
        id<MTLBlitCommandEncoder> blit = [G.cmd_buf blitCommandEncoder];
        [blit copyFromTexture:a->tex toTexture:b->tex];
        [blit endEncoding];
        a->last_used_serial = G.next_serial;
        b->last_used_serial = G.next_serial;
        return 1;
    }
}

static int dmtl_capture_pixels(int hid, int layer, int mip, int x, int y, int w, int h, void *dst, int bytes_per_row) {
    @autoreleasepool {
        if (hid <= 0 || hid >= G.textures_cap || !G.textures[hid].alive || !dst) return 0;
        DmtlTexture *t = &G.textures[hid];
        if (t->is_depth) return 0;
        int unpack_abgr4 = (t->fmt_id == DMTL_FMT_ABGR4 && t->mtl_fmt == MTLPixelFormatABGR4Unorm);
        int dst_bpr = bytes_per_row > 0 ? bytes_per_row : (unpack_abgr4 ? (w * 4) : (w * dmtl_format_bpp(t->fmt_id)));
        int read_bpr = unpack_abgr4 ? (w * 2) : dst_bpr;
        if (t->is_private) {
            dmtl_flush_pending_clear();
            dmtl_end_encoder();
            dmtl_ensure_cmdbuf();
            uint32_t total = (uint32_t)read_bpr * (uint32_t)h;
            id<MTLBuffer> stage = dmtl_acquire_mtl_buffer(total);
            if (!stage) return 0;
            id<MTLBlitCommandEncoder> blit = [G.cmd_buf blitCommandEncoder];
            [blit copyFromTexture:t->tex
                      sourceSlice:(NSUInteger)(t->is_3d ? 0 : layer)
                      sourceLevel:(NSUInteger)mip
                     sourceOrigin:MTLOriginMake((NSUInteger)x, (NSUInteger)y, (NSUInteger)(t->is_3d ? layer : 0))
                       sourceSize:MTLSizeMake((NSUInteger)w, (NSUInteger)h, 1)
                         toBuffer:stage
                destinationOffset:0
           destinationBytesPerRow:(NSUInteger)read_bpr
         destinationBytesPerImage:(NSUInteger)total];
            [blit endEncoding];
            dmtl_flush_and_wait();
            if (unpack_abgr4) {
                const uint16_t *src_px = (const uint16_t *)stage.contents;
                uint8_t *dst_rows = (uint8_t *)dst;
                for (int ry = 0; ry < h; ry++) {
                    const uint16_t *in_row = src_px + (size_t)ry * (size_t)w;
                    uint8_t *out_row = dst_rows + (size_t)ry * (size_t)dst_bpr;
                    for (int rx = 0; rx < w; rx++) {
                        uint16_t p = in_row[rx];
                        out_row[rx * 4 + 0] = (uint8_t)(((p >> 12) & 0xFu) * 17u);
                        out_row[rx * 4 + 1] = (uint8_t)(((p >> 8)  & 0xFu) * 17u);
                        out_row[rx * 4 + 2] = (uint8_t)(((p >> 4)  & 0xFu) * 17u);
                        out_row[rx * 4 + 3] = (uint8_t)(( p        & 0xFu) * 17u);
                    }
                }
            } else {
                memcpy(dst, stage.contents, total);
            }
            dmtl_retire_buffer(stage, (uint32_t)stage.length, atomic_load_explicit(&G.completed_serial, memory_order_relaxed));
            return 1;
        }
        dmtl_flush_and_wait();
        MTLRegion reg = MTLRegionMake2D((NSUInteger)x, (NSUInteger)y, (NSUInteger)w, (NSUInteger)h);
        if (unpack_abgr4) {
            size_t total = (size_t)read_bpr * (size_t)h;
            uint16_t *tmp = (uint16_t *)malloc(total > 0 ? total : 2);
            if (!tmp) return 0;
            [t->tex getBytes:tmp
                 bytesPerRow:(NSUInteger)read_bpr
               bytesPerImage:(NSUInteger)total
                  fromRegion:reg
                 mipmapLevel:(NSUInteger)mip
                       slice:(NSUInteger)layer];
            uint8_t *dst_rows = (uint8_t *)dst;
            for (int ry = 0; ry < h; ry++) {
                const uint16_t *in_row = tmp + (size_t)ry * (size_t)w;
                uint8_t *out_row = dst_rows + (size_t)ry * (size_t)dst_bpr;
                for (int rx = 0; rx < w; rx++) {
                    uint16_t p = in_row[rx];
                    out_row[rx * 4 + 0] = (uint8_t)(((p >> 12) & 0xFu) * 17u);
                    out_row[rx * 4 + 1] = (uint8_t)(((p >> 8)  & 0xFu) * 17u);
                    out_row[rx * 4 + 2] = (uint8_t)(((p >> 4)  & 0xFu) * 17u);
                    out_row[rx * 4 + 3] = (uint8_t)(( p        & 0xFu) * 17u);
                }
            }
            free(tmp);
            return 1;
        }
        [t->tex getBytes:dst
             bytesPerRow:(NSUInteger)dst_bpr
           bytesPerImage:(NSUInteger)(dst_bpr * h)
              fromRegion:reg
             mipmapLevel:(NSUInteger)mip
                   slice:(NSUInteger)layer];
        return 1;
    }
}

static int dmtl_compile_shader(const char *vert_src, const char *frag_src) {
    @autoreleasepool {
        if (!G.initialized || !vert_src) return 0;
        MTLCompileOptions *opts = [MTLCompileOptions new];
#if defined(__MAC_15_0)
        if (@available(macOS 15.0, *)) {
            opts.mathMode = MTLMathModeFast;
        } else {
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wdeprecated-declarations"
            opts.fastMathEnabled = YES;
#pragma clang diagnostic pop
        }
#else
        opts.fastMathEnabled = YES;
#endif

        NSError *err = nil;
        NSString *vstr = [NSString stringWithUTF8String:vert_src];
        id<MTLLibrary> vlib = [G.device newLibraryWithSource:vstr options:opts error:&err];
        if (!vlib) {
            dmtl_set_error(err ? err.localizedDescription.UTF8String : "vertex MSL compile failed");
            return 0;
        }
        id<MTLFunction> vfn = [vlib newFunctionWithName:@"vertex_main"];
        if (!vfn) {
            dmtl_set_error("vertex_main not found in compiled MSL library");
            return 0;
        }

        id<MTLFunction> ffn = nil;
        if (frag_src && frag_src[0] != '\0') {
            err = nil;
            NSString *fstr = [NSString stringWithUTF8String:frag_src];
            id<MTLLibrary> flib = [G.device newLibraryWithSource:fstr options:opts error:&err];
            if (!flib) {
                dmtl_set_error(err ? err.localizedDescription.UTF8String : "fragment MSL compile failed");
                return 0;
            }
            ffn = [flib newFunctionWithName:@"fragment_main"];
            if (!ffn) {
                dmtl_set_error("fragment_main not found in compiled MSL library");
                return 0;
            }
        }

        int hid = 0;
        for (int i = 1; i < G.shaders_cap; i++) {
            if (!G.shaders[i].alive) { hid = i; break; }
        }
        if (hid == 0) {
            int ncap = G.shaders_cap ? G.shaders_cap * 2 : 64;
            DmtlShader *n = (DmtlShader *)calloc((size_t)ncap, sizeof(DmtlShader));
            if (G.shaders) {
                for (int i = 0; i < G.shaders_cap; i++) {
                    n[i] = G.shaders[i];
                    G.shaders[i].vert_fn = nil;
                    G.shaders[i].frag_fn = nil;
                }
                free(G.shaders);
            }
            hid = G.shaders_cap ? G.shaders_cap : 1;
            G.shaders = n;
            G.shaders_cap = ncap;
        }
        G.shaders[hid].vert_fn = vfn;
        G.shaders[hid].frag_fn = ffn;
        G.shaders[hid].alive = 1;
        return hid;
    }
}

static void dmtl_set_render_target_internal(int is_bb, int count, const int *tids, int layer, int mip, int depth_id, int depth_binding) {
    if (G.is_backbuffer && !is_bb && G.pending_clear_mask != 0 && !G.encoder
        && (!G.bb_has_drawn || (G.pending_clear_mask & DMTL_CLEAR_COLOR) == 0)) {
        /* Keep backbuffer clear lazy across offscreen RT passes instead of splitting passes early */
        G.bb_pending_clear_mask |= G.pending_clear_mask;
        if (G.pending_clear_mask & DMTL_CLEAR_COLOR) {
            G.bb_clear_r = G.clear_r; G.bb_clear_g = G.clear_g;
            G.bb_clear_b = G.clear_b; G.bb_clear_a = G.clear_a;
        }
        if (G.pending_clear_mask & DMTL_CLEAR_DEPTH) G.bb_clear_depth = G.clear_depth;
        if (G.pending_clear_mask & DMTL_CLEAR_STENCIL) G.bb_clear_stencil = G.clear_stencil;
        G.pending_clear_mask = 0;
    } else {
        dmtl_flush_pending_clear();
    }
    dmtl_end_encoder();
    G.is_backbuffer = is_bb;
    G.cur_target_count = is_bb ? 1 : count;
    for (int i = 0; i < DMTL_MAX_TARGETS; i++) {
        G.cur_target_ids[i] = (!is_bb && i < count && tids) ? tids[i] : 0;
    }
    G.cur_target_layer = layer;
    G.cur_target_mip = mip;
    G.cur_depth_id = depth_id;
    G.cur_depth_binding = depth_binding;
    G.pending_clear_mask = 0;
    G.scissor_enabled = 0;
    G.pso_dirty = 1;
    G.dss_dirty = 1;
}

static void dmtl_clear_internal(int mask, float r, float g, float b, float a, double depth, uint32_t stencil) {
    if (mask == 0) return;
    if (G.encoder) {
        /* Mid-pass clear: end current pass so next pass uses MTLLoadActionClear on cleared attachments and Load on the rest */
        dmtl_end_encoder();
    }
    if (mask & DMTL_CLEAR_COLOR) {
        G.clear_r = r; G.clear_g = g; G.clear_b = b; G.clear_a = a;
    }
    if (mask & DMTL_CLEAR_DEPTH) {
        G.clear_depth = depth;
    }
    if (mask & DMTL_CLEAR_STENCIL) {
        G.clear_stencil = stencil;
    }
    G.pending_clear_mask |= mask;
}

static void dmtl_set_scissor_internal(int enabled, int x, int y, int w, int h) {
    G.scissor_enabled = enabled;
    G.scissor_x = x; G.scissor_y = y; G.scissor_w = w; G.scissor_h = h;
    if (G.encoder) {
        int rt_w = G.cur_rt_w > 0 ? G.cur_rt_w : 1;
        int rt_h = G.cur_rt_h > 0 ? G.cur_rt_h : 1;
        MTLScissorRect sc;
        if (enabled) {
            int sx = x < 0 ? 0 : x;
            int sy = y < 0 ? 0 : y;
            int sw = w, sh = h;
            if (sx + sw > rt_w) sw = rt_w - sx;
            if (sy + sh > rt_h) sh = rt_h - sy;
            if (sw < 0) sw = 0;
            if (sh < 0) sh = 0;
            if (sx >= rt_w) { sx = 0; sw = 0; }
            if (sy >= rt_h) { sy = 0; sh = 0; }
            sc.x = (NSUInteger)sx; sc.y = (NSUInteger)sy;
            sc.width = (NSUInteger)sw; sc.height = (NSUInteger)sh;
        } else {
            sc.x = 0; sc.y = 0; sc.width = (NSUInteger)rt_w; sc.height = (NSUInteger)rt_h;
        }
        [G.encoder setScissorRect:sc];
    }
}

static void dmtl_copy_uniform(uint8_t **dst, uint32_t *len_out, uint32_t *cap_out, const void *src, uint32_t len, int *dirty_flag) {
    if (!src || len == 0) { *len_out = 0; if (dirty_flag) *dirty_flag = 1; return; }
    if (len > *cap_out) {
        uint32_t ncap = len < 256 ? 256 : len * 2;
        uint8_t *nb = (uint8_t *)realloc(*dst, ncap);
        if (!nb) return;
        *dst = nb;
        *cap_out = ncap;
    }
    memcpy(*dst, src, len);
    *len_out = len;
    if (dirty_flag) *dirty_flag = 1;
}

static void dmtl_draw_indexed_internal(int ibuf_id, int index_is_32, int start_index, int num_triangles, int instance_count) {
    if (!G.initialized || num_triangles <= 0 || instance_count <= 0) return;
    if (G.cur_cull_mode == 3 /* Both */) return;
    if (ibuf_id <= 0 || ibuf_id >= G.buffers_cap || !G.buffers[ibuf_id].alive) return;

    /* If a backbuffer pass was opened without depth/stencil and a draw now requests it, reopen with depth attached */
    if (G.is_backbuffer && G.encoder && !G.pass_has_depth && G.cur_depth_binding != 3
        && (G.cur_depth_write != 0 || G.cur_depth_cmp != 0 || G.cur_stencil_en != 0)) {
        G.bb_needs_depth = 1;
        dmtl_end_encoder();
    }

    if (!dmtl_open_render_pass()) return;

    int has_depth = 0, has_stencil = 0;
    if (!dmtl_prepare_pso(&has_depth, &has_stencil)) return;

    if (G.enc.pso != G.last_pso) {
        [G.encoder setRenderPipelineState:G.last_pso];
        G.enc.pso = G.last_pso;
    }

    if (G.dss_dirty || !G.last_dss) {
        dmtl_prepare_dss(has_depth, has_stencil);
        G.dss_dirty = 0;
    }
    if (G.enc.dss != G.last_dss) {
        [G.encoder setDepthStencilState:G.last_dss];
        G.enc.dss = G.last_dss;
    }
    if (has_stencil && G.enc.stencil_ref != G.cur_stencil_ref) {
        [G.encoder setStencilReferenceValue:G.cur_stencil_ref];
        G.enc.stencil_ref = G.cur_stencil_ref;
    }

    int want_winding = G.cur_right_handed ? 1 : 0;
    int want_fill = G.cur_wireframe ? 1 : 0;
    int want_cull = G.cur_wireframe ? 0 : G.cur_cull_mode;
    if (!G.enc.raster_valid || G.enc.winding != want_winding) {
        [G.encoder setFrontFacingWinding:want_winding ? MTLWindingCounterClockwise : MTLWindingClockwise];
        G.enc.winding = want_winding;
    }
    if (!G.enc.raster_valid || G.enc.fill_mode != want_fill) {
        [G.encoder setTriangleFillMode:want_fill ? MTLTriangleFillModeLines : MTLTriangleFillModeFill];
        G.enc.fill_mode = want_fill;
    }
    if (!G.enc.raster_valid || G.enc.cull_mode != want_cull) {
        MTLCullMode cm = MTLCullModeNone;
        if (want_cull == 1) cm = MTLCullModeBack;
        else if (want_cull == 2) cm = MTLCullModeFront;
        [G.encoder setCullMode:cm];
        G.enc.cull_mode = want_cull;
    }
    if (!G.enc.raster_valid || G.enc.depth_clip != G.depth_clamp) {
        [G.encoder setDepthClipMode:G.depth_clamp ? MTLDepthClipModeClamp : MTLDepthClipModeClip];
        G.enc.depth_clip = G.depth_clamp;
    }
    if (!G.enc.raster_valid || G.enc.depth_bias != G.depth_bias || G.enc.depth_slope_bias != G.depth_slope_bias) {
        [G.encoder setDepthBias:G.depth_bias slopeScale:G.depth_slope_bias clamp:0.0f];
        G.enc.depth_bias = G.depth_bias;
        G.enc.depth_slope_bias = G.depth_slope_bias;
    }
    G.enc.raster_valid = 1;

    /* Bind vertex buffers (shadowed) */
    for (int b = 0; b < G.cur_vb_count && b < DMTL_MAX_VBUFFERS; b++) {
        int vid = G.cur_vb_ids[b];
        if (vid > 0 && vid < G.buffers_cap && G.buffers[vid].alive) {
            DmtlBuffer *vb = &G.buffers[vid];
            if (vb->active_buf == vb->buf) vb->last_used_serial = G.next_serial;
            if (G.enc.vb_buf[b] != vb->active_buf || G.enc.vb_off[b] != vb->active_offset) {
                [G.encoder setVertexBuffer:vb->active_buf offset:(NSUInteger)vb->active_offset atIndex:(NSUInteger)b];
                G.enc.vb_buf[b] = vb->active_buf;
                G.enc.vb_off[b] = vb->active_offset;
            }
        }
    }

    /* Bind uniforms (only when dirty) */
    if (G.enc.dirty_v_globals && G.v_globals_len > 0) {
        dmtl_bind_uniform_bytes(0, 8, G.v_globals, G.v_globals_len);
        G.enc.dirty_v_globals = 0;
    }
    if (G.enc.dirty_v_params && G.v_params_len > 0) {
        dmtl_bind_uniform_bytes(0, 9, G.v_params, G.v_params_len);
        G.enc.dirty_v_params = 0;
    }
    if (G.enc.dirty_f_globals && G.f_globals_len > 0) {
        dmtl_bind_uniform_bytes(1, 8, G.f_globals, G.f_globals_len);
        G.enc.dirty_f_globals = 0;
    }
    if (G.enc.dirty_f_params && G.f_params_len > 0) {
        dmtl_bind_uniform_bytes(1, 9, G.f_params, G.f_params_len);
        G.enc.dirty_f_params = 0;
    }

    /* Bind UBO/SSBOs (shadowed with offset) */
    for (int i = 0; i < G.v_ubo_count && i < DMTL_MAX_UBO_SLOTS; i++) {
        int bid = G.v_ubo_ids[i];
        if (bid > 0 && bid < G.buffers_cap && G.buffers[bid].alive) {
            DmtlBuffer *ub = &G.buffers[bid];
            if (ub->active_buf == ub->buf) ub->last_used_serial = G.next_serial;
            if (G.enc.v_ubo[i] != ub->active_buf || G.enc.v_ubo_off[i] != ub->active_offset) {
                [G.encoder setVertexBuffer:ub->active_buf offset:(NSUInteger)ub->active_offset atIndex:(NSUInteger)(DMTL_UBO_BASE_SLOT + i)];
                G.enc.v_ubo[i] = ub->active_buf;
                G.enc.v_ubo_off[i] = ub->active_offset;
            }
        }
    }
    for (int i = 0; i < G.f_ubo_count && i < DMTL_MAX_UBO_SLOTS; i++) {
        int bid = G.f_ubo_ids[i];
        if (bid > 0 && bid < G.buffers_cap && G.buffers[bid].alive) {
            DmtlBuffer *ub = &G.buffers[bid];
            if (ub->active_buf == ub->buf) ub->last_used_serial = G.next_serial;
            if (G.enc.f_ubo[i] != ub->active_buf || G.enc.f_ubo_off[i] != ub->active_offset) {
                [G.encoder setFragmentBuffer:ub->active_buf offset:(NSUInteger)ub->active_offset atIndex:(NSUInteger)(DMTL_UBO_BASE_SLOT + i)];
                G.enc.f_ubo[i] = ub->active_buf;
                G.enc.f_ubo_off[i] = ub->active_offset;
            }
        }
    }

    /* Bind textures & samplers (shadowed) */
    for (int i = 0; i < G.v_tex_count && i < DMTL_MAX_TEX_SLOTS; i++) {
        int tid = G.v_tex_ids[i];
        if (tid > 0 && tid < G.textures_cap && G.textures[tid].alive) {
            DmtlTexture *tx = &G.textures[tid];
            tx->last_used_serial = G.next_serial;
            if (G.enc.v_tex[i] != tx->tex) {
                [G.encoder setVertexTexture:tx->tex atIndex:(NSUInteger)i];
                G.enc.v_tex[i] = tx->tex;
            }
            if (G.enc.v_samp[i] != G.v_samp_keys[i]) {
                int sk = dmtl_ensure_sampler(G.v_samp_keys[i]);
                [G.encoder setVertexSamplerState:G.samplers[sk] atIndex:(NSUInteger)i];
                G.enc.v_samp[i] = G.v_samp_keys[i];
            }
        }
    }
    for (int i = 0; i < G.f_tex_count && i < DMTL_MAX_TEX_SLOTS; i++) {
        int tid = G.f_tex_ids[i];
        if (tid > 0 && tid < G.textures_cap && G.textures[tid].alive) {
            DmtlTexture *tx = &G.textures[tid];
            tx->last_used_serial = G.next_serial;
            if (G.enc.f_tex[i] != tx->tex) {
                [G.encoder setFragmentTexture:tx->tex atIndex:(NSUInteger)i];
                G.enc.f_tex[i] = tx->tex;
            }
            if (G.enc.f_samp[i] != G.f_samp_keys[i]) {
                int sk = dmtl_ensure_sampler(G.f_samp_keys[i]);
                [G.encoder setFragmentSamplerState:G.samplers[sk] atIndex:(NSUInteger)i];
                G.enc.f_samp[i] = G.f_samp_keys[i];
            }
        }
    }

    DmtlBuffer *ib = &G.buffers[ibuf_id];
    if (ib->active_buf == ib->buf) ib->last_used_serial = G.next_serial;
    MTLIndexType itype = index_is_32 ? MTLIndexTypeUInt32 : MTLIndexTypeUInt16;
    NSUInteger ioff = (NSUInteger)ib->active_offset + (NSUInteger)start_index * (index_is_32 ? 4u : 2u);
    NSUInteger icount = (NSUInteger)num_triangles * 3u;

    if (instance_count == 1) {
        [G.encoder drawIndexedPrimitives:MTLPrimitiveTypeTriangle
                              indexCount:icount
                               indexType:itype
                             indexBuffer:ib->active_buf
                       indexBufferOffset:ioff];
    } else {
        [G.encoder drawIndexedPrimitives:MTLPrimitiveTypeTriangle
                              indexCount:icount
                               indexType:itype
                             indexBuffer:ib->active_buf
                       indexBufferOffset:ioff
                           instanceCount:(NSUInteger)instance_count];
    }
}

/* ========================================================================= */
/* HashLink Native Bindings (@:hlNative("dopamine_metal", ...))              */
/* ========================================================================= */

#ifdef DOPAMINE_HL_NATIVE

HL_PRIM bool HL_NAME(mtl_init)(SDL_Window *win, int width, int height, bool vsync) {
    @autoreleasepool {
        if (!dmtl_core_init_device()) return false;
        G.sdl_win = win;
        G.width = width > 0 ? width : 800;
        G.height = height > 0 ? height : 600;
        G.vsync = vsync ? 1 : 0;

        G.metal_view = SDL_Metal_CreateView(win);
        if (!G.metal_view) {
            dmtl_set_error(SDL_GetError());
            dmtl_core_dispose();
            return false;
        }
        G.layer = (__bridge CAMetalLayer *)SDL_Metal_GetLayer(G.metal_view);
        if (!G.layer) {
            dmtl_set_error("SDL_Metal_GetLayer returned NULL");
            dmtl_core_dispose();
            return false;
        }
        G.layer.device = G.device;
        G.layer.pixelFormat = MTLPixelFormatBGRA8Unorm;
        G.layer.framebufferOnly = YES;
        G.layer.displaySyncEnabled = vsync ? YES : NO;
        /* 3 drawables prevents WindowServer/ProMotion nextDrawable stalls while in_flight_sem (2) caps GPU queue latency. */
        G.layer.maximumDrawableCount = 3;
        G.layer.allowsNextDrawableTimeout = YES;
        G.layer.drawableSize = CGSizeMake((CGFloat)G.width, (CGFloat)G.height);
        dmtl_ensure_bb_color(G.width, G.height);
        return true;
    }
}

HL_PRIM void HL_NAME(mtl_dispose)(void) {
    dmtl_core_dispose();
}

HL_PRIM bool HL_NAME(mtl_is_disposed)(void) {
    return !G.initialized || G.disposed;
}

HL_PRIM vbyte *HL_NAME(mtl_device_name)(void) {
    if (!G.initialized) return (vbyte *)hl_copy_bytes((const vbyte *)"Apple Metal", 12);
    int len = (int)strlen(G.device_name) + 1;
    return (vbyte *)hl_copy_bytes((const vbyte *)G.device_name, len);
}

HL_PRIM vbyte *HL_NAME(mtl_last_error)(void) {
    int len = (int)strlen(G.last_error) + 1;
    return (vbyte *)hl_copy_bytes((const vbyte *)G.last_error, len);
}

HL_PRIM void HL_NAME(mtl_set_vsync)(bool vsync) {
    @autoreleasepool {
        G.vsync = vsync ? 1 : 0;
        if (G.layer) {
            G.layer.displaySyncEnabled = vsync ? YES : NO;
        }
    }
}

HL_PRIM void HL_NAME(mtl_resize)(int width, int height) {
    @autoreleasepool {
        if (!G.initialized) return;
        if (width < 32) width = 32;
        if (height < 32) height = 32;
        if (width == G.width && height == G.height) return;
        dmtl_flush_and_wait();
        G.drawable = nil;
        G.width = width;
        G.height = height;
        if (G.layer) {
            G.layer.drawableSize = CGSizeMake((CGFloat)width, (CGFloat)height);
        }
        G.bb_color = nil;
        G.default_depth = nil;
        dmtl_ensure_bb_color(width, height);
    }
}

HL_PRIM void HL_NAME(mtl_begin_frame)(void) {
    @autoreleasepool {
        if (!G.initialized) return;
        if (!G.sem_acquired) {
            if (dispatch_semaphore_wait(G.in_flight_sem, DISPATCH_TIME_NOW) != 0) {
                hl_blocking(true);
                dispatch_semaphore_wait(G.in_flight_sem, DISPATCH_TIME_FOREVER);
                hl_blocking(false);
            }
            G.sem_acquired = 1;
        }
        dmtl_prune_retired();
        G.bb_has_drawn = 0;
        G.bb_needs_depth = 0;
        G.bb_pending_clear_mask = 0;
        G.v_tex_count = 0;
        G.f_tex_count = 0;
        G.v_ubo_count = 0;
        G.f_ubo_count = 0;
        G.cur_vb_count = 0;
        G.v_globals_len = 0;
        G.v_params_len = 0;
        G.f_globals_len = 0;
        G.f_params_len = 0;
        G.pso_dirty = 1;
        G.dss_dirty = 1;
    }
}

HL_PRIM void HL_NAME(mtl_end_frame)(void) {
    if (!G.initialized) return;
    dmtl_flush_pending_clear();
    dmtl_end_encoder();
}

HL_PRIM void HL_NAME(mtl_present)(void) {
    @autoreleasepool {
        if (!G.initialized) return;
        if ((G.bb_pending_clear_mask & DMTL_CLEAR_COLOR) != 0 && !G.bb_has_drawn) {
            G.is_backbuffer = 1;
            if (dmtl_open_render_pass()) dmtl_end_encoder();
        }
        dmtl_flush_pending_clear();
        dmtl_end_encoder();

        id<CAMetalDrawable> drawable = nil;
        int occluded = G.sdl_win && ((SDL_GetWindowFlags(G.sdl_win) & (SDL_WINDOW_MINIMIZED | SDL_WINDOW_HIDDEN)) != 0);
        if (!occluded && G.layer && G.bb_color && (G.bb_has_drawn || G.cmd_buf)) {
            hl_blocking(true);
            drawable = [G.layer nextDrawable];
            hl_blocking(false);
            if (drawable && G.present_pso) {
                dmtl_ensure_cmdbuf();
                if (G.cmd_buf) {
                    MTLRenderPassDescriptor *rpd = [MTLRenderPassDescriptor renderPassDescriptor];
                    rpd.colorAttachments[0].texture = drawable.texture;
                    rpd.colorAttachments[0].loadAction = MTLLoadActionDontCare;
                    rpd.colorAttachments[0].storeAction = MTLStoreActionStore;
                    id<MTLRenderCommandEncoder> enc = [G.cmd_buf renderCommandEncoderWithDescriptor:rpd];
                    if (enc) {
                        [enc setRenderPipelineState:G.present_pso];
                        [enc setFragmentTexture:G.bb_color atIndex:0];
                        int sk0 = dmtl_ensure_sampler(0);
                        [enc setFragmentSamplerState:G.samplers[sk0] atIndex:0];
                        [enc drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
                        [enc endEncoding];
                    }
                }
            }
        }

        if (G.cmd_buf) {
            id<MTLCommandBuffer> cb = G.cmd_buf;
            G.cmd_buf = nil;
            if (drawable) {
                [cb presentDrawable:drawable];
            }
            uint64_t serial = G.next_serial++;
            int release_sem = G.sem_acquired;
            G.sem_acquired = 0;
            dispatch_semaphore_t sem = G.in_flight_sem;
            [cb addCompletedHandler:^(id<MTLCommandBuffer> _Nonnull completed) {
                (void)completed;
                uint64_t prev = atomic_load_explicit(&G.completed_serial, memory_order_relaxed);
                while (serial > prev &&
                       !atomic_compare_exchange_weak_explicit(&G.completed_serial, &prev, serial,
                                                              memory_order_release, memory_order_relaxed)) {}
                if (release_sem) {
                    dispatch_semaphore_signal(sem);
                }
            }];
            [cb commit];
        } else {
            if (G.sem_acquired) {
                G.sem_acquired = 0;
                dispatch_semaphore_signal(G.in_flight_sem);
            }
        }
        G.drawable = nil;
    }
}

HL_PRIM int HL_NAME(mtl_alloc_buffer)(int size, int flags) {
    return dmtl_alloc_buffer(size, flags);
}

HL_PRIM void HL_NAME(mtl_dispose_buffer)(int hid) {
    dmtl_dispose_buffer(hid);
}

HL_PRIM void HL_NAME(mtl_upload_buffer)(int hid, int offset, vbyte *data, int data_off, int len) {
    if (!data) return;
    dmtl_upload_buffer(hid, offset, data + data_off, len);
}

HL_PRIM void HL_NAME(mtl_read_buffer)(int hid, int offset, vbyte *dst, int dst_off, int len) {
    @autoreleasepool {
        if (hid <= 0 || hid >= G.buffers_cap || !G.buffers[hid].alive || !dst || len <= 0) return;
        dmtl_flush_and_wait();
        DmtlBuffer *b = &G.buffers[hid];
        if ((uint32_t)offset + (uint32_t)len > b->size) return;
        memcpy(dst + dst_off, (uint8_t *)b->active_buf.contents + b->active_offset + offset, (size_t)len);
    }
}

HL_PRIM int HL_NAME(mtl_alloc_texture)(int w, int h, int layers, int mips, int fmt_id, int tex_flags) {
    return dmtl_alloc_texture(w, h, layers, mips, fmt_id, tex_flags);
}

HL_PRIM void HL_NAME(mtl_dispose_texture)(int hid) {
    dmtl_dispose_texture(hid);
}

HL_PRIM void HL_NAME(mtl_upload_texture)(int hid, int mip, int slice, int w, int h, vbyte *pixels, int offset, int bpr, int total_bytes) {
    if (!pixels) return;
    dmtl_upload_texture(hid, mip, slice, w, h, pixels + offset, bpr, total_bytes);
}

HL_PRIM void HL_NAME(mtl_generate_mipmaps)(int hid) {
    dmtl_generate_mipmaps(hid);
}

HL_PRIM bool HL_NAME(mtl_copy_texture)(int from_id, int to_id) {
    return dmtl_copy_texture(from_id, to_id) != 0;
}

HL_PRIM bool HL_NAME(mtl_capture_pixels)(int hid, int layer, int mip, int x, int y, int w, int h, vbyte *dst, int dst_off, int bpr) {
    if (!dst) return false;
    return dmtl_capture_pixels(hid, layer, mip, x, y, w, h, dst + dst_off, bpr) != 0;
}

HL_PRIM int HL_NAME(mtl_compile_shader)(vbyte *vert_utf8, vbyte *frag_utf8) {
    return dmtl_compile_shader((const char *)vert_utf8, (const char *)frag_utf8);
}

HL_PRIM void HL_NAME(mtl_select_shader)(int shader_id) {
    if (G.cur_shader_id != shader_id) {
        G.cur_shader_id = shader_id;
        G.pso_dirty = 1;
    }
    G.v_tex_count = 0;
    G.f_tex_count = 0;
    G.v_ubo_count = 0;
    G.f_ubo_count = 0;
    G.v_globals_len = 0;
    G.v_params_len = 0;
    G.f_globals_len = 0;
    G.f_params_len = 0;
    G.enc.dirty_v_globals = 1;
    G.enc.dirty_v_params = 1;
    G.enc.dirty_f_globals = 1;
    G.enc.dirty_f_params = 1;
}

HL_PRIM void HL_NAME(mtl_set_material)(
    int blend_bits, int color_mask, int cull_mode, int wireframe, int right_handed,
    int depth_write, int depth_cmp,
    int stencil_en, int stencil_op_bits, int stencil_read_mask, int stencil_write_mask, int stencil_ref
) {
    if (G.cur_blend_bits != (uint32_t)blend_bits || G.cur_color_mask != (uint32_t)color_mask) {
        G.pso_dirty = 1;
    }
    if (G.cur_depth_write != depth_write || G.cur_depth_cmp != depth_cmp ||
        G.cur_stencil_en != stencil_en || G.cur_stencil_op_bits != (uint32_t)stencil_op_bits ||
        G.cur_stencil_read_mask != (uint8_t)stencil_read_mask || G.cur_stencil_write_mask != (uint8_t)stencil_write_mask) {
        G.dss_dirty = 1;
    }
    G.cur_blend_bits         = (uint32_t)blend_bits;
    G.cur_color_mask         = (uint32_t)color_mask;
    G.cur_cull_mode          = cull_mode;
    G.cur_wireframe          = wireframe;
    G.cur_right_handed       = right_handed;
    G.cur_depth_write        = depth_write;
    G.cur_depth_cmp          = depth_cmp;
    G.cur_stencil_en         = stencil_en;
    G.cur_stencil_op_bits    = (uint32_t)stencil_op_bits;
    G.cur_stencil_read_mask  = (uint8_t)stencil_read_mask;
    G.cur_stencil_write_mask = (uint8_t)stencil_write_mask;
    G.cur_stencil_ref        = (uint32_t)stencil_ref;
}

HL_PRIM void HL_NAME(mtl_set_depth_bias)(double bias, double slope_bias, bool clamp) {
    G.depth_bias = (float)bias;
    G.depth_slope_bias = (float)slope_bias;
    G.depth_clamp = clamp ? 1 : 0;
}

HL_PRIM void HL_NAME(mtl_set_render_target)(int tex_id, int layer, int mip, int depth_id, int depth_binding) {
    if (tex_id <= 0) {
        dmtl_set_render_target_internal(1, 1, NULL, 0, 0, 0, depth_binding);
    } else {
        int tids[1] = { tex_id };
        dmtl_set_render_target_internal(0, 1, tids, layer, mip, depth_id, depth_binding);
    }
}

HL_PRIM void HL_NAME(mtl_set_render_targets)(vbyte *tids_i32, int count, int depth_id, int depth_binding) {
    if (!tids_i32 || count <= 0) {
        dmtl_set_render_target_internal(1, 1, NULL, 0, 0, 0, depth_binding);
        return;
    }
    if (count > DMTL_MAX_TARGETS) count = DMTL_MAX_TARGETS;
    dmtl_set_render_target_internal(0, count, (const int *)tids_i32, 0, 0, depth_id, depth_binding);
}

HL_PRIM void HL_NAME(mtl_set_depth_only)(int depth_id) {
    dmtl_set_render_target_internal(0, 0, NULL, 0, 0, depth_id, 2 /* DepthOnly */);
}

HL_PRIM void HL_NAME(mtl_clear)(int mask, double r, double g, double b, double a, double depth, int stencil) {
    dmtl_clear_internal(mask, (float)r, (float)g, (float)b, (float)a, depth, (uint32_t)stencil);
}

HL_PRIM void HL_NAME(mtl_set_scissor)(bool enabled, int x, int y, int w, int h) {
    dmtl_set_scissor_internal(enabled ? 1 : 0, x, y, w, h);
}

HL_PRIM void HL_NAME(mtl_set_uniforms)(int is_frag, int is_params, vbyte *data, int len) {
    if (is_frag) {
        if (is_params) dmtl_copy_uniform(&G.f_params,  &G.f_params_len,  &G.f_params_cap,  data, (uint32_t)len, &G.enc.dirty_f_params);
        else           dmtl_copy_uniform(&G.f_globals, &G.f_globals_len, &G.f_globals_cap, data, (uint32_t)len, &G.enc.dirty_f_globals);
    } else {
        if (is_params) dmtl_copy_uniform(&G.v_params,  &G.v_params_len,  &G.v_params_cap,  data, (uint32_t)len, &G.enc.dirty_v_params);
        else           dmtl_copy_uniform(&G.v_globals, &G.v_globals_len, &G.v_globals_cap, data, (uint32_t)len, &G.enc.dirty_v_globals);
    }
}

HL_PRIM void HL_NAME(mtl_set_texture)(int is_frag, int slot, int tex_id, int sampler_key) {
    if (slot < 0 || slot >= DMTL_MAX_TEX_SLOTS) return;
    if (is_frag) {
        G.f_tex_ids[slot] = tex_id;
        G.f_samp_keys[slot] = sampler_key;
        if (slot + 1 > G.f_tex_count) G.f_tex_count = slot + 1;
    } else {
        G.v_tex_ids[slot] = tex_id;
        G.v_samp_keys[slot] = sampler_key;
        if (slot + 1 > G.v_tex_count) G.v_tex_count = slot + 1;
    }
}

HL_PRIM void HL_NAME(mtl_set_ubo)(int is_frag, int slot, int buf_id) {
    if (slot < 0 || slot >= DMTL_MAX_UBO_SLOTS) return;
    if (is_frag) {
        G.f_ubo_ids[slot] = buf_id;
        if (slot + 1 > G.f_ubo_count) G.f_ubo_count = slot + 1;
    } else {
        G.v_ubo_ids[slot] = buf_id;
        if (slot + 1 > G.v_ubo_count) G.v_ubo_count = slot + 1;
    }
}

/*
 * Vertex layout packed as int32 array:
 *   header: [num_attrs, num_bufs]
 *   per-attr (5 ints): [attr_index, buf_index, fmt_code, offset, step_rate]
 *   per-buf  (3 ints): [buf_id, stride, step_rate]
 */
HL_PRIM void HL_NAME(mtl_set_vertex_layout)(vbyte *packed_i32) {
    if (!packed_i32) return;
    const int32_t *p = (const int32_t *)packed_i32;
    int na = p[0];
    int nb = p[1];
    if (na < 0) na = 0; if (na > DMTL_MAX_VATTRIBS) na = DMTL_MAX_VATTRIBS;
    if (nb < 0) nb = 0; if (nb > DMTL_MAX_VBUFFERS) nb = DMTL_MAX_VBUFFERS;
    memset(&G.cur_vlayout, 0, sizeof(G.cur_vlayout));
    G.cur_vlayout.num_attrs = na;
    G.cur_vlayout.num_bufs = nb;
    int k = 2;
    for (int i = 0; i < na; i++) {
        G.cur_vlayout.attrs[i].attr_index = (uint8_t)p[k++];
        G.cur_vlayout.attrs[i].buf_index  = (uint8_t)p[k++];
        G.cur_vlayout.attrs[i].fmt_code   = (uint8_t)p[k++];
        G.cur_vlayout.attrs[i].offset     = (uint16_t)p[k++];
        G.cur_vlayout.attrs[i].step_rate  = (uint8_t)p[k++];
    }
    G.cur_vb_count = nb;
    for (int b = 0; b < nb; b++) {
        G.cur_vb_ids[b]                 = p[k++];
        G.cur_vlayout.buf_strides[b]    = (uint16_t)p[k++];
        G.cur_vlayout.buf_step_rate[b]  = (uint8_t)p[k++];
    }
    G.pso_dirty = 1;
}

HL_PRIM void HL_NAME(mtl_draw_indexed)(int ibuf_id, bool is_32, int start_index, int num_triangles, int instances) {
    dmtl_draw_indexed_internal(ibuf_id, is_32 ? 1 : 0, start_index, num_triangles, instances);
}

HL_PRIM void HL_NAME(mtl_set_cache_path)(vbyte *path_utf8) {
    if (!path_utf8) return;
    dmtl_open_binary_archive((const char *)path_utf8);
}

HL_PRIM void HL_NAME(mtl_flush_cache)(void) {
    dmtl_flush_binary_archive();
}

HL_PRIM int HL_NAME(mtl_cache_hits)(void) { return G.archive_hits; }
HL_PRIM int HL_NAME(mtl_cache_compiled)(void) { return G.archive_compiled; }

#define TWIN _ABSTRACT(sdl_window)
DEFINE_PRIM(_BOOL,  mtl_init,              TWIN _I32 _I32 _BOOL);
DEFINE_PRIM(_VOID,  mtl_dispose,           _NO_ARG);
DEFINE_PRIM(_BOOL,  mtl_is_disposed,       _NO_ARG);
DEFINE_PRIM(_BYTES, mtl_device_name,       _NO_ARG);
DEFINE_PRIM(_BYTES, mtl_last_error,        _NO_ARG);
DEFINE_PRIM(_VOID,  mtl_set_vsync,         _BOOL);
DEFINE_PRIM(_VOID,  mtl_resize,            _I32 _I32);
DEFINE_PRIM(_VOID,  mtl_begin_frame,       _NO_ARG);
DEFINE_PRIM(_VOID,  mtl_end_frame,         _NO_ARG);
DEFINE_PRIM(_VOID,  mtl_present,           _NO_ARG);
DEFINE_PRIM(_I32,   mtl_alloc_buffer,      _I32 _I32);
DEFINE_PRIM(_VOID,  mtl_dispose_buffer,    _I32);
DEFINE_PRIM(_VOID,  mtl_upload_buffer,     _I32 _I32 _BYTES _I32 _I32);
DEFINE_PRIM(_VOID,  mtl_read_buffer,       _I32 _I32 _BYTES _I32 _I32);
DEFINE_PRIM(_I32,   mtl_alloc_texture,     _I32 _I32 _I32 _I32 _I32 _I32);
DEFINE_PRIM(_VOID,  mtl_dispose_texture,   _I32);
DEFINE_PRIM(_VOID,  mtl_upload_texture,    _I32 _I32 _I32 _I32 _I32 _BYTES _I32 _I32 _I32);
DEFINE_PRIM(_VOID,  mtl_generate_mipmaps,  _I32);
DEFINE_PRIM(_BOOL,  mtl_copy_texture,      _I32 _I32);
DEFINE_PRIM(_BOOL,  mtl_capture_pixels,    _I32 _I32 _I32 _I32 _I32 _I32 _I32 _BYTES _I32 _I32);
DEFINE_PRIM(_I32,   mtl_compile_shader,    _BYTES _BYTES);
DEFINE_PRIM(_VOID,  mtl_select_shader,     _I32);
DEFINE_PRIM(_VOID,  mtl_set_material,      _I32 _I32 _I32 _I32 _I32 _I32 _I32 _I32 _I32 _I32 _I32 _I32);
DEFINE_PRIM(_VOID,  mtl_set_depth_bias,    _F64 _F64 _BOOL);
DEFINE_PRIM(_VOID,  mtl_set_render_target, _I32 _I32 _I32 _I32 _I32);
DEFINE_PRIM(_VOID,  mtl_set_render_targets,_BYTES _I32 _I32 _I32);
DEFINE_PRIM(_VOID,  mtl_set_depth_only,    _I32);
DEFINE_PRIM(_VOID,  mtl_clear,             _I32 _F64 _F64 _F64 _F64 _F64 _I32);
DEFINE_PRIM(_VOID,  mtl_set_scissor,       _BOOL _I32 _I32 _I32 _I32);
DEFINE_PRIM(_VOID,  mtl_set_uniforms,      _I32 _I32 _BYTES _I32);
DEFINE_PRIM(_VOID,  mtl_set_texture,       _I32 _I32 _I32 _I32);
DEFINE_PRIM(_VOID,  mtl_set_ubo,           _I32 _I32 _I32);
DEFINE_PRIM(_VOID,  mtl_set_vertex_layout, _BYTES);
DEFINE_PRIM(_VOID,  mtl_draw_indexed,      _I32 _BOOL _I32 _I32 _I32);
DEFINE_PRIM(_VOID,  mtl_set_cache_path,    _BYTES);
DEFINE_PRIM(_VOID,  mtl_flush_cache,       _NO_ARG);
DEFINE_PRIM(_I32,   mtl_cache_hits,        _NO_ARG);
DEFINE_PRIM(_I32,   mtl_cache_compiled,    _NO_ARG);

#endif /* DOPAMINE_HL_NATIVE */

/* ========================================================================= */
/* Offscreen Native Metal Self-Test (used by native/tests/test_native.c)     */
/* ========================================================================= */

int dopamine_metal_self_test(void) {
    @autoreleasepool {
        char arch_path[128];
        snprintf(arch_path, sizeof(arch_path), "/tmp/dmtl_selftest_%d.binarchive", (int)[[NSProcessInfo processInfo] processIdentifier]);
        remove(arch_path);
        dmtl_open_binary_archive(arch_path);
        if (!dmtl_core_init_device()) {
            g_pending_archive_path[0] = '\0';
            return 1; /* No Metal device (sandboxed/headless) */
        }

        const char *vs =
            "#include <metal_stdlib>\nusing namespace metal;\n"
            "struct s_in { float2 pos [[attribute(0)]]; float2 uv [[attribute(1)]]; };\n"
            "struct s_out { float4 _pos [[position]]; float2 v_uv [[user(loc0)]]; };\n"
            "vertex s_out vertex_main(s_in _in [[stage_in]], constant float4 *vertexParams [[buffer(9)]]) {\n"
            "  s_out _out; _out._pos = float4(_in.pos.x, _in.pos.y * vertexParams[0].x, 0.0f, 1.0f); _out.v_uv = _in.uv; return _out;\n"
            "}\n";
        const char *fs =
            "#include <metal_stdlib>\nusing namespace metal;\n"
            "struct s_in { float4 _pos [[position]]; float2 v_uv [[user(loc0)]]; };\n"
            "struct s_out { float4 c0 [[color(0)]]; };\n"
            "fragment s_out fragment_main(s_in _in [[stage_in]], constant float4 *fragmentParams [[buffer(9)]],\n"
            "  array<texture2d<float>, 1> fragmentTextures [[texture(0)]], array<sampler, 1> fragmentSamplers [[sampler(0)]]) {\n"
            "  s_out _out; _out.c0 = fragmentTextures[0].sample(fragmentSamplers[0], _in.v_uv) * fragmentParams[0]; return _out;\n"
            "}\n";

        int sh = dmtl_compile_shader(vs, fs);
        if (sh <= 0) { dmtl_core_dispose(); return -2; }

        int rt = dmtl_alloc_texture(16, 16, 1, 1, DMTL_FMT_RGBA8, 8);
        int ds = dmtl_alloc_texture(16, 16, 1, 1, DMTL_FMT_DEPTH32F_S8, 0);
        int src_tex = dmtl_alloc_texture(4, 4, 1, 1, DMTL_FMT_RGBA8, 0);
        if (rt <= 0 || ds <= 0 || src_tex <= 0) { dmtl_core_dispose(); return -3; }

        uint8_t white[4 * 4 * 4];
        memset(white, 255, sizeof(white));
        dmtl_upload_texture(src_tex, 0, 0, 4, 4, white, 16, sizeof(white));

        /* Fullscreen quad (2 triangles) */
        float verts[4 * 4] = {
            -1.f, -1.f, 0.f, 1.f,
             1.f, -1.f, 1.f, 1.f,
             1.f,  1.f, 1.f, 0.f,
            -1.f,  1.f, 0.f, 0.f
        };
        uint16_t idxs[6] = { 0, 1, 2, 0, 2, 3 };
        int vb = dmtl_alloc_buffer(sizeof(verts), 1);
        int ib = dmtl_alloc_buffer(sizeof(idxs), 2);
        dmtl_upload_buffer(vb, 0, verts, sizeof(verts));
        dmtl_upload_buffer(ib, 0, idxs, sizeof(idxs));

        int tids[1] = { rt };
        dmtl_set_render_target_internal(0, 1, tids, 0, 0, ds, 0);
        dmtl_clear_internal(DMTL_CLEAR_COLOR | DMTL_CLEAR_DEPTH | DMTL_CLEAR_STENCIL, 0.0f, 0.0f, 0.0f, 1.0f, 1.0, 0);

        G.cur_shader_id = sh;
        G.cur_blend_bits = (0) | (1 << 4) | (0 << 8) | (1 << 12); /* One, Zero */
        G.cur_color_mask = 15;
        G.cur_cull_mode = 0;
        G.cur_wireframe = 0;
        G.cur_depth_write = 0;
        G.cur_depth_cmp = 0;
        G.cur_stencil_en = 0;

        memset(&G.cur_vlayout, 0, sizeof(G.cur_vlayout));
        G.cur_vlayout.num_attrs = 2;
        G.cur_vlayout.num_bufs = 1;
        G.cur_vlayout.attrs[0] = (DmtlAttrDesc){ 0, 0, 2, 0, 0, 16, 0, {0} };
        G.cur_vlayout.attrs[1] = (DmtlAttrDesc){ 1, 0, 2, 0, 8, 16, 0, {0} };
        G.cur_vlayout.buf_strides[0] = 16;
        G.cur_vb_count = 1;
        G.cur_vb_ids[0] = vb;

        float vp[4] = { 1.0f, 0.0f, 0.0f, 0.0f };
        float fp[4] = { 0.25f, 0.50f, 1.0f, 1.0f };
        dmtl_copy_uniform(&G.v_params, &G.v_params_len, &G.v_params_cap, vp, sizeof(vp), &G.enc.dirty_v_params);
        dmtl_copy_uniform(&G.f_params, &G.f_params_len, &G.f_params_cap, fp, sizeof(fp), &G.enc.dirty_f_params);
        G.f_tex_ids[0] = src_tex;
        G.f_samp_keys[0] = 0;
        G.f_tex_count = 1;

        /* Test 1: draw colored quad + verify readback */
        dmtl_draw_indexed_internal(ib, 0, 0, 2, 1);

        /* Test 2: overwrite same dynamic buffer mid-command-buffer (orphan versioning check) with scissor */
        dmtl_set_scissor_internal(1, 0, 0, 4, 4);
        float fp2[4] = { 1.0f, 0.0f, 0.0f, 1.0f };
        dmtl_copy_uniform(&G.f_params, &G.f_params_len, &G.f_params_cap, fp2, sizeof(fp2), &G.enc.dirty_f_params);
        dmtl_upload_buffer(vb, 0, verts, sizeof(verts));
        dmtl_draw_indexed_internal(ib, 0, 0, 2, 1);

        uint8_t out[16 * 16 * 4];
        memset(out, 0, sizeof(out));
        int ok = dmtl_capture_pixels(rt, 0, 0, 0, 0, 16, 16, out, 16 * 4);
        if (!ok) { dmtl_core_dispose(); return -4; }

        /* Pixel (1,1) inside scissor should be red (255,0,0,255) */
        const uint8_t *p_in = out + (1 * 16 + 1) * 4;
        /* Pixel (10,10) outside scissor should be (64,128,255,255) */
        const uint8_t *p_out = out + (10 * 16 + 10) * 4;
        if (p_in[0] < 250 || p_in[1] > 5 || p_in[2] > 5 || p_in[3] < 250) { dmtl_core_dispose(); return -5; }
        if (abs((int)p_out[0] - 64) > 2 || abs((int)p_out[1] - 128) > 2 || p_out[2] < 250 || p_out[3] < 250) { dmtl_core_dispose(); return -6; }

        /* Test 3: DMTL_FMT_ABGR4 upload, capturePixels unpack, and GPU shader sampling channel order */
        int abgr4_tex = dmtl_alloc_texture(4, 4, 1, 1, DMTL_FMT_ABGR4, 0);
        if (abgr4_tex <= 0) { dmtl_core_dispose(); return -7; }
        uint8_t rgba_in[4 * 4 * 4];
        for (int i = 0; i < 16; i++) {
            rgba_in[i * 4 + 0] = 255; /* R = 0xF */
            rgba_in[i * 4 + 1] = 136; /* G = 0x8 */
            rgba_in[i * 4 + 2] = 51;  /* B = 0x3 */
            rgba_in[i * 4 + 3] = 204; /* A = 0xC */
        }
        dmtl_upload_texture(abgr4_tex, 0, 0, 4, 4, rgba_in, 16, sizeof(rgba_in));
        uint8_t abgr4_read[4 * 4 * 4];
        memset(abgr4_read, 0, sizeof(abgr4_read));
        if (!dmtl_capture_pixels(abgr4_tex, 0, 0, 0, 0, 4, 4, abgr4_read, 16)) { dmtl_core_dispose(); return -8; }
        if (abs((int)abgr4_read[0] - 255) > 2 || abs((int)abgr4_read[1] - 136) > 2 ||
            abs((int)abgr4_read[2] - 51)  > 2 || abs((int)abgr4_read[3] - 204) > 2) {
            dmtl_core_dispose();
            return -9;
        }
        dmtl_set_scissor_internal(0, 0, 0, 0, 0);
        float fp_id[4] = { 1.0f, 1.0f, 1.0f, 1.0f };
        dmtl_copy_uniform(&G.f_params, &G.f_params_len, &G.f_params_cap, fp_id, sizeof(fp_id), &G.enc.dirty_f_params);
        G.f_tex_ids[0] = abgr4_tex;
        dmtl_draw_indexed_internal(ib, 0, 0, 2, 1);
        memset(out, 0, sizeof(out));
        ok = dmtl_capture_pixels(rt, 0, 0, 0, 0, 16, 16, out, 16 * 4);
        dmtl_core_dispose();
        if (!ok) return -10;
        const uint8_t *p_abgr = out + (8 * 16 + 8) * 4;
        if (abs((int)p_abgr[0] - 255) > 2 || abs((int)p_abgr[1] - 136) > 2 ||
            abs((int)p_abgr[2] - 51)  > 2 || abs((int)p_abgr[3] - 204) > 2) {
            fprintf(stderr, "[dopamine-metal] ABGR4 sample mismatch: got (%u,%u,%u,%u) want (255,136,51,204)\n",
                    p_abgr[0], p_abgr[1], p_abgr[2], p_abgr[3]);
            remove(arch_path);
            g_pending_archive_path[0] = '\0';
            return -11;
        }

        /* Test 4: MTLBinaryArchive reload & warm cache hit (also exercises g_pending_archive_path init) */
        if (@available(macOS 11.0, *)) {
            if (!dmtl_core_init_device()) { remove(arch_path); g_pending_archive_path[0] = '\0'; return -12; }
            int sh2 = dmtl_compile_shader(vs, fs);
            int rt2 = dmtl_alloc_texture(16, 16, 1, 1, DMTL_FMT_RGBA8, 8);
            int ds2 = dmtl_alloc_texture(16, 16, 1, 1, DMTL_FMT_DEPTH32F_S8, 0);
            int vb2 = dmtl_alloc_buffer(sizeof(verts), 1);
            int ib2 = dmtl_alloc_buffer(sizeof(idxs), 2);
            int src2 = dmtl_alloc_texture(4, 4, 1, 1, DMTL_FMT_RGBA8, 0);
            dmtl_upload_buffer(vb2, 0, verts, sizeof(verts));
            dmtl_upload_buffer(ib2, 0, idxs, sizeof(idxs));
            dmtl_upload_texture(src2, 0, 0, 4, 4, white, 16, sizeof(white));
            int tids2[1] = { rt2 };
            dmtl_set_render_target_internal(0, 1, tids2, 0, 0, ds2, 0);
            G.cur_shader_id = sh2;
            G.cur_blend_bits = (0) | (1 << 4) | (0 << 8) | (1 << 12);
            G.cur_color_mask = 15;
            memset(&G.cur_vlayout, 0, sizeof(G.cur_vlayout));
            G.cur_vlayout.num_attrs = 2;
            G.cur_vlayout.num_bufs = 1;
            G.cur_vlayout.attrs[0] = (DmtlAttrDesc){ 0, 0, 2, 0, 0, 16, 0, {0} };
            G.cur_vlayout.attrs[1] = (DmtlAttrDesc){ 1, 0, 2, 0, 8, 16, 0, {0} };
            G.cur_vlayout.buf_strides[0] = 16;
            G.cur_vb_count = 1;
            G.cur_vb_ids[0] = vb2;
            dmtl_copy_uniform(&G.v_params, &G.v_params_len, &G.v_params_cap, vp, sizeof(vp), &G.enc.dirty_v_params);
            dmtl_copy_uniform(&G.f_params, &G.f_params_len, &G.f_params_cap, fp_id, sizeof(fp_id), &G.enc.dirty_f_params);
            G.f_tex_ids[0] = src2;
            G.f_samp_keys[0] = 0;
            G.f_tex_count = 1;
            dmtl_draw_indexed_internal(ib2, 0, 0, 2, 1);
            int hits = G.archive_hits;
            int comp = G.archive_compiled;
            dmtl_core_dispose();
            remove(arch_path);
            g_pending_archive_path[0] = '\0';
            if (hits < 1 || comp != 0) {
                fprintf(stderr, "[dopamine-metal] binary archive warm hit failed: hits=%d compiled=%d\n", hits, comp);
                return -13;
            }
        } else {
            remove(arch_path);
            g_pending_archive_path[0] = '\0';
        }

        /* Test 5: Ensure repeated alloc + upload + dispose does not leak MTLBuffers into outer autorelease pool */
        if (!dmtl_core_init_device()) return -14;
        uint8_t *scratch = (uint8_t *)malloc(256 * 1024);
        if (!scratch) { dmtl_core_dispose(); return -15; }
        memset(scratch, 0x5A, 256 * 1024);
        task_vm_info_data_t vm0 = {0}, vm1 = {0};
        mach_msg_type_number_t vc = TASK_VM_INFO_COUNT;
        task_info(mach_task_self(), TASK_VM_INFO, (task_info_t)&vm0, &vc);
        for (int i = 0; i < 256; i++) {
            int tb = dmtl_alloc_buffer(256 * 1024, 1);
            if (tb <= 0) { free(scratch); dmtl_core_dispose(); return -16; }
            dmtl_upload_buffer(tb, 0, scratch, 256 * 1024);
            dmtl_dispose_buffer(tb);
        }
        vc = TASK_VM_INFO_COUNT;
        task_info(mach_task_self(), TASK_VM_INFO, (task_info_t)&vm1, &vc);
        free(scratch);
        dmtl_core_dispose();
        if (vm1.phys_footprint > vm0.phys_footprint + 24ULL * 1024ULL * 1024ULL) {
            fprintf(stderr, "[dopamine-metal] buffer upload autorelease leak: +%.1f MiB across 64 MiB churn\n",
                    (double)(vm1.phys_footprint - vm0.phys_footprint) / (1024.0 * 1024.0));
            return -17;
        }
        return 0;
    }
}
