"""Tests for Ranked preview, Profile Analyzer, Crossover Toggle, and Training Settings persistence."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from pipeline.tests import _helpers

ROOT = _helpers.ROOT


class TestRankedPreviewHooks(unittest.TestCase):
    def test_ranked_1v1_preview_hooks_are_wired(self) -> None:
        _helpers.ensure_engine_tools_path()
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
        haxe_bin = _helpers.find_haxe_bin()
        if haxe_bin is None:
            self.skipTest("portable haxe not installed")
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            _helpers.write_files(
                d,
                {
                    "flash/display/Bitmap.hx": "package flash.display; class Bitmap extends DisplayObject { public var bitmapData:BitmapData; public var smoothing:Bool; public function new(?b:BitmapData) { super(); bitmapData = b; } }",
                    "flash/display/BitmapData.hx": "package flash.display; class BitmapData { public var width:Int = 0; public var height:Int = 0; public static function fromFile(p:String):BitmapData return null; }",
                    "flash/display/DisplayObject.hx": "package flash.display; class DisplayObject { public var width:Float = 0; public var height:Float = 0; public function new() {} }",
                    "flash/net/URLRequestHeader.hx": "package flash.net; class URLRequestHeader { public function new(n:String, v:String) {} }",
                    "flash/net/URLRequest.hx": "package flash.net; class URLRequest { public var url:String; public var requestHeaders:Array<URLRequestHeader>; public function new(u:String) { url = u; } }",
                    "flash/net/URLLoader.hx": "package flash.net; class URLLoader { public static var handler:String->{status:Int, body:String}; public var data:Dynamic; var listeners:Map<String, Dynamic->Void> = new Map(); public function new() {} public function addEventListener(t:String, f:Dynamic->Void) { listeners.set(t, f); } public function load(r:URLRequest) { if (handler == null) return; var res = handler(r.url); if (res.status > 0 && listeners.exists('httpStatus')) listeners.get('httpStatus')({status: res.status}); if (res.status >= 200 && res.status < 300) { data = res.body; if (listeners.exists('complete')) listeners.get('complete')({}); } else { if (listeners.exists('ioError')) listeners.get('ioError')({}); } } }",
                    "port/runtime/As3.hx": "package port.runtime; class As3 { public static function toInt(v:Dynamic):Int return Std.int(v); public static function toUInt(v:Dynamic):Int return Std.int(v); public static function index(a:Dynamic, i:Int):Dynamic return a[i]; public static function getTimer():Int return 1000; }",
                    "PlaylistType.hx": "class PlaylistType { public static var PLAYLIST_RANKED1V1:Dynamic = {mPlacementGames: 10}; public static var PLAYLIST_RANKED2V2:Dynamic = {mPlacementGames: 0}; }",
                    "RatingInfo.hx": 'class RatingInfo { public static var TIER_NAMES = ["Unranked","Tin","Bronze","Silver","Gold","Platinum","Diamond"]; public static var STAR_RATING_DIAMOND = 31; public static var STAR_RANKING = [0,200,720]; public static function CalculateStarRating(e:Int):Int return 20; public static function GetTierFromIndex(s:Int):String return s == 31 ? "Diamond" : (s >= 19 && s <= 24 ? "Gold" : (s >= 7 && s <= 12 ? "Bronze" : "Unranked")); public static function GetNotchFromIndex(s:Int):Int return (s - 1) % 6; }',
                    "UIRank.hx": "class UIRank { public static function ShouldHideNotches(s:Int):Bool return s >= 31; }",
                    "GameUtil.hx": "class GameUtil { public static function method_797(p:String, b:Bool):Dynamic return null; }",
                    "HeroType.hx": "class HeroType { public static var gHeroTypesByID:Array<Dynamic> = null; }",
                    "HeroData.hx": "class HeroData { public var var_12109:Int = 0; public function new(id:Int = 0) { var_12109 = id; } }",
                    "UIManager.hx": "class UIManager { public static var var_12452:haxe.ds.StringMap<Dynamic> = null; public static function LoadImage2D(f:String):Dynamic return null; public static function CreateUIObject(a:String, b:String):Dynamic return null; }",
                    "bh/platform/Platform.hx": "package bh.platform; class Platform { public static function log(s:String) {} }",
                    "TestRankedMain.hx": _helpers.load_fixture("TestRankedMain.hx"),
                },
            )
            res = _helpers.run_haxe_interp(haxe_bin, "TestRankedMain", [ROOT / "engine" / "official" / "runtime", d])
            self.assertEqual(res.returncode, 0, f"Haxe test failed:\n{res.stdout}\n{res.stderr}")


class TestProfileAnalyzer(unittest.TestCase):
    def test_profile_analyzer_hooks_and_ffdec_free_anchors(self) -> None:
        _helpers.ensure_engine_tools_path()
        import nc_layer  # type: ignore

        expected = {
            "HubScreenLobby.hx": ("bh.platform.Hooks.dropdownBuilt.fire1(this);", 2),
            "HubScreenFriends.hx": ("bh.platform.Hooks.dropdownBuilt.fire1(this);", 2),
            "HubScreenClan.hx": ("bh.platform.Hooks.dropdownBuilt.fire1(this);", 2),
            "ScreenParty.hx": ("bh.platform.Hooks.dropdownBuilt.fire1(this);", 1),
            "ScreenManager.hx": ("if(bh.platform.Hooks.uiInput.fireUntilHandled1(param1)) return true;", 1),
        }
        for screen_file, (needle, count) in expected.items():
            patches = [(old, new) for rel, old, new in nc_layer.GAME_PATCHES if rel == screen_file and needle in new]
            self.assertEqual(len(patches), count, f"{screen_file} missing expected patch count")
            for old, new in patches:
                self.assertNotIn("var_", old, f"FFDec var_ found in anchor for {screen_file}")
                self.assertNotIn("method_", old, f"FFDec method_ found in anchor for {screen_file}")
                self.assertNotIn("var_", new, f"FFDec var_ found in replacement for {screen_file}")
                self.assertNotIn("method_", new, f"FFDec method_ found in replacement for {screen_file}")

        runtime_dir = ROOT / "engine" / "official" / "runtime" / "bh" / "platform"
        hooks = (runtime_dir / "Hooks.hx").read_text(encoding="utf-8")
        self.assertIn("dropdownBuilt", hooks)
        self.assertIn("uiInput", hooks)
        platform = (runtime_dir / "Platform.hx").read_text(encoding="utf-8")
        self.assertIn("ProfileAnalyzer.init", platform)

        for fname in ("ProfileStats.hx", "ProfilePanel.hx", "ProfileAnalyzer.hx"):
            text = (runtime_dir / fname).read_text(encoding="utf-8")
            self.assertNotIn("var_", text, f"FFDec var_ leaked into {fname}")
            self.assertNotIn("method_", text, f"FFDec method_ leaked into {fname}")

        stats = (runtime_dir / "ProfileStats.hx").read_text(encoding="utf-8")
        self.assertIn("/v1/player/stats?brawlhalla_id=", stats)
        self.assertIn("/v1/player/teams?brawlhalla_id=", stats)
        self.assertIn("/v1/player/guild?brawlhalla_id=", stats)
        self.assertNotIn("BH_API_KEY", stats)
        self.assertNotIn("api_key=", stats)

    def test_profile_stats_parsing_aggregation_glory_and_cache_in_haxe(self) -> None:
        haxe_bin = _helpers.find_haxe_bin()
        if haxe_bin is None:
            self.skipTest("portable haxe not installed")
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            _helpers.write_files(
                d,
                {
                    "flash/display/Bitmap.hx": "package flash.display; class Bitmap extends DisplayObject { public var bitmapData:BitmapData; public var smoothing:Bool; public function new(?b:BitmapData) { super(); bitmapData = b; } }",
                    "flash/display/BitmapData.hx": "package flash.display; class BitmapData { public var width:Int = 0; public var height:Int = 0; public static function fromFile(p:String):BitmapData return null; }",
                    "flash/display/DisplayObject.hx": "package flash.display; class DisplayObject { public var width:Float = 0; public var height:Float = 0; public function new() {} }",
                    "flash/net/URLRequestHeader.hx": "package flash.net; class URLRequestHeader { public function new(n:String, v:String) {} }",
                    "flash/net/URLRequest.hx": "package flash.net; class URLRequest { public var url:String; public var requestHeaders:Array<URLRequestHeader>; public function new(u:String) { url = u; } }",
                    "flash/net/URLLoader.hx": "package flash.net; class URLLoader { public static var handler:String->{status:Int, body:String}; public var data:Dynamic; var listeners:Map<String, Dynamic->Void> = new Map(); public function new() {} public function addEventListener(t:String, f:Dynamic->Void) { listeners.set(t, f); } public function load(r:URLRequest) { if (handler == null) return; var res = handler(r.url); if (res.status > 0 && listeners.exists('httpStatus')) listeners.get('httpStatus')({status: res.status}); if (res.status >= 200 && res.status < 300) { data = res.body; if (listeners.exists('complete')) listeners.get('complete')({}); } else { if (listeners.exists('ioError')) listeners.get('ioError')({}); } } }",
                    "port/runtime/As3.hx": "package port.runtime; class As3 { public static var timerNow:Int = 1000; public static function toInt(v:Dynamic):Int return Std.int(v); public static function toUInt(v:Dynamic):Int return Std.int(v); public static function index(a:Dynamic, i:Int):Dynamic return a[i]; public static function getTimer():Int return timerNow; }",
                    "PlaylistType.hx": "class PlaylistType { public static var PLAYLIST_RANKED1V1:Dynamic = {mPlacementGames: 10}; public static var PLAYLIST_RANKED2V2:Dynamic = {mPlacementGames: 0}; }",
                    "RatingInfo.hx": 'class RatingInfo { public static var TIER_NAMES = ["Unranked","Tin","Bronze","Silver","Gold","Platinum","Diamond"]; public static var STAR_RATING_DIAMOND = 31; public static var STAR_RANKING = [0,200,720]; public static function CalculateStarRating(e:Int):Int return e >= 2000 ? 31 : (e >= 1680 ? 25 : 19); public static function GetTierFromIndex(s:Int):String return s == 31 ? "Diamond" : (s >= 25 ? "Platinum" : (s >= 19 ? "Gold" : "Unranked")); public static function GetNotchFromIndex(s:Int):Int return (s - 1) % 6; }',
                    "UIRank.hx": "class UIRank { public static function ShouldHideNotches(s:Int):Bool return s >= 31; }",
                    "GameUtil.hx": "class GameUtil { public static function method_797(p:String, b:Bool):Dynamic return null; }",
                    "HeroType.hx": 'class HeroType { public static var gHeroTypesByID:Array<Dynamic> = [null, null, null, {mDisplayName:"Bödvar", mPortrait:"a_Portrait_Bodvar", mBaseWeapon1:"Hammer", mBaseWeapon2:"Sword"}, {mDisplayName:"Cassidy", mPortrait:"a_Portrait_Cassidy", mBaseWeapon1:"Pistol", mBaseWeapon2:"Hammer"}]; }',
                    "HeroData.hx": "class HeroData { public var var_12109:Int = 0; public function new(id:Int = 0) { var_12109 = id; } }",
                    "UIManager.hx": "class UIManager { public static var var_12452:haxe.ds.StringMap<Dynamic> = null; public static function LoadImage2D(f:String):Dynamic return null; public static function CreateUIObject(a:String, b:String):Dynamic return null; }",
                    "bh/platform/Platform.hx": "package bh.platform; class Platform { public static function log(s:String) {} }",
                    "TestProfileMain.hx": _helpers.load_fixture("TestProfileMain.hx"),
                },
            )
            res = _helpers.run_haxe_interp(haxe_bin, "TestProfileMain", [ROOT / "engine" / "official" / "runtime", d])
            self.assertEqual(res.returncode, 0, f"Haxe profile test failed:\n{res.stdout}\n{res.stderr}")


class TestCrossoverToggle(unittest.TestCase):
    def test_crossover_toggle_hooks_and_ffdec_free(self) -> None:
        _helpers.ensure_engine_tools_path()
        import nc_layer  # type: ignore

        expected = {
            "ActivePower.hx": 3,
            "PowerType.hx": 1,
            "CombatState.hx": 1,
            "Entity.hx": 1,
        }
        for rel_file, count in expected.items():
            patches = [
                (old, new)
                for rel, old, new in nc_layer.GAME_PATCHES
                if rel == rel_file and "CrossoverToggle" in new
            ]
            self.assertEqual(len(patches), count, f"{rel_file} missing expected CrossoverToggle patch count")
            for old, new in patches:
                for token in ("var_", "method_", "Class_"):
                    self.assertNotIn(token, old, f"FFDec {token} found in anchor for {rel_file}")
                    self.assertNotIn(token, new, f"FFDec {token} found in replacement for {rel_file}")

        runtime_dir = ROOT / "engine" / "official" / "runtime" / "bh" / "platform"
        toggle_src = (runtime_dir / "CrossoverToggle.hx").read_text(encoding="utf-8")
        for token in ("var_", "method_", "Class_"):
            self.assertNotIn(token, toggle_src, f"FFDec {token} leaked into CrossoverToggle.hx")

        platform_src = (runtime_dir / "Platform.hx").read_text(encoding="utf-8")
        self.assertIn("CrossoverToggle.init", platform_src)

        prefs_src = (ROOT / "engine" / "official" / "runtime" / "bh" / "mods" / "discordpresence" / "DiscordPresenceMod.hx").read_text(encoding="utf-8")
        self.assertIn("UI_Dopamine_CrossoverAnims", prefs_src)
        self.assertIn("CrossoverToggle.MODES", prefs_src)

    def test_crossover_toggle_logic_in_haxe(self) -> None:
        haxe_bin = _helpers.find_haxe_bin()
        if haxe_bin is None:
            self.skipTest("portable haxe not installed")
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            _helpers.write_files(
                d,
                {
                    "Entity.hx": """class Entity {
    public static inline var PLAYER:UInt = 1;
    public static inline var LOCAL:UInt = 8;
    public static inline var BOT:UInt = 32;
    public static inline var DUMMY:UInt = 128;
}
""",
                    "port/runtime/As3.hx": """package port.runtime;
