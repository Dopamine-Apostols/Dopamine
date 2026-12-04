"""Unit tests for DopamineBH pipeline: discovery, symbol bridge, HashLink patches, and launch config."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import dopamine
from pipeline import hashlink_patch, paths, platforms, symbol_bridge, toolchain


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
            cfg = dict(
                dopamine.DEFAULT_CONFIG,
                fpsCap=240,
                gcMinBaseMb=256,
                fastNet=True,
                directPresent=True,
                perfOverlay="full",
                perfOverlayPos="top-right",
            )
            env = dopamine.build_launch_env(
                info, d / "storage", d / "client", cfg,
                offline=True, seconds=10.0, shots=["a.png@60"], log_file=d / "boot.txt",
            )
            self.assertEqual(env["BH_PORT_FPS_CAP"], "240")
            self.assertEqual(env["HL_GC_MIN_BASE"], str(256 * 1024 * 1024))
            self.assertEqual(env["DOPAMINE_PACER"], "1")
            self.assertEqual(env["DOPAMINE_FAST_NET"], "1")
            self.assertEqual(env["DOPAMINE_DIRECT_PRESENT"], "1")
            self.assertEqual(env["DOPAMINE_OVERLAY"], "full")
            self.assertEqual(env["DOPAMINE_OVERLAY_POS"], "top-right")
            self.assertEqual(env["BH_PORT_OFFLINE"], "1")

    def test_launch_env_audio_helper_and_mute(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            client_dir = d / "client"
            client_dir.mkdir(parents=True)
            helper = client_dir / "dopamine-audio-helper"
            helper.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            helper.chmod(0o755)
            info = paths.InstallInfo(
                root_dir=d,
                resources_dir=d,
                swf_path=d / "BrawlhallaAir.swf",
                swf_sha256="0" * 64,
                swf_size=100,
                game_version="11.01.17529",
                platform_kind="linux-steam",
                has_steam_air=True,
                has_sound_engine=True,
            )
            cfg_on = dict(dopamine.DEFAULT_CONFIG, audioMode="async-helper")
            env_on = dopamine.build_launch_env(
                info, d / "storage", client_dir, cfg_on,
                offline=True, seconds=None, shots=None, log_file=d / "boot.txt",
            )
            self.assertEqual(env_on.get("DOPAMINE_AUDIO_HELPER"), str(helper))
            self.assertNotEqual(env_on.get("DOPAMINE_MUTE_AUDIO"), "1")

            cfg_muted = dict(dopamine.DEFAULT_CONFIG, audioMode="muted")
            env_muted = dopamine.build_launch_env(
                info, d / "storage", client_dir, cfg_muted,
                offline=True, seconds=None, shots=None, log_file=d / "boot.txt",
            )
            self.assertEqual(env_muted.get("DOPAMINE_MUTE_AUDIO"), "1")
            self.assertNotIn("DOPAMINE_AUDIO_HELPER", env_muted)

class TestRankedPreviewHooks(unittest.TestCase):
    def test_ranked_1v1_preview_hooks_are_wired(self) -> None:
        sys.path.insert(0, str(ROOT / "engine" / "tools"))
        import nc_layer  # type: ignore

        for screen_file in ("ScreenMatchPreviewRanked1v1.hx", "ScreenMatchPreviewRanked2v2.hx", "ScreenMatchPreview.hx"):
            patches = [(old, new) for rel, old, new in nc_layer.GAME_PATCHES if rel == screen_file]
            inserted = "".join(new[len(old):] for old, new in patches)
            self.assertIn("bh.platform.Hooks.rankedPreviewShown.fire1(this);", inserted, screen_file)
            self.assertEqual(inserted.count("bh.platform.Hooks.rankedPreviewCleared.fire1(this);"), 2, screen_file)
            for old, new in patches:
                self.assertTrue(new.startswith(old), f"{screen_file} hooks must only add lines after their anchor")

        hooks = (ROOT / "engine" / "official" / "runtime" / "bh" / "platform" / "Hooks.hx").read_text(encoding="utf-8")
        self.assertIn("rankedPreviewShown", hooks)
        self.assertIn("rankedPreviewCleared", hooks)
        platform = (ROOT / "engine" / "official" / "runtime" / "bh" / "platform" / "Platform.hx").read_text(encoding="utf-8")
        self.assertIn("RankedPreview.init", platform)

        import as3_to_haxe  # type: ignore

        ternary_cmp = (
            "var _loc23_:Bool = _loc12_.mActivePower != null ? _loc12_.mActivePower.mbPowerFacingLeft "
            ": param2.GetFloat(param2.var_1150) <= param3.GetFloat(param3.var_1150);\n"
        )
        self.assertEqual(as3_to_haxe.fix_ternary_comparison_grouping(ternary_cmp), ternary_cmp)

        stats = (ROOT / "engine" / "official" / "runtime" / "bh" / "platform" / "RankedStats.hx").read_text(encoding="utf-8")
        self.assertIn("/v1/player/stats?brawlhalla_id=", stats)
        self.assertNotIn("BH_API_KEY", stats)
        self.assertNotIn("api_key=", stats)

    def test_ranked_v1_parsing_and_cache_in_haxe(self) -> None:
        haxe_bin = ROOT / ".tools" / "haxe" / ("haxe.exe" if sys.platform == "win32" else "haxe")
        if not haxe_bin.exists():
            self.skipTest("portable haxe not installed")
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            for rel, code in {
                "flash/display/Bitmap.hx": "package flash.display; class Bitmap extends DisplayObject { public var bitmapData:BitmapData; public var smoothing:Bool; public function new(?b:BitmapData) { super(); bitmapData = b; } }",
                "flash/display/BitmapData.hx": "package flash.display; class BitmapData { public var width:Int = 0; public var height:Int = 0; public static function fromFile(p:String):BitmapData return null; }",
                "flash/display/DisplayObject.hx": "package flash.display; class DisplayObject { public var width:Float = 0; public var height:Float = 0; public function new() {} }",
                "flash/net/URLRequestHeader.hx": "package flash.net; class URLRequestHeader { public function new(n:String, v:String) {} }",
                "flash/net/URLRequest.hx": "package flash.net; class URLRequest { public var requestHeaders:Array<URLRequestHeader>; public function new(u:String) {} }",
                "flash/net/URLLoader.hx": "package flash.net; class URLLoader { public var data:Dynamic; public function new() {} public function addEventListener(t:String, f:Dynamic->Void) {} public function load(r:URLRequest) {} }",
                "port/runtime/As3.hx": "package port.runtime; class As3 { public static function toInt(v:Dynamic):Int return Std.int(v); public static function toUInt(v:Dynamic):Int return Std.int(v); public static function index(a:Dynamic, i:Int):Dynamic return a[i]; public static function getTimer():Int return 1000; }",
                "PlaylistType.hx": "class PlaylistType { public static var PLAYLIST_RANKED1V1:Dynamic = {mPlacementGames: 10}; public static var PLAYLIST_RANKED2V2:Dynamic = {mPlacementGames: 0}; }",
                "RatingInfo.hx": 'class RatingInfo { public static var TIER_NAMES = ["Unranked","Tin","Bronze","Silver","Gold","Platinum","Diamond"]; public static var STAR_RATING_DIAMOND = 31; public static var STAR_RANKING = [0,200,720]; public static function CalculateStarRating(e:Int):Int return 20; public static function GetTierFromIndex(s:Int):String return s == 31 ? "Diamond" : (s >= 19 && s <= 24 ? "Gold" : (s >= 7 && s <= 12 ? "Bronze" : "Unranked")); public static function GetNotchFromIndex(s:Int):Int return (s - 1) % 6; }',
                "UIRank.hx": "class UIRank { public static function ShouldHideNotches(s:Int):Bool return s >= 31; }",
                "GameUtil.hx": "class GameUtil { public static function method_792(p:String, b:Bool):Dynamic return null; }",
                "HeroType.hx": "class HeroType { public static var gHeroTypesByID:Array<Dynamic> = null; }",
                "HeroData.hx": "class HeroData { public var var_12050:Int = 0; public function new(id:Int = 0) { var_12050 = id; } }",
                "UIManager.hx": "class UIManager { public static var var_12390:haxe.ds.StringMap<Dynamic> = null; public static function LoadImage2D(f:String):Dynamic return null; public static function CreateUIObject(a:String, b:String):Dynamic return null; }",
                "bh/platform/Platform.hx": "package bh.platform; class Platform { public static function log(s:String) {} }",
                "TestRankedMain.hx": """
