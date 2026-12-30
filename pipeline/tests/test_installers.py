"""Tests for Windows, macOS, and Linux installer packaging and payload filtering."""
from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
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


class TestFlatpakPackaging(unittest.TestCase):
    def test_flatpak_metadata_manifest_permissions_and_version_sync(self) -> None:
        from pipeline import installer_flatpak

        meta = installer_flatpak.validate_flatpak_metadata(ROOT)
        self.assertEqual(meta["app_id"], "io.github.dopamine_apostols.DopamineBH")
        self.assertEqual(meta["runtime"], "org.freedesktop.Sdk")
        self.assertEqual(meta["runtime_version"], "25.08")
        self.assertEqual(meta["desktop_name"], "DopamineBH Studio")
        self.assertRegex(meta["metainfo_version"], r"^\d+\.\d+\.\d+$")

        manifest = installer_flatpak.manifest_path(ROOT).read_text(encoding="utf-8")
        for required_arg in (
            "--share=ipc",
            "--socket=fallback-x11",
            "--socket=wayland",
            "--device=all",
            "--socket=pulseaudio",
            "--share=network",
            "--filesystem=~/.steam:ro",
            "--filesystem=~/.local/share/Steam:ro",
            "--filesystem=~/.var/app/com.valvesoftware.Steam:ro",
            "--filesystem=/run/media:ro",
            "--filesystem=xdg-run/app/com.discordapp.Discord:create",
            "--filesystem=xdg-run/discord-ipc-0",
        ):
            self.assertIn(required_arg, manifest)
        # Dev headers & pkg-config must not be stripped so in-sandbox AOT builds find libuv.
        self.assertNotIn("- /include", manifest)
        self.assertNotIn("- /lib/pkgconfig", manifest)

    def test_stage_flatpak_context_and_install_payload_roundtrip(self) -> None:
        import importlib.util
        from pipeline import installer_flatpak

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            fake_studio = d / "dopamine-studio-linux"
            fake_studio.write_bytes(b"\x7fELF_FAKE_STUDIO")

            stage_dir = d / "stage"
            staged = installer_flatpak.stage_flatpak_context(ROOT, fake_studio, stage_dir)
            self.assertGreater(int(staged["file_count"]), 10)
            staged_manifest = Path(staged["manifest"])
            self.assertTrue(staged_manifest.is_file())
            manifest_text = staged_manifest.read_text(encoding="utf-8")
            self.assertIn("--studio-bin dopamine-studio-linux", manifest_text)
            self.assertIn("path: .", manifest_text)
            self.assertTrue((stage_dir / "dopamine-studio-linux").is_file())
            self.assertTrue((stage_dir / "dopamine.py").is_file())
            self.assertFalse((stage_dir / ".git").exists())
            self.assertFalse((stage_dir / "build").exists())
            self.assertFalse((stage_dir / ".tools").exists())

            # Execute install_payload.py against the staged tree into a fake /app prefix.
            spec = importlib.util.spec_from_file_location(
                "install_payload",
                ROOT / "packaging" / "flatpak" / "install_payload.py",
            )
            assert spec is not None and spec.loader is not None
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)

            prefix = d / "app"
            stats = mod.install_flatpak_tree(
                stage_dir,
                stage_dir / "dopamine-studio-linux",
                prefix,
            )
            self.assertEqual(stats["file_count"], staged["file_count"])
            self.assertTrue((prefix / "share" / "dopaminebh" / "dopamine-studio-linux").is_file())
            self.assertTrue((prefix / "share" / "dopaminebh" / "dopamine.py").is_file())
            self.assertTrue((prefix / "share" / "dopaminebh" / "pipeline" / "build_client.py").is_file())

            studio_wrap = (prefix / "bin" / "dopamine-studio").read_bytes()
            cli_wrap = (prefix / "bin" / "dopamine").read_bytes()
            self.assertNotIn(b"\r\n", studio_wrap)
            self.assertNotIn(b"\r\n", cli_wrap)
            self.assertIn(b'DOPAMINE_ROOT="/app/share/dopaminebh"', studio_wrap)
            self.assertIn(b"DOPAMINE_DATA_DIR", studio_wrap)
            self.assertIn(b"dopamine.py", cli_wrap)

            app_id = installer_flatpak.FLATPAK_APP_ID
            self.assertTrue((prefix / "share" / "applications" / f"{app_id}.desktop").is_file())
            self.assertTrue((prefix / "share" / "metainfo" / f"{app_id}.metainfo.xml").is_file())
            self.assertTrue((prefix / "share" / "icons" / "hicolor" / "scalable" / "apps" / f"{app_id}.svg").is_file())

            for p in (prefix / "share" / "dopaminebh").rglob("*"):
                if p.is_file() and p.name != "dopamine-studio-linux":
                    self.assertNotIn(p.suffix.lower(), installer_flatpak.FORBIDDEN_EXTENSIONS)

    def test_flatpak_hygiene_rejects_proprietary_and_binary_files(self) -> None:
        import shutil
        from pipeline import installer_flatpak

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "dopamine.py").write_text("# cli\n", encoding="utf-8")
            (root / "pipeline").mkdir()
            (root / "pipeline" / "ok.py").write_text("# ok\n", encoding="utf-8")
            shutil.copytree(
                ROOT / "packaging" / "flatpak",
                root / "packaging" / "flatpak",
                ignore=shutil.ignore_patterns("__pycache__"),
            )
            studio = root / "dopamine-studio-linux"
            studio.write_bytes(b"\x7fELF")

            # Clean tree stages cleanly.
            res = installer_flatpak.stage_flatpak_context(root, studio, root / "stage-ok")
            self.assertEqual(res["file_count"], 3)

            for bad_name in (
                "BrawlhallaAir.swf",
                "Game.swz",
                "Init.bnk",
                "sfx.wem",
                "libAdobeAIR.so",
                "SoundEngineExtension.dll",
                "rogue.exe",
                "nested.flatpak",
            ):
                bad_path = root / "engine" / bad_name
                bad_path.parent.mkdir(parents=True, exist_ok=True)
                bad_path.write_bytes(b"BAD")
                with self.assertRaises(ValueError):
                    installer_flatpak.stage_flatpak_context(root, studio, root / "stage-bad")
                bad_path.unlink()

    def test_installer_cli_flatpak_format_and_isolation(self) -> None:
        from unittest import mock
        import dopamine
        from pipeline import installer_common, installer_flatpak

        self.assertIs(installer_flatpak.FORBIDDEN_EXTENSIONS, installer_common.FORBIDDEN_EXTENSIONS)
        manifest_text = installer_flatpak.manifest_path(ROOT).read_text(encoding="utf-8")
        self.assertIn("--talk-name=org.freedesktop.Flatpak", manifest_text)
        src = (ROOT / "pipeline" / "installer_flatpak.py").read_text(encoding="utf-8")
        for forbidden in ("installer_windows", "installer_macos"):
            self.assertNotIn(forbidden, src)

        with mock.patch.object(installer_flatpak, "build_flatpak_bundle", return_value=Path("/tmp/out.flatpak")) as m:
            rc = dopamine.main(["installer", "--format", "flatpak", "--no-rebuild-launcher", "--out", "/tmp/out.flatpak"])
        self.assertEqual(rc, 0)
        m.assert_called_once_with(
            dopamine.ROOT,
            out_bundle=Path("/tmp/out.flatpak"),
            rebuild_launcher=False,
            install_deps_from=None,
        )

    def test_build_flatpak_bundle_invokes_tools_with_external_state_dir(self) -> None:
        import contextlib
        import io
        from unittest import mock
        from pipeline import installer_flatpak

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            studio_bin = root / "launcher" / "target" / "release" / installer_flatpak.STUDIO_BINARY_NAME
            out_bundle = root / "dist" / installer_flatpak.FLATPAK_BUNDLE_NAME
            calls: list[tuple[list[str], Path | None]] = []

            def fake_which(name: str) -> str | None:
                return f"/usr/bin/{name}" if name in ("flatpak", "flatpak-builder", "cargo") else None

            def fake_run(cmd: list[str], cwd: Path | None = None, **kwargs):
                calls.append((cmd, cwd))
                if cmd[0] == "/usr/bin/cargo":
                    studio_bin.parent.mkdir(parents=True, exist_ok=True)
                    studio_bin.write_bytes(b"\x7fELF")
                elif cmd[0] == "/usr/bin/flatpak" and cmd[1] == "build-bundle":
                    Path(cmd[4]).parent.mkdir(parents=True, exist_ok=True)
                    Path(cmd[4]).write_bytes(b"FLATPAK_BUNDLE")
                return mock.Mock(returncode=0, stdout="")

            stage_dir = root / "build" / "flatpak" / "stage"
            fake_staged = {
                "stage_dir": stage_dir,
                "manifest": stage_dir / f"{installer_flatpak.FLATPAK_APP_ID}.yml",
                "file_count": 3,
                "raw_bytes": 1024,
                "metadata": {},
            }

            with mock.patch("platform.system", return_value="Linux"), \
                    mock.patch("shutil.which", side_effect=fake_which), \
                    mock.patch("subprocess.run", side_effect=fake_run), \
                    mock.patch.object(installer_flatpak, "_has_rust_sdk_extension", return_value=False), \
                    mock.patch.object(installer_flatpak, "stage_flatpak_context", return_value=fake_staged), \
                    contextlib.redirect_stdout(io.StringIO()):
                result = installer_flatpak.build_flatpak_bundle(root)

            self.assertEqual(result, out_bundle.resolve())
            self.assertEqual(len(calls), 3)
            self.assertEqual(calls[0][0], ["/usr/bin/cargo", "build", "--release", "-p", installer_flatpak.STUDIO_BINARY_NAME])
            fb_cmd = calls[1][0]
            self.assertEqual(fb_cmd[0], "/usr/bin/flatpak-builder")
            expected_state = f"--state-dir={(root / 'build' / 'flatpak' / '.flatpak-builder').resolve()}"
            self.assertIn(expected_state, fb_cmd)
            self.assertEqual(calls[2][0][0:2], ["/usr/bin/flatpak", "build-bundle"])

    def test_resolve_flatpak_builder_falls_back_to_org_flatpak_builder(self) -> None:
        from unittest import mock
        from pipeline import installer_flatpak

        with mock.patch("shutil.which", return_value=None), \
                mock.patch("subprocess.run", side_effect=[mock.Mock(returncode=0)]) as m_run:
            cmd = installer_flatpak._resolve_flatpak_builder_cmd("/usr/bin/flatpak")
        self.assertEqual(cmd, ["/usr/bin/flatpak", "run", "--user", "org.flatpak.Builder"])
        m_run.assert_called_once_with(
            ["/usr/bin/flatpak", "info", "--user", "org.flatpak.Builder"],
            stdout=mock.ANY,
            stderr=mock.ANY,
        )

    def test_flatpak_prebuilt_wine_audio_staging_and_install(self) -> None:
        import contextlib
        import importlib.util
        import io
        from unittest import mock
        from pipeline import installer_flatpak

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            fake_studio = d / "dopamine-studio-linux"
            fake_studio.write_bytes(b"\x7fELF_FAKE_STUDIO")
            prebuilt = d / "prebuilt-src"
            prebuilt.mkdir()
            (prebuilt / "Adobe AIR.dll").write_bytes(b"MZ_AIR")
            (prebuilt / "DopamineBH-Audio.exe").write_bytes(b"MZ_AUDIO")

            stage_dir = d / "stage"
            staged = installer_flatpak.stage_flatpak_context(
                ROOT,
                fake_studio,
                stage_dir,
                prebuilt_wine_audio=prebuilt,
            )
            self.assertTrue((stage_dir / "prebuilt" / "wine-audio" / "Adobe AIR.dll").is_file())
            self.assertTrue((stage_dir / "prebuilt" / "wine-audio" / "DopamineBH-Audio.exe").is_file())

            spec = importlib.util.spec_from_file_location(
                "install_payload",
                ROOT / "packaging" / "flatpak" / "install_payload.py",
            )
            assert spec is not None and spec.loader is not None
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)

            prefix = d / "app"
            stats = mod.install_flatpak_tree(
                stage_dir,
                stage_dir / "dopamine-studio-linux",
                prefix,
            )
            self.assertEqual(stats["file_count"], staged["file_count"])
            self.assertEqual(stats["wine_audio_bundled"], 2)
            self.assertTrue((prefix / "lib" / "dopaminebh" / "wine-audio" / "Adobe AIR.dll").is_file())
            self.assertTrue((prefix / "lib" / "dopaminebh" / "wine-audio" / "DopamineBH-Audio.exe").is_file())
            for p in (prefix / "share" / "dopaminebh").rglob("*"):
                if p.is_file() and p.name != "dopamine-studio-linux":
                    self.assertNotIn(p.suffix.lower(), installer_flatpak.FORBIDDEN_EXTENSIONS)

            # build_prebuilt_wine_audio skips cleanly when mingw-w64 is absent.
            with mock.patch("shutil.which", return_value=None), contextlib.redirect_stdout(io.StringIO()):
                self.assertIsNone(installer_flatpak.build_prebuilt_wine_audio(ROOT, d / "no-mingw"))

            # build_prebuilt_wine_audio compiles both PE binaries via x86_64-w64-mingw32-gcc.
            calls: list[list[str]] = []

            def fake_run(cmd: list[str], cwd: Path | None = None):
                calls.append(cmd)
                Path(cmd[cmd.index("-o") + 1]).write_bytes(b"MZ")
                return mock.Mock(returncode=0)

            with mock.patch("shutil.which", return_value="/usr/bin/x86_64-w64-mingw32-gcc"), \
                    mock.patch("subprocess.run", side_effect=fake_run):
                out_dir = installer_flatpak.build_prebuilt_wine_audio(ROOT, d / "with-mingw")
            self.assertEqual(out_dir, (d / "with-mingw").resolve())
            self.assertEqual(len(calls), 2)
            self.assertTrue(all("-static-libgcc" in c for c in calls))
            self.assertTrue(((d / "with-mingw") / "Adobe AIR.dll").is_file())
            self.assertTrue(((d / "with-mingw") / "DopamineBH-Audio.exe").is_file())

    def test_build_helpers_only_cli_flag(self) -> None:
        import contextlib
        import io
        from unittest import mock
        import dopamine
        from pipeline import build_client

        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "client"
            with mock.patch.object(
                build_client,
                "build_native_helpers",
                return_value={"audio_helper": out / "dopamine-audio-helper"},
            ) as m, contextlib.redirect_stdout(io.StringIO()):
                rc = dopamine.main(["build", "--helpers-only", "--out", str(out)])
            self.assertEqual(rc, 0)
            m.assert_called_once_with(out.resolve())


if __name__ == "__main__":
    unittest.main()
