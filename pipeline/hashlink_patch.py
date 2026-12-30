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
import shutil
import subprocess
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
    sdl_c = staged / "libs" / "sdl" / "sdl.c"
    sdl_gl_c = staged / "libs" / "sdl" / "gl.c"

    # 0. Allow Clang/LLVM on Windows (MSYS2 CLANG64) to use native Win32 wchar_t + <windows.h>
    _replace_once(
        hl_h,
        "#if defined(HL_WIN) && !defined(HL_LLVM)",
        "#if defined(HL_WIN)",
        "hl_win_llvm_uchar",
    )
    # 0a. Compile out HL_TRACK_ENABLE in release builds unless DOPAMINE_ENABLE_TRACK is explicitly defined
    _replace_once(
        hl_h,
        "#ifndef HL_CONSOLE\n#\tdefine HL_TRACK_ENABLE\n#endif",
        "#if !defined(HL_CONSOLE) && defined(DOPAMINE_ENABLE_TRACK)\n#\tdefine HL_TRACK_ENABLE\n#endif",
        "hl_disable_track_release",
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
    # Also wrap blocking network recv/send in ssl.c and socket.c with hl_blocking(true/false) so HTTPS
    # round-trips on worker threads never stall gc_stop_world() for 200-1000+ ms.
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
        _replace_once(
            ssl_c,
            "static int net_read(void *fd, unsigned char *buf, size_t len) {\n"
            "\tint r = recv((SOCKET)(int_val)fd, (char *)buf, (int)len, MSG_NOSIGNAL);\n"
            "\tif( r == SOCKET_ERROR && is_block_error() )\n"
            "\t\treturn MBEDTLS_ERR_SSL_WANT_READ;\n"
            "\treturn r;\n"
            "}",
            "static int net_read(void *fd, unsigned char *buf, size_t len) {\n"
            "\thl_blocking(true);\n"
            "\tint r = recv((SOCKET)(int_val)fd, (char *)buf, (int)len, MSG_NOSIGNAL);\n"
            "\tbool blocked = (r == SOCKET_ERROR && is_block_error());\n"
            "\thl_blocking(false);\n"
            "\tif( blocked )\n"
            "\t\treturn MBEDTLS_ERR_SSL_WANT_READ;\n"
            "\treturn r;\n"
            "}",
            "ssl_net_read_blocking",
        )
        _replace_once(
            ssl_c,
            "static int net_write(void *fd, const unsigned char *buf, size_t len) {\n"
            "\tint r = send((SOCKET)(int_val)fd, (char *)buf, (int)len, MSG_NOSIGNAL);\n"
            "\tif( r == SOCKET_ERROR && is_block_error() )\n"
            "\t\treturn MBEDTLS_ERR_SSL_WANT_WRITE;\n"
            "\treturn r;\n"
            "}",
            "static int net_write(void *fd, const unsigned char *buf, size_t len) {\n"
            "\thl_blocking(true);\n"
            "\tint r = send((SOCKET)(int_val)fd, (char *)buf, (int)len, MSG_NOSIGNAL);\n"
            "\tbool blocked = (r == SOCKET_ERROR && is_block_error());\n"
            "\thl_blocking(false);\n"
            "\tif( blocked )\n"
            "\t\treturn MBEDTLS_ERR_SSL_WANT_WRITE;\n"
            "\treturn r;\n"
            "}",
            "ssl_net_write_blocking",
        )
        _replace_once(
            ssl_c,
            "\tmbedtls_x509_crt_init(x);\n"
            "\tif ((r = mbedtls_x509_crt_parse_file(x, (char*)file)) != 0) {",
            "\tmbedtls_x509_crt_init(x);\n"
            "\thl_blocking(true);\n"
            "\tr = mbedtls_x509_crt_parse_file(x, (char*)file);\n"
            "\thl_blocking(false);\n"
            "\tif (r != 0) {",
            "ssl_cert_load_file_blocking",
        )
        _replace_once(
            ssl_c,
            "\tmbedtls_x509_crt_init(x);\n"
            "\tif ((r = mbedtls_x509_crt_parse_path(x, (char*)path)) != 0) {",
            "\tmbedtls_x509_crt_init(x);\n"
            "\thl_blocking(true);\n"
            "\tr = mbedtls_x509_crt_parse_path(x, (char*)path);\n"
            "\thl_blocking(false);\n"
            "\tif (r != 0) {",
            "ssl_cert_load_path_blocking",
        )
        _replace_once(
            ssl_c,
            "HL_PRIM hl_ssl_cert *HL_NAME(cert_load_defaults)() {\n"
            "\thl_ssl_cert *v = NULL;\n"
            "\tmbedtls_x509_crt *chain = NULL;\n"
            "#if defined(HL_WIN)",
            "HL_PRIM hl_ssl_cert *HL_NAME(cert_load_defaults)() {\n"
            "\thl_ssl_cert *v = NULL;\n"
            "\tmbedtls_x509_crt *chain = NULL;\n"
            "\thl_blocking(true);\n"
            "#if defined(HL_WIN)",
            "ssl_cert_load_defaults_blocking_enter",
        )
        _replace_once(
            ssl_c,
            "\tif (SecTrustCopyAnchorCertificates(&certs) != errSecSuccess)\n"
            "\t\treturn NULL;",
            "\tif (SecTrustCopyAnchorCertificates(&certs) != errSecSuccess) {\n"
            "\t\thl_blocking(false);\n"
            "\t\treturn NULL;\n"
            "\t}",
            "ssl_cert_load_defaults_mac_leave",
        )
        _replace_once(
            ssl_c,
            "#elif defined(HL_CONSOLE)\n"
            "\tchain = hl_init_cert_chain();\n"
            "#endif\n"
            "\tif (chain != NULL) {",
            "#elif defined(HL_CONSOLE)\n"
            "\tchain = hl_init_cert_chain();\n"
            "#endif\n"
            "\thl_blocking(false);\n"
            "\tif (chain != NULL) {",
            "ssl_cert_load_defaults_blocking_leave",
        )
    socket_c = staged / "src" / "std" / "socket.c"
    if socket_c.exists():
        _replace_once(
            socket_c,
            "HL_PRIM int hl_socket_send_char( hl_socket *s, int c ) {\n"
            "\tchar cc;\n"
            "\tcc = (char)(unsigned char)c;\n"
            "\tif( !s )\n"
            "\t\treturn -2;\n"
            "\tif( send(s->sock,&cc,1,MSG_NOSIGNAL) == SOCKET_ERROR )\n"
            "\t\treturn block_error();\n"
            "\treturn 1;\n"
            "}",
            "HL_PRIM int hl_socket_send_char( hl_socket *s, int c ) {\n"
            "\tchar cc;\n"
            "\tcc = (char)(unsigned char)c;\n"
            "\tif( !s )\n"
            "\t\treturn -2;\n"
            "\thl_blocking(true);\n"
            "\tint r = send(s->sock,&cc,1,MSG_NOSIGNAL);\n"
            "\tint err = (r == SOCKET_ERROR) ? block_error() : 0;\n"
            "\thl_blocking(false);\n"
            "\tif( r == SOCKET_ERROR )\n"
            "\t\treturn err;\n"
            "\treturn 1;\n"
            "}",
            "socket_send_char_blocking",
        )
        _replace_once(
            socket_c,
            "HL_PRIM int hl_socket_send( hl_socket *s, vbyte *buf, int pos, int len ) {\n"
            "\tint r;\n"
            "\tif( !s )\n"
            "\t\treturn -2;\n"
            "\tr = send(s->sock, (char*)buf + pos, len, MSG_NOSIGNAL);\n"
            "\tif( r == SOCKET_ERROR )\n"
            "\t\treturn block_error();\n"
            "\treturn r;\n"
            "}",
            "HL_PRIM int hl_socket_send( hl_socket *s, vbyte *buf, int pos, int len ) {\n"
            "\tint r;\n"
            "\tif( !s )\n"
            "\t\treturn -2;\n"
            "\thl_blocking(true);\n"
            "\tr = send(s->sock, (char*)buf + pos, len, MSG_NOSIGNAL);\n"
            "\tint err = (r == SOCKET_ERROR) ? block_error() : 0;\n"
            "\thl_blocking(false);\n"
            "\tif( r == SOCKET_ERROR )\n"
            "\t\treturn err;\n"
            "\treturn r;\n"
            "}",
            "socket_send_blocking",
        )

    # 1. Cross-platform GC mark telemetry headers + monotonic timer
    _replace_once(
        gc_c,
        '#include "hl.h"',
        '#include "hl.h"\n'
        "#if defined(_MSC_VER)\n"
        "#include <intrin.h>\n"
        "#endif\n"
        "#if defined(__APPLE__)\n"
        "#include <mach/mach_time.h>\n"
        "#include <pthread.h>\n"
        "#include <unistd.h>\n"
        "#elif !defined(HL_WIN)\n"
        "#include <time.h>\n"
        "#include <unistd.h>\n"
        "#endif\n"
        "static inline void dopamine_gc_cpu_relax(void) {\n"
        "#if defined(_MSC_VER) && defined(_M_ARM64)\n"
        "    __yield();\n"
        "#elif defined(__aarch64__) || defined(_M_ARM64)\n"
        "    __asm__ __volatile__(\"yield\");\n"
        "#elif defined(__x86_64__) || defined(_M_X64) || defined(__i386__)\n"
        "#ifdef _MSC_VER\n"
        "    _mm_pause();\n"
        "#else\n"
        "    __asm__ __volatile__(\"pause\");\n"
        "#endif\n"
        "#endif\n"
        "}\n"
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

    # 5b. GC mark contention & per-allocation overhead fixes:
    #   - Defer gc_save_context() to contended slow path + gc_stop_world(true) / hl_gc_dump_memory
    #   - Pause/yield in gc_stop_world spinwait
    #   - Tune REGULAR_BITS 16 -> 12 for finer parallel mark load balancing
    #   - Test-and-test-and-set before atomic_bit_set in gc_flush_mark
    #   - Linux MADV_DONTNEED freed-page cache to eliminate munmap/mmap VMA churn & TLB shootdowns
    _replace_once(
        gc_c,
        "\tif( lock ) {\n"
        "\t\tif( !t )\n"
        "\t\t\thl_fatal(\"Can't lock GC in unregistered thread\");\n"
        "\t\tif( mt ) gc_save_context(t,&lock);\n"
        "\t\tt->gc_blocking++;\n"
        "\t\tif( mt ) hl_mutex_acquire(gc_threads.global_lock);\n"
        "\t} else {\n"
        "\t\tt->gc_blocking--;\n"
        "\t\tif( mt ) hl_mutex_release(gc_threads.global_lock);\n"
        "\t}",
        "\tif( lock ) {\n"
        "\t\tif( !t )\n"
        "\t\t\thl_fatal(\"Can't lock GC in unregistered thread\");\n"
        "\t\tif( mt ) {\n"
        "\t\t\tif( !hl_mutex_try_acquire(gc_threads.global_lock) ) {\n"
        "\t\t\t\tgc_save_context(t,&lock);\n"
        "#if !defined(HL_VCC)\n"
        "\t\t\t\t__atomic_store_n(&t->gc_blocking, t->gc_blocking + 1, __ATOMIC_SEQ_CST);\n"
        "#else\n"
        "\t\t\t\tMemoryBarrier();\n"
        "\t\t\t\tt->gc_blocking++;\n"
        "\t\t\t\tMemoryBarrier();\n"
        "#endif\n"
        "\t\t\t\thl_mutex_acquire(gc_threads.global_lock);\n"
        "\t\t\t\treturn;\n"
        "\t\t\t}\n"
        "\t\t}\n"
        "#if !defined(HL_VCC)\n"
        "\t\t__atomic_store_n(&t->gc_blocking, t->gc_blocking + 1, __ATOMIC_RELEASE);\n"
        "#else\n"
        "\t\tt->gc_blocking++;\n"
        "#endif\n"
        "\t} else {\n"
        "#if !defined(HL_VCC)\n"
        "\t\t__atomic_store_n(&t->gc_blocking, t->gc_blocking - 1, __ATOMIC_RELEASE);\n"
        "#else\n"
        "\t\tt->gc_blocking--;\n"
        "#endif\n"
        "\t\tif( mt ) hl_mutex_release(gc_threads.global_lock);\n"
        "\t}",
        "gc_trylock_defer_setjmp",
    )
    _replace_once(
        gc_c,
        "\t\tgc_threads.stopping_world = true;\n"
        "\t\tfor(i=0;i<gc_threads.count;i++) {\n"
        "\t\t\thl_thread_info *t = gc_threads.threads[i];\n"
        "\t\t\twhile( t->gc_blocking == 0 ) {}; // spinwait\n"
        "\t\t}",
        "\t\tgc_save_context(current_thread,&b);\n"
        "#if !defined(HL_VCC)\n"
        "\t\t__atomic_store_n(&gc_threads.stopping_world, true, __ATOMIC_SEQ_CST);\n"
        "#else\n"
        "\t\tgc_threads.stopping_world = true;\n"
        "\t\tMemoryBarrier();\n"
        "#endif\n"
        "\t\tfor(i=0;i<gc_threads.count;i++) {\n"
        "\t\t\thl_thread_info *t = gc_threads.threads[i];\n"
        "#if !defined(HL_VCC)\n"
        "\t\t\twhile( __atomic_load_n(&t->gc_blocking, __ATOMIC_SEQ_CST) == 0 ) { dopamine_gc_cpu_relax(); }; // spinwait\n"
        "#else\n"
        "\t\t\twhile( t->gc_blocking == 0 ) { dopamine_gc_cpu_relax(); MemoryBarrier(); }; // spinwait\n"
        "#endif\n"
        "\t\t}",
        "gc_stop_world_save_and_pause",
    )
    _replace_once(
        gc_c,
        "\t\t// releasing global lock will release all threads\n"
        "\t\tgc_threads.stopping_world = false;",
        "\t\t// releasing global lock will release all threads\n"
        "#if !defined(HL_VCC)\n"
        "\t\t__atomic_store_n(&gc_threads.stopping_world, false, __ATOMIC_SEQ_CST);\n"
        "#else\n"
        "\t\tMemoryBarrier();\n"
        "\t\tgc_threads.stopping_world = false;\n"
        "#endif",
        "gc_stop_world_release",
    )
    _replace_once(
        gc_c,
        "#\t\tifdef HL_THREADS\n"
        "\t\tif( t->gc_blocking == 0 )\n"
        "\t\t\tgc_save_context(t,&b);\n"
        "#\t\tendif\n"
        "\t\tt->gc_blocking++;",
        "#\t\tifdef HL_THREADS\n"
        "\t\tif( t->gc_blocking == 0 ) {\n"
        "\t\t\tgc_save_context(t,&b);\n"
        "\t\t}\n"
        "#\t\tendif\n"
        "#if !defined(HL_VCC)\n"
        "\t\t__atomic_store_n(&t->gc_blocking, t->gc_blocking + 1, __ATOMIC_SEQ_CST);\n"
        "#else\n"
        "\t\tMemoryBarrier();\n"
        "\t\tt->gc_blocking++;\n"
        "\t\tMemoryBarrier();\n"
        "#endif",
        "gc_hl_blocking_release",
    )
    _replace_once(
        gc_c,
        "\t\tt->gc_blocking--;\n"
        "\t\tif( t->gc_blocking == 0 && gc_threads.stopping_world ) {",
        "#if !defined(HL_VCC)\n"
        "\t\t__atomic_store_n(&t->gc_blocking, t->gc_blocking - 1, __ATOMIC_SEQ_CST);\n"
        "\t\tif( t->gc_blocking == 0 && __atomic_load_n(&gc_threads.stopping_world, __ATOMIC_SEQ_CST) ) {\n"
        "#else\n"
        "\t\tt->gc_blocking--;\n"
        "\t\tMemoryBarrier();\n"
        "\t\tif( t->gc_blocking == 0 && gc_threads.stopping_world ) {\n"
        "#endif",
        "gc_hl_unblocking_acquire",
    )
    _replace_once(gc_c, "#define REGULAR_BITS 16", "#define REGULAR_BITS 12", "gc_regular_bits")
    _replace_once(
        gc_c,
        "\t\t\tif( bid >= 0 && atomic_bit_set(&page->bmp[bid>>3],1<<(bid&7)) ) {",
        "\t\t\tif( bid >= 0 &&\n"
        "#if defined(HL_VCC)\n"
        "\t\t\t\t((*(volatile unsigned char*)&page->bmp[bid>>3]) & (1<<(bid&7))) == 0 &&\n"
        "#else\n"
        "\t\t\t\t(__atomic_load_n(&page->bmp[bid>>3], __ATOMIC_RELAXED) & (1<<(bid&7))) == 0 &&\n"
        "#endif\n"
        "\t\t\t\tatomic_bit_set(&page->bmp[bid>>3],1<<(bid&7)) ) {",
        "gc_mark_ttas",
    )
    _replace_once(
        gc_c,
        "static pextra *extra_pages = NULL;\n#define EXTRA_SIZE (GC_PAGE_SIZE + (4<<10))\n#endif",
        "static pextra *extra_pages = NULL;\n"
        "#define EXTRA_SIZE (GC_PAGE_SIZE + (4<<10))\n"
        "#if defined(__linux__) && defined(MADV_DONTNEED)\n"
        "#define DOPAMINE_PAGE_CACHE_MAX 64\n"
        "typedef struct { void *ptr; int size; } dopamine_cached_page;\n"
        "static dopamine_cached_page g_page_cache[DOPAMINE_PAGE_CACHE_MAX];\n"
        "static int g_page_cache_count = 0;\n"
        "#endif\n"
        "#endif",
        "gc_page_cache_decl",
    )
    _replace_once(
        gc_c,
        "\tstatic int recursions = 0;\n"
        "\tint i = 0;\n"
        "\twhile( gc_will_collide(base_addr,size) ) {",
        "#if defined(__linux__) && defined(MADV_DONTNEED)\n"
        "\tfor( int ci = g_page_cache_count - 1; ci >= 0; ci-- ) {\n"
        "\t\tif( g_page_cache[ci].size == size && !gc_will_collide(g_page_cache[ci].ptr, size) ) {\n"
        "\t\t\tvoid *cptr = g_page_cache[ci].ptr;\n"
        "\t\t\tg_page_cache[ci] = g_page_cache[--g_page_cache_count];\n"
        "\t\t\treturn cptr;\n"
        "\t\t}\n"
        "\t}\n"
        "#endif\n"
        "\tstatic int recursions = 0;\n"
        "\tint i = 0;\n"
        "\twhile( gc_will_collide(base_addr,size) ) {",
        "gc_page_cache_alloc",
    )
    _replace_once(
        gc_c,
        "\tmunmap(ptr,size);\n#endif\n}",
        "#if defined(__linux__) && defined(MADV_DONTNEED)\n"
        "\tif( !ptr || size <= 0 ) return;\n"
        "\tif( size <= 262144 && g_page_cache_count < DOPAMINE_PAGE_CACHE_MAX ) {\n"
        "\t\tmadvise(ptr, (size_t)size, MADV_DONTNEED);\n"
        "\t\tg_page_cache[g_page_cache_count].ptr = ptr;\n"
        "\t\tg_page_cache[g_page_cache_count].size = size;\n"
        "\t\tg_page_cache_count++;\n"
        "\t\treturn;\n"
        "\t}\n"
        "#endif\n"
        "\tmunmap(ptr,size);\n#endif\n}",
        "gc_page_cache_free",
    )

    # 6. Allocator page cap (default 64 KiB to minimize non-moving page pinning), skip O(N) walk when capped,
    #    default HL_GC_FILL=1, and fix upstream freelist leak preserving ascending pos sort order in gc_alloc_var
    _replace_once(
        alloc_c,
        "\tif( block < 256 ) {\n"
        "\t\tint num_pages = 0;\n"
        "\t\tint count = 1;\n"
        "\t\tgc_pheader *ph = gc_pages[pid];\n"
        "\t\twhile( ph ) {\n"
        "\t\t\tnum_pages++;\n"
        "\t\t\tph = ph->next_page;\n"
        "\t\t}\n"
        "\t\twhile( num_pages > 8 && (size<<1) / block <= GC_PAGE_SIZE ) {",
        "\tstatic int page_cap = -1;\n"
        "\tif( page_cap < 0 ) {\n"
        "\t\tchar *cap = getenv(\"HL_GC_PAGE_CAP\");\n"
        "\t\tpage_cap = cap ? atoi(cap) : 65536;\n"
        "\t\tif( page_cap < 0 ) page_cap = 0;\n"
        "\t}\n"
        "\tif( block < 256 && (page_cap == 0 || (size<<1) <= page_cap) ) {\n"
        "\t\tint num_pages = 0;\n"
        "\t\tint count = 1;\n"
        "\t\tgc_pheader *ph = gc_pages[pid];\n"
        "\t\twhile( ph ) {\n"
        "\t\t\tnum_pages++;\n"
        "\t\t\tph = ph->next_page;\n"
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
        "\t\t\t\tif( c->count == 0 ) fl->current++;",
        "\t\t\t\tif( c->count == 0 ) {\n"
        "\t\t\t\t\tif( k != fl->current ) {\n"
        "\t\t\t\t\t\tmemmove(GET_FL(fl, fl->current + 1), GET_FL(fl, fl->current), (size_t)(k - fl->current) * sizeof(gc_fl));\n"
        "\t\t\t\t\t}\n"
        "\t\t\t\t\tfl->current++;\n"
        "\t\t\t\t}",
        "alloc_var_freelist_leak",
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
        sys_c,
        "HL_PRIM bool hl_sys_rename( vbyte *path, vbyte *newname ) {\n\treturn rename((pchar*)path,(pchar*)newname) == 0;\n}",
        "HL_PRIM bool hl_sys_rename( vbyte *path, vbyte *newname ) {\n\thl_blocking(true);\n\tbool ok = rename((pchar*)path,(pchar*)newname) == 0;\n\thl_blocking(false);\n\treturn ok;\n}",
        "sys_rename_blocking",
    )
    _replace_once(
        sys_c,
        "HL_PRIM varray *hl_sys_stat( vbyte *path ) {\n\tpstat s;\n\tvarray *a;\n\tint *i;\n\tif( stat((pchar*)path,&s) != 0 )\n\t\treturn NULL;",
        "HL_PRIM varray *hl_sys_stat( vbyte *path ) {\n\tpstat s;\n\tvarray *a;\n\tint *i;\n\thl_blocking(true);\n\tint r = stat((pchar*)path,&s);\n\thl_blocking(false);\n\tif( r != 0 )\n\t\treturn NULL;",
        "sys_stat_blocking",
    )
    _replace_once(
        file_c,
        "HL_PRIM hl_fdesc *hl_file_open( vbyte *name, int mode, bool binary ) {\n"
        "#\tifdef HL_UFOPEN\n"
        "\tstatic const uchar *MODES[] = { USTR(\"r\"), USTR(\"w\"), USTR(\"a\"), USTR(\"r+\"), USTR(\"rb\"), USTR(\"wb\"), USTR(\"ab\"), USTR(\"rb+\") };\n"
        "\tFILE *f = fopen((uchar*)name,MODES[mode|(binary?4:0)]);\n"
        "#\telse\n"
        "\tstatic const char *MODES[] = { \"r\", \"w\", \"a\", \"r+\", \"rb\", \"wb\", \"ab\", \"rb+\" };\n"
        "\tFILE *f = fopen((char*)name,MODES[mode|(binary?4:0)]);\n"
        "#\tendif",
        "HL_PRIM hl_fdesc *hl_file_open( vbyte *name, int mode, bool binary ) {\n"
        "\tFILE *f;\n"
        "\thl_blocking(true);\n"
        "#\tifdef HL_UFOPEN\n"
        "\tstatic const uchar *MODES[] = { USTR(\"r\"), USTR(\"w\"), USTR(\"a\"), USTR(\"r+\"), USTR(\"rb\"), USTR(\"wb\"), USTR(\"ab\"), USTR(\"rb+\") };\n"
        "\tf = fopen((uchar*)name,MODES[mode|(binary?4:0)]);\n"
        "#\telse\n"
        "\tstatic const char *MODES[] = { \"r\", \"w\", \"a\", \"r+\", \"rb\", \"wb\", \"ab\", \"rb+\" };\n"
        "\tf = fopen((char*)name,MODES[mode|(binary?4:0)]);\n"
        "#\tendif\n"
        "\thl_blocking(false);",
        "file_open_blocking",
    )
    _replace_once(
        file_c,
        "HL_PRIM void hl_file_close( hl_fdesc *f ) {\n\tif( !f ) return;\n\tif( f->f ) fclose(f->f);\n\tf->f = NULL;\n\tf->finalize = NULL;\n}",
        "HL_PRIM void hl_file_close( hl_fdesc *f ) {\n\tif( !f ) return;\n\tFILE *fp = f->f;\n\tf->f = NULL;\n\tf->finalize = NULL;\n\tif( fp ) {\n\t\thl_blocking(true);\n\t\tfclose(fp);\n\t\thl_blocking(false);\n\t}\n}",
        "file_close_blocking",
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
    # Also expose optional GL_ARB_get_program_binary primitives for Linux/OpenGL shader disk caching.
    if sdl_gl_c.exists():
        _replace_once(
            sdl_gl_c,
            "#\tinclude <GL/glu.h>",
            "#\tinclude <GL/gl.h>",
            "sdl_gl_no_glu",
        )
        _replace_once(
            sdl_gl_c,
            "DEFINE_PRIM(_BOOL, gl_has_extension, _STRING);",
            "DEFINE_PRIM(_BOOL, gl_has_extension, _STRING);\n"
            "\n"
            "#if !defined(HL_IOS) && !defined(HL_TVOS) && !defined(HL_ANDROID) && !defined(HL_CONSOLE) && !defined(HL_MESA) && !defined(HL_MAC)\n"
            "typedef void (APIENTRYP DOP_PFNGLPROGRAMPARAMETERIPROC)(GLuint program, GLenum pname, GLint value);\n"
            "typedef void (APIENTRYP DOP_PFNGLGETPROGRAMBINARYPROC)(GLuint program, GLsizei bufSize, GLsizei *length, GLenum *binaryFormat, void *binary);\n"
            "typedef void (APIENTRYP DOP_PFNGLPROGRAMBINARYPROC)(GLuint program, GLenum binaryFormat, const void *binary, GLsizei length);\n"
            "static int g_dop_prog_bin_init = 0;\n"
            "static DOP_PFNGLPROGRAMPARAMETERIPROC g_dop_glProgramParameteri = NULL;\n"
            "static DOP_PFNGLGETPROGRAMBINARYPROC g_dop_glGetProgramBinary = NULL;\n"
            "static DOP_PFNGLPROGRAMBINARYPROC g_dop_glProgramBinary = NULL;\n"
            "static void dop_init_prog_bin(void) {\n"
            "\tif( g_dop_prog_bin_init ) return;\n"
            "\tg_dop_prog_bin_init = 1;\n"
            "\tGLint num_fmts = 0;\n"
            "\tglGetIntegerv(0x87FE /* GL_NUM_PROGRAM_BINARY_FORMATS */, &num_fmts);\n"
            "\tif( glGetError() != GL_NO_ERROR || num_fmts <= 0 ) return;\n"
            "\tg_dop_glProgramParameteri = (DOP_PFNGLPROGRAMPARAMETERIPROC)SDL_GL_GetProcAddress(\"glProgramParameteri\");\n"
            "\tg_dop_glGetProgramBinary = (DOP_PFNGLGETPROGRAMBINARYPROC)SDL_GL_GetProcAddress(\"glGetProgramBinary\");\n"
            "\tg_dop_glProgramBinary = (DOP_PFNGLPROGRAMBINARYPROC)SDL_GL_GetProcAddress(\"glProgramBinary\");\n"
            "}\n"
            "#endif\n"
            "\n"
            "HL_PRIM void HL_NAME(gl_program_binary_retrievable)( vdynamic *p ) {\n"
            "#if !defined(HL_IOS) && !defined(HL_TVOS) && !defined(HL_ANDROID) && !defined(HL_CONSOLE) && !defined(HL_MESA) && !defined(HL_MAC)\n"
            "\tdop_init_prog_bin();\n"
            "\tif( g_dop_glProgramParameteri && p )\n"
            "\t\tg_dop_glProgramParameteri((GLuint)ZIDX(p), 0x8257 /* GL_PROGRAM_BINARY_RETRIEVABLE_HINT */, GL_TRUE);\n"
            "#else\n"
            "\t(void)p;\n"
            "#endif\n"
            "}\n"
            "\n"
            "HL_PRIM vbyte *HL_NAME(gl_get_program_binary)( vdynamic *p, int *out_len ) {\n"
            "\t*out_len = 0;\n"
            "#if !defined(HL_IOS) && !defined(HL_TVOS) && !defined(HL_ANDROID) && !defined(HL_CONSOLE) && !defined(HL_MESA) && !defined(HL_MAC)\n"
            "\tdop_init_prog_bin();\n"
            "\tif( !g_dop_glGetProgramBinary || !p ) return NULL;\n"
            "\tGLint bin_len = 0;\n"
            "\tglGetProgramiv((GLuint)ZIDX(p), 0x8741 /* GL_PROGRAM_BINARY_LENGTH */, &bin_len);\n"
            "\tif( bin_len <= 0 || bin_len > (16 << 20) ) return NULL;\n"
            "\tvbyte *buf = hl_alloc_bytes(bin_len + 4);\n"
            "\tGLenum fmt = 0;\n"
            "\tGLsizei actual = 0;\n"
            "\tg_dop_glGetProgramBinary((GLuint)ZIDX(p), bin_len, &actual, &fmt, buf + 4);\n"
            "\tif( actual <= 0 || actual > bin_len ) return NULL;\n"
            "\tmemcpy(buf, &fmt, 4);\n"
            "\t*out_len = (int)actual + 4;\n"
            "\treturn buf;\n"
            "#else\n"
            "\t(void)p;\n"
            "\treturn NULL;\n"
            "#endif\n"
            "}\n"
            "\n"
            "HL_PRIM bool HL_NAME(gl_load_program_binary)( vdynamic *p, vbyte *data, int len ) {\n"
            "#if !defined(HL_IOS) && !defined(HL_TVOS) && !defined(HL_ANDROID) && !defined(HL_CONSOLE) && !defined(HL_MESA) && !defined(HL_MAC)\n"
            "\tdop_init_prog_bin();\n"
            "\tif( !g_dop_glProgramBinary || !p || !data || len <= 4 ) return false;\n"
            "\tGLenum fmt = 0;\n"
            "\tmemcpy(&fmt, data, 4);\n"
            "\tg_dop_glProgramBinary((GLuint)ZIDX(p), fmt, data + 4, (GLsizei)(len - 4));\n"
            "\tGLint ok = 0;\n"
            "\tglGetProgramiv((GLuint)ZIDX(p), GL_LINK_STATUS, &ok);\n"
            "\treturn ok == GL_TRUE;\n"
            "#else\n"
            "\t(void)p; (void)data; (void)len;\n"
            "\treturn false;\n"
            "#endif\n"
            "}\n"
            "\n"
            "DEFINE_PRIM(_VOID, gl_program_binary_retrievable, _NULL(_I32));\n"
            "DEFINE_PRIM(_BYTES, gl_get_program_binary, _NULL(_I32) _REF(_I32));\n"
            "DEFINE_PRIM(_BOOL, gl_load_program_binary, _NULL(_I32) _BYTES _I32);",
            "sdl_gl_program_binary",
        )

    # 9a. SDL low-latency hints (X11 compositor bypass, HIDAPI controllers) and OpenGL 1-frame GPU fence cap.
    if sdl_c.exists():
        _replace_once(
            sdl_c,
            '\tSDL_SetHint(SDL_HINT_JOYSTICK_ALLOW_BACKGROUND_EVENTS, "1");',
            '\tSDL_SetHint(SDL_HINT_JOYSTICK_ALLOW_BACKGROUND_EVENTS, "1");\n'
            '\tSDL_SetHint("SDL_VIDEO_X11_NET_WM_BYPASS_COMPOSITOR", "1");\n'
            '\tSDL_SetHint("SDL_JOYSTICK_HIDAPI", "1");\n'
            '#if defined(_WIN32) || defined(__APPLE__)\n'
            '\tSDL_SetHint("SDL_JOYSTICK_THREAD", "1");\n'
            '#endif',
            "sdl_low_latency_hints",
        )
        _replace_once(
            sdl_c,
            "HL_PRIM void HL_NAME(win_swap_window)(SDL_Window *win) {\n"
            "#if defined(HL_IOS) || defined(HL_TVOS)\n"
            "\tSDL_SysWMinfo info;\n"
            "\tSDL_VERSION(&info.version);\n"
            "\tSDL_GetWindowWMInfo(win, &info);\n"
            "\n"
            "\tglBindFramebuffer(GL_FRAMEBUFFER, info.info.uikit.framebuffer);\n"
            "\tglBindRenderbuffer(GL_RENDERBUFFER,info.info.uikit.colorbuffer);\n"
            "#endif\n"
            "\tSDL_GL_SwapWindow(win);\n"
            "}",
            "#if !defined(HL_IOS) && !defined(HL_TVOS) && !defined(HL_ANDROID) && !defined(HL_CONSOLE)\n"
            "#ifdef _WIN32\n"
            "#define DOP_GL_APIENTRY __stdcall\n"
            "#else\n"
            "#define DOP_GL_APIENTRY\n"
            "#endif\n"
            "typedef void *DOP_GLsync;\n"
            "typedef DOP_GLsync (DOP_GL_APIENTRY *DOP_PFNGLFENCESYNCPROC)(unsigned int condition, unsigned int flags);\n"
            "typedef unsigned int (DOP_GL_APIENTRY *DOP_PFNGLCLIENTWAITSYNCPROC)(DOP_GLsync sync, unsigned int flags, uint64_t timeout);\n"
            "typedef void (DOP_GL_APIENTRY *DOP_PFNGLDELETESYNCPROC)(DOP_GLsync sync);\n"
            "static int g_dop_gl_fence_init = 0;\n"
            "static int g_dop_gl_max_queued = 1;\n"
            "static DOP_PFNGLFENCESYNCPROC g_dop_glFenceSync = NULL;\n"
            "static DOP_PFNGLCLIENTWAITSYNCPROC g_dop_glClientWaitSync = NULL;\n"
            "static DOP_PFNGLDELETESYNCPROC g_dop_glDeleteSync = NULL;\n"
            "static DOP_GLsync g_dop_fences[4] = { NULL, NULL, NULL, NULL };\n"
            "static int g_dop_fence_head = 0;\n"
            "static int g_dop_fence_count = 0;\n"
            "static SDL_Window *g_dop_fence_win = NULL;\n"
            "static void dop_gl_fence_clear(void) {\n"
            "\tif( g_dop_glDeleteSync ) {\n"
            "\t\twhile( g_dop_fence_count > 0 ) {\n"
            "\t\t\tDOP_GLsync f = g_dop_fences[g_dop_fence_head];\n"
            "\t\t\tg_dop_fences[g_dop_fence_head] = NULL;\n"
            "\t\t\tg_dop_fence_head = (g_dop_fence_head + 1) & 3;\n"
            "\t\t\tg_dop_fence_count--;\n"
            "\t\t\tif( f ) g_dop_glDeleteSync(f);\n"
            "\t\t}\n"
            "\t}\n"
            "\tg_dop_fence_head = 0;\n"
            "\tg_dop_fence_count = 0;\n"
            "}\n"
            "static void dop_gl_fence_init_once(void) {\n"
            "\tif( g_dop_gl_fence_init ) return;\n"
            "\tg_dop_gl_fence_init = 1;\n"
            "\tconst char *env = getenv(\"DOPAMINE_GL_MAX_QUEUED_FRAMES\");\n"
            "\tif( env && *env ) g_dop_gl_max_queued = atoi(env);\n"
            "\tif( g_dop_gl_max_queued < 0 ) return;\n"
            "\tif( g_dop_gl_max_queued > 3 ) g_dop_gl_max_queued = 3;\n"
            "\tg_dop_glFenceSync = (DOP_PFNGLFENCESYNCPROC)SDL_GL_GetProcAddress(\"glFenceSync\");\n"
            "\tg_dop_glClientWaitSync = (DOP_PFNGLCLIENTWAITSYNCPROC)SDL_GL_GetProcAddress(\"glClientWaitSync\");\n"
            "\tg_dop_glDeleteSync = (DOP_PFNGLDELETESYNCPROC)SDL_GL_GetProcAddress(\"glDeleteSync\");\n"
            "}\n"
            "#endif\n"
            "\n"
            "HL_PRIM void HL_NAME(win_swap_window)(SDL_Window *win) {\n"
            "#if defined(HL_IOS) || defined(HL_TVOS)\n"
            "\tSDL_SysWMinfo info;\n"
            "\tSDL_VERSION(&info.version);\n"
            "\tSDL_GetWindowWMInfo(win, &info);\n"
            "\n"
            "\tglBindFramebuffer(GL_FRAMEBUFFER, info.info.uikit.framebuffer);\n"
            "\tglBindRenderbuffer(GL_RENDERBUFFER,info.info.uikit.colorbuffer);\n"
            "#endif\n"
            "#if !defined(HL_IOS) && !defined(HL_TVOS) && !defined(HL_ANDROID) && !defined(HL_CONSOLE)\n"
            "\t/* Insert fence BEFORE SwapWindow so SwapWindow flushes it cleanly with zero extra CS submit. */\n"
            "\tdop_gl_fence_init_once();\n"
            "\tif( g_dop_gl_max_queued >= 0 && g_dop_glFenceSync && g_dop_glClientWaitSync && g_dop_glDeleteSync ) {\n"
            "\t\tif( g_dop_fence_win != win ) {\n"
            "\t\t\tdop_gl_fence_clear();\n"
            "\t\t\tg_dop_fence_win = win;\n"
            "\t\t}\n"
            "\t\tif( g_dop_fence_count < 4 ) {\n"
            "\t\t\tDOP_GLsync cur = g_dop_glFenceSync(0x9117 /* GL_SYNC_GPU_COMMANDS_COMPLETE */, 0);\n"
            "\t\t\tif( cur ) {\n"
            "\t\t\t\tg_dop_fences[(g_dop_fence_head + g_dop_fence_count) & 3] = cur;\n"
            "\t\t\t\tg_dop_fence_count++;\n"
            "\t\t\t}\n"
            "\t\t}\n"
            "\t}\n"
            "#endif\n"
            "\tSDL_GL_SwapWindow(win);\n"
            "#if !defined(HL_IOS) && !defined(HL_TVOS) && !defined(HL_ANDROID) && !defined(HL_CONSOLE)\n"
            "\tif( g_dop_gl_max_queued >= 0 && g_dop_glClientWaitSync && g_dop_glDeleteSync ) {\n"
            "\t\twhile( g_dop_fence_count > g_dop_gl_max_queued ) {\n"
            "\t\t\tDOP_GLsync f = g_dop_fences[g_dop_fence_head];\n"
            "\t\t\tg_dop_fences[g_dop_fence_head] = NULL;\n"
            "\t\t\tg_dop_fence_head = (g_dop_fence_head + 1) & 3;\n"
            "\t\t\tg_dop_fence_count--;\n"
            "\t\t\tif( f ) {\n"
            "\t\t\t\t/* Fast non-blocking poll avoids hl_blocking setjmp+SEQ_CST overhead on already-signaled frames. */\n"
            "\t\t\t\tif( g_dop_glClientWaitSync(f, 0, 0) == 0x911B /* GL_TIMEOUT_EXPIRED */ ) {\n"
            "\t\t\t\t\thl_blocking(true);\n"
            "\t\t\t\t\tg_dop_glClientWaitSync(f, 0, 50000000ULL);\n"
            "\t\t\t\t\thl_blocking(false);\n"
            "\t\t\t\t}\n"
            "\t\t\t\tg_dop_glDeleteSync(f);\n"
            "\t\t\t}\n"
            "\t\t}\n"
            "\t}\n"
            "#endif\n"
            "}",
            "sdl_gl_fence_cap",
        )
        _replace_once(
            sdl_c,
            "HL_PRIM void HL_NAME(win_destroy)(SDL_Window *win, SDL_GLContext gl) {\n"
            "\tSDL_DestroyWindow(win);\n"
            "\tSDL_GL_DeleteContext(gl);\n"
            "}",
            "HL_PRIM void HL_NAME(win_destroy)(SDL_Window *win, SDL_GLContext gl) {\n"
            "#if !defined(HL_IOS) && !defined(HL_TVOS) && !defined(HL_ANDROID) && !defined(HL_CONSOLE)\n"
            "\tif( win == g_dop_fence_win ) {\n"
            "\t\tdop_gl_fence_clear();\n"
            "\t\tg_dop_fence_win = NULL;\n"
            "\t}\n"
            "#endif\n"
            "\tSDL_DestroyWindow(win);\n"
            "\tSDL_GL_DeleteContext(gl);\n"
            "}",
            "sdl_gl_fence_destroy",
        )

    # 10. Windows DX11 swapchain: use DXGI_SWAP_EFFECT_FLIP_DISCARD (BufferCount=2) +
    #     FRAME_LATENCY_WAITABLE_OBJECT (SetMaximumFrameLatency(1)) + DXGI_PRESENT_ALLOW_TEARING when vsync is off,
    #     falling back cleanly on older OS/drivers.
    dx_cpp = staged / "libs" / "directx" / "directx.cpp"
    if dx_cpp.exists():
        _replace_once(
            dx_cpp,
            "#ifdef HL_WIN_DESKTOP\n#include <dxgi.h>\n#include <d3dcommon.h>",
            "#ifdef HL_WIN_DESKTOP\n#include <dxgi.h>\n#include <dxgi1_5.h>\n#include <d3dcommon.h>",
            "dx_inc_dxgi15",
        )
        _replace_once(
            dx_cpp,
            "static dx_driver *driver = NULL;\nstatic IDXGIFactory *factory = NULL;",
            "static dx_driver *driver = NULL;\n"
            "static IDXGIFactory *factory = NULL;\n"
            "static bool g_dx_flip_model = false;\n"
            "static bool g_dx_allow_tearing = false;\n"
            "static bool g_dx_waitable = false;\n"
            "static HANDLE g_dx_latency_event = NULL;",
            "dx_flip_globals",
        )
        _replace_once(
            dx_cpp,
            "#ifdef HL_WIN_DESKTOP\n"
            "\tdesc.BufferCount = 1;\n"
            "\tdesc.Windowed = true;\n"
            "#else\n"
            "\tdesc.BufferCount = 2;\n"
            "\tdesc.Windowed = false;\n"
            "#endif\n"
            "\tdesc.OutputWindow = window;\n"
            "\tif( restrictLevel >= maxLevels ) restrictLevel = maxLevels - 1;\n"
            "\td->init_flags = flags;\n"
            "\tresult = D3D11CreateDeviceAndSwapChain(NULL,D3D_DRIVER_TYPE_HARDWARE,NULL,flags,levels + restrictLevel,maxLevels - restrictLevel,D3D11_SDK_VERSION,&desc,&d->swapchain,&d->device,&d->feature,&d->context);\n\n"
            "#ifdef HL_WIN_DESKTOP\n"
            "\tif( result == E_INVALIDARG ) {\n"
            "\t\t// disable flags not available in DX<11.1\n"
            "\t\tflags &= ~D3D11_CREATE_DEVICE_DISABLE_GPU_TIMEOUT;\n"
            "\t\td->init_flags = flags;\n"
            "\t}\n"
            "\tif( result == DXGI_ERROR_SDK_COMPONENT_MISSING && (flags & D3D11_CREATE_DEVICE_DEBUG) != 0 ) {\n"
            "\t\t// no debug driver available, retry\n"
            "\t\tflags &= ~D3D11_CREATE_DEVICE_DEBUG;\n"
            "\t\td->init_flags = flags;\n"
            "\t\tresult = E_INVALIDARG;\n"
            "\t}\n"
            "#endif\n\n"
            "\tif( result == E_INVALIDARG ) // most likely no DX11.1 support, try again\n"
            "\t\tresult = D3D11CreateDeviceAndSwapChain(NULL,D3D_DRIVER_TYPE_HARDWARE,NULL,flags,NULL,0,D3D11_SDK_VERSION, &desc, &d->swapchain, &d->device, &d->feature, &d->context);",
            "#ifdef HL_WIN_DESKTOP\n"
            "\tg_dx_flip_model = false;\n"
            "\tg_dx_allow_tearing = false;\n"
            "\tg_dx_waitable = false;\n"
            "\tif( g_dx_latency_event ) { CloseHandle(g_dx_latency_event); g_dx_latency_event = NULL; }\n"
            "\t{\n"
            "\t\tIDXGIFactory5 *f5 = NULL;\n"
            "\t\tif( GetDXGI()->QueryInterface(__uuidof(IDXGIFactory5), (void**)&f5) == S_OK && f5 ) {\n"
            "\t\t\tBOOL tearing = FALSE;\n"
            "\t\t\tif( SUCCEEDED(f5->CheckFeatureSupport(DXGI_FEATURE_PRESENT_ALLOW_TEARING, &tearing, sizeof(tearing))) && tearing )\n"
            "\t\t\t\tg_dx_allow_tearing = true;\n"
            "\t\t\tf5->Release();\n"
            "\t\t}\n"
            "\t}\n"
            "\tdesc.BufferCount = 2;\n"
            "\tdesc.SwapEffect = DXGI_SWAP_EFFECT_FLIP_DISCARD;\n"
            "\tdesc.Flags = DXGI_SWAP_CHAIN_FLAG_FRAME_LATENCY_WAITABLE_OBJECT | (g_dx_allow_tearing ? DXGI_SWAP_CHAIN_FLAG_ALLOW_TEARING : 0);\n"
            "\tdesc.Windowed = true;\n"
            "#else\n"
            "\tdesc.BufferCount = 2;\n"
            "\tdesc.Windowed = false;\n"
            "#endif\n"
            "\tdesc.OutputWindow = window;\n"
            "\tif( restrictLevel >= maxLevels ) restrictLevel = maxLevels - 1;\n"
            "\td->init_flags = flags;\n"
            "\tresult = D3D11CreateDeviceAndSwapChain(NULL,D3D_DRIVER_TYPE_HARDWARE,NULL,flags,levels + restrictLevel,maxLevels - restrictLevel,D3D11_SDK_VERSION,&desc,&d->swapchain,&d->device,&d->feature,&d->context);\n\n"
            "#ifdef HL_WIN_DESKTOP\n"
            "\tif( result == E_INVALIDARG ) {\n"
            "\t\t// disable flags not available in DX<11.1\n"
            "\t\tflags &= ~D3D11_CREATE_DEVICE_DISABLE_GPU_TIMEOUT;\n"
            "\t\td->init_flags = flags;\n"
            "\t}\n"
            "\tif( result == DXGI_ERROR_SDK_COMPONENT_MISSING && (flags & D3D11_CREATE_DEVICE_DEBUG) != 0 ) {\n"
            "\t\t// no debug driver available, retry\n"
            "\t\tflags &= ~D3D11_CREATE_DEVICE_DEBUG;\n"
            "\t\td->init_flags = flags;\n"
            "\t\tresult = E_INVALIDARG;\n"
            "\t}\n"
            "#endif\n\n"
            "\tif( result == E_INVALIDARG ) // most likely no DX11.1 support, try again\n"
            "\t\tresult = D3D11CreateDeviceAndSwapChain(NULL,D3D_DRIVER_TYPE_HARDWARE,NULL,flags,NULL,0,D3D11_SDK_VERSION, &desc, &d->swapchain, &d->device, &d->feature, &d->context);\n"
            "#ifdef HL_WIN_DESKTOP\n"
            "\tif( result != S_OK && (desc.Flags & DXGI_SWAP_CHAIN_FLAG_FRAME_LATENCY_WAITABLE_OBJECT) != 0 ) {\n"
            "\t\t// Retry FLIP_DISCARD without waitable object if driver rejects it\n"
            "\t\tdesc.Flags &= ~DXGI_SWAP_CHAIN_FLAG_FRAME_LATENCY_WAITABLE_OBJECT;\n"
            "\t\tresult = D3D11CreateDeviceAndSwapChain(NULL,D3D_DRIVER_TYPE_HARDWARE,NULL,flags,NULL,0,D3D11_SDK_VERSION, &desc, &d->swapchain, &d->device, &d->feature, &d->context);\n"
            "\t}\n"
            "\tif( result != S_OK && desc.SwapEffect == DXGI_SWAP_EFFECT_FLIP_DISCARD ) {\n"
            "\t\t// Fallback to legacy BitBlt DISCARD swapchain if FLIP_DISCARD is unsupported\n"
            "\t\tdesc.BufferCount = 1;\n"
            "\t\tdesc.SwapEffect = DXGI_SWAP_EFFECT_DISCARD;\n"
            "\t\tdesc.Flags = 0;\n"
            "\t\tg_dx_allow_tearing = false;\n"
            "\t\tresult = D3D11CreateDeviceAndSwapChain(NULL,D3D_DRIVER_TYPE_HARDWARE,NULL,flags,NULL,0,D3D11_SDK_VERSION, &desc, &d->swapchain, &d->device, &d->feature, &d->context);\n"
            "\t}\n"
            "\tg_dx_flip_model = (result == S_OK && desc.SwapEffect == DXGI_SWAP_EFFECT_FLIP_DISCARD);\n"
            "\tg_dx_waitable = (g_dx_flip_model && (desc.Flags & DXGI_SWAP_CHAIN_FLAG_FRAME_LATENCY_WAITABLE_OBJECT) != 0);\n"
            "\tif( result == S_OK && d->swapchain ) {\n"
            "\t\tif( g_dx_flip_model ) {\n"
            "\t\t\tIDXGIFactory *sc_factory = NULL;\n"
            "\t\t\tif( SUCCEEDED(d->swapchain->GetParent(__uuidof(IDXGIFactory), (void**)&sc_factory)) && sc_factory ) {\n"
            "\t\t\t\tsc_factory->MakeWindowAssociation(window, DXGI_MWA_NO_ALT_ENTER);\n"
            "\t\t\t\tsc_factory->Release();\n"
            "\t\t\t}\n"
            "\t\t\tIDXGISwapChain2 *sc2 = NULL;\n"
            "\t\t\tif( SUCCEEDED(d->swapchain->QueryInterface(__uuidof(IDXGISwapChain2), (void**)&sc2)) && sc2 ) {\n"
            "\t\t\t\tsc2->SetMaximumFrameLatency(1);\n"
            "\t\t\t\tif( g_dx_waitable ) g_dx_latency_event = sc2->GetFrameLatencyWaitableObject();\n"
            "\t\t\t\tsc2->Release();\n"
            "\t\t\t}\n"
            "\t\t}\n"
            "\t\tif( !g_dx_latency_event && d->device ) {\n"
            "\t\t\tIDXGIDevice1 *dev1 = NULL;\n"
            "\t\t\tif( SUCCEEDED(d->device->QueryInterface(__uuidof(IDXGIDevice1), (void**)&dev1)) && dev1 ) {\n"
            "\t\t\t\tdev1->SetMaximumFrameLatency(1);\n"
            "\t\t\t\tdev1->Release();\n"
            "\t\t\t}\n"
            "\t\t}\n"
            "\t}\n"
            "#endif",
            "dx_flip_create",
        )
        _replace_once(
            dx_cpp,
            "HL_PRIM void HL_NAME(dispose_driver)( dx_driver *d ) {\n"
            "\td->swapchain->Release();",
            "HL_PRIM void HL_NAME(dispose_driver)( dx_driver *d ) {\n"
            "#ifdef HL_WIN_DESKTOP\n"
            "\tif( g_dx_latency_event ) { CloseHandle(g_dx_latency_event); g_dx_latency_event = NULL; }\n"
            "\tg_dx_waitable = false;\n"
            "#endif\n"
            "\td->swapchain->Release();",
            "dx_flip_dispose",
        )
        _replace_once(
            dx_cpp,
            "\tHRESULT res = driver->swapchain->ResizeBuffers(1, width, height, (DXGI_FORMAT)format, 0); assert(res == S_OK);",
            "\tUINT sc_flags = g_dx_flip_model ? ((g_dx_allow_tearing ? DXGI_SWAP_CHAIN_FLAG_ALLOW_TEARING : 0) | (g_dx_waitable ? DXGI_SWAP_CHAIN_FLAG_FRAME_LATENCY_WAITABLE_OBJECT : 0)) : 0;\n"
            "\tHRESULT res = driver->swapchain->ResizeBuffers(g_dx_flip_model ? 2 : 1, width, height, (DXGI_FORMAT)format, sc_flags); assert(res == S_OK);",
            "dx_flip_resize",
        )
        _replace_once(
            dx_cpp,
            "HL_PRIM void HL_NAME(present)( int interval, int flags ) {\n"
            "\tHRESULT ret = driver->swapchain->Present(interval, flags);\n"
            "\tif (ret != S_OK && ret != DXGI_STATUS_OCCLUDED) ReportDxError(ret, __LINE__);",
            "HL_PRIM void HL_NAME(present)( int interval, int flags ) {\n"
            "#ifdef HL_WIN_DESKTOP\n"
            "\tif( interval == 0 && g_dx_flip_model && g_dx_allow_tearing && (flags & DXGI_PRESENT_TEST) == 0 ) {\n"
            "\t\tBOOL fullscreen = FALSE;\n"
            "\t\tif( SUCCEEDED(driver->swapchain->GetFullscreenState(&fullscreen, NULL)) && !fullscreen )\n"
            "\t\t\tflags |= DXGI_PRESENT_ALLOW_TEARING;\n"
            "\t}\n"
            "#endif\n"
            "\tHRESULT ret = driver->swapchain->Present(interval, flags);\n"
            "\tif (ret != S_OK && ret != DXGI_STATUS_OCCLUDED) ReportDxError(ret, __LINE__);\n"
            "#ifdef HL_WIN_DESKTOP\n"
            "\tif( ret == S_OK && g_dx_latency_event && (flags & DXGI_PRESENT_TEST) == 0 ) {\n"
            "\t\thl_blocking(true);\n"
            "\t\tWaitForSingleObjectEx(g_dx_latency_event, 100, TRUE);\n"
            "\t\thl_blocking(false);\n"
            "\t}\n"
            "#endif",
            "dx_flip_present",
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
    plat = platforms.current()
    arch = arch or platform.machine()
    cc = plat.c_compiler()
    cxx = plat.cxx_compiler()
    base_flags = plat.hashlink_base_flags(staged, arch)

    stamp_hasher = hashlib.sha256(Path(__file__).read_bytes())
    stamp_hasher.update("\0".join([arch, cc, cxx] + base_flags).encode("utf-8"))
    patch_stamp = stamp_hasher.hexdigest()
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
    # VHACD and meshoptimizer are unused 3D authoring tools stubbed out in Haxe overlay.
    heaps_cpp_sources: list[Path] = []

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