import bh.platform.RankedLine;
import bh.platform.RankedStats;

class TestRankedMain {
    static function assertEq(a:Dynamic, b:Dynamic, msg:String) {
        if (a != b) throw msg + ": expected " + Std.string(b) + ", got " + Std.string(a);
    }

    static function main() {
        // 1. v1 payload with region_ranks populated + played legend
        var godly = haxe.Json.parse('{"brawlhalla_id":5156845,"name":"LGN | Godly","games":220,"wins":197,"rating":2728,"peak_rating":2738,"region":"EU","region_ranks":[{"region":"US-E","rank":99},{"region":"EU","rank":1}],"global_rank":18,"legends":[{"legend_id":39,"games":139,"wins":129,"rating":2617,"peak_rating":2617,"tier":"Diamond"}]}');
        var l1 = new RankedLine();
        l1.userId = 5156845;
        l1.legendId = 39;
        RankedStats.apply(l1, godly);
        assertEq(l1.games, 220, "games");
        assertEq(l1.wins, 197, "wins");
        assertEq(l1.peak, 2738, "peak");
        assertEq(l1.elo, 2728, "elo");
        assertEq(l1.rank, 1, "matching region rank");
        assertEq(l1.legendGames, 139, "legend games");
        assertEq(l1.legendWins, 129, "legend wins");
        assertEq(l1.legendLosses(), 10, "legend losses");
        assertEq(l1.legendElo, 2617, "legend elo");
        assertEq(l1.legendStar, 31, "legend diamond star");
        assertEq(l1.complete(), true, "complete");

        // 2. v1 payload with empty region_ranks -> global_rank fallback, unplayed legend, optional top-level tier
        var otsh = haxe.Json.parse('{"brawlhalla_id":4423461,"games":894,"wins":604,"rating":2758,"peak_rating":2768,"tier":"Valhallan","region":"EU","region_ranks":[],"global_rank":11,"legends":[{"legend_id":10,"games":3,"wins":3,"rating":1061,"tier":"Bronze 4"}]}');
        var l2 = new RankedLine();
        l2.userId = 4423461;
        l2.legendId = 99;
        RankedStats.apply(l2, otsh);
        assertEq(l2.rank, 11, "global_rank fallback");
        assertEq(l2.star, 50, "valhallan tier parsed when present");
        assertEq(l2.legendGames, 0, "unplayed legend marked 0");
        assertEq(l2.complete(), true, "complete with unplayed legend");

        // 3. TTL cache hit, expiry, and wrap safety
        RankedStats.cachePut(42, otsh, 10000);
        assertEq(RankedStats.cacheGet(42, 50000) != null, true, "cache hit within TTL");
        assertEq(RankedStats.cacheGet(42, 100000), null, "cache expired at 90s");
        assertEq(RankedStats.cacheGet(42, 10000), null, "evicted entry stays gone");

        // 4. v1 Ranked 2v2 teams payload (reversed IDs, null tier, empty region_ranks -> global_rank, new duo fallback)
        var teamsJson = haxe.Json.parse('{"brawlhalla_id":2768493,"teams":{"ranked_2v2":[{"brawlhalla_id_one":2768493,"brawlhalla_id_two":14615301,"rating":2856,"peak_rating":2879,"tier":null,"wins":277,"games":336,"region":"EU","region_ranks":[],"global_rank":2},{"brawlhalla_id_one":1766641,"brawlhalla_id_two":2768493,"rating":2714,"peak_rating":2724,"tier":null,"wins":412,"games":594,"region":"EU","region_ranks":[{"region":"EU","rank":7}],"global_rank":18}]}}');
        var t1 = new RankedLine();
        t1.isTeam = true;
        t1.userId = 2768493;
        t1.teammateId = 14615301;
        RankedStats.applyTeam(t1, teamsJson);
        assertEq(t1.elo, 2856, "team1 elo");
        assertEq(t1.peak, 2879, "team1 peak");
        assertEq(t1.wins, 277, "team1 wins");
        assertEq(t1.games, 336, "team1 games");
        assertEq(t1.rank, 2, "team1 global_rank fallback");
        assertEq(t1.inPlacement(), false, "2v2 team not in placement");
        assertEq(t1.complete(), true, "team1 complete");

        var t2 = new RankedLine();
        t2.isTeam = true;
        t2.userId = 2768493;
        t2.teammateId = 1766641;
        RankedStats.applyTeam(t2, teamsJson);
        assertEq(t2.elo, 2714, "reversed-id team elo");
        assertEq(t2.rank, 7, "reversed-id team region rank");

        var tNew = new RankedLine();
        tNew.isTeam = true;
        tNew.userId = 2768493;
        tNew.teammateId = 99999999;
        RankedStats.applyTeam(tNew, teamsJson);
        assertEq(tNew.games, 0, "new duo games");
        assertEq(tNew.elo, 750, "new duo default elo");
        assertEq(tNew.rank, 0, "new duo rank");
        assertEq(tNew.complete(), true, "new duo complete");

        // 5. Unranked/private 1v1 hides Elo stake, ignores preview eloRating, and parses patch-proof fields
        var coreStub:Dynamic = {method_7543: function(a:Dynamic, b:Bool) return a.mCharName, method_8457: function(p:Dynamic, u:Int) return null, mHeroRatingHash: null};
        var pStub:Dynamic = {userID: 5156845, eloRating: 9999, clanName: {mCharName: "CLAN"}, var_6418: {mCharName: "Opp"}, var_2878: new HeroData(39)};
        var casual = RankedStats.fromPreview(coreStub, pStub, false);
        assertEq(casual.name, "Opp", "casual reads non-clan mCharName");
        assertEq(casual.legendId, 39, "casual reads HeroData var_* id");
        assertEq(casual.elo, 0, "casual ignores preview eloRating");
        assertEq(casual.showStake, false, "casual hides stake");
        casual.elo = 1600;
        casual.opponentElo = 1600;
        assertEq(casual.canPredict(), false, "casual never predicts Elo delta");
        assertEq(RankedStats.parseIntLabel("Hero ID: 35\\nRating: 2103\\nWins: 693\\nBestRating:2160", "Rating:"), 2103, "parseIntLabel rating");
        assertEq(RankedStats.parseIntLabel("Games: 12, Wins: 9\\n", "Wins:"), 9, "parseIntLabel wins");

        RankedStats.teamCachePut(2768493, teamsJson, 1000);
        assertEq(RankedStats.teamCacheGet(2768493, 20000) != null, true, "team cache hit");
        assertEq(RankedStats.teamCacheGet(2768493, 91000), null, "team cache expired");
    }
}
""",
            }.items():
                p = d / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(code, encoding="utf-8")
            res = subprocess.run(
                [
                    str(haxe_bin),
                    "-cp", str(ROOT / "engine" / "official" / "runtime"),
                    "-cp", str(d),
                    "--macro", "allowPackage('flash')",
                    "--main", "TestRankedMain",
                    "--interp",
                ],
                capture_output=True,
                text=True,
                env={**__import__("os").environ, "HAXE_STD_PATH": str(haxe_bin.parent / "std")},
            )
            self.assertEqual(res.returncode, 0, f"Haxe test failed:\n{res.stdout}\n{res.stderr}")


class TestLinuxWineAudioHelper(unittest.TestCase):
    def test_air_spec_exports_wwise_fre_imports(self) -> None:
        spec = (ROOT / "native" / "linux" / "dopamine_air.spec").read_text(encoding="utf-8")
        for sym in (
            "FREGetObjectAsUint32",
            "FREGetObjectAsDouble",
            "FRENewObjectFromUint32",
            "FREGetArrayElementAt",
            "FREGetObjectAsUTF8",
            "ncfre_reset",
        ):
            self.assertIn(sym, spec)

    def test_build_native_helpers_linux_wine(self) -> None:
        import os
        import platform
        import shutil
        from pipeline import build_client

        if platform.system() != "Linux":
            self.skipTest("Linux-only Wine audio helper build test")
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            helpers = build_client.build_native_helpers(out)
            self.assertIn("fre_shim", helpers)
            self.assertTrue((out / "libAdobeAIR.so").is_file())
            if shutil.which("winegcc") and shutil.which("winebuild"):
                self.assertIn("audio_helper", helpers)
                wrapper = out / "dopamine-audio-helper"
                self.assertTrue(wrapper.is_file())
                self.assertTrue(os.access(wrapper, os.X_OK))
                self.assertTrue((out / "wine-audio" / "Adobe AIR.dll").is_file())
                self.assertTrue((out / "wine-audio" / "dopamine_air.dll.so").is_file())
                self.assertTrue((out / "wine-audio" / "x86_64-unix" / "dopamine_air.dll.so").is_file())
                self.assertTrue((out / "wine-audio" / "DopamineBH-Audio.exe.so").is_file())
            elif shutil.which("x86_64-w64-mingw32-gcc"):
                self.assertIn("audio_helper", helpers)
                wrapper = out / "dopamine-audio-helper"
                self.assertTrue(wrapper.is_file())
                self.assertTrue(os.access(wrapper, os.X_OK))
                self.assertTrue((out / "wine-audio" / "Adobe AIR.dll").is_file())
                self.assertTrue((out / "wine-audio" / "DopamineBH-Audio.exe").is_file())

    def test_bazzite_linuxbrew_and_gl_fallback_wiring(self) -> None:
        from pipeline.platforms import linux as linux_plat

        self.assertTrue((ROOT / "native" / "linux" / "gl_fallback" / "GL" / "gl.h").is_file())
        self.assertTrue((ROOT / "native" / "linux" / "gl_fallback" / "GL" / "glext.h").is_file())
        self.assertIn("DopamineBH-Audio.exe.so", linux_plat.WINE_HELPER_WRAPPER)
        self.assertIn("DopamineBH-Audio.exe", linux_plat.WINE_HELPER_WRAPPER)
        self.assertIn("com.valvesoftware.Steam", linux_plat.WINE_HELPER_WRAPPER)

        lin = platforms.get_platform("Linux", "x86_64")
        sdl_flags = lin.sdl2_cflags()
        self.assertIn("-idirafter", sdl_flags)
        self.assertTrue(any(f.endswith("gl_fallback") for f in sdl_flags))
        self.assertIn("-fno-strict-aliasing", lin.hashlink_base_flags(Path("/tmp/hl"), "x86_64"))
        self.assertIn("-fno-strict-aliasing", lin.hlc_compile_flags(Path("/tmp/c"), Path("/tmp/hl"), "gcc"))


class TestPlatformIsolation(unittest.TestCase):
    def test_all_platform_backends_reference_existing_native_sources(self) -> None:
        native_dir = ROOT / "native"
        for sys_name, mach in (("Darwin", "arm64"), ("Linux", "x86_64"), ("Windows", "AMD64")):
            plat = platforms.get_platform(sys_name, mach)
            for src in plat.native_c_sources(native_dir) + plat.native_test_sources(native_dir):
                self.assertTrue(src.is_file(), f"{plat.name} missing source {src}")

        self.assertTrue((native_dir / "macos" / "audio_helper_macos.c").is_file())
        self.assertTrue((native_dir / "linux" / "audio_helper_linux_wine.c").is_file())
        self.assertTrue((native_dir / "linux" / "dopamine_air.spec").is_file())

        # Dedicated per-OS Rust launcher crates live under launcher/
        launcher_dir = ROOT / "launcher"
        self.assertTrue((launcher_dir / "Cargo.toml").is_file())
        self.assertTrue((launcher_dir / "core" / "src" / "lib.rs").is_file())
        for os_name in ("linux", "macos", "windows"):
            self.assertTrue((launcher_dir / os_name / "Cargo.toml").is_file())
            self.assertTrue((launcher_dir / os_name / "src" / "main.rs").is_file())
            plat = platforms.get_platform({"linux": "Linux", "macos": "Darwin", "windows": "Windows"}[os_name], "x86_64")
            self.assertEqual(plat.launcher_crate_name, f"dopamine-studio-{os_name}")
        for inst_name in ("installer-linux", "installer-windows"):
            self.assertTrue((launcher_dir / inst_name / "Cargo.toml").is_file())
            self.assertTrue((launcher_dir / inst_name / "build.rs").is_file())
            self.assertTrue((launcher_dir / inst_name / "src" / "main.rs").is_file())

        # Standalone cross-platform updater crate and per-OS dependency backends
        updater_dir = launcher_dir / "updater"
        for rel in (
            "Cargo.toml",
            "src/main.rs",
            "src/source.rs",
            "src/build.rs",
            "src/deps/mod.rs",
            "src/deps/linux.rs",
            "src/deps/macos.rs",
            "src/deps/windows.rs",
        ):
            self.assertTrue((updater_dir / rel).is_file(), f"missing updater file {rel}")

        self.assertEqual(platforms.get_platform("Linux", "x86_64").updater_asset_name, "DopamineBH-Updater-linux-x86_64")
        self.assertEqual(platforms.get_platform("Darwin", "arm64").updater_asset_name, "DopamineBH-Updater-macos-arm64")
        self.assertEqual(platforms.get_platform("Darwin", "x86_64").updater_asset_name, "DopamineBH-Updater-macos-x86_64")
        self.assertEqual(platforms.get_platform("Windows", "AMD64").updater_asset_name, "DopamineBH-Updater-windows-x64.exe")

        rel_ci = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        for expected in (
            "runs-on: ubuntu-24.04",
            "DopamineBH-Updater-windows-x64.exe",
            "DopamineBH-Updater-linux-x86_64",
            "DopamineBH-Updater-macos-arm64",
            "sha256sum DopamineBH-Setup-* DopamineBH-Updater-* > SHA256SUMS.txt",
        ):
            self.assertIn(expected, rel_ci)

        # Ensure OS-specific conditionals stay out of native/common/dopamine_ane.c
        common_ane = (native_dir / "common" / "dopamine_ane.c").read_text(encoding="utf-8")
        self.assertNotIn("__APPLE__", common_ane)
        self.assertNotIn("__linux__", common_ane)
        self.assertNotIn("_WIN32", common_ane)

        common_perf = (native_dir / "common" / "dopamine_perf.c").read_text(encoding="utf-8")
        self.assertNotIn("__APPLE__", common_perf)

        common_discord = (native_dir / "common" / "dopamine_discord.c").read_text(encoding="utf-8")
        self.assertNotIn("__APPLE__", common_discord)
        self.assertNotIn("__linux__", common_discord)
        self.assertNotIn("_WIN32", common_discord)

        # Verify bh-client ported runtime modules and hook sites are wired
        bh_root = ROOT / "engine" / "official" / "runtime"
        for rel in (
            "bh/platform/DummyDrift.hx",
            "bh/platform/DummyRecovery.hx",
            "bh/platform/TrainingMenu.hx",
            "bh/platform/InputDisplay.hx",
            "bh/platform/PadDisplay.hx",
            "bh/platform/PadLooks.hx",
            "bh/platform/RankedPreview.hx",
            "bh/platform/RankedPanel.hx",
            "bh/platform/RankedStats.hx",
            "bh/platform/RankedLine.hx",
            "bh/mods/discordpresence/DiscordPresenceMod.hx",
            "port/runtime/NcPresence.hx",
        ):
            self.assertTrue((bh_root / rel).is_file(), f"missing feature module {rel}")

    def test_macos_backend_steam_and_flags(self) -> None:
        mac = platforms.get_platform("Darwin", "arm64")
        self.assertEqual(mac.default_renderer, "metal")
        self.assertEqual(mac.default_audio_mode, "async-helper")
        self.assertIn("dopamine_metal", mac.hxml_extra_defines())
        self.assertTrue(any(p.name == "metal_driver.m" for p in mac.native_c_sources(ROOT / "native")))
        self.assertIn("-arch", mac.link_prefix_flags())
        self.assertIn("Metal", mac.link_flags(Path("/tmp/out")))
        self.assertIn("QuartzCore", mac.link_flags(Path("/tmp/out")))
        self.assertIn("OpenGL", mac.link_flags(Path("/tmp/out")))

        mac_intel = platforms.get_platform("Darwin", "x86_64")
        self.assertEqual(mac_intel.default_renderer, "opengl")

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            info = paths.InstallInfo(
                root_dir=d, resources_dir=d, swf_path=d / "BrawlhallaAir.swf",
                swf_sha256="0" * 64, swf_size=100, game_version="11.01.17529",
                platform_kind="macos-app", has_steam_air=True, has_sound_engine=True,
            )
            env_online = dopamine.build_launch_env(
                info, d / "storage", d / "client",
                dict(dopamine.DEFAULT_CONFIG, offlineMode=False, renderer="metal", macos={"metalHud": True}),
                offline=False, seconds=None, shots=None, log_file=d / "boot.txt", plat=mac,
            )
            self.assertEqual(env_online.get("SteamAppId"), "202149")
            self.assertEqual(env_online.get("SteamGameId"), "202149")
            self.assertEqual(env_online.get("DOPAMINE_RENDERER"), "metal")
            self.assertEqual(env_online.get("MTL_HUD_ENABLED"), "1")
            self.assertIn(str(d / "client"), env_online.get("DYLD_FALLBACK_LIBRARY_PATH", ""))

            env_offline = dopamine.build_launch_env(
                info, d / "storage", d / "client", dict(dopamine.DEFAULT_CONFIG, offlineMode=False),
                offline=True, seconds=None, shots=None, log_file=d / "boot.txt", plat=mac,
            )
            self.assertEqual(env_offline.get("BH_PORT_OFFLINE"), "1")

        ane_mac = (ROOT / "native" / "macos" / "ane_macos.c").read_text(encoding="utf-8")
        self.assertIn("SteamAPI_GetHSteamUser", ane_mac)
        self.assertIn("SteamAPI_SteamApps_v008", ane_mac)

    def test_linux_and_windows_backends(self) -> None:
        lin = platforms.get_platform("Linux", "x86_64")
        self.assertEqual(lin.default_renderer, "opengl")
        self.assertEqual(lin.default_audio_mode, "async-helper")
        self.assertNotIn("dopamine_metal", lin.hxml_extra_defines())
        self.assertFalse(any(p.name == "metal_driver.m" for p in lin.native_c_sources(ROOT / "native")))
        self.assertIn("-Wl,--export-dynamic", lin.link_flags(Path("/tmp/out")))
        self.assertIn("-lGL", lin.link_flags(Path("/tmp/out")))
        self.assertTrue(any("com.valvesoftware.Steam" in str(p) for p in lin.steam_roots()))

        win = platforms.get_platform("Windows", "AMD64")
        self.assertEqual(win.default_renderer, "dx11")
        self.assertEqual(win.default_audio_mode, "native")
        self.assertNotIn("dopamine_metal", win.hxml_extra_defines())
        self.assertEqual(win.client_binary_name, "DopamineBH.exe")
        self.assertEqual(win.launcher_binary_name, "dopamine-studio-windows.exe")
        self.assertEqual(win.heaps_driver, "dx")

        # Verify Linux & Windows OS-exclusive settings flow into launch env
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            info = paths.InstallInfo(
                root_dir=d, resources_dir=d, swf_path=d / "BrawlhallaAir.swf",
                swf_sha256="0" * 64, swf_size=100, game_version="11.01.17529",
                platform_kind="linux-steam", has_steam_air=True, has_sound_engine=True,
            )
            lin_cfg = dict(
                dopamine.DEFAULT_CONFIG,
                precisionPacer=False,
                pcoreQos=False,
                linux={
                    "sdlVideoDriver": "x11",
                    "gamemode": False,
                    "wineBinary": "/opt/wine/bin/wine",
                    "winePrefix": "/tmp/custom-prefix",
                },
            )
            lin_env = dopamine.build_launch_env(
                info, d / "storage", d / "client", lin_cfg,
                offline=True, seconds=None, shots=None, log_file=d / "boot.txt", plat=lin,
            )
            self.assertEqual(lin_env.get("SDL_VIDEODRIVER"), "x11")
            self.assertEqual(lin_env.get("DOPAMINE_WINE"), "/opt/wine/bin/wine")
            self.assertEqual(lin_env.get("DOPAMINE_WINEPREFIX"), "/tmp/custom-prefix")
            self.assertEqual(lin_env.get("DOPAMINE_PACING"), "off")
            self.assertEqual(lin_env.get("DOPAMINE_REALTIME_QOS"), "0")
            self.assertEqual(lin_env.get("DOPAMINE_OFFLINE"), "1")

            lin_online = dopamine.build_launch_env(
                info, d / "storage", d / "client", dict(dopamine.DEFAULT_CONFIG, offlineMode=False),
                offline=False, seconds=None, shots=None, log_file=d / "boot.txt", plat=lin,
            )
            self.assertEqual(lin_online.get("SteamAppId"), "291550")
            self.assertEqual(lin_online.get("SteamGameId"), "291550")
            self.assertEqual(lin_online.get("DOPAMINE_ONLINE_MODE"), "official")
            self.assertEqual(lin_online.get("DOPAMINE_STEAM_P2P"), "1")
            self.assertNotIn("DOPAMINE_OFFLINE", lin_online)

            lin_p2p = dopamine.build_launch_env(
                info, d / "storage", d / "client", dict(dopamine.DEFAULT_CONFIG, onlineMode="p2p"),
                offline=False, seconds=None, shots=None, log_file=d / "boot.txt", plat=lin,
            )
            self.assertEqual(lin_p2p.get("DOPAMINE_ONLINE_MODE"), "p2p")
            self.assertEqual(lin_p2p.get("DOPAMINE_OFFLINE"), "1")
            self.assertEqual(lin_p2p.get("BH_PORT_OFFLINE"), "1")
            self.assertEqual(lin_p2p.get("DOPAMINE_STEAM_P2P"), "1")
            self.assertEqual(lin_p2p.get("SteamAppId"), "291550")

            win_cfg = dict(dopamine.DEFAULT_CONFIG, windows={"gcThreadPriority": "above-normal"})
            win_env = dopamine.build_launch_env(
                info, d / "storage", d / "client", win_cfg,
                offline=True, seconds=None, shots=None, log_file=d / "boot.txt", plat=win,
            )
            self.assertEqual(win_env.get("HL_GC_THREAD_PRIORITY"), "1")
            self.assertIn(str(d / "client"), win_env.get("PATH", ""))

            win_online = dopamine.build_launch_env(
                info, d / "storage", d / "client", dict(dopamine.DEFAULT_CONFIG, offlineMode=False),
                offline=False, seconds=None, shots=None, log_file=d / "boot.txt", plat=win,
            )
            self.assertEqual(win_online.get("SteamAppId"), "291550")
            self.assertEqual(win_online.get("SteamGameId"), "291550")
            self.assertNotIn("DOPAMINE_OFFLINE", win_online)

            win_link = win.link_flags(d / "client")
            self.assertIn("-ld3d11", win_link)
            self.assertIn("-ldxgi", win_link)
            self.assertIn("-ld3dcompiler", win_link)
            self.assertIn("-lsynchronization", win_link)
            self.assertIn("-municode", win.link_prefix_flags())
            self.assertEqual(win.hxml_driver_haxelib(), "hldx")
            drv_names = [p.name for p, _, _ in win.hashlink_driver_sources(Path("/tmp/hl"))]
            self.assertEqual(drv_names, ["directx.cpp", "gamecontroller.c", "window.c"])


class TestToolchainDoctor(unittest.TestCase):
    def test_doctor_shape(self) -> None:
        doc = toolchain.doctor()
        for key in ("os", "arch", "haxe", "java", "ffdec", "clang"):
            self.assertIn(key, doc)

    def test_ffdec_version_pinned(self) -> None:
        self.assertEqual(toolchain.FFDEC_VERSION, "26.2.1")

    def test_hashlink_native_builder_symbol_and_sdl2_flags(self) -> None:
        self.assertTrue(callable(hashlink_patch.build_native_hl_static))
        plat = platforms.current()
        if plat.heaps_driver == "sdl":
            flags = hashlink_patch._sdl2_cflags()
            self.assertTrue(any(f.startswith("-I") for f in flags))
        else:
            drv = plat.hashlink_driver_sources(Path("/tmp/hl"))
            names = [p.name for p, _, _ in drv]
            self.assertIn("directx.cpp", names)
            self.assertIn("window.c", names)
            self.assertIn("gamecontroller.c", names)
            self.assertEqual(plat.hxml_driver_haxelib(), "hldx")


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

        import subprocess

        heaps_src = ROOT / "engine" / "port" / "engine-heaps" / "src"
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            # 1) Test real AgalHxsl compilation to both GLSL (OpenGL) and HLSL (DX11/DX12)
            agal_test = d / "AgalFlipYTest.hx"
            agal_test.write_text(
                """
