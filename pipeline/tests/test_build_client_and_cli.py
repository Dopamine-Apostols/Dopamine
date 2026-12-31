"""Comprehensive unit tests for pipeline/build_client.py, dopamine.py, and pipeline/hashlink_patch.py."""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import dopamine
from pipeline import build_client, hashlink_patch, paths, platforms, symbol_bridge, toolchain
from pipeline.tests import _helpers

ROOT = _helpers.ROOT
setUpModule = _helpers.pin_drm_gpus
tearDownModule = _helpers.unpin_drm_gpus


def _make_install_info(base: Path, *, version: str = "11.02.96325", has_steam_air: bool = False) -> paths.InstallInfo:
    swf = base / "BrawlhallaAir.swf"
    if not swf.exists():
        swf.parent.mkdir(parents=True, exist_ok=True)
        swf.write_bytes(b"FWS\x00test-swf")
    return paths.InstallInfo(
        root_dir=base,
        resources_dir=base,
        swf_path=swf,
        swf_sha256=paths.sha256_file(swf),
        swf_size=swf.stat().st_size,
        game_version=version,
        platform_kind="linux-steam",
        has_steam_air=has_steam_air,
        has_sound_engine=True,
    )


def _make_fake_hashlink_src(root: Path, *, include_optional: bool = True, crlf: bool = False) -> Path:
    """Create a minimal synthetic HashLink 1.15 source tree matching all patch_hashlink_tree anchors."""
    files: dict[str, str] = {
        "src/hl.h": (
            "#if defined(HL_WIN) && !defined(HL_LLVM)\n"
            "#endif\n"
            "#ifndef HL_CONSOLE\n"
            "#\tdefine HL_TRACK_ENABLE\n"
            "#endif\n"
            "#ifdef HL_64\n"
            "#\tdefine HL_WSIZE 8\n"
            "#\tdefine IS_64\t1\n"
            "#\tifdef HL_VCC\n"
            '#\t\tdefine _PTR_FMT\tL"%IX"\n'
            "#\telse\n"
            '#\t\tdefine _PTR_FMT\tu"%lX"\n'
            "#\tendif\n"
            "#else\n"
            "#\tdefine HL_WSIZE 4\n"
            "#\tdefine IS_64\t0\n"
            "#\tifdef HL_VCC\n"
            '#\t\tdefine _PTR_FMT\tL"%IX"\n'
            "#\telse\n"
            '#\t\tdefine _PTR_FMT\tu"%X"\n'
            "#\tendif\n"
            "#endif\n"
        ),
        "src/std/thread.c": (
            "    __try{\n"
            "        RaiseException(MS_VC_EXCEPTION, 0, sizeof(info) / sizeof(ULONG_PTR), (ULONG_PTR*)&info);\n"
            "    }\n"
            "    __except (EXCEPTION_EXECUTE_HANDLER){\n"
            "    }\n"
        ),
        "src/gc.c": (
            '#include "hl.h"\n'
            "#\tdefine GC_MAX_MARK_THREADS 4\n"
            "static int gc_mark_threads = GC_MAX_MARK_THREADS;\n"
            "\t\tif( gc_mark_threads > GC_MAX_MARK_THREADS ) gc_mark_threads = GC_MAX_MARK_THREADS;\n\t}\n"
            "\tgc_mthread *inf = &mark_threads[index];\n\twhile( true ) {}\n"
            "\tif( (m > gc_stats.pages_total_memory * gc_mark_threshold || b > gc_stats.pages_blocks * gc_mark_threshold || (gc_flags & GC_FORCE_MAJOR)) && gc_is_active )\n"
            "} gc_stats = {0};\n"
            "\tgc_stop_world(true);\n\tgc_mark();\n\tgc_stop_world(false);\n\tdt = TIMESTAMP() - time;\n"
            "HL_API void hl_gc_enable( bool b ) {}\n"
            "DEFINE_PRIM(_VOID, gc_stats, _REF(_F64) _REF(_F64) _REF(_F64));\n"
            "\tif( lock ) {\n"
            "\t\tif( !t )\n"
            '\t\t\thl_fatal("Can\'t lock GC in unregistered thread");\n'
            "\t\tif( mt ) gc_save_context(t,&lock);\n"
            "\t\tt->gc_blocking++;\n"
            "\t\tif( mt ) hl_mutex_acquire(gc_threads.global_lock);\n"
            "\t} else {\n"
            "\t\tt->gc_blocking--;\n"
            "\t\tif( mt ) hl_mutex_release(gc_threads.global_lock);\n"
            "\t}\n"
            "\t\tgc_threads.stopping_world = true;\n"
            "\t\tfor(i=0;i<gc_threads.count;i++) {\n"
            "\t\t\thl_thread_info *t = gc_threads.threads[i];\n"
            "\t\t\twhile( t->gc_blocking == 0 ) {}; // spinwait\n"
            "\t\t}\n"
            "\t\t// releasing global lock will release all threads\n"
            "\t\tgc_threads.stopping_world = false;\n"
            "#\t\tifdef HL_THREADS\n"
            "\t\tif( t->gc_blocking == 0 )\n"
            "\t\t\tgc_save_context(t,&b);\n"
            "#\t\tendif\n"
            "\t\tt->gc_blocking++;\n"
            "\t\tt->gc_blocking--;\n"
            "\t\tif( t->gc_blocking == 0 && gc_threads.stopping_world ) {\n"
            "#define REGULAR_BITS 16\n"
            "\t\t\tif( bid >= 0 && atomic_bit_set(&page->bmp[bid>>3],1<<(bid&7)) ) {\n"
            "static pextra *extra_pages = NULL;\n#define EXTRA_SIZE (GC_PAGE_SIZE + (4<<10))\n#endif\n"
            "\tstatic int recursions = 0;\n"
            "\tint i = 0;\n"
            "\twhile( gc_will_collide(base_addr,size) ) {\n"
            "\tmunmap(ptr,size);\n#endif\n}\n"
        ),
        "src/allocator.c": (
            "\tif( block < 256 ) {\n"
            "\t\tint num_pages = 0;\n"
            "\t\tint count = 1;\n"
            "\t\tgc_pheader *ph = gc_pages[pid];\n"
            "\t\twhile( ph ) {\n"
            "\t\t\tnum_pages++;\n"
            "\t\t\tph = ph->next_page;\n"
            "\t\t}\n"
            "\t\twhile( num_pages > 8 && (size<<1) / block <= GC_PAGE_SIZE ) {\n"
            "\tfl_cursor nblocks = (fl_cursor)(size >> GC_SBITS[part]);\n"
            "\tint bid = -1;\n"
            "\twhile( ph ) {\n"
            "\t\tp = &ph->alloc;\n"
            "\t\tif( p->need_flush )\n"
            "\t\t\tflush_free_list(ph);\n"
            "\t\tgc_freelist *fl = &p->free;\n"
            "\t\tint k;\n"
            "\t\t\t\tif( c->count == 0 ) fl->current++;\n"
            "\tp->sizes[bid] = (unsigned char)nblocks;\n\tgc_free_pages[pid] = ph;\n\treturn ptr;\n"
            "\t\tph = gc_allocator_new_page(pid, GC_SIZES[part], psize, kind, true);\n"
        ),
        "src/std/sys.c": (
            "\tpstat st;\n\treturn stat((pchar*)path,&st) == 0;\n"
            "HL_PRIM bool hl_sys_rename( vbyte *path, vbyte *newname ) {\n\treturn rename((pchar*)path,(pchar*)newname) == 0;\n}\n"
            "HL_PRIM varray *hl_sys_stat( vbyte *path ) {\n\tpstat s;\n\tvarray *a;\n\tint *i;\n\tif( stat((pchar*)path,&s) != 0 )\n\t\treturn NULL;\n"
        ),
        "src/std/file.c": (
            "HL_PRIM hl_fdesc *hl_file_open( vbyte *name, int mode, bool binary ) {\n"
            "#\tifdef HL_UFOPEN\n"
            '\tstatic const uchar *MODES[] = { USTR("r"), USTR("w"), USTR("a"), USTR("r+"), USTR("rb"), USTR("wb"), USTR("ab"), USTR("rb+") };\n'
            "\tFILE *f = fopen((uchar*)name,MODES[mode|(binary?4:0)]);\n"
            "#\telse\n"
            '\tstatic const char *MODES[] = { "r", "w", "a", "r+", "rb", "wb", "ab", "rb+" };\n'
            "\tFILE *f = fopen((char*)name,MODES[mode|(binary?4:0)]);\n"
            "#\tendif\n"
            "HL_PRIM void hl_file_close( hl_fdesc *f ) {\n\tif( !f ) return;\n\tif( f->f ) fclose(f->f);\n\tf->f = NULL;\n\tf->finalize = NULL;\n}\n"
            '\tFILE *f = fopen((uchar*)name,USTR("rb"));\n#\telse\n\tFILE *f = fopen((char*)name,"rb");\n#\tendif\n\tif( f == NULL )\n\t\treturn NULL;\n\thl_blocking(true);\n'
        ),
        "src/std/random.c": "\thl_rnd_set_seed(r,time ^ (pid | (pid << 16)));\n",
        "libs/fmt/fmt.c": (
            "#include <vorbis/vorbisfile.h>\n"
            "typedef struct _fmt_ogg fmt_ogg;\n"
            "DEFINE_PRIM(_I32, ogg_read, _OGG _BYTES _I32 _I32);\n"
        ),
    }
    if include_optional:
        files.update({
            "libs/ui/ui_win.c": (
                "\t\t\t\t*--(int_val*)regs.Rsp = regs.Rip;\n"
                "\t\t\t\t*--(int_val*)regs.Rsp = regs.Rsp;\n"
            ),
            "libs/ssl/ssl.c": (
                "#if _MSC_VER\n\nstatic void threading_mutex_init_alt\n"
                "#if _MSC_VER\n\tmbedtls_threading_set_alt\n"
                "static int net_read(void *fd, unsigned char *buf, size_t len) {\n"
                "\tint r = recv((SOCKET)(int_val)fd, (char *)buf, (int)len, MSG_NOSIGNAL);\n"
                "\tif( r == SOCKET_ERROR && is_block_error() )\n"
                "\t\treturn MBEDTLS_ERR_SSL_WANT_READ;\n"
                "\treturn r;\n"
                "}\n"
                "static int net_write(void *fd, const unsigned char *buf, size_t len) {\n"
                "\tint r = send((SOCKET)(int_val)fd, (char *)buf, (int)len, MSG_NOSIGNAL);\n"
                "\tif( r == SOCKET_ERROR && is_block_error() )\n"
                "\t\treturn MBEDTLS_ERR_SSL_WANT_WRITE;\n"
                "\treturn r;\n"
                "}\n"
                "\tmbedtls_x509_crt_init(x);\n"
                "\tif ((r = mbedtls_x509_crt_parse_file(x, (char*)file)) != 0) {\n"
                "\tmbedtls_x509_crt_init(x);\n"
                "\tif ((r = mbedtls_x509_crt_parse_path(x, (char*)path)) != 0) {\n"
                "HL_PRIM hl_ssl_cert *HL_NAME(cert_load_defaults)() {\n"
                "\thl_ssl_cert *v = NULL;\n"
                "\tmbedtls_x509_crt *chain = NULL;\n"
                "#if defined(HL_WIN)\n"
                "\tif (SecTrustCopyAnchorCertificates(&certs) != errSecSuccess)\n"
                "\t\treturn NULL;\n"
                "#elif defined(HL_CONSOLE)\n"
                "\tchain = hl_init_cert_chain();\n"
                "#endif\n"
                "\tif (chain != NULL) {\n"
            ),
            "src/std/socket.c": (
                "HL_PRIM int hl_socket_send_char( hl_socket *s, int c ) {\n"
                "\tchar cc;\n"
                "\tcc = (char)(unsigned char)c;\n"
                "\tif( !s )\n"
                "\t\treturn -2;\n"
                "\tif( send(s->sock,&cc,1,MSG_NOSIGNAL) == SOCKET_ERROR )\n"
                "\t\treturn block_error();\n"
                "\treturn 1;\n"
                "}\n"
                "HL_PRIM int hl_socket_send( hl_socket *s, vbyte *buf, int pos, int len ) {\n"
                "\tint r;\n"
                "\tif( !s )\n"
                "\t\treturn -2;\n"
                "\tr = send(s->sock, (char*)buf + pos, len, MSG_NOSIGNAL);\n"
                "\tif( r == SOCKET_ERROR )\n"
                "\t\treturn block_error();\n"
                "\treturn r;\n"
                "}\n"
            ),
            "libs/sdl/gl.c": (
                "#\tinclude <GL/glu.h>\n"
                "DEFINE_PRIM(_BOOL, gl_has_extension, _STRING);\n"
            ),
            "libs/sdl/sdl.c": (
                '\tSDL_SetHint(SDL_HINT_JOYSTICK_ALLOW_BACKGROUND_EVENTS, "1");\n'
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
                "}\n"
                "HL_PRIM void HL_NAME(win_destroy)(SDL_Window *win, SDL_GLContext gl) {\n"
                "\tSDL_DestroyWindow(win);\n"
                "\tSDL_GL_DeleteContext(gl);\n"
                "}\n"
            ),
            "libs/directx/directx.cpp": (
                "#ifdef HL_WIN_DESKTOP\n#include <dxgi.h>\n#include <d3dcommon.h>\n"
                "static dx_driver *driver = NULL;\nstatic IDXGIFactory *factory = NULL;\n"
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
                "\t\tresult = D3D11CreateDeviceAndSwapChain(NULL,D3D_DRIVER_TYPE_HARDWARE,NULL,flags,NULL,0,D3D11_SDK_VERSION, &desc, &d->swapchain, &d->device, &d->feature, &d->context);\n"
                "HL_PRIM void HL_NAME(dispose_driver)( dx_driver *d ) {\n"
                "\td->swapchain->Release();\n"
                "\tHRESULT res = driver->swapchain->ResizeBuffers(1, width, height, (DXGI_FORMAT)format, 0); assert(res == S_OK);\n"
                "HL_PRIM void HL_NAME(present)( int interval, int flags ) {\n"
                "\tHRESULT ret = driver->swapchain->Present(interval, flags);\n"
                "\tif (ret != S_OK && ret != DXGI_STATUS_OCCLUDED) ReportDxError(ret, __LINE__);\n"
            ),
        })
    for rel, content in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        payload = content.replace("\n", "\r\n") if crlf else content
        p.write_bytes(payload.encode("utf-8"))
    # Include a couple of mbedtls files so build_native_hl_static globs them too
    mbed = root / "include" / "mbedtls" / "library"
    mbed.mkdir(parents=True, exist_ok=True)
    (mbed / "aes.c").write_text("int mbed_aes = 0;\n", encoding="utf-8")
    return root


