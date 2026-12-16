"""Tests for Game Review hooks, fold/store persistence, moment detection, and analyzer."""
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


class TestGameReview(unittest.TestCase):
    def test_no_ffdec_ids_and_platform_wired(self) -> None:
        _helpers.ensure_engine_tools_path()
        import nc_layer  # type: ignore

        for rel, old, new in nc_layer.GAME_PATCHES:
            if "GameReview" in new:
                self.assertNotIn("var_", old, f"FFDec var_ in GameReview anchor for {rel}")
                self.assertNotIn("method_", old, f"FFDec method_ in GameReview anchor for {rel}")
                self.assertNotIn("var_", new, f"FFDec var_ in GameReview replacement for {rel}")
                self.assertNotIn("method_", new, f"FFDec method_ in GameReview replacement for {rel}")
        platform = (ROOT / "engine" / "official" / "runtime" / "bh" / "platform" / "Platform.hx").read_text(encoding="utf-8")
        self.assertIn("GameReview.init", platform)
        patches_text = "\n".join(new for _, _, new in nc_layer.GAME_PATCHES)
        self.assertIn("bh.platform.GameReview.onNewMatch();", patches_text)
        for fname in (
            "GameReviewData.hx",
            "GameReviewMoments.hx",
            "GameReviewAnalyzer.hx",
            "CoachWidget.hx",
            "ReplayCoachOverlay.hx",
            "GameReviewRecorder.hx",
            "GameReviewPanel.hx",
            "GameReview.hx",
        ):
            text = (ROOT / "engine" / "official" / "runtime" / "bh" / "platform" / fname).read_text(encoding="utf-8")
            self.assertNotIn("var_", text, f"FFDec var_ leaked into {fname}")
            self.assertNotIn("method_", text, f"FFDec method_ leaked into {fname}")
        rsim_text = (ROOT / "engine" / "port" / "engine-heaps" / "src" / "port" / "engine" / "ReplaySimMain.hx").read_text(encoding="utf-8")
        self.assertNotIn("var_", rsim_text, "FFDec var_ leaked into ReplaySimMain.hx")
        self.assertNotIn("method_", rsim_text, "FFDec method_ leaked into ReplaySimMain.hx")

    def test_game_review_fold_store_and_naming_haxe_interp(self) -> None:
        haxe_bin = _helpers.find_haxe_bin()
        if haxe_bin is None:
            self.skipTest("haxe binary not found in .tools/haxe")

        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            store_dir = d / "store"
            _helpers.write_files(
                d,
                {
                    "port/runtime/services/Launch.hx": 'package port.runtime.services; class Launch { public static function storageDirectory():String return ""; }',
                    "TestGameReviewMain.hx": _helpers.load_fixture(
                        "TestGameReviewMain.hx",
                        {"__JSON_DIR__": json.dumps(str(store_dir))},
                    ),
                },
            )
            res = _helpers.run_haxe_interp(
                haxe_bin,
                "TestGameReviewMain",
                [ROOT / "engine" / "official" / "runtime", d],
                allow_flash=False,
            )
            self.assertEqual(res.returncode, 0, f"GameReview Haxe test failed:\n{res.stdout}\n{res.stderr}")


if __name__ == "__main__":
    unittest.main()
