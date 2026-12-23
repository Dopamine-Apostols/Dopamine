import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / "engine" / "official" / "runtime"


def find_haxe() -> str | None:
    bundled = ROOT / ".tools" / "haxe" / "haxe"
    if bundled.exists():
        return str(bundled)
    return shutil.which("haxe")


STUBS: dict[str, str] = {
    "port/runtime/As3.hx": """package port.runtime;
class As3 {
    public static var fakeTimer:Int = 1000;
    public static function toInt(v:Dynamic):Int {
        if (v == null) return 0;
        var n = Std.parseFloat(Std.string(v));
        return Math.isNaN(n) ? 0 : Std.int(n);
    }
    public static function index(arr:Dynamic, idx:Int):Dynamic {
        if (arr == null) return null;
        return arr[idx];
    }
    public static function getTimer():Int return fakeTimer;
}
""",
    "bh/platform/Platform.hx": """package bh.platform;
class Platform {
    public static function log(msg:String):Void {}
}
""",
    "flash/display/DisplayObject.hx": """package flash.display;
class DisplayObject {
    public var width:Float = 0;
    public var height:Float = 0;
    public var scaleX:Float = 1;
    public var scaleY:Float = 1;
    public var x:Float = 0;
    public var y:Float = 0;
    public function new() {}
}
""",
    "flash/display/BitmapData.hx": """package flash.display;
class BitmapData {
    public var width:Int;
    public var height:Int;
    public function new(w:Int = 0, h:Int = 0) { width = w; height = h; }
    public static function fromFile(path:String):Null<BitmapData> return null;
}
""",
    "flash/display/Bitmap.hx": """package flash.display;
class Bitmap extends DisplayObject {
    public var bitmapData:Null<BitmapData>;
    public var smoothing:Bool = false;
    public function new(?data:BitmapData) { super(); bitmapData = data; }
}
""",
    "flash/net/URLRequestHeader.hx": """package flash.net;
class URLRequestHeader {
    public var name:String;
    public var value:String;
    public function new(n:String, v:String) { name = n; value = v; }
}
""",
    "flash/net/URLRequest.hx": """package flash.net;
class URLRequest {
    public var url:String;
    public var requestHeaders:Array<URLRequestHeader> = [];
    public function new(u:String) { url = u; }
}
""",
    "flash/net/URLLoader.hx": """package flash.net;
class URLLoader {
    public var data:Dynamic;
    public function new() {}
    public function addEventListener(type:String, fn:Dynamic->Void):Void {}
    public function load(req:URLRequest):Void {}
}
""",
    "HeroType.hx": """class HeroType {
    public static var gHeroTypesByID:Array<Dynamic> = [];
}
""",
    "HeroData.hx": """class HeroData {
    public function new() {}
}
""",
    "PlaylistType.hx": """class PlaylistType {
    public static var PLAYLIST_RANKED1V1:Dynamic = {mPlacementGames: 10};
    public static var PLAYLIST_RANKED2V2:Dynamic = {mPlacementGames: 0};
}
""",
    "RatingInfo.hx": """class RatingInfo {
    public static var STAR_RATING_DIAMOND:Int = 26;
    public static var TIER_NAMES:Array<String> = ["Unranked", "Tin", "Bronze", "Silver", "Gold", "Platinum", "Diamond"];
    public static var STAR_RANKING:Array<Int> = [0, 750, 910, 1130, 1390, 1680, 2000];
    public static function CalculateStarRating(elo:Int):Int return 16;
    public static function GetTierFromIndex(star:Int):String return "Gold";
    public static function GetNotchFromIndex(star:Int):Int return 4;
}
""",
    "UIRank.hx": """class UIRank {
    public static function ShouldHideNotches(star:Int):Bool return star <= 0 || star >= 26;
}
""",
    "UIManager.hx": """class UIManager {
    public static function LoadImage2D(file:String):Null<flash.display.BitmapData> return null;
    public static function CreateUIObject(name:String, swf:String):Dynamic return null;
}
""",
    "GameUtil.hx": """class GameUtil {
    public static function method_797(path:String, cached:Bool):Null<flash.display.Bitmap> return null;
}
""",
}