class _FakePopen:
    def __init__(self, lines: list[str], returncode: int = 0) -> None:
        self.stdout = io.StringIO("".join(lines))
        self._returncode = returncode

    def wait(self) -> int:
        return self._returncode


# =============================================================================
# 1. pipeline/hashlink_patch.py
# =============================================================================
class TestHashlinkPatch(unittest.TestCase):
    def test_replace_once_success_crlf_and_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "sample.c"
            p.write_bytes(b"line1\r\nanchor_here\r\nline3\r\n")
            hashlink_patch._replace_once(p, "anchor_here\r\n", "patched_here\n", "lbl_ok")
            raw = p.read_bytes()
            self.assertEqual(raw, b"line1\npatched_here\nline3\n")

            with self.assertRaises(RuntimeError) as missing:
                hashlink_patch._replace_once(p, "not_present", "x", "lbl_miss")
            self.assertIn("lbl_miss", str(missing.exception))
            self.assertIn("expected 1 match, got 0", str(missing.exception))

            p.write_text("dup\ndup\n", encoding="utf-8")
            with self.assertRaises(RuntimeError) as multi:
                hashlink_patch._replace_once(p, "dup", "one", "lbl_dup")
            self.assertIn("expected 1 match, got 2", str(multi.exception))

    def test_patch_hashlink_tree_full_crlf_and_repatch_behavior(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            src = _make_fake_hashlink_src(d / "hl-src", include_optional=True, crlf=True)
            staged = d / "hl-patched"
            # Pre-create stale staged dir to exercise shutil.rmtree(staged)
            staged.mkdir()
            (staged / "stale.txt").write_text("stale", encoding="utf-8")

            res = hashlink_patch.patch_hashlink_tree(src, staged)
            self.assertEqual(res, staged)
            self.assertFalse((staged / "stale.txt").exists())

            # Verify key patches across required & optional files
            self.assertIn("DOPAMINE_ENABLE_TRACK", (staged / "src" / "hl.h").read_text(encoding="utf-8"))
            self.assertIn("HL_GC_MIN_BASE", (staged / "src" / "gc.c").read_text(encoding="utf-8"))
            self.assertIn("DOPAMINE_PAGE_CACHE_MAX", (staged / "src" / "gc.c").read_text(encoding="utf-8"))
            self.assertIn("HL_GC_PAGE_CAP", (staged / "src" / "allocator.c").read_text(encoding="utf-8"))
            self.assertIn("HL_RANDOM_SEED", (staged / "src" / "std" / "random.c").read_text(encoding="utf-8"))
            self.assertIn("DOPAMINE_NO_VORBIS", (staged / "libs" / "fmt" / "fmt.c").read_text(encoding="utf-8"))
            self.assertIn("regs.Rsp -= sizeof(int_val)", (staged / "libs" / "ui" / "ui_win.c").read_text(encoding="utf-8"))
            self.assertIn("#ifdef _WIN32", (staged / "libs" / "ssl" / "ssl.c").read_text(encoding="utf-8"))
            self.assertIn("hl_socket_send_char", (staged / "src" / "std" / "socket.c").read_text(encoding="utf-8"))
            self.assertIn("gl_load_program_binary", (staged / "libs" / "sdl" / "gl.c").read_text(encoding="utf-8"))
            self.assertIn("DOPAMINE_GL_MAX_QUEUED_FRAMES", (staged / "libs" / "sdl" / "sdl.c").read_text(encoding="utf-8"))
            self.assertIn("DXGI_SWAP_EFFECT_FLIP_DISCARD", (staged / "libs" / "directx" / "directx.cpp").read_text(encoding="utf-8"))

            # Idempotent re-run from clean src_orig onto existing staged succeeds
            hashlink_patch.patch_hashlink_tree(src, staged)
            self.assertIn("HL_GC_MIN_BASE", (staged / "src" / "gc.c").read_text(encoding="utf-8"))

            # Double-patching an already-patched tree must fail loudly (anchors no longer match)
            with self.assertRaises(RuntimeError) as ctx:
                hashlink_patch.patch_hashlink_tree(staged, d / "hl-double")
            self.assertIn("hl_win_llvm_uchar", str(ctx.exception))

    def test_patch_hashlink_tree_without_optional_files_and_missing_anchor(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            src = _make_fake_hashlink_src(d / "hl-min", include_optional=False)
            staged = hashlink_patch.patch_hashlink_tree(src, d / "staged-min")
            self.assertTrue((staged / "src" / "gc.c").is_file())
            self.assertFalse((staged / "libs" / "directx" / "directx.cpp").exists())

            # Corrupt an anchor in src/std/random.c and verify RuntimeError names it
            (src / "src" / "std" / "random.c").write_text("// missing anchor\n", encoding="utf-8")
            with self.assertRaises(RuntimeError) as ctx:
                hashlink_patch.patch_hashlink_tree(src, d / "staged-bad")
            self.assertIn("random_seed", str(ctx.exception))
            self.assertIn("random.c", str(ctx.exception))

    def test_compile_helpers_and_cc_supports_flag(self) -> None:
        fake_res = subprocess.CompletedProcess(["cc"], 0, stdout="ok", stderr="")
        with mock.patch.object(hashlink_patch.subprocess, "run", return_value=fake_res) as m_run:
            self.assertEqual(hashlink_patch._compile_one(["cc", "-c", "a.c"]), (0, "ok"))
            self.assertTrue(hashlink_patch._cc_supports_flag("clang", "-fzero-init-padding-bits=all"))
            self.assertEqual(m_run.call_count, 2)

        fail_res = subprocess.CompletedProcess(["cc"], 1, stdout="", stderr="unknown")
        with mock.patch.object(hashlink_patch.subprocess, "run", return_value=fail_res):
            self.assertFalse(hashlink_patch._cc_supports_flag("clang", "-funknown"))

        with mock.patch.object(hashlink_patch.subprocess, "run", side_effect=OSError("no cc")):
            self.assertFalse(hashlink_patch._cc_supports_flag("missing-cc", "-O2"))

        fake_plat = mock.Mock()
        fake_plat.sdl2_cflags.return_value = ["-I/fake/SDL2"]
        with mock.patch.object(platforms, "current", return_value=fake_plat):
            self.assertEqual(hashlink_patch._sdl2_cflags(), ["-I/fake/SDL2"])

    def test_build_native_hl_static_build_cache_rebuild_and_failure(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            src = _make_fake_hashlink_src(d / "hl-src", include_optional=True)
            out_dir = d / "out"

            fake_plat = mock.Mock()
            fake_plat.c_compiler.return_value = "fake-clang"
            fake_plat.cxx_compiler.return_value = "fake-clang++"
            fake_plat.archiver.return_value = "fake-ar"
            fake_plat.hashlink_base_flags.return_value = ["-O3", "-std=c11", "-DLIBHL_STATIC"]
            fake_plat.hashlink_driver_sources.side_effect = lambda s: [
                (s / "libs" / "sdl" / "sdl.c", False, ["-I/sdl"]),
                (s / "libs" / "directx" / "directx.cpp", True, ["-DWIN32"]),
            ]
            fake_plat.hashlink_ui_sources.side_effect = lambda s: [s / "libs" / "ui" / "ui_stub.c"]

            compiled_cmds: list[list[str]] = []

            def fake_compile(cmd: list[str]) -> tuple[int, str]:
                compiled_cmds.append(cmd)
                return 0, ""

            ar_calls: list[list[str]] = []

            def fake_ar(cmd: list[str], check: bool = False) -> subprocess.CompletedProcess[str]:
                ar_calls.append(cmd)
                Path(cmd[2]).write_bytes(b"!<arch>\n")
                return subprocess.CompletedProcess(cmd, 0)

            with mock.patch.object(platforms, "current", return_value=fake_plat), \
                    mock.patch.object(hashlink_patch, "_cc_supports_flag", return_value=True), \
                    mock.patch.object(hashlink_patch, "_compile_one", side_effect=fake_compile), \
                    mock.patch.object(hashlink_patch.subprocess, "run", side_effect=fake_ar), \
                    contextlib.redirect_stdout(io.StringIO()):
                res = hashlink_patch.build_native_hl_static(src, out_dir, arch="x86_64")

            self.assertEqual(res["libhl"], out_dir / "libhl.a")
            self.assertEqual(res["libs"], out_dir / "libhl_libs.a")
            self.assertTrue((out_dir / ".patch-stamp").is_file())
            self.assertEqual(len(ar_calls), 2)
            # C++ job swaps -std=c11 for -std=c++17 and uses cxx compiler
            cpp_cmds = [c for c in compiled_cmds if c[0] == "fake-clang++"]
            self.assertEqual(len(cpp_cmds), 1)
            self.assertIn("-std=c++17", cpp_cmds[0])
            self.assertNotIn("-std=c11", cpp_cmds[0])
            # SSL jobs include -fzero-init-padding-bits=all
            ssl_cmds = [c for c in compiled_cmds if "ssl.c" in c[2] or "aes.c" in c[2]]
            self.assertTrue(ssl_cmds)
            self.assertTrue(all("-fzero-init-padding-bits=all" in c for c in ssl_cmds))

            # Second call with matching stamp hits cache without patching or compiling
            with mock.patch.object(platforms, "current", return_value=fake_plat), \
                    mock.patch.object(hashlink_patch, "patch_hashlink_tree") as m_patch, \
                    mock.patch.object(hashlink_patch, "_compile_one") as m_comp:
                res_cached = hashlink_patch.build_native_hl_static(src, out_dir, arch="x86_64")
            self.assertEqual(res_cached, res)
            m_patch.assert_not_called()
            m_comp.assert_not_called()

            # Stale stamp forces rebuild & unlinks pre-existing archives
            (out_dir / ".patch-stamp").write_text("stale-stamp\n", encoding="utf-8")
            with mock.patch.object(platforms, "current", return_value=fake_plat), \
                    mock.patch.object(hashlink_patch, "_cc_supports_flag", return_value=False), \
                    mock.patch.object(hashlink_patch, "_compile_one", return_value=(0, "")), \
                    mock.patch.object(hashlink_patch.subprocess, "run", side_effect=fake_ar), \
                    contextlib.redirect_stdout(io.StringIO()):
                hashlink_patch.build_native_hl_static(src, out_dir, arch="x86_64")
            self.assertEqual(len(ar_calls), 4)

            # Compile failure surfaces RuntimeError with compiler diagnostics
            (out_dir / ".patch-stamp").write_text("bad\n", encoding="utf-8")
            with mock.patch.object(platforms, "current", return_value=fake_plat), \
                    mock.patch.object(hashlink_patch, "_cc_supports_flag", return_value=False), \
                    mock.patch.object(hashlink_patch, "_compile_one", return_value=(1, "fatal: syntax error")), \
                    contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(RuntimeError) as ctx:
                    hashlink_patch.build_native_hl_static(src, out_dir, arch="x86_64")
            self.assertIn("fatal: syntax error", str(ctx.exception))


# =============================================================================
# 2. pipeline/build_client.py
# =============================================================================
class TestBuildClientHelpers(unittest.TestCase):
    def test_step_and_run_cmd_success_log_tail_and_failure(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            build_client.step(3, "Testing step output")
        self.assertEqual(buf.getvalue().strip(), f"step 3/{build_client.TOTAL_STEPS}: Testing step output")

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            log_path = d / "logs" / "build.log"
            lines = [f"line-{i}\n" for i in range(45)]
            seen_env: dict[str, str] = {}

            def fake_popen(cmd, **kwargs):
                seen_env.update(kwargs["env"])
                return _FakePopen(lines, returncode=0)

            out = io.StringIO()
            with mock.patch.object(build_client.subprocess, "Popen", side_effect=fake_popen), \
                    contextlib.redirect_stdout(out):
                build_client.run_cmd(["echo", "hello"], cwd=d, log=log_path)

            self.assertEqual(seen_env["PYTHONUTF8"], "1")
            self.assertEqual(seen_env["PYTHONIOENCODING"], "utf-8:replace")
            self.assertTrue(log_path.is_file())
            log_txt = log_path.read_text(encoding="utf-8")
            self.assertIn("echo hello", log_txt)
            self.assertIn("line-44", log_txt)

            # Non-zero exit raises BuildError with exit code and tail
            with mock.patch.object(
                build_client.subprocess,
                "Popen",
                return_value=_FakePopen(["err-1\n", "err-2\n"], returncode=7),
            ), contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(build_client.BuildError) as ctx:
                    build_client.run_cmd(["tool", "--fail"], cwd=d, env={"FOO": "1"})
            self.assertIn("exit 7", str(ctx.exception))
            self.assertIn("err-2", str(ctx.exception))

    def test_is_reparse_link_and_symlink_force_variants(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            reg = d / "reg.txt"
            reg.write_text("hi", encoding="utf-8")
            self.assertFalse(build_client._is_reparse_link(reg))

            # Fake junction objects
            junc_true = mock.Mock()
            junc_true.is_symlink.return_value = False
            junc_true.is_junction.return_value = True
            self.assertTrue(build_client._is_reparse_link(junc_true))

            junc_err = mock.Mock()
            junc_err.is_symlink.return_value = False
            junc_err.is_junction.side_effect = OSError("boom")
            self.assertFalse(build_client._is_reparse_link(junc_err))

            # Replacing existing regular file and existing directory
            target_dir = d / "target"
            target_dir.mkdir()
            (target_dir / "f.txt").write_text("data", encoding="utf-8")

            existing_file = d / "was_file"
            existing_file.write_text("old", encoding="utf-8")
            build_client._symlink_force(existing_file, target_dir)
            self.assertEqual((existing_file / "f.txt").read_text(encoding="utf-8"), "data")

            existing_dir = d / "was_dir"
            existing_dir.mkdir()
            (existing_dir / "old.txt").write_text("old", encoding="utf-8")
            build_client._symlink_force(existing_dir, target_dir)
            self.assertEqual((existing_dir / "f.txt").read_text(encoding="utf-8"), "data")

            # Existing reparse junction takes rmdir() branch
            reparse_dir = d / "was_junction"
            reparse_dir.mkdir()
            with mock.patch.object(build_client, "_is_reparse_link", return_value=True):
                build_client._symlink_force(reparse_dir, target_dir)
            self.assertEqual((reparse_dir / "f.txt").read_text(encoding="utf-8"), "data")

            # Non-Windows OSError propagates
            with mock.patch.object(Path, "symlink_to", side_effect=OSError("no perms")), \
                    mock.patch.object(build_client.platform, "system", return_value="Linux"):
                with self.assertRaises(OSError):
                    build_client._symlink_force(d / "fail_link", target_dir)

            # Windows OSError fallback: PowerShell junction succeeds
            ps_ok = subprocess.CompletedProcess(["powershell"], 0)
            with mock.patch.object(Path, "symlink_to", side_effect=OSError("priv")), \
                    mock.patch.object(build_client.platform, "system", return_value="Windows"), \
                    mock.patch.object(build_client.subprocess, "run", return_value=ps_ok) as m_ps:
                build_client._symlink_force(d / "win_junc", target_dir)
            m_ps.assert_called_once()

            # Windows OSError fallback: PowerShell fails -> copytree
            ps_fail = subprocess.CompletedProcess(["powershell"], 1)
            win_copy = d / "win_copy_dir"
            with mock.patch.object(Path, "symlink_to", side_effect=OSError("priv")), \
                    mock.patch.object(build_client.platform, "system", return_value="Windows"), \
                    mock.patch.object(build_client.subprocess, "run", return_value=ps_fail):
                build_client._symlink_force(win_copy, target_dir)
            self.assertEqual((win_copy / "f.txt").read_text(encoding="utf-8"), "data")

            # Windows OSError fallback: PowerShell raises OSError -> copytree
            win_copy2 = d / "win_copy_dir2"
            with mock.patch.object(Path, "symlink_to", side_effect=OSError("priv")), \
                    mock.patch.object(build_client.platform, "system", return_value="Windows"), \
                    mock.patch.object(build_client.subprocess, "run", side_effect=OSError("no ps")):
                build_client._symlink_force(win_copy2, target_dir)
            self.assertEqual((win_copy2 / "f.txt").read_text(encoding="utf-8"), "data")

            # Windows OSError fallback for file target -> copy2
            win_file = d / "win_copy_file"
            with mock.patch.object(Path, "symlink_to", side_effect=OSError("priv")), \
                    mock.patch.object(build_client.platform, "system", return_value="Windows"):
                build_client._symlink_force(win_file, reg)
            self.assertEqual(win_file.read_text(encoding="utf-8"), "hi")

    def test_tool_env_vars_patch_text_helpers_and_clean_heaps(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            with mock.patch.dict(os.environ, {"PYTHONPATH": ""}, clear=False):
                env1 = build_client._tool_env_vars(d, {"EXTRA": "1"})
            self.assertEqual(env1["BH_PORT_ROOT"], str(d))
            self.assertEqual(env1["PYTHONPATH"], str(build_client.ROOT / "engine"))
            self.assertEqual(env1["EXTRA"], "1")

            with mock.patch.dict(os.environ, {"PYTHONPATH": "/existing/py"}, clear=False):
                env2 = build_client._tool_env_vars(d)
            self.assertTrue(env2["PYTHONPATH"].endswith(os.pathsep + "/existing/py"))

            # _patch_text branches
            self.assertEqual(build_client._patch_text("a b c", "b", "B", "f.hx"), "a B c")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(build_client._patch_text("a b c", "z", "Z", "f.hx", optional=True), "a b c")
            with self.assertRaises(build_client.BuildError):
                build_client._patch_text("a b b", "b", "B", "f.hx")

            # build_native_helpers delegates to platform backend
            fake_plat = mock.Mock()
            fake_plat.build_native_helpers.return_value = {"audio": d / "audio"}
            self.assertEqual(build_client.build_native_helpers(d, plat=fake_plat), {"audio": d / "audio"})

            # ensure_hashlink_libs: bootstraps toolchain only when hl.h is missing
            tools_dir = d / ".tools"
            build_dir = d / "build"
            fake_plat.arch_tag = "x86_64"
            with mock.patch.object(platforms, "current", return_value=fake_plat), \
                    mock.patch.object(toolchain, "tools_dir", return_value=tools_dir), \
                    mock.patch.object(toolchain, "ensure_toolchain") as m_ens, \
                    mock.patch.object(paths, "build_root", return_value=build_dir), \
                    mock.patch.object(hashlink_patch, "build_native_hl_static") as m_hl, \
                    contextlib.redirect_stdout(io.StringIO()):
                patched, libhl, libhl_libs = build_client.ensure_hashlink_libs()
            m_ens.assert_called_once()
            m_hl.assert_called_once()
            self.assertEqual(libhl, build_dir / "hashlink-x86_64" / "libhl.a")
            self.assertEqual(libhl_libs, build_dir / "hashlink-x86_64" / "libhl_libs.a")
            self.assertEqual(patched, build_dir / "hashlink-x86_64" / "hl-src-patched")

            # When hl.h exists, ensure_toolchain is skipped
            hl_h = tools_dir / "hashlink-src" / "src" / "hl.h"
            hl_h.parent.mkdir(parents=True)
            hl_h.write_text("// hl", encoding="utf-8")
            with mock.patch.object(platforms, "current", return_value=fake_plat), \
                    mock.patch.object(toolchain, "tools_dir", return_value=tools_dir), \
                    mock.patch.object(toolchain, "ensure_toolchain") as m_ens2, \
                    mock.patch.object(paths, "build_root", return_value=build_dir), \
                    mock.patch.object(hashlink_patch, "build_native_hl_static"):
                build_client.ensure_hashlink_libs()
            m_ens2.assert_not_called()

            # prepare_clean_heaps_lib copies heaps and deletes shadowed *.hl.hx
            heaps_lib = d / "heaps_lib"
            (heaps_lib / "hxd").mkdir(parents=True)
            (heaps_lib / "hxd" / "Window.hl.hx").write_text("orig", encoding="utf-8")
            (heaps_lib / "hxd" / "System.hl.hx").write_text("orig2", encoding="utf-8")
            (heaps_lib / "hxd" / "Keep.hx").write_text("keep", encoding="utf-8")
            heaps_patched = d / "heaps-patched"
            (heaps_patched / "hxd").mkdir(parents=True)
            (heaps_patched / "hxd" / "System.hl.hx").write_text("patched", encoding="utf-8")
            overlay = d / "overlay"
            (overlay / "hxd").mkdir(parents=True)
            (overlay / "hxd" / "Window.hl.hx").write_text("overlay", encoding="utf-8")
            work = d / "work"
            with mock.patch.object(toolchain, "haxelib_dir", return_value=heaps_lib):
                clean = build_client.prepare_clean_heaps_lib(work, heaps_patched, overlay)
                self.assertFalse((clean / "hxd" / "Window.hl.hx").exists())
                self.assertFalse((clean / "hxd" / "System.hl.hx").exists())
                self.assertTrue((clean / "hxd" / "Keep.hx").exists())
                # Second call reuses existing dir and tolerates overlay_dir=None
                clean2 = build_client.prepare_clean_heaps_lib(work, heaps_patched, None)
                self.assertEqual(clean2, clean)


class TestBuildClientPipeline(unittest.TestCase):
    def test_stage_work_tree_copies_symbols_and_swf_once(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            fake_root = d / "repo"
            sym_src = fake_root / "engine" / "symbols"
            sym_src.mkdir(parents=True)
            for name in (
                "10.11.json",
                "10.11.aliases.json",
                f"{build_client.REF_VERSION}.json",
                f"{build_client.REF_VERSION}.aliases.json",
                f"10.11_to_{build_client.REF_VERSION}.json",
            ):
                (sym_src / name).write_text("{}", encoding="utf-8")

            tools_dir = d / "tools"
            tools_dir.mkdir()
            work = d / "work"
            info_unknown = _make_install_info(d / "game", version="unknown")

            with mock.patch.object(build_client, "ROOT", fake_root), \
                    mock.patch.object(toolchain, "tools_dir", return_value=tools_dir):
                ver = build_client.stage_work_tree(work, info_unknown)
                self.assertEqual(ver, "11.01.local")
                self.assertTrue((work / "client" / "symbols" / "10.11.json").is_file())
                self.assertTrue((work / "build" / "version-names" / f"10.11_to_{build_client.REF_VERSION}.json").is_file())
                swf_dst = work / "versions" / "11.01.local" / "BrawlhallaAir.swf"
                self.assertTrue(swf_dst.is_file())

                # Re-running with same SWF skips copying
                with mock.patch.object(build_client.shutil, "copy2", wraps=build_client.shutil.copy2) as m_cp:
                    ver2 = build_client.stage_work_tree(work, info_unknown)
                self.assertEqual(ver2, "11.01.local")
                copied_dsts = [Path(c.args[1]) for c in m_cp.call_args_list]
                self.assertNotIn(swf_dst, copied_dsts)

    def test_decompile_and_bridge_ref_fastpath_and_bridge_path(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            fake_root = d / "repo"
            sym_src = fake_root / "engine" / "symbols"
            sym_src.mkdir(parents=True)
            ref_ver = build_client.REF_VERSION
            (sym_src / f"{ref_ver}.json").write_text(json.dumps({"input_sha256": "abc123"}), encoding="utf-8")
            (sym_src / f"{ref_ver}.aliases.json").write_text("{}", encoding="utf-8")
            (sym_src / f"10.11_to_{ref_ver}.json").write_text("{}", encoding="utf-8")
            (sym_src / f"{ref_ver}.recovered.json").write_text('{"ed": 1}', encoding="utf-8")

            work = d / "work"
            (work / "client" / "symbols").mkdir(parents=True)
            (work / "build" / "version-names").mkdir(parents=True)
            (work / "client" / "symbols" / f"{ref_ver}.json").write_text(
                json.dumps({"input_sha256": "abc123"}), encoding="utf-8"
            )
            stale_rec = work / "src" / "as3-recovered" / ref_ver
            stale_rec.mkdir(parents=True)
            (stale_rec / "old.as").write_text("old", encoding="utf-8")

            cmds: list[list[str]] = []
            with mock.patch.object(build_client, "ROOT", fake_root), \
                    mock.patch.object(toolchain, "java_bin", return_value=Path("/fake/java")), \
                    mock.patch.object(toolchain, "ffdec_jar", return_value=Path("/fake/ffdec.jar")), \
                    mock.patch.object(build_client, "run_cmd", side_effect=lambda cmd, **kw: cmds.append(cmd)):
                ref_map = build_client.decompile_and_bridge(work, ref_ver, d / "build.log")

            self.assertEqual(ref_map, {})
            self.assertEqual(len(cmds), 3)
            self.assertFalse(stale_rec.exists())
            self.assertEqual(
                (work / "build" / f"recovered-{ref_ver}.json").read_text(encoding="utf-8"),
                '{"ed": 1}',
            )

            # Bridge path: different version + unreadable/invalid JSON exercises _input_sha except
            new_ver = "11.03.99999"
            (work / "client" / "symbols" / f"{new_ver}.json").write_text("{bad json", encoding="utf-8")
            fake_sym_ev = mock.Mock()
            fake_sym_ev.swf_strings.return_value = {"str1"}
            fake_tools_pkg = mock.Mock(symbol_evidence=fake_sym_ev)

            cmds.clear()
            with mock.patch.object(build_client, "ROOT", fake_root), \
                    mock.patch.object(toolchain, "java_bin", return_value=Path("/fake/java")), \
                    mock.patch.object(toolchain, "ffdec_jar", return_value=Path("/fake/ffdec.jar")), \
                    mock.patch.object(build_client, "run_cmd", side_effect=lambda cmd, **kw: cmds.append(cmd)), \
                    mock.patch.dict(sys.modules, {"tools": fake_tools_pkg, "tools.symbol_evidence": fake_sym_ev}), \
                    mock.patch.object(symbol_bridge, "build_ref_to_local", return_value={"var_1": "var_2"}), \
                    mock.patch.object(symbol_bridge, "bridge_aliases", return_value=({"a": "b"}, 5, 1)), \
                    mock.patch.object(symbol_bridge, "bridge_version_names", return_value=({"x": "y"}, 3, 0)), \
                    mock.patch.object(symbol_bridge, "bridge_recovered_edits", return_value={"r": 1}), \
                    contextlib.redirect_stdout(io.StringIO()):
                ref_map2 = build_client.decompile_and_bridge(work, new_ver, d / "build.log")

            self.assertEqual(ref_map2, {"var_1": "var_2"})
            self.assertEqual(len(cmds), 3)
            self.assertEqual(json.loads((work / "client" / "symbols" / f"{new_ver}.aliases.json").read_text(encoding="utf-8")), {"a": "b"})
            self.assertEqual(json.loads((work / "build" / "version-names" / f"10.11_to_{new_ver}.json").read_text(encoding="utf-8")), {"x": "y"})
            self.assertEqual(json.loads((work / "build" / f"recovered-{new_ver}.json").read_text(encoding="utf-8")), {"r": 1})

    def test_convert_to_haxe_and_heaps_cache_miss_hit_and_no_converter_files(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            fake_root = d / "repo"
            tools_dir = fake_root / "engine" / "tools"
            (tools_dir / "as3_to_haxe_passes").mkdir(parents=True)
            (tools_dir / "as3_to_haxe.py").write_text("# conv\n", encoding="utf-8")
            (tools_dir / "as3_to_haxe_passes" / "p1.py").write_text("# pass1\n", encoding="utf-8")

            openfl_lib = d / "libs" / "openfl"
            (openfl_lib / "src").mkdir(parents=True)
            lime_lib = d / "libs" / "lime"
            (lime_lib / "src").mkdir(parents=True)

            work = d / "work"
            ver = "11.02.96325"
            (work / "client" / "symbols").mkdir(parents=True)
            (work / "client" / "symbols" / f"{ver}.aliases.json").write_text("{}", encoding="utf-8")

            cmds: list[list[str]] = []

            def fake_run(cmd: list[str], **kw) -> None:
                cmds.append(cmd)
                if "port_raw_export.py" in cmd:
                    (work / "build" / "official-game" / "src").mkdir(parents=True, exist_ok=True)
                    (work / "build" / "official-game" / "bh-raw-game.txt").write_text("ok", encoding="utf-8")
                    (work / "build" / "official-openfl" / "runtime").mkdir(parents=True, exist_ok=True)
                elif "dump" in cmd:
                    heaps_out = work / "build" / f"port-heaps-{ver}" / "e1"
                    heaps_out.mkdir(parents=True, exist_ok=True)
                    (heaps_out / "types.xml").write_text("<haxe/>", encoding="utf-8")

            def fake_haxelib(name: str) -> Path:
                return openfl_lib if name == "openfl" else lime_lib

            # Cache miss: runs raw export + dump + stubs
            with mock.patch.object(build_client, "ROOT", fake_root), \
                    mock.patch.object(toolchain, "haxe_env", return_value={"HAXE": "1"}), \
                    mock.patch.object(toolchain, "haxelib_dir", side_effect=fake_haxelib), \
                    mock.patch.object(build_client, "run_cmd", side_effect=fake_run), \
                    contextlib.redirect_stdout(io.StringIO()):
                game_src, stubs_dir, rt_dir, heaps_patched = build_client.convert_to_haxe_and_heaps(work, ver, d / "log")

            self.assertEqual(game_src, (work / "build" / "official-game" / "src").resolve())
            self.assertEqual(stubs_dir.name, "stubs")
            self.assertEqual(rt_dir.name, "runtime")
            self.assertEqual(heaps_patched.name, "heaps-patched")
            self.assertEqual(len(cmds), 3)
            self.assertTrue((work / "build" / "official-openfl" / "build.hxml").is_file())

            # Cache hit: stages runtime from version-tools and skips raw export + dump
            stage_dir = work / "build" / "version-tools" / ver / "stage1"
            (stage_dir / "port" / "runtime" / "haxe").mkdir(parents=True)
            (stage_dir / "STAGE.json").write_text("{}", encoding="utf-8")
            (stage_dir / "port" / "runtime" / "haxe" / "RuntimeTest.hx").write_text("class RuntimeTest {}", encoding="utf-8")
            cmds.clear()
            with mock.patch.object(build_client, "ROOT", fake_root), \
                    mock.patch.object(toolchain, "haxe_env", return_value={"HAXE": "1"}), \
                    mock.patch.object(toolchain, "haxelib_dir", side_effect=fake_haxelib), \
                    mock.patch.object(build_client, "run_cmd", side_effect=fake_run), \
                    contextlib.redirect_stdout(io.StringIO()):
                build_client.convert_to_haxe_and_heaps(work, ver, d / "log", force=False)

            self.assertEqual(len(cmds), 2)
            self.assertIn("stage", cmds[0])
            self.assertIn("stubs", cmds[1])
            self.assertTrue((work / "build" / "official-openfl" / "runtime" / "RuntimeTest.hx").is_file())

            # Empty converter files branch (converter_hash = "none") + force=True
            (tools_dir / "as3_to_haxe.py").unlink()
            (tools_dir / "as3_to_haxe_passes" / "p1.py").unlink()
            cmds.clear()
            with mock.patch.object(build_client, "ROOT", fake_root), \
                    mock.patch.object(toolchain, "haxe_env", return_value={"HAXE": "1"}), \
                    mock.patch.object(toolchain, "haxelib_dir", side_effect=fake_haxelib), \
                    mock.patch.object(build_client, "run_cmd", side_effect=fake_run), \
                    contextlib.redirect_stdout(io.StringIO()):
                build_client.convert_to_haxe_and_heaps(work, ver, d / "log", force=True)
            self.assertTrue((work / "build" / "official-game" / ".dopamine-aliases.sha256").read_text(encoding="utf-8").strip().endswith(":none"))

    def test_assemble_official_overlay_and_metal_overlays(self) -> None:
        _helpers.ensure_engine_tools_path()
        import nc_layer  # type: ignore

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            fake_root = d / "repo"
            off_rt = fake_root / "engine" / "official" / "runtime"
            (off_rt / "bh").mkdir(parents=True)
            (off_rt / "port").mkdir(parents=True)
            (off_rt / "bh" / "Feature.hx").write_text("var x = var_10;\n", encoding="utf-8")
            (off_rt / "port" / "Base.hx").write_text("class Base {}\n", encoding="utf-8")

            work = d / "work"
            game_src = d / "game"
            stubs_dir = d / "stubs"
            rt_dir = d / "rt"
            for p in (work, game_src, stubs_dir, rt_dir):
                p.mkdir(parents=True)

            (stubs_dir / "StubTarget.hx").write_text("STUB_OLD\n", encoding="utf-8")
            (rt_dir / "RtTarget.hx").write_text("RT_OLD\n", encoding="utf-8")
            (game_src / "HttpCall.hx").write_text("var_99(var_88.data,var_77);\n", encoding="utf-8")
            (game_src / "Class_200.hx").write_text("class Class_200 {}\n", encoding="utf-8")

            fake_engine_patches = [
                ("StubTarget.hx", "STUB_OLD", "STUB_NEW"),
                ("RtTarget.hx", "RT_OLD", "RT_NEW"),
            ]
            fake_game_patches = [
                ("HttpCall.hx", "var_1(var_2.data,var_3);", "REPLACED"),
                ("Class_100.hx", "MISSING_ANCHOR", "NEW"),
                ("Class_999.hx", "NOT_FOUND_FILE", "NEW"),
            ]

            fake_plat = mock.Mock()
            fake_plat.hxml_extra_defines.return_value = ["dopamine_metal"]

            with mock.patch.object(build_client, "ROOT", fake_root), \
                    mock.patch.object(nc_layer, "ENGINE_PATCHES", fake_engine_patches), \
                    mock.patch.object(nc_layer, "GAME_PATCHES", fake_game_patches), \
                    mock.patch.object(platforms, "current", return_value=fake_plat), \
                    mock.patch.object(build_client, "_apply_metal_lib_overlays") as m_metal, \
                    contextlib.redirect_stdout(io.StringIO()):
                overlay = build_client.assemble_official_overlay(
                    work, game_src, stubs_dir, rt_dir, {"var_10": "var_20", "Class_100": "Class_200"}
                )

            m_metal.assert_called_once_with(overlay)
            self.assertEqual((overlay / "bh" / "Feature.hx").read_text(encoding="utf-8"), "var x = var_20;\n")
            self.assertEqual((overlay / "StubTarget.hx").read_text(encoding="utf-8"), "STUB_NEW\n")
            self.assertEqual((overlay / "RtTarget.hx").read_text(encoding="utf-8"), "RT_NEW\n")
            self.assertIn("AirCoerce.forCallee(var_99, 0, var_88.data)", (overlay / "HttpCall.hx").read_text(encoding="utf-8"))

            # Missing engine patch source raises BuildError
            with mock.patch.object(build_client, "ROOT", fake_root), \
                    mock.patch.object(nc_layer, "ENGINE_PATCHES", [("NoSuch.hx", "a", "b")]), \
                    mock.patch.object(nc_layer, "GAME_PATCHES", []):
                with self.assertRaises(build_client.BuildError) as ctx1:
                    build_client.assemble_official_overlay(work, game_src, stubs_dir, rt_dir, {})
            self.assertIn("engine patch source missing", str(ctx1.exception))

            # Missing required GAME_PATCHES target file raises BuildError
            with mock.patch.object(build_client, "ROOT", fake_root), \
                    mock.patch.object(nc_layer, "ENGINE_PATCHES", []), \
                    mock.patch.object(nc_layer, "GAME_PATCHES", [("MissingRequired.hx", "a", "b")]), \
                    contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(build_client.BuildError) as ctx2:
                    build_client.assemble_official_overlay(work, game_src, stubs_dir, rt_dir, {})
            self.assertIn("MissingRequired.hx", str(ctx2.exception))

    def test_apply_metal_lib_overlays_patches_heaps_and_hlsdl(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            heaps = d / "heaps"
            hlsdl = d / "hlsdl"
            overlay = d / "overlay"
            (heaps / "h3d").mkdir(parents=True)
            (heaps / "hxd").mkdir(parents=True)
            (hlsdl / "sdl").mkdir(parents=True)
            overlay.mkdir()

            (heaps / "h3d" / "Engine.hx").write_text(
                "\t\t#if js\n\t\tdriver = js.Browser.supported ? new h3d.impl.GlDriver(antiAlias) : new h3d.impl.NullDriver();\n"
                "\t\t#else\n\t\tdriver = new h3d.impl.GlDriver(antiAlias);\n\t\t#end\n",
                encoding="utf-8",
            )
            (heaps / "hxd" / "Window.hl.hx").write_text(
                "\t#if heaps_vulkan\n\tpublic static var USE_VULKAN = false;\n\t#end\n"
                "\t\t#if heaps_vulkan\n\t\tif( USE_VULKAN ) sdlFlags |= sdl.Window.SDL_WINDOW_VULKAN;\n\t\t#end\n",
                encoding="utf-8",
            )
            (hlsdl / "sdl" / "Window.hx").write_text(
                "\tvar win : WinPtr;\n\tvar glctx : GLContext;\n"
                "\t\twhile( true ) {\n"
                "\t\t\twin = winCreateEx(x, y, width, height, sdlFlags);\n"
                '\t\t\tif( win == null ) throw "Failed to create window";\n'
                "\t\t\tglctx = winGetGLContext(win);\n"
                "\t\t\tif( glctx == null || !GL.init() || !testGL() ) {\n"
                "\t\t\t\tdestroy();\n"
                "\t\t\t\tif( Sdl.onGlContextRetry() ) continue;\n"
                "\t\t\t\tSdl.onGlContextError();\n"
                "\t\t\t}\n"
                "\t\t\tbreak;\n"
                "\t\t}\n"
                "\tfunction set_vsync(v) {\n\t\tif( vsync == v ) return v;\n\t\tsetVsync(v);\n\t\treturn vsync = v;\n\t}\n"
                "\tpublic function renderTo() {\n\t\twinRenderTo(win, glctx);\n\t}\n"
                "\t\twinSwapWindow(win);\n",
                encoding="utf-8",
            )

            with mock.patch.object(toolchain, "haxelib_dir", side_effect=lambda n: heaps if n == "heaps" else hlsdl):
                build_client._apply_metal_lib_overlays(overlay)

            self.assertIn("new h3d.impl.MetalDriver(antiAlias)", (overlay / "h3d" / "Engine.hx").read_text(encoding="utf-8"))
            self.assertIn("public static var USE_METAL = false;", (overlay / "hxd" / "Window.hl.hx").read_text(encoding="utf-8"))
            sdl_txt = (overlay / "sdl" / "Window.hx").read_text(encoding="utf-8")
            self.assertIn("var isMetal : Bool = false;", sdl_txt)
            self.assertIn("MetalDriver.setVsyncNative(v)", sdl_txt)
            self.assertIn("if( !isMetal ) winSwapWindow(win);", sdl_txt)

    def test_compile_hlc_and_link_macos_strip_and_override(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            work = d / "work"
            out_dir = d / "out"
            game_src = d / "game"
            stubs = d / "stubs"
            rt = d / "rt"
            heaps_patched = d / "hp"
            overlay = d / "ov"
            hl_patched = d / "hlp"
            for p in (work, game_src, stubs, rt, heaps_patched, overlay, hl_patched):
                p.mkdir(parents=True)

            steam_override = d / "generated" / "dopamine_steam.c"
            steam_override.parent.mkdir()
            steam_override.write_text("// override", encoding="utf-8")

            fake_plat = mock.Mock()
            fake_plat.name = "macos"
            fake_plat.client_binary_name = "DopamineBH"
            fake_plat.hxml_driver_haxelib.return_value = "hlsdl"
            fake_plat.hxml_extra_defines.return_value = ["dopamine_metal"]
            fake_plat.c_compiler.return_value = "clang"
            fake_plat.native_compile_flags.return_value = ["-O3"]
            fake_plat.native_c_sources.return_value = [
                d / "native" / "common" / "dopamine_steam.c",
                d / "native" / "macos" / "metal_driver.m",
            ]
            fake_plat.hlc_compile_flags.return_value = ["-O2"]
            fake_plat.link_prefix_flags.return_value = ["-Wl,-dead_strip"]
            fake_plat.link_flags.return_value = ["-framework", "Metal"]

            cmds: list[list[str]] = []

            def fake_run(cmd: list[str], **kw) -> None:
                cmds.append(cmd)
                if "-o" in cmd:
                    out_p = Path(cmd[cmd.index("-o") + 1])
                    out_p.parent.mkdir(parents=True, exist_ok=True)
                    out_p.write_bytes(b"\x00" * 1024)

            with mock.patch.object(platforms, "current", return_value=fake_plat), \
                    mock.patch.object(build_client, "prepare_clean_heaps_lib", return_value=d / "heaps-clean"), \
                    mock.patch.object(toolchain, "haxelib_dir", side_effect=lambda n: d / n), \
                    mock.patch.object(toolchain, "haxe_bin", return_value=Path("/fake/haxe")), \
                    mock.patch.object(toolchain, "haxe_env", return_value={}), \
                    mock.patch.object(build_client, "run_cmd", side_effect=fake_run), \
                    mock.patch.object(build_client.shutil, "which", return_value="/usr/bin/strip"), \
                    mock.patch.dict(os.environ, {"DOPAMINE_KEEP_SYMBOLS": "0"}, clear=False), \
                    contextlib.redirect_stdout(io.StringIO()):
                bin_path = build_client.compile_hlc_and_link(
                    work, out_dir, game_src, stubs, rt, heaps_patched, overlay,
                    hl_patched, d / "libhl.a", d / "libhl_libs.a", d / "log",
                    steam_c_override=steam_override,
                )

            self.assertEqual(bin_path, out_dir / "DopamineBH")
            hxml_txt = (out_dir / "dopamine-hlc.hxml").read_text(encoding="utf-8")
            self.assertIn("-D dopamine_metal", hxml_txt)
            self.assertIn("-D hlsdl=1.15.0", hxml_txt)
            # Uses steam_c_override for dopamine_steam.c, adds -fobjc-arc for .m, and runs strip -x
            self.assertTrue(any(str(steam_override) in c for c in cmds))
            self.assertTrue(any("-fobjc-arc" in c and "metal_driver.m" in " ".join(c) for c in cmds))
            self.assertEqual(cmds[-1], ["/usr/bin/strip", "-x", str(bin_path)])

    def test_build_all_errors_and_writable_steam_rewrite(self) -> None:
        from pipeline import steam_attest

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            # 1. No install found
            with mock.patch.object(paths, "find_installs", return_value=[]), \
                    contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(build_client.BuildError) as ctx:
                    build_client.build_all(work_dir=d / "work", out_dir=d / "out")
            self.assertIn("No Brawlhalla installation found", str(ctx.exception))

            info = _make_install_info(d / "game", has_steam_air=True)

            # 2. SteamAir exception
            with mock.patch.object(paths, "find_installs", return_value=[info]), \
                    mock.patch.object(steam_attest, "sync_install", side_effect=RuntimeError("boom")), \
                    contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(build_client.BuildError) as ctx2:
                    build_client.build_all(work_dir=d / "work", out_dir=d / "out")
            self.assertIn("SteamAir attestation failed: boom", str(ctx2.exception))

            # 3. SteamAir ok=False
            with mock.patch.object(paths, "find_installs", return_value=[info]), \
                    mock.patch.object(steam_attest, "sync_install", return_value={"ok": False, "error": "bad swf"}), \
                    contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(build_client.BuildError) as ctx3:
                    build_client.build_all(work_dir=d / "work", out_dir=d / "out")
            self.assertIn("bad swf", str(ctx3.exception))

            # 4. SteamAir missing exports
            with mock.patch.object(paths, "find_installs", return_value=[info]), \
                    mock.patch.object(
                        steam_attest,
                        "sync_install",
                        return_value={"ok": True, "missing": ["SteamAPI_Init"], "lib": "/path/steamclient.so"},
                    ), \
                    contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(build_client.BuildError) as ctx4:
                    build_client.build_all(work_dir=d / "work", out_dir=d / "out")
            self.assertIn("steamclient.so is missing exports: SteamAPI_Init", str(ctx4.exception))

            # 5. Writable source manifest changed + full build writes build-manifest.json
            out_dir = d / "out"
            stale_gen = out_dir / "generated" / "dopamine_steam.c"
            stale_gen.parent.mkdir(parents=True)
            stale_gen.write_text("stale", encoding="utf-8")

            rep_ok = {
                "ok": True,
                "kind": "linux",
                "manifest": ["BrawlhallaAir.swf"],
                "changed": True,
                "lib": "/path/steamclient.so",
                "missing": [],
            }
            fake_bin = out_dir / "DopamineBH"
            fake_bin.write_bytes(b"bin")
            with mock.patch.object(paths, "find_installs", return_value=[info]), \
                    mock.patch.object(paths, "is_flatpak", return_value=False), \
                    mock.patch.object(build_client.os, "access", return_value=True), \
                    mock.patch.object(steam_attest, "sync_install", return_value=rep_ok), \
                    mock.patch.object(toolchain, "ensure_haxelib_shim"), \
                    mock.patch.object(build_client, "ensure_hashlink_libs", return_value=(d, d / "libhl.a", d / "libhl_libs.a")), \
                    mock.patch.object(build_client, "build_native_helpers", return_value={"audio": d / "audio"}), \
                    mock.patch.object(build_client, "stage_work_tree", return_value="11.02.96325"), \
                    mock.patch.object(build_client, "decompile_and_bridge", return_value={}), \
                    mock.patch.object(build_client, "convert_to_haxe_and_heaps", return_value=(d, d, d, d)), \
                    mock.patch.object(build_client, "assemble_official_overlay", return_value=d), \
                    mock.patch.object(build_client, "compile_hlc_and_link", return_value=fake_bin) as m_link, \
                    contextlib.redirect_stdout(io.StringIO()):
                got = build_client.build_all(work_dir=d / "work", out_dir=out_dir)

            self.assertEqual(got, fake_bin)
            self.assertFalse(stale_gen.exists())
            self.assertIsNone(m_link.call_args.kwargs["steam_c_override"])
            manifest = json.loads((out_dir / "build-manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["game_version"], "11.02.96325")
            self.assertEqual(manifest["binary"], str(fake_bin))

            # 6. has_steam_air=False clears stale generated steam file without invoking steam_attest
            info_no_steam = _make_install_info(d / "game", has_steam_air=False)
            stale_gen.write_text("stale2", encoding="utf-8")
            with mock.patch.object(paths, "find_installs", return_value=[info_no_steam]), \
                    mock.patch.object(toolchain, "ensure_haxelib_shim"), \
                    mock.patch.object(build_client, "ensure_hashlink_libs", return_value=(d, d / "libhl.a", d / "libhl_libs.a")), \
                    mock.patch.object(build_client, "build_native_helpers", return_value={}), \
                    mock.patch.object(build_client, "stage_work_tree", return_value="11.02.96325"), \
                    mock.patch.object(build_client, "decompile_and_bridge", return_value={}), \
                    mock.patch.object(build_client, "convert_to_haxe_and_heaps", return_value=(d, d, d, d)), \
                    mock.patch.object(build_client, "assemble_official_overlay", return_value=d), \
                    mock.patch.object(build_client, "compile_hlc_and_link", return_value=fake_bin), \
                    contextlib.redirect_stdout(io.StringIO()):
                build_client.build_all(work_dir=d / "work", out_dir=out_dir)
            self.assertFalse(stale_gen.exists())

    def test_build_replay_sim_missing_cached_and_full_build(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td).resolve()
            work = d / "work"
            out = d / "client"
            work.mkdir()
            out.mkdir()

            # 1. Missing dopamine-hlc.hxml raises BuildError
            with self.assertRaises(build_client.BuildError):
                build_client.build_replay_sim(work_dir=work, out_dir=out)

            # Create fake repo files needed by build_replay_sim
            fake_root = d / "repo"
            sim_hx = fake_root / "engine" / "port" / "engine-heaps" / "src" / "port" / "engine" / "ReplaySimMain.hx"
            ncwin_hx = fake_root / "engine" / "official" / "runtime" / "port" / "runtime" / "NcWindow.hx"
            rev_hx = fake_root / "engine" / "official" / "runtime" / "bh" / "platform" / "GameReviewTest.hx"
            hxd_stub = fake_root / "engine" / "official" / "runtime" / "hxd" / "Stub.hx"
            for f in (sim_hx, ncwin_hx, rev_hx, hxd_stub):
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text("// hx\n", encoding="utf-8")

            base_hxml = out / "dopamine-hlc.hxml"
            base_hxml.write_text(
                "--class-path src\n--main port.engine.HeapsMain\n--hl build/c/main.c\n-D dopamine_official\n",
                encoding="utf-8",
            )

            # Pre-create generated steam file and one cached .o
            gen_steam = out / "generated" / "dopamine_steam.c"
            gen_steam.parent.mkdir(parents=True)
            gen_steam.write_text("// gen steam", encoding="utf-8")
            (out / "obj").mkdir()
            (out / "obj" / "dopamine_perf.o").write_bytes(b"obj")

            fake_plat = mock.Mock()
            fake_plat.name = "windows"
            fake_plat.c_compiler.return_value = "clang"
            fake_plat.native_compile_flags.return_value = ["-O3"]
            fake_plat.native_c_sources.return_value = [
                fake_root / "native" / "common" / "dopamine_perf.c",
                fake_root / "native" / "common" / "dopamine_steam.c",
            ]
            fake_plat.hlc_compile_flags.return_value = ["-O2"]
            fake_plat.link_prefix_flags.return_value = []
            fake_plat.link_flags.return_value = []

            cmds: list[list[str]] = []

            def fake_run(cmd: list[str], **kw) -> None:
                cmds.append(cmd)
                if "-o" in cmd:
                    p = Path(cmd[cmd.index("-o") + 1])
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(b"bin")

            with mock.patch.object(build_client, "ROOT", fake_root), \
                    mock.patch.object(platforms, "current", return_value=fake_plat), \
                    mock.patch.object(toolchain, "ensure_haxelib_shim"), \
                    mock.patch.object(toolchain, "haxe_bin", return_value=Path("/fake/haxe")), \
                    mock.patch.object(toolchain, "haxe_env", return_value={}), \
                    mock.patch.object(build_client, "ensure_hashlink_libs", return_value=(d, d / "libhl.a", d / "libhl_libs.a")), \
                    mock.patch.object(build_client, "run_cmd", side_effect=fake_run), \
                    contextlib.redirect_stdout(io.StringIO()):
                bin_path = build_client.build_replay_sim(work_dir=work, out_dir=out, force=False)

            self.assertEqual(bin_path, out / "replay-sim.exe")
            sim_hxml_txt = (out / "replay-sim-hlc.hxml").read_text(encoding="utf-8")
            self.assertIn("--main port.engine.ReplaySimMain", sim_hxml_txt)
            self.assertIn("-D replay_sim", sim_hxml_txt)
            self.assertIn("c-sim/main.c", sim_hxml_txt)
            self.assertTrue((work / "build" / "replay-sim-overlay" / "hxd" / "Stub.hx").is_file())
            # Skipped already-built dopamine_perf.o, compiled gen_steam
            self.assertFalse(any("dopamine_perf.c" in " ".join(c) for c in cmds))
            self.assertTrue(any(str(gen_steam) in c for c in cmds))

            # Cached binary newer than all deps returns immediately without running commands
            future = max(p.stat().st_mtime for p in (base_hxml, sim_hx, ncwin_hx, rev_hx)) + 10.0
            os.utime(bin_path, (future, future))
            with mock.patch.object(build_client, "ROOT", fake_root), \
                    mock.patch.object(platforms, "current", return_value=fake_plat), \
                    mock.patch.object(build_client, "run_cmd") as m_run:
                cached = build_client.build_replay_sim(work_dir=work, out_dir=out, force=False)
            self.assertEqual(cached, bin_path)
            m_run.assert_not_called()


# =============================================================================
# 3. dopamine.py: Config, Launch Env, CLI Subcommands, and Argument Dispatch
# =============================================================================
class TestDopamineConfigAndEnv(unittest.TestCase):
    def test_load_save_config_merge_legacy_migration_and_corrupt_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            cfg_file = d / "build" / "dopamine-config.json"

            with mock.patch.object(dopamine, "data_root", return_value=d):
                # Default when missing
                cfg0 = dopamine.load_config()
                self.assertEqual(cfg0["fpsCap"], dopamine.DEFAULT_CONFIG["fpsCap"])

                # Save & reload with nested dict merge + legacy offlineMode migration
                cfg_file.parent.mkdir(parents=True, exist_ok=True)
                cfg_file.write_text(
                    json.dumps({"offlineMode": True, "linux": {"gamemode": True}, "macos": {"metalHud": True}}),
                    encoding="utf-8",
                )
                cfg1 = dopamine.load_config()
                self.assertEqual(cfg1["onlineMode"], "offline")
                self.assertTrue(cfg1["linux"]["gamemode"])
                self.assertEqual(cfg1["linux"]["sdlVideoDriver"], "auto")
                self.assertTrue(cfg1["macos"]["metalHud"])

                # Corrupt JSON warns on stderr and falls back to defaults
                cfg_file.write_text("{corrupt", encoding="utf-8")
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    cfg2 = dopamine.load_config()
                self.assertIn("Warning: failed to parse", err.getvalue())
                self.assertEqual(cfg2["onlineMode"], "official")

                # save_config persists JSON cleanly
                dopamine.save_config({"fpsCap": 300})
                self.assertEqual(json.loads(cfg_file.read_text(encoding="utf-8"))["fpsCap"], 300)

            # write_engine_json
            storage = d / "storage"
            dopamine.write_engine_json(storage, {"renderer": "vulkan", "displayMode": "fullscreen", "vsync": True, "fpsCap": 144})
            eng = json.loads((storage / "engine.json").read_text(encoding="utf-8"))
            self.assertEqual(eng, {
                "renderer": "vulkan",
                "displayMode": "fullscreen",
                "vsync": True,
                "fpsCap": 144,
                "fullscreenMode": "borderless",
            })

    def test_resolve_online_mode_and_build_launch_env_branches(self) -> None:
        self.assertEqual(dopamine.resolve_online_mode({}, offline=True, online_mode="p2p"), "p2p")
        self.assertEqual(dopamine.resolve_online_mode({"onlineMode": "official"}, offline=True), "offline")
        self.assertEqual(dopamine.resolve_online_mode({"onlineMode": "p2p"}), "p2p")
        self.assertEqual(dopamine.resolve_online_mode({"onlineMode": "invalid", "offlineMode": True}), "offline")
        self.assertEqual(dopamine.resolve_online_mode({"onlineMode": "invalid", "offlineMode": False}), "official")

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            info = _make_install_info(d / "game")
            fake_plat = mock.Mock()
            fake_plat.default_renderer = "opengl"
            fake_plat.launch_env_extras.side_effect = lambda *a, **kw: None

            # Official mode, pacer off, shots without @, disable_mods=True, extra_env
            cfg = dict(dopamine.DEFAULT_CONFIG, precisionPacer=False, onlineMode="official")
            with mock.patch.dict(os.environ, {"DOPAMINE_MODS_DIR": "/preexisting/mods"}, clear=False):
                env_off = dopamine.build_launch_env(
                    info, d / "storage", d / "client", cfg,
                    offline=False, seconds=None, shots=["plain.png", "frame.png@12"],
                    log_file=d / "boot.txt", plat=fake_plat,
                    disable_mods=True, extra_env={"CUSTOM_FLAG": "yes"},
                )
            self.assertEqual(env_off["DOPAMINE_PACER"], "0")
            self.assertEqual(env_off["DOPAMINE_PACING"], "off")
            self.assertEqual(env_off["DOPAMINE_ONLINE_MODE"], "official")
            self.assertEqual(env_off["DOPAMINE_STEAM_P2P"], "1")
            self.assertNotIn("DOPAMINE_MODS_DIR", env_off)
            self.assertEqual(env_off["CUSTOM_FLAG"], "yes")
            self.assertIn("@12", env_off["BH_PORT_SHOTS"])
            self.assertIn("plain.png", env_off["BH_PORT_SHOTS"])

            # P2P mode sets offline flags + STEAM_P2P=1
            env_p2p = dopamine.build_launch_env(
                info, d / "storage", d / "client", cfg,
                offline=False, online_mode="p2p", seconds=5.0, shots=None,
                log_file=d / "boot.txt", plat=fake_plat,
            )
            self.assertEqual(env_p2p["DOPAMINE_ONLINE_MODE"], "p2p")
            self.assertEqual(env_p2p["BH_PORT_OFFLINE"], "1")
            self.assertEqual(env_p2p["DOPAMINE_STEAM_P2P"], "1")
            self.assertEqual(env_p2p["BH_PORT_SECONDS"], "5.0")


class TestDopamineCliCommands(unittest.TestCase):
    def test_cmd_steam_doctor_doctor_setup_build(self) -> None:
        from pipeline import steam_attest

        with mock.patch.object(steam_attest, "doctor", return_value=0) as m_sd:
            rc = dopamine.cmd_steam_doctor(argparse.Namespace(game=Path("/g"), write=True, ticket=False, build=True))
        self.assertEqual(rc, 0)
        m_sd.assert_called_once_with(Path("/g"), write=True, ticket=False, build=True)

        # cmd_doctor with an install and built client binary
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            info = _make_install_info(d / "game", has_steam_air=True)
            bin_path = d / "build" / "client" / platforms.current().client_binary_name
            bin_path.parent.mkdir(parents=True)
            bin_path.write_bytes(b"x" * 2048)
            out = io.StringIO()
            with mock.patch.object(dopamine, "data_root", return_value=d), \
                    mock.patch.object(toolchain, "doctor", return_value={"os": "test"}), \
                    mock.patch.object(paths, "find_installs", return_value=[info]), \
                    contextlib.redirect_stdout(out):
                rc = dopamine.cmd_doctor(argparse.Namespace(game=None))
            self.assertEqual(rc, 0)
            rep = json.loads(out.getvalue())
            self.assertEqual(len(rep["installs"]), 1)
            self.assertEqual(rep["client_binary"], str(bin_path))

        # cmd_setup --haxe-only and full
        with mock.patch.object(toolchain, "ensure_haxe", return_value=Path("/haxe")) as m_haxe, \
                mock.patch.object(toolchain, "ensure_haxelib_shim") as m_shim, \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(dopamine.cmd_setup(argparse.Namespace(haxe_only=True)), 0)
        m_haxe.assert_called_once()
        m_shim.assert_called_once()

        with mock.patch.object(toolchain, "ensure_toolchain", return_value={"haxe": Path("/haxe")}) as m_tc, \
                mock.patch.object(toolchain, "ensure_haxelib_shim") as m_shim2, \
                mock.patch.object(toolchain, "ensure_ui_fonts") as m_fonts, \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(dopamine.cmd_setup(argparse.Namespace(haxe_only=False)), 0)
        m_tc.assert_called_once()
        m_shim2.assert_called_once()
        m_fonts.assert_called_once()

        # cmd_build success and BuildError
        args_b = argparse.Namespace(game=None, work=None, out=None, force=True)
        with mock.patch.object(build_client, "build_all", return_value=Path("/bin")):
            self.assertEqual(dopamine.cmd_build(args_b), 0)
        err = io.StringIO()
        with mock.patch.object(build_client, "build_all", side_effect=build_client.BuildError("fail!")), \
                contextlib.redirect_stderr(err):
            self.assertEqual(dopamine.cmd_build(args_b), 1)
        self.assertIn("BUILD FAILED: fail!", err.getvalue())

    def test_cmd_run_missing_success_and_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            client_dir = d / "client"
            client_dir.mkdir()
            storage = d / "storage"
            base_args = dict(
                out=client_dir, game=None, storage=storage,
                renderer="opengl", fps=144, vsync=False, overlay="compact", overlay_pos="bottom-right",
                offline=False, mode=None, p2p=True, online_training=False,
                seconds=2.0, shots=None, extra=["--flag"],
            )

            # 1. Missing binary -> rc 1
            with mock.patch.object(dopamine, "data_root", return_value=d), \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(dopamine.cmd_run(argparse.Namespace(**base_args)), 1)

            bin_path = client_dir / platforms.current().client_binary_name
            bin_path.write_bytes(b"bin")

            # 2. Missing install -> rc 1
            with mock.patch.object(dopamine, "data_root", return_value=d), \
                    mock.patch.object(paths, "find_installs", return_value=[]), \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(dopamine.cmd_run(argparse.Namespace(**base_args)), 1)

            # 3. Success with stale boot.txt, telemetry file, and CLI overrides
            info = _make_install_info(d / "game")
            storage.mkdir(parents=True)
            (storage / "boot.txt").write_text("stale", encoding="utf-8")
            (storage / "dopamine-telemetry.json").write_text('{"fps": 144}\n', encoding="utf-8")
            out = io.StringIO()
            with mock.patch.object(dopamine, "data_root", return_value=d), \
                    mock.patch.object(paths, "find_installs", return_value=[info]), \
                    mock.patch.object(dopamine, "load_config", return_value=dict(dopamine.DEFAULT_CONFIG)), \
                    mock.patch.object(dopamine, "build_launch_env", return_value={"K": "V"}) as m_env, \
                    mock.patch.object(dopamine.subprocess, "call", return_value=0) as m_call, \
                    mock.patch.object(dopamine.telemetry, "maybe_submit_session") as m_sub, \
                    contextlib.redirect_stdout(out):
                rc = dopamine.cmd_run(argparse.Namespace(**base_args))
            self.assertEqual(rc, 0)
            self.assertFalse((storage / "boot.txt").exists())
            self.assertEqual(m_env.call_args.kwargs["online_mode"], "p2p")
            m_call.assert_called_once()
            self.assertIn("Telemetry:", out.getvalue())
            m_sub.assert_called_once()

            # 4. TimeoutExpired -> rc 124
            err = io.StringIO()
            with mock.patch.object(dopamine, "data_root", return_value=d), \
                    mock.patch.object(paths, "find_installs", return_value=[info]), \
                    mock.patch.object(dopamine, "load_config", return_value=dict(dopamine.DEFAULT_CONFIG)), \
                    mock.patch.object(dopamine, "build_launch_env", return_value={}), \
                    mock.patch.object(dopamine.subprocess, "call", side_effect=subprocess.TimeoutExpired(["x"], 47)), \
                    mock.patch.object(dopamine.telemetry, "maybe_submit_session"), \
                    contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(err):
                rc_to = dopamine.cmd_run(argparse.Namespace(**base_args))
            self.assertEqual(rc_to, 124)
            self.assertIn("Timed out", err.getvalue())

    def test_cmd_bench_micro_and_suite(self) -> None:
        from benchmarks import bench_suite

        micro_args = argparse.Namespace(
            micro=True, json=Path("/tmp/m.json"), check=True, max_p50_us=100.0,
            replay=None, runs=1, duration=None, warmup=2.0, seconds=None, fps=240,
            renderer=None, overlay="off", overlay_pos=None, audio_mode=None,
            mangohud=False, presentmon=False, with_mods=False, game=None, out=None, out_dir=None,
        )
        with mock.patch.object(bench_suite, "run_micro_bench") as m_micro:
            self.assertEqual(dopamine.cmd_bench(micro_args), 0)
        m_micro.assert_called_once_with(json_out=Path("/tmp/m.json"), check=True, max_p50_us=100.0)

        with mock.patch.object(bench_suite, "run_micro_bench", side_effect=RuntimeError("slow")), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(dopamine.cmd_bench(micro_args), 1)

        suite_args = argparse.Namespace(
            micro=False, json=None, check=False, max_p50_us=250.0,
            replay=Path("match.replay"), runs=2, duration=None, warmup=1.0, seconds=12.0, fps=240,
            renderer="opengl", overlay=None, overlay_pos=None, audio_mode="muted",
            mangohud=False, presentmon=False, with_mods=True, game=None, out=None, out_dir=None,
        )
        with mock.patch.object(bench_suite, "run_dopamine_bench") as m_bench:
            self.assertEqual(dopamine.cmd_bench(suite_args), 0)
        ns = m_bench.call_args.args[0]
        self.assertEqual(ns.scene, "replay")
        self.assertEqual(ns.duration, 12.0)
        self.assertEqual(ns.overlay, "off")

        with mock.patch.object(bench_suite, "run_dopamine_bench", side_effect=RuntimeError("err")), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(dopamine.cmd_bench(suite_args), 1)

    def test_find_llvm_tool_and_native_test_binary_and_c_coverage(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            # _find_llvm_tool: which hit
            lin_plat = mock.Mock(name="linux", exe_suffix="")
            lin_plat.name = "linux"
            with mock.patch.object(dopamine.shutil, "which", return_value="/usr/bin/llvm-cov"):
                self.assertEqual(dopamine._find_llvm_tool(lin_plat, "llvm-cov"), ["/usr/bin/llvm-cov"])
            with mock.patch.object(dopamine.shutil, "which", return_value=None):
                self.assertIsNone(dopamine._find_llvm_tool(lin_plat, "llvm-cov"))

            # macOS xcrun fallback
            mac_plat = mock.Mock()
            mac_plat.name = "macos"
            with mock.patch.object(dopamine.shutil, "which", return_value=None), \
                    mock.patch.object(
                        dopamine.subprocess,
                        "run",
                        return_value=subprocess.CompletedProcess(["xcrun"], 0, stdout="/xcode/llvm-cov\n"),
                    ):
                self.assertEqual(dopamine._find_llvm_tool(mac_plat, "llvm-cov"), ["/xcode/llvm-cov"])

            # Windows sibling to c_compiler
            win_bin_dir = d / "win-llvm"
            win_bin_dir.mkdir()
            win_cc = win_bin_dir / "clang.exe"
            win_cc.write_bytes(b"")
            win_cov = win_bin_dir / "llvm-cov.exe"
            win_cov.write_bytes(b"")
            win_plat = mock.Mock()
            win_plat.name = "windows"
            win_plat.exe_suffix = ".exe"
            win_plat.c_compiler.return_value = str(win_cc)
            with mock.patch.object(dopamine.shutil, "which", side_effect=lambda n: str(win_cc) if n == str(win_cc) else None):
                self.assertEqual(dopamine._find_llvm_tool(win_plat, "llvm-cov"), [str(win_cov)])

            # _ensure_native_test_binary
            fake_root = d / "repo"
            src_c = fake_root / "native" / "tests" / "test_native.c"
            src_h = fake_root / "native" / "common" / "h.h"
            src_c.parent.mkdir(parents=True)
            src_h.parent.mkdir(parents=True)
            (fake_root / "native" / "linux").mkdir(parents=True)
            src_h.write_text("// h", encoding="utf-8")

            plat_n = mock.Mock()
            plat_n.name = "linux"
            plat_n.exe_suffix = ""
            plat_n.c_compiler.return_value = "clang"
            plat_n.native_test_sources.return_value = [src_c]
            plat_n.test_native_flags.return_value = ["-lm"]

            # Missing source -> None
            with mock.patch.object(dopamine, "ROOT", fake_root), \
                    mock.patch.object(platforms, "current", return_value=plat_n):
                self.assertIsNone(dopamine._ensure_native_test_binary(coverage=False))

            src_c.write_text("int main(){return 0;}", encoding="utf-8")

            # Build failure -> None
            with mock.patch.object(dopamine, "ROOT", fake_root), \
                    mock.patch.object(dopamine, "data_root", return_value=d), \
                    mock.patch.object(platforms, "current", return_value=plat_n), \
                    mock.patch.object(dopamine.subprocess, "run", return_value=subprocess.CompletedProcess([], 1)):
                self.assertIsNone(dopamine._ensure_native_test_binary(coverage=True))

            # Build success with coverage flags + cached reuse
            built_cmds: list[list[str]] = []

            def fake_cc(cmd, cwd=None):
                built_cmds.append(cmd)
                Path(cmd[cmd.index("-o") + 1]).write_bytes(b"elf")
                return subprocess.CompletedProcess(cmd, 0)

            with mock.patch.object(dopamine, "ROOT", fake_root), \
                    mock.patch.object(dopamine, "data_root", return_value=d), \
                    mock.patch.object(platforms, "current", return_value=plat_n), \
                    mock.patch.object(dopamine.subprocess, "run", side_effect=fake_cc):
                tbin = dopamine._ensure_native_test_binary(coverage=True)
                self.assertIsNotNone(tbin)
                self.assertIn("-fcoverage-mapping", built_cmds[0])
                # Touch binary into future so second call hits cache
                assert tbin is not None
                future = src_c.stat().st_mtime + 10.0
                os.utime(tbin, (future, future))
                tbin2 = dopamine._ensure_native_test_binary(coverage=True)
                self.assertEqual(tbin2, tbin)
                self.assertEqual(len(built_cmds), 1)

            # _export_c_coverage error & success paths
            cov_dir = d / "cov"
            cov_dir.mkdir()
            with mock.patch.object(dopamine, "_find_llvm_tool", return_value=None), \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(dopamine._export_c_coverage(plat_n, d / "tbin", cov_dir), 1)

            (cov_dir / "native-1.profraw").write_bytes(b"prof")
            with mock.patch.object(dopamine, "_find_llvm_tool", side_effect=lambda p, n: [n]), \
                    mock.patch.object(dopamine.subprocess, "call", return_value=2):
                self.assertEqual(dopamine._export_c_coverage(plat_n, d / "tbin", cov_dir), 2)

            with mock.patch.object(dopamine, "_find_llvm_tool", side_effect=lambda p, n: [n]), \
                    mock.patch.object(dopamine.subprocess, "call", return_value=0), \
                    mock.patch.object(
                        dopamine.subprocess,
                        "run",
                        return_value=subprocess.CompletedProcess([], 3, stdout=b"", stderr=b"cov err"),
                    ), \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(dopamine._export_c_coverage(plat_n, d / "tbin", cov_dir), 3)

            with mock.patch.object(dopamine, "_find_llvm_tool", side_effect=lambda p, n: [n]), \
                    mock.patch.object(dopamine.subprocess, "call", return_value=0), \
                    mock.patch.object(
                        dopamine.subprocess,
                        "run",
                        return_value=subprocess.CompletedProcess([], 0, stdout=b"SF:a.c\nend_of_record\n", stderr=b""),
                    ), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(dopamine._export_c_coverage(plat_n, d / "tbin", cov_dir), 0)
            self.assertIn("SF:a.c", (cov_dir / "c.lcov").read_text(encoding="utf-8"))

    def test_cmd_replay_sim_all_paths(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            missing_args = argparse.Namespace(
                replay=d / "missing.replay", out=d / "out.json",
                game=None, work=d / "work", client_dir=d / "client", storage=d / "storage", rebuild=False,
            )
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(dopamine.cmd_replay_sim(missing_args), 1)

            rep_file = d / "match.replay"
            rep_file.write_bytes(b"rep")
            args = argparse.Namespace(**{**vars(missing_args), "replay": rep_file})

            # No install -> 1
            with mock.patch.object(paths, "find_installs", return_value=[]), \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(dopamine.cmd_replay_sim(args), 1)

            info = _make_install_info(d / "game")
            # BuildError -> 1
            with mock.patch.object(paths, "find_installs", return_value=[info]), \
                    mock.patch.object(dopamine, "load_config", return_value=dict(dopamine.DEFAULT_CONFIG)), \
                    mock.patch.object(build_client, "build_replay_sim", side_effect=build_client.BuildError("no hxml")), \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(dopamine.cmd_replay_sim(args), 1)

            # Success -> sets BH_PORT_NO_SOUND=1 and calls binary
            with mock.patch.object(paths, "find_installs", return_value=[info]), \
                    mock.patch.object(dopamine, "load_config", return_value=dict(dopamine.DEFAULT_CONFIG)), \
                    mock.patch.object(build_client, "build_replay_sim", return_value=d / "replay-sim"), \
                    mock.patch.object(dopamine, "build_launch_env", return_value={}), \
                    mock.patch.object(dopamine.subprocess, "call", return_value=0) as m_call:
                self.assertEqual(dopamine.cmd_replay_sim(args), 0)
            self.assertEqual(m_call.call_args.kwargs["env"]["BH_PORT_NO_SOUND"], "1")

    def test_cmd_test_normal_and_coverage_and_failures(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            fake_root = d / "repo"
            (fake_root / "pipeline" / "tests").mkdir(parents=True)
            (fake_root / "launcher").mkdir(parents=True)
            (fake_root / "launcher" / "Cargo.toml").write_text("[workspace]\n", encoding="utf-8")
            fake_c_bin = d / "test_native"
            fake_c_bin.write_bytes(b"")

            # 1. Non-coverage happy path
            calls: list[list[str]] = []
            with mock.patch.object(dopamine, "ROOT", fake_root), \
                    mock.patch.object(dopamine, "data_root", return_value=d), \
                    mock.patch.object(dopamine, "_ensure_native_test_binary", return_value=fake_c_bin), \
                    mock.patch.object(dopamine.shutil, "which", return_value="/usr/bin/cargo"), \
                    mock.patch.object(dopamine.subprocess, "call", side_effect=lambda cmd, **kw: (calls.append(cmd), 0)[1]), \
                    mock.patch.dict(os.environ, {"DOPAMINE_COVERAGE": "0"}, clear=False), \
                    contextlib.redirect_stdout(io.StringIO()):
                rc = dopamine.cmd_test(argparse.Namespace(coverage=False))
            self.assertEqual(rc, 0)
            self.assertEqual(len(calls), 3)

            # 2. Coverage happy path
            cov_dir = d / "build" / "coverage"
            cov_dir.mkdir(parents=True)
            (cov_dir / "native-old.profraw").write_bytes(b"old")
            calls.clear()
            with mock.patch.object(dopamine, "ROOT", fake_root), \
                    mock.patch.object(dopamine, "data_root", return_value=d), \
                    mock.patch.object(dopamine, "_ensure_native_test_binary", return_value=fake_c_bin), \
                    mock.patch.object(dopamine, "_export_c_coverage", return_value=0) as m_exp, \
                    mock.patch.object(dopamine.importlib.util, "find_spec", return_value=object()), \
                    mock.patch.object(dopamine.shutil, "which", return_value="/usr/bin/cargo"), \
                    mock.patch.object(dopamine.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)), \
                    mock.patch.object(dopamine.subprocess, "call", side_effect=lambda cmd, **kw: (calls.append(cmd), 0)[1]), \
                    contextlib.redirect_stdout(io.StringIO()):
                rc_cov = dopamine.cmd_test(argparse.Namespace(coverage=True))
            self.assertEqual(rc_cov, 0)
            m_exp.assert_called_once()
            self.assertFalse((cov_dir / "native-old.profraw").exists())
            self.assertTrue(any("coverage" in c for c in calls))
            self.assertTrue(any("llvm-cov" in c for c in calls))

            # 3. Missing native test binary, missing python coverage, missing cargo-llvm-cov
            with mock.patch.object(dopamine, "ROOT", fake_root), \
                    mock.patch.object(dopamine, "data_root", return_value=d), \
                    mock.patch.object(dopamine, "_ensure_native_test_binary", return_value=None), \
                    mock.patch.object(dopamine.importlib.util, "find_spec", return_value=None), \
                    mock.patch.object(dopamine.shutil, "which", return_value="/usr/bin/cargo"), \
                    mock.patch.object(dopamine.subprocess, "run", return_value=subprocess.CompletedProcess([], 1)), \
                    contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(dopamine.cmd_test(argparse.Namespace(coverage=True)), 1)

            # 4. Missing cargo on PATH
            with mock.patch.object(dopamine, "ROOT", fake_root), \
                    mock.patch.object(dopamine, "data_root", return_value=d), \
                    mock.patch.object(dopamine, "_ensure_native_test_binary", return_value=fake_c_bin), \
                    mock.patch.object(dopamine.shutil, "which", return_value=None), \
                    mock.patch.object(dopamine.subprocess, "call", return_value=0), \
                    mock.patch.dict(os.environ, {"DOPAMINE_COVERAGE": "0"}, clear=False), \
                    contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(dopamine.cmd_test(argparse.Namespace(coverage=False)), 1)

    def test_cmd_launcher_installer_and_updater(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            fake_root = d / "repo"
            fake_root.mkdir()
            plat = platforms.get_platform("Linux", "x86_64")

            # cmd_launcher: missing Cargo.toml
            with mock.patch.object(dopamine, "ROOT", fake_root), \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(dopamine.cmd_launcher(argparse.Namespace(rebuild=False, build_only=False)), 1)

            (fake_root / "launcher").mkdir()
            (fake_root / "launcher" / "Cargo.toml").write_text("[workspace]\n", encoding="utf-8")

            # missing cargo when build needed
            with mock.patch.object(dopamine, "ROOT", fake_root), \
                    mock.patch.object(platforms, "current", return_value=plat), \
                    mock.patch.object(dopamine.shutil, "which", return_value=None), \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(dopamine.cmd_launcher(argparse.Namespace(rebuild=False, build_only=False)), 1)

            # cargo build failure
            with mock.patch.object(dopamine, "ROOT", fake_root), \
                    mock.patch.object(platforms, "current", return_value=plat), \
                    mock.patch.object(dopamine.shutil, "which", return_value="/usr/bin/cargo"), \
                    mock.patch.object(dopamine.subprocess, "call", return_value=101), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(dopamine.cmd_launcher(argparse.Namespace(rebuild=True, build_only=True)), 101)

            # --build-only succeeds
            with mock.patch.object(dopamine, "ROOT", fake_root), \
                    mock.patch.object(platforms, "current", return_value=plat), \
                    mock.patch.object(dopamine.shutil, "which", return_value="/usr/bin/cargo"), \
                    mock.patch.object(dopamine.subprocess, "call", return_value=0) as m_call, \
                    mock.patch.object(toolchain, "ensure_ui_fonts") as m_fonts, \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(dopamine.cmd_launcher(argparse.Namespace(rebuild=True, build_only=True)), 0)
            m_fonts.assert_called_once()
            self.assertEqual(m_call.call_count, 1)

            # Existing binary without --rebuild launches directly
            lbin = fake_root / "launcher" / "target" / "release" / plat.launcher_binary_name
            lbin.parent.mkdir(parents=True)
            lbin.write_bytes(b"bin")
            with mock.patch.object(dopamine, "ROOT", fake_root), \
                    mock.patch.object(platforms, "current", return_value=plat), \
                    mock.patch.object(toolchain, "ensure_ui_fonts"), \
                    mock.patch.object(dopamine.subprocess, "call", return_value=0) as m_run:
                self.assertEqual(dopamine.cmd_launcher(argparse.Namespace(rebuild=False, build_only=False)), 0)
            self.assertEqual(m_run.call_args.args[0], [str(lbin)])

            # cmd_installer across flatpak, linux, macos, windows, unknown, and exception
            for fmt, os_name, mod_name, fn_name in (
                ("flatpak", "Linux", "pipeline.installer_flatpak", "build_flatpak_bundle"),
                ("native", "Linux", "pipeline.installer_linux", "build_linux_installer"),
                ("native", "Darwin", "pipeline.installer_macos", "build_macos_installer"),
                ("native", "Windows", "pipeline.installer_windows", "build_windows_installer"),
            ):
                p_obj = platforms.get_platform(os_name, "x86_64")
                fake_mod = mock.Mock()
                with mock.patch.object(platforms, "current", return_value=p_obj), \
                        mock.patch.dict(sys.modules, {mod_name: fake_mod}):
                    rc = dopamine.cmd_installer(
                        argparse.Namespace(format=fmt, out=None, no_rebuild_launcher=True, install_deps_from=None)
                    )
                self.assertEqual(rc, 0)
                getattr(fake_mod, fn_name).assert_called_once()

            unknown_plat = mock.Mock()
            unknown_plat.name = "freebsd"
            with mock.patch.object(platforms, "current", return_value=unknown_plat), \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(
                    dopamine.cmd_installer(argparse.Namespace(format="native", out=None, no_rebuild_launcher=False)),
                    1,
                )

            # cmd_updater: missing crate, missing cargo, build fail, missing built bin, linux ok, macOS codesign paths
            with mock.patch.object(dopamine, "ROOT", fake_root), \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(dopamine.cmd_updater(argparse.Namespace(out=None)), 1)

            (fake_root / "launcher" / "updater").mkdir()
            (fake_root / "launcher" / "updater" / "Cargo.toml").write_text("[package]\n", encoding="utf-8")

            with mock.patch.object(dopamine, "ROOT", fake_root), \
                    mock.patch.object(dopamine.shutil, "which", return_value=None), \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(dopamine.cmd_updater(argparse.Namespace(out=None)), 1)

            with mock.patch.object(dopamine, "ROOT", fake_root), \
                    mock.patch.object(platforms, "current", return_value=plat), \
                    mock.patch.object(dopamine.shutil, "which", return_value="/usr/bin/cargo"), \
                    mock.patch.object(dopamine.subprocess, "call", return_value=1), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(dopamine.cmd_updater(argparse.Namespace(out=None)), 1)

            # cargo succeeds but binary missing
            with mock.patch.object(dopamine, "ROOT", fake_root), \
                    mock.patch.object(platforms, "current", return_value=plat), \
                    mock.patch.object(dopamine.shutil, "which", return_value="/usr/bin/cargo"), \
                    mock.patch.object(dopamine.subprocess, "call", return_value=0), \
                    contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(dopamine.cmd_updater(argparse.Namespace(out=None)), 1)

            upd_built = fake_root / "launcher" / "target" / "release" / "dopamine-updater"
            upd_built.write_bytes(b"upd")
            out_upd = d / "dist" / "upd-bin"
            with mock.patch.object(dopamine, "ROOT", fake_root), \
                    mock.patch.object(platforms, "current", return_value=plat), \
                    mock.patch.object(dopamine.platform, "system", return_value="Linux"), \
                    mock.patch.object(dopamine.shutil, "which", return_value="/usr/bin/cargo"), \
                    mock.patch.object(dopamine.subprocess, "call", return_value=0), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(dopamine.cmd_updater(argparse.Namespace(out=out_upd)), 0)
            self.assertTrue(out_upd.is_file())

            # Darwin codesign success, missing codesign, sign fail, verify fail
            mac_p = platforms.get_platform("Darwin", "arm64")
            with mock.patch.object(dopamine, "ROOT", fake_root), \
                    mock.patch.object(platforms, "current", return_value=mac_p), \
                    mock.patch.object(dopamine.platform, "system", return_value="Darwin"), \
                    mock.patch.object(dopamine.shutil, "which", side_effect=lambda n: "/usr/bin/" + n), \
                    mock.patch.object(dopamine.subprocess, "call", return_value=0), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(dopamine.cmd_updater(argparse.Namespace(out=out_upd)), 0)

            with mock.patch.object(dopamine, "ROOT", fake_root), \
                    mock.patch.object(platforms, "current", return_value=mac_p), \
                    mock.patch.object(dopamine.platform, "system", return_value="Darwin"), \
                    mock.patch.object(dopamine.shutil, "which", side_effect=lambda n: "/usr/bin/cargo" if n == "cargo" else None), \
                    mock.patch.object(dopamine.subprocess, "call", return_value=0), \
                    contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(dopamine.cmd_updater(argparse.Namespace(out=out_upd)), 1)

            for seq in ([0, 1], [0, 0, 1]):
                with mock.patch.object(dopamine, "ROOT", fake_root), \
                        mock.patch.object(platforms, "current", return_value=mac_p), \
                        mock.patch.object(dopamine.platform, "system", return_value="Darwin"), \
                        mock.patch.object(dopamine.shutil, "which", side_effect=lambda n: "/usr/bin/" + n), \
                        mock.patch.object(dopamine.subprocess, "call", side_effect=seq), \
                        contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(dopamine.cmd_updater(argparse.Namespace(out=out_upd)), 1)

    def test_version_bump_helpers_cmd_release_and_cmd_clean(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            cargo = d / "Cargo.toml"
            cargo.write_text('[workspace.package]\nversion = "0.1.0"\n', encoding="utf-8")
            dopamine._bump_workspace_version(cargo, "v0.2.3")
            self.assertIn('version = "0.2.3"', cargo.read_text(encoding="utf-8"))

            with self.assertRaises(ValueError):
                dopamine._bump_workspace_version(cargo, "bad")
            cargo.write_text("[workspace]\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                dopamine._bump_workspace_version(cargo, "0.2.3")

            # _bump_metainfo_version
            meta = d / "app.metainfo.xml"
            # Missing file is a no-op
            dopamine._bump_metainfo_version(meta, "0.2.0", date="2026-01-01")
            with self.assertRaises(ValueError):
                dopamine._bump_metainfo_version(meta, "invalid")

            meta.write_text("<component></component>\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                dopamine._bump_metainfo_version(meta, "0.2.0", date="2026-01-01")

            meta.write_text(
                '<component>\n  <releases>\n    <release version="0.2.0" date="2025-12-01" />\n  </releases>\n</component>\n',
                encoding="utf-8",
            )
            # Same version updates date in place
            dopamine._bump_metainfo_version(meta, "0.2.0", date="2026-01-15")
            self.assertIn('<release version="0.2.0" date="2026-01-15" />', meta.read_text(encoding="utf-8"))
            # New version prepends release entry
            dopamine._bump_metainfo_version(meta, "v0.3.0", date="2026-02-01")
            txt = meta.read_text(encoding="utf-8")
            self.assertLess(txt.index('version="0.3.0"'), txt.index('version="0.2.0"'))

            # Missing <releases> tag when bumping to a new version raises ValueError
            meta.write_text('<component>\n  <release version="0.2.0" date="2025-12-01" />\n</component>\n', encoding="utf-8")
            with self.assertRaises(ValueError):
                dopamine._bump_metainfo_version(meta, "0.4.0", date="2026-03-01")

            # cmd_release error & success paths
            fake_root = d / "repo"
            cargo_r = fake_root / "launcher" / "Cargo.toml"
            meta_r = fake_root / "packaging" / "flatpak" / "io.github.dopamine_apostols.DopamineBH.metainfo.xml"
            cargo_r.parent.mkdir(parents=True)
            meta_r.parent.mkdir(parents=True)
            cargo_r.write_text('[workspace.package]\nversion = "0.4.0"\n', encoding="utf-8")
            meta_r.write_text(
                '<component>\n  <releases>\n    <release version="0.4.0" date="2026-01-01" />\n  </releases>\n</component>\n',
                encoding="utf-8",
            )

            def make_git_runner(
                *,
                branch: str = "main",
                dirty: str = "",
                head: str = "aaa",
                origin: str = "aaa",
                tag_exists: bool = False,
                diff_has_changes: bool = True,
                fail_cmd: str | None = None,
            ):
                def _run(cmd, **kw):
                    g = cmd[1:]
                    if fail_cmd and g[0] == fail_cmd:
                        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="git err")
                    if g == ["rev-parse", "--abbrev-ref", "HEAD"]:
                        return subprocess.CompletedProcess(cmd, 0, stdout=branch + "\n", stderr="")
                    if g == ["status", "--porcelain"]:
                        return subprocess.CompletedProcess(cmd, 0, stdout=dirty, stderr="")
                    if g == ["rev-parse", "HEAD"]:
                        return subprocess.CompletedProcess(cmd, 0, stdout=head + "\n", stderr="")
                    if g == ["rev-parse", "origin/main"]:
                        return subprocess.CompletedProcess(cmd, 0, stdout=origin + "\n", stderr="")
                    if g[:3] == ["rev-parse", "--verify", "--quiet"]:
                        return subprocess.CompletedProcess(cmd, 0 if tag_exists else 1, stdout="", stderr="")
                    if g[:2] == ["diff", "--cached"]:
                        return subprocess.CompletedProcess(cmd, 1 if diff_has_changes else 0, stdout="", stderr="")
                    return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
                return _run

            rel_args = argparse.Namespace(version="0.5.0")
            # Invalid version
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(dopamine.cmd_release(argparse.Namespace(version="bad")), 1)
            # Not on main / dirty / out of sync / tag exists / git error
            for kwargs in (
                {"branch": "dev"},
                {"dirty": " M a.py\n"},
                {"head": "aaa", "origin": "bbb"},
                {"tag_exists": True},
                {"fail_cmd": "fetch"},
            ):
                with mock.patch.object(dopamine, "ROOT", fake_root), \
                        mock.patch.object(dopamine.subprocess, "run", side_effect=make_git_runner(**kwargs)), \
                        contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(dopamine.cmd_release(rel_args), 1)

            # Test suite fails -> reverts via git checkout
            with mock.patch.object(dopamine, "ROOT", fake_root), \
                    mock.patch.object(dopamine.subprocess, "run", side_effect=make_git_runner()) as m_git, \
                    mock.patch.object(dopamine, "cmd_test", return_value=1), \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(dopamine.cmd_release(rel_args), 1)
            self.assertTrue(any(c.args[0][1] == "checkout" for c in m_git.call_args_list))

            # Full release success
            with mock.patch.object(dopamine, "ROOT", fake_root), \
                    mock.patch.object(dopamine.subprocess, "run", side_effect=make_git_runner()) as m_git2, \
                    mock.patch.object(dopamine, "cmd_test", return_value=0), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(dopamine.cmd_release(rel_args), 0)
            git_subcmds = [c.args[0][1] for c in m_git2.call_args_list]
            self.assertIn("commit", git_subcmds)
            self.assertIn("tag", git_subcmds)
            self.assertIn("push", git_subcmds)

            # cmd_clean default and --all
            clean_root = d / "clean_root"
            (clean_root / "build" / "work").mkdir(parents=True)
            (clean_root / "build" / "client").mkdir(parents=True)
            (clean_root / "build" / "keep").mkdir(parents=True)
            with mock.patch.object(dopamine, "data_root", return_value=clean_root), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(dopamine.cmd_clean(argparse.Namespace(all=False)), 0)
            self.assertFalse((clean_root / "build" / "work").exists())
            self.assertFalse((clean_root / "build" / "client").exists())
            self.assertTrue((clean_root / "build" / "keep").exists())

            with mock.patch.object(dopamine, "data_root", return_value=clean_root), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(dopamine.cmd_clean(argparse.Namespace(all=True)), 0)
            self.assertFalse((clean_root / "build").exists())

    def test_main_argument_parsing_and_subcommand_dispatch(self) -> None:
        cases: list[tuple[list[str], str, dict[str, object]]] = [
            (["doctor", "--game", "gdir"], "cmd_doctor", {"game": Path("gdir")}),
            (["steam-doctor", "--write", "--ticket", "--build"], "cmd_steam_doctor", {"write": True, "ticket": True, "build": True}),
            (["online", "--write"], "cmd_steam_doctor", {"write": True, "ticket": False}),
            (["setup", "--haxe-only"], "cmd_setup", {"haxe_only": True}),
            (["build", "--force", "--out", "outd"], "cmd_build", {"force": True, "out": Path("outd")}),
            (
                ["run", "--offline", "--p2p", "--online-training", "--seconds", "5", "--fps", "240",
                 "--no-vsync", "--renderer", "opengl", "--overlay", "full", "--overlay-pos", "top-right",
                 "--shots", "a.png@1", "--", "extra1"],
                "cmd_run",
                {"offline": True, "p2p": True, "online_training": True, "seconds": 5.0, "fps": 240,
                 "vsync": False, "renderer": "opengl", "overlay": "full", "overlay_pos": "top-right",
                 "shots": ["a.png@1"], "extra": ["extra1"]},
            ),
            (
                ["bench", "--micro", "--check", "--max-p50-us", "99.5", "--runs", "3"],
                "cmd_bench",
                {"micro": True, "check": True, "max_p50_us": 99.5, "runs": 3},
            ),
            (
                ["replay-sim", "in.replay", "out.json", "--rebuild"],
                "cmd_replay_sim",
                {"replay": Path("in.replay"), "out": Path("out.json"), "rebuild": True},
            ),
            (["test", "--coverage"], "cmd_test", {"coverage": True}),
            (["launcher", "--build-only", "--rebuild"], "cmd_launcher", {"build_only": True, "rebuild": True}),
            (
                ["installer", "--format", "flatpak", "--no-rebuild-launcher", "--install-deps-from", "flathub"],
                "cmd_installer",
                {"format": "flatpak", "no_rebuild_launcher": True, "install_deps_from": "flathub"},
            ),
            (["updater", "--out", "upd"], "cmd_updater", {"out": Path("upd")}),
            (["release", "1.2.3"], "cmd_release", {"version": "1.2.3"}),
            (["clean", "--all"], "cmd_clean", {"all": True}),
        ]
        for argv, handler_name, expected_attrs in cases:
            with self.subTest(argv=argv):
                with mock.patch.object(dopamine, handler_name, return_value=0) as m_handler:
                    rc = dopamine.main(argv)
                self.assertEqual(rc, 0)
                m_handler.assert_called_once()
                parsed = m_handler.call_args.args[0]
                for k, v in expected_attrs.items():
                    self.assertEqual(getattr(parsed, k), v)

        # Invalid subcommand exits with SystemExit(2)
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                dopamine.main(["nonexistent-cmd"])
        self.assertEqual(ctx.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
