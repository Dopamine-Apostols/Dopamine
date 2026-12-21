"""Tests for path discovery, launch environment, Flatpak Steam guard, hybrid GPU offload, toolchain doctor, and Steam attestation."""
from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
import argparse
import contextlib
import io
import json
import os
import re
import tempfile
import unittest
from unittest import mock

import dopamine
from pipeline import hashlink_patch, paths, platforms, toolchain
from pipeline.platforms import linux as linux_platform
from pipeline.tests import _helpers

ROOT = _helpers.ROOT
_real_list_drm_gpus = _helpers.REAL_LIST_DRM_GPUS
setUpModule = _helpers.pin_drm_gpus
tearDownModule = _helpers.unpin_drm_gpus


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
                open_online_training=True,
            )
            self.assertEqual(env["BH_PORT_FPS_CAP"], "240")
            self.assertEqual(env["HL_GC_MIN_BASE"], str(256 * 1024 * 1024))
            self.assertEqual(env["DOPAMINE_PACER"], "1")
            self.assertEqual(env["DOPAMINE_FAST_NET"], "1")
            self.assertEqual(env["DOPAMINE_DIRECT_PRESENT"], "1")
            self.assertEqual(env["DOPAMINE_OVERLAY"], "full")
            self.assertEqual(env["DOPAMINE_OVERLAY_POS"], "top-right")
            self.assertEqual(env["BH_PORT_OFFLINE"], "1")
            self.assertEqual(env["DOPAMINE_OPEN_ONLINE_TRAINING"], "1")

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

