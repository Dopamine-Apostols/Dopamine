"""Haxe --interp, hygiene, and anchor tests for BotHumaniser and BotHumanMetrics."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from pipeline.tests import _helpers

ROOT = _helpers.ROOT


class TestBotHumaniser(unittest.TestCase):
    def test_no_ffdec_ids_and_nc_layer_wiring(self) -> None:
        _helpers.ensure_engine_tools_path()
        import nc_layer  # type: ignore

        for fname in ("BotHumaniser.hx", "BotHumanMetrics.hx"):
            text = (
                ROOT / "engine/official/runtime/bh/platform" / fname
            ).read_text(encoding="utf-8")
            self.assertNotIn("var_", text, f"FFDec var_ leaked into {fname}")
            self.assertNotIn("method_", text, f"FFDec method_ leaked into {fname}")

        patches_text = "\n".join(new for _, _, new in nc_layer.GAME_PATCHES)
        for required in (
            "BotHumaniser.filterSample",
            "BotHumaniser.bindBrain",
            "BotHumaniser.isHumanRank",
            "BotHumaniser.onInitDifficulty",
            "BotHumaniser.onBrainThink",
            "BotHumaniser.shouldSuppressDodgeCheck",
            "BotHumaniser.shouldThrottleFirePower",
            "Hooks.rollback",
            "Hooks.dropdownBuilt",
        ):
            self.assertIn(required, patches_text)

        for rel, old, new in nc_layer.GAME_PATCHES:
            if rel == "Brain.hx" or "BotHumaniser" in new:
                self.assertNotIn("var_", old, f"FFDec var_ in {rel} anchor")
                self.assertNotIn("method_", old, f"FFDec method_ in {rel} anchor")
                self.assertNotIn("var_", new, f"FFDec var_ in {rel} replacement")
                self.assertNotIn("method_", new, f"FFDec method_ in {rel} replacement")

        fixture = _helpers.load_fixture("TestBotHumaniserMain.hx")
        self.assertNotIn("var_", fixture)
        self.assertNotIn("method_", fixture)

    def test_bot_humaniser_and_metrics_interp(self) -> None:
        haxe_bin = _helpers.find_haxe_bin()
        if haxe_bin is None:
            self.skipTest("portable haxe not installed")
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            _helpers.write_files(
                d,
                {
                    "bh/platform/BotHumaniser.hx": (
                        ROOT / "engine/official/runtime/bh/platform/BotHumaniser.hx"
                    ).read_text(encoding="utf-8"),
                    "bh/platform/BotHumanMetrics.hx": (
                        ROOT / "engine/official/runtime/bh/platform/BotHumanMetrics.hx"
                    ).read_text(encoding="utf-8"),
                    "bh/platform/GameReviewData.hx": (
                        ROOT / "engine/official/runtime/bh/platform/GameReviewData.hx"
                    ).read_text(encoding="utf-8"),
                    "bh/platform/GameReviewFoldBuilder.hx": (
                        ROOT / "engine/official/runtime/bh/platform/GameReviewFoldBuilder.hx"
                    ).read_text(encoding="utf-8"),
                    "bh/platform/GameReviewCodec.hx": (
                        ROOT / "engine/official/runtime/bh/platform/GameReviewCodec.hx"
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
    public static var suppressSave:Bool = false;
    public static var seed:UInt = 0;
    public static var localSlot:Int = 0;
    public static function core():Dynamic return null;
    public static function entityBrain(ent:Dynamic):Dynamic {
        return ent != null ? Reflect.field(ent, "brain") : null;
    }
}
""",
                    "bh/platform/GameReviewEntityReflect.hx": """package bh.platform;
class GameReviewEntityReflect {
    public static function resolveEntId(_c:Dynamic, _e:Dynamic):Int return 0;
}
""",
                    "bh/platform/Platform.hx": """package bh.platform;
class Platform {
    public static function log(msg:String):Void {}
}
""",
                    "port/runtime/As3.hx": """package port.runtime;
class As3 {
    public static function toInt(v:Dynamic):Int {
        return v == null ? 0 : Std.int(v);
    }
    public static function toUInt(v:Dynamic):UInt {
        if (v == null) return 0;
        var n:Int = Std.int(v);
        return n < 0 ? 0 : cast n;
    }
    public static function toFloat(v:Dynamic):Float {
        return v == null ? 0.0 : (v : Float);
    }
    public static function toBool(v:Dynamic):Bool {
        return v == true || v == 1;
    }
}
""",
                    "port/runtime/services/Launch.hx": """package port.runtime.services;
class Launch {
    public static function storageDirectory():String return ".";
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
                allow_flash=False,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("ALL_OK", result.stdout)
