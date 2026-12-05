"""Cross-platform HashLink 1.15 runtime patcher & native AOT library builder.

Applies DopamineBH performance & stability patches to a staged copy of HashLink 1.15 source:
  1. Cross-platform parallel GC mark threads (up to 8, auto-scaled on macOS/Linux/Windows,
     plus Apple Silicon P-core QoS QOS_CLASS_USER_INTERACTIVE on mark worker threads).
  2. Configurable GC heap floor (HL_GC_MIN_BASE, default 96 MiB) and page cap (HL_GC_PAGE_CAP,
     default 64 KiB) to eliminate mid-match GC thrashing & stop-the-world micro-freezes.
  3. Free-list first-open page filling (HL_GC_FILL) to reduce allocator fragmentation.
  4. Monotonic nanosecond GC mark time telemetry (hl_gc_mark_stats) on macOS, Linux, and Windows.
  5. hl_blocking(true/false) around stat() and fopen() so disk I/O never stalls GC stop-the-world.
  6. Optional VORBIS-free build for fmt.c when libvorbis isn't installed (Brawlhalla uses Wwise).

Compiles native static/archive libraries for HL/C AOT linking (`libhl.a` + `libhl_libs.a`)
with clang -O3 on macOS (arm64/x86_64) & Linux, or MSVC /O2 on Windows.
"""
from __future__ import annotations

import hashlib
import os
import platform
import shlex
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def _replace_once(path: Path, old: str, new: str, label: str) -> None:
    text = path.read_text(encoding="utf-8")
    # Normalize CRLF to LF for reliable cross-platform patching
    norm = text.replace("\r\n", "\n")
    old_n = old.replace("\r\n", "\n")
    if norm.count(old_n) != 1:
        raise RuntimeError(f"hashlink patch '{label}' failed in {path.name}: expected 1 match, got {norm.count(old_n)}")
    norm = norm.replace(old_n, new, 1)
    path.write_text(norm, encoding="utf-8", newline="\n")