class TestFlatpakSteamGuard(unittest.TestCase):
    """Linux: detect Flatpak Steam, whose PID namespace makes steamclient.so abort the game."""

    HOST_NS = 4026531836
    FLATPAK_NS = 4026533162
    STEAM_CHILD_PID = 4661
    FLATPAK_LIB = ".var/app/com.valvesoftware.Steam/.local/share/Steam/linux64/steamclient.so"
    NATIVE_LIB = ".local/share/Steam/linux64/steamclient.so"

    def _home(self, d: Path, *libs: str) -> Path:
        home = d / "home"
        for rel in libs:
            lib = home / rel
            lib.parent.mkdir(parents=True, exist_ok=True)
            lib.write_bytes(b"\x7fELF")
        home.mkdir(exist_ok=True)
        return home

    def _runtime_dir(self, d: Path, *, app: str = "com.valvesoftware.Steam") -> Path:
        inst = d / "run" / ".flatpak" / "2891008167"
        inst.mkdir(parents=True)
        (inst / "info").write_text(
            f"[Application]\nname={app}\nruntime=runtime/org.freedesktop.Platform/x86_64/26.08\n",
            encoding="utf-8",
        )
        (inst / "bwrapinfo.json").write_text(
            json.dumps({"child-pid": self.STEAM_CHILD_PID, "mnt-namespace": 1, "pid-namespace": self.FLATPAK_NS}),
            encoding="utf-8",
        )
        return d / "run"

    def _namespaces(self, *, own: int | None = None, steam_alive: bool = True):
        table: dict[int | str, int] = {"self": own if own is not None else self.HOST_NS}
        if steam_alive:
            table[self.STEAM_CHILD_PID] = self.FLATPAK_NS
        return mock.patch.object(linux_platform, "_pid_namespace_of", side_effect=table.get)

    def test_candidates_match_native_ds_find_lib_order(self) -> None:
        src = (ROOT / "native" / "common" / "dopamine_steam.c").read_text(encoding="utf-8")
        # The file has one ds_find_lib per OS; the Linux one takes no base dir.
        body = src[src.index("static int ds_find_lib(char *out, size_t cap)"):]
        body = body[: body.index("\n}\n")]
        native_order = re.findall(r'"([^"]+steamclient\.so)"', body)
        home = Path("/h")
        py_order = [p.relative_to(home).as_posix() for p in linux_platform._steam_client_candidates(home)]
        self.assertEqual(py_order, native_order[: len(py_order)])

    def test_probe_detects_isolated_flatpak_steam(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            env = {"HOME": str(self._home(d, self.FLATPAK_LIB)), "XDG_RUNTIME_DIR": str(self._runtime_dir(d))}
            with self._namespaces():
                probe = linux_platform.probe_steam_client(env)
            self.assertEqual(probe.lib, d / "home" / self.FLATPAK_LIB)
            self.assertTrue(probe.lib_is_flatpak)
            self.assertTrue(probe.flatpak_steam_running)
            self.assertTrue(probe.flatpak_pid_isolated)

    def test_probe_prefers_native_client_like_ds_find_lib(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            home = self._home(d, self.NATIVE_LIB, self.FLATPAK_LIB)
            env = {"HOME": str(home), "XDG_RUNTIME_DIR": str(self._runtime_dir(d))}
            with self._namespaces():
                probe = linux_platform.probe_steam_client(env)
            self.assertEqual(probe.lib, home / self.NATIVE_LIB)
            self.assertFalse(probe.lib_is_flatpak)
            self.assertTrue(probe.flatpak_steam_running)

    def test_probe_honours_steam_so_override(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            home = self._home(d, self.NATIVE_LIB, self.FLATPAK_LIB)
            env = {
                "HOME": str(home),
                "XDG_RUNTIME_DIR": str(d / "empty-run"),
                "DOPAMINE_BH_STEAM_SO": str(home / self.FLATPAK_LIB),
            }
            with self._namespaces():
                probe = linux_platform.probe_steam_client(env)
            self.assertTrue(probe.lib_is_flatpak)
            self.assertFalse(probe.flatpak_steam_running)

    def test_probe_ignores_stale_and_foreign_sandboxes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            env = {"HOME": str(self._home(d, self.FLATPAK_LIB)), "XDG_RUNTIME_DIR": str(self._runtime_dir(d))}
            with self._namespaces(steam_alive=False):
                stale = linux_platform.probe_steam_client(env)
            self.assertFalse(stale.flatpak_steam_running)
            self.assertFalse(stale.flatpak_pid_isolated)
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            env = {
                "HOME": str(self._home(d, self.FLATPAK_LIB)),
                "XDG_RUNTIME_DIR": str(self._runtime_dir(d, app="com.discordapp.Discord")),
            }
            with self._namespaces():
                foreign = linux_platform.probe_steam_client(env)
            self.assertFalse(foreign.flatpak_steam_running)

    def test_probe_same_namespace_is_not_isolated(self) -> None:
        # e.g. DopamineBH started from Steam itself, inside Steam's PID namespace.
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            env = {"HOME": str(self._home(d, self.FLATPAK_LIB)), "XDG_RUNTIME_DIR": str(self._runtime_dir(d))}
            with self._namespaces(own=self.FLATPAK_NS):
                probe = linux_platform.probe_steam_client(env)
            self.assertTrue(probe.flatpak_steam_running)
            self.assertFalse(probe.flatpak_pid_isolated)

    def _probe(
        self,
        *,
        flatpak_lib: bool = True,
        running: bool = True,
        isolated: bool = True,
        self_app_id: str | None = None,
        self_isolated: bool = False,
        missing_lib: bool = False,
    ):
        lib = None if missing_lib else (Path("/h") / (self.FLATPAK_LIB if flatpak_lib else self.NATIVE_LIB))
        return linux_platform.SteamClientProbe(
            lib=lib,
            lib_is_flatpak=False if missing_lib else flatpak_lib,
            flatpak_steam_running=running,
            flatpak_pid_isolated=isolated,
            self_flatpak_app_id=self_app_id,
            self_pid_isolated=self_isolated,
        )

    def _run_extras(self, mode: str, probe) -> tuple[dict[str, str], str]:
        env = {"DOPAMINE_ONLINE_MODE": mode, "DOPAMINE_STEAM_P2P": "1"}
        if mode == "p2p":
            env.update(BH_PORT_OFFLINE="1", DOPAMINE_OFFLINE="1")
        err = io.StringIO()
        with mock.patch.object(linux_platform, "probe_steam_client", return_value=probe), \
                contextlib.redirect_stderr(err):
            platforms.get_platform("Linux", "x86_64").launch_env_extras(
                Path("/res"), Path("/client"), env, offline=False, cfg={},
            )
        return env, err.getvalue()

    def _launch_env(self, action: str, mode: str = "official") -> tuple[dict[str, str], str, mock.Mock]:
        with mock.patch.object(linux_platform, "flatpak_steam_policy", return_value=action) as policy:
            env, err = self._run_extras(mode, self._probe())
        return env, err, policy

    def test_policy_decisions(self) -> None:
        policy = linux_platform.flatpak_steam_policy
        cases = [
            # (flatpak_lib, running, isolated, mode, expected)
            (False, False, False, "official", "proceed"),  # native Steam only
            (False, False, False, "p2p", "proceed"),
            (False, True, True, "official", "offline"),   # leftover Flatpak Steam still grabs the IPC
            (False, True, True, "p2p", "abort"),
            (True, True, True, "official", "offline"),    # certain crash: still playable offline
            (True, True, True, "p2p", "abort"),           # p2p without Steam is pointless
            (True, False, False, "official", "warn"),     # no crash, but no Steam either
            (True, False, False, "p2p", "warn"),
            (True, True, False, "official", "proceed"),   # launched from inside Steam's namespace
            (True, True, False, "p2p", "proceed"),
        ]
        for flatpak_lib, running, isolated, mode, expected in cases:
            probe = self._probe(flatpak_lib=flatpak_lib, running=running, isolated=isolated)
            with self.subTest(flatpak_lib=flatpak_lib, running=running, isolated=isolated, mode=mode):
                self.assertEqual(policy(probe, mode), expected)

    def test_official_launch_on_flatpak_steam_falls_back_to_offline(self) -> None:
        env, err = self._run_extras("official", self._probe())
        self.assertIn("falling back to offline", err)
        self.assertEqual(env.get("DOPAMINE_ONLINE_MODE"), "offline")
        self.assertEqual(env.get("DOPAMINE_STEAM_P2P"), "0")
        self.assertNotIn("SteamAppId", env)

    def test_p2p_launch_on_flatpak_steam_is_blocked(self) -> None:
        with self.assertRaises(platforms.LaunchBlocked) as ctx:
            self._run_extras("p2p", self._probe())
        self.assertIn("pick offline mode", str(ctx.exception))

    def test_warning_explains_that_flatpak_steam_is_not_running(self) -> None:
        env, err = self._run_extras("official", self._probe(running=False, isolated=False))
        self.assertIn("which is not running", err)
        self.assertEqual(env.get("SteamAppId"), "291550")
        self.assertEqual(env.get("DOPAMINE_ONLINE_MODE"), "official")

    def test_native_steam_launch_is_silent(self) -> None:
        env, err = self._run_extras("official", self._probe(flatpak_lib=False, running=False, isolated=False))
        self.assertEqual(err, "")
        self.assertEqual(env.get("SteamAppId"), "291550")

    def test_leftover_flatpak_steam_is_caught_even_with_native_steamclient(self) -> None:
        # Regression: Flatpak Steam uninstalled but its instance still running next to native Steam.
        # The native steamclient.so connected to the Flatpak client and crashed at 4 s.
        env, err = self._run_extras("official", self._probe(flatpak_lib=False, running=True, isolated=True))
        self.assertIn("flatpak kill com.valvesoftware.Steam", err)
        self.assertEqual(env.get("DOPAMINE_ONLINE_MODE"), "offline")
        self.assertNotIn("SteamAppId", env)

    def test_proceed_keeps_online_launch(self) -> None:
        env, err, policy = self._launch_env("proceed", mode="p2p")
        policy.assert_called_once()
        self.assertEqual(policy.call_args.args[1], "p2p")
        self.assertEqual(env.get("SteamAppId"), "291550")
        self.assertEqual(env.get("DOPAMINE_ONLINE_MODE"), "p2p")
        self.assertEqual(env.get("DOPAMINE_STEAM_P2P"), "1")
        self.assertEqual(err, "")

    def test_warn_prints_explanation_but_stays_online(self) -> None:
        env, err, _ = self._launch_env("warn")
        self.assertIn("steam guard:", err)
        self.assertEqual(env.get("SteamAppId"), "291550")
        self.assertEqual(env.get("DOPAMINE_STEAM_P2P"), "1")

    def test_offline_action_switches_launch_to_offline(self) -> None:
        env, err, _ = self._launch_env("offline")
        self.assertIn("falling back to offline", err)
        self.assertEqual(env.get("DOPAMINE_ONLINE_MODE"), "offline")
        self.assertEqual(env.get("BH_PORT_OFFLINE"), "1")
        self.assertEqual(env.get("DOPAMINE_OFFLINE"), "1")
        self.assertEqual(env.get("DOPAMINE_STEAM_P2P"), "0")
        self.assertNotIn("SteamAppId", env)
        self.assertNotIn("SteamGameId", env)

    def test_abort_action_blocks_launch(self) -> None:
        with self.assertRaises(platforms.LaunchBlocked) as ctx:
            self._launch_env("abort")
        self.assertIn("launch cancelled", str(ctx.exception))

    def test_unknown_action_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self._launch_env("maybe")

    def test_cmd_run_exits_2_when_launch_is_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / platforms.current().client_binary_name).write_bytes(b"")
            info = paths.InstallInfo(
                root_dir=d, resources_dir=d, swf_path=d / "BrawlhallaAir.swf", swf_sha256="0" * 64,
                swf_size=100, game_version="11.01.17529", platform_kind="linux-steam",
                has_steam_air=True, has_sound_engine=True,
            )
            args = argparse.Namespace(
                out=d, game=None, renderer=None, fps=None, vsync=None, overlay=None, overlay_pos=None,
                storage=d / "storage", offline=False, mode=None, p2p=False, seconds=None, shots=None, extra=[],
            )
            err = io.StringIO()
            with mock.patch.object(dopamine.paths, "find_installs", return_value=[info]), \
                    mock.patch.object(dopamine, "load_config", return_value=dict(dopamine.DEFAULT_CONFIG)), \
                    mock.patch.object(dopamine, "build_launch_env",
                                      side_effect=platforms.LaunchBlocked("steam guard: blocked")), \
                    mock.patch.object(dopamine.subprocess, "call") as call, \
                    contextlib.redirect_stderr(err):
                rc = dopamine.cmd_run(args)
            self.assertEqual(rc, 2)
            call.assert_not_called()
            self.assertIn("steam guard: blocked", err.getvalue())

    def test_probe_detects_self_flatpak_sandbox_and_steam_sandbox(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            home = self._home(d, self.NATIVE_LIB)
            empty_run = d / "empty-run"
            empty_run.mkdir()

            # Inside DopamineBH's own Flatpak sandbox, host $XDG_RUNTIME_DIR/.flatpak is hidden,
            # so self_pid_isolated must catch PID namespace isolation from FLATPAK_ID / /.flatpak-info.
            env_self = {
                "HOME": str(home),
                "XDG_RUNTIME_DIR": str(empty_run),
                "FLATPAK_ID": "io.github.dopamine_apostols.DopamineBH",
            }
            with self._namespaces():
                probe = linux_platform.probe_steam_client(env_self)
            self.assertEqual(probe.self_flatpak_app_id, "io.github.dopamine_apostols.DopamineBH")
            self.assertTrue(probe.self_pid_isolated)
            self.assertFalse(probe.flatpak_pid_isolated)
            self.assertEqual(linux_platform.flatpak_steam_policy(probe, "official"), "offline")
            self.assertEqual(linux_platform.flatpak_steam_policy(probe, "p2p"), "abort")

            # Detection via /.flatpak-info file when FLATPAK_ID env is absent.
            fp_info = d / "flatpak-info"
            fp_info.write_text(
                "[Application]\nname=io.github.dopamine_apostols.DopamineBH\nruntime=runtime/org.freedesktop.Sdk/x86_64/25.08\n",
                encoding="utf-8",
            )
            env_no_id = {"HOME": str(home), "XDG_RUNTIME_DIR": str(empty_run)}
            with mock.patch.object(linux_platform, "FLATPAK_INFO_PATH", fp_info), self._namespaces():
                probe_info = linux_platform.probe_steam_client(env_no_id)
            self.assertEqual(probe_info.self_flatpak_app_id, "io.github.dopamine_apostols.DopamineBH")
            self.assertTrue(probe_info.self_pid_isolated)

            # Running inside com.valvesoftware.Steam's own sandbox shares Steam's PID namespace.
            env_in_steam = {
                "HOME": str(home),
                "XDG_RUNTIME_DIR": str(empty_run),
                "FLATPAK_ID": linux_platform.FLATPAK_STEAM_APP_ID,
            }
            with self._namespaces():
                probe_steam = linux_platform.probe_steam_client(env_in_steam)
            self.assertEqual(probe_steam.self_flatpak_app_id, linux_platform.FLATPAK_STEAM_APP_ID)
            self.assertFalse(probe_steam.self_pid_isolated)
            self.assertTrue(probe_steam.flatpak_steam_running)
            self.assertFalse(probe_steam.flatpak_pid_isolated)
            self.assertEqual(linux_platform.flatpak_steam_policy(probe_steam, "official"), "proceed")
            self.assertEqual(linux_platform.flatpak_steam_policy(probe_steam, "p2p"), "proceed")

    def test_self_flatpak_policy_actions_and_messages(self) -> None:
        probe_with_lib = self._probe(
            flatpak_lib=False,
            running=False,
            isolated=False,
            self_app_id="io.github.dopamine_apostols.DopamineBH",
            self_isolated=True,
        )
        env_off, err_off = self._run_extras("official", probe_with_lib)
        self.assertIn("io.github.dopamine_apostols.DopamineBH", err_off)
        self.assertIn("falling back to offline", err_off)
        self.assertEqual(env_off.get("DOPAMINE_ONLINE_MODE"), "offline")
        self.assertNotIn("SteamAppId", env_off)

        with self.assertRaises(platforms.LaunchBlocked) as ctx:
            self._run_extras("p2p", probe_with_lib)
        self.assertIn("isolated PID namespace", str(ctx.exception))

        probe_no_lib = self._probe(
            flatpak_lib=False,
            running=False,
            isolated=False,
            self_app_id="io.github.dopamine_apostols.DopamineBH",
            self_isolated=True,
            missing_lib=True,
        )
        self.assertEqual(linux_platform.flatpak_steam_policy(probe_no_lib, "official"), "warn")
        self.assertEqual(linux_platform.flatpak_steam_policy(probe_no_lib, "p2p"), "warn")
        env_warn, err_warn = self._run_extras("official", probe_no_lib)
        self.assertIn("no accessible steamclient.so", err_warn)
        self.assertEqual(env_warn.get("DOPAMINE_ONLINE_MODE"), "official")

        # When dopamine-steam-helper + flatpak-spawn are available inside Flatpak, online and P2P
        # proceed and export DOPAMINE_STEAM_HELPER to bridge Steam IPC in the host PID namespace.
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            home = self._home(d, self.NATIVE_LIB)
            empty_run = d / "empty-run"
            empty_run.mkdir()
            client_dir = d / "client"
            client_dir.mkdir()
            helper_bin = client_dir / "dopamine-steam-helper"
            helper_bin.write_bytes(b"#!/bin/sh\nexit 0\n")
            helper_bin.chmod(0o755)

            env_self = {
                "HOME": str(home),
                "XDG_RUNTIME_DIR": str(empty_run),
                "FLATPAK_ID": "io.github.dopamine_apostols.DopamineBH",
            }
            with self._namespaces(), mock.patch.object(linux_platform.shutil, "which", return_value="/usr/bin/flatpak-spawn"):
                probe_helper = linux_platform.probe_steam_client(env_self, client_dir=client_dir)
            self.assertEqual(probe_helper.host_steam_helper, helper_bin)
            self.assertEqual(linux_platform.flatpak_steam_policy(probe_helper, "official"), "proceed")
            self.assertEqual(linux_platform.flatpak_steam_policy(probe_helper, "p2p"), "proceed")

            env_ok, err_ok = self._run_extras("official", probe_helper)
            self.assertEqual(err_ok, "")
            self.assertEqual(env_ok.get("DOPAMINE_ONLINE_MODE"), "official")
            self.assertEqual(env_ok.get("DOPAMINE_STEAM_HELPER"), str(helper_bin))
            self.assertEqual(env_ok.get("SteamAppId"), "291550")

            env_p2p, err_p2p = self._run_extras("p2p", probe_helper)
            self.assertEqual(err_p2p, "")
            self.assertEqual(env_p2p.get("DOPAMINE_ONLINE_MODE"), "p2p")
            self.assertEqual(env_p2p.get("DOPAMINE_STEAM_HELPER"), str(helper_bin))

            # Flatpak Steam running still blocks/falls back even when the host helper exists.
            probe_fp_steam = linux_platform.SteamClientProbe(
                lib=probe_helper.lib,
                lib_is_flatpak=False,
                flatpak_steam_running=True,
                flatpak_pid_isolated=True,
                self_flatpak_app_id="io.github.dopamine_apostols.DopamineBH",
                self_pid_isolated=True,
                host_steam_helper=helper_bin,
            )
            self.assertEqual(linux_platform.flatpak_steam_policy(probe_fp_steam, "official"), "offline")
            self.assertEqual(linux_platform.flatpak_steam_policy(probe_fp_steam, "p2p"), "abort")


class TestFlatpakPathSeparation(unittest.TestCase):
    """Read-only /app vs writable $XDG_DATA_HOME separation for Flatpak runs."""

    def test_is_flatpak_and_data_root_resolution(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            app_dir = d / "app"
            xdg_dir = d / "xdg-data"
            home_dir = d / "home"
            custom_data = d / "custom-data"
            fp_info = d / ".flatpak-info"

            # Outside Flatpak: data_root == base_root.
            self.assertFalse(paths.is_flatpak(env={}, flatpak_info=fp_info))
            self.assertEqual(paths.data_root(app_dir, env={}, flatpak_info=fp_info), app_dir)

            # Inside Flatpak via FLATPAK_ID: uses $XDG_DATA_HOME/DopamineBH.
            env_fp = {"FLATPAK_ID": "io.github.dopamine_apostols.DopamineBH", "XDG_DATA_HOME": str(xdg_dir)}
            self.assertTrue(paths.is_flatpak(env=env_fp, flatpak_info=fp_info))
            self.assertEqual(paths.data_root(app_dir, env=env_fp, flatpak_info=fp_info), (xdg_dir / "DopamineBH").resolve())

            # Inside Flatpak via /.flatpak-info without XDG_DATA_HOME: falls back to $HOME/.local/share/DopamineBH.
            fp_info.write_text("[Application]\nname=io.github.dopamine_apostols.DopamineBH\n", encoding="utf-8")
            self.assertTrue(paths.is_flatpak(env={}, flatpak_info=fp_info))
            self.assertEqual(
                paths.data_root(app_dir, env={"HOME": str(home_dir)}, flatpak_info=fp_info),
                (home_dir / ".local" / "share" / "DopamineBH").resolve(),
            )

            # Explicit DOPAMINE_DATA_DIR overrides everything.
            self.assertEqual(
                paths.data_root(app_dir, env={**env_fp, "DOPAMINE_DATA_DIR": str(custom_data)}, flatpak_info=fp_info),
                custom_data.resolve(),
            )

    def test_dopamine_config_mods_and_doctor_use_writable_data_root(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            app_dir = d / "readonly-app"
            data_dir = d / "writable-data"
            app_dir.mkdir()
            (data_dir / "build" / "mods-active").mkdir(parents=True)
            (data_dir / "ui-assets").mkdir(parents=True)

            info = paths.InstallInfo(
                root_dir=d, resources_dir=d, swf_path=d / "BrawlhallaAir.swf",
                swf_sha256="0" * 64, swf_size=100, game_version="11.02.96325",
                platform_kind="generic", has_steam_air=False, has_sound_engine=False,
            )

            env_override = {
                "FLATPAK_ID": "io.github.dopamine_apostols.DopamineBH",
                "DOPAMINE_DATA_DIR": str(data_dir),
            }
            with mock.patch.object(dopamine, "ROOT", app_dir), mock.patch.dict(os.environ, env_override, clear=False):
                self.assertEqual(dopamine.config_path(), data_dir.resolve() / "build" / "dopamine-config.json")
                dopamine.save_config(dict(dopamine.DEFAULT_CONFIG, fpsCap=180))
                self.assertTrue((data_dir / "build" / "dopamine-config.json").is_file())
                self.assertFalse((app_dir / "build").exists())
                self.assertEqual(dopamine.load_config()["fpsCap"], 180)

                launch_env = dopamine.build_launch_env(
                    info, data_dir / "build" / "storage", data_dir / "build" / "client",
                    dict(dopamine.DEFAULT_CONFIG), offline=True, seconds=None, shots=None,
                    log_file=data_dir / "boot.txt",
                )
                self.assertEqual(launch_env.get("DOPAMINE_MODS_DIR"), str(data_dir.resolve() / "build" / "mods-active"))
                self.assertEqual(launch_env.get("DOPAMINE_UI_DIR"), str(data_dir.resolve() / "ui-assets"))

                out = io.StringIO()
                with mock.patch.object(dopamine.paths, "find_installs", return_value=[]), \
                        contextlib.redirect_stdout(out):
                    rc = dopamine.cmd_doctor(argparse.Namespace(game=None))
                self.assertEqual(rc, 0)
                report = json.loads(out.getvalue())
                self.assertTrue(report["flatpak"])
                self.assertEqual(report["app_root"], str(app_dir))
                self.assertEqual(report["data_root"], str(data_dir.resolve()))
                self.assertEqual(report["toolchain"]["tools_dir"], str(data_dir.resolve() / ".tools"))

    def test_linux_flags_include_flatpak_app_prefix_when_present(self) -> None:
        lin = platforms.get_platform("Linux", "x86_64")
        real_is_dir = Path.is_dir

        def fake_is_dir(p: Path) -> bool:
            if p.as_posix() in ("/app/include", "/app/lib"):
                return True
            return real_is_dir(p)

        with mock.patch.object(Path, "is_dir", fake_is_dir), mock.patch.object(paths, "is_flatpak", return_value=True):
            self.assertIn("-I/app/include", lin.hashlink_base_flags(Path("/tmp/hl"), "x86_64"))
            self.assertIn("-I/app/include", lin.native_compile_flags(Path("/tmp/hl"), Path("/tmp/native")))
            lflags = lin.link_flags(Path("/tmp/out"))
            self.assertIn("-L/app/lib", lflags)
            self.assertIn("-Wl,-rpath,/app/lib", lflags)

        # Outside Flatpak (e.g. Docker /app), /app/include and /app/lib must NOT be injected.
        with mock.patch.object(Path, "is_dir", fake_is_dir), mock.patch.object(paths, "is_flatpak", return_value=False):
            self.assertNotIn("-I/app/include", lin.hashlink_base_flags(Path("/tmp/hl"), "x86_64"))
            self.assertNotIn("-I/app/include", lin.native_compile_flags(Path("/tmp/hl"), Path("/tmp/native")))
            lflags_host = lin.link_flags(Path("/tmp/out"))
            self.assertNotIn("-L/app/lib", lflags_host)
            self.assertNotIn("-Wl,-rpath,/app/lib", lflags_host)

    def test_steam_attest_sync_in_flatpak_does_not_write_readonly_source(self) -> None:
        from pipeline import build_client, steam_attest

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            app_root = d / "app"
            steam_c = app_root / "native" / "common" / "dopamine_steam.c"
            steam_c.parent.mkdir(parents=True)
            orig_c = (ROOT / "native" / "common" / "dopamine_steam.c").read_text(encoding="utf-8")
            steam_c.write_text(orig_c, encoding="utf-8")
            steam_c.chmod(0o444)
            try:
                info = paths.InstallInfo(
                    root_dir=d, resources_dir=d, swf_path=d / "BrawlhallaAir.swf",
                    swf_sha256="0" * 64, swf_size=100, game_version="11.02.96325",
                    platform_kind="windows", has_steam_air=True, has_sound_engine=False,
                )
                fake_rep_changed = {
                    "ok": True,
                    "kind": "windows",
                    "framework": str(d / "SteamAir.dll"),
                    "manifest": ["Brawlhalla.exe", "BrawlhallaAir.swf"],
                    "changed": True,
                    "written": False,
                    "lib": None,
                    "missing": [],
                }
                fake_rep_clean = dict(fake_rep_changed, changed=False)
                seen_override: list[Path | None] = []

                def fake_compile(*args, **kwargs):
                    seen_override.append(kwargs.get("steam_c_override"))
                    out_bin = d / "out" / platforms.current().client_binary_name
                    out_bin.parent.mkdir(parents=True, exist_ok=True)
                    out_bin.write_bytes(b"bin")
                    return out_bin

                with mock.patch.object(build_client, "ROOT", app_root), \
                        mock.patch.object(paths, "is_flatpak", return_value=True), \
                        mock.patch.object(steam_attest, "sync_install", return_value=fake_rep_changed) as m_sync, \
                        mock.patch.object(toolchain, "ensure_haxelib_shim"), \
                        mock.patch.object(build_client, "ensure_hashlink_libs", return_value=(d, d / "a", d / "b")), \
                        mock.patch.object(build_client, "build_native_helpers", return_value={}), \
                        mock.patch.object(build_client, "stage_work_tree", return_value="11.02.96325"), \
                        mock.patch.object(build_client, "decompile_and_bridge", return_value={}), \
                        mock.patch.object(build_client, "convert_to_haxe_and_heaps", return_value=(d, d, d, d)), \
                        mock.patch.object(build_client, "assemble_official_overlay", return_value=d), \
                        mock.patch.object(build_client, "compile_hlc_and_link", side_effect=fake_compile), \
                        mock.patch.object(paths, "find_installs", return_value=[info]), \
                        contextlib.redirect_stdout(io.StringIO()):
                    # Run twice to ensure read-only mode bits on steam_c never poison gen_c or block overwrites.
                    build_client.build_all(work_dir=d / "work", out_dir=d / "out")
                    build_client.build_all(work_dir=d / "work", out_dir=d / "out")

                self.assertEqual(m_sync.call_count, 2)
                self.assertFalse(m_sync.call_args.kwargs["write"])
                self.assertEqual(steam_c.read_text(encoding="utf-8"), orig_c)
                self.assertEqual(len(seen_override), 2)
                gen_c = seen_override[1]
                self.assertIsNotNone(gen_c)
                assert gen_c is not None
                self.assertTrue(gen_c.is_file())
                self.assertEqual(steam_attest.parse_c_manifest(c_path=gen_c, kind="windows"), ["Brawlhalla.exe", "BrawlhallaAir.swf"])

                # A subsequent clean build must remove stale out/generated/dopamine_steam.c.
                with mock.patch.object(build_client, "ROOT", app_root), \
                        mock.patch.object(paths, "is_flatpak", return_value=True), \
                        mock.patch.object(steam_attest, "sync_install", return_value=fake_rep_clean), \
                        mock.patch.object(toolchain, "ensure_haxelib_shim"), \
                        mock.patch.object(build_client, "ensure_hashlink_libs", return_value=(d, d / "a", d / "b")), \
                        mock.patch.object(build_client, "build_native_helpers", return_value={}), \
                        mock.patch.object(build_client, "stage_work_tree", return_value="11.02.96325"), \
                        mock.patch.object(build_client, "decompile_and_bridge", return_value={}), \
                        mock.patch.object(build_client, "convert_to_haxe_and_heaps", return_value=(d, d, d, d)), \
                        mock.patch.object(build_client, "assemble_official_overlay", return_value=d), \
                        mock.patch.object(build_client, "compile_hlc_and_link", side_effect=fake_compile), \
                        mock.patch.object(paths, "find_installs", return_value=[info]), \
                        contextlib.redirect_stdout(io.StringIO()):
                    build_client.build_all(work_dir=d / "work", out_dir=d / "out")

                self.assertIsNone(seen_override[2])
                self.assertFalse(gen_c.exists())
            finally:
                try:
                    steam_c.chmod(0o644)
                except OSError:
                    pass

class TestHybridGpuOffload(unittest.TestCase):
    """Linux: on a hybrid laptop, render on the dedicated GPU (PRIME render offload)."""

    # (node, PCI slot, PCI id, driver, PCI class, dev major:minor)
    INTEL_IGPU = ("card1", "0000:00:02.0", "8086:46A3", "i915", "30000", "226:1")
    NVIDIA_DGPU = ("card0", "0000:01:00.0", "10DE:28A0", "nvidia", "30200", "226:0")
    AMD_DGPU = ("card0", "0000:03:00.0", "1002:73DF", "amdgpu", "30000", "226:0")

    def _sysfs(self, d: Path, *cards: tuple[str, ...], tagged: tuple[str, ...] = ()) -> tuple[Path, Path]:
        sysfs, udev = d / "sys", d / "run" / "udev"
        drm = sysfs / "class" / "drm"
        for node, slot, pci_id, driver, pci_class, devnum in cards:
            dev = drm / node / "device"
            dev.mkdir(parents=True)
            (dev / "uevent").write_text(
                f"DRIVER={driver}\nPCI_CLASS={pci_class}\nPCI_ID={pci_id}\nPCI_SLOT_NAME={slot}\n",
                encoding="utf-8",
            )
            (drm / node / "dev").write_text(devnum + "\n", encoding="utf-8")
            (drm / f"{node}-DP-1").mkdir()  # connectors are not GPUs
        (drm / "renderD128").mkdir()
        simpledrm = drm / "card9" / "device"  # firmware framebuffer: no PCI slot
        simpledrm.mkdir(parents=True)
        (simpledrm / "uevent").write_text("DRIVER=simple-framebuffer\n", encoding="utf-8")
        tag_dir = udev / "tags" / linux_platform.SWITCHEROO_DISCRETE_TAG
        tag_dir.mkdir(parents=True)
        (tag_dir / "+drm:card0-DP-1").write_text("", encoding="utf-8")
        for devnum in tagged:
            (tag_dir / f"c{devnum}").write_text("", encoding="utf-8")
        return sysfs, udev

    @staticmethod
    def _gpu(slot: str, driver: str, discrete: bool, pci_id: str = "0000:0000") -> linux_platform.DrmGpu:
        return linux_platform.DrmGpu(card="card0", slot=slot, pci_id=pci_id, driver=driver, discrete=discrete)

    def _extras(self, gpus, *, env: dict[str, str] | None = None, cfg: dict | None = None):
        env = dict(env or {})
        out = io.StringIO()
        with mock.patch.object(linux_platform, "list_drm_gpus", return_value=gpus) as lister, \
                contextlib.redirect_stdout(out):
            platforms.get_platform("Linux", "x86_64").launch_env_extras(
                Path("/res"), Path("/client"), env, offline=True, cfg=cfg if cfg is not None else {},
            )
        return env, out.getvalue(), lister

    @unittest.skipIf(os.name == "nt", "udev tag files are named c<major>:<minor>, not a valid Windows name")
    def test_reads_optimus_laptop_from_sysfs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            gpus = _real_list_drm_gpus(*self._sysfs(Path(td), self.NVIDIA_DGPU, self.INTEL_IGPU))
        self.assertEqual([(g.card, g.slot, g.driver, g.discrete) for g in gpus], [
            ("card0", "0000:01:00.0", "nvidia", True),   # "3D controller" class still counts
            ("card1", "0000:00:02.0", "i915", False),
        ])
        self.assertEqual(gpus[0].vendor_name, "NVIDIA")

    @unittest.skipIf(os.name == "nt", "udev tag files are named c<major>:<minor>, not a valid Windows name")
    def test_amd_dgpu_needs_switcheroo_verdict(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            gpus = _real_list_drm_gpus(*self._sysfs(Path(td), self.AMD_DGPU, self.INTEL_IGPU, tagged=("226:0",)))
        self.assertEqual([(g.driver, g.discrete) for g in gpus], [("amdgpu", True), ("i915", False)])
        with tempfile.TemporaryDirectory() as td:
            # Without it, an amdgpu card may be an APU's iGPU: never claim it is dedicated.
            gpus = _real_list_drm_gpus(*self._sysfs(Path(td), self.AMD_DGPU, self.INTEL_IGPU))
        self.assertEqual([(g.driver, g.discrete) for g in gpus], [("amdgpu", False), ("i915", False)])

    def test_missing_sysfs_means_no_gpus(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(_real_list_drm_gpus(Path(td) / "sys", Path(td) / "udev"), [])

    def test_pick_only_offloads_hybrid_machines(self) -> None:
        igpu = self._gpu("0000:00:02.0", "i915", False)
        nvidia = self._gpu("0000:01:00.0", "nvidia", True)
        arc = self._gpu("0000:03:00.0", "i915", True)
        radeon = self._gpu("0000:05:00.0", "amdgpu", True)
        pick = linux_platform.pick_dedicated_gpu
        self.assertIs(pick([igpu, nvidia]), nvidia)
        self.assertIs(pick([nvidia, igpu]), nvidia)
        self.assertIs(pick([igpu, arc]), arc)
        self.assertIs(pick([igpu, radeon, nvidia]), nvidia)  # several: lowest PCI slot
        self.assertIsNone(pick([igpu]))             # iGPU-only laptop
        self.assertIsNone(pick([nvidia]))           # desktop, one card
        self.assertIsNone(pick([radeon, nvidia]))   # desktop, no iGPU to move off
        self.assertIsNone(pick([]))

    def test_prime_variables_depend_on_driver(self) -> None:
        nv = linux_platform.prime_offload_env(self._gpu("0000:01:00.0", "nvidia", True))
        self.assertEqual(nv, {
            "__NV_PRIME_RENDER_OFFLOAD": "1",
            "__GLX_VENDOR_LIBRARY_NAME": "nvidia",
            "__VK_LAYER_NV_optimus": "NVIDIA_only",
        })
        # DRI_PRIME on the proprietary driver would yield zink, not NVIDIA's own GL.
        self.assertNotIn("DRI_PRIME", nv)
        mesa = linux_platform.prime_offload_env(self._gpu("0000:03:00.0", "amdgpu", True))
        self.assertEqual(mesa, {"DRI_PRIME": "pci-0000_03_00_0"})

    def test_launch_env_offloads_to_dedicated_gpu(self) -> None:
        gpus = [self._gpu("0000:00:02.0", "i915", False, "8086:46A3"),
                self._gpu("0000:01:00.0", "nvidia", True, "10DE:28A0")]
        env, out, _ = self._extras(gpus)
        self.assertEqual(env.get("__NV_PRIME_RENDER_OFFLOAD"), "1")
        self.assertEqual(env.get("__GLX_VENDOR_LIBRARY_NAME"), "nvidia")
        self.assertIn("gpu: hybrid graphics: rendering on the dedicated NVIDIA GPU (10DE:28A0", out)

    def test_launch_env_keeps_gpu_chosen_by_environment(self) -> None:
        for preset in ({"DRI_PRIME": "0"}, {"__NV_PRIME_RENDER_OFFLOAD": "1", "__GLX_VENDOR_LIBRARY_NAME": "nvidia"}):
            with self.subTest(preset=preset):
                env, out, lister = self._extras([], env=preset)
                self.assertEqual({k: env[k] for k in preset}, preset)
                self.assertEqual(set(env) & set(linux_platform.PRIME_ENV_KEYS), set(preset))
                lister.assert_not_called()
                self.assertIn("keeping the GPU the environment picked", out)

    def test_launch_env_toggle_off_keeps_system_gpu(self) -> None:
        gpus = [self._gpu("0000:00:02.0", "i915", False), self._gpu("0000:01:00.0", "nvidia", True)]
        env, out, lister = self._extras(gpus, cfg={"linux": {"preferDedicatedGpu": False}})
        self.assertFalse(set(env) & {"DRI_PRIME", "__NV_PRIME_RENDER_OFFLOAD", "__GLX_VENDOR_LIBRARY_NAME"})
        lister.assert_not_called()
        self.assertEqual(out, "")
        self.assertIs(dopamine.DEFAULT_CONFIG["linux"]["preferDedicatedGpu"], True)

class TestToolchainDoctor(unittest.TestCase):
    def test_doctor_shape(self) -> None:
        doc = toolchain.doctor()
        for key in ("os", "arch", "haxe", "java", "ffdec", "clang"):
            self.assertIn(key, doc)

    def test_ffdec_version_pinned(self) -> None:
        self.assertEqual(toolchain.FFDEC_VERSION, "26.2.1")

    def test_hashlink_native_builder_symbol_and_sdl2_flags(self) -> None:
        self.assertTrue(callable(hashlink_patch.build_native_hl_static))
        self.assertTrue(callable(hashlink_patch._cc_supports_flag))
        patch_src = (ROOT / "pipeline" / "hashlink_patch.py").read_text(encoding="utf-8")
        self.assertIn("-fzero-init-padding-bits=all", patch_src)
        self.assertIn(".patch-stamp", patch_src)
        build_src = (ROOT / "pipeline" / "build_client.py").read_text(encoding="utf-8")
        self.assertIn("    hashlink_patch.build_native_hl_static(hl_src, out)", build_src)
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


if __name__ == "__main__":
    unittest.main()
