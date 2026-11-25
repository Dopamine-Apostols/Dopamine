"""Unit tests for DopamineBH pipeline: discovery, symbol bridge, HashLink patches, and launch config."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import dopamine
from pipeline import hashlink_patch, paths, symbol_bridge, toolchain


class TestPaths(unittest.TestCase):
    def test_resolve_resources_dir_variants(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            res = root / "Brawlhalla.app" / "Contents" / "Resources"
            res.mkdir(parents=True)
            (res / "BrawlhallaAir.swf").write_bytes(b"FWS\x00\x00\x00\x00\x0011.01.17529")
            self.assertEqual(paths.resolve_resources_dir(root), res.resolve())
            self.assertEqual(paths.resolve_resources_dir(root / "Brawlhalla.app"), res.resolve())
            self.assertEqual(paths.resolve_resources_dir(res), res.resolve())

            info = paths.inspect_install(root)
            self.assertIsNotNone(info)
            assert info is not None
            self.assertEqual(info.platform_kind, "macos-app")
            self.assertEqual(info.game_version, "11.01.17529")
            self.assertEqual(len(info.swf_sha256), 64)

    def test_vdf_parser(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            vdf = Path(td) / "libraryfolders.vdf"
            vdf.write_text('"libraryfolders"\n{\n\t"0"\n\t{\n\t\t"path"\t\t"/tmp/steamlib"\n\t}\n}\n', encoding="utf-8")
            libs = paths._parse_libraryfolders_vdf(vdf)
            self.assertEqual(libs, [Path("/tmp/steamlib")])


class TestSymbolBridge(unittest.TestCase):
    def _make_sym(self, path: Path, cls_orig: str, cls_ren: str, mem_orig: str, mem_ren: str, f_orig: str, f_ren: str) -> None:
        data = {
            "blocks": [
                {
                    "index": 0,
                    "classes": [[1, cls_orig, cls_ren]],
                    "members": [
                        ["instance", 1, "method", mem_orig, mem_ren, "", 0],
                        ["instance", 1, "slot", f_orig, f_ren, "", 1],
                    ],
                    "methods": [[0, "method", "instance", 1, mem_orig, mem_ren, 0]],
                    "strings": [[10, f_orig, f_ren]],
                    "namespaces": [],
                }
            ]
        }
        path.write_text(json.dumps(data), encoding="utf-8")

    def test_bridge_across_different_obfuscator_seeds(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            ref_sym = d / "ref.json"
            loc_sym = d / "loc.json"
            # Intentionally use completely different obfuscated strings AND different FFDec numbers!
            self._make_sym(ref_sym, "_-WinCls", "class_10", "_-WinMem", "method_20", "_-WinVar", "var_30")
            self._make_sym(loc_sym, "_-MacCls", "class_99", "_-MacMem", "method_88", "_-MacVar", "var_77")

            r2l = symbol_bridge.build_ref_to_local(ref_sym, loc_sym)
            self.assertEqual(r2l, {"class_10": "class_99", "method_20": "method_88", "var_30": "var_77"})
            self.assertEqual(
                symbol_bridge.translate_ffdec_text("Class_10.method_20(var_30)", r2l),
                "Class_99.method_88(var_77)",
            )

            ref_aliases = d / "ref.aliases.json"
            ref_aliases.write_text(
                json.dumps({
                    "schema_version": 1,
                    "game_version": "11.01.36",
                    "aliases": [
                        {"renamed": "class_10", "original": "_-WinCls", "alias": "HeroMgr", "kind": "class"},
                        {"renamed": "class_10.method_20", "original": "_-WinCls._-WinMem", "alias": "tick", "kind": "method"},
                    ],
                }),
                encoding="utf-8",
            )
            bridged, ok, skipped = symbol_bridge.bridge_aliases(ref_sym, ref_aliases, loc_sym, "11.01.17529", set())
            self.assertEqual((ok, skipped), (2, 0))
            self.assertEqual(bridged["aliases"][0]["renamed"], "class_99")
            self.assertEqual(bridged["aliases"][0]["original"], "_-MacCls")
            self.assertEqual(bridged["aliases"][1]["renamed"], "class_99.method_88")
            self.assertEqual(bridged["aliases"][1]["original"], "_-MacCls._-MacMem")

            ref_vnames = d / "10.11_to_ref.json"
            ref_vnames.write_text(
                json.dumps({"from": "10.11", "to": "11.01.36", "carried": {"class_1": "class_10", "class_2": "Entity"}, "missing": {}}),
                encoding="utf-8",
            )
            vn, mapped, dropped = symbol_bridge.bridge_version_names(ref_vnames, r2l, "11.01.17529")
            self.assertEqual((mapped, dropped), (2, 0))
            self.assertEqual(vn["carried"]["class_1"], "class_99")
            self.assertEqual(vn["carried"]["class_2"], "Entity")

            ref_rec = d / "rec.json"
            ref_rec.write_text(
                json.dumps({
                    "class_10.method_20.as": {
                        "class": "class_10",
                        "method": "method_20",
                        "lines": [["   ", 0], "   var x = var_30;"],
                        "trailing_newline": True,
                    }
                }),
                encoding="utf-8",
            )
            rec = symbol_bridge.bridge_recovered_edits(ref_rec, r2l, bridged)
            self.assertIn("HeroMgr.tick.as", rec)
            self.assertEqual(rec["HeroMgr.tick.as"]["lines"][1], "   var x = var_77;")


class TestLaunchEnv(unittest.TestCase):
    def test_launch_env_sets_performance_knobs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            info = paths.InstallInfo(
                root_dir=d,
                resources_dir=d,
                swf_path=d / "BrawlhallaAir.swf",
                swf_sha256="0" * 64,
                swf_size=100,
                game_version="11.01.17529",
                platform_kind="macos-app",
                has_steam_air=True,
                has_sound_engine=True,
            )
            cfg = dict(dopamine.DEFAULT_CONFIG, fpsCap=240, gcMinBaseMb=256, fastNet=True, directPresent=True)
            env = dopamine.build_launch_env(
                info, d / "storage", d / "client", cfg,
                offline=True, seconds=10.0, shots=["a.png@60"], log_file=d / "boot.txt",
            )
            self.assertEqual(env["BH_PORT_FPS_CAP"], "240")
            self.assertEqual(env["HL_GC_MIN_BASE"], str(256 * 1024 * 1024))
            self.assertEqual(env["DOPAMINE_PACER"], "1")
            self.assertEqual(env["DOPAMINE_FAST_NET"], "1")
            self.assertEqual(env["DOPAMINE_DIRECT_PRESENT"], "1")
            self.assertEqual(env["BH_PORT_OFFLINE"], "1")


class TestToolchainDoctor(unittest.TestCase):
    def test_doctor_shape(self) -> None:
        doc = toolchain.doctor()
        for key in ("os", "arch", "haxe", "java", "ffdec", "clang"):
            self.assertIn(key, doc)

    def test_ffdec_version_pinned(self) -> None:
        self.assertEqual(toolchain.FFDEC_VERSION, "26.2.1")

    def test_hashlink_native_builder_symbol_and_sdl2_flags(self) -> None:
        self.assertTrue(callable(hashlink_patch.build_native_hl_static))
        flags = hashlink_patch._sdl2_cflags()
        self.assertTrue(any(f.startswith("-I") for f in flags))


if __name__ == "__main__":
    unittest.main()