def patch_hashlink_tree(src_orig: Path, staged: Path) -> Path:
    if staged.exists():
        shutil.rmtree(staged)
    shutil.copytree(src_orig, staged)

    gc_c = staged / "src" / "gc.c"
    hl_h = staged / "src" / "hl.h"
    alloc_c = staged / "src" / "allocator.c"
    sys_c = staged / "src" / "std" / "sys.c"
    file_c = staged / "src" / "std" / "file.c"
    rand_c = staged / "src" / "std" / "random.c"
    thread_c = staged / "src" / "std" / "thread.c"
    ui_win_c = staged / "libs" / "ui" / "ui_win.c"
    fmt_c = staged / "libs" / "fmt" / "fmt.c"
    sdl_gl_c = staged / "libs" / "sdl" / "gl.c"

    # 0. Allow Clang/LLVM on Windows (MSYS2 CLANG64) to use native Win32 wchar_t + <windows.h>
    _replace_once(
        hl_h,
        "#if defined(HL_WIN) && !defined(HL_LLVM)",
        "#if defined(HL_WIN)",
        "hl_win_llvm_uchar",
    )
    _replace_once(
        hl_h,
        "#ifdef HL_64\n"
        "#\tdefine HL_WSIZE 8\n"
        "#\tdefine IS_64\t1\n"
        "#\tifdef HL_VCC\n"
        "#\t\tdefine _PTR_FMT\tL\"%IX\"\n"
        "#\telse\n"
        "#\t\tdefine _PTR_FMT\tu\"%lX\"\n"
        "#\tendif\n"
        "#else\n"
        "#\tdefine HL_WSIZE 4\n"
        "#\tdefine IS_64\t0\n"
        "#\tifdef HL_VCC\n"
        "#\t\tdefine _PTR_FMT\tL\"%IX\"\n"
        "#\telse\n"
        "#\t\tdefine _PTR_FMT\tu\"%X\"\n"
        "#\tendif\n"
        "#endif",
        "#ifdef HL_64\n"
        "#\tdefine HL_WSIZE 8\n"
        "#\tdefine IS_64\t1\n"
        "#\tif defined(HL_VCC) || defined(HL_WIN)\n"
        "#\t\tdefine _PTR_FMT\tL\"%IX\"\n"
        "#\telse\n"
        "#\t\tdefine _PTR_FMT\tu\"%lX\"\n"
        "#\tendif\n"
        "#else\n"
        "#\tdefine HL_WSIZE 4\n"
        "#\tdefine IS_64\t0\n"
        "#\tif defined(HL_VCC) || defined(HL_WIN)\n"
        "#\t\tdefine _PTR_FMT\tL\"%IX\"\n"
        "#\telse\n"
        "#\t\tdefine _PTR_FMT\tu\"%X\"\n"
        "#\tendif\n"
        "#endif",
        "hl_win_ptr_fmt",
    )

    # 0b. Guard MSVC SEH __try/__except in thread.c and lvalue cast in ui_win.c for Windows Clang
    _replace_once(
        thread_c,
        "    __try{\n"
        "        RaiseException(MS_VC_EXCEPTION, 0, sizeof(info) / sizeof(ULONG_PTR), (ULONG_PTR*)&info);\n"
        "    }\n"
        "    __except (EXCEPTION_EXECUTE_HANDLER){\n"
        "    }",
        "#ifdef HL_VCC\n"
        "    __try{\n"
        "        RaiseException(MS_VC_EXCEPTION, 0, sizeof(info) / sizeof(ULONG_PTR), (ULONG_PTR*)&info);\n"
        "    }\n"
        "    __except (EXCEPTION_EXECUTE_HANDLER){\n"
        "    }\n"
        "#else\n"
        "    (void)info;\n"
        "#endif",
        "thread_win_seh",
    )
    if ui_win_c.exists():
        _replace_once(
            ui_win_c,
            "\t\t\t\t*--(int_val*)regs.Rsp = regs.Rip;\n"
            "\t\t\t\t*--(int_val*)regs.Rsp = regs.Rsp;",
            "\t\t\t\tregs.Rsp -= sizeof(int_val); *(int_val*)regs.Rsp = regs.Rip;\n"
            "\t\t\t\tregs.Rsp -= sizeof(int_val); *(int_val*)regs.Rsp = regs.Rsp;",
            "ui_win_rsp_cast",
        )

    # 0c. Enable Win32 mbedTLS threading mutex callbacks under Clang/MinGW (_WIN32), not only MSVC (_MSC_VER).
    # mbedtls_user_config.h enables MBEDTLS_THREADING_ALT under _WIN32; without these callbacks, every TLS
    # connection fails with MBEDTLS_ERR_THREADING_BAD_INPUT_DATA.
    ssl_c = staged / "libs" / "ssl" / "ssl.c"
    if ssl_c.exists():
        _replace_once(
            ssl_c,
            "#if _MSC_VER\n\nstatic void threading_mutex_init_alt",
            "#ifdef _WIN32\n\nstatic void threading_mutex_init_alt",
            "ssl_win32_threading_funcs",
        )
        _replace_once(
            ssl_c,
            "#if _MSC_VER\n\tmbedtls_threading_set_alt",
            "#ifdef _WIN32\n\tmbedtls_threading_set_alt",
            "ssl_win32_threading_init",
        )

    # 1. Cross-platform GC mark telemetry headers + monotonic timer
    _replace_once(
        gc_c,
        '#include "hl.h"',
        '#include "hl.h"\n'
        "#if defined(__APPLE__)\n"
        "#include <mach/mach_time.h>\n"
        "#include <pthread.h>\n"
        "#include <unistd.h>\n"
        "#elif !defined(HL_WIN)\n"
        "#include <time.h>\n"
        "#include <unistd.h>\n"
        "#endif\n"
        "static double dopamine_gc_now_sec(void) {\n"
        "#if defined(HL_WIN)\n"
        "    LARGE_INTEGER q, f; QueryPerformanceCounter(&q); QueryPerformanceFrequency(&f);\n"
        "    return (double)q.QuadPart / (double)f.QuadPart;\n"
        "#elif defined(__APPLE__)\n"
        "    static mach_timebase_info_data_t tb = {0,0};\n"
        "    if( tb.denom == 0 ) mach_timebase_info(&tb);\n"
        "    return (double)mach_absolute_time() * (double)tb.numer / (double)tb.denom * 1e-9;\n"
        "#else\n"
        "    struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts);\n"
        "    return (double)ts.tv_sec + (double)ts.tv_nsec * 1e-9;\n"
        "#endif\n"
        "}",
        "gc_headers",
    )

    # 2. Raise GC_MAX_MARK_THREADS to 8, default 4, auto-scale on ALL OSes
    _replace_once(gc_c, "#\tdefine GC_MAX_MARK_THREADS 4", "#\tdefine GC_MAX_MARK_THREADS 8", "gc_max_threads")
    _replace_once(gc_c, "static int gc_mark_threads = GC_MAX_MARK_THREADS;", "static int gc_mark_threads = 4;", "gc_def_threads")
    _replace_once(
        gc_c,
        "\t\tif( gc_mark_threads > GC_MAX_MARK_THREADS ) gc_mark_threads = GC_MAX_MARK_THREADS;\n\t}\n",
        "\t\tif( gc_mark_threads > GC_MAX_MARK_THREADS ) gc_mark_threads = GC_MAX_MARK_THREADS;\n\t}\n"
        "\telse {\n"
        "#if defined(HL_WIN)\n"
        "\t\tSYSTEM_INFO si; GetSystemInfo(&si); int cpus = (int)si.dwNumberOfProcessors;\n"
        "#else\n"
        "\t\tlong cpus_l = sysconf(_SC_NPROCESSORS_ONLN); int cpus = cpus_l > 0 ? (int)cpus_l : 4;\n"
        "#endif\n"
        "\t\tint half = cpus / 2;\n"
        "\t\tif( half > gc_mark_threads ) gc_mark_threads = half > GC_MAX_MARK_THREADS ? GC_MAX_MARK_THREADS : half;\n"
        "\t}\n",
        "gc_auto_threads",
    )

    # 3. Pin GC mark worker threads to Apple Silicon P-cores / high priority
    _replace_once(
        gc_c,
        "\tgc_mthread *inf = &mark_threads[index];\n\twhile( true ) {",
        "\tgc_mthread *inf = &mark_threads[index];\n"
        "#if defined(__APPLE__)\n"
        "\tpthread_set_qos_class_self_np(QOS_CLASS_USER_INTERACTIVE, 0);\n"
        "#elif defined(HL_WIN)\n"
        "\t{ char *prio = getenv(\"HL_GC_THREAD_PRIORITY\"); int p = prio ? atoi(prio) : 0; if( p != 0 ) SetThreadPriority(GetCurrentThread(), p); }\n"
        "#endif\n"
        "\twhile( true ) {",
        "gc_thread_qos",
    )

    # 4. GC heap floor (default 96 MiB) to stop frequent mid-match major collections
    _replace_once(
        gc_c,
        "\tif( (m > gc_stats.pages_total_memory * gc_mark_threshold || b > gc_stats.pages_blocks * gc_mark_threshold || (gc_flags & GC_FORCE_MAJOR)) && gc_is_active )",
        "\tstatic int64 min_base = -1;\n"
        "\tif( min_base < 0 ) {\n"
        "\t\tchar *base = getenv(\"HL_GC_MIN_BASE\");\n"
        "\t\tmin_base = base ? (int64)strtoll(base, NULL, 10) : ((int64)96 << 20);\n"
        "\t\tif( min_base < 0 ) min_base = 0;\n"
        "\t}\n"
        "\tint64 mem_base = gc_stats.pages_total_memory < min_base ? min_base : gc_stats.pages_total_memory;\n"
        "\tint64 block_base = gc_stats.pages_blocks;\n"
        "\tif( gc_stats.pages_total_memory > 0 && mem_base > gc_stats.pages_total_memory )\n"
        "\t\tblock_base = (int64)((double)block_base * mem_base / gc_stats.pages_total_memory);\n"
        "\tif( (m > mem_base * gc_mark_threshold || b > block_base * gc_mark_threshold || (gc_flags & GC_FORCE_MAJOR)) && gc_is_active )",
        "gc_min_base",
    )

    # 5. GC mark timing stats (hl_gc_mark_stats)
    _replace_once(gc_c, "} gc_stats = {0};", "} gc_stats = {0};\nstatic double gc_mark_seconds = 0.0;", "gc_mark_decl")
    _replace_once(
        gc_c,
        "\tgc_stop_world(true);\n\tgc_mark();\n\tgc_stop_world(false);\n\tdt = TIMESTAMP() - time;",
        "\tdouble mark_t0 = dopamine_gc_now_sec();\n"
        "\tgc_stop_world(true);\n\tgc_mark();\n\tgc_stop_world(false);\n\tdt = TIMESTAMP() - time;\n"
        "\tgc_mark_seconds += dopamine_gc_now_sec() - mark_t0;",
        "gc_mark_time",
    )
    _replace_once(
        gc_c,
        "HL_API void hl_gc_enable( bool b ) {",
        "HL_API void hl_gc_mark_stats( double *count, double *seconds ) {\n"
        "\t*count = (double)gc_stats.mark_count;\n"
        "\t*seconds = gc_mark_seconds;\n"
        "}\n\nHL_API void hl_gc_enable( bool b ) {",
        "gc_mark_api",
    )
    _replace_once(
        gc_c,
        "DEFINE_PRIM(_VOID, gc_stats, _REF(_F64) _REF(_F64) _REF(_F64));",
        "DEFINE_PRIM(_VOID, gc_stats, _REF(_F64) _REF(_F64) _REF(_F64));\n"
        "DEFINE_PRIM(_VOID, gc_mark_stats, _REF(_F64) _REF(_F64));",
        "gc_mark_prim",
    )

    # 6. Allocator page cap (default 64 KiB) + first-open fill
    _replace_once(
        alloc_c,
        "\t\twhile( num_pages > 8 && (size<<1) / block <= GC_PAGE_SIZE ) {",
        "\t\tstatic int page_cap = -1;\n"
        "\t\tif( page_cap < 0 ) {\n"
        "\t\t\tchar *cap = getenv(\"HL_GC_PAGE_CAP\");\n"
        "\t\t\tpage_cap = cap ? atoi(cap) : 65536;\n"
        "\t\t\tif( page_cap < 0 ) page_cap = 0;\n"
        "\t\t}\n"
        "\t\twhile( num_pages > 8 && (size<<1) / block <= GC_PAGE_SIZE && (page_cap == 0 || (size<<1) <= page_cap) ) {",
        "alloc_page_cap",
    )
    _replace_once(
        alloc_c,
        "\tfl_cursor nblocks = (fl_cursor)(size >> GC_SBITS[part]);\n"
        "\tint bid = -1;\n"
        "\twhile( ph ) {\n"
        "\t\tp = &ph->alloc;\n"
        "\t\tif( p->need_flush )\n"
        "\t\t\tflush_free_list(ph);\n"
        "\t\tgc_freelist *fl = &p->free;\n"
        "\t\tint k;",
        "\tfl_cursor nblocks = (fl_cursor)(size >> GC_SBITS[part]);\n"
        "\tint bid = -1;\n"
        "\tstatic int fill = -1;\n"
        "\tif( fill < 0 ) { char *f = getenv(\"HL_GC_FILL\"); fill = f && atoi(f) > 0 ? 1 : 0; }\n"
        "\tgc_pheader *first_open = NULL;\n"
        "\twhile( ph ) {\n"
        "\t\tp = &ph->alloc;\n"
        "\t\tif( p->need_flush )\n"
        "\t\t\tflush_free_list(ph);\n"
        "\t\tgc_freelist *fl = &p->free;\n"
        "\t\tif( fill && !first_open && fl->current < fl->count ) first_open = ph;\n"
        "\t\tint k;",
        "alloc_fill_decl",
    )
    _replace_once(
        alloc_c,
        "\tp->sizes[bid] = (unsigned char)nblocks;\n\tgc_free_pages[pid] = ph;\n\treturn ptr;",
        "\tp->sizes[bid] = (unsigned char)nblocks;\n"
        "\tgc_free_pages[pid] = (first_open && first_open != ph) ? first_open : ph;\n\treturn ptr;",
        "alloc_fill_set",
    )
    _replace_once(
        alloc_c,
        "\t\tph = gc_allocator_new_page(pid, GC_SIZES[part], psize, kind, true);",
        "\t\tfirst_open = NULL;\n\t\tph = gc_allocator_new_page(pid, GC_SIZES[part], psize, kind, true);",
        "alloc_fill_new",
    )

    # 7. Non-blocking stat() / fopen() wrt GC stop-the-world + optional RNG seed
    _replace_once(
        sys_c,
        "\tpstat st;\n\treturn stat((pchar*)path,&st) == 0;",
        "\tpstat st;\n\thl_blocking(true);\n\tbool found = stat((pchar*)path,&st) == 0;\n\thl_blocking(false);\n\treturn found;",
        "sys_exists_blocking",
    )
    _replace_once(
        file_c,
        "\tFILE *f = fopen((uchar*)name,USTR(\"rb\"));\n#	else\n\tFILE *f = fopen((char*)name,\"rb\");\n#	endif\n\tif( f == NULL )\n\t\treturn NULL;\n\thl_blocking(true);",
        "\thl_blocking(true);\n\tFILE *f = fopen((uchar*)name,USTR(\"rb\"));\n#	else\n\thl_blocking(true);\n\tFILE *f = fopen((char*)name,\"rb\");\n#	endif\n\tif( f == NULL ) { hl_blocking(false); return NULL; }",
        "file_contents_blocking",
    )
    _replace_once(
        rand_c,
        "\thl_rnd_set_seed(r,time ^ (pid | (pid << 16)));",
        "\t{ char *seed = getenv(\"HL_RANDOM_SEED\"); if( seed && *seed ) { time = (unsigned int)atoi(seed); pid = 0; } }\n"
        "\thl_rnd_set_seed(r,time ^ (pid | (pid << 16)));",
        "random_seed",
    )

    # 8. Optional Vorbis-free fmt.c guard (so macOS/Linux builds without libvorbis)
    _replace_once(
        fmt_c,
        "#include <vorbis/vorbisfile.h>",
        "#ifndef DOPAMINE_NO_VORBIS\n#include <vorbis/vorbisfile.h>\n#endif",
        "fmt_vorbis_inc",
    )
    _replace_once(
        fmt_c,
        "typedef struct _fmt_ogg fmt_ogg;",
        "#ifndef DOPAMINE_NO_VORBIS\ntypedef struct _fmt_ogg fmt_ogg;",
        "fmt_vorbis_start",
    )
    _replace_once(
        fmt_c,
        "DEFINE_PRIM(_I32, ogg_read, _OGG _BYTES _I32 _I32);",
        "DEFINE_PRIM(_I32, ogg_read, _OGG _BYTES _I32 _I32);\n"
        "#else\n"
        "typedef struct _fmt_ogg { void (*finalize)(struct _fmt_ogg *); } fmt_ogg;\n"
        "HL_PRIM fmt_ogg *HL_NAME(ogg_open)(char *b, int s) { (void)b; (void)s; return NULL; }\n"
        "HL_PRIM void HL_NAME(ogg_info)(fmt_ogg *o, int *br, int *fr, int *sa, int *ch) { (void)o; *br=0;*fr=0;*sa=0;*ch=0; }\n"
        "HL_PRIM int HL_NAME(ogg_tell)(fmt_ogg *o) { (void)o; return 0; }\n"
        "HL_PRIM bool HL_NAME(ogg_seek)(fmt_ogg *o, int s) { (void)o; (void)s; return false; }\n"
        "HL_PRIM int HL_NAME(ogg_read)(fmt_ogg *o, char *out, int s, int f) { (void)o;(void)out;(void)s;(void)f; return 0; }\n"
        "#define _OGG _ABSTRACT(fmt_ogg)\n"
        "DEFINE_PRIM(_OGG, ogg_open, _BYTES _I32);\n"
        "DEFINE_PRIM(_VOID, ogg_info, _OGG _REF(_I32) _REF(_I32) _REF(_I32) _REF(_I32));\n"
        "DEFINE_PRIM(_I32, ogg_tell, _OGG);\n"
        "DEFINE_PRIM(_BOOL, ogg_seek, _OGG _I32);\n"
        "DEFINE_PRIM(_I32, ogg_read, _OGG _BYTES _I32 _I32);\n"
        "#endif",
        "fmt_vorbis_end",
    )

    # 9. HashLink's Linux libs/sdl/gl.c includes <GL/glu.h> solely for <GL/gl.h> (zero glu* calls).
    # Switching to <GL/gl.h> avoids requiring mesa-libGLU-devel on Fedora/Ubuntu/immutable Linux.
    if sdl_gl_c.exists():
        _replace_once(
            sdl_gl_c,
            "#\tinclude <GL/glu.h>",
            "#\tinclude <GL/gl.h>",
            "sdl_gl_no_glu",
        )

    return staged


