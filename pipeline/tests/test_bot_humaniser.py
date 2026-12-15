"""Haxe --interp unit tests for BotHumaniser."""

from pathlib import Path
import tempfile
import unittest

import _helpers

ROOT = Path(__file__).resolve().parents[2]


class TestBotHumaniser(unittest.TestCase):
    def test_bot_humaniser_interp(self) -> None:
        haxe_bin = _helpers.find_haxe_bin()
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            _helpers.write_files(
                d,
                {
                    "bh/platform/BotHumaniser.hx": (
                        ROOT / "engine/official/runtime/bh/platform/BotHumaniser.hx"
                    ).read_text(encoding="utf-8"),
                    "bh/platform/Hooks.hx": (
                        ROOT / "engine/official/runtime/bh/platform/Hooks.hx"
                    ).read_text(encoding="utf-8"),
                    "bh/platform/Hook.hx": (
                        ROOT / "engine/official/runtime/bh/platform/Hook.hx"
                    ).read_text(encoding="utf-8"),
                    "bh/platform/ModSettings.hx": """package bh.platform;
class ModSettings {
    static var store:Map<String, Dynamic> = new Map();
    public static function reset():Void { store = new Map(); }
    public static function value(k:String):Dynamic { return store.get(k); }
    public static function setValue(k:String, v:Dynamic):Void { store.set(k, v); }
}
""",
                    "bh/platform/OnlineTraining.hx": """package bh.platform;
class OnlineTraining {
    public static var active:Bool = false;
    public static var seed:UInt = 0;
}
""",
                    "bh/platform/Platform.hx": """package bh.platform;
class Platform {
    public static function log(msg:String):Void {}
}
""",
                    "port/runtime/As3.hx": """package port.runtime;
class As3 {
    public static function toUInt(v:Dynamic):UInt {
        if (v == null) return 0;
        var n:Int = Std.int(v);
        return n < 0 ? 0 : cast n;
    }
}
""",
                    "TestBotHumaniserMain.hx": _helpers.load_fixture(
                        "TestBotHumaniserMain.hx"
                    ),
                },
            )
            result = _helpers.run_haxe_interp(
                haxe_bin,
                "TestBotHumaniserMain",
                [d],
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("ALL_OK", result.stdout)


if __name__ == "__main__":
    unittest.main()