import port.engine.agal.AgalHxsl;
import port.engine.agal.AgalProgram;

class AgalFlipYTest {
    static var VERTEX = "a001000000a1001800000000000f03000000e400000000010000e4010000000000000001000f04010000e4000000000000000000000000";
    static var FRAGMENT = "a001000000a1012800000000000f03010000e4040000000000000005000010";
    static function main() {
        var v = new AgalProgram(haxe.io.Bytes.ofHex(VERTEX));
        var f = new AgalProgram(haxe.io.Bytes.ofHex(FRAGMENT));
        var shared = AgalHxsl.build(v, f, ["float2", "float2"]);
        var hasFlip = false;
        for (vr in shared.data.vars) {
            if (vr.name == "flipY" && vr.kind == hxsl.Ast.VarKind.Param && vr.type == hxsl.Ast.Type.TFloat) {
                hasFlip = true;
            }
        }
        if (!hasFlip) throw "flipY float Param missing";

        var cache = @:privateAccess new hxsl.Cache();
        var linkShader = cache.getLinkShader([hxsl.Output.Value("output.color")]);
        var linked = new hxsl.Linker(Default).link([@:privateAccess linkShader.shader.data, shared.data]);
        var split = new hxsl.Splitter().split(linked, false);
        var g = new hxsl.GlslOut();
        g.version = 330;
        var glsl = g.run(split[0]);
        var hlsl = new hxsl.HlslOut().run(split[0]);
        if (glsl.indexOf("flipY") < 0) throw "GLSL missing flipY: " + glsl;
        if (hlsl.indexOf("flipY") < 0) throw "HLSL missing flipY: " + hlsl;

        var vflat = new hxsl.Flatten().flatten(split[0], Vertex);
        var fflat = new hxsl.Flatten().flatten(split[1], Fragment);
        var varyings = new Map<String, Int>();
        var mslV = new hxsl.MslOut(varyings).run(vflat);
        var mslF = new hxsl.MslOut(varyings).run(fflat);
        if (mslV.indexOf("vertex s_out vertex_main(") < 0) throw "MSL vertex missing entry: " + mslV;
        if (mslV.indexOf("[[attribute(0)]]") < 0) throw "MSL vertex missing attribute(0): " + mslV;
        if (mslV.indexOf("[[buffer(9)]]") < 0) throw "MSL vertex missing buffer(9): " + mslV;
        if (mslV.indexOf("struct _Locals {") < 0 || mslV.indexOf("float4 _position;") < 0) throw "MSL vertex missing _Locals _position: " + mslV;
        if (mslF.indexOf("fragment s_out fragment_main(") < 0) throw "MSL fragment missing entry: " + mslF;
        if (mslF.indexOf("[[texture(0)]]") < 0 || mslF.indexOf(".sample(") < 0) throw "MSL fragment missing texture sample: " + mslF;
        if (mslF.indexOf("struct _Locals {") < 0 || (mslF.indexOf("float4 color2;") < 0 && mslF.indexOf("float4 _color;") < 0)) throw "MSL fragment missing _Locals: " + mslF;

        // Regression test: hoisted TBlock-in-value helper (_val0) must share locals via thread _Locals &_l
        var locA : hxsl.Ast.TVar = { id: 9001, name: "acc", type: TFloat, kind: Local };
        var locB : hxsl.Ast.TVar = { id: 9002, name: "tmp", type: TFloat, kind: Local };
        var outC : hxsl.Ast.TVar = { id: 9003, name: "OUTPUT0", type: TVec(4, VFloat), kind: Output };
        var p : hxsl.Ast.Position = null;
        var valBlock : hxsl.Ast.TExpr = {
            e: TBlock([
                { e: TVarDecl(locB, { e: TBinop(OpAdd, { e: TVar(locA), t: TFloat, p: p }, { e: TConst(CFloat(1.0)), t: TFloat, p: p }), t: TFloat, p: p }), t: TVoid, p: p },
                { e: TVar(locB), t: TFloat, p: p }
            ]),
            t: TFloat,
            p: p
        };
        var helperShader : hxsl.Ast.ShaderData = {
            name: "HelperTest",
            vars: [outC, locA],
            funs: [{
                kind: Fragment,
                ref: { id: 9004, name: "fragment", type: TFun([]), kind: Function },
                args: [],
                ret: TVoid,
                expr: {
                    e: TBlock([
                        { e: TBinop(OpAssign, { e: TVar(locA), t: TFloat, p: p }, { e: TConst(CFloat(2.0)), t: TFloat, p: p }), t: TFloat, p: p },
                        { e: TBinop(OpAssign, { e: TVar(outC), t: TVec(4, VFloat), p: p }, { e: TCall({ e: TGlobal(Vec4), t: TFun([]), p: p }, [valBlock, { e: TConst(CFloat(0.0)), t: TFloat, p: p }, { e: TConst(CFloat(0.0)), t: TFloat, p: p }, { e: TConst(CFloat(1.0)), t: TFloat, p: p }]), t: TVec(4, VFloat), p: p }), t: TVec(4, VFloat), p: p }
                    ]),
                    t: TVoid,
                    p: p
                }
            }]
        };
        var mslH = new hxsl.MslOut().run(helperShader);
        if (mslH.indexOf("struct _Locals {") < 0) throw "MSL helper shader missing struct _Locals: " + mslH;
        if (mslH.indexOf("thread _Locals &_l") < 0) throw "MSL helper missing thread _Locals &_l param: " + mslH;
        if (mslH.indexOf("_l.tmp = _l.acc + 1.0f;") < 0) throw "MSL helper not referencing _l locals: " + mslH;
        if (mslH.indexOf("_val0(_in, _out, _l)") < 0) throw "MSL helper call missing _l arg: " + mslH;
    }
}
""",
                encoding="utf-8",
            )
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
                (d / "Single.hx").write_text("typedef Single = Float;\n", encoding="utf-8")
                for rel, src in [
                    ("flash/display/Loader.hx", "package flash.display; class Loader extends DisplayObjectContainer { public var contentLoaderInfo:LoaderInfo; public function new() super(); }\n"),
                    ("flash/display/BitmapData.hx", "package flash.display; class BitmapData implements IBitmapDrawable { public var width:Int; public var height:Int; public var __gpu:Dynamic; public function new(w:Int = 0, h:Int = 0, t:Bool = true, c:UInt = 0) { width = w; height = h; } public function dispose():Void {} public function clone():BitmapData return this; }\n"),
                    ("port/runtime/Twips.hx", "package port.runtime; class Twips { public static function snap(r:flash.geom.Rectangle):flash.geom.Rectangle return r; }\n"),
                    ("port/runtime/swf/SwfSymbols.hx", "package port.runtime.swf; class SwfSymbols { public static function resolve(d:Dynamic, n:String):Dynamic return null; public static function has(d:Dynamic, n:String):Bool return false; }\n"),
                    ("port/runtime/AS3Vector.hx", "package port.runtime; class AS3Vector { public var length:Int = 0; public function getNumber(i:Int):Float return 0; public function getInt(i:Int):Int return 0; public function get(i:Int):Dynamic return null; }\n"),
                    ("port/engine/NativeIntMap.hx", "package port.engine; typedef NativeIntMap<T> = Map<Int, T>;\n"),
                ]:
                    p = d / rel
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text(src, encoding="utf-8")
                gfx_test = d / "GraphicsReadDataTest.hx"
                gfx_test.write_text(
                    """