class As3 {
    public static function toInt(v:Dynamic):Int return v == null ? 0 : Std.int(v);
    public static function toUInt(v:Dynamic):UInt return cast toInt(v);
    public static function toFloat(v:Dynamic):Float return v == null ? 0.0 : (v : Float);
    public static function toBool(v:Dynamic):Bool return v == true || v == 1;
    public static function coerceString(v:Dynamic):String return v == null ? "" : Std.string(v);
    public static function index(a:Dynamic, i:Int):Dynamic return a[i];
    public static function imapGet(m:Dynamic, k:Dynamic):Dynamic return m != null ? m.get(k) : null;
}
""",
                    "bh/platform/ModSettings.hx": """package bh.platform;
class ModSettings {
    public static var store:Map<String, Dynamic> = new Map();
    public static function value(k:String):Dynamic return store.get(k);
    public static function setValue(k:String, v:Dynamic):Void store.set(k, v);
}
""",
                    "bh/platform/Platform.hx": """package bh.platform;
class Platform {
    public static var logs:Array<String> = [];
    public static function log(s:String):Void logs.push(s);
}
""",
                    "bh/platform/Hook.hx": """package bh.platform;
class Hook {
    var fns:Array<Dynamic> = [];
    public function new(_name:String) {}
    public function add(fn:Dynamic):Void fns.push(fn);
    public function fire1(a:Dynamic):Void for (f in fns) f(a);
}
""",
                    "bh/platform/Hooks.hx": """package bh.platform;
