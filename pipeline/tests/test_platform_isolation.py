"""Tests for per-OS platform isolation, Linux Wine audio helper, Studio UI assets, and release automation."""
from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
import contextlib
import io
import os
import tempfile
import unittest
from unittest import mock

import dopamine
from pipeline import paths, platforms, toolchain
from pipeline.platforms import linux as linux_platform
from pipeline.tests import _helpers

ROOT = _helpers.ROOT
_native_steam_probe = _helpers.native_steam_probe
setUpModule = _helpers.pin_drm_gpus
tearDownModule = _helpers.unpin_drm_gpus


class TestPlatformIsolation(unittest.TestCase):
    def test_all_platform_backends_reference_existing_native_sources(self) -> None:
        native_dir = ROOT / "native"
        for sys_name, mach in (("Darwin", "arm64"), ("Linux", "x86_64"), ("Windows", "AMD64")):
            plat = platforms.get_platform(sys_name, mach)
            for src in plat.native_c_sources(native_dir) + plat.native_test_sources(native_dir):
                self.assertTrue(src.is_file(), f"{plat.name} missing source {src}")

        self.assertTrue((native_dir / "macos" / "audio_helper_macos.c").is_file())
        self.assertTrue((native_dir / "linux" / "audio_helper_linux_wine.c").is_file())
        self.assertTrue((native_dir / "linux" / "steam_helper_linux.c").is_file())
        self.assertTrue((native_dir / "common" / "dopamine_steam_ipc.h").is_file())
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
            "DopamineBH-linux-x86_64.flatpak",
            "build-flatpak:",
            "sha256sum DopamineBH-Setup-* DopamineBH-Updater-* DopamineBH-*.flatpak > SHA256SUMS.txt",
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
        self.assertIn("-Wl,--gc-sections", lin.link_flags(Path("/tmp/out")))
        self.assertNotIn("-Wl,--export-dynamic", lin.link_flags(Path("/tmp/out")))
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

            # Pin the Steam probe so online-mode results don't depend on this machine's Steam setup.
            native_steam = mock.patch.object(linux_platform, "probe_steam_client", return_value=_native_steam_probe())
            with native_steam:
                lin_online = dopamine.build_launch_env(
                    info, d / "storage", d / "client", dict(dopamine.DEFAULT_CONFIG, offlineMode=False),
                    offline=False, seconds=None, shots=None, log_file=d / "boot.txt", plat=lin,
                )
            self.assertEqual(lin_online.get("SteamAppId"), "291550")
            self.assertEqual(lin_online.get("SteamGameId"), "291550")
            self.assertEqual(lin_online.get("DOPAMINE_ONLINE_MODE"), "official")
            self.assertEqual(lin_online.get("DOPAMINE_STEAM_P2P"), "1")
            self.assertNotIn("DOPAMINE_OFFLINE", lin_online)

            with native_steam:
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
            self.assertIn("steam_helper", helpers)
            steam_helper = out / "dopamine-steam-helper"
            self.assertTrue(steam_helper.is_file())
            self.assertTrue(os.access(steam_helper, os.X_OK))

            # Exercise the client<->helper framed IPC roundtrip directly (without needing Flatpak or Steam).
            import subprocess
            probe_c = out / "probe_steam_ipc.c"
            probe_bin = out / "probe_steam_ipc"
            probe_c.write_text(
                '#include <stdio.h>\n'
                '#include <string.h>\n'
                '#include "dopamine_steam.h"\n'
                'int main(void) {\n'
                '    char buf[256];\n'
                '    int init_rc = dopamine_steam_init();\n'
                '    int st = dopamine_steam_state();\n'
                '    dopamine_steam_language(buf, sizeof buf);\n'
                '    int p2p = dopamine_steam_p2p_open();\n'
                '    dopamine_steam_shutdown();\n'
                '    printf("init=%d state=%d lang=%s p2p=%d\\n", init_rc, st, buf, p2p);\n'
                '    return (init_rc == 0 && st == -1 && strcmp(buf, "english") == 0 && p2p < 0) ? 0 : 1;\n'
                '}\n',
                encoding="utf-8",
            )
            plat = platforms.current()
            subprocess.run(
                [
                    plat.c_compiler(), "-O2", "-std=gnu11", "-D_GNU_SOURCE",
                    f"-I{ROOT / 'native' / 'common'}",
                    str(ROOT / "native" / "common" / "dopamine_steam.c"),
                    str(probe_c),
                    "-o", str(probe_bin),
                    "-ldl", "-lpthread",
                ],
                check=True,
            )
            env = {
                **os.environ,
                "DOPAMINE_STEAM_HELPER": str(steam_helper),
                "DOPAMINE_STEAM_HELPER_DIRECT": "1",
                "DOPAMINE_BH_OFFICIAL_DIR": str(out / "nonexistent-game"),
                "DOPAMINE_BH_STEAM_SO": str(out / "nonexistent-steamclient.so"),
            }
            env.pop("BH_PORT_OFFLINE", None)
            env.pop("DOPAMINE_OFFLINE", None)
            env.pop("DOPAMINE_STEAM_P2P", None)
            res = subprocess.run([str(probe_bin)], env=env, capture_output=True, text=True, timeout=15)
            self.assertEqual(res.returncode, 0, f"IPC probe failed: stdout={res.stdout!r} stderr={res.stderr!r}")
            self.assertIn("started host helper", res.stderr)
            self.assertIn("lang=english", res.stdout)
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
        self.assertIn("flatpak-spawn --host --watch-bus", linux_plat.WINE_HELPER_WRAPPER)

        lin = platforms.get_platform("Linux", "x86_64")
        sdl_flags = lin.sdl2_cflags()
        self.assertIn("-idirafter", sdl_flags)
        self.assertTrue(any(f.endswith("gl_fallback") for f in sdl_flags))
        self.assertIn("-fno-strict-aliasing", lin.hashlink_base_flags(Path("/tmp/hl"), "x86_64"))
        self.assertIn("-fno-strict-aliasing", lin.hlc_compile_flags(Path("/tmp/c"), Path("/tmp/hl"), "gcc"))

    def test_flatpak_uses_prebuilt_wine_audio_without_host_compiler(self) -> None:
        from pipeline.platforms import linux as linux_plat

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            prebuilt = d / "prebuilt"
            prebuilt.mkdir()
            (prebuilt / "Adobe AIR.dll").write_bytes(b"MZ_AIR")
            (prebuilt / "DopamineBH-Audio.exe").write_bytes(b"MZ_AUDIO")

            out = d / "client"
            stale_unix = out / "wine-audio" / "x86_64-unix"
            stale_unix.mkdir(parents=True)
            (out / "wine-audio" / "DopamineBH-Audio.exe.so").write_bytes(b"ELF")
            (out / "wine-audio" / "dopamine_air.dll.so").write_bytes(b"ELF")
            (stale_unix / "dopamine_air.dll.so").write_bytes(b"ELF")

            plat = platforms.get_platform("Linux", "x86_64")
            with mock.patch.object(paths, "is_flatpak", return_value=True), \
                    mock.patch.object(linux_plat, "FLATPAK_PREBUILT_WINE_AUDIO_DIR", prebuilt), \
                    mock.patch.object(linux_plat, "_find_tool", return_value=None):
                wrapper = plat._build_wine_audio_helper(out, ROOT / "native", lambda *a, **kw: None, out)

            self.assertEqual(wrapper, out / "dopamine-audio-helper")
            self.assertTrue(wrapper.is_file())
            self.assertTrue(os.access(wrapper, os.X_OK))
            self.assertEqual((out / "wine-audio" / "Adobe AIR.dll").read_bytes(), b"MZ_AIR")
            self.assertEqual((out / "wine-audio" / "DopamineBH-Audio.exe").read_bytes(), b"MZ_AUDIO")
            self.assertFalse((out / "wine-audio" / "DopamineBH-Audio.exe.so").exists())
            self.assertFalse((out / "wine-audio" / "dopamine_air.dll.so").exists())
            self.assertFalse((stale_unix / "dopamine_air.dll.so").exists())