import flash.display.GraphicsEndFill;
import flash.display.GraphicsGradientFill;
import flash.display.GraphicsPath;
import flash.display.GraphicsSolidFill;
import flash.display.GraphicsStroke;
import flash.display.Shape;
import flash.display.Sprite;
import flash.geom.Matrix;

class GraphicsReadDataTest {
    static function main() {
        var root = new Sprite();
        root.visible = false; // queried root must still be read

        var stroked = new Shape();
        stroked.graphics.lineStyle(2.0, 0x112233, 1.0);
        stroked.graphics.moveTo(0, 0);
        stroked.graphics.lineTo(10, 10);
        root.addChild(stroked);

        var hidden = new Shape();
        hidden.visible = false;
        hidden.graphics.beginFill(0xABCDEF, 1.0);
        hidden.graphics.drawRect(0, 0, 5, 5);
        hidden.graphics.endFill();
        root.addChild(hidden);

        var maskShape = new Shape();
        maskShape.graphics.beginFill(0x999999, 1.0);
        maskShape.graphics.drawRect(0, 0, 5, 5);
        maskShape.graphics.endFill();
        root.addChild(maskShape);

        var filled = new Shape();
        filled.mask = maskShape;
        filled.graphics.beginFill(0x445566, 1.0);
        filled.graphics.drawRect(1, 2, 10, 20);
        filled.graphics.endFill();
        root.addChild(filled);

        var gradChild = new Shape();
        gradChild.x = 12;
        gradChild.y = 34;
        gradChild.graphics.beginGradientFill(flash.display.GradientType.LINEAR, [0x111111, 0x222222], [1.0, 1.0], [0, 255], null);
        gradChild.graphics.drawRect(0, 0, 8, 8);
        gradChild.graphics.endFill();
        root.addChild(gradChild);

        var data = root.graphics.readGraphicsData(true);
        // Expected 3 items (stroke) + 3 items (solid fill) + 3 items (gradient fill) = 9
        if (data.length != 9) throw "expected 9 items, got " + data.length;
        if (!Std.isOfType(data[0], GraphicsStroke) || (cast data[0] : GraphicsStroke).fill == null) throw "item 0 should be active stroke";
        if (!Std.isOfType(data[1], GraphicsPath)) throw "item 1 should be stroke path";
        if (!Std.isOfType(data[2], GraphicsStroke) || (cast data[2] : GraphicsStroke).fill != null) throw "item 2 should be closing empty stroke";
        if (!Std.isOfType(data[3], GraphicsSolidFill) || (cast data[3] : GraphicsSolidFill).color != 0x445566) throw "item 3 should be solid fill on stride-3 alignment";
        if (!Std.isOfType(data[4], GraphicsPath)) throw "item 4 should be fill path";
        if (!Std.isOfType(data[5], GraphicsEndFill)) throw "item 5 should be endFill";
        if (!Std.isOfType(data[6], GraphicsGradientFill)) throw "item 6 should be gradient fill on stride-3 alignment";
        var gm = (cast data[6] : GraphicsGradientFill).matrix;
        if (gm == null || Math.abs(gm.tx - 12) > 1e-6 || Math.abs(gm.ty - 34) > 1e-6) throw "gradient fill lost parent transform";

        // Perform stride-3 color swap like GraphicsRender.CreateSrcBitmap and replay via drawGraphicsData
        var count = Std.int(data.length / 3);
        for (i in 0...count) {
            var item = data[i * 3];
            if (Std.isOfType(item, GraphicsSolidFill)) {
                (cast item : GraphicsSolidFill).color = 0xFF00AA;
            }
        }
        var out = new Sprite();
        out.graphics.drawGraphicsData(data);
        if (out.graphics.strokes.length != 1) throw "stroke leaked into subsequent fills: strokes=" + out.graphics.strokes.length;
        if (out.graphics.fills.length != 2) throw "expected 2 fills, got " + out.graphics.fills.length;
        if (out.graphics.fills[0].paint.color != 0xFF00AA) throw "solid fill color swap missed";
    }
}
""",
                    encoding="utf-8",
                )
                r2 = subprocess.run(
                    [
                        str(haxe),
                        "-cp", str(format_lib),
                        "-cp", str(heaps_lib),
                        "-cp", str(ROOT / "engine" / "port" / "runtime" / "haxe"),
                        "-cp", str(stubs_dir),
                        "-cp", str(heaps_src),
                        "-cp", str(d),
                        "--macro", "allowPackage('flash')",
                        "-main", "GraphicsReadDataTest",
                        "--interp",
                    ],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(r2.returncode, 0, f"GraphicsReadDataTest failed:\nSTDOUT:\n{r2.stdout}\nSTDERR:\n{r2.stderr}")


class TestSteamAttest(unittest.TestCase):
    def test_pe_stack_manifest_extract_rewrite_and_userdata(self) -> None:
        import hashlib
        import struct
        from pipeline import steam_attest

        files = [
            "Brawlhalla.exe",
            "BrawlhallaAir.swf",
            r"META-INF\AIR\extensions\SteamAir\META-INF\ANE\Windows-x86-64\SteamAir.dll",
        ]
        raw = bytearray()
        for f in files:
            enc = bytes(c ^ steam_attest.XOR_KEY for c in f.encode("ascii"))
            raw += b"\x01" + struct.pack(">H", len(enc)) + enc
        raw += b"\x00"
        while len(raw) % 4 != 0:
            raw += b"\x00"

        # Encode as MSVC x86-64 `mov dword ptr [rsp+disp8], imm32` instructions inside a fake PE.
        pe = bytearray(b"MZ" + b"\x00" * 62)
        for idx in range(0, len(raw), 4):
            pe += bytes([0xC7, 0x44, 0x24, (0x40 + idx) & 0xFF]) + raw[idx:idx + 4]

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            dll = d / "SteamAir.dll"
            dll.write_bytes(bytes(pe))
            got = steam_attest.extract_manifest(dll)
            expected = [f.replace("\\", "/") for f in files]
            self.assertEqual(got, expected)

            # Verify repo C manifest parses both macOS (7) and Windows/Linux (9) tables.
            self.assertEqual(len(steam_attest.parse_c_manifest(kind="macos")), 7)
            self.assertEqual(len(steam_attest.parse_c_manifest(kind="windows")), 9)

            # Verify rewrite_c_manifest(kind="windows") preserves DS_FILES intact.
            c_copy = d / "dopamine_steam.c"
            c_copy.write_text(steam_attest.C_MANIFEST.read_text(encoding="utf-8"), encoding="utf-8")
            steam_attest.rewrite_c_manifest(expected, c_path=c_copy, kind="windows")
            self.assertEqual(steam_attest.parse_c_manifest(c_path=c_copy, kind="windows"), expected)
            self.assertEqual(len(steam_attest.parse_c_manifest(c_path=c_copy, kind="macos")), 7)
            self.assertIn("#define DS_WIN_FILE_COUNT 3", c_copy.read_text(encoding="utf-8"))

            # Verify Windows/Linux 'eW' userdata framing + word-reversed SHA-256 + MAC suffix.
            for rel in expected:
                p = d / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(rel.encode("utf-8"))
            ud = steam_attest.build_userdata(d, expected, kind="windows", mac="08bfb81498e1")
            self.assertEqual(ud[:2], b"eW")
            self.assertEqual(len(ud), 2 + 3 * 33 + 1 + 2 + 12)
            self.assertEqual(ud[2], 0x01)
            h0 = hashlib.sha256(expected[0].encode("utf-8")).digest()
            rev0 = b"".join(h0[i:i + 4][::-1] for i in range(0, 32, 4))
            self.assertEqual(ud[3:35], rev0)
            self.assertEqual(ud[-15:], b"\x00\x00\x0c08bfb81498e1")

    def test_windows_pe_export_parser_and_symlink_fallback(self) -> None:
        import struct
        from pipeline import build_client, steam_attest

        # Build a minimal valid PE32+ image with 1 section (.edata) exporting two Steam symbols.
        names = [b"SteamAPI_InitFlat\x00", b"SteamAPI_Shutdown\x00"]
        sec_rva = 0x1000
        sec_raw = 0x200
        edata = bytearray(0x200)
        # IMAGE_EXPORT_DIRECTORY (40 bytes at offset 0): NumberOfNames (+24), AddressOfNames (+32)
        struct.pack_into("<I", edata, 24, len(names))
        struct.pack_into("<I", edata, 32, sec_rva + 0x40)
        str_off = 0x60
        for idx, nm in enumerate(names):
            struct.pack_into("<I", edata, 0x40 + idx * 4, sec_rva + str_off)
            edata[str_off:str_off + len(nm)] = nm
            str_off += len(nm)

        pe = bytearray(sec_raw + len(edata))
        pe[0:2] = b"MZ"
        pe_off = 0x80
        struct.pack_into("<I", pe, 0x3C, pe_off)
        pe[pe_off:pe_off + 4] = b"PE\x00\x00"
        # COFF header: Machine=AMD64, NumberOfSections=1, SizeOfOptionalHeader=0xF0
        struct.pack_into("<HH", pe, pe_off + 4, 0x8664, 1)
        struct.pack_into("<H", pe, pe_off + 20, 0xF0)
        opt_off = pe_off + 24
        struct.pack_into("<H", pe, opt_off, 0x20B)  # PE32+
        struct.pack_into("<II", pe, opt_off + 112, sec_rva, len(edata))  # Export Directory RVA/Size
        sec_off = opt_off + 0xF0
        pe[sec_off:sec_off + 6] = b".edata"
        struct.pack_into("<IIII", pe, sec_off + 8, len(edata), sec_rva, len(edata), sec_raw)
        pe[sec_raw:sec_raw + len(edata)] = edata

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            fake_dll = d / "steam_api64.dll"
            fake_dll.write_bytes(bytes(pe))
            exports = steam_attest._pe_exports(fake_dll)
            self.assertIn("SteamAPI_InitFlat", exports)
            self.assertIn("SteamAPI_Shutdown", exports)

            # Verify _symlink_force works cleanly without admin/Developer Mode (junction or symlink).
            src_dir = d / "src_dir"
            src_dir.mkdir()
            (src_dir / "probe.txt").write_text("ok", encoding="utf-8")
            dst_link = d / "link_dir"
            build_client._symlink_force(dst_link, src_dir)
            self.assertEqual((dst_link / "probe.txt").read_text(encoding="utf-8"), "ok")
            # Re-linking over an existing junction/symlink must not delete src_dir contents.
            build_client._symlink_force(dst_link, src_dir)
            self.assertEqual((src_dir / "probe.txt").read_text(encoding="utf-8"), "ok")


class TestWindowsInstaller(unittest.TestCase):
    def test_collect_payload_and_pack_dbh1_roundtrip(self) -> None:
        import gzip
        import struct
        from pipeline import installer_windows

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            fake_studio = d / "dopamine-studio-windows.exe"
            fake_studio.write_bytes(b"MZ_FAKE_STUDIO")

            files = installer_windows.collect_payload_files(ROOT, fake_studio)
            rels = {rel for rel, _ in files}
            self.assertIn("dopamine-studio-windows.exe", rels)
            self.assertIn("dopamine.py", rels)
            self.assertIn("pipeline/build_client.py", rels)
            self.assertIn("pipeline/platforms/windows.py", rels)
            self.assertIn("native/common/dopamine_ane.c", rels)
            self.assertTrue(any(r.startswith("engine/") for r in rels))
            # No compiled caches or proprietary assets may be bundled.
            for rel in rels:
                self.assertNotIn("__pycache__", rel)
                if rel != "dopamine-studio-windows.exe":
                    self.assertNotIn(Path(rel).suffix.lower(), installer_windows.FORBIDDEN_EXTENSIONS)

            out_gz = d / "payload.dbh1.gz"
            stats = installer_windows.pack_dbh1_bundle(files[:5], out_gz)
            self.assertEqual(stats["file_count"], 5)
            self.assertGreater(stats["compressed_bytes"], 0)

            with gzip.open(out_gz, "rb") as gz:
                self.assertEqual(gz.read(4), b"DBH1")
                (count,) = struct.unpack("<I", gz.read(4))
                self.assertEqual(count, 5)
                decoded = []
                for _ in range(count):
                    (plen,) = struct.unpack("<I", gz.read(4))
                    rel = gz.read(plen).decode("utf-8")
                    (flen,) = struct.unpack("<Q", gz.read(8))
                    data = gz.read(flen)
                    decoded.append((rel, len(data)))
                self.assertEqual(len(decoded), 5)
                self.assertEqual([r for r, _ in decoded], [r for r, _ in files[:5]])

    def test_collect_payload_rejects_proprietary_and_binary_files(self) -> None:
        from pipeline import installer_windows

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "dopamine.py").write_text("# cli\n", encoding="utf-8")
            (root / "pipeline").mkdir()
            (root / "pipeline" / "ok.py").write_text("# ok\n", encoding="utf-8")
            studio = root / "studio.exe"
            studio.write_bytes(b"MZ")

            # Clean tree succeeds.
            ok_files = installer_windows.collect_payload_files(root, studio)
            self.assertEqual([r for r, _ in ok_files], ["dopamine-studio-windows.exe", "dopamine.py", "pipeline/ok.py"])

            # Dropping a proprietary .swf or .dll inside engine/ or pipeline/ must fail loudly.
            for bad_name in ("BrawlhallaAir.swf", "SoundEngineExtension.dll", "Init.bnk", "rogue.exe"):
                bad_path = root / "engine" / bad_name
                bad_path.parent.mkdir(parents=True, exist_ok=True)
                bad_path.write_bytes(b"BAD")
                with self.assertRaises(ValueError):
                    installer_windows.collect_payload_files(root, studio)
                bad_path.unlink()


class TestMacosInstaller(unittest.TestCase):
    def test_collect_payload_and_pack_dbh1_roundtrip(self) -> None:
        import gzip
        import struct
        from pipeline import installer_macos

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            fake_studio = d / "dopamine-studio-macos"
            fake_studio.write_bytes(b"\xcf\xfa\xed\xfeFAKE_STUDIO")

            files = installer_macos.collect_payload_files(ROOT, fake_studio)
            rels = {rel for rel, _ in files}
            self.assertIn("dopamine-studio-macos", rels)
            self.assertIn("dopamine.py", rels)
            self.assertIn("pipeline/build_client.py", rels)
            self.assertIn("pipeline/platforms/macos.py", rels)
            self.assertIn("native/common/dopamine_ane.c", rels)
            self.assertTrue(any(r.startswith("engine/") for r in rels))
            for rel in rels:
                self.assertNotIn("__pycache__", rel)
                self.assertNotIn(".DS_Store", rel)
                self.assertFalse(rel.endswith(".pyc"))
                if rel != "dopamine-studio-macos":
                    self.assertNotIn(Path(rel).suffix.lower(), installer_macos.FORBIDDEN_EXTENSIONS)

            out_gz = d / "payload.dbh1.gz"
            stats = installer_macos.pack_dbh1_bundle(files[:5], out_gz)
            self.assertEqual(stats["file_count"], 5)
            self.assertGreater(stats["compressed_bytes"], 0)

            with gzip.open(out_gz, "rb") as gz:
                self.assertEqual(gz.read(4), b"DBH1")
                (count,) = struct.unpack("<I", gz.read(4))
                self.assertEqual(count, 5)
                decoded = []
                for _ in range(count):
                    (plen,) = struct.unpack("<I", gz.read(4))
                    rel = gz.read(plen).decode("utf-8")
                    (flen,) = struct.unpack("<Q", gz.read(8))
                    data = gz.read(flen)
                    decoded.append((rel, len(data)))
                self.assertEqual(len(decoded), 5)
                self.assertEqual([r for r, _ in decoded], [r for r, _ in files[:5]])

    def test_collect_payload_rejects_proprietary_and_binary_files(self) -> None:
        from pipeline import installer_macos

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "dopamine.py").write_text("# cli\n", encoding="utf-8")
            (root / "pipeline").mkdir()
            (root / "pipeline" / "ok.py").write_text("# ok\n", encoding="utf-8")
            studio = root / "dopamine-studio-macos"
            studio.write_bytes(b"\xcf\xfa\xed\xfe")

            ok_files = installer_macos.collect_payload_files(root, studio)
            self.assertEqual(
                [r for r, _ in ok_files],
                ["dopamine-studio-macos", "dopamine.py", "pipeline/ok.py"],
            )

            for bad_name in (
                "BrawlhallaAir.swf",
                "data.swz",
                "Init.bnk",
                "voice.wem",
                "libsteam_api.dylib",
                "libfoo.so",
                "SoundEngineExtension.dll",
                "libhl.a",
                "obj.o",
                "game.hl",
                "rogue.exe",
                "Setup.dmg",
            ):
                bad_path = root / "engine" / bad_name
                bad_path.parent.mkdir(parents=True, exist_ok=True)
                bad_path.write_bytes(b"BAD")
                with self.assertRaises(ValueError):
                    installer_macos.collect_payload_files(root, studio)
                bad_path.unlink()

            bad_app = root / "engine" / "Sneaky.app"
            bad_app.mkdir(parents=True, exist_ok=True)
            with self.assertRaises(ValueError):
                installer_macos.collect_payload_files(root, studio)

    def test_installer_info_plist_and_app_bundle_staging(self) -> None:
        import os
        import platform
        import plistlib
        from pipeline import installer_macos

        plist_xml = installer_macos.render_installer_info_plist("0.2.0")
        parsed = plistlib.loads(plist_xml.encode("utf-8"))
        self.assertEqual(parsed["CFBundleIdentifier"], "com.dopaminebh.installer")
        self.assertEqual(parsed["CFBundleName"], "Install DopamineBH Studio")
        self.assertEqual(parsed["CFBundleExecutable"], "DopamineBH-Setup-macos")
        self.assertEqual(parsed["CFBundleShortVersionString"], "0.2.0")
        self.assertEqual(parsed["LSMinimumSystemVersion"], "13.0")
        self.assertTrue(parsed["NSHighResolutionCapable"])

        self.assertEqual(installer_macos.default_dmg_name("arm64"), "DopamineBH-Setup-macos-arm64.dmg")
        self.assertEqual(installer_macos.default_dmg_name("x86_64"), "DopamineBH-Setup-macos-x86_64.dmg")

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            fake_installer = d / "DopamineBH-Setup-macos"
            fake_installer.write_bytes(b"#!/bin/sh\nexit 0\n")
            app_dir = installer_macos.create_installer_app_bundle(
                fake_installer,
                d / "Install DopamineBH Studio.app",
                version="0.2.0",
                sign=False,
            )
            plist_path = app_dir / "Contents" / "Info.plist"
            bin_path = app_dir / "Contents" / "MacOS" / "DopamineBH-Setup-macos"
            self.assertTrue(plist_path.is_file())
            self.assertTrue(bin_path.is_file())
            if platform.system() != "Windows":
                self.assertTrue(os.access(bin_path, os.X_OK))
            self.assertEqual(plistlib.loads(plist_path.read_bytes())["CFBundleExecutable"], "DopamineBH-Setup-macos")


class TestLinuxInstaller(unittest.TestCase):
    def test_collect_payload_and_pack_dbh1_roundtrip(self) -> None:
        import gzip
        import struct
        from pipeline import installer_linux

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            fake_studio = d / "dopamine-studio-linux"
            fake_studio.write_bytes(b"\x7fELF_FAKE_STUDIO")

            files = installer_linux.collect_payload_files(ROOT, fake_studio)
            rels = {rel for rel, _ in files}
            self.assertIn("dopamine-studio-linux", rels)
            self.assertIn("dopamine.py", rels)
            self.assertIn("pipeline/build_client.py", rels)
            self.assertIn("pipeline/platforms/linux.py", rels)
            self.assertIn("native/common/dopamine_ane.c", rels)
            self.assertTrue(any(r.startswith("engine/") for r in rels))
            for rel in rels:
                self.assertNotIn("__pycache__", rel)
                if rel != "dopamine-studio-linux":
                    self.assertNotIn(Path(rel).suffix.lower(), installer_linux.FORBIDDEN_EXTENSIONS)

            out_gz = d / "payload-linux.dbh1.gz"
            stats = installer_linux.pack_dbh1_bundle(files[:5], out_gz)
            self.assertEqual(stats["file_count"], 5)
            self.assertGreater(stats["compressed_bytes"], 0)

            with gzip.open(out_gz, "rb") as gz:
                self.assertEqual(gz.read(4), b"DBH1")
                (count,) = struct.unpack("<I", gz.read(4))
                self.assertEqual(count, 5)
                decoded = []
                for _ in range(count):
                    (plen,) = struct.unpack("<I", gz.read(4))
                    rel = gz.read(plen).decode("utf-8")
                    (flen,) = struct.unpack("<Q", gz.read(8))
                    data = gz.read(flen)
                    decoded.append((rel, len(data)))
                self.assertEqual([r for r, _ in decoded], [r for r, _ in files[:5]])

    def test_collect_payload_rejects_proprietary_and_binary_files(self) -> None:
        from pipeline import installer_linux

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "dopamine.py").write_text("# cli\n", encoding="utf-8")
            (root / "pipeline").mkdir()
            (root / "pipeline" / "ok.py").write_text("# ok\n", encoding="utf-8")
            studio = root / "dopamine-studio-linux"
            studio.write_bytes(b"\x7fELF")

            ok_files = installer_linux.collect_payload_files(root, studio)
            self.assertEqual([r for r, _ in ok_files], ["dopamine-studio-linux", "dopamine.py", "pipeline/ok.py"])

            for bad_name in (
                "BrawlhallaAir.swf",
                "Game.swz",
                "Init.bnk",
                "sfx.wem",
                "libAdobeAIR.so",
                "SoundEngineExtension.dll",
                "client.hl",
                "obj.o",
                "libhl.a",
                "rogue.exe",
            ):
                bad_path = root / "engine" / bad_name
                bad_path.parent.mkdir(parents=True, exist_ok=True)
                bad_path.write_bytes(b"BAD")
                with self.assertRaises(ValueError):
                    installer_linux.collect_payload_files(root, studio)
                bad_path.unlink()

class TestModRuntimeHooks(unittest.TestCase):
    def test_mod_manager_and_engine_patch_anchors(self) -> None:
        mod_mgr = ROOT / "engine" / "official" / "runtime" / "port" / "runtime" / "ModManager.hx"
        self.assertTrue(mod_mgr.is_file())
        sys.path.insert(0, str(ROOT / "engine" / "tools"))
        import nc_layer  # type: ignore

        src_roots = [
            ROOT / "engine" / "port" / "engine-heaps" / "src",
            ROOT / "engine" / "port" / "runtime" / "haxe",
            ROOT / "engine" / "port" / "runtime" / "haxe-hl",
        ]
        mod_rels = {
            "port/engine/HeapsMain.hx",
            "port/runtime/services/Files.hx",
            "flash/filesystem/FileStream.hx",
            "flash/display/Loader.hx",
            "flash/media/Sound.hx",
        }
        matched = 0
        for rel, old, new in nc_layer.ENGINE_PATCHES:
            if rel not in mod_rels or "ModManager" not in new:
                continue
            found = next((r / rel for r in src_roots if (r / rel).is_file()), None)
            self.assertIsNotNone(found, f"missing source for engine patch {rel}")
            assert found is not None
            text = found.read_text(encoding="utf-8")
            self.assertEqual(text.count(old), 1, f"anchor mismatch in {rel}: {old.strip()[:60]}")
            matched += 1
        self.assertGreaterEqual(matched, 9)

        swf_syms = (ROOT / "engine" / "port" / "runtime" / "haxe-hl" / "port" / "runtime" / "swf" / "SwfSymbols.hx").read_text(encoding="utf-8")
        swf_lib = (ROOT / "engine" / "port" / "runtime" / "haxe-hl" / "port" / "runtime" / "swf" / "SwfLibrary.hx").read_text(encoding="utf-8")
        self.assertIn("function registerOverlay(", swf_syms)
        self.assertIn("function setSpriteOverride(", swf_lib)


class TestReleaseAutomation(unittest.TestCase):
    def test_single_version_source_and_bump(self) -> None:
        import dopamine  # type: ignore
        from pipeline import installer_macos

        self.assertEqual(installer_macos.APP_VERSION, installer_macos.workspace_version(ROOT))

        with tempfile.TemporaryDirectory() as td:
            cargo = Path(td) / "Cargo.toml"
            cargo.write_text('[workspace.package]\nversion = "0.2.0"\nedition = "2021"\n', encoding="utf-8")
            dopamine._bump_workspace_version(cargo, "v0.5.0")
            self.assertIn('version = "0.5.0"', cargo.read_text(encoding="utf-8"))
            with self.assertRaises(ValueError):
                dopamine._bump_workspace_version(cargo, "not-a-version")


if __name__ == "__main__":
    unittest.main()