class Hooks {
    public static final matchEnded = new Hook("matchEnded");
}
""",
                    "bh/platform/OnlineTraining.hx": """package bh.platform;
class OnlineTraining {
    public static var active:Bool = false;
    public static var localEnt:Dynamic = null;
    public static function findLocalHuman(_core:Dynamic):Dynamic return localEnt;
}
""",
                    "HeroType.hx": """class HeroType {
    public static var gHeroTypesList:Array<Dynamic> = [];
}
""",
                    "CostumeType.hx": """class CostumeType {
    public static var byName:Map<String, Dynamic> = new Map();
    public static function GetCostumeByName(name:String):Dynamic return byName.get(name);
}
""",
                    "TestCrossoverMain.hx": _helpers.load_fixture("TestCrossoverMain.hx"),
                },
            )
            res = _helpers.run_haxe_interp(
                haxe_bin,
                "TestCrossoverMain",
                [ROOT / "engine" / "official" / "runtime", d],
                allow_flash=False,
            )
            self.assertEqual(res.returncode, 0, f"CrossoverToggle Haxe test failed:\n{res.stdout}\n{res.stderr}")


class TestTrainingSettingsPersistence(unittest.TestCase):
    def test_training_settings_persistence_and_online_isolation_in_haxe(self) -> None:
        haxe_bin = _helpers.find_haxe_bin()
        if haxe_bin is None:
            self.skipTest("portable haxe not installed")

        _helpers.ensure_engine_tools_path()
        import nc_layer  # type: ignore

        stm_patches = [new for rel, _old, new in nc_layer.GAME_PATCHES if rel == "ScreenTrainingMenu.hx"]
        self.assertTrue(any("Hooks.trainingStarting.fire1(this)" in p for p in stm_patches))
        self.assertTrue(any("Hooks.trainingRowChanged.fire2(this,param1)" in p for p in stm_patches))

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            storage_dir = d / "storage"
            storage_dir.mkdir(parents=True, exist_ok=True)
            _helpers.write_files(
                d,
                {
                    "port/runtime/As3.hx": """package port.runtime;
