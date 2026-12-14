"""Tests for Windows, macOS, and Linux installer packaging and payload filtering."""
from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
import os
import tempfile
import unittest

from pipeline.tests import _helpers

ROOT = _helpers.ROOT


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

    def test_installer_modules_share_common_without_cross_os_imports(self) -> None:
        from pipeline import installer_common, installer_linux, installer_macos, installer_windows

        for mod in (installer_windows, installer_linux, installer_macos):
            self.assertIs(mod.BUNDLE_MAGIC, installer_common.BUNDLE_MAGIC)
            self.assertIs(mod.FORBIDDEN_EXTENSIONS, installer_common.FORBIDDEN_EXTENSIONS)
            self.assertIs(mod.pack_dbh1_bundle, installer_common.pack_dbh1_bundle)

        for name in ("installer_windows", "installer_linux", "installer_macos"):
            src = (ROOT / "pipeline" / f"{name}.py").read_text(encoding="utf-8")
            for other in ("installer_windows", "installer_linux", "installer_macos"):
                if other != name:
                    self.assertNotIn(other, src, f"{name}.py must not import or reference {other}")

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            studio = root / "studio-bin"
            with self.assertRaises(FileNotFoundError):
                installer_common.collect_payload_files(root, studio, studio_name="studio-bin")
            studio.write_bytes(b"BIN")
            with self.assertRaises(FileNotFoundError):
                installer_common.collect_payload_files(root, studio, studio_name="studio-bin")


if __name__ == "__main__":
    unittest.main()
