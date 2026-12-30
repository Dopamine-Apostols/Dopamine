"""Tests for sprite/render coordinate fixes, AGAL/Graphics Haxe checks, and mod runtime hooks."""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from pipeline import toolchain
from pipeline.tests import _helpers

ROOT = _helpers.ROOT


class TestSpriteAndRenderFixes(unittest.TestCase):
    def test_opengl_fbo_coordinate_invariants(self) -> None:
        heaps_src = ROOT / "engine" / "port" / "engine-heaps" / "src"

        gpu_bitmaps = (heaps_src / "port" / "engine" / "art" / "GpuBitmaps.hx").read_text(encoding="utf-8")
        self.assertIn("engine.setRenderZone(x, y, w, h);", gpu_bitmaps)
        self.assertNotIn("b.height - y - h", gpu_bitmaps)
        self.assertNotIn("pixels.flipY()", gpu_bitmaps)

        gpu_stage3d = (heaps_src / "port" / "engine" / "GpuStage3D.hx").read_text(encoding="utf-8")
        self.assertIn('shader.setVariable("flipY", flip);', gpu_stage3d)
        self.assertIn("flip < 0 ? Front : Back", gpu_stage3d)
        self.assertNotIn("pixels.flipY()", gpu_stage3d)

        gpu_probe = (heaps_src / "port" / "engine" / "GpuProbe.hx").read_text(encoding="utf-8")
        self.assertIn('shader.setVariable("flipY",', gpu_probe)

        heaps_main = (heaps_src / "port" / "engine" / "HeapsMain.hx").read_text(encoding="utf-8")
        self.assertNotIn("pixels.flipY()", heaps_main)

        replay_view = (heaps_src / "port" / "engine" / "ReplayViewApp.hx").read_text(encoding="utf-8")
        self.assertNotIn("pixels.flipY()", replay_view)

        display_renderer = (heaps_src / "port" / "engine" / "DisplayRenderer.hx").read_text(encoding="utf-8")
        self.assertNotIn("BottomLeftCoords", display_renderer)
        self.assertIn("MAX_LAYER = 4096", display_renderer)

        stage3d = (heaps_src / "flash" / "display" / "Stage3D.hx").read_text(encoding="utf-8")
        self.assertNotIn("BASELINE_EXTENDED: 2048", stage3d)

        overlay = (ROOT / "engine" / "official" / "runtime" / "port" / "runtime" / "NcOverlay.hx").read_text(encoding="utf-8")
        self.assertIn("if (forShot) drawnThisTick = true;", overlay)
        self.assertIn("draw(e, false);", overlay)

    def test_agal_hxsl_flip_y_and_graphics_read_data_via_haxe(self) -> None:
        haxe = toolchain.haxe_bin()
        heaps_lib = toolchain.haxelib_dir("heaps")
        if not haxe or not haxe.exists() or not heaps_lib.is_dir():
            self.skipTest("portable Haxe/Heaps toolchain not installed")

        heaps_src = ROOT / "engine" / "port" / "engine-heaps" / "src"
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            # 1) Test real AgalHxsl compilation to both GLSL (OpenGL) and HLSL (DX11/DX12)
            (d / "AgalFlipYTest.hx").write_text(_helpers.load_fixture("AgalFlipYTest.hx"), encoding="utf-8")
            format_lib = toolchain.haxelib_dir("format")
            off_rt = ROOT / "engine" / "official" / "runtime"
            py_out = d / "agal_test.py"
            r1 = subprocess.run(
                [
                    str(haxe),
                    "-cp", str(d),
                    "-cp", str(heaps_src),
                    "-cp", str(off_rt),
                    "-cp", str(heaps_lib),
                    "-cp", str(format_lib),
                    "-main", "AgalFlipYTest",
                    "--python", str(py_out),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(r1.returncode, 0, f"AgalFlipYTest compile failed:\nSTDOUT:\n{r1.stdout}\nSTDERR:\n{r1.stderr}")
            r1_run = subprocess.run([sys.executable, str(py_out)], capture_output=True, text=True)
            self.assertEqual(r1_run.returncode, 0, f"AgalFlipYTest run failed:\nSTDOUT:\n{r1_run.stdout}\nSTDERR:\n{r1_run.stderr}")

            # 2) Test real Graphics.readGraphicsData + drawGraphicsData 3-tuple alignment & stroke termination
            stubs_candidates = sorted((ROOT / "build" / "work" / "build").glob("port-heaps-*/e1/stubs"))
            if stubs_candidates:
                stubs_dir = stubs_candidates[-1]
                _helpers.write_files(
                    d,
                    {
                        "Single.hx": "typedef Single = Float;\n",
                        "flash/display/Loader.hx": "package flash.display; class Loader extends DisplayObjectContainer { public var contentLoaderInfo:LoaderInfo; public function new() super(); }\n",
                        "flash/display/BitmapData.hx": "package flash.display; class BitmapData implements IBitmapDrawable { public var width:Int; public var height:Int; public var __gpu:Dynamic; public function new(w:Int = 0, h:Int = 0, t:Bool = true, c:UInt = 0) { width = w; height = h; } public function dispose():Void {} public function clone():BitmapData return this; }\n",
                        "port/runtime/Twips.hx": "package port.runtime; class Twips { public static function snap(r:flash.geom.Rectangle):flash.geom.Rectangle return r; }\n",
                        "port/runtime/swf/SwfSymbols.hx": "package port.runtime.swf; class SwfSymbols { public static function resolve(d:Dynamic, n:String):Dynamic return null; public static function has(d:Dynamic, n:String):Bool return false; }\n",
                        "port/runtime/AS3Vector.hx": "package port.runtime; class AS3Vector { public var length:Int = 0; public function getNumber(i:Int):Float return 0; public function getInt(i:Int):Int return 0; public function get(i:Int):Dynamic return null; }\n",
                        "port/engine/NativeIntMap.hx": "package port.engine; typedef NativeIntMap<T> = Map<Int, T>;\n",
                        "GraphicsReadDataTest.hx": _helpers.load_fixture("GraphicsReadDataTest.hx"),
                    },
                )
                r2 = _helpers.run_haxe_interp(
                    haxe,
                    "GraphicsReadDataTest",
                    [format_lib, heaps_lib, ROOT / "engine" / "port" / "runtime" / "haxe", stubs_dir, heaps_src, d],
                )
                self.assertEqual(r2.returncode, 0, f"GraphicsReadDataTest failed:\nSTDOUT:\n{r2.stdout}\nSTDERR:\n{r2.stderr}")


class TestModRuntimeHooks(unittest.TestCase):
    def test_mod_manager_and_owned_engine_source_hooks(self) -> None:
        mod_mgr = ROOT / "engine" / "official" / "runtime" / "port" / "runtime" / "ModManager.hx"
        self.assertTrue(mod_mgr.is_file())
        _helpers.ensure_engine_tools_path()
        import nc_layer  # type: ignore

        self.assertEqual(nc_layer.ENGINE_PATCHES, [])

        expected_hooks = {
            ROOT / "engine" / "port" / "engine-heaps" / "src" / "port" / "engine" / "HeapsMain.hx": [
                "port.runtime.ModManager.init(",
                "port.runtime.NcOverlay.frame(e);",
                "port.runtime.NcSaves.start();",
                "port.runtime.RootSwf.attach(log);",
            ],
            ROOT / "engine" / "port" / "runtime" / "haxe" / "port" / "runtime" / "services" / "Files.hx": [
                "port.runtime.ModManager.existsOverride(path)",
                "port.runtime.ModManager.sizeOverride(path)",
                "port.runtime.ModManager.readBytesOverride(path)",
            ],
            ROOT / "engine" / "port" / "runtime" / "haxe" / "flash" / "filesystem" / "FileStream.hx": [
                "var openedPath:Null<String> = null;",
                "port.runtime.ModManager.noteRead(openedPath, bytes);",
            ],
            ROOT / "engine" / "port" / "engine-heaps" / "src" / "flash" / "display" / "Loader.hx": [
                "port.runtime.ModManager.takeLoadedPath(buffer);",
                "port.runtime.ModManager.applySwfOverlays(sourcePath, domain, library);",
            ],
            ROOT / "engine" / "port" / "engine-heaps" / "src" / "flash" / "media" / "Sound.hx": [
                "port.runtime.ModManager.readBytesOverride(p);",
            ],
            ROOT / "engine" / "port" / "engine-heaps" / "src" / "port" / "engine" / "WindowInput.hx": [
                "port.runtime.NcWindow.focus(on);",
            ],
            ROOT / "engine" / "port" / "runtime" / "haxe" / "port" / "runtime" / "As3.hx": [
                "return NcWindow.get();",
            ],
            ROOT / "engine" / "port" / "runtime" / "haxe" / "flash" / "desktop" / "NativeApplication.hx": [
                "port.runtime.NcPresence.shutdown();",
                "flash.net.SharedObject.flushAll();",
            ],
            ROOT / "engine" / "port" / "runtime" / "haxe" / "flash" / "net" / "SharedObject.hx": [
                "public static function flushAll():Void",
            ],
            ROOT / "engine" / "port" / "engine-heaps" / "src" / "flash" / "desktop" / "Clipboard.hx": [
                "port.runtime.NcWindow.clipboardBitmap(data);",
            ],
            ROOT / "engine" / "port" / "runtime" / "haxe-hl" / "flash" / "desktop" / "ClipboardFormats.hx": [
                'cast "air:bitmap"',
            ],
            ROOT / "engine" / "port" / "runtime" / "haxe" / "flash" / "net" / "Socket.hx": [
                "return input().readInt();",
            ],
            ROOT / "engine" / "port" / "engine-heaps" / "src" / "openfl" / "net" / "URLLoader.hx": [
                "port.runtime.NcWindow.redirected(url, redirect);",
            ],
        }
        for path, needles in expected_hooks.items():
            self.assertTrue(path.is_file(), f"missing owned source {path}")
            text = path.read_text(encoding="utf-8")
            for needle in needles:
                self.assertIn(needle, text, f"missing direct hook {needle!r} in {path.name}")

        build_client_src = (ROOT / "pipeline" / "build_client.py").read_text(encoding="utf-8")
        self.assertIn('"-D dopamine_official"', build_client_src)

        swf_syms = (ROOT / "engine" / "port" / "runtime" / "haxe-hl" / "port" / "runtime" / "swf" / "SwfSymbols.hx").read_text(encoding="utf-8")
        swf_lib = (ROOT / "engine" / "port" / "runtime" / "haxe-hl" / "port" / "runtime" / "swf" / "SwfLibrary.hx").read_text(encoding="utf-8")
        self.assertIn("function registerOverlay(", swf_syms)
        self.assertIn("function setSpriteOverride(", swf_lib)

    def test_fast_csv_scanner_and_nc_patches(self):
        import os as _os
        import subprocess as _subprocess
        import sys as _sys
        import tempfile as _tempfile
        tools_dir = str(ROOT / "engine" / "tools")
        if tools_dir not in _sys.path:
            _sys.path.insert(0, tools_dir)
        import nc_layer

        sample_csv_cls = (
            '   class Class_103\n   {\n'
            '      public static var var_1:Int = 34;\n'
            '      public static var var_2:Int = 44;\n'
            '      public static var var_3:Int = 10;\n'
            '      public static var var_4:Int = 13;\n'
            '      public var mData:String;\n'
            '      public var var_7011:Vector<Int>;\n'
            '      public function new(param1:String, param2:Int = 0) {\n'
            '         var_3732 = port.runtime.As3.toInt(param2);\n'
            '         var_12536 = port.runtime.As3.toInt(mData.length);\n'
            '      }\n'
            '      public function method_4433():Void {\n'
            '         var _loc1_:Dynamic;\n'
            '         while(var_3732 < var_12536) {}\n'
            '      }\n'
            '      public function method_907():Bool\n'
            '      {\n'
            '         var _loc3_:UInt = 0;\n'
            '         var _loc4_:Dynamic;\n'
            '         var _loc5_:Dynamic;\n'
            '         var _loc1_:Bool = false;\n'
            '         return false;\n'
            '      }\n'
            '      public function method_3235(param1:Int, param2:Int):String\n'
            '      {\n'
            '         var _loc3_:Int = port.runtime.As3.toInt(param2 - param1 - 1);\n'
            '         return port.runtime.As3.stringSubstr(mData, param1,_loc3_);\n'
            '      }\n'
            '   }\n'
        )
        patched = nc_layer.patch_csv_scanner(sample_csv_cls)
        self.assertIn("port.runtime.FastCsvScanner.scanRow(mData, var_3732, var_12536, var_7011)", patched)
        self.assertIn("port.runtime.FastCsvScanner.readField(mData, param1, param2)", patched)
        self.assertIn("var _loc1_:Int;", patched)

        # Verify FastCsvScanner edge cases under haxe --interp
        haxe_bin = ROOT / ".tools" / "haxe" / "haxe"
        if not haxe_bin.is_file():
            return
        with _tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            (td_p / "Vector.hx").write_text(
                "abstract Vector<T>(Array<T>) from Array<T> to Array<T> {\n"
                "    public inline function new() this = [];\n"
                "    @:arrayAccess public inline function get(i:Int):T return this[i];\n"
                "    @:arrayAccess public inline function set(i:Int, v:T):T return this[i] = v;\n"
                "}\n",
                encoding="utf-8",
            )
            (td_p / "TestCsvMain.hx").write_text(
                'class TestCsvMain {\n'
                '    static function assertEq(a:Dynamic, b:Dynamic, msg:String) {\n'
                '        if (a != b) throw msg + ": got=" + Std.string(a) + " want=" + Std.string(b);\n'
                '    }\n'
                '    static function main() {\n'
                '        var csv = "a,\\\"b,c\\\",\\\"d\\\"\\\"e\\\",\\r\\n1,\\\"line1\\nline2\\\",3\\ntrailing";\n'
                '        var cols:Vector<Int> = [];\n'
                '        var p = port.runtime.FastCsvScanner.scanRow(csv, 0, csv.length, cols);\n'
                '        assertEq(port.runtime.FastCsvScanner.readField(csv, cols[0], cols[1]), "a", "r0c0");\n'
                '        assertEq(port.runtime.FastCsvScanner.readField(csv, cols[1], cols[2]), "b,c", "r0c1");\n'
                '        assertEq(port.runtime.FastCsvScanner.readField(csv, cols[2], cols[3]), "d\\"e", "r0c2");\n'
                '        assertEq(port.runtime.FastCsvScanner.readField(csv, cols[3], cols[4]), "", "r0c3");\n'
                '        p = port.runtime.FastCsvScanner.scanRow(csv, p, csv.length, cols);\n'
                '        assertEq(port.runtime.FastCsvScanner.readField(csv, cols[0], cols[1]), "1", "r1c0");\n'
                '        assertEq(port.runtime.FastCsvScanner.readField(csv, cols[1], cols[2]), "line1\\nline2", "r1c1");\n'
                '        assertEq(port.runtime.FastCsvScanner.readField(csv, cols[2], cols[3]), "3", "r1c2");\n'
                '        var eof = port.runtime.FastCsvScanner.scanRow(csv, p, csv.length, cols);\n'
                '        assertEq(eof, -1, "eof");\n'
                '    }\n'
                '}\n',
                encoding="utf-8",
            )
            res = _subprocess.run(
                [
                    str(haxe_bin),
                    "-cp", str(td_p),
                    "-cp", str(ROOT / "engine" / "official" / "runtime"),
                    "--main", "TestCsvMain",
                    "--interp",
                ],
                capture_output=True,
                text=True,
                env={**_os.environ, "HAXE_STD_PATH": str(ROOT / ".tools" / "haxe" / "std")},
            )
            self.assertEqual(res.returncode, 0, res.stderr + res.stdout)

    def test_linux_menu_stability_and_gl_fence_invariants(self):
        # 1. Verify hashlink_patch places glFenceSync before SwapWindow with 4-slot ring & fast non-blocking poll,
        #    and wraps blocking file/sys/ssl cert operations in hl_blocking(true/false).
        from pipeline import hashlink_patch
        hl_src = ROOT / ".tools" / "hashlink-src"
        if hl_src.is_dir():
            with tempfile.TemporaryDirectory() as td:
                staged = hashlink_patch.patch_hashlink_tree(hl_src, Path(td) / "hl-patched")
                sdl_txt = (staged / "libs" / "sdl" / "sdl.c").read_text(encoding="utf-8")
                self.assertIn("static DOP_GLsync g_dop_fences[4]", sdl_txt)
                self.assertIn("g_dop_glClientWaitSync(f, 0, 0) == 0x911B", sdl_txt)
                fn_idx = sdl_txt.index("HL_NAME(win_swap_window)")
                swap_body = sdl_txt[fn_idx:fn_idx + 1800]
                self.assertLess(swap_body.index("g_dop_glFenceSync"), swap_body.index("SDL_GL_SwapWindow(win)"))
                file_txt = (staged / "src" / "std" / "file.c").read_text(encoding="utf-8")
                self.assertIn("hl_file_open(", file_txt)
                self.assertIn("fclose(fp);\n\t\thl_blocking(false);", file_txt)
                sys_txt = (staged / "src" / "std" / "sys.c").read_text(encoding="utf-8")
                self.assertIn("bool ok = rename((pchar*)path,(pchar*)newname) == 0;\n\thl_blocking(false);", sys_txt)
                ssl_txt = (staged / "libs" / "ssl" / "ssl.c").read_text(encoding="utf-8")
                self.assertIn("mbedtls_x509_crt_parse_file(x, (char*)file);\n\thl_blocking(false);", ssl_txt)
                self.assertIn("mbedtls_x509_crt_parse_path(x, (char*)path);\n\thl_blocking(false);", ssl_txt)
                alloc_txt = (staged / "src" / "allocator.c").read_text(encoding="utf-8")
                self.assertIn('fill = f && atoi(f) > 0 ? 1 : 0;', alloc_txt)

        # 2. Verify GpuFilters removed per-draw 256x1 LUT texture upload and SwfFonts batches register() per family.
        gpu_filters = (ROOT / "engine" / "port" / "engine-heaps" / "src" / "port" / "engine" / "art" / "GpuFilters.hx").read_text(encoding="utf-8")
        self.assertNotIn("table.uploadPixels", gpu_filters)
        self.assertIn("@param var strength : Float;", gpu_filters)
        self.assertIn("@param var alpha8 : Float;", gpu_filters)
        swf_fonts = (ROOT / "engine" / "port" / "runtime" / "haxe-hl" / "port" / "runtime" / "swf" / "SwfFonts.hx").read_text(encoding="utf-8")
        self.assertIn("materializeFamily(name, pending)", swf_fonts)
        self.assertIn("if (!deferRegister) register(name);", swf_fonts)
        ane_c = (ROOT / "native" / "common" / "dopamine_ane.c").read_text(encoding="utf-8")
        self.assertIn('memcmp(p + 5u + slen - 5u, "_Stop", 5) == 0', ane_c)
        self.assertIn('memcmp(p + 5u, "Stop_", 5) == 0', ane_c)
        self.assertIn("if (sync) hl_blocking(true);", ane_c)

        # 3. Verify GlDriver full-capacity dynamic VBO orphaning regression is removed, GPU UADs deferred,
        #    NativeAne updates ExtensionImpl telemetry, and mouse events queue to runGameFrame.
        stubs_py = (ROOT / "engine" / "tools" / "port_heaps_stubs.py").read_text(encoding="utf-8")
        self.assertNotIn("gl.bufferDataSize(GL.ARRAY_BUFFER, b.getMemSize()", stubs_py)
        disp_hx = (ROOT / "engine" / "port" / "engine-heaps" / "src" / "port" / "engine" / "DisplayRenderer.hx").read_text(encoding="utf-8")
        self.assertIn("deferRecycleTarget(cache.out)", disp_hx)
        self.assertIn("retireCached(vectors.get(o.g))", disp_hx)
        vr_hx = (ROOT / "engine" / "port" / "engine-heaps" / "src" / "port" / "engine" / "art" / "VectorRaster.hx").read_text(encoding="utf-8")
        self.assertIn("if (rampPool != null) deferTexture(rampPool);", vr_hx)
        native_ane = (ROOT / "engine" / "official" / "runtime" / "port" / "runtime" / "services" / "NativeAne.hx").read_text(encoding="utf-8")
        self.assertIn("ExtensionImpl.callSeconds += took;", native_ane)
        win_in = (ROOT / "engine" / "port" / "engine-heaps" / "src" / "port" / "engine" / "WindowInput.hx").read_text(encoding="utf-8")
        self.assertIn("public var queueMouse:Bool = false;", win_in)
        self.assertIn("flushBare();", win_in)

        # 4. Verify structural nc_layer patches for SoundManager bulk UnloadBank delay & MatchPrecacher batching.
        import sys as _sys
        tools_dir = str(ROOT / "engine" / "tools")
        if tools_dir not in _sys.path:
            _sys.path.insert(0, tools_dir)
        import nc_layer
        sample_snd = "            SoundManager.UnloadBank(port.runtime.As3.stringParam(port.runtime.As3.index(SoundManager.var_10221, _loc3_)));\n"
        self.assertIn(", 100);", nc_layer.patch_sound_unload_delay("SoundManager.hx", sample_snd))
        self.assertEqual(nc_layer.patch_sound_unload_delay("Other.hx", sample_snd), sample_snd)
        sample_precacher = (
            "         var _loc1_:Int = 20;\n"
            "         var _loc2_:Int = 0;\n"
            "         var _loc3_:Int = _loc1_;\n"
            "         while(_loc2_ < _loc3_)\n"
            '         _loc5_ = "MatchPrecacher is now at the end of the item list of ";\n'
        )
        patched_pre = nc_layer.patch_match_precacher_batch(sample_precacher)
        self.assertIn("var _loc1_:Int = 2;\n", patched_pre)
        self.assertNotIn("var _loc1_:Int = 20;\n", patched_pre)

    def test_game_patches_subdir_posix_path_with_ref_to_local(self) -> None:
        from unittest import mock
        from pipeline import build_client

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            game_src = d / "game"
            stubs_dir = d / "stubs"
            rt_dir = d / "rt"
            work_dir = d / "work"
            for p in (game_src / "haxe" / "xml", stubs_dir, rt_dir, work_dir):
                p.mkdir(parents=True, exist_ok=True)
            target = game_src / "haxe" / "xml" / "LegacyParser.hx"
            target.write_text(
                "      public static function doParse(param1:String, param2:Bool, param3:Int = 0, param4:LegacyXml = null):Int\n"
                "      {\n"
                "         return 0;\n"
                "      }\n",
                encoding="utf-8",
            )
            fake_patches = [
                (
                    "haxe/xml/LegacyParser.hx",
                    "      public static function doParse(param1:String, param2:Bool, param3:Int = 0, param4:LegacyXml = null):Int\n      {\n",
                    "      public static function doParse(param1:String, param2:Bool, param3:Int = 0, param4:LegacyXml = null):Int\n      {\n         return 1;\n",
                )
            ]
            _helpers.ensure_engine_tools_path()
            import nc_layer  # type: ignore

            with (
                mock.patch.object(nc_layer, "GAME_PATCHES", fake_patches),
                mock.patch.object(build_client, "_apply_metal_lib_overlays"),
            ):
                overlay = build_client.assemble_official_overlay(
                    work_dir, game_src, stubs_dir, rt_dir, {"var_1": "var_1"}
                )
            patched = overlay / "haxe" / "xml" / "LegacyParser.hx"
            self.assertTrue(patched.is_file(), f"expected {patched} to be generated with POSIX relative path")
            self.assertIn("return 1;", patched.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