TEST_MAIN = """import bh.platform.RankedLine;
import bh.platform.RankedStats;

class TestRankedWeapons {
    static function assertEq(actual:Dynamic, expected:Dynamic, label:String):Void {
        if (actual != expected) {
            throw label + ": expected " + Std.string(expected) + " got " + Std.string(actual);
        }
    }

    static function assertNear(actual:Float, expected:Float, label:String):Void {
        if (Math.abs(actual - expected) > 0.01) {
            throw label + ": expected " + expected + " got " + actual;
        }
    }

    static function main():Void {
        // Seed HeroType lookup for Ember (24), Diana (26), Asuri (19).
        var heroes:Array<Dynamic> = [];
        heroes[19] = {mDisplayName: "Asuri", mBaseWeapon1: "Katar", mBaseWeapon2: "Sword"};
        heroes[24] = {mDisplayName: "Ember", mBaseWeapon1: "Bow", mBaseWeapon2: "Katar"};
        heroes[26] = {mDisplayName: "Diana", mBaseWeapon1: "Bow", mBaseWeapon2: "Pistol"};
        HeroType.gHeroTypesByID = heroes;

        var payload:Dynamic = {
            name: "Tester",
            games: 190,
            wins: 110,
            legends: [
                {
                    legend_id: 24,
                    games: 100,
                    wins: 60,
                    damage_weapon_one: 15000,
                    ko_weapon_one: 180,
                    time_held_weapon_one: 1000,
                    damage_weapon_two: 9600,
                    ko_weapon_two: 120,
                    time_held_weapon_two: 800
                },
                {
                    legend_id: 26,
                    games: 50,
                    wins: 30,
                    damage_weapon_one: 7500,
                    ko_weapon_one: 70,
                    time_held_weapon_one: 500,
                    damage_weapon_two: 3000,
                    ko_weapon_two: 30,
                    time_held_weapon_two: 300
                },
                {
                    legend_id: 19,
                    games: 40,
                    wins: 20,
                    damage_weapon_one: 4800,
                    ko_weapon_one: 60,
                    time_held_weapon_one: 400,
                    damage_weapon_two: 2000,
                    ko_weapon_two: 25,
                    time_held_weapon_two: 200
                }
            ]
        };

        // 1. Played legend + profile-wide weapon aggregation across multiple legends.
        var line = new RankedLine();
        line.userId = 42;
        line.legendId = 24;
        line.weapon1Key = "Bow";
        line.weapon2Key = "Katar";
        assertEq(line.profileComplete(), false, "incomplete before applyAll");

        RankedStats.applyAll(line, payload);
        assertEq(line.legendAllGames, 100, "ember overall games");
        assertEq(line.legendAllWins, 60, "ember overall wins");
        assertEq(line.weapon1Games, 150, "bow aggregated games");
        assertEq(line.weapon1Wins, 90, "bow aggregated wins");
        assertEq(line.weapon1Kos, 250, "bow aggregated kos");
        assertNear(line.weapon1Time, 1500.0, "bow aggregated time");
        assertNear(line.weapon1Dps, 15.0, "bow aggregated dps");
        assertEq(line.weapon2Games, 140, "katar aggregated games");
        assertEq(line.weapon2Wins, 80, "katar aggregated wins");
        assertEq(line.weapon2Kos, 180, "katar aggregated kos");
        assertNear(line.weapon2Time, 1200.0, "katar aggregated time");
        assertNear(line.weapon2Dps, 12.0, "katar aggregated dps");
        assertEq(line.profileComplete(), true, "complete after applyAll");

        // 2. Unplayed legend still resolves profile-wide weapon stats for known weapons, 0 for unplayed weapons.
        var unplayed = new RankedLine();
        unplayed.userId = 42;
        unplayed.legendId = 99;
        unplayed.weapon1Key = "Boots";
        unplayed.weapon2Key = "Bow";
        RankedStats.applyAll(unplayed, payload);
        assertEq(unplayed.legendAllGames, 0, "unplayed legend games");
        assertEq(unplayed.legendAllWins, 0, "unplayed legend wins");
        assertEq(unplayed.weapon1Games, 0, "unplayed weapon games");
        assertEq(unplayed.weapon2Games, 150, "shared weapon still aggregated");
        assertEq(unplayed.profileComplete(), true, "unplayed complete");

        // 3. allCache TTL hit and 90s expiry.
        RankedStats.clearCache();
        RankedStats.allCachePut(42, payload, 10000);
        assertEq(RankedStats.allCacheGet(42, 50000) != null, true, "allCache hit within TTL");
        assertEq(RankedStats.allCacheGet(42, 100000) == null, true, "allCache expired after 90s");

        // 4. Request pacing spaces burst calls by 150ms and backs off retries.
        RankedStats.clearCache();
        assertEq(RankedStats.reserveSlot(1000, 0), 0, "first burst slot immediate");
        assertEq(RankedStats.reserveSlot(1000, 0), 150, "second burst slot spaced 150ms");
        assertEq(RankedStats.reserveSlot(1000, 0), 300, "third burst slot spaced 300ms");
        assertEq(RankedStats.reserveSlot(1000, 0), 450, "fourth burst slot spaced 450ms");
        assertEq(RankedStats.reserveSlot(2000, 0), 0, "slot resets once clock passes queue");
        assertEq(RankedStats.isRetryable(429), true, "429 retryable");
        assertEq(RankedStats.isRetryable(500), true, "500 retryable");
        assertEq(RankedStats.isRetryable(400), false, "400 not retryable");
        assertEq(RankedStats.retryDelay(429, 3), 1500, "429 first retry delay");
        assertEq(RankedStats.retryDelay(503, 2), 1500, "503 second retry backoff");
    }
}
"""


class TestRankedWeapons(unittest.TestCase):
    def test_profile_overall_winrate_and_weapon_aggregation(self) -> None:
        haxe = find_haxe()
        if not haxe:
            self.skipTest("haxe binary not found")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            for rel, content in STUBS.items():
                dest = tmp_path / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(content, encoding="utf-8")
            (tmp_path / "TestRankedWeapons.hx").write_text(TEST_MAIN, encoding="utf-8")

            res = subprocess.run(
                [
                    haxe,
                    "-cp", str(tmp_path),
                    "-cp", str(RUNTIME),
                    "--macro", "allowPackage('flash')",
                    "-main", "TestRankedWeapons",
                    "--interp",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, f"Haxe --interp failed:\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")

    def test_no_ffdec_ids_in_ranked_panel_or_line(self) -> None:
        pattern = re.compile(r"\b(?:var|method)_\d+\b")
        for name in ("RankedPanel.hx", "RankedLine.hx"):
            text = (RUNTIME / "bh" / "platform" / name).read_text(encoding="utf-8")
            self.assertIsNone(pattern.search(text), f"Unexpected FFDec identifier in {name}")


if __name__ == "__main__":
    unittest.main()