class As3 {
    public static function toInt(v:Dynamic):Int return v == null ? 0 : Std.int(v);
    public static function toUInt(v:Dynamic):UInt return cast toInt(v);
    public static function toFloat(v:Dynamic):Float return v == null ? 0.0 : (v : Float);
    public static function toBool(v:Dynamic):Bool return v == true || v == 1;
    public static function coerceString(v:Dynamic):String return v == null ? "" : Std.string(v);
    public static function index(a:Dynamic, i:Int):Dynamic return a[i];
    public static function imapGet(m:Dynamic, k:Dynamic):Dynamic return m != null ? m.get(k) : null;
    public static function getTimer():Int return 0;
}
""",
                    "bh/platform/Platform.hx": f"""package bh.platform;
class Platform {{
    public static var matchRunning:Bool = false;
    public static var logs:Array<String> = [];
    public static var dataDir:String = "{storage_dir.as_posix()}";
    public static function dataPath(name:String):String return haxe.io.Path.join([dataDir, name]);
    public static function log(s:String):Void logs.push(s);
}}
""",
                    "bh/platform/UiKit.hx": """package bh.platform;
class UiKit {
    public static inline var WHITE:Int = 0xFFFFFF;
    public static inline var BOLD:Int = 1;
    public static function text(_p:Dynamic, _t:String, _x:Float, _y:Float, _s:Float, _c:Int, _f:Int, _w:Float = 0, _c2:Bool = false):Dynamic {
        return {x: 0.0, y: 0.0, width: 10.0, height: 10.0};
    }
}
""",
                    "bh/platform/net/RemoteInput.hx": """package bh.platform.net;