def _compile_one(cmd: list[str]) -> tuple[int, str]:
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    return res.returncode, res.stdout


def _sdl2_cflags() -> list[str]:
    from pipeline import platforms
    return platforms.current().sdl2_cflags()


def _cc_supports_flag(cc: str, flag: str) -> bool:
    try:
        res = subprocess.run(
            [cc, "-x", "c", flag, "-fsyntax-only", "-"],
            input="int _dopamine_flag_probe;\n",
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        return res.returncode == 0
    except OSError:
        return False


def build_native_hl_static(src_orig: Path, out_dir: Path, arch: str | None = None) -> dict[str, Path]:
    """Patch HashLink 1.15 and compile static libhl.a + libhl_libs.a for HL/C native AOT linking."""
    from pipeline import platforms

    out_dir.mkdir(parents=True, exist_ok=True)
    staged = out_dir / "hl-src-patched"
    obj_dir = out_dir / "obj"
    libhl_a = out_dir / "libhl.a"
    libs_a = out_dir / "libhl_libs.a"
    patch_stamp = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    stamp_file = out_dir / ".patch-stamp"

    if (
        libhl_a.exists()
        and libs_a.exists()
        and (staged / "src" / "hl.h").is_file()
        and stamp_file.is_file()
        and stamp_file.read_text(encoding="utf-8").strip() == patch_stamp
    ):
        return {"src": staged, "libhl": libhl_a, "libs": libs_a}

    patch_hashlink_tree(src_orig, staged)
    obj_dir.mkdir(parents=True, exist_ok=True)

    plat = platforms.current()
    arch = arch or platform.machine()
    cc = plat.c_compiler()
    cxx = plat.cxx_compiler()
    base_flags = plat.hashlink_base_flags(staged, arch)

    # 1. Core libhl sources (exact PCRE2 list from HashLink Makefile + GC + std)
    pcre_names = [
        "pcre2_auto_possess.c", "pcre2_chartables.c", "pcre2_compile.c", "pcre2_config.c",
        "pcre2_context.c", "pcre2_convert.c", "pcre2_dfa_match.c", "pcre2_error.c",
        "pcre2_extuni.c", "pcre2_find_bracket.c", "pcre2_jit_compile.c", "pcre2_maketables.c",
        "pcre2_match_data.c", "pcre2_match.c", "pcre2_newline.c", "pcre2_ord2utf.c",
        "pcre2_pattern_info.c", "pcre2_script_run.c", "pcre2_serialize.c", "pcre2_string_utils.c",
        "pcre2_study.c", "pcre2_substitute.c", "pcre2_substring.c", "pcre2_tables.c",
        "pcre2_ucd.c", "pcre2_valid_utf.c", "pcre2_xclass.c",
    ]
    pcre_sources = [staged / "include" / "pcre" / name for name in pcre_names]
    std_sources = [
        staged / "src" / "gc.c",
        staged / "src" / "std" / "array.c",
        staged / "src" / "std" / "buffer.c",
        staged / "src" / "std" / "bytes.c",
        staged / "src" / "std" / "cast.c",
        staged / "src" / "std" / "date.c",
        staged / "src" / "std" / "debug.c",
        staged / "src" / "std" / "error.c",
        staged / "src" / "std" / "file.c",
        staged / "src" / "std" / "fun.c",
        staged / "src" / "std" / "maps.c",
        staged / "src" / "std" / "math.c",
        staged / "src" / "std" / "obj.c",
        staged / "src" / "std" / "process.c",
        staged / "src" / "std" / "random.c",
        staged / "src" / "std" / "regexp.c",
        staged / "src" / "std" / "socket.c",
        staged / "src" / "std" / "string.c",
        staged / "src" / "std" / "sys.c",
        staged / "src" / "std" / "thread.c",
        staged / "src" / "std" / "track.c",
        staged / "src" / "std" / "types.c",
        staged / "src" / "std" / "ucs2.c",
    ]

    # 2. Extension libs: platform driver (sdl or directx), fmt, ssl (static mbedtls), uv, ui
    driver_jobs = plat.hashlink_driver_sources(staged)
    fmt_sources = [
        staged / "libs" / "fmt" / "fmt.c",
        staged / "libs" / "fmt" / "sha1.c",
        staged / "libs" / "fmt" / "mikkt.c",
        staged / "libs" / "fmt" / "dxt.c",
        staged / "include" / "mikktspace" / "mikktspace.c",
    ]
    mbed_dir = staged / "include" / "mbedtls" / "library"
    ssl_sources = [staged / "libs" / "ssl" / "ssl.c"] + sorted(mbed_dir.glob("*.c"))
    uv_sources = [staged / "libs" / "uv" / "uv.c"]
    ui_sources = plat.hashlink_ui_sources(staged)
    heaps_c_sources = [staged / "libs" / "heaps" / "mikkt.c"]
    heaps_cpp_sources = [
        staged / "libs" / "heaps" / "meshoptimizer.cpp",
        staged / "libs" / "heaps" / "vhacd.cpp",
        staged / "include" / "meshoptimizer" / "allocator.cpp",
        staged / "include" / "meshoptimizer" / "overdrawoptimizer.cpp",
        staged / "include" / "meshoptimizer" / "vcacheoptimizer.cpp",
        staged / "include" / "meshoptimizer" / "clusterizer.cpp",
        staged / "include" / "meshoptimizer" / "quantization.cpp",
        staged / "include" / "meshoptimizer" / "vertexcodec.cpp",
        staged / "include" / "meshoptimizer" / "indexcodec.cpp",
        staged / "include" / "meshoptimizer" / "simplifier.cpp",
        staged / "include" / "meshoptimizer" / "vertexfilter.cpp",
        staged / "include" / "meshoptimizer" / "indexgenerator.cpp",
        staged / "include" / "meshoptimizer" / "spatialorder.cpp",
        staged / "include" / "meshoptimizer" / "vfetchanalyzer.cpp",
        staged / "include" / "meshoptimizer" / "stripifier.cpp",
        staged / "include" / "meshoptimizer" / "vfetchoptimizer.cpp",
        staged / "include" / "meshoptimizer" / "overdrawanalyzer.cpp",
        staged / "include" / "meshoptimizer" / "vcacheanalyzer.cpp",
    ]

    jobs: list[tuple[str, Path, list[str]]] = []

    def add_job(group: str, src: Path, extra: list[str], compiler: str = cc, is_cpp: bool = False) -> None:
        rel = src.relative_to(staged).as_posix().replace("/", "_")
        obj = obj_dir / f"{rel}.o"
        flags = [f for f in base_flags if f != "-std=c11"] + ["-std=c++17"] if is_cpp else base_flags
        cmd = [compiler, "-c", str(src), "-o", str(obj)] + flags + extra
        jobs.append((group, obj, cmd))

    pcre_extra = [f"-I{staged / 'include' / 'pcre'}", "-DHAVE_CONFIG_H", "-DPCRE2_CODE_UNIT_WIDTH=16", "-w"]
    for s in pcre_sources:
        add_job("libhl", s, pcre_extra)
    for s in std_sources:
        add_job("libhl", s, [f"-I{staged / 'include' / 'pcre'}", "-DPCRE2_CODE_UNIT_WIDTH=16", "-w"])

    # Note: In HL/C static linking, hdll libs compile directly with LIBHL_STATIC so HL_PRIM symbols link directly
    for s, is_cpp, extra in driver_jobs:
        add_job("libs", s, extra, compiler=cxx if is_cpp else cc, is_cpp=is_cpp)

    fmt_extra = [f"-I{staged / 'include' / 'mikktspace'}", f"-I{staged / 'include' / 'minimp3'}", "-DDOPAMINE_NO_VORBIS", "-w"]
    for s in fmt_sources:
        add_job("libs", s, fmt_extra)

    ssl_extra = [
        f"-I{staged / 'libs' / 'ssl'}",
        f"-I{staged / 'include' / 'mbedtls' / 'include'}",
        '-DMBEDTLS_USER_CONFIG_FILE="mbedtls_user_config.h"',
        "-w",
    ]
    # GCC 15+ leaves union padding/remaining members uninitialized on `{ 0, { 0 } }` (breaking Mbed TLS 3.6.1 PSA_*_OPERATION_INIT).
    if _cc_supports_flag(cc, "-fzero-init-padding-bits=all"):
        ssl_extra.append("-fzero-init-padding-bits=all")
    for s in ssl_sources:
        add_job("libs", s, ssl_extra)

    for s in uv_sources:
        add_job("libs", s, ["-w"])
    for s in ui_sources:
        add_job("libs", s, ["-w"])
    heaps_inc = [
        f"-I{staged / 'include' / 'mikktspace'}",
        f"-I{staged / 'include' / 'meshoptimizer'}",
        f"-I{staged / 'include' / 'vhacd'}",
        "-w",
    ]
    for s in heaps_c_sources:
        add_job("libs", s, heaps_inc)
    for s in heaps_cpp_sources:
        add_job("libs", s, heaps_inc, compiler=cxx, is_cpp=True)

    print(f"Building patched HashLink 1.15 ({arch}, {len(jobs)} translation units)...", flush=True)
    libhl_objs: list[Path] = []
    libs_objs: list[Path] = []
    failures: list[str] = []
    with ThreadPoolExecutor(max_workers=os.cpu_count() or 4) as pool:
        futs = [(group, obj, cmd, pool.submit(_compile_one, cmd)) for group, obj, cmd in jobs]
        for group, obj, cmd, fut in futs:
            rc, out = fut.result()
            if rc != 0:
                failures.append(f"Failed compiling {cmd[2]}:\n{out}")
            else:
                (libhl_objs if group == "libhl" else libs_objs).append(obj)
    if failures:
        raise RuntimeError("\n".join(failures[:8]))

    ar = plat.archiver()
    for archive, objs in ((libhl_a, libhl_objs), (libs_a, libs_objs)):
        if archive.exists():
            archive.unlink()
        subprocess.run([ar, "rcs", str(archive)] + [str(o) for o in objs], check=True)

    stamp_file.write_text(patch_stamp + "\n", encoding="utf-8")
    print(f"Built {libhl_a} and {libs_a}", flush=True)
    return {"src": staged, "libhl": libhl_a, "libs": libs_a}


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    mach = platform.machine().lower()
    tag = "arm64" if mach in ("arm64", "aarch64") else mach
    build_native_hl_static(root / ".tools" / "hashlink-src", root / "build" / f"hashlink-{tag}")
