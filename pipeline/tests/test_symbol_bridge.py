"""Tests for symbol bridge matching and version build staging."""
from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
import json
import tempfile
import unittest
from unittest import mock

from pipeline import paths, symbol_bridge
from pipeline.tests import _helpers

ROOT = _helpers.ROOT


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

    def test_obfuscated_collision_ignored_while_public_shifts_align(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            ref_sym = d / "ref.json"
            loc_sym = d / "loc.json"
            ref_sym.write_text(json.dumps({
                "blocks": [{
                    "index": 0,
                    "classes": [[1, "_-WinCls", "class_10"]],
                    "members": [
                        ["instance", 1, "method", "_-A", "method_10", "", 0],
                        ["instance", 1, "method", "_-B", "method_20", "", 1],
                        ["instance", 1, "slot", "_-X", "var_30", "", 0],
                        ["instance", 1, "slot", "mPub", "mPub", "", 0],
                    ],
                    "methods": [
                        [0, "method", "instance", 1, "_-A", "method_10", 0],
                        [1, "method", "instance", 1, "_-B", "method_20", 1],
                    ],
                    "strings": [],
                    "namespaces": [],
                }]
            }), encoding="utf-8")
            loc_sym.write_text(json.dumps({
                "blocks": [{
                    "index": 0,
                    "classes": [[1, "_-MacCls", "class_10"]],
                    "members": [
                        ["instance", 1, "method", "_-B", "method_10", "", 0],
                        ["instance", 1, "method", "_-C", "method_20", "", 1],
                        ["instance", 1, "slot", "_-Z", "var_99", "", 0],
                        ["instance", 1, "slot", "_-Y", "var_31", "", 0],
                        ["instance", 1, "slot", "mPub", "mPub", "", 0],
                    ],
                    "methods": [
                        [0, "method", "instance", 1, "_-B", "method_10", 0],
                        [1, "method", "instance", 1, "_-C", "method_20", 1],
                    ],
                    "strings": [],
                    "namespaces": [],
                }]
            }), encoding="utf-8")

            r2l = symbol_bridge.build_ref_to_local(ref_sym, loc_sym)
            self.assertEqual(r2l["method_10"], "method_10")
            self.assertEqual(r2l["method_20"], "method_20")
            self.assertEqual(r2l["mPub"], "mPub")
            self.assertEqual(r2l["var_30"], "var_31")

class TestVersionBuildTooling(unittest.TestCase):
    def test_port_version_build_stages_hx_only_without_rewriting_py(self) -> None:
        import types

        engine_root = str(ROOT / "engine")
        if engine_root not in sys.path:
            sys.path.insert(0, engine_root)
        from tools import port_version_build, port_version_names  # type: ignore

        self.assertFalse(hasattr(port_version_build, "rewrite_tool"))
        self.assertNotIn("rewrite_tool", (ROOT / "engine" / "tools" / "port_version_build.py").read_text(encoding="utf-8"))
        self.assertNotIn(".py", port_version_build.TEXT)

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            src_root = d / "src_engine"
            work_root = d / "work"
            (src_root / "tools").mkdir(parents=True)
            (src_root / "tools" / "dummy_tool.py").write_text("ROOT = 'should_not_be_staged'\n", encoding="utf-8")
            (src_root / "port" / "runtime" / "haxe").mkdir(parents=True)
            (src_root / "port" / "runtime" / "haxe" / "Sample.hx").write_text(
                'package port.runtime;\nclass Sample {\n'
                '    public static var DIR = "BhPort";\n'
                '    public static var PREFIX = "bhport_";\n'
                '    public static function hit():Void { Class_10.method_20(); }\n'
                '}\n',
                encoding="utf-8",
            )
            (work_root / "build" / "version-names").mkdir(parents=True)
            (work_root / "build" / "version-names" / "10.11_to_11.99.json").write_text(
                json.dumps({"from": "10.11", "to": "11.99", "carried": {"class_10": "class_99", "method_20": "method_88"}, "missing": {}}),
                encoding="utf-8",
            )
            (work_root / "client" / "symbols").mkdir(parents=True)
            (work_root / "client" / "symbols" / "11.99.aliases.json").write_text(
                json.dumps({"aliases": [{"renamed": "class_99", "alias": "RenamedHero"}]}),
                encoding="utf-8",
            )

            with mock.patch.object(port_version_build, "ROOT", work_root), \
                    mock.patch.object(port_version_build, "SOURCE_ROOT", src_root), \
                    mock.patch.object(port_version_build, "OUT", work_root / "build" / "version-tools"), \
                    mock.patch.object(port_version_names, "ROOT", work_root), \
                    mock.patch.object(port_version_names, "OUT", work_root / "build" / "version-names"), \
                    mock.patch.object(port_version_names.port_platform, "ROOT", work_root):
                staged = port_version_build.stage("11.99", force=True)

                staged_py = list(staged.rglob("*.py"))
                self.assertEqual(staged_py, [], f"expected no staged .py files, found {staged_py}")
                hx = (staged / "port" / "runtime" / "haxe" / "Sample.hx").read_text(encoding="utf-8")
                self.assertIn("RenamedHero.method_88();", hx)
                self.assertIn('"BhPort-11.00"', hx)
                self.assertIn('"bhport1100_"', hx)

                # Verify in-memory module symbol translation covers dicts, regexes, and function bytecode constants.
                mod = types.ModuleType("dummy_runtime_mod")
                exec(
                    "import re\n"
                    "TABLE = {('class_10', 'method_20'): 'Class_10.method_20'}\n"
                    "PAT = re.compile(r'\\.(?:exists|method_20)\\(')\n"
                    "def helper():\n"
                    "    return ('Class_10', 'method_20')\n",
                    mod.__dict__,
                )
                mod.helper.__module__ = mod.__name__
                port_version_names.apply_version_to_module(mod, "11.99")
                self.assertEqual(mod.TABLE, {("RenamedHero", "method_88"): "RenamedHero.method_88"})
                self.assertEqual(mod.PAT.pattern, r"\.(?:exists|method_88)\(")
                self.assertEqual(mod.helper(), ("RenamedHero", "method_88"))

    def test_stage_work_tree_does_not_copy_tools_or_port(self) -> None:
        from pipeline import build_client

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            swf = d / "BrawlhallaAir.swf"
            swf.write_bytes(b"FWS\x00\x00\x00\x00\x00")
            info = paths.InstallInfo(
                root_dir=d,
                resources_dir=d,
                swf_path=swf,
                swf_sha256=paths.sha256_file(swf),
                swf_size=swf.stat().st_size,
                game_version="11.99.1",
                platform_kind="macos-app",
                has_steam_air=False,
                has_sound_engine=False,
            )
            work = d / "work"
            ver = build_client.stage_work_tree(work, info)
            self.assertEqual(ver, "11.99.1")
            self.assertFalse((work / "tools").exists())
            self.assertFalse((work / "port").exists())
            self.assertTrue((work / "versions" / ver / "BrawlhallaAir.swf").is_file())


if __name__ == "__main__":
    unittest.main()