class RemoteInput {
    public static function bitsAt(_s:Dynamic, _t:UInt):UInt return 0;
    public static function feed(_s:Dynamic, _t:UInt, _b:UInt):Void {}
}
""",
                    "bh/platform/net/P2PSession.hx": """package bh.platform.net;
class P2PSession {
    public static var ready:Bool = false;
    public static var onCommand:Dynamic = null;
    public static var onSimCommand:Dynamic = null;
    public static var onBeforeRollback:Dynamic = null;
    public static var onDesync:Dynamic = null;
    public static function isActive():Bool return false;
    public static function scheduleCommand(_c:Dynamic, _cmd:Int, _a1:Int, _a2:Int, _f:Int):Void {}
    public static function onSimStep(_c:Dynamic, _t:UInt):Void {}
    public static function currentFrame(_c:Dynamic):Int return 0;
}
""",
                    "flash/display/Sprite.hx": "package flash.display;\nclass Sprite { public var mouseEnabled:Bool=false; public var mouseChildren:Bool=false; public var parent:Dynamic=null; public var graphics:Dynamic={beginFill:function(_a:Int,_b:Float=1){},drawRect:function(_a:Float,_b:Float,_c:Float,_d:Float){},endFill:function(){}}; public function new(){} }\n",
                    "flash/display/Stage.hx": "package flash.display;\nclass Stage { public var stageWidth:Float=1280; public var stageHeight:Float=720; public function addChild(_c:Dynamic):Void{} }\n",
                    "flash/text/TextField.hx": "package flash.text;\nclass TextField { public var x:Float=0; public var y:Float=0; public var width:Float=10; public var height:Float=10; }\n",
                    "ScreenTrainingMenu.hx": """class ScreenTrainingMenu {
    public static var DAMAGE_MIN:Int = 0;
    public static var DAMAGE_MAX:Int = 700;
    public static var BOT_ATTACK_LABELS:Array<Int> = [10,11,12,13,14,9,3,4,5,6,7,8];
    public static var var_3973:Array<Int> = [0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15];
    public static var BOT_CPU_LABELS:Array<Int> = [9999,0,1,8,2,4,9,10,6,5,8888];
    public static var BOT_JUMP_LABELS:Array<Int> = [9999,0,8,4,8888];
    public static var BOT_DODGE_LABELS:Array<Int> = [9999,1,2,3,11,7,8,8888];
}
""",
                    "Entity.hx": "class Entity { public static inline var BOT:UInt = 2; }\n",
                    "HeroType.hx": "class HeroType { public static var var_10900:Array<Dynamic>=[]; public static var gHeroTypesByID:Array<Dynamic>=[]; public static var var_2206:haxe.ds.IntMap<Dynamic>=new haxe.ds.IntMap(); public static function method_5755(_a:Dynamic,_b:Dynamic):Int return 0; public static function method_2114(_a:Int,_b:Int):Int return _a; }\n",
                    "ColorSchemeType.hx": "class ColorSchemeType { public static var NO_COLOR_SCHEME:Dynamic={mColorSchemeID:0}; public static var gColorSchemeById:Array<Dynamic>=[]; }\n",
                    "Class_709.hx": "class Class_709 { public var var_5222:Dynamic; public function new(){} }\n",
                    "ScreenManager.hx": "class ScreenManager { public static var owner:Dynamic=null; public static var screenTrainingMenu:Dynamic=null; }\n",
                    "TestTrainingSettingsMain.hx": _helpers.load_fixture("TestTrainingSettingsMain.hx"),
                },
            )

            def run_mode(mode: str) -> None:
                res = _helpers.run_haxe_interp(
                    haxe_bin,
                    "TestTrainingSettingsMain",
                    [ROOT / "engine" / "official" / "runtime", d],
                    extra_env={"DOPAMINE_TEST_MODE": mode},
                )
                self.assertEqual(res.returncode, 0, f"TrainingSettings Haxe test ({mode}) failed:\n{res.stdout}\n{res.stderr}")

            settings_file = storage_dir / "bh-mod-settings.json"
            if settings_file.exists():
                settings_file.unlink()
            run_mode("missing")
            run_mode("write")
            self.assertTrue(settings_file.exists())
            run_mode("reload")
            run_mode("verify_guest_untouched")

            settings_file.write_text("{broken json!!!", encoding="utf-8")
            run_mode("corrupt")

            settings_file.write_text(
                json.dumps({
                    "training": {
                        "version": 1,
                        "teamDamage": "not-a-bool",
                        "vanilla": {
                            "Unknown_Future_Row": 42,
                            "Player_ShowDamage": 99,
                            "Bot_Difficulty": -1,
                            "Bot_Constraint": 999,
                            "Bot_SetDamage": 900,
                            "Bot_ReactionJump": "bad",
                            "Bot_ResetMode": True,
                        },
                    }
                }),
                encoding="utf-8",
            )
            run_mode("unknown_and_oob")


if __name__ == "__main__":
    unittest.main()