class TestStudioUiAssets(unittest.TestCase):
    """Bespoke Sans comes from Fontshare at setup; press-kit art stays in the ignored ui-assets/."""

    def _fake_fontshare_zip(self, path: Path) -> None:
        import zipfile
        with zipfile.ZipFile(path, "w") as zf:
            for weight in ("Regular", "Bold", "Extrabold"):
                zf.writestr(f"BespokeSans_Complete/Fonts/OTF/BespokeSans-{weight}.otf", f"otf-{weight}")
            zf.writestr("BespokeSans_Complete/Fonts/WEB/fonts/BespokeSans-Bold.woff2", "woff2")
            zf.writestr("BespokeSans_Complete/License/FFL.txt", "ITF Free Font License")

    def test_ensure_ui_fonts_keeps_only_the_needed_weights_and_license(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            src = d / "src.zip"
            self._fake_fontshare_zip(src)

            def fake_download(url: str, dst: Path) -> Path:
                self.assertEqual(url, toolchain.BESPOKE_URL)
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(src.read_bytes())
                return dst

            fonts = d / "fonts" / "bespoke-sans"
            with mock.patch.object(toolchain, "BESPOKE_DIR", fonts), \
                    mock.patch.object(toolchain, "DOWNLOADS", d / "downloads"), \
                    mock.patch.object(toolchain, "_download", side_effect=fake_download), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(toolchain.ensure_ui_fonts(), fonts)
                # Second call is a no-op once both weights are on disk.
                self.assertEqual(toolchain.ensure_ui_fonts(), fonts)
            self.assertEqual(
                sorted(p.name for p in fonts.iterdir()),
                ["BespokeSans-Bold.otf", "BespokeSans-Extrabold.otf", "FFL.txt"],
            )
            self.assertEqual((fonts / "BespokeSans-Bold.otf").read_text(), "otf-Bold")

    def test_ensure_ui_fonts_offline_is_not_fatal(self) -> None:
        import urllib.error
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            with mock.patch.object(toolchain, "BESPOKE_DIR", d / "fonts"), \
                    mock.patch.object(toolchain, "DOWNLOADS", d / "downloads"), \
                    mock.patch.object(toolchain, "_download", side_effect=urllib.error.URLError("offline")), \
                    contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertIsNone(toolchain.ensure_ui_fonts())
            self.assertIn("fallback font", out.getvalue())
            self.assertFalse((d / "fonts").exists())

            with mock.patch.object(toolchain, "BESPOKE_DIR", d / "fonts"), \
                    mock.patch.object(toolchain, "DOWNLOADS", d / "downloads"), \
                    mock.patch.object(toolchain, "_download", side_effect=ValueError("SHA-256 mismatch")), \
                    contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertIsNone(toolchain.ensure_ui_fonts())
            self.assertIn("fallback font", out.getvalue())

    def test_launch_env_exports_ui_dir_only_when_present(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            info = paths.InstallInfo(
                root_dir=d, resources_dir=d, swf_path=d / "BrawlhallaAir.swf", swf_sha256="0" * 64,
                swf_size=100, game_version="11.01.17529", platform_kind="macos-app",
                has_steam_air=True, has_sound_engine=True,
            )

            def env_for_root() -> dict[str, str]:
                return dopamine.build_launch_env(
                    info, d / "storage", d / "client", dict(dopamine.DEFAULT_CONFIG),
                    offline=True, seconds=None, shots=None, log_file=d / "boot.txt",
                )

            host_env = {k: v for k, v in os.environ.items() if k != "DOPAMINE_UI_DIR"}
            with mock.patch.object(dopamine, "ROOT", d), mock.patch.dict(os.environ, host_env, clear=True):
                self.assertNotIn("DOPAMINE_UI_DIR", env_for_root())
                (d / "ui-assets").mkdir()
                self.assertEqual(env_for_root()["DOPAMINE_UI_DIR"], str(d / "ui-assets"))

    def test_ui_assets_and_mockups_stay_ignored(self) -> None:
        ignore = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertIn("/ui-assets/", ignore)
        self.assertIn("/maquette/", ignore)

class TestReleaseAutomation(unittest.TestCase):
    def test_single_version_source_and_bump(self) -> None:
        import dopamine  # type: ignore
        from pipeline import installer_flatpak, installer_macos

        self.assertEqual(installer_macos.APP_VERSION, installer_macos.workspace_version(ROOT))
        self.assertEqual(
            installer_flatpak.validate_flatpak_metadata(ROOT)["metainfo_version"],
            installer_macos.workspace_version(ROOT),
        )

        with tempfile.TemporaryDirectory() as td:
            cargo = Path(td) / "Cargo.toml"
            cargo.write_text('[workspace.package]\nversion = "0.2.0"\nedition = "2021"\n', encoding="utf-8")
            dopamine._bump_workspace_version(cargo, "v0.5.0")
            self.assertIn('version = "0.5.0"', cargo.read_text(encoding="utf-8"))
            with self.assertRaises(ValueError):
                dopamine._bump_workspace_version(cargo, "not-a-version")

            metainfo = Path(td) / "app.metainfo.xml"
            metainfo.write_text('<releases><release version="0.2.0" date="2026-01-01"/></releases>\n', encoding="utf-8")
            dopamine._bump_metainfo_version(metainfo, "v0.5.0", date="2026-12-18")
            bumped = metainfo.read_text(encoding="utf-8")
            self.assertIn('<release version="0.5.0" date="2026-12-18" />', bumped)
            self.assertIn('<release version="0.2.0" date="2026-01-01"/>', bumped)
            self.assertLess(bumped.index('version="0.5.0"'), bumped.index('version="0.2.0"'))
            # Re-running with the same version updates its date in place without duplicating.
            dopamine._bump_metainfo_version(metainfo, "v0.5.0", date="2026-12-19")
            bumped_again = metainfo.read_text(encoding="utf-8")
            self.assertEqual(bumped_again.count('version="0.5.0"'), 1)
            self.assertIn('version="0.5.0" date="2026-12-19"', bumped_again)

    def test_native_test_coverage_flag_and_ci_config(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "native" / "common").mkdir(parents=True)
            (d / "native" / "tests").mkdir(parents=True)
            (d / "native" / "macos").mkdir(parents=True)
            fake_src = d / "native" / "tests" / "test_native.c"
            fake_src.write_text("int main(void) { return 0; }\n", encoding="utf-8")

            fake_plat = mock.Mock()
            fake_plat.name = "macos"
            fake_plat.exe_suffix = ""
            fake_plat.native_test_sources.return_value = [fake_src]
            fake_plat.c_compiler.return_value = "clang"
            fake_plat.test_native_flags.return_value = ["-O2"]

            cmds: list[list[str]] = []

            def fake_run(cmd: list[str], cwd: Path | None = None) -> mock.Mock:
                del cwd
                cmds.append(cmd)
                out_idx = cmd.index("-o") + 1
                Path(cmd[out_idx]).write_bytes(b"bin")
                return mock.Mock(returncode=0)

            with mock.patch.object(dopamine, "ROOT", d), \
                    mock.patch.object(dopamine.platforms, "current", return_value=fake_plat), \
                    mock.patch.object(dopamine.subprocess, "run", side_effect=fake_run), \
                    mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("DOPAMINE_COVERAGE", None)
                dopamine._ensure_native_test_binary()
                self.assertNotIn("-fprofile-instr-generate", cmds[-1])

                # Toggling DOPAMINE_COVERAGE=1 must force a rebuild with coverage flags even when mtime is unchanged.
                os.environ["DOPAMINE_COVERAGE"] = "1"
                dopamine._ensure_native_test_binary()
                self.assertIn("-fprofile-instr-generate", cmds[-1])
                self.assertIn("-fcoverage-mapping", cmds[-1])
                self.assertEqual(len(cmds), 2)

                # Explicit coverage=False overrides DOPAMINE_COVERAGE=1 (e.g. for benchmarks).
                dopamine._ensure_native_test_binary(coverage=False)
                self.assertNotIn("-fprofile-instr-generate", cmds[-1])
                self.assertEqual(len(cmds), 3)

        ci_yml = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        for expected in (
            "ubuntu-24.04",
            "macos-15",
            "windows-latest",
            "cargo fmt --all --check --manifest-path launcher/Cargo.toml",
            "cargo clippy --manifest-path launcher/Cargo.toml --all-targets -- -D warnings",
            "astral-sh/ruff-action@v3",
            "./.github/actions/setup-ci",
            "./.github/actions/build-smoke-installer",
            "python dopamine.py test --coverage",
            "codecov/codecov-action@v5",
            "flags: c",
            "flags: python",
            "flags: rust",
        ):
            self.assertIn(expected, ci_yml)
        self.assertNotIn("continue-on-error", ci_yml)

        bench_yml = (ROOT / ".github" / "workflows" / "benchmark-ci.yml").read_text(encoding="utf-8")
        self.assertIn("macos-15", bench_yml)
        self.assertNotIn("continue-on-error", bench_yml)

        rel_yml = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        self.assertNotIn("if: false", rel_yml)
        self.assertIn("verify-ci:", rel_yml)
        self.assertIn("needs: verify-ci", rel_yml)
        self.assertIn("needs: [build-windows, build-linux, build-flatpak, build-macos]", rel_yml)
        self.assertIn("./.github/actions/setup-ci", rel_yml)
        self.assertIn("./.github/actions/build-smoke-installer", rel_yml)

        setup_action = (ROOT / ".github" / "actions" / "setup-ci" / "action.yml").read_text(encoding="utf-8")
        for expected in ("actions/cache@v4", ".tools/haxe", "python dopamine.py setup --haxe-only"):
            self.assertIn(expected, setup_action)

        smoke_action = (ROOT / ".github" / "actions" / "build-smoke-installer" / "action.yml").read_text(encoding="utf-8")
        for expected in (
            "python -u dopamine.py installer",
            "python -u dopamine.py updater",
            "GLIBC_",
            "codesign --verify",
            "--check-deps",
        ):
            self.assertIn(expected, smoke_action)

        codecov_yml = (ROOT / "codecov.yml").read_text(encoding="utf-8")
        for flag in ("c:", "python:", "rust:"):
            self.assertIn(flag, codecov_yml)
        self.assertIn("informational: true", codecov_yml)

    def test_setup_haxe_only_and_ci_haxe_enforcement(self) -> None:
        with mock.patch.object(toolchain, "ensure_haxe", return_value=Path("/tmp/haxe")) as m_haxe, \
                mock.patch.object(toolchain, "ensure_haxelib_shim", return_value=Path("/tmp/bin")) as m_shim, \
                mock.patch.object(toolchain, "ensure_toolchain") as m_full, \
                mock.patch.object(toolchain, "ensure_ui_fonts") as m_fonts, \
                contextlib.redirect_stdout(io.StringIO()):
            rc = dopamine.main(["setup", "--haxe-only"])
        self.assertEqual(rc, 0)
        m_haxe.assert_called_once()
        m_shim.assert_called_once()
        m_full.assert_not_called()
        m_fonts.assert_not_called()

        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(_helpers, "ROOT", Path(td)):
                with mock.patch.dict(os.environ, {"CI": ""}, clear=False):
                    os.environ.pop("CI", None)
                    self.assertIsNone(_helpers.find_haxe_bin())
                with mock.patch.dict(os.environ, {"CI": "true"}, clear=False):
                    with self.assertRaises(AssertionError):
                        _helpers.find_haxe_bin()


if __name__ == "__main__":
    unittest.main()
