"""Tests for pipeline build patch enforcement, PE bounds checks, and CLI/config hardening."""
from __future__ import annotations

import io
import struct
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

import dopamine
from pipeline import build_client, paths, steam_attest


class PipelineHardeningTests(unittest.TestCase):
    def test_assemble_official_overlay_fails_on_missing_required_game_patches(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            game_src = root / "game_src"
            stubs_dir = root / "stubs"
            runtime_dir = root / "runtime"
            game_src.mkdir()
            stubs_dir.mkdir()
            runtime_dir.mkdir()
            # Empty game_src is missing all required (non-Class_*) GAME_PATCHES targets.
            import sys
            sys.path.insert(0, str(build_client.ROOT / "engine" / "tools"))
            import nc_layer
            with mock.patch.object(nc_layer, "ENGINE_PATCHES", []):
                with self.assertRaises(build_client.BuildError) as ctx:
                    build_client.assemble_official_overlay(root, game_src, stubs_dir, runtime_dir, {})
            self.assertIn("Required GAME_PATCHES target files missing", str(ctx.exception))

    def test_pe_exports_handles_truncated_pe_files(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)

            # 1. Truncated right after PE signature (no optional header)
            p1 = root / "trunc_opt.dll"
            blob1 = bytearray(0x80)
            blob1[0:2] = b"MZ"
            struct.pack_into("<I", blob1, 0x3C, 0x40)
            blob1[0x40:0x44] = b"PE\x00\x00"
            struct.pack_into("<HH", blob1, 0x44, 0x8664, 1)
            struct.pack_into("<H", blob1, 0x54, 0xF0)
            p1.write_bytes(bytes(blob1[:0x58]))
            self.assertEqual(steam_attest._pe_exports(p1), set())

            # 2. Has PE32+ magic but truncated before data directory (dd + 8 > len)
            p2 = root / "trunc_dd.dll"
            blob2 = bytearray(0x90)
            blob2[0:2] = b"MZ"
            struct.pack_into("<I", blob2, 0x3C, 0x40)
            blob2[0x40:0x44] = b"PE\x00\x00"
            struct.pack_into("<HH", blob2, 0x44, 0x8664, 1)
            struct.pack_into("<H", blob2, 0x54, 0xF0)
            struct.pack_into("<H", blob2, 0x58, 0x20B)
            p2.write_bytes(bytes(blob2))
            self.assertEqual(steam_attest._pe_exports(p2), set())

            # 3. Valid export RVA in data directory, but section table truncated (nsec=10)
            p3 = root / "trunc_sec.dll"
            blob3 = bytearray(0x160)
            blob3[0:2] = b"MZ"
            struct.pack_into("<I", blob3, 0x3C, 0x40)
            blob3[0x40:0x44] = b"PE\x00\x00"
            struct.pack_into("<HH", blob3, 0x44, 0x8664, 10)
            struct.pack_into("<H", blob3, 0x54, 0xF0)
            struct.pack_into("<H", blob3, 0x58, 0x20B)
            struct.pack_into("<II", blob3, 0x58 + 112, 0x1000, 0x40)
            p3.write_bytes(bytes(blob3))
            self.assertEqual(steam_attest._pe_exports(p3), set())

    def test_load_config_warns_on_corrupt_json(self):
        with tempfile.TemporaryDirectory() as td:
            bad_cfg = Path(td) / "dopamine-config.json"
            bad_cfg.write_text("{not valid json", encoding="utf-8")
            err_buf = io.StringIO()
            with mock.patch.object(dopamine, "config_path", return_value=bad_cfg), redirect_stderr(err_buf):
                cfg = dopamine.load_config()
            self.assertEqual(cfg["renderer"], dopamine.DEFAULT_CONFIG["renderer"])
            self.assertIn("Warning: failed to parse", err_buf.getvalue())

    def test_version_re_matches_12_xx(self):
        self.assertIsNotNone(paths.VERSION_RE.search(b"Brawlhalla 12.01.3 build"))
        self.assertIsNotNone(paths.VERSION_RE.search(b"10.11"))
        self.assertIsNotNone(paths.VERSION_RE.search(b"11.04"))

    def test_cli_vsync_boolean_optional_action(self):
        seen = []
        with mock.patch.object(dopamine, "cmd_run", side_effect=lambda a: (seen.append(a.vsync), 0)[1]):
            self.assertEqual(dopamine.main(["run", "--vsync"]), 0)
            self.assertEqual(dopamine.main(["run", "--no-vsync"]), 0)
            self.assertEqual(dopamine.main(["run"]), 0)
        self.assertEqual(seen, [True, False, None])

    def test_cmd_test_fails_when_cargo_missing(self):
        args = type("Args", (), {"game": None, "coverage": False})()
        err_buf = io.StringIO()
        with tempfile.TemporaryDirectory() as td:
            fake_bin = Path(td) / "test_native"
            fake_bin.write_bytes(b"")
            with (
                mock.patch.object(dopamine, "_ensure_native_test_binary", return_value=fake_bin),
                mock.patch.object(dopamine.subprocess, "call", return_value=0),
                mock.patch.object(dopamine.shutil, "which", return_value=None),
                redirect_stderr(err_buf),
            ):
                rc = dopamine.cmd_test(args)
        self.assertEqual(rc, 1)
        self.assertIn("cargo", err_buf.getvalue())


if __name__ == "__main__":
    unittest.main()
