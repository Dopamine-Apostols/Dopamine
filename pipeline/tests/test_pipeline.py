"""Unit tests for DopamineBH pipeline: discovery, symbol bridge, HashLink patches, and launch config."""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import dopamine
from pipeline import hashlink_patch, paths, platforms, symbol_bridge, toolchain
from pipeline.platforms import linux as linux_platform

# The real sysfs reader, for TestHybridGpuOffload. setUpModule pins the module attribute below.
_real_list_drm_gpus = linux_platform.list_drm_gpus
_gpu_pin = mock.patch.object(linux_platform, "list_drm_gpus", return_value=[])


def setUpModule() -> None:
    # Every Linux launch env built here would otherwise read this machine's /sys and pick up
    # PRIME offload variables on a hybrid laptop. Tests that need GPUs patch their own list.
    _gpu_pin.start()


def tearDownModule() -> None:
    _gpu_pin.stop()


def _native_steam_probe() -> linux_platform.SteamClientProbe:
    """A host with native Steam: keeps online-mode tests independent of the machine running them."""
    return linux_platform.SteamClientProbe(
        lib=Path("/native/Steam/linux64/steamclient.so"),
        lib_is_flatpak=False,
        flatpak_steam_running=False,
        flatpak_pid_isolated=False,
    )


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


class TestSymbolBridge(unittest.TestCase):
    def _make_sym(self, path: Path, cls_orig: str, cls_ren: str, mem_orig: str, mem_ren: str, f_orig: str, f_ren: str) -> None:
        data = {
            "blocks": [
                {
                    "index": 0,
                    "classes": [[1, cls_orig, cls_ren]],
                    "members": [
                        ["instance", 1, "method", mem_orig, mem_ren, "", 0],
                        ["instance", 1, "slot", f_orig, f_ren, "", 1],
                    ],
                    "methods": [[0, "method", "instance", 1, mem_orig, mem_ren, 0]],
                    "strings": [[10, f_orig, f_ren]],
                    "namespaces": [],
                }
            ]
        }
        path.write_text(json.dumps(data), encoding="utf-8")

    def test_bridge_across_different_obfuscator_seeds(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            ref_sym = d / "ref.json"
            loc_sym = d / "loc.json"
            # Intentionally use completely different obfuscated strings AND different FFDec numbers!
            self._make_sym(ref_sym, "_-WinCls", "class_10", "_-WinMem", "method_20", "_-WinVar", "var_30")
            self._make_sym(loc_sym, "_-MacCls", "class_99", "_-MacMem", "method_88", "_-MacVar", "var_77")

            r2l = symbol_bridge.build_ref_to_local(ref_sym, loc_sym)
            self.assertEqual(r2l, {"class_10": "class_99", "method_20": "method_88", "var_30": "var_77"})
            self.assertEqual(
                symbol_bridge.translate_ffdec_text("Class_10.method_20(var_30)", r2l),
                "Class_99.method_88(var_77)",
            )

            ref_aliases = d / "ref.aliases.json"
            ref_aliases.write_text(
                json.dumps({
                    "schema_version": 1,
                    "game_version": "11.01.36",
                    "aliases": [
                        {"renamed": "class_10", "original": "_-WinCls", "alias": "HeroMgr", "kind": "class"},
                        {"renamed": "class_10.method_20", "original": "_-WinCls._-WinMem", "alias": "tick", "kind": "method"},
                    ],
                }),
                encoding="utf-8",
            )
            bridged, ok, skipped = symbol_bridge.bridge_aliases(ref_sym, ref_aliases, loc_sym, "11.01.17529", set())
            self.assertEqual((ok, skipped), (2, 0))
            self.assertEqual(bridged["aliases"][0]["renamed"], "class_99")
            self.assertEqual(bridged["aliases"][0]["original"], "_-MacCls")
            self.assertEqual(bridged["aliases"][1]["renamed"], "class_99.method_88")
            self.assertEqual(bridged["aliases"][1]["original"], "_-MacCls._-MacMem")

            ref_vnames = d / "10.11_to_ref.json"
            ref_vnames.write_text(
                json.dumps({"from": "10.11", "to": "11.01.36", "carried": {"class_1": "class_10", "class_2": "Entity"}, "missing": {}}),
                encoding="utf-8",
            )
            vn, mapped, dropped = symbol_bridge.bridge_version_names(ref_vnames, r2l, "11.01.17529")
            self.assertEqual((mapped, dropped), (2, 0))
            self.assertEqual(vn["carried"]["class_1"], "class_99")
            self.assertEqual(vn["carried"]["class_2"], "Entity")

            ref_rec = d / "rec.json"
            ref_rec.write_text(
                json.dumps({
                    "class_10.method_20.as": {
                        "class": "class_10",
                        "method": "method_20",
                        "lines": [["   ", 0], "   var x = var_30;"],
                        "trailing_newline": True,
                    }
                }),
                encoding="utf-8",
            )
            rec = symbol_bridge.bridge_recovered_edits(ref_rec, r2l, bridged)
            self.assertIn("HeroMgr.tick.as", rec)
            self.assertEqual(rec["HeroMgr.tick.as"]["lines"][1], "   var x = var_77;")

    def test_obfuscated_collision_ignored_while_public_shifts_align(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            ref_sym = d / "ref.json"
            loc_sym = d / "loc.json"
            ref_sym.write_text(json.dumps({
                "blocks": [{
                    "index": 0,
                    "classes": [[1, "_-WinCls", "class_10"]],
                    "members": [
                        ["instance", 1, "method", "_-A", "method_10", "", 0],
                        ["instance", 1, "method", "_-B", "method_20", "", 1],
                        ["instance", 1, "slot", "_-X", "var_30", "", 0],
                        ["instance", 1, "slot", "mPub", "mPub", "", 0],
                    ],
                    "methods": [
                        [0, "method", "instance", 1, "_-A", "method_10", 0],
                        [1, "method", "instance", 1, "_-B", "method_20", 1],
                    ],
                    "strings": [],
                    "namespaces": [],
                }]
            }), encoding="utf-8")
            loc_sym.write_text(json.dumps({
                "blocks": [{
                    "index": 0,
                    "classes": [[1, "_-MacCls", "class_10"]],
                    "members": [
                        ["instance", 1, "method", "_-B", "method_10", "", 0],
                        ["instance", 1, "method", "_-C", "method_20", "", 1],
                        ["instance", 1, "slot", "_-Z", "var_99", "", 0],
                        ["instance", 1, "slot", "_-Y", "var_31", "", 0],
                        ["instance", 1, "slot", "mPub", "mPub", "", 0],
                    ],
                    "methods": [
                        [0, "method", "instance", 1, "_-B", "method_10", 0],
                        [1, "method", "instance", 1, "_-C", "method_20", 1],
                    ],
                    "strings": [],
                    "namespaces": [],
                }]
            }), encoding="utf-8")

            r2l = symbol_bridge.build_ref_to_local(ref_sym, loc_sym)
            self.assertEqual(r2l["method_10"], "method_10")
            self.assertEqual(r2l["method_20"], "method_20")
            self.assertEqual(r2l["mPub"], "mPub")
            self.assertEqual(r2l["var_30"], "var_31")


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

    def _probe(self, *, flatpak_lib: bool = True, running: bool = True, isolated: bool = True):
        return linux_platform.SteamClientProbe(
            lib=Path("/h") / (self.FLATPAK_LIB if flatpak_lib else self.NATIVE_LIB),
            lib_is_flatpak=flatpak_lib,
            flatpak_steam_running=running,
            flatpak_pid_isolated=isolated,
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


class TestRankedPreviewHooks(unittest.TestCase):
    def test_ranked_1v1_preview_hooks_are_wired(self) -> None:
        sys.path.insert(0, str(ROOT / "engine" / "tools"))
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
        haxe_bin = ROOT / ".tools" / "haxe" / ("haxe.exe" if sys.platform == "win32" else "haxe")
        if not haxe_bin.exists():
            self.skipTest("portable haxe not installed")
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            for rel, code in {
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
                "TestRankedMain.hx": """
import bh.platform.RankedLine;
import bh.platform.RankedStats;

class TestRankedMain {
    static function assertEq(a:Dynamic, b:Dynamic, msg:String) {
        if (a != b) throw msg + ": expected " + Std.string(b) + ", got " + Std.string(a);
    }

    static function main() {
        // 1. v1 payload with region_ranks populated + played legend
        var godly = haxe.Json.parse('{"brawlhalla_id":5156845,"name":"LGN | Godly","games":220,"wins":197,"rating":2728,"peak_rating":2738,"region":"EU","region_ranks":[{"region":"US-E","rank":99},{"region":"EU","rank":1}],"global_rank":18,"legends":[{"legend_id":39,"games":139,"wins":129,"rating":2617,"peak_rating":2617,"tier":"Diamond"}]}');
        var l1 = new RankedLine();
        l1.userId = 5156845;
        l1.legendId = 39;
        RankedStats.apply(l1, godly);
        assertEq(l1.games, 220, "games");
        assertEq(l1.wins, 197, "wins");
        assertEq(l1.peak, 2738, "peak");
        assertEq(l1.elo, 2728, "elo");
        assertEq(l1.rank, 1, "matching region rank");
        assertEq(l1.legendGames, 139, "legend games");
        assertEq(l1.legendWins, 129, "legend wins");
        assertEq(l1.legendLosses(), 10, "legend losses");
        assertEq(l1.legendElo, 2617, "legend elo");
        assertEq(l1.legendStar, 31, "legend diamond star");
        assertEq(l1.complete(), true, "complete");

        // 2. v1 payload with empty region_ranks -> global_rank fallback, unplayed legend, optional top-level tier
        var otsh = haxe.Json.parse('{"brawlhalla_id":4423461,"games":894,"wins":604,"rating":2758,"peak_rating":2768,"tier":"Valhallan","region":"EU","region_ranks":[],"global_rank":11,"legends":[{"legend_id":10,"games":3,"wins":3,"rating":1061,"tier":"Bronze 4"}]}');
        var l2 = new RankedLine();
        l2.userId = 4423461;
        l2.legendId = 99;
        RankedStats.apply(l2, otsh);
        assertEq(l2.rank, 11, "global_rank fallback");
        assertEq(l2.star, 50, "valhallan tier parsed when present");
        assertEq(l2.legendGames, 0, "unplayed legend marked 0");
        assertEq(l2.complete(), true, "complete with unplayed legend");

        // 3. TTL cache hit, expiry, and wrap safety
        RankedStats.cachePut(42, otsh, 10000);
        assertEq(RankedStats.cacheGet(42, 50000) != null, true, "cache hit within TTL");
        assertEq(RankedStats.cacheGet(42, 100000), null, "cache expired at 90s");
        assertEq(RankedStats.cacheGet(42, 10000), null, "evicted entry stays gone");

        // 4. v1 Ranked 2v2 teams payload (reversed IDs, null tier, empty region_ranks -> global_rank, new duo fallback)
        var teamsJson = haxe.Json.parse('{"brawlhalla_id":2768493,"teams":{"ranked_2v2":[{"brawlhalla_id_one":2768493,"brawlhalla_id_two":14615301,"rating":2856,"peak_rating":2879,"tier":null,"wins":277,"games":336,"region":"EU","region_ranks":[],"global_rank":2},{"brawlhalla_id_one":1766641,"brawlhalla_id_two":2768493,"rating":2714,"peak_rating":2724,"tier":null,"wins":412,"games":594,"region":"EU","region_ranks":[{"region":"EU","rank":7}],"global_rank":18}]}}');
        var t1 = new RankedLine();
        t1.isTeam = true;
        t1.userId = 2768493;
        t1.teammateId = 14615301;
        RankedStats.applyTeam(t1, teamsJson);
        assertEq(t1.elo, 2856, "team1 elo");
        assertEq(t1.peak, 2879, "team1 peak");
        assertEq(t1.wins, 277, "team1 wins");
        assertEq(t1.games, 336, "team1 games");
        assertEq(t1.rank, 2, "team1 global_rank fallback");
        assertEq(t1.inPlacement(), false, "2v2 team not in placement");
        assertEq(t1.complete(), true, "team1 complete");

        var t2 = new RankedLine();
        t2.isTeam = true;
        t2.userId = 2768493;
        t2.teammateId = 1766641;
        RankedStats.applyTeam(t2, teamsJson);
        assertEq(t2.elo, 2714, "reversed-id team elo");
        assertEq(t2.rank, 7, "reversed-id team region rank");

        var tNew = new RankedLine();
        tNew.isTeam = true;
        tNew.userId = 2768493;
        tNew.teammateId = 99999999;
        RankedStats.applyTeam(tNew, teamsJson);
        assertEq(tNew.games, 0, "new duo games");
        assertEq(tNew.elo, 750, "new duo default elo");
        assertEq(tNew.rank, 0, "new duo rank");
        assertEq(tNew.complete(), true, "new duo complete");

        // 5. Unranked/private 1v1 hides Elo stake, ignores preview eloRating, and parses patch-proof fields
        var coreStub:Dynamic = {method_7571: function(a:Dynamic, b:Bool) return a.mCharName, method_8490: function(p:Dynamic, u:Int) return null, mHeroRatingHash: null};
        var pStub:Dynamic = {userID: 5156845, eloRating: 9999, clanName: {mCharName: "CLAN"}, var_6446: {mCharName: "Opp"}, var_2890: new HeroData(39)};
        var casual = RankedStats.fromPreview(coreStub, pStub, false);
        assertEq(casual.name, "Opp", "casual reads non-clan mCharName");
        assertEq(casual.legendId, 39, "casual reads HeroData var_* id");
        assertEq(casual.elo, 0, "casual ignores preview eloRating");
        assertEq(casual.showStake, false, "casual hides stake");
        casual.elo = 1600;
        casual.opponentElo = 1600;
        assertEq(casual.canPredict(), false, "casual never predicts Elo delta");
        assertEq(RankedStats.parseIntLabel("Hero ID: 35\\nRating: 2103\\nWins: 693\\nBestRating:2160", "Rating:"), 2103, "parseIntLabel rating");
        assertEq(RankedStats.parseIntLabel("Games: 12, Wins: 9\\n", "Wins:"), 9, "parseIntLabel wins");

        RankedStats.teamCachePut(2768493, teamsJson, 1000);
        assertEq(RankedStats.teamCacheGet(2768493, 20000) != null, true, "team cache hit");
        assertEq(RankedStats.teamCacheGet(2768493, 91000), null, "team cache expired");

        // 6. fromTeamPreview calls 3-arg method_4626 and falls back to mBestThreeTeams
        var called3Args = false;
        var teamCoreStub:Dynamic = {
            method_7571: function(a:Dynamic, b:Bool) return a.mCharName,
            method_4626: function(a:Int, b:Int, c:Int) {
                called3Args = true;
                return {games: 40, bestRating: 2150, rank: 12, starRating: 31, eloRating: 2100, toString: function() return "Wins: 25"};
            },
            mBestThreeTeams: null
        };
        var tp1:Dynamic = {userID: 100, var_6446: {mCharName: "Alice"}};
        var tp2:Dynamic = {userID: 200, var_6446: {mCharName: "Bob"}};
        var localTeam = RankedStats.fromTeamPreview(teamCoreStub, tp1, tp2);
        assertEq(called3Args, true, "fromTeamPreview calls 3-arg method_4626");
        assertEq(localTeam.elo, 2100, "local team elo");
        assertEq(localTeam.peak, 2150, "local team peak");
        assertEq(localTeam.wins, 25, "local team wins");
        assertEq(localTeam.games, 40, "local team games");

        var bestThreeCoreStub:Dynamic = {
            method_7571: function(a:Dynamic, b:Bool) return a.mCharName,
            method_4626: function(a:Int, b:Int, c:Int) return null,
            mBestThreeTeams: [
                {userID: 200, userIDTwo: 100, games: 15, rank: 5, starRating: 31, eloRating: 2300, bestRating: 0, toString: function() return "Wins: 11"}
            ]
        };
        var fallbackTeam = RankedStats.fromTeamPreview(bestThreeCoreStub, tp1, tp2);
        assertEq(fallbackTeam.elo, 2300, "mBestThreeTeams fallback elo");
        assertEq(fallbackTeam.peak, 2300, "mBestThreeTeams fallback peak clamped to elo");
        assertEq(fallbackTeam.wins, 11, "mBestThreeTeams fallback wins");
        assertEq(fallbackTeam.games, 15, "mBestThreeTeams fallback games");
        assertEq(fallbackTeam.complete(), true, "mBestThreeTeams fallback complete");

        // 7. applyTeam handles empty teams / null ranked_2v2 as new team
        var emptyTeams = new RankedLine();
        emptyTeams.isTeam = true;
        emptyTeams.userId = 111;
        emptyTeams.teammateId = 222;
        assertEq(RankedStats.applyTeam(emptyTeams, haxe.Json.parse('{"brawlhalla_id":111,"teams":{}}')), false, "empty teams returns false");
        assertEq(emptyTeams.elo, 750, "empty teams default elo");
        assertEq(emptyTeams.games, 0, "empty teams games");

        var nullRanked = new RankedLine();
        nullRanked.isTeam = true;
        nullRanked.userId = 111;
        nullRanked.teammateId = 222;
        assertEq(RankedStats.applyTeam(nullRanked, haxe.Json.parse('{"brawlhalla_id":111,"teams":{"ranked_2v2":null}}')), false, "null ranked_2v2 returns false");
        assertEq(nullRanked.elo, 750, "null ranked_2v2 default elo");
        assertEq(nullRanked.games, 0, "null ranked_2v2 games");

        // 8. apply ignores "Unranked" tier when rating > 0 and clamps peak when peak_rating == 0
        var unrankedTierLine = new RankedLine();
        RankedStats.apply(unrankedTierLine, haxe.Json.parse('{"games":10,"wins":6,"rating":1650,"peak_rating":0,"tier":"Unranked","region_ranks":[],"global_rank":0}'));
        assertEq(unrankedTierLine.star, -1, "Unranked tier does not set star=0");
        assertEq(unrankedTierLine.tierStar() > 0, true, "tierStar falls back to elo");
        assertEq(unrankedTierLine.peak, 1650, "peak clamped to elo when peak_rating is 0");

        // 9. fetchTeam fallback to teammateId on 404 or missing pair, new duo, and failure
        var pairPayload = '{"brawlhalla_id":402,"teams":{"ranked_2v2":[{"brawlhalla_id_one":401,"brawlhalla_id_two":402,"rating":2120,"peak_rating":2140,"tier":"Diamond","wins":30,"games":45,"region":"EU","region_ranks":[{"region":"EU","rank":99}],"global_rank":400}]}}';
        var emptyPayload = '{"brawlhalla_id":501,"teams":{"ranked_2v2":[]}}';

        // 9a. userId returns 404, teammateId returns 200 with pair
        flash.net.URLLoader.handler = function(url:String) {
            if (url.indexOf("401") >= 0) return {status: 404, body: "Player teams not found"};
            return {status: 200, body: pairPayload};
        };
        var f1 = new RankedLine();
        f1.isTeam = true;
        f1.userId = 401;
        f1.teammateId = 402;
        var f1Done = false;
        RankedStats.fetch(f1, function() f1Done = true);
        assertEq(f1Done, true, "404->200 done");
        assertEq(f1.status, "", "404->200 status");
        assertEq(f1.elo, 2120, "404->200 elo");

        // 9b. userId returns 200 without pair, teammateId returns 200 with pair
        flash.net.URLLoader.handler = function(url:String) {
            if (url.indexOf("411") >= 0) return {status: 200, body: emptyPayload};
            return {status: 200, body: pairPayload.split("401").join("411").split("402").join("412")};
        };
        var f2 = new RankedLine();
        f2.isTeam = true;
        f2.userId = 411;
        f2.teammateId = 412;
        var f2Done = false;
        RankedStats.fetch(f2, function() f2Done = true);
        assertEq(f2Done, true, "200(miss)->200(hit) done");
        assertEq(f2.status, "", "200(miss)->200(hit) status");
        assertEq(f2.elo, 2120, "200(miss)->200(hit) elo");

        // 9c. userId returns 200 without pair, teammateId returns 404 -> new team
        flash.net.URLLoader.handler = function(url:String) {
            if (url.indexOf("501") >= 0) return {status: 200, body: emptyPayload};
            return {status: 404, body: "Player teams not found"};
        };
        var f3 = new RankedLine();
        f3.isTeam = true;
        f3.userId = 501;
        f3.teammateId = 502;
        var f3Done = false;
        RankedStats.fetch(f3, function() f3Done = true);
        assertEq(f3Done, true, "200(miss)+404 done");
        assertEq(f3.status, "", "200(miss)+404 status");
        assertEq(f3.elo, 750, "200(miss)+404 new team elo");
        assertEq(f3.games, 0, "200(miss)+404 new team games");

        // 9d. both fail with HTTP errors (retried=true) -> status failed
        flash.net.URLLoader.handler = function(url:String) {
            return {status: 503, body: "Service Unavailable"};
        };
        var f4 = new RankedLine();
        f4.isTeam = true;
        f4.userId = 601;
        f4.teammateId = 602;
        var f4Done = false;
        RankedStats.fetch(f4, function() f4Done = true, true);
        assertEq(f4Done, true, "both fail done");
        assertEq(f4.status, "failed", "both fail status");
    }
}
""",
            }.items():
                p = d / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(code, encoding="utf-8")
            res = subprocess.run(
                [
                    str(haxe_bin),
                    "-cp", str(ROOT / "engine" / "official" / "runtime"),
                    "-cp", str(d),
                    "--macro", "allowPackage('flash')",
                    "--main", "TestRankedMain",
                    "--interp",
                ],
                capture_output=True,
                text=True,
                env={**__import__("os").environ, "HAXE_STD_PATH": str(haxe_bin.parent / "std")},
            )
            self.assertEqual(res.returncode, 0, f"Haxe test failed:\n{res.stdout}\n{res.stderr}")


class TestProfileAnalyzer(unittest.TestCase):
    def test_profile_analyzer_hooks_and_ffdec_free_anchors(self) -> None:
        sys.path.insert(0, str(ROOT / "engine" / "tools"))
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
        haxe_bin = ROOT / ".tools" / "haxe" / ("haxe.exe" if sys.platform == "win32" else "haxe")
        if not haxe_bin.exists():
            self.skipTest("portable haxe not installed")
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            for rel, code in {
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
                "TestProfileMain.hx": """
import bh.platform.ProfileStats;
import bh.platform.RankedStats;

class TestProfileMain {
    static function assertEq(a:Dynamic, b:Dynamic, msg:String) {
        if (a != b) throw msg + ": expected " + Std.string(b) + ", got " + Std.string(a);
    }

    static function assertTrue(cond:Bool, msg:String) {
        if (!cond) throw msg + ": expected true";
    }

    static function main() {
        // 1. Legacy concatenated fields + stringified numbers + weapon aggregation across 2 legends sharing Hammer
        var allLegacy = '{"brawlhalla_id":777,"name":"VikingPro","level":100,"xp":999999,"xp_percentage":0.75,"games":120,"wins":78,"matchtime":"36000","kos":310,"falls":155,"suicides":5,"teamkos":2,"damagedealt":"95000","damagetaken":"60000","damagebomb":"1200","kobomb":4,"damagemine":600,"komine":2,"legends":[{"legend_id":3,"legend_name_key":"bodvar","level":42,"xp":50000,"xp_percentage":0.5,"games":80,"wins":54,"matchtime":24000,"kos":210,"falls":100,"suicides":3,"teamkos":1,"damagedealt":"64000","damagetaken":"40000","damageweaponone":"28000","damageweapontwo":"30000","koweaponone":95,"koweapontwo":100,"timeheldweaponone":10000,"timeheldweapontwo":11000,"damageunarmed":"4000","kounarmed":10,"damagethrownitem":"1500","kothrownitem":3,"damagegadgets":500,"kogadgets":2},{"legend_id":4,"legend_name_key":"cassidy","level":20,"xp":12000,"xp_percentage":0.2,"games":40,"wins":24,"matchtime":12000,"kos":100,"falls":55,"suicides":2,"teamkos":1,"damagedealt":"31000","damagetaken":"20000","damageweaponone":"16000","damageweapontwo":"12000","koweaponone":50,"koweapontwo":40,"timeheldweaponone":5000,"timeheldweapontwo":4000,"damageunarmed":"2000","kounarmed":6,"damagethrownitem":"1000","kothrownitem":4,"damagegadgets":0,"kogadgets":0}]}';

        // 2. Snake_case fields check as well
        var allSnake = '{"brawlhalla_id":888,"name":"SnakeCase","level":50,"xp":40000,"xp_percent":0.4,"games":10,"wins":6,"match_time":1800,"kos":25,"falls":15,"suicides":1,"team_kos":0,"damage_dealt":5000,"damage_taken":3500,"damage_spikeball":400,"ko_spikeball":1,"legends":[{"legend_id":3,"legend_name_key":"bodvar","level":10,"games":10,"wins":6,"match_time":1800,"kos":25,"falls":15,"damage_dealt":5000,"damage_taken":3500,"damage_weapon_one":2500,"damage_weapon_two":2000,"ko_weapon_one":12,"ko_weapon_two":10,"time_held_weapon_one":800,"time_held_weapon_two":700,"damage_unarmed":300,"ko_unarmed":2,"damage_thrown_item":200,"ko_thrown_item":1}]}';
        var pSnake = new ProfileData(888, "");
        ProfileStats.applyAllStats(pSnake, haxe.Json.parse(allSnake));
        assertEq(pSnake.name, "SnakeCase", "snake name");
        assertEq(pSnake.matchTime, 1800.0, "snake match_time");
        assertEq(pSnake.damageDealt, 5000.0, "snake damage_dealt");
        assertEq(pSnake.dmgSpikeball, 400.0, "snake damage_spikeball");
        assertEq(pSnake.legends.length, 1, "snake legend parsed");
        assertEq(pSnake.legends[0].dmgW1, 2500.0, "snake damage_weapon_one");

        // 3. Full fetchProfile pipeline with mock URLLoader (all + ranked_1v1 + teams + 404 r3v3 + guild)
        var calls = 0;
        var ranked1v1Json = '{"brawlhalla_id":777,"name":"VikingPro","rating":2050,"peak_rating":2120,"games":140,"wins":98,"tier":"Diamond","region":"EU","region_ranks":[{"region":"EU","rank":420}],"global_rank":1200,"legends":[{"legend_id":3,"rating":2040,"peak_rating":2090,"games":90,"wins":66,"tier":"Diamond"}]}';
        var teamsJson = '{"brawlhalla_id":777,"teams":{"ranked_2v2":[{"teamname":"VikingPro + DuoMate","brawlhalla_id_one":777,"brawlhalla_id_two":999,"rating":2150,"peak_rating":2180,"tier":"Diamond","wins":45,"games":60,"region":"EU"}]}}';
        var guildJson = '{"clan_id":1234,"clan_name":"Valhalla Elite","clan_xp":"900000","clan_create_date":1500000000,"clan":[{"brawlhalla_id":777,"name":"VikingPro","rank":"Officer","join_date":1600000000,"xp":250000},{"brawlhalla_id":999,"name":"DuoMate","rank":"Member","xp":100000}]}';

        flash.net.URLLoader.handler = function(url:String) {
            calls++;
            if (url.indexOf("mode=all") >= 0) return {status: 200, body: allLegacy};
            if (url.indexOf("mode=ranked_1v1") >= 0) return {status: 200, body: ranked1v1Json};
            if (url.indexOf("/teams") >= 0) return {status: 200, body: teamsJson};
            if (url.indexOf("mode=ranked_3v3") >= 0) return {status: 404, body: "Not found"};
            if (url.indexOf("/guild") >= 0) return {status: 200, body: guildJson};
            return {status: 404, body: ""};
        };

        var updates = 0;
        var p = ProfileStats.fetchProfile(777, "", true, function(_:ProfileData) updates++);
        assertTrue(!p.isLoading(), "profile finished loading in eval mode");
        assertTrue(!p.anyError(), "404 on ranked_3v3 is not treated as error");
        assertEq(p.name, "VikingPro", "merged name");
        assertEq(p.region, "EU", "merged region");
        assertEq(p.games, 120, "all games");
        assertEq(p.ranked1v1.elo, 2050, "1v1 elo");
        assertEq(p.ranked1v1.regionRank, 420, "1v1 region rank");
        assertEq(p.legends.length, 2, "2 legends");
        assertEq(p.legends[0].rankedElo, 2040, "legend ranked elo merged");
        assertEq(p.teams.length, 1, "1 team");
        assertEq(p.teams[0].partnerName, "DuoMate", "partner extracted");
        assertTrue(p.clan != null, "clan parsed");
        assertEq(p.clan.name, "Valhalla Elite", "clan name");
        assertEq(p.clan.memberRank, "Officer", "clan member rank");
        assertEq(p.clan.memberCount, 2, "clan member count");

        // Weapon aggregation: Hammer shared by Bodvar (10000s, 28000dmg, 95ko) + Cassidy (4000s, 12000dmg, 40ko)
        var hammer:WeaponStat = null;
        var unarmed:WeaponStat = null;
        for (w in p.weapons) {
            if (w.weaponKey == "Hammer") hammer = w;
            if (w.weaponKey == "Unarmed") unarmed = w;
        }
        assertTrue(hammer != null, "Hammer aggregated");
        assertEq(hammer.legendCount, 2, "Hammer legend count");
        assertEq(hammer.timeHeld, 14000.0, "Hammer timeHeld");
        assertEq(hammer.damage, 40000.0, "Hammer damage");
        assertEq(hammer.kos, 135, "Hammer KOs");
        assertTrue(unarmed != null && unarmed.isSpecial, "Unarmed special row present");

        // 4. Glory & Soft Reset formulas across brackets
        assertEq(ProfileStats.gloryFromBestRating(1150), 250, "glory <1200");
        assertTrue(ProfileStats.gloryFromBestRating(1250) > 250 && ProfileStats.gloryFromBestRating(1250) < 1000, "glory 1250");
        assertTrue(ProfileStats.gloryFromBestRating(1350) > 1000 && ProfileStats.gloryFromBestRating(1350) < 1750, "glory 1350");
        assertTrue(ProfileStats.gloryFromBestRating(1500) > 1870 && ProfileStats.gloryFromBestRating(1500) < 3000, "glory 1500");
        assertTrue(ProfileStats.gloryFromBestRating(1800) > 3000 && ProfileStats.gloryFromBestRating(1800) < 4370, "glory 1800");
        assertTrue(ProfileStats.gloryFromBestRating(2100) > 4370 && ProfileStats.gloryFromBestRating(2100) < 5800, "glory 2100");
        assertTrue(ProfileStats.gloryFromBestRating(2400) >= 5800, "glory 2400+");

        assertEq(ProfileStats.gloryFromWins(100), 2000, "glory wins <=150");
        assertEq(ProfileStats.gloryFromWins(150), 3000, "glory wins 150");
        assertTrue(ProfileStats.gloryFromWins(300) > 3000, "glory wins >150");

        var glory = ProfileStats.estimateGlory(p);
        assertTrue(glory.eligible, "glory eligible");
        assertEq(glory.peak, 2180, "best season peak uses max(1v1, 2v2, legends)");
        assertEq(glory.wins, 143, "total season wins = 98 + 45");
        assertEq(glory.total, glory.fromRating + glory.fromWins, "glory total sum");

        assertEq(ProfileStats.softResetElo(1320), 1320, "soft reset <1400 unchanged");
        assertEq(ProfileStats.softResetElo(1400), 1400, "soft reset 1400");
        assertTrue(ProfileStats.softResetElo(2000) > 1400 && ProfileStats.softResetElo(2000) < 2000, "soft reset 2000 compressed");
        assertTrue(ProfileStats.softResetElo(2600) > 1800 && ProfileStats.softResetElo(2600) < 2600, "soft reset 2600 compressed");

        // 5. Cache hit vs forceRefresh bypass
        var callsBeforeCache = calls;
        port.runtime.As3.timerNow = 30000;
        ProfileStats.fetchProfile(777, "", false, function(_:ProfileData) {});
        assertEq(calls, callsBeforeCache, "cache hit triggers zero HTTP requests");

        ProfileStats.fetchProfile(777, "", true, function(_:ProfileData) {});
        assertTrue(calls > callsBeforeCache, "forceRefresh bypasses cache");

        // 6. Graceful 404 on optional endpoints (guild & teams 404)
        ProfileStats.clearCache();
        RankedStats.cachePut(901, null, 0);
        flash.net.URLLoader.handler = function(url:String) {
            if (url.indexOf("mode=all") >= 0) return {status: 200, body: '{"brawlhalla_id":901,"name":"SoloPlayer","games":5,"wins":2,"legends":[]}'};
            return {status: 404, body: "Not found"};
        };
        var p404 = ProfileStats.fetchProfile(901, "SoloPlayer", true, function(_:ProfileData) {});
        assertTrue(!p404.isLoading(), "404 optional profile settles");
        assertTrue(!p404.anyError(), "404 on optional endpoints does not trigger anyError");
        assertEq(p404.clan, null, "no clan on 404");
        assertEq(p404.teams.length, 0, "no teams on 404");
    }
}
""",
            }.items():
                p = d / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(code, encoding="utf-8")
            res = subprocess.run(
                [
                    str(haxe_bin),
                    "-cp", str(ROOT / "engine" / "official" / "runtime"),
                    "-cp", str(d),
                    "--macro", "allowPackage('flash')",
                    "--main", "TestProfileMain",
                    "--interp",
                ],
                capture_output=True,
                text=True,
                env={**__import__("os").environ, "HAXE_STD_PATH": str(haxe_bin.parent / "std")},
            )
            self.assertEqual(res.returncode, 0, f"Haxe profile test failed:\n{res.stdout}\n{res.stderr}")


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

        lin = platforms.get_platform("Linux", "x86_64")
        sdl_flags = lin.sdl2_cflags()
        self.assertIn("-idirafter", sdl_flags)
        self.assertTrue(any(f.endswith("gl_fallback") for f in sdl_flags))
        self.assertIn("-fno-strict-aliasing", lin.hashlink_base_flags(Path("/tmp/hl"), "x86_64"))
        self.assertIn("-fno-strict-aliasing", lin.hlc_compile_flags(Path("/tmp/c"), Path("/tmp/hl"), "gcc"))


class TestPlatformIsolation(unittest.TestCase):
    def test_all_platform_backends_reference_existing_native_sources(self) -> None:
        native_dir = ROOT / "native"
        for sys_name, mach in (("Darwin", "arm64"), ("Linux", "x86_64"), ("Windows", "AMD64")):
            plat = platforms.get_platform(sys_name, mach)
            for src in plat.native_c_sources(native_dir) + plat.native_test_sources(native_dir):
                self.assertTrue(src.is_file(), f"{plat.name} missing source {src}")

        self.assertTrue((native_dir / "macos" / "audio_helper_macos.c").is_file())
        self.assertTrue((native_dir / "linux" / "audio_helper_linux_wine.c").is_file())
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
            "sha256sum DopamineBH-Setup-* DopamineBH-Updater-* > SHA256SUMS.txt",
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
        self.assertIn("-Wl,--export-dynamic", lin.link_flags(Path("/tmp/out")))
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


class TestSpriteAndRenderFixes(unittest.TestCase):
    def test_opengl_fbo_coordinate_invariants(self) -> None:
        heaps_src = ROOT / "engine" / "port" / "engine-heaps" / "src"

        gpu_bitmaps = (heaps_src / "port" / "engine" / "art" / "GpuBitmaps.hx").read_text(encoding="utf-8")
        self.assertIn("engine.setRenderZone(x, y, w, h);", gpu_bitmaps)
        self.assertNotIn("b.height - y - h", gpu_bitmaps)
        self.assertNotIn("pixels.flipY()", gpu_bitmaps)

        gpu_stage3d = (heaps_src / "port" / "engine" / "GpuStage3D.hx").read_text(encoding="utf-8")
        self.assertIn('shader.setVariable("flipY", flip);', gpu_stage3d)
        self.assertIn("flip < 0 ? Front : Back", gpu_stage3d)
        self.assertNotIn("pixels.flipY()", gpu_stage3d)

        gpu_probe = (heaps_src / "port" / "engine" / "GpuProbe.hx").read_text(encoding="utf-8")
        self.assertIn('shader.setVariable("flipY",', gpu_probe)

        heaps_main = (heaps_src / "port" / "engine" / "HeapsMain.hx").read_text(encoding="utf-8")
        self.assertNotIn("pixels.flipY()", heaps_main)

        replay_view = (heaps_src / "port" / "engine" / "ReplayViewApp.hx").read_text(encoding="utf-8")
        self.assertNotIn("pixels.flipY()", replay_view)

        display_renderer = (heaps_src / "port" / "engine" / "DisplayRenderer.hx").read_text(encoding="utf-8")
        self.assertNotIn("BottomLeftCoords", display_renderer)
        self.assertIn("MAX_LAYER = 4096", display_renderer)

        stage3d = (heaps_src / "flash" / "display" / "Stage3D.hx").read_text(encoding="utf-8")
        self.assertNotIn("BASELINE_EXTENDED: 2048", stage3d)

        overlay = (ROOT / "engine" / "official" / "runtime" / "port" / "runtime" / "NcOverlay.hx").read_text(encoding="utf-8")
        self.assertIn("if (forShot) drawnThisTick = true;", overlay)
        self.assertIn("draw(e, false);", overlay)

    def test_agal_hxsl_flip_y_and_graphics_read_data_via_haxe(self) -> None:
        haxe = toolchain.haxe_bin()
        heaps_lib = toolchain.haxelib_dir("heaps")
        if not haxe or not haxe.exists() or not heaps_lib.is_dir():
            self.skipTest("portable Haxe/Heaps toolchain not installed")

        import subprocess

        heaps_src = ROOT / "engine" / "port" / "engine-heaps" / "src"
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            # 1) Test real AgalHxsl compilation to both GLSL (OpenGL) and HLSL (DX11/DX12)
            agal_test = d / "AgalFlipYTest.hx"
            agal_test.write_text(
                """
import port.engine.agal.AgalHxsl;
import port.engine.agal.AgalProgram;

class AgalFlipYTest {
    static var VERTEX = "a001000000a1001800000000000f03000000e400000000010000e4010000000000000001000f04010000e4000000000000000000000000";
    static var FRAGMENT = "a001000000a1012800000000000f03010000e4040000000000000005000010";
    static function main() {
        var v = new AgalProgram(haxe.io.Bytes.ofHex(VERTEX));
        var f = new AgalProgram(haxe.io.Bytes.ofHex(FRAGMENT));
        var shared = AgalHxsl.build(v, f, ["float2", "float2"]);
        var hasFlip = false;
        for (vr in shared.data.vars) {
            if (vr.name == "flipY" && vr.kind == hxsl.Ast.VarKind.Param && vr.type == hxsl.Ast.Type.TFloat) {
                hasFlip = true;
            }
        }
        if (!hasFlip) throw "flipY float Param missing";

        var cache = @:privateAccess new hxsl.Cache();
        var linkShader = cache.getLinkShader([hxsl.Output.Value("output.color")]);
        var linked = new hxsl.Linker(Default).link([@:privateAccess linkShader.shader.data, shared.data]);
        var split = new hxsl.Splitter().split(linked, false);
        var g = new hxsl.GlslOut();
        g.version = 330;
        var glsl = g.run(split[0]);
        var hlsl = new hxsl.HlslOut().run(split[0]);
        if (glsl.indexOf("flipY") < 0) throw "GLSL missing flipY: " + glsl;
        if (hlsl.indexOf("flipY") < 0) throw "HLSL missing flipY: " + hlsl;

        var vflat = new hxsl.Flatten().flatten(split[0], Vertex);
        var fflat = new hxsl.Flatten().flatten(split[1], Fragment);
        var varyings = new Map<String, Int>();
        var mslV = new hxsl.MslOut(varyings).run(vflat);
        var mslF = new hxsl.MslOut(varyings).run(fflat);
        if (mslV.indexOf("vertex s_out vertex_main(") < 0) throw "MSL vertex missing entry: " + mslV;
        if (mslV.indexOf("[[attribute(0)]]") < 0) throw "MSL vertex missing attribute(0): " + mslV;
        if (mslV.indexOf("[[buffer(9)]]") < 0) throw "MSL vertex missing buffer(9): " + mslV;
        if (mslV.indexOf("struct _Locals {") < 0 || mslV.indexOf("float4 _position;") < 0) throw "MSL vertex missing _Locals _position: " + mslV;
        if (mslF.indexOf("fragment s_out fragment_main(") < 0) throw "MSL fragment missing entry: " + mslF;
        if (mslF.indexOf("[[texture(0)]]") < 0 || mslF.indexOf(".sample(") < 0) throw "MSL fragment missing texture sample: " + mslF;
        if (mslF.indexOf("struct _Locals {") < 0 || (mslF.indexOf("float4 color2;") < 0 && mslF.indexOf("float4 _color;") < 0)) throw "MSL fragment missing _Locals: " + mslF;

        // Regression test: hoisted TBlock-in-value helper (_val0) must share locals via thread _Locals &_l
        var locA : hxsl.Ast.TVar = { id: 9001, name: "acc", type: TFloat, kind: Local };
        var locB : hxsl.Ast.TVar = { id: 9002, name: "tmp", type: TFloat, kind: Local };
        var outC : hxsl.Ast.TVar = { id: 9003, name: "OUTPUT0", type: TVec(4, VFloat), kind: Output };
        var p : hxsl.Ast.Position = null;
        var valBlock : hxsl.Ast.TExpr = {
            e: TBlock([
                { e: TVarDecl(locB, { e: TBinop(OpAdd, { e: TVar(locA), t: TFloat, p: p }, { e: TConst(CFloat(1.0)), t: TFloat, p: p }), t: TFloat, p: p }), t: TVoid, p: p },
                { e: TVar(locB), t: TFloat, p: p }
            ]),
            t: TFloat,
            p: p
        };
        var helperShader : hxsl.Ast.ShaderData = {
            name: "HelperTest",
            vars: [outC, locA],
            funs: [{
                kind: Fragment,
                ref: { id: 9004, name: "fragment", type: TFun([]), kind: Function },
                args: [],
                ret: TVoid,
                expr: {
                    e: TBlock([
                        { e: TBinop(OpAssign, { e: TVar(locA), t: TFloat, p: p }, { e: TConst(CFloat(2.0)), t: TFloat, p: p }), t: TFloat, p: p },
                        { e: TBinop(OpAssign, { e: TVar(outC), t: TVec(4, VFloat), p: p }, { e: TCall({ e: TGlobal(Vec4), t: TFun([]), p: p }, [valBlock, { e: TConst(CFloat(0.0)), t: TFloat, p: p }, { e: TConst(CFloat(0.0)), t: TFloat, p: p }, { e: TConst(CFloat(1.0)), t: TFloat, p: p }]), t: TVec(4, VFloat), p: p }), t: TVec(4, VFloat), p: p }
                    ]),
                    t: TVoid,
                    p: p
                }
            }]
        };
        var mslH = new hxsl.MslOut().run(helperShader);
        if (mslH.indexOf("struct _Locals {") < 0) throw "MSL helper shader missing struct _Locals: " + mslH;
        if (mslH.indexOf("thread _Locals &_l") < 0) throw "MSL helper missing thread _Locals &_l param: " + mslH;
        if (mslH.indexOf("_l.tmp = _l.acc + 1.0f;") < 0) throw "MSL helper not referencing _l locals: " + mslH;
        if (mslH.indexOf("_val0(_in, _out, _l)") < 0) throw "MSL helper call missing _l arg: " + mslH;
    }
}
""",
                encoding="utf-8",
            )
            format_lib = toolchain.haxelib_dir("format")
            off_rt = ROOT / "engine" / "official" / "runtime"
            py_out = d / "agal_test.py"
            r1 = subprocess.run(
                [
                    str(haxe),
                    "-cp", str(d),
                    "-cp", str(heaps_src),
                    "-cp", str(off_rt),
                    "-cp", str(heaps_lib),
                    "-cp", str(format_lib),
                    "-main", "AgalFlipYTest",
                    "--python", str(py_out),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(r1.returncode, 0, f"AgalFlipYTest compile failed:\nSTDOUT:\n{r1.stdout}\nSTDERR:\n{r1.stderr}")
            r1_run = subprocess.run([sys.executable, str(py_out)], capture_output=True, text=True)
            self.assertEqual(r1_run.returncode, 0, f"AgalFlipYTest run failed:\nSTDOUT:\n{r1_run.stdout}\nSTDERR:\n{r1_run.stderr}")

            # 2) Test real Graphics.readGraphicsData + drawGraphicsData 3-tuple alignment & stroke termination
            stubs_candidates = sorted((ROOT / "build" / "work" / "build").glob("port-heaps-*/e1/stubs"))
            if stubs_candidates:
                stubs_dir = stubs_candidates[-1]
                (d / "Single.hx").write_text("typedef Single = Float;\n", encoding="utf-8")
                for rel, src in [
                    ("flash/display/Loader.hx", "package flash.display; class Loader extends DisplayObjectContainer { public var contentLoaderInfo:LoaderInfo; public function new() super(); }\n"),
                    ("flash/display/BitmapData.hx", "package flash.display; class BitmapData implements IBitmapDrawable { public var width:Int; public var height:Int; public var __gpu:Dynamic; public function new(w:Int = 0, h:Int = 0, t:Bool = true, c:UInt = 0) { width = w; height = h; } public function dispose():Void {} public function clone():BitmapData return this; }\n"),
                    ("port/runtime/Twips.hx", "package port.runtime; class Twips { public static function snap(r:flash.geom.Rectangle):flash.geom.Rectangle return r; }\n"),
                    ("port/runtime/swf/SwfSymbols.hx", "package port.runtime.swf; class SwfSymbols { public static function resolve(d:Dynamic, n:String):Dynamic return null; public static function has(d:Dynamic, n:String):Bool return false; }\n"),
                    ("port/runtime/AS3Vector.hx", "package port.runtime; class AS3Vector { public var length:Int = 0; public function getNumber(i:Int):Float return 0; public function getInt(i:Int):Int return 0; public function get(i:Int):Dynamic return null; }\n"),
                    ("port/engine/NativeIntMap.hx", "package port.engine; typedef NativeIntMap<T> = Map<Int, T>;\n"),
                ]:
                    p = d / rel
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text(src, encoding="utf-8")
                gfx_test = d / "GraphicsReadDataTest.hx"
                gfx_test.write_text(
                    """
import flash.display.GraphicsEndFill;
import flash.display.GraphicsGradientFill;
import flash.display.GraphicsPath;
import flash.display.GraphicsSolidFill;
import flash.display.GraphicsStroke;
import flash.display.Shape;
import flash.display.Sprite;
import flash.geom.Matrix;

class GraphicsReadDataTest {
    static function main() {
        var root = new Sprite();
        root.visible = false; // queried root must still be read

        var stroked = new Shape();
        stroked.graphics.lineStyle(2.0, 0x112233, 1.0);
        stroked.graphics.moveTo(0, 0);
        stroked.graphics.lineTo(10, 10);
        root.addChild(stroked);

        var hidden = new Shape();
        hidden.visible = false;
        hidden.graphics.beginFill(0xABCDEF, 1.0);
        hidden.graphics.drawRect(0, 0, 5, 5);
        hidden.graphics.endFill();
        root.addChild(hidden);

        var maskShape = new Shape();
        maskShape.graphics.beginFill(0x999999, 1.0);
        maskShape.graphics.drawRect(0, 0, 5, 5);
        maskShape.graphics.endFill();
        root.addChild(maskShape);

        var filled = new Shape();
        filled.mask = maskShape;
        filled.graphics.beginFill(0x445566, 1.0);
        filled.graphics.drawRect(1, 2, 10, 20);
        filled.graphics.endFill();
        root.addChild(filled);

        var gradChild = new Shape();
        gradChild.x = 12;
        gradChild.y = 34;
        gradChild.graphics.beginGradientFill(flash.display.GradientType.LINEAR, [0x111111, 0x222222], [1.0, 1.0], [0, 255], null);
        gradChild.graphics.drawRect(0, 0, 8, 8);
        gradChild.graphics.endFill();
        root.addChild(gradChild);

        var data = root.graphics.readGraphicsData(true);
        // Expected 3 items (stroke) + 3 items (solid fill) + 3 items (gradient fill) = 9
        if (data.length != 9) throw "expected 9 items, got " + data.length;
        if (!Std.isOfType(data[0], GraphicsStroke) || (cast data[0] : GraphicsStroke).fill == null) throw "item 0 should be active stroke";
        if (!Std.isOfType(data[1], GraphicsPath)) throw "item 1 should be stroke path";
        if (!Std.isOfType(data[2], GraphicsStroke) || (cast data[2] : GraphicsStroke).fill != null) throw "item 2 should be closing empty stroke";
        if (!Std.isOfType(data[3], GraphicsSolidFill) || (cast data[3] : GraphicsSolidFill).color != 0x445566) throw "item 3 should be solid fill on stride-3 alignment";
        if (!Std.isOfType(data[4], GraphicsPath)) throw "item 4 should be fill path";
        if (!Std.isOfType(data[5], GraphicsEndFill)) throw "item 5 should be endFill";
        if (!Std.isOfType(data[6], GraphicsGradientFill)) throw "item 6 should be gradient fill on stride-3 alignment";
        var gm = (cast data[6] : GraphicsGradientFill).matrix;
        if (gm == null || Math.abs(gm.tx - 12) > 1e-6 || Math.abs(gm.ty - 34) > 1e-6) throw "gradient fill lost parent transform";

        // Perform stride-3 color swap like GraphicsRender.CreateSrcBitmap and replay via drawGraphicsData
        var count = Std.int(data.length / 3);
        for (i in 0...count) {
            var item = data[i * 3];
            if (Std.isOfType(item, GraphicsSolidFill)) {
                (cast item : GraphicsSolidFill).color = 0xFF00AA;
            }
        }
        var out = new Sprite();
        out.graphics.drawGraphicsData(data);
        if (out.graphics.strokes.length != 1) throw "stroke leaked into subsequent fills: strokes=" + out.graphics.strokes.length;
        if (out.graphics.fills.length != 2) throw "expected 2 fills, got " + out.graphics.fills.length;
        if (out.graphics.fills[0].paint.color != 0xFF00AA) throw "solid fill color swap missed";
    }
}
""",
                    encoding="utf-8",
                )
                r2 = subprocess.run(
                    [
                        str(haxe),
                        "-cp", str(format_lib),
                        "-cp", str(heaps_lib),
                        "-cp", str(ROOT / "engine" / "port" / "runtime" / "haxe"),
                        "-cp", str(stubs_dir),
                        "-cp", str(heaps_src),
                        "-cp", str(d),
                        "--macro", "allowPackage('flash')",
                        "-main", "GraphicsReadDataTest",
                        "--interp",
                    ],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(r2.returncode, 0, f"GraphicsReadDataTest failed:\nSTDOUT:\n{r2.stdout}\nSTDERR:\n{r2.stderr}")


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

class TestModRuntimeHooks(unittest.TestCase):
    def test_mod_manager_and_engine_patch_anchors(self) -> None:
        mod_mgr = ROOT / "engine" / "official" / "runtime" / "port" / "runtime" / "ModManager.hx"
        self.assertTrue(mod_mgr.is_file())
        sys.path.insert(0, str(ROOT / "engine" / "tools"))
        import nc_layer  # type: ignore

        src_roots = [
            ROOT / "engine" / "port" / "engine-heaps" / "src",
            ROOT / "engine" / "port" / "runtime" / "haxe",
            ROOT / "engine" / "port" / "runtime" / "haxe-hl",
        ]
        mod_rels = {
            "port/engine/HeapsMain.hx",
            "port/runtime/services/Files.hx",
            "flash/filesystem/FileStream.hx",
            "flash/display/Loader.hx",
            "flash/media/Sound.hx",
        }
        matched = 0
        for rel, old, new in nc_layer.ENGINE_PATCHES:
            if rel not in mod_rels or "ModManager" not in new:
                continue
            found = next((r / rel for r in src_roots if (r / rel).is_file()), None)
            self.assertIsNotNone(found, f"missing source for engine patch {rel}")
            assert found is not None
            text = found.read_text(encoding="utf-8")
            self.assertEqual(text.count(old), 1, f"anchor mismatch in {rel}: {old.strip()[:60]}")
            matched += 1
        self.assertGreaterEqual(matched, 9)

        swf_syms = (ROOT / "engine" / "port" / "runtime" / "haxe-hl" / "port" / "runtime" / "swf" / "SwfSymbols.hx").read_text(encoding="utf-8")
        swf_lib = (ROOT / "engine" / "port" / "runtime" / "haxe-hl" / "port" / "runtime" / "swf" / "SwfLibrary.hx").read_text(encoding="utf-8")
        self.assertIn("function registerOverlay(", swf_syms)
        self.assertIn("function setSpriteOverride(", swf_lib)


class TestReleaseAutomation(unittest.TestCase):
    def test_single_version_source_and_bump(self) -> None:
        import dopamine  # type: ignore
        from pipeline import installer_macos

        self.assertEqual(installer_macos.APP_VERSION, installer_macos.workspace_version(ROOT))

        with tempfile.TemporaryDirectory() as td:
            cargo = Path(td) / "Cargo.toml"
            cargo.write_text('[workspace.package]\nversion = "0.2.0"\nedition = "2021"\n', encoding="utf-8")
            dopamine._bump_workspace_version(cargo, "v0.5.0")
            self.assertIn('version = "0.5.0"', cargo.read_text(encoding="utf-8"))
            with self.assertRaises(ValueError):
                dopamine._bump_workspace_version(cargo, "not-a-version")


class TestOnlineTrainingSync(unittest.TestCase):
    def test_two_peer_weapon_and_hero_swap_determinism_in_haxe(self) -> None:
        haxe_bin = ROOT / ".tools" / "haxe" / ("haxe.exe" if sys.platform == "win32" else "haxe")
        if not haxe_bin.exists():
            self.skipTest("portable haxe not installed")
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            stubs = {
                "flash/utils/ByteArray.hx": """package flash.utils;
class ByteArray {
    public var bytes:Array<Int> = [];
    public var position:Int = 0;
    public var length(get, never):Int;
    public var bytesAvailable(get, never):Int;
    public function new() {}
    function get_length():Int return bytes.length;
    function get_bytesAvailable():Int return bytes.length - position;
    public function writeByte(v:Int):Void { bytes.push(v & 0xff); position = bytes.length; }
    public function writeShort(v:Int):Void { writeByte((v >> 8) & 0xff); writeByte(v & 0xff); }
    public function writeInt(v:Int):Void {
        writeByte((v >>> 24) & 0xff); writeByte((v >>> 16) & 0xff);
        writeByte((v >>> 8) & 0xff); writeByte(v & 0xff);
    }
    public function writeUnsignedInt(v:UInt):Void writeInt(cast v);
    public function readUnsignedByte():Int return bytes[position++] & 0xff;
    public function readUnsignedShort():Int { var a = readUnsignedByte(); var b = readUnsignedByte(); return (a << 8) | b; }
    public function readInt():Int {
        var a = readUnsignedByte(); var b = readUnsignedByte();
        var c = readUnsignedByte(); var d = readUnsignedByte();
        return (a << 24) | (b << 16) | (c << 8) | d;
    }
    public function readUnsignedInt():UInt return cast readInt();
    public function clone():ByteArray { var r = new ByteArray(); r.bytes = bytes.copy(); r.position = 0; return r; }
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
    public static function getTimer():Int return 0;
}
""",
                "bh/platform/Platform.hx": """package bh.platform;
class Platform {
    public static var logs:Array<String> = [];
    public static function log(s:String):Void logs.push(s);
}
""",
                "bh/platform/DummyDrift.hx": """package bh.platform;
class DummyDrift {
    public static var mode:Int = 0;
    public static function show(msg:String, ms:Int):Void {}
}
""",
                "bh/platform/DummyRecovery.hx": """package bh.platform;
class DummyRecovery {
    public static var mode:Int = 0;
}
""",
                "bh/platform/Hook.hx": """package bh.platform;
class Hook {
    var fns:Array<Dynamic> = [];
    public function new(_name:String) {}
    public function add(fn:Dynamic):Void fns.push(fn);
    public function fire1(a:Dynamic):Void for (f in fns) f(a);
    public function fire3(a:Dynamic, b:Dynamic, c:Dynamic):Void for (f in fns) f(a, b, c);
    public function fireUntilHandled2(a:Dynamic, b:Dynamic):Bool {
        for (f in fns) if (f(a, b)) return true;
        return false;
    }
}
""",
                "bh/platform/Hooks.hx": """package bh.platform;
class Hooks {
    public static final inputSampled = new Hook("inputSampled");
    public static final matchEnded = new Hook("matchEnded");
    public static final trainingRowValue = new Hook("trainingRowValue");
    public static final trainingRowState = new Hook("trainingRowState");
}
""",
                "ScreenTrainingMenu.hx": """class ScreenTrainingMenu {
    public static var BOT_ATTACK_LABELS:Array<Int> = [10,11,12,13,14,9,3,4,5,6,7,8];
    public static var var_3973:Array<Int> = [0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15];
    public static var BOT_CPU_LABELS:Array<Int> = [9999,0,1,8,2,4,9,10,6,5,8888];
    public static var BOT_JUMP_LABELS:Array<Int> = [9999,0,8,4,8888];
    public static var BOT_DODGE_LABELS:Array<Int> = [9999,1,2,3,11,7,8,8888];
}
""",
                "InputState.hx": """class InputState {
    public var mInputTime:UInt;
    public var mInputData:UInt;
    public function new(t:UInt, d:UInt) { mInputTime = t; mInputData = d; }
}
""",
                "ItemData.hx": """class ItemData {
    public static var sItemIdCounter:UInt = 0;
    public var mItemType:Dynamic;
    public var var_12167:UInt;
    public var mOwnerEntityID:UInt;
    public function new(it:Dynamic, _t:UInt = 0, id:UInt = 0, own:UInt = 0) {
        mItemType = it;
        var_12167 = id != 0 ? id : (++sItemIdCounter);
        mOwnerEntityID = own;
    }
    public function DestroyItemData():Void {}
}
""",
                "Entity.hx": """class Entity {
    public static inline var PLAYER:UInt = 1;
    public static inline var LOCAL:UInt = 8;
    public static inline var BOT:UInt = 32;
    public static inline var DUMMY:UInt = 128;
}
""",
                "HeroType.hx": """class HeroType {
    public static var var_10900:Array<Dynamic> = [];
    public static var gHeroTypesByID:Array<Dynamic> = [];
    public static var var_2206:haxe.ds.IntMap<Dynamic> = new haxe.ds.IntMap();
    public static function method_5755(h:Dynamic, _:Dynamic):Int return h.var_12455;
    public static function method_2114(id:Int, _:Int):Int return id;
}
""",
                "ColorSchemeType.hx": """class ColorSchemeType {
    public static var NO_COLOR_SCHEME:Dynamic = {mColorSchemeID: 0};
    public static var gColorSchemeById:Array<Dynamic> = [{mColorSchemeID: 0}, {mColorSchemeID: 1}];
}
""",
                "Class_709.hx": """class Class_709 {
    public var var_5222:Dynamic;
    public function new() {}
}
""",
                "ScreenManager.hx": """class ScreenManager {
    public static var owner:Dynamic = null;
    public static var screenTrainingMenu:Dynamic = null;
}
""",
                "TestOnlineTrainingMain.hx": """
import bh.platform.OnlineTraining;
import bh.platform.Platform;
import bh.platform.net.P2PSession;
import bh.platform.net.RemoteInput;
import bh.platform.net.TrainingSync;
import flash.utils.ByteArray;
import haxe.ds.IntMap;

typedef PacketRecord = {
    sentFrame:Int,
    data:ByteArray
};

typedef SnapState = {
    itemCounter:UInt,
    entPosX:Array<Float>,
    entPosY:Array<Float>,
    entDmg:Array<Int>,
    entEquipped:Array<Dynamic>,
    entEquippedId:Array<UInt>,
    entPickupTime:Array<UInt>,
    entTransform:Array<UInt>
};

class HeroData {
    public var var_12111:Int;
    public var mCostumeID:Int = 0;
    public var mRuneIndex:UInt = 0;
    public var mWeaponSkinValues:UInt = 0;
    public function new(id:Int) { var_12111 = id; }
}

class CombatState {
    public var mEquippedItem:Dynamic = null;
    public var var_10873:UInt = 0;
    public function new() {}
}

class SimEntity1102 {
    public var mEliminationTimestamp:UInt;
    public var mAvatar:UInt = 0;
    public var mCurrLives:UInt; // XOR-masked with local-only random in 11.02
    public var mCurrHeroDataIdx:Float = 0.0; // real HP/damage in 11.02
    public var mTimeStampExitedStun:UInt = 0;
    public var mCombatBroadcast:Dynamic = null; // Companion in 11.02 (not CombatState)
    public var mColorScheme:CombatState; // real CombatState in 11.02
    public var mLastPhysPosX_index:Array<HeroData>; // real Vector<HeroData> in 11.02
    public var posX:Float = 100.0;
    public var posY:Float = 200.0;
    public var velX:Float = 0.0;
    public var velY:Float = 0.0;

    public function new(randomXorMask:UInt, heroId:Int) {
        mEliminationTimestamp = Entity.PLAYER | Entity.LOCAL;
        mCurrLives = randomXorMask;
        mColorScheme = new CombatState();
        mLastPhysPosX_index = [new HeroData(heroId)];
    }
    public function get_mPhysPosX():Float return posX;
    public function get_mPhysPosY():Float return posY;
    public function get_mVelocityX():Float return velX;
    public function get_mVelocityY():Float return velY;
}

class SimEntity {
    public var var_7882:UInt;
    public var mEliminationTimestamp:UInt;
    public var mAvatar:UInt = 0;
    public var mEntFlags:UInt;
    public var var_13101:Dynamic; // HeroType
    public var mRuneIndex:UInt = 0;
    public var mAnimSpeed:Float = 1.0;
    public var mCosmetic_RotationOffsetY:Dynamic;
    public var var_6711:Dynamic;
    public var var_14766:Dynamic;
    public var mWeaponSkin1:Dynamic;
    public var mWeaponSkin2:Dynamic;
    public var mAirFriction:Dynamic;
    public var mHeroDataList:Array<Dynamic>;
    public var mCombatBroadcast:Dynamic;
    public var mPlayerInput:Dynamic;
    public var mGfx:Dynamic;
    public var posX:Float = 0.0;
    public var posY:Float = 100.0;
    public var velX:Float = 0.0;
    public var velY:Float = 0.0;
    public var mCurrHP:Int = 0;
    public var var_2947:Int = 0;
    public var mCurrLives:Int = 3;
    public var mStunTimeStamp:Int = 0;
    public var speed:Float = 5.0;

    public function new(entId:UInt, isBot:Bool, hero:Dynamic, startX:Float) {
        mEntFlags = entId;
        var_7882 = entId;
        mEliminationTimestamp = isBot ? (Entity.PLAYER | Entity.BOT | Entity.LOCAL) : (Entity.PLAYER | Entity.LOCAL);
        mAvatar = 0;
        posX = startX;
        mGfx = {mSeq: {mEnvironmentalRunScale: 1.0}};
        mCombatBroadcast = {
            mEquippedItem: null,
            mPickedUpItemTimestamp: (0 : UInt),
            var_10873: (0 : UInt),
            EquipItem: function(t:UInt, item:ItemData):Void {
                mCombatBroadcast.mEquippedItem = item;
                mCombatBroadcast.mPickedUpItemTimestamp = t;
            }
        };
        mPlayerInput = {
            mConfirmedInputs: ([new InputState(0, 0)] : Array<Dynamic>),
            var_14156: (0 : UInt),
            mPlayerEnt: this,
            owner: null
        };
        mHeroDataList = [{var_12111: hero.var_12455, mCostumeID: 0, mRuneIndex: (0 : UInt), mWeaponSkinValues: (0 : UInt)}];
        LoadHeroType(hero, 0);
        mCosmetic_RotationOffsetY = hero.mCostumes[0];
        var_6711 = mCosmetic_RotationOffsetY;
        var_14766 = ColorSchemeType.gColorSchemeById[0];
    }

    public function get_mPhysPosX():Float return posX;
    public function get_mPhysPosY():Float return posY;
    public function get_mVelocityX():Float return velX;
    public function get_mVelocityY():Float return velY;

    public function LoadHeroType(h:Dynamic, rune:UInt):Void {
        var_13101 = h;
        mRuneIndex = rune;
        speed = h.speed + rune * 0.5;
        mAnimSpeed = 1.0 + rune * 0.1;
    }
    public function ResetGfxType():Void {
        mGfx.mSeq.mEnvironmentalRunScale = mAnimSpeed;
    }
    public function method_4764(_:Bool = false):Void {}
    public function method_5727(_t:UInt):Void {}
}

class SimCore {
    public var mEntities:Array<SimEntity> = [];
    public var mClientEnt:SimEntity = null;
    public var mbHasReceivedGameTime:Bool = true;
    public var mbGameSteppingPaused:Bool = false;
    public var mbGameIsStepping:Bool = false;
    public var mbDoRollback:Bool = false;
    public var mServerTimeThisTick:UInt = 0;
    public var mServerTimeLastTick:UInt = 0;
    public var mServerTimeRollback:UInt = 0;
    public var mGameStartTime:UInt = 16;
    public var mInputDelay:UInt = 0;
    public var var_888:Int = 0;
    public var var_11291:Int = 0;
    public var mGameSettings:Dynamic = {mFlags: (3 : UInt), mScoringType: 1};
    public var mTrainingManager:Dynamic = {
        var_15339: (0 : UInt),
        mbTrainingBotShouldJump: false,
        mbTrainingBotShouldDodge: false,
        mbTrainingBotShouldAttack: false
    };
    public var mProfileManager:Dynamic;
    public var var_14991:Dynamic = {mLevelType: {mLevelName: "SmallBrawlhaven"}};
    public var snapshots:IntMap<SnapState> = new IntMap();
    public var peerRunePref:Int;

    public function new(runePref:Int) {
        peerRunePref = runePref;
        mProfileManager = {
            GetProfileNameByInputIndex: function(_:Int):String return "p",
            GetRuneIndexForHeroAndScoringType: function(_i:Dynamic, _s:Dynamic, _p:Dynamic):Int return peerRunePref
        };
        var h0 = HeroType.var_10900[0];
        mEntities = [
            new SimEntity(1, false, h0, 100.0),
            new SimEntity(2, false, h0, 200.0),
            new SimEntity(3, true, h0, 300.0)
        ];
        for (e in mEntities) e.mPlayerInput.owner = this;
        mClientEnt = mEntities[0];
    }

    public function method_6352(p:Bool):Void { mbGameSteppingPaused = p; }

    public function CheckShouldRollback(t:UInt, force:Bool = false):Void {
        var f = Std.int(t) >> 4;
        if (f <= 0) return;
        var base = f - 1;
        base -= base % 5;
        var rbTime:UInt = cast (base << 4);
        if (!mbDoRollback || force || rbTime < mServerTimeRollback) {
            mServerTimeRollback = rbTime;
        }
        mbDoRollback = true;
    }

    function saveSnap(frame:Int):Void {
        snapshots.set(frame, {
            itemCounter: ItemData.sItemIdCounter,
            entPosX: [for (e in mEntities) e.posX],
            entPosY: [for (e in mEntities) e.posY],
            entDmg: [for (e in mEntities) e.var_2947],
            entEquipped: [for (e in mEntities) e.mCombatBroadcast.mEquippedItem != null ? e.mCombatBroadcast.mEquippedItem.mItemType : null],
            entEquippedId: [for (e in mEntities) e.mCombatBroadcast.mEquippedItem != null ? e.mCombatBroadcast.mEquippedItem.var_12167 : (0 : UInt)],
            entPickupTime: [for (e in mEntities) e.mCombatBroadcast.mPickedUpItemTimestamp],
            entTransform: [for (e in mEntities) e.mCombatBroadcast.var_10873]
        });
    }

    // Faithfully mirrors SavedEntityState.ReadState: calls ent.LoadHeroType(ent.var_13101, ent.mRuneIndex)
    // WITHOUT saving HeroType in the snapshot, and restores ItemData.sItemIdCounter + mEquippedItem.
    function loadSnap(frame:Int):Void {
        var s = snapshots.get(frame);
        if (s == null) return;
        ItemData.sItemIdCounter = s.itemCounter;
        for (i in 0...mEntities.length) {
            var e = mEntities[i];
            e.LoadHeroType(e.var_13101, e.mRuneIndex);
            e.posX = s.entPosX[i];
            e.posY = s.entPosY[i];
            e.var_2947 = s.entDmg[i];
            e.mCombatBroadcast.mPickedUpItemTimestamp = s.entPickupTime[i];
            e.mCombatBroadcast.var_10873 = s.entTransform[i];
            if (s.entEquipped[i] != null) {
                e.mCombatBroadcast.mEquippedItem = new ItemData(s.entEquipped[i], 0, s.entEquippedId[i], e.mEntFlags);
            } else {
                e.mCombatBroadcast.mEquippedItem = null;
            }
        }
    }

    public function stepTick(localSlot:Int, localBits:UInt):Void {
        mServerTimeLastTick = mServerTimeThisTick;
        if (!mbGameSteppingPaused) {
            mServerTimeThisTick = cast (Std.int(mServerTimeThisTick) + 16);
        }
        P2PSession.beforeSimulation(this);

        var curTime:UInt = cast (Std.int(mServerTimeThisTick) - (Std.int(mServerTimeThisTick) % 16));
        var lastTime:UInt = cast (Std.int(mServerTimeLastTick) - (Std.int(mServerTimeLastTick) % 16));

        if (curTime != lastTime) {
            var sampleTime:UInt = cast (Std.int(curTime) + Std.int(mInputDelay));
            var localEnt = mEntities[localSlot];
            RemoteInput.feed(localEnt.mPlayerInput, sampleTime, localBits);
            localEnt.mPlayerInput.var_14156 = localBits;
            bh.platform.Hooks.inputSampled.fire3(localEnt.mPlayerInput, sampleTime, localBits);
            if (localSlot == 0) {
                var botEnt = mEntities[2];
                RemoteInput.feed(botEnt.mPlayerInput, sampleTime, 0);
                botEnt.mPlayerInput.var_14156 = 0;
                bh.platform.Hooks.inputSampled.fire3(botEnt.mPlayerInput, sampleTime, 0);
            }
            P2PSession.onInputsFlushed(sampleTime);
        }

        if (mbDoRollback) {
            var snapTime:UInt = cast (Std.int(mServerTimeRollback) + 16);
            loadSnap(Std.int(snapTime) >> 4);
            lastTime = mServerTimeRollback;
        }

        var steps = curTime > lastTime ? ((Std.int(curTime) - Std.int(lastTime)) >> 4) : 0;
        var simTime = lastTime;
        for (i in 0...steps) {
            simTime = cast (Std.int(simTime) + 16);
            TrainingSync.onSimStep(this, simTime);
            var stepFrame = Std.int(simTime) >> 4;
            if (!(mbDoRollback && i == 0) && (stepFrame % 5) == 1) {
                saveSnap(stepFrame);
            }
            // Simulate entity movement depending on hero speed, weapon, and input bits
            for (e in mEntities) {
                var bits = RemoteInput.bitsAt(e.mPlayerInput, simTime);
                var bonus = e.mCombatBroadcast.mEquippedItem != null ? 2.0 : 0.0;
                var dir = ((bits & 1) != 0 ? 1.0 : 0.0) - ((bits & 2) != 0 ? 1.0 : 0.0);
                e.velX = dir * (e.speed + bonus);
                e.posX += e.velX;
            }
        }
        mbDoRollback = false;
    }
}

class FakeTrainingMenu {
    public var owner:SimCore;
    public var isActive:Bool = false;
    public var mPrevLevelName:String = "SmallBrawlhaven";
    public var var_15372:Array<Dynamic> = [];
    public var var_3110:haxe.ds.IntMap<Dynamic> = null;
    public var var_2352:Array<Dynamic> = [];
    public var var_14330:Int = 0; public var var_2440:Int = 0;
    public var var_2984:Int = 0; public var var_1603:Int = 0;
    public var var_1121:Int = 0; public var var_3030:Int = 0; public var var_15268:Int = 0;
    public var var_4198:Int = 0; public var var_6914:Int = 0; public var var_9191:Int = 0;
    public var var_15031:Int = 0; public var var_3737:Int = 0;
    public var var_7895:Int = 0; public var var_15474:Int = 0;
    public var mPlayerWeaponSetting:UInt = 0;
    public var mEquipItemPlayerIdx:UInt = 0;
    public var var_10869:UInt = 0;
    public var mEquipItemBotIdx:UInt = 0;
    public var var_3068:Int = 0;
    public var var_2848:Bool = false;
    public var var_2845:Bool = false;
    public var var_8162:Bool = false;
    public var var_11971:Bool = false;
    public var var_1685:UInt = 0;
    public var var_13060:UInt = 0;
    public var var_1079:UInt = 0;
    public var var_12820:UInt = 0;
    public var var_10648:UInt = 0;
    public var fullSwapCalls:Int = 0;

    public function new(c:SimCore) {
        owner = c;
        for (i in 0...27) {
            var e = {index: i};
            var_15372.push(e);
            var row = new Class_709();
            row.var_5222 = e;
            var_2352.push(row);
        }
    }

    public var lastRenderedValue:haxe.ds.IntMap<String> = new haxe.ds.IntMap();
    public var lastRowEnabled:haxe.ds.IntMap<Bool> = new haxe.ds.IntMap();

    public function ForceUpdate():Void {
        for (r in var_2352) {
            UpdateValuesFromExternalSource(r);
            method_7548(r);
        }
    }
    public function Refresh():Void {}
    public function UpdateValuesFromExternalSource(row:Class_709):Void {
        if (bh.platform.Hooks.trainingRowValue.fireUntilHandled2(this, row)) return;
        var idx:Int = row.var_5222.index;
        switch (idx) {
            case 24: lastRenderedValue.set(24, var_2845 ? "UI_On" : "UI_Off");
            case 25: lastRenderedValue.set(25, var_8162 ? "UI_On" : "UI_Off");
            case 26: lastRenderedValue.set(26, var_11971 ? "Grounded" : "Timed");
            default:
        }
    }
    public function method_7548(row:Class_709):Void {
        if (bh.platform.Hooks.trainingRowState.fireUntilHandled2(this, row)) return;
        var idx:Int = row.var_5222.index;
        if (idx == 26) lastRowEnabled.set(26, var_2845 || var_8162);
    }
    public function method_7868():Void {}
    public function method_2229():Void {}
    public function method_5041():Void {}
    public function method_1050():Void {}
    public function method_3680():Void {}

    public function method_2973(row:Class_709, dir:Int):Bool {
        if (TrainingSync.onMenuChange(this, row, dir)) {
            UpdateValuesFromExternalSource(row);
            return true;
        }
        var idx:Int = row.var_5222.index;
        switch (idx) {
            case 4:
                mPlayerWeaponSetting = (mPlayerWeaponSetting == 0) ? 1 : 0;
                method_602(row);
            case 16:
                var_10869 = (var_10869 == 0) ? 1 : 0;
                method_602(row);
            case 23:
                var_3068 = (var_3068 + dir * 10);
                if (var_3068 < 0) var_3068 = 0;
                method_602(row);
            case 24:
                var_2845 = !var_2845;
                ForceUpdate();
            default:
        }
        UpdateValuesFromExternalSource(row);
        return true;
    }

    public function method_602(row:Class_709):Void {
        if (TrainingSync.onMenuAction(this, row)) return;
        var t = owner.mServerTimeThisTick;
        var idx:Int = row.var_5222.index;
        switch (idx) {
            case 4:
                var ent = owner.mClientEnt;
                var wName = mPlayerWeaponSetting == 0 ? ent.var_13101.mBaseWeapon1 : ent.var_13101.mBaseWeapon2;
                var item = new ItemData({mItemName: wName}, 0, 0, ent.mEntFlags);
                ent.mCombatBroadcast.EquipItem(t, item);
                ent.method_5727(t);
            case 16:
                var bot = owner.mEntities[2];
                var wName = var_10869 == 0 ? bot.var_13101.mBaseWeapon1 : bot.var_13101.mBaseWeapon2;
                var item = new ItemData({mItemName: wName}, 0, 0, bot.mEntFlags);
                bot.mCombatBroadcast.EquipItem(t, item);
                bot.method_5727(t);
            case 23:
                owner.mEntities[2].var_2947 = var_3068;
            default:
        }
    }

    public function method_8867():Void {
        if (TrainingSync.onMenuClose(this)) return;
        var pChanged = var_1121 != var_4198 || var_3030 != var_6914 || var_15268 != var_9191;
        var bChanged = var_15031 != var_7895 || var_3737 != var_15474;
        if (!pChanged && !bChanged) return;
        fullSwapCalls++;
        if (pChanged) {
            var ent = owner.mClientEnt;
            var ht = HeroType.var_10900[var_1121];
            if (ent.mCombatBroadcast.mEquippedItem != null && ent.var_13101 != ht) {
                ent.mCombatBroadcast.mEquippedItem = null;
            }
            var localRune = owner.mProfileManager.GetRuneIndexForHeroAndScoringType(null, 1, "p");
            ent.LoadHeroType(ht, localRune);
            if (ht.var_7475 != null) ent.mCombatBroadcast.var_10873 = 1;
            ent.ResetGfxType();
            ent.mHeroDataList[0].var_12111 = ht.var_12455;
            ent.mHeroDataList[0].mRuneIndex = localRune;
        }
        if (bChanged) {
            var bot = owner.mEntities[2];
            var ht = HeroType.var_10900[var_15031];
            if (bot.mCombatBroadcast.mEquippedItem != null && bot.var_13101 != ht) {
                bot.mCombatBroadcast.mEquippedItem = null;
            }
            bot.LoadHeroType(ht, 0);
            if (ht.var_7475 != null) bot.mCombatBroadcast.var_10873 = 1;
            bot.ResetGfxType();
            bot.mHeroDataList[0].var_12111 = ht.var_12455;
        }
    }
}

class TestOnlineTrainingMain {
    static function assertEq(a:Dynamic, b:Dynamic, msg:String):Void {
        if (a != b) throw msg + ": expected " + Std.string(b) + ", got " + Std.string(a);
    }

    static function initHeroes():Void {
        HeroType.var_10900 = [
            {var_12455: 1, mBaseWeapon1: "Sword", mBaseWeapon2: "Hammer", speed: 5.0, var_7475: null, mCostumes: [{mCostumeID: 10}]},
            {var_12455: 2, mBaseWeapon1: "Scythe", mBaseWeapon2: "Gauntlets", speed: 9.0, var_7475: [1, 2], mCostumes: [{mCostumeID: 20}]},
            {var_12455: 3, mBaseWeapon1: "Spear", mBaseWeapon2: "Katars", speed: 3.0, var_7475: null, mCostumes: [{mCostumeID: 30}]}
        ];
        HeroType.gHeroTypesByID = [null, HeroType.var_10900[0], HeroType.var_10900[1], HeroType.var_10900[2]];
    }

    static function stateSummary(c:SimCore):String {
        var parts = [for (e in c.mEntities)
            Std.string(e.posX) + ":" + e.var_13101.var_12455 + ":" + e.mRuneIndex
            + ":" + (e.mCombatBroadcast.mEquippedItem != null ? e.mCombatBroadcast.mEquippedItem.mItemType.mItemName : "none")
            + ":" + e.mCombatBroadcast.mPickedUpItemTimestamp
            + ":" + e.mCombatBroadcast.var_10873
            + ":" + e.var_2947
        ];
        return parts.join("|") + "#ic=" + ItemData.sItemIdCounter;
    }

    static function main():Void {
        initHeroes();

        // Build deterministic input patterns for Host (slot 0) and Guest (slot 1).
        // Guest presses movement right around frame 38..46 to trigger rollbacks across the hero swap!
        function hostInput(f:Int):UInt return (f % 7 < 4) ? 1 : 2;
        function guestInput(f:Int):UInt return (f >= 38 && f <= 46) ? 2 : ((f % 5 < 3) ? 1 : 0);

        // --- PASS 1: Run Host (slot 0, local rune preference = 2) and record packets ---
        var hostToGuest:Array<PacketRecord> = [];
        ItemData.sItemIdCounter = 0;
        var hostCore = new SimCore(2);
        var hostMenu = new FakeTrainingMenu(hostCore);
        ScreenManager.owner = hostCore;
        ScreenManager.screenTrainingMenu = hostMenu;
        OnlineTraining.active = true;
        OnlineTraining.localSlot = 0;
        assertEq(OnlineTraining.findHumans(hostCore).length, 2, "both humans detected despite UInt mAvatar=0");
        assertEq(OnlineTraining.findDummy(hostCore), hostCore.mEntities[2], "dummy detected via mEliminationTimestamp");
        TrainingSync.reset();
        TrainingSync.init();
        P2PSession.pipe = {
            name: "sim",
            send: function(_:Dynamic, b:ByteArray):Void {
                hostToGuest.push({sentFrame: P2PSession.currentFrame(hostCore), data: b.clone()});
            }
        };
        P2PSession.start(42, 0);
        // Mark peer ready immediately
        var rdy = new ByteArray(); rdy.writeByte(1); rdy.writeInt(42); rdy.writeByte(1);
        P2PSession.pipeReceived(rdy);

        var hostFrames = new IntMap<String>();
        var hostTicks = 0;
        var didWeaponMenu = false;
        var didHeroMenu = false;
        var unpauseAtTick = -1;

        while (P2PSession.currentFrame(hostCore) < 100 && hostTicks < 260) {
            hostTicks++;
            var curF = P2PSession.currentFrame(hostCore);
            // Feed Guest's inputs with a 4-frame lag so Host experiences real rollbacks (including across swaps!)
            if (curF >= 4) {
                var gf = curF - 4;
                var pkt = new ByteArray();
                pkt.writeByte(2); pkt.writeInt(42); pkt.writeByte(1); pkt.writeInt(curF); pkt.writeByte(1);
                pkt.writeInt(gf); pkt.writeShort(cast guestInput(gf)); pkt.writeShort(0);
                P2PSession.pipeReceived(pkt);
            }

            // Scenario 1: Open menu at frame 18, pause, switch player weapon TWICE + bot weapon via confirm + bot dmg, then close
            if (!didWeaponMenu && curF == 18) {
                didWeaponMenu = true;
                TrainingSync.pauseKey(hostCore, "F7", 0);
            }
            if (TrainingSync.paused && curF == 21 && unpauseAtTick < 0) {
                // Click Give Weapon twice (Sword -> Hammer -> Sword), Bot Give Weapon via direct confirm (method_602), and Bot Damage
                hostMenu.method_2973(hostMenu.var_2352[4], 1);
                hostMenu.method_2973(hostMenu.var_2352[4], 1);
                hostMenu.var_10869 = 1;
                hostMenu.method_602(hostMenu.var_2352[16]); // direct confirm press!
                hostMenu.var_3068 = 70;
                hostMenu.method_602(hostMenu.var_2352[23]); // direct confirm press!
                // Toggle Damage Reset (idx 24) while paused: UI must reflect UI_On and enable Reset Mode (idx 26)
                // immediately while live var_2845 stays false until P + 1!
                hostMenu.method_2973(hostMenu.var_2352[24], 1);
                assertEq(hostMenu.lastRenderedValue.get(24), "UI_On", "Damage Reset displays UI_On immediately while paused");
                assertEq(hostMenu.lastRowEnabled.get(26), true, "Reset Mode enables immediately while paused");
                assertEq(hostMenu.var_2845, false, "live var_2845 stays untouched until P + 1");
                TrainingSync.setDrift(2);
                assertEq(TrainingSync.displayDrift(), 2, "drift preview updates immediately while paused");
                assertEq(bh.platform.DummyDrift.mode, 0, "live drift stays untouched until P + 1");
                unpauseAtTick = hostTicks + 2;
            }

            // Scenario 2: Open menu at frame 40, pause at 43 (NOT a snapshot frame!), swap Player Hero (0->1, transforming!) & Bot Hero (0->2), close menu!
            if (!didHeroMenu && curF == 40) {
                didHeroMenu = true;
                TrainingSync.pauseKey(hostCore, "F7", 0);
            }
            if (TrainingSync.paused && curF == 43 && unpauseAtTick < 0) {
                hostMenu.var_1121 = 1; // Scythe/Gauntlets, speed 9, transforming hero!
                hostMenu.var_15031 = 2; // Spear/Katars, speed 3!
                hostMenu.method_8867(); // closes menu -> schedules CMD_SWAP_HERO
                unpauseAtTick = hostTicks + 1;
            }

            if (unpauseAtTick == hostTicks) {
                TrainingSync.pauseKey(hostCore, "F7", 0); // unpause
                unpauseAtTick = -1;
            }

            hostCore.stepTick(0, hostInput(curF));
            var afterF = P2PSession.currentFrame(hostCore);
            if (!TrainingSync.paused) {
                hostFrames.set(afterF, stateSummary(hostCore));
            }
        }
        // Feed final remaining guest inputs so Host reaches confirmed state at frame 100
        for (gf in 90...101) {
            var pkt = new ByteArray();
            pkt.writeByte(2); pkt.writeInt(42); pkt.writeByte(1); pkt.writeInt(100); pkt.writeByte(1);
            pkt.writeInt(gf); pkt.writeShort(cast guestInput(gf)); pkt.writeShort(0);
            P2PSession.pipeReceived(pkt);
        }
        hostCore.stepTick(0, hostInput(100));
        var hostFinal = stateSummary(hostCore);
        var hostFullSwaps = hostMenu.fullSwapCalls;
        assertEq(hostCore.mEntities[0].var_13101.var_12455, 2, "host swapped P0 hero");
        assertEq(hostCore.mEntities[0].mRuneIndex, 2, "host P0 rune");
        assertEq(hostCore.mEntities[0].mCombatBroadcast.mEquippedItem, null, "host P0 weapon cleared on hero swap");
        assertEq(hostCore.mEntities[0].mCombatBroadcast.var_10873, 1, "host P0 transform state");
        assertEq(hostCore.mEntities[2].var_13101.var_12455, 3, "host swapped Bot hero");
        assertEq(hostCore.mEntities[2].var_2947, 70, "host bot damage");
        assertEq(P2PSession.rollbackCount > 0, true, "host experienced rollbacks");

        // --- PASS 2: Run Guest (slot 1, DIFFERENT local rune preference = 0!) ---
        // Deliver Host's packets with +5 frame latency (forcing pause rewind!) AND deliberately
        // deliver CMD_PAUSE(0) BEFORE CMD_SWAP_HERO (testing strict seq reorder buffer!).
        ItemData.sItemIdCounter = 0;
        var guestCore = new SimCore(0);
        var guestMenu = new FakeTrainingMenu(guestCore);
        ScreenManager.owner = guestCore;
        ScreenManager.screenTrainingMenu = guestMenu;
        OnlineTraining.active = true;
        OnlineTraining.localSlot = 1;
        TrainingSync.reset();
        TrainingSync.init();
        P2PSession.pipe = { name: "sim", send: function(_:Dynamic, _b:ByteArray):Void {} };
        P2PSession.start(42, 1);
        var rdy0 = new ByteArray(); rdy0.writeByte(1); rdy0.writeInt(42); rdy0.writeByte(0);
        P2PSession.pipeReceived(rdy0);

        // Reorder adjacent CMD packets sent around frame 43 so CMD_PAUSE(0) arrives before CMD_SWAP_HERO!
        var delivered = [for (_ in hostToGuest) false];
        var guestTicks = 0;
        while (P2PSession.currentFrame(guestCore) < 101 && guestTicks < 320) {
            guestTicks++;
            var curF = P2PSession.currentFrame(guestCore);
            // Deliver packets with +5 frame lag (and reverse order within the same sentFrame to simulate UDP reordering!)
            var i = hostToGuest.length - 1;
            while (i >= 0) {
                if (!delivered[i] && hostToGuest[i].sentFrame + 5 <= curF + (TrainingSync.paused ? 10 : 0)) {
                    delivered[i] = true;
                    P2PSession.pipeReceived(hostToGuest[i].data.clone());
                }
                i--;
            }
            guestCore.stepTick(1, guestInput(guestCore.mbGameSteppingPaused ? curF : curF + 1));
        }
        // Drain any remaining packets from Host and run a rollback tick if any late inputs arrived for <= 101
        for (i in 0...hostToGuest.length) {
            if (!delivered[i]) {
                delivered[i] = true;
                P2PSession.pipeReceived(hostToGuest[i].data.clone());
            }
        }
        // Freeze clock at frame 101 so Guest applies any final rollback for frames 97..101 without advancing to 102
        guestCore.mbGameSteppingPaused = true;
        guestCore.stepTick(1, guestInput(101));
        var guestFinal = stateSummary(guestCore);

        assertEq(P2PSession.desyncCount, 0, "zero desyncs between Host and Guest");
        assertEq(guestFinal, hostFinal, "bit-for-bit identical final state across Host and Guest");
        assertEq(guestMenu.var_2845, true, "guest applied synced Damage Reset at P + 1");
        assertEq(bh.platform.DummyDrift.mode, 2, "guest applied synced drift at P + 1");
        assertEq(guestMenu.fullSwapCalls, 2, "guest ran full hero swap once per swap (replays skipped sound reload)");
        assertEq(hostFullSwaps, 2, "host ran full hero swap once per swap");

        // --- PASS 3: High-ping (inputDelay = 2) + snapshot-boundary (frame % 5 == 1) weapon & hero swap ---
        // Host pauses at frame 20 (so weapon equip lands on frame 21, a snapshot frame: 21 % 5 == 1!),
        // then pauses at frame 45 (so hero swap lands on frame 46, a snapshot frame: 46 % 5 == 1!).
        // Guest receives packets with +6 frame lag (forcing rewindToPauseFrame with inputDelay = 2!).
        var hostToGuest2:Array<PacketRecord> = [];
        ItemData.sItemIdCounter = 0;
        var hCore2 = new SimCore(1);
        var hMenu2 = new FakeTrainingMenu(hCore2);
        ScreenManager.owner = hCore2;
        ScreenManager.screenTrainingMenu = hMenu2;
        OnlineTraining.active = true;
        OnlineTraining.localSlot = 0;
        assertEq(OnlineTraining.findHumans(hostCore).length, 2, "both humans detected despite UInt mAvatar=0");
        assertEq(OnlineTraining.findDummy(hostCore), hostCore.mEntities[2], "dummy detected via mEliminationTimestamp");
        TrainingSync.reset();
        TrainingSync.init();
        P2PSession.pipe = {
            name: "sim2",
            send: function(_:Dynamic, b:ByteArray):Void {
                hostToGuest2.push({sentFrame: P2PSession.currentFrame(hCore2), data: b.clone()});
            }
        };
        P2PSession.start(99, 0);
        P2PSession.inputDelay = 2;
        var rdyA = new ByteArray(); rdyA.writeByte(1); rdyA.writeInt(99); rdyA.writeByte(1);
        P2PSession.pipeReceived(rdyA);

        var t2 = 0;
        var didW2 = false;
        var didH2 = false;
        var unpause2 = -1;
        while (P2PSession.currentFrame(hCore2) < 80 && t2 < 260) {
            t2++;
            var cf = P2PSession.currentFrame(hCore2);
            if (cf >= 4) {
                var gf = cf - 4;
                var pkt = new ByteArray();
                pkt.writeByte(2); pkt.writeInt(99); pkt.writeByte(1); pkt.writeInt(cf); pkt.writeByte(1);
                pkt.writeInt(gf); pkt.writeShort(cast guestInput(gf)); pkt.writeShort(0);
                P2PSession.pipeReceived(pkt);
            }
            // inputDelay=2 -> pause lead = 2 + 3 = 5, so scheduling pause at cf=15 pauses at frame 20 -> equip at 21 (21%5==1)!
            if (!didW2 && cf == 15) {
                didW2 = true;
                TrainingSync.pauseKey(hCore2, "F7", 0);
            }
            if (TrainingSync.paused && cf == 20 && unpause2 < 0) {
                hMenu2.method_2973(hMenu2.var_2352[4], 1); // Sword -> Hammer on frame 21!
                unpause2 = t2 + 1;
            }
            // Scheduling pause at cf=40 pauses at frame 45 -> hero swap at 46 (46%5==1)!
            if (!didH2 && cf == 40) {
                didH2 = true;
                TrainingSync.pauseKey(hCore2, "F7", 0);
            }
            if (TrainingSync.paused && cf == 45 && unpause2 < 0) {
                hMenu2.var_1121 = 1;
                hMenu2.method_8867();
                unpause2 = t2 + 1;
            }
            if (unpause2 == t2) {
                TrainingSync.pauseKey(hCore2, "F7", 0);
                unpause2 = -1;
            }
            hCore2.stepTick(0, hostInput(cf));
        }
        for (gf in 70...82) {
            var pkt = new ByteArray();
            pkt.writeByte(2); pkt.writeInt(99); pkt.writeByte(1); pkt.writeInt(81); pkt.writeByte(1);
            pkt.writeInt(gf); pkt.writeShort(cast guestInput(gf)); pkt.writeShort(0);
            P2PSession.pipeReceived(pkt);
        }
        hCore2.mbGameSteppingPaused = true;
        hCore2.stepTick(0, hostInput(80));
        var hFinal2 = stateSummary(hCore2);

        // Guest with inputDelay = 2 and +6 frame lag (forces rewindToPauseFrame with inputDelay = 2!)
        ItemData.sItemIdCounter = 0;
        var gCore2 = new SimCore(3);
        var gMenu2 = new FakeTrainingMenu(gCore2);
        ScreenManager.owner = gCore2;
        ScreenManager.screenTrainingMenu = gMenu2;
        OnlineTraining.active = true;
        OnlineTraining.localSlot = 1;
        TrainingSync.reset();
        TrainingSync.init();
        P2PSession.pipe = { name: "sim2", send: function(_:Dynamic, _b:ByteArray):Void {} };
        P2PSession.start(99, 1);
        P2PSession.inputDelay = 2;
        var rdyB = new ByteArray(); rdyB.writeByte(1); rdyB.writeInt(99); rdyB.writeByte(0);
        P2PSession.pipeReceived(rdyB);

        var del2 = [for (_ in hostToGuest2) false];
        var gt2 = 0;
        while (P2PSession.currentFrame(gCore2) < 80 && gt2 < 320) {
            gt2++;
            var cf = P2PSession.currentFrame(gCore2);
            var i = hostToGuest2.length - 1;
            while (i >= 0) {
                if (!del2[i] && hostToGuest2[i].sentFrame + 6 <= cf + (TrainingSync.paused ? 10 : 0)) {
                    del2[i] = true;
                    P2PSession.pipeReceived(hostToGuest2[i].data.clone());
                }
                i--;
            }
            gCore2.stepTick(1, guestInput(cf));
        }
        for (i in 0...hostToGuest2.length) {
            if (!del2[i]) {
                del2[i] = true;
                P2PSession.pipeReceived(hostToGuest2[i].data.clone());
            }
        }
        gCore2.mbGameSteppingPaused = true;
        gCore2.stepTick(1, guestInput(80));
        var gFinal2 = stateSummary(gCore2);

        assertEq(P2PSession.desyncCount, 0, "zero desyncs at delay=2 with snapshot-boundary swaps");
        assertEq(gFinal2, hFinal2, "bit-for-bit identical final state at delay=2 with snapshot-boundary swaps");

        // --- PASS 4A: Heavy packet loss (25% random drops + 22-frame burst blackout > REDUNDANCY=12
        // + startup drops + out-of-order delivery) with non-zero Host, Guest, and Dummy bot inputs! ---
        function hostInput4(f:Int):UInt return (f % 3 == 0) ? 1 : ((f % 5 == 0) ? 2 : 0);
        function guestInput4(f:Int):UInt return (f % 4 == 1) ? 2 : ((f % 6 == 0) ? 1 : 0);
        function botInput4(f:Int):UInt return (f % 7 < 2) ? 1 : ((f % 11 == 0) ? 2 : 0);

        var hToG4:Array<PacketRecord> = [];
        var maxPktFramesSeen = 0;
        ItemData.sItemIdCounter = 0;
        var hCore4 = new SimCore(0);
        var hMenu4 = new FakeTrainingMenu(hCore4);
        ScreenManager.owner = hCore4;
        ScreenManager.screenTrainingMenu = hMenu4;
        OnlineTraining.active = true;
        OnlineTraining.localSlot = 0;
        assertEq(OnlineTraining.findHumans(hostCore).length, 2, "both humans detected despite UInt mAvatar=0");
        assertEq(OnlineTraining.findDummy(hostCore), hostCore.mEntities[2], "dummy detected via mEliminationTimestamp");
        TrainingSync.reset();
        TrainingSync.init();
        P2PSession.pipe = {
            name: "lossy",
            send: function(_:Dynamic, b:ByteArray):Void {
                var c = b.clone();
                if (c.length >= 11 && c.bytes[0] == 2) {
                    var cnt = c.bytes[10] & 0xff;
                    if (cnt > maxPktFramesSeen) maxPktFramesSeen = cnt;
                    assertEq(cnt <= 64, true, "PKT_INPUT chunk size stays within safe MTU cap");
                }
                hToG4.push({sentFrame: P2PSession.currentFrame(hCore4), data: c});
            }
        };
        P2PSession.start(77, 0);
        var rdy4A = new ByteArray(); rdy4A.writeByte(1); rdy4A.writeInt(77); rdy4A.writeByte(1);
        P2PSession.pipeReceived(rdy4A);

        // Run Host for 120 frames. During frames 31..52 (22 frames > REDUNDANCY=12!), all Host->Guest
        // packets are dropped, so Guest's ack stays stuck at 30 until recovery packets arrive around frame 57!
        var t4 = 0;
        while (P2PSession.currentFrame(hCore4) < 120 && t4 < 300) {
            t4++;
            var cf = P2PSession.currentFrame(hCore4);
            // Feed Guest's inputs (lagged by 2f, with ack frozen at 30 across the blackout + RTT!)
            if (cf >= 2) {
                var gf = cf - 2;
                var ackVal = (cf >= 31 && cf <= 56) ? 30 : cf;
                var pkt = new ByteArray();
                pkt.writeByte(2); pkt.writeInt(77); pkt.writeByte(1); pkt.writeInt(ackVal); pkt.writeByte(1);
                pkt.writeInt(gf); pkt.writeShort(cast guestInput4(gf)); pkt.writeShort(0);
                P2PSession.pipeReceived(pkt);
            }
            // Step Host with non-zero bot inputs too
            hCore4.mServerTimeLastTick = hCore4.mServerTimeThisTick;
            hCore4.mServerTimeThisTick = cast (Std.int(hCore4.mServerTimeThisTick) + 16);
            P2PSession.beforeSimulation(hCore4);
            var curT4:UInt = cast (Std.int(hCore4.mServerTimeThisTick) - (Std.int(hCore4.mServerTimeThisTick) % 16));
            var lastT4:UInt = cast (Std.int(hCore4.mServerTimeLastTick) - (Std.int(hCore4.mServerTimeLastTick) % 16));
            if (curT4 != lastT4) {
                var fSample = Std.int(curT4) >> 4;
                var hBits = hostInput4(fSample);
                var bBits = botInput4(fSample);
                RemoteInput.feed(hCore4.mEntities[0].mPlayerInput, curT4, hBits);
                hCore4.mEntities[0].mPlayerInput.var_14156 = hBits;
                bh.platform.Hooks.inputSampled.fire3(hCore4.mEntities[0].mPlayerInput, curT4, hBits);
                RemoteInput.feed(hCore4.mEntities[2].mPlayerInput, curT4, bBits);
                hCore4.mEntities[2].mPlayerInput.var_14156 = bBits;
                bh.platform.Hooks.inputSampled.fire3(hCore4.mEntities[2].mPlayerInput, curT4, bBits);
                P2PSession.onInputsFlushed(curT4);
            }
            if (hCore4.mbDoRollback) {
                var snapT:UInt = cast (Std.int(hCore4.mServerTimeRollback) + 16);
                @:privateAccess hCore4.loadSnap(Std.int(snapT) >> 4);
                lastT4 = hCore4.mServerTimeRollback;
            }
            var steps4 = curT4 > lastT4 ? ((Std.int(curT4) - Std.int(lastT4)) >> 4) : 0;
            var simT4 = lastT4;
            for (si in 0...steps4) {
                simT4 = cast (Std.int(simT4) + 16);
                TrainingSync.onSimStep(hCore4, simT4);
                var sf4 = Std.int(simT4) >> 4;
                if (!(hCore4.mbDoRollback && si == 0) && (sf4 % 5) == 1) {
                    @:privateAccess hCore4.saveSnap(sf4);
                }
                for (e in hCore4.mEntities) {
                    var bits = RemoteInput.bitsAt(e.mPlayerInput, simT4);
                    var dir = ((bits & 1) != 0 ? 1.0 : 0.0) - ((bits & 2) != 0 ? 1.0 : 0.0);
                    e.velX = dir * e.speed;
                    e.posX += e.velX;
                }
            }
            hCore4.mbDoRollback = false;
        }
        // Feed remaining final guest inputs to Host
        for (gf in 115...121) {
            var pkt = new ByteArray();
            pkt.writeByte(2); pkt.writeInt(77); pkt.writeByte(1); pkt.writeInt(120); pkt.writeByte(1);
            pkt.writeInt(gf); pkt.writeShort(cast guestInput4(gf)); pkt.writeShort(0);
            P2PSession.pipeReceived(pkt);
        }
        hCore4.mbGameSteppingPaused = true;
        hCore4.stepTick(0, hostInput4(120));
        var hFinal4 = stateSummary(hCore4);
        assertEq(maxPktFramesSeen > 12, true, "ack-driven retransmission expanded past REDUNDANCY=12 during blackout");

        // Now replay Host's packets to Guest through a brutal lossy + out-of-order channel:
        // - Drop startup packets (sentFrame <= 2)
        // - Drop EVERY packet during the 22-frame blackout (sentFrame 31..52)
        // - Drop ~25% of all other packets (sentFrame % 4 == 1)
        // - Deliver surviving packets out of order (reverse order + 2-frame jitter)
        ItemData.sItemIdCounter = 0;
        var gCore4 = new SimCore(0);
        var gMenu4 = new FakeTrainingMenu(gCore4);
        ScreenManager.owner = gCore4;
        ScreenManager.screenTrainingMenu = gMenu4;
        OnlineTraining.active = true;
        OnlineTraining.localSlot = 1;
        TrainingSync.reset();
        TrainingSync.init();
        P2PSession.pipe = { name: "lossy", send: function(_:Dynamic, _b:ByteArray):Void {} };
        P2PSession.start(77, 1);
        var rdy4B = new ByteArray(); rdy4B.writeByte(1); rdy4B.writeInt(77); rdy4B.writeByte(0);
        P2PSession.pipeReceived(rdy4B);

        var kept4:Array<PacketRecord> = [];
        for (rec in hToG4) {
            var sf = rec.sentFrame;
            if (sf <= 2) continue; // startup drop
            if (sf >= 31 && sf <= 52) continue; // 22-frame consecutive blackout (> REDUNDANCY=12!)
            if (sf < 118 && (sf % 4) == 1) continue; // 25% random drop throughout match
            kept4.push(rec);
        }
        var del4 = [for (_ in kept4) false];
        var gt4 = 0;
        var wallTick4 = 0;
        while (P2PSession.currentFrame(gCore4) < 120 && gt4 < 400) {
            gt4++;
            wallTick4++;
            // Deliver packets based on wall-clock ticks (even while Guest is stalled at MAX_PREDICTION!)
            // in reverse order to simulate UDP reordering!
            var i = kept4.length - 1;
            while (i >= 0) {
                var jitter = (i % 3);
                if (!del4[i] && kept4[i].sentFrame + 2 + jitter <= wallTick4) {
                    del4[i] = true;
                    P2PSession.pipeReceived(kept4[i].data.clone());
                }
                i--;
            }
            var cf = P2PSession.currentFrame(gCore4);
            // Note: SimCore.stepTick samples guestInput4 at curFrame+1 (the tick's curTime)
            gCore4.stepTick(1, guestInput4(cf + 1));
        }
        for (i in 0...kept4.length) {
            if (!del4[i]) {
                del4[i] = true;
                P2PSession.pipeReceived(kept4[i].data.clone());
            }
        }
        gCore4.mbGameSteppingPaused = true;
        gCore4.stepTick(1, guestInput4(120));
        var gFinal4 = stateSummary(gCore4);

        assertEq(P2PSession.currentFrame(gCore4), 120, "Guest recovered from 22-frame blackout and reached frame 120");
        assertEq(P2PSession.desyncCount, 0, "zero desyncs across 25% loss + 22-frame burst blackout + reordering");
        assertEq(P2PSession.waitCount > 0, true, "Guest stalled at MAX_PREDICTION during blackout instead of fabricating inputs");
        assertEq(gFinal4, hFinal4, "bit-for-bit identical final state across Host and Guest after heavy packet loss");

        // --- PASS 4B: Out-of-order single-frame gap (frame 3 arrives before frame 2) ---
        // Verifies: (1) remoteConfirmedFrame does NOT skip over missing frame 2,
        // (2) buffered frame 3 is NOT overwritten by frame 1's hold during prediction/rollback,
        // (3) once frame 2 arrives late, rollback converges bit-for-bit with zero-loss reference.
        function runSingleGapScenario(outOfOrder:Bool):String {
            ItemData.sItemIdCounter = 0;
            var c = new SimCore(0);
            var m = new FakeTrainingMenu(c);
            ScreenManager.owner = c;
            ScreenManager.screenTrainingMenu = m;
            OnlineTraining.active = true;
            OnlineTraining.localSlot = 1;
            TrainingSync.reset();
            TrainingSync.init();
            P2PSession.pipe = { name: "ooo", send: function(_:Dynamic, _b:ByteArray):Void {} };
            P2PSession.start(88, 1);
            var r = new ByteArray(); r.writeByte(1); r.writeInt(88); r.writeByte(0);
            P2PSession.pipeReceived(r);

            function sendSingle(f:Int, bits:Int, botBits:Int):Void {
                var p = new ByteArray();
                p.writeByte(2); p.writeInt(88); p.writeByte(0); p.writeInt(f); p.writeByte(1);
                p.writeInt(f); p.writeShort(bits); p.writeShort(botBits);
                P2PSession.pipeReceived(p);
            }

            sendSingle(0, 0, 0);
            sendSingle(1, 0, 0);
            if (!outOfOrder) {
                sendSingle(2, 1, 2);
                sendSingle(3, 2, 1);
                sendSingle(4, 1, 0);
                sendSingle(5, 0, 1);
            } else {
                // Deliver frame 3 BEFORE frame 2!
                sendSingle(3, 2, 1);
            }
            for (step in 1...6) {
                if (outOfOrder && step == 4) {
                    // Verify remoteConfirmedFrame stayed at 1 while frame 2 is missing!
                    assertEq(@:privateAccess P2PSession.remoteConfirmedFrame, 1, "remoteConfirmedFrame stays contiguous at 1 before frame 2 arrives");
                    // Now deliver missing frame 2 and future frames 4, 5
                    sendSingle(2, 1, 2);
                    assertEq(@:privateAccess P2PSession.remoteConfirmedFrame, 3, "remoteConfirmedFrame jumps contiguously 1->3 once frame 2 arrives");
                    sendSingle(4, 1, 0);
                    sendSingle(5, 0, 1);
                }
                c.stepTick(1, 0);
            }
            c.mbGameSteppingPaused = true;
            c.stepTick(1, 0);
            return stateSummary(c);
        }
        var refGap = runSingleGapScenario(false);
        var oooGap = runSingleGapScenario(true);
        assertEq(oooGap, refGap, "out-of-order gap converges bit-for-bit with zero-loss reference");

        // --- PASS 4C: Single-tick 18-frame hitch (> REDUNDANCY=12) transmits ALL 18 frames ---
        ItemData.sItemIdCounter = 0;
        var hitchCore = new SimCore(0);
        ScreenManager.owner = hitchCore;
        OnlineTraining.active = true;
        OnlineTraining.localSlot = 0;
        assertEq(OnlineTraining.findHumans(hostCore).length, 2, "both humans detected despite UInt mAvatar=0");
        assertEq(OnlineTraining.findDummy(hostCore), hostCore.mEntities[2], "dummy detected via mEliminationTimestamp");
        TrainingSync.reset();
        TrainingSync.init();
        var hitchFramesSent = new IntMap<Bool>();
        P2PSession.pipe = {
            name: "hitch",
            send: function(_:Dynamic, b:ByteArray):Void {
                var c = b.clone();
                if (c.length >= 11 && c.bytes[0] == 2) {
                    c.position = 10;
                    var cnt = c.readUnsignedByte();
                    for (_ in 0...cnt) {
                        var ff = c.readInt();
                        c.readUnsignedShort();
                        c.readUnsignedShort();
                        hitchFramesSent.set(ff, true);
                    }
                }
            }
        };
        P2PSession.start(91, 0);
        var rH = new ByteArray(); rH.writeByte(1); rH.writeInt(91); rH.writeByte(1);
        P2PSession.pipeReceived(rH);
        hitchCore.stepTick(0, 1); // ready = true, localLatestFrame = 1
        // Peer acks frame 1, then local PC hitches 18 frames in one tick (frame 1 -> frame 19)!
        var ackH = new ByteArray();
        ackH.writeByte(2); ackH.writeInt(91); ackH.writeByte(1); ackH.writeInt(1); ackH.writeByte(1);
        ackH.writeInt(1); ackH.writeShort(0); ackH.writeShort(0);
        P2PSession.pipeReceived(ackH);
        hitchFramesSent = new IntMap<Bool>();
        P2PSession.onInputsFlushed(cast (19 << 4));
        for (f in 2...20) {
            assertEq(hitchFramesSent.exists(f), true, "18-frame hitch transmitted frame " + f + " (no frames dropped past REDUNDANCY=12)");
        }

        // --- PASS 5: TrainingManager bot reset timer (var_15339) & reaction flags survive rollback ---
        // Reproduces the exact bug where one peer predicts across a bot reset (clearing var_15339 = 0)
        // or predicts a late hit (pushing var_15339 forward), then rolls back: without TrainingManager
        // snapshotting in TrainingSync, the bot resets on different frames on Host vs Guest.
        function runBotResetRollbackSim(withLagAndRollback:Bool):String {
            ItemData.sItemIdCounter = 0;
            var c = new SimCore(0);
            var m = new FakeTrainingMenu(c);
            ScreenManager.owner = c;
            ScreenManager.screenTrainingMenu = m;
            OnlineTraining.active = true;
            OnlineTraining.localSlot = 1;
            TrainingSync.reset();
            TrainingSync.init();
            P2PSession.pipe = { name: "tm", send: function(_:Dynamic, _b:ByteArray):Void {} };
            P2PSession.start(95, 1);
            var r = new ByteArray(); r.writeByte(1); r.writeInt(95); r.writeByte(0);
            P2PSession.pipeReceived(r);

            // Host hits the bot on frame 10 (bits=1 -> sets reset deadline to frame 20 = 320ms),
            // then stays neutral on frames 11..17, then hits AGAIN on frame 18 (bits=1 -> pushes deadline to frame 28 = 448ms)!
            function hostBits(f:Int):Int return (f == 10 || f == 18) ? 1 : 0;
            function feedFrame(f:Int):Void {
                var p = new ByteArray();
                p.writeByte(2); p.writeInt(95); p.writeByte(0); p.writeInt(f); p.writeByte(1);
                p.writeInt(f); p.writeShort(hostBits(f)); p.writeShort(0);
                P2PSession.pipeReceived(p);
            }

            // Step 35 frames: with lag=4f, Guest predicts frames 18..21 as bits=0, so at frame 20
            // Guest's bot RESETS (clearing var_15339=0 and resetting posX=300, dmg=0)! Then at tick 22
            // Host's frame 18 (bits=1) arrives, rolling Guest back to snap frame 16: TrainingSync MUST
            // restore var_15339=320 so frame 18's hit re-pushes var_15339=448 and resets at frame 28!
            for (tick in 0...36) {
                if (!withLagAndRollback) {
                    feedFrame(tick);
                } else if (tick >= 4) {
                    feedFrame(tick - 4);
                }
                c.mServerTimeLastTick = c.mServerTimeThisTick;
                c.mServerTimeThisTick = cast (Std.int(c.mServerTimeThisTick) + 16);
                P2PSession.beforeSimulation(c);
                var curT:UInt = cast (Std.int(c.mServerTimeThisTick) - (Std.int(c.mServerTimeThisTick) % 16));
                var lastT:UInt = cast (Std.int(c.mServerTimeLastTick) - (Std.int(c.mServerTimeLastTick) % 16));
                if (c.mbDoRollback) {
                    var snapT:UInt = cast (Std.int(c.mServerTimeRollback) + 16);
                    @:privateAccess c.loadSnap(Std.int(snapT) >> 4);
                    lastT = c.mServerTimeRollback;
                }
                var steps = curT > lastT ? ((Std.int(curT) - Std.int(lastT)) >> 4) : 0;
                var simT = lastT;
                for (si in 0...steps) {
                    simT = cast (Std.int(simT) + 16);
                    TrainingSync.onSimStep(c, simT);
                    var sf = Std.int(simT) >> 4;
                    if (!(c.mbDoRollback && si == 0) && (sf % 5) == 1) {
                        @:privateAccess c.saveSnap(sf);
                    }
                    var bot = c.mEntities[2];
                    var hBits = RemoteInput.bitsAt(c.mEntities[0].mPlayerInput, simT);
                    var tm = c.mTrainingManager;
                    if (hBits == 1) {
                        // Simulate a hit on the dummy: knocks it back, adds damage, sets reset timer +160ms
                        bot.posX += 40.0;
                        bot.var_2947 += 25;
                        tm.var_15339 = cast (Std.int(simT) + 160);
                        tm.mbTrainingBotShouldDodge = true;
                    } else if (tm.var_15339 != 0 && simT >= tm.var_15339) {
                        // Simulate TrainingManager.method_2085 bot damage & position reset
                        bot.posX = 300.0;
                        bot.var_2947 = 0;
                        tm.var_15339 = 0;
                        tm.mbTrainingBotShouldDodge = false;
                    }
                }
                c.mbDoRollback = false;
            }
            if (withLagAndRollback) {
                for (f in 32...37) feedFrame(f);
                c.mbGameSteppingPaused = true;
                c.stepTick(1, 0);
            }
            return stateSummary(c) + "|tm=" + c.mTrainingManager.var_15339 + ":" + c.mTrainingManager.mbTrainingBotShouldDodge;
        }
        var tmRef = runBotResetRollbackSim(false);
        var tmRollback = runBotResetRollbackSim(true);
        assertEq(tmRollback, tmRef, "TrainingManager reset timer and reaction flags converge identically across rollbacks");

        // --- PASS 6: 11.02 Entity layout (masked mCurrLives, mCurrHeroDataIdx HP, mColorScheme CombatState) ---
        // Also verify asymmetric per-peer Entity.LOCAL bits (Host=9/1/41 vs Guest=1/9/33) produce identical hashes
        var entP1 = new SimEntity1102(0x12345678, 4);
        var entP1Remote = new SimEntity1102(0x11111111, 5);
        entP1.mEliminationTimestamp = Entity.PLAYER | Entity.LOCAL;
        entP1Remote.mEliminationTimestamp = Entity.PLAYER;
        var entP2Remote = new SimEntity1102(0x9abcdef0, 4);
        var entP2 = new SimEntity1102(0x22222222, 5);
        entP2Remote.mEliminationTimestamp = Entity.PLAYER;
        entP2.mEliminationTimestamp = Entity.PLAYER | Entity.LOCAL;
        entP1.mColorScheme.mEquippedItem = new ItemData({mItemName: "Pistol"}, 0, 10, 1);
        entP2Remote.mColorScheme.mEquippedItem = new ItemData({mItemName: "Pistol"}, 0, 10, 1);
        assertEq(OnlineTraining.combatState(entP1), entP1.mColorScheme, "combatState resolves mColorScheme over Companion");
        assertEq(OnlineTraining.heroDataList(entP1), entP1.mLastPhysPosX_index, "heroDataList resolves mLastPhysPosX_index");
        var h1 = @:privateAccess P2PSession.computeStateHash({mEntities: [entP1, entP1Remote]});
        var h2 = @:privateAccess P2PSession.computeStateHash({mEntities: [entP2Remote, entP2]});
        assertEq(h1, h2, "computeStateHash ignores XOR-masked mCurrLives and per-peer Entity.LOCAL bits");
        entP2Remote.mCurrHeroDataIdx = 35.0;
        var hDmg = @:privateAccess P2PSession.computeStateHash({mEntities: [entP2Remote, entP2]});
        assertEq(h1 != hDmg, true, "computeStateHash detects mCurrHeroDataIdx damage divergence");

        // delay=0f trailing confirmation never skips HASH_INTERVAL boundaries (30, 60)
        var coreLead = new SimCore(0);
        coreLead.mEntities = [cast entP1];
        ScreenManager.owner = coreLead;
        OnlineTraining.active = true;
        OnlineTraining.localSlot = 0;
        var hashesSent:Array<Int> = [];
        P2PSession.pipe = {
            name: "hashlead",
            send: function(_:Dynamic, b:flash.utils.ByteArray):Void {
                var c = b.clone();
                c.position = 0;
                if (c.readUnsignedByte() == 5) { // PKT_HASH
                    c.readInt(); // room
                    hashesSent.push(c.readInt());
                }
            }
        };
        P2PSession.start(77, 0);
        var rdyLead = new ByteArray(); rdyLead.writeByte(1); rdyLead.writeInt(77); rdyLead.writeByte(1);
        P2PSession.pipeReceived(rdyLead);
        for (tick in 0...64) {
            if (tick >= 2) {
                var f = tick - 2; // remoteConfirmedFrame lags 2 frames behind curFrame (like delay=0f)
                var p = new ByteArray();
                p.writeByte(2); p.writeInt(77); p.writeByte(1); p.writeInt(f); p.writeByte(1);
                p.writeInt(f); p.writeShort(0); p.writeShort(0);
                P2PSession.pipeReceived(p);
            }
            coreLead.mServerTimeLastTick = coreLead.mServerTimeThisTick;
            coreLead.mServerTimeThisTick = cast (Std.int(coreLead.mServerTimeThisTick) + 16);
            P2PSession.beforeSimulation(coreLead);
            P2PSession.onSimStep(coreLead, coreLead.mServerTimeThisTick);
        }
        assertEq(hashesSent.indexOf(30) >= 0 && hashesSent.indexOf(60) >= 0, true, "delay=0f trailing confirmation flushes both frame 30 and 60 hashes");
        assertEq(P2PSession.desyncCount, 0, "zero false-positive desyncs across delayed hash flushing");
    }
}
""",
            }
            for rel, code in stubs.items():
                p = d / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(code, encoding="utf-8")
            res = subprocess.run(
                [
                    str(haxe_bin),
                    "-cp", str(ROOT / "engine" / "official" / "runtime"),
                    "-cp", str(d),
                    "--macro", "allowPackage('flash')",
                    "--main", "TestOnlineTrainingMain",
                    "--interp",
                ],
                capture_output=True,
                text=True,
                env={**__import__("os").environ, "HAXE_STD_PATH": str(haxe_bin.parent / "std")},
            )
            self.assertEqual(res.returncode, 0, f"Online training Haxe test failed:\n{res.stdout}\n{res.stderr}")

    def test_training_menu_ui_input_mode_patch_is_wired(self) -> None:
        sys.path.insert(0, str(ROOT / "engine" / "tools"))
        import nc_layer  # type: ignore

        gamecore_patches = [new for rel, _old, new in nc_layer.GAME_PATCHES if rel == "GameCore.hx"]
        self.assertTrue(
            any("method_5075" in p and "ScreenManager.screenTrainingMenu.isActive" in p for p in gamecore_patches),
            "GameCore.method_5075 must route keyboard/controller input to UI when ScreenTrainingMenu is active",
        )

    def test_dummy_drift_and_recovery_emit_input_sampled(self) -> None:
        for rel in (
            "engine/official/runtime/bh/platform/DummyDrift.hx",
            "engine/official/runtime/bh/platform/DummyRecovery.hx",
        ):
            src = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("state.var_14156 =", src, f"{rel} must keep PlayerInput.var_14156 in sync")
            self.assertIn("Hooks.inputSampled.fire3", src, f"{rel} must emit Hooks.inputSampled so P2PSession syncs dummy inputs")

    def test_online_training_discovery_presence_and_ui_in_haxe(self) -> None:
        haxe_bin = ROOT / ".tools" / "haxe" / ("haxe.exe" if sys.platform == "win32" else "haxe")
        if not haxe_bin.exists():
            self.skipTest("portable haxe not installed")
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            stubs = {
                "flash/events/Event.hx": """package flash.events;
class Event {
    public static inline var CHANGE = "change";
    public function new(_t:String, _b:Bool = false, _c:Bool = false) {}
}
""",
                "flash/events/MouseEvent.hx": """package flash.events;
class MouseEvent extends Event {
    public static inline var CLICK = "click";
    public static inline var MOUSE_WHEEL = "mouseWheel";
    public var delta:Int = 0;
}
""",
                "flash/events/FocusEvent.hx": """package flash.events;
class FocusEvent extends Event {
    public static inline var FOCUS_IN = "focusIn";
    public static inline var FOCUS_OUT = "focusOut";
}
""",
                "flash/display/Graphics.hx": """package flash.display;
class Graphics {
    public function new() {}
    public function clear():Void {}
    public function beginFill(_c:Int, _a:Float = 1.0):Void {}
    public function endFill():Void {}
    public function lineStyle(_t:Float = 0, _c:Int = 0, _a:Float = 1.0):Void {}
    public function moveTo(_x:Float, _y:Float):Void {}
    public function lineTo(_x:Float, _y:Float):Void {}
    public function drawRect(_x:Float, _y:Float, _w:Float, _h:Float):Void {}
    public function drawRoundRect(_x:Float, _y:Float, _w:Float, _h:Float, _ew:Float, _eh:Float):Void {}
}
""",
                "flash/display/DisplayObject.hx": """package flash.display;
class DisplayObject {
    public var x:Float = 0;
    public var y:Float = 0;
    public var width:Float = 100;
    public var height:Float = 20;
    public var scaleX:Float = 1;
    public var scaleY:Float = 1;
    public var visible:Bool = true;
    public var parent:Dynamic = null;
    public var stage:Stage = null;
    public var listeners:Map<String, Array<Dynamic->Void>> = new Map();
    public function new() {}
    public function addEventListener(t:String, fn:Dynamic->Void):Void {
        if (!listeners.exists(t)) listeners.set(t, []);
        listeners.get(t).push(fn);
    }
    public function removeEventListener(t:String, _fn:Dynamic->Void):Void {
        listeners.remove(t);
    }
    public function dispatch(t:String, ?ev:Dynamic):Void {
        if (listeners.exists(t)) for (fn in listeners.get(t)) fn(ev);
    }
}
""",
                "flash/display/InteractiveObject.hx": "package flash.display;\nclass InteractiveObject extends DisplayObject {}\n",
                "flash/display/Sprite.hx": """package flash.display;
class Sprite extends InteractiveObject {
    public var graphics:Graphics = new Graphics();
    public var buttonMode:Bool = false;
    public var useHandCursor:Bool = false;
    public var mouseChildren:Bool = true;
    public var mouseEnabled:Bool = true;
    public var children:Array<DisplayObject> = [];
    public var numChildren(get, never):Int;
    function get_numChildren():Int return children.length;
    public function addChild(c:DisplayObject):DisplayObject {
        if (c.parent != null) c.parent.removeChild(c);
        c.parent = this;
        c.stage = stage;
        children.push(c);
        return c;
    }
    public function removeChild(c:DisplayObject):DisplayObject {
        children.remove(c);
        c.parent = null;
        c.stage = null;
        return c;
    }
    public function removeChildAt(i:Int):DisplayObject {
        return removeChild(children[i]);
    }
}
""",
                "flash/display/Stage.hx": """package flash.display;
class Stage extends Sprite {
    public var stageWidth:Int = 1280;
    public var stageHeight:Int = 720;
    public var focus:InteractiveObject = null;
    public function new() { super(); stage = this; }
}
""",
                "flash/text/TextFieldType.hx": "package flash.text;\nenum TextFieldType { DYNAMIC; INPUT; }\n",
                "flash/text/TextFieldAutoSize.hx": "package flash.text;\nenum TextFieldAutoSize { NONE; LEFT; CENTER; RIGHT; }\n",
                "flash/text/TextFormat.hx": """package flash.text;
class TextFormat {
    public function new(?_f:String, ?_s:Float, ?_c:Int, ?_b:Bool) {}
}
""",
                "flash/text/TextField.hx": """package flash.text;
class TextField extends flash.display.InteractiveObject {
    public var type:TextFieldType = TextFieldType.DYNAMIC;
    public var selectable:Bool = false;
    public var mouseEnabled:Bool = true;
    public var multiline:Bool = false;
    public var wordWrap:Bool = false;
    public var maxChars:Int = 0;
    public var defaultTextFormat:TextFormat = null;
    public var autoSize:TextFieldAutoSize = TextFieldAutoSize.NONE;
    public var text:String = "";
    public var embedFonts:Bool = false;
}
""",
                "flash/utils/ByteArray.hx": """package flash.utils;
class ByteArray {
    public var bytes:Array<Int> = [];
    public var position:Int = 0;
    public var length(get, never):Int;
    public function new() {}
    function get_length():Int return bytes.length;
    public function writeByte(v:Int):Void { bytes.push(v & 0xff); position = bytes.length; }
    public function readUnsignedByte():Int return bytes[position++] & 0xff;
}
""",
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
                "port/runtime/NcLog.hx": """package port.runtime;
class NcLog {
    public static var lines:Array<String> = [];
    public static function say(s:String):Void lines.push(s);
}
""",
                "port/runtime/NcSteam.hx": """package port.runtime;
class NcSteam {
    public static var isOpen:Bool = true;
    public static var friendList:Array<{id:String, name:String, playing:Bool, online:Bool}> = [];
    public static var sent:Array<{id:String, msg:String, ch:Int, reliable:Bool}> = [];
    public static var inbox:Array<{from:String, data:haxe.io.Bytes}> = [];
    public static var closedIds:Array<String> = [];
    public static function open():Bool return isOpen;
    public static function pump():Void {}
    public static function status():String return "ok";
    public static function link(_id:String):String return "state 0";
    public static function me():{id:String, name:String} return {id: "999", name: "HostMe"};
    public static function friends():Array<{id:String, name:String, playing:Bool, online:Bool}> return friendList;
    public static function send(id:String, data:haxe.io.Bytes, ch:Int, reliable:Bool):Int {
        sent.push({id: id, msg: data.toString(), ch: ch, reliable: reliable});
        return 1;
    }
    public static function receive(ch:Int):{from:String, data:haxe.io.Bytes} {
        if (ch == 0 && inbox.length > 0) return inbox.shift();
        return null;
    }
    public static function request():String return null;
    public static function accept(_id:String):Bool return true;
    public static function close(id:String):Bool { closedIds.push(id); return true; }
    public static function connection(_id:String):Int return 0;
}
""",
                "port/runtime/services/Launch.hx": """package port.runtime.services;
class Launch {
    public static var dir:String = "";
    public static function storageDirectory():String return dir;
}
""",
                "bh/platform/Platform.hx": """package bh.platform;
class Platform {
    public static function log(_s:String):Void {}
    public static function dataPath(name:String):String return haxe.io.Path.join([port.runtime.services.Launch.storageDirectory(), name]);
}
""",
                "bh/platform/Layers.hx": """package bh.platform;
class Layers {
    public static function screens():Dynamic return null;
    public static function put(layer:flash.display.DisplayObject, _h:Dynamic, s:flash.display.Stage, _b:Bool = false):Void {
        if (s != null && layer.parent != s) s.addChild(layer);
    }
}
""",
                "bh/platform/UiKit.hx": """package bh.platform;
import flash.display.Graphics;
import flash.display.Sprite;
import flash.text.TextField;
class UiKit {
    public static inline var TEAL:Int = 0x4FE3D0;
    public static inline var WHITE:Int = 0xFFFFFF;
    public static inline var GREY:Int = 0x7F8C99;
    public static inline var LIGHT:Int = 0xC8D2DC;
    public static inline var CYAN:Int = 0x3EF0CF;
    public static inline var YELLOW:Int = 0xFFD21F;
    public static inline var ORANGE:Int = 0xFF8C1A;
    public static inline var INK:Int = 0x0B2552;
    public static inline var CAPTION:Int = 0xA9C6F0;
    public static inline var DIM:Int = 0x7F96BD;
    public static inline var WELL:Int = 0x04163A;
    public static inline var EDGE:Int = 0x7CB8FF;
    public static inline var BOLD = "B";
    public static inline var HEAVY = "H";
    public static inline var MEDIUM = "M";
    public static function text(p:Sprite, s:String, x:Float, y:Float, _sz:Float, _c:Int, _f:String, _w:Float = 0, _ctr:Bool = false):TextField {
        var t = new TextField(); t.text = s; t.x = x; t.y = y; p.addChild(t); return t;
    }
    public static function fit(t:TextField, _w:Float):TextField return t;
    public static function panel(_g:Graphics, _x:Float, _y:Float, _w:Float, _h:Float, _c:Float = 15, _s:Float = 4, _a:Float = 0.95):Void {}
    public static function plate(_g:Graphics, _x:Float, _y:Float, _w:Float, _h:Float, _c:Int, _a:Float = 1, _cut:Float = 8, _s:Float = 3.5):Void {}
    public static function chip(p:Sprite, s:String, x:Float, y:Float, _c:Int, _h:Float = 20):Float { text(p, s, x, y, 11, INK, HEAVY); return 40; }
    public static function keyCap(p:Sprite, s:String, x:Float, y:Float, _h:Float = 19):Float { text(p, s, x, y, 11, INK, HEAVY); return 22; }
    public static function button(p:Sprite, s:String, x:Float, y:Float, w:Float, h:Float, _f:Int = WHITE, _sz:Float = 16, onClick:Null<Void->Void> = null):Sprite {
        var b = new Sprite(); b.x = x; b.y = y; text(b, s, 0, 0, _sz, INK, HEAVY);
        if (onClick != null) b.addEventListener(flash.events.MouseEvent.CLICK, function(_:Dynamic) onClick());
        p.addChild(b); return b;
    }
}
""",
                "bh/platform/Hook.hx": """package bh.platform;
class Hook {
    var fns:Array<Dynamic> = [];
    public function new(_n:String) {}
    public function add(fn:Dynamic):Void fns.push(fn);
    public function fire1(a:Dynamic):Void for (f in fns) f(a);
    public function fireUntilHandled1(a:Dynamic):Bool {
        for (f in fns) if (f(a)) return true;
        return false;
    }
}
""",
                "bh/platform/Hooks.hx": """package bh.platform;
class Hooks {
    public static final gameCreated = new Hook("gameCreated");
    public static final keyDown = new Hook("keyDown");
    public static final uiInput = new Hook("uiInput");
    public static final dropdownBuilt = new Hook("dropdownBuilt");
    public static final pauseMenuPausing = new Hook("pauseMenuPausing");
    public static final trainingRowValue = new Hook("trainingRowValue");
    public static final trainingRowState = new Hook("trainingRowState");
}
""",
                "bh/platform/DummyDrift.hx": """package bh.platform;
class DummyDrift {
    public static var mode:Int = 0;
    public static var shown:Array<String> = [];
    public static function show(msg:String, _ms:Int = 1800):Void shown.push(msg);
}
""",
                "bh/platform/GameReview.hx": "package bh.platform;\nclass GameReview { public static function isOpen():Bool return false; }\n",
                "bh/platform/ProfileAnalyzer.hx": "package bh.platform;\nclass ProfileAnalyzer { public static function isOpen():Bool return false; }\n",
                "bh/platform/net/P2PSession.hx": """package bh.platform.net;
class P2PSession {
    public static var ready:Bool = true;
    public static var pipe:Dynamic = null;
    public static var pathName:String = "Steam";
    public static var ping:Int = 12;
    public static var inputDelay:Int = 1;
    public static var rollbackCount:Int = 0;
    public static var deepestRollback:Int = 0;
    public static var waitCount:Int = 0;
    public static var desyncCount:Int = 0;
    public static var peerLost:Bool = false;
    public static var onCommand:Dynamic = null;
    public static var onSimCommand:Dynamic = null;
    public static var onBeforeRollback:Dynamic = null;
    public static var onDesync:Dynamic = null;
    public static function isActive():Bool return false;
    public static function register():Void {}
    public static function start(_r:Int, _s:Int):Void {}
    public static function stop():Void {}
    public static function hasPendingPause():Bool return false;
    public static function scheduleCommand(_c:Dynamic, _id:Int, _a1:Int, _a2:Int, _ef:Int):Void {}
    public static function pipeReceived(_b:flash.utils.ByteArray):Void {}
}
""",
                "bh/platform/net/PeerTraining.hx": """package bh.platform.net;
class PeerTraining {
    public static var launchedLevel:Int = -1;
    public static var blockedReason:Null<String> = null;
    public static function myId():Int return 1;
    public static function inMatch():Bool return false;
    public static function notReady():Null<String> return blockedReason;
    public static function levelId():Int return 101;
    public static function currentMap():String return "Small Brawlhaven";
    public static function maps():Array<{id:Int, name:String}> {
        return [{id: 101, name: "Small Brawlhaven"}, {id: 102, name: "Demon Island"}, {id: 103, name: "Mammoth Fortress"}];
    }
    public static function localRecords(_c:Dynamic, ?name:String):Array<Dynamic> return [[2, 3, 0, 0, 0, 0, name, 1], [3, 3, 0, 0, 0, 0, "Dummy", 2]];
    public static function currentRecords():Array<Dynamic> return localRecords(null, "Host");
    public static function apply(_c:Dynamic, _r:Array<Dynamic>, _s:Int = 0, _td:Bool = true):Void {}
    public static function launch(_c:Dynamic, _r:Int, _seed:Int, lvl:Int, _s:Int = 0, _td:Bool = true):Bool {
        launchedLevel = lvl;
        return true;
    }
    public static function leaveMatch():Void {}
    public static function stopIfIdle():Void {}
    public static function offlineId(_id:Int):Void {}
    public static function describe():String return "ok";
}
""",
                "bh/platform/net/TrainingSync.hx": """package bh.platform.net;
class TrainingSync {
    public static inline var CMD_PAUSE:Int = 1;
    public static var usable:Bool = false;
    public static var paused:Bool = false;
    public static var pauseCalls:Array<String> = [];
    public static function init():Void {}
    public static function reset():Void {}
    public static function displayTeamDamage():Bool return bh.platform.OnlineTraining.teamDamage;
    public static function setTeamDamage(on:Bool):Void bh.platform.OnlineTraining.teamDamage = on;
    public static function pauseKey(_c:Dynamic, keyName:String, _held:Int):Bool {
        pauseCalls.push(keyName);
        return true;
    }
}
""",
                "Friend.hx": """class Friend {
    public var mCharName:String = "";
    public var mSteamIDString:String = "";
    public function new() {}
}
""",
                "UIDropdownMenu.hx": """class UIDropdownMenu {
    public var mOptionNames:Array<String> = [];
    public var mbActive:Bool = true;
    public var mbRedraw:Bool = true;
    public var callbacks:Array<Bool->Void> = [];
    public function new() {}
    public function LoadOption(n:String, _s:String, cb:Bool->Void, _a:Bool, _b:Bool, _c:Bool):Void {
        mOptionNames.push(n);
        callbacks.push(cb);
    }
    public function UpdateOptions():Void {}
    public function UpdateFrame():Void {}
}
""",
                "HubScreenFriends.hx": """class HubScreenFriends {
    public var mDropdownMenu:UIDropdownMenu = new UIDropdownMenu();
    public var mSelectedFriend:Friend = new Friend();
    public function new() {}
}
""",
                "ScreenManager.hx": """class ScreenManager {
    public static var owner:Dynamic = null;
    public static var screenMainMenu:Dynamic = {isActive: true, HasFocus: function() return true};
    public static var screenSocialHub:Dynamic = {isActive: false};
    public static var screenPause:Dynamic = null;
    public static var screenTrainingMenu:Dynamic = null;
}
""",
                "TestOnlineTrainingUxMain.hx": """
import bh.platform.Hooks;
import bh.platform.ModSettings;
import bh.platform.OnlineTrainingPanel;
import port.runtime.NcSteam;
import port.runtime.NcTrainLink;

class TestOnlineTrainingUxMain {
    static function assert(cond:Bool, msg:String):Void {
        if (!cond) throw "ASSERT FAILED: " + msg;
    }

    static function main():Void {
        port.runtime.services.Launch.dir = """ + json.dumps(str(d)) + """;
        var nowMs = 10000.0;
        NcTrainLink.clockMs = function() return nowMs;

        var stage = new flash.display.Stage();
        OnlineTrainingPanel.init();
        Hooks.gameCreated.fire1({stage: stage});

        // Populate 8 Steam friends (non-Dopamine playing, online, and DopamineBH peers)
        NcSteam.friendList = [
            {id: "101", name: "ZedOnline", playing: false, online: true},
            {id: "102", name: "AlphaVanilla", playing: true, online: true},
            {id: "103", name: "BetaDopamine", playing: true, online: true},
            {id: "104", name: "CharlieOld", playing: true, online: true},
            {id: "105", name: "DeltaVanilla", playing: true, online: true},
            {id: "106", name: "EchoOnline", playing: false, online: true},
            {id: "107", name: "FoxtrotOnline", playing: false, online: true},
            {id: "108", name: "GolfDopamine", playing: true, online: true}
        ];

        // 1. Open panel -> sends unreliable presence ping to playing friends
        OnlineTrainingPanel.open();
        NcTrainLink.tick();
        var pingTargets = [for (s in NcSteam.sent) if (s.msg.indexOf('"ping"') >= 0 && !s.reliable) s.id];
        assert(pingTargets.indexOf("103") >= 0 && pingTargets.indexOf("102") >= 0, "playing friends are pinged unreliably");
        assert(pingTargets.indexOf("101") < 0, "non-Brawlhalla online friends are not pinged");

        // 2. Receive pong from 103 & 108, and old protocol pong from 104
        NcSteam.inbox.push({from: "103", data: haxe.io.Bytes.ofString('{"t":"pong","v":3}')});
        NcSteam.inbox.push({from: "108", data: haxe.io.Bytes.ofString('{"t":"pong","v":3}')});
        NcSteam.inbox.push({from: "104", data: haxe.io.Bytes.ofString('{"t":"pong","v":2}')});
        NcTrainLink.tick();

        var friends = NcTrainLink.listFriends();
        assert(friends[0].id == "103" && friends[0].dopamine, "DopamineBH friends sorted alphabetically first");
        assert(friends[1].id == "108" && friends[1].dopamine, "Second DopamineBH friend sorted second");
        assert(friends[2].id == "102" && friends[2].playing && !friends[2].dopamine, "Vanilla Brawlhalla friends come next");
        var oldPeer = friends.filter(f -> f.id == "104")[0];
        assert(oldPeer.mismatch && !oldPeer.dopamine, "Old protocol version marked as mismatch");

        // 3. Inviting non-DopamineBH friend times out in < 5s (at > 4000ms) with clear message
        NcTrainLink.invite("102", "AlphaVanilla");
        assert(NcTrainLink.state == "inviting", "entered inviting state");
        nowMs += 4100.0;
        NcTrainLink.tick();
        assert(NcTrainLink.state == "idle", "timed out non-DopamineBH invite in < 5s");
        assert(NcTrainLink.note.indexOf("not running DopamineBH") >= 0, "clear non-DopamineBH error message");

        // 4. Inviting confirmed DopamineBH friend keeps waiting past 4.1s (up to 30s) & carries pre-selected map
        NcTrainLink.cycleMap(1); // Demon Island (102)
        assert(NcTrainLink.chosenLevelId() == 102, "pre-invite map cycled to 102");
        NcSteam.sent = [];
        NcTrainLink.invite("103", "BetaDopamine");
        var invMsg = NcSteam.sent.filter(s -> s.msg.indexOf('"invite"') >= 0)[0].msg;
        assert(invMsg.indexOf('"level":102') >= 0 && invMsg.indexOf("Demon Island") >= 0, "invite payload carries pre-selected map");
        nowMs += 10000.0;
        NcTrainLink.tick();
        assert(NcTrainLink.state == "inviting", "acked/DopamineBH peer does not premature-timeout at 4s");
        NcTrainLink.cancel();

        // 5. Incoming invite countdown + persistent notification when panel is closed
        OnlineTrainingPanel.close();
        NcSteam.inbox.push({from: "108", data: haxe.io.Bytes.ofString('{"t":"invite","name":"GolfDopamine","level":103,"levelName":"Mammoth Fortress","v":3}')});
        NcTrainLink.tick();
        var invs = NcTrainLink.listInvites();
        assert(invs.length == 1 && invs[0].level == 103, "incoming invite stored with map");
        assert(NcTrainLink.inviteRemainingSec(invs[0]) == 30, "initial countdown is 30s");
        nowMs += 10000.0;
        NcTrainLink.tick();
        assert(NcTrainLink.inviteRemainingSec(NcTrainLink.listInvites()[0]) == 20, "countdown decrements to 20s");
        nowMs += 21000.0;
        NcTrainLink.tick();
        assert(NcTrainLink.listInvites().length == 0, "invite expires after 30s");

        // 6. Controller routing: Y on Main Menu opens panel, Back closes panel, swallows uiInput while open
        assert(Hooks.uiInput.fireUntilHandled1(21), "Y on Main Menu opens OnlineTrainingPanel");
        assert(NcTrainLink.panelOpen, "panel marked open");
        assert(Hooks.uiInput.fireUntilHandled1(4), "D-Pad Up swallowed while panel open");
        // Search filter + scrolling with 8 friends (MAX_VISIBLE_FRIENDS = 5)
        OnlineTrainingPanel.open("Online");
        var filtered = @:privateAccess OnlineTrainingPanel.filteredFriends();
        assert(filtered.length == 3, "search 'Online' filters 8 friends down to 3");
        OnlineTrainingPanel.open("");
        assert(@:privateAccess OnlineTrainingPanel.filteredFriends().length == 8, "clearing search restores all 8 friends");
        Hooks.uiInput.fireUntilHandled1(25); // RB scrolls down
        assert(@:privateAccess OnlineTrainingPanel.friendScroll > 0, "RB scrolls friend list down");
        assert(Hooks.uiInput.fireUntilHandled1(18), "Back closes panel");
        assert(!NcTrainLink.panelOpen, "panel closed via controller Back");

        // 7. Social Hub Friends dropdown injects 2v2 Online Training option
        var hubFriends = new HubScreenFriends();
        hubFriends.mSelectedFriend.mCharName = "BetaDopamine";
        Hooks.dropdownBuilt.fire1(hubFriends);
        assert(hubFriends.mDropdownMenu.mOptionNames.indexOf("2v2 Online Training") >= 0, "Social Hub dropdown includes 2v2 Online Training");

        // 8. Rebindable keys persisted in ModSettings & routed during active TrainingSync
        assert(OnlineTrainingPanel.setBoundKey("pause", 80), "rebound pause to P (80)");
        assert(OnlineTrainingPanel.keyLabel(80) == "P", "keyLabel formats P");
        bh.platform.net.TrainingSync.usable = true;
        assert(Hooks.keyDown.fireUntilHandled1({keyCode: 80, ctrlKey: false, altKey: false}), "custom pause key triggers TrainingSync");
        assert(bh.platform.net.TrainingSync.pauseCalls.length == 1 && bh.platform.net.TrainingSync.pauseCalls[0] == "F7", "custom pause routes to CMD_PAUSE");
        OnlineTrainingPanel.resetDefaultKeys();
        assert(OnlineTrainingPanel.getBoundKey("pause") == 118, "resetDefaultKeys restores F7");

        // 9. Online Main Menu always has ScreenSocialHub.isActive == true; focus stays open unless hub owns it
        @:privateAccess OnlineTrainingPanel.autoOpenedOnce = false;
        ScreenManager.screenSocialHub = {
            isActive: true,
            HasFocus: function() return false,
            HasChildFocus: function() return false,
            IsNotInteractingWithGrandchildScreens: function() return true
        };
        assert(@:privateAccess OnlineTrainingPanel.isMainMenuFocused(), "Main Menu remains focused when SocialHub corner bar is passive");
        OnlineTrainingPanel.refreshIfOpen();
        assert(NcTrainLink.panelOpen, "DOPAMINE_OPEN_ONLINE_TRAINING=1 auto-opens panel once Main Menu is focused");
        OnlineTrainingPanel.close();
        OnlineTrainingPanel.refreshIfOpen();
        assert(@:privateAccess OnlineTrainingPanel.menuBtnLayer != null && @:privateAccess OnlineTrainingPanel.menuBtnLayer.parent != null, "Main Menu entry button is mounted when panel is closed");

        ScreenManager.screenSocialHub = {
            isActive: true,
            HasFocus: function() return false,
            HasChildFocus: function() return true,
            IsNotInteractingWithGrandchildScreens: function() return true
        };
        assert(!@:privateAccess OnlineTrainingPanel.isMainMenuFocused(), "SocialHub child focus blocks Main Menu overlay button");
    }
}
""",
            }
            for rel, code in stubs.items():
                p = d / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(code, encoding="utf-8")
            res = subprocess.run(
                [
                    str(haxe_bin),
                    "-cp", str(ROOT / "engine" / "official" / "runtime"),
                    "-cp", str(d),
                    "--macro", "allowPackage('flash')",
                    "--main", "TestOnlineTrainingUxMain",
                    "--interp",
                ],
                capture_output=True,
                text=True,
                env={
                    **os.environ,
                    "HAXE_STD_PATH": str(haxe_bin.parent / "std"),
                    "DOPAMINE_OPEN_ONLINE_TRAINING": "1",
                },
            )
            self.assertEqual(res.returncode, 0, f"Online training UX Haxe test failed:\n{res.stdout}\n{res.stderr}")


class TestCrossoverToggle(unittest.TestCase):
    def test_crossover_toggle_hooks_and_ffdec_free(self) -> None:
        sys.path.insert(0, str(ROOT / "engine" / "tools"))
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
        haxe_bin = ROOT / ".tools" / "haxe" / ("haxe.exe" if sys.platform == "win32" else "haxe")
        if not haxe_bin.exists():
            self.skipTest("portable haxe not installed")
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            stubs = {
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
                "TestCrossoverMain.hx": """
import bh.platform.CrossoverToggle;
import bh.platform.Hooks;
import bh.platform.ModSettings;
import bh.platform.OnlineTraining;

class TestCrossoverMain {
    static function assertEq(a:Dynamic, b:Dynamic, msg:String) {
        if (a != b) throw msg + ": expected " + Std.string(b) + ", got " + Std.string(a);
    }

    static function main() {
        CrossoverToggle.init();
        CrossoverToggle.resetCache();

        // 1. Settings & parsing
        assertEq(CrossoverToggle.mode, CrossoverToggle.MODE_ORIGINAL, "default mode is Original");
        CrossoverToggle.mode = CrossoverToggle.MODE_OPPONENTS;
        assertEq(CrossoverToggle.mode, CrossoverToggle.MODE_OPPONENTS, "Opponents Only persisted");
        CrossoverToggle.mode = CrossoverToggle.MODE_ALL;
        assertEq(CrossoverToggle.mode, CrossoverToggle.MODE_ALL, "All Players persisted");
        CrossoverToggle.mode = 99;
        assertEq(CrossoverToggle.mode, CrossoverToggle.MODE_ORIGINAL, "out-of-range clamps to Original");

        ModSettings.setValue(CrossoverToggle.SETTING, true);
        assertEq(CrossoverToggle.mode, CrossoverToggle.MODE_ALL, "legacy bool true -> All Players");
        ModSettings.setValue(CrossoverToggle.SETTING, false);
        assertEq(CrossoverToggle.mode, CrossoverToggle.MODE_ORIGINAL, "legacy bool false -> Original");
        ModSettings.setValue(CrossoverToggle.SETTING, "opponents only");
        assertEq(CrossoverToggle.mode, CrossoverToggle.MODE_OPPONENTS, "string opponents -> Opponents Only");
        ModSettings.setValue(CrossoverToggle.SETTING, "all");
        assertEq(CrossoverToggle.mode, CrossoverToggle.MODE_ALL, "string all -> All Players");
        ModSettings.setValue(CrossoverToggle.SETTING, "bogus");
        assertEq(CrossoverToggle.mode, CrossoverToggle.MODE_ORIGINAL, "unknown string -> Original");

        // 2. Entity & team & mode matrix
        var core1v1:Dynamic = {mClientEnt: null, mGameSettings: {mFlags: 0}};
        var self1v1:Dynamic = {owner: core1v1, mTeam: 0, mCombatBroadcast: {mActivePower: null}};
        var opp1v1:Dynamic = {owner: core1v1, mTeam: 0, mCombatBroadcast: {mActivePower: null}};
        core1v1.mClientEnt = self1v1;

        var core2v2:Dynamic = {mClientEnt: null, mGameSettings: {mFlags: 1}};
        var self2v2:Dynamic = {owner: core2v2, mTeam: 1, mCombatBroadcast: {mActivePower: null}};
        var mate2v2:Dynamic = {owner: core2v2, mTeam: 1, mCombatBroadcast: {mActivePower: null}};
        var foe2v2:Dynamic = {owner: core2v2, mTeam: 2, mCombatBroadcast: {mActivePower: null}};
        core2v2.mClientEnt = self2v2;

        var coreReplay:Dynamic = {mClientEnt: null, mGameSettings: {mFlags: 0}};
        var repEnt:Dynamic = {owner: coreReplay, mTeam: 0, mCombatBroadcast: {mActivePower: null}};

        var sigPower:Dynamic = {mbIsTaunt: false};
        var tauntPower:Dynamic = {mbIsTaunt: true};

        // MODE_ORIGINAL: never revert
        CrossoverToggle.mode = CrossoverToggle.MODE_ORIGINAL;
        assertEq(CrossoverToggle.shouldRevertEntity(self1v1), false, "Original: self");
        assertEq(CrossoverToggle.shouldRevertEntity(opp1v1), false, "Original: opp");
        assertEq(CrossoverToggle.shouldRevertEntity(foe2v2), false, "Original: 2v2 foe");
        assertEq(CrossoverToggle.shouldRevertEntity(repEnt), false, "Original: replay");

        // MODE_OPPONENTS: only non-teammate enemies when local player exists
        CrossoverToggle.mode = CrossoverToggle.MODE_OPPONENTS;
        assertEq(CrossoverToggle.shouldRevertEntity(self1v1), false, "Opponents: self kept original");
        assertEq(CrossoverToggle.shouldRevertEntity(opp1v1), true, "Opponents: 1v1 opp reverted");
        assertEq(CrossoverToggle.shouldRevertEntity(self2v2), false, "Opponents: 2v2 self kept original");
        assertEq(CrossoverToggle.shouldRevertEntity(mate2v2), false, "Opponents: 2v2 teammate kept original");
        assertEq(CrossoverToggle.shouldRevertEntity(foe2v2), true, "Opponents: 2v2 enemy reverted");
        assertEq(CrossoverToggle.shouldRevertEntity(repEnt), false, "Opponents: replay/spectate kept original");

        // Online Training guest perspective uses OnlineTraining.findLocalHuman
        OnlineTraining.active = true;
        OnlineTraining.localEnt = opp1v1;
        assertEq(CrossoverToggle.shouldRevertEntity(opp1v1), false, "OnlineTraining guest: local human kept original");
        assertEq(CrossoverToggle.shouldRevertEntity(self1v1), true, "OnlineTraining guest: other player reverted");
        OnlineTraining.active = false;
        OnlineTraining.localEnt = null;

        // MODE_ALL: everyone including self, teammate, replay
        CrossoverToggle.mode = CrossoverToggle.MODE_ALL;
        assertEq(CrossoverToggle.shouldRevertEntity(self1v1), true, "All: self reverted");
        assertEq(CrossoverToggle.shouldRevertEntity(mate2v2), true, "All: teammate reverted");
        assertEq(CrossoverToggle.shouldRevertEntity(foe2v2), true, "All: foe reverted");
        assertEq(CrossoverToggle.shouldRevertEntity(repEnt), true, "All: replay reverted");

        // 3. Taunts never revert even in All Players mode
        assertEq(CrossoverToggle.shouldRevertPower(self1v1, tauntPower), false, "taunt power never reverted");
        assertEq(CrossoverToggle.shouldRevertPower(opp1v1, sigPower), true, "sig power reverted");
        self1v1.mCombatBroadcast.mActivePower = {mPowerType: tauntPower};
        assertEq(CrossoverToggle.shouldRevertCostumeGfx(self1v1), false, "taunt active power skips CostumeGfx revert");
        self1v1.mCombatBroadcast.mActivePower = {mPowerType: sigPower};
        assertEq(CrossoverToggle.shouldRevertCostumeGfx(self1v1), true, "sig active power reverts CostumeGfx");

        // 4. beginPower / consumeRevert handoff never leaks across different PowerTypes
        CrossoverToggle.beginPower(opp1v1, sigPower);
        assertEq(CrossoverToggle.consumeRevert(tauntPower), false, "mismatched power does not consume revert");
        assertEq(CrossoverToggle.consumeRevert(sigPower), false, "failed match cleared pending state");

        CrossoverToggle.beginPower(opp1v1, sigPower);
        assertEq(CrossoverToggle.consumeRevert(sigPower), true, "matching power consumes revert once");
        assertEq(CrossoverToggle.consumeRevert(sigPower), false, "second consume returns false");

        CrossoverToggle.beginPower(opp1v1, sigPower);
        Hooks.matchEnded.fire1(1);
        assertEq(CrossoverToggle.consumeRevert(sigPower), false, "matchEnded clears pending power");

        // 5. baseCostumeId mapping (including empty-before-init safety & AltSigModeCostume preservation)
        assertEq(CrossoverToggle.baseCostumeId(null), 0, "null costume -> 0");
        assertEq(CrossoverToggle.baseCostumeId({mCostumeID: 42}), 42, "before HeroType init returns original ID");

        CostumeType.byName.set("BaseVal", {mCostumeID: 10});
        CostumeType.byName.set("BaseSeven", {mCostumeID: 20});
        HeroType.gHeroTypesList = [
            {
                mCostumeName: "BaseVal",
                mCostumes: [{mCostumeID: 10}, {mCostumeID: 110}, {mCostumeID: 210}, {mCostumeID: 310}]
            },
            {
                mCostumeName: "BaseSeven",
                mCostumes: [{mCostumeID: 20}, {mCostumeID: 220}]
            }
        ];
        assertEq(CrossoverToggle.baseCostumeId({mCostumeID: 10}), 10, "base costume maps to itself");
        assertEq(CrossoverToggle.baseCostumeId({mCostumeID: 110}), 10, "epic skin maps to parent base");
        assertEq(CrossoverToggle.baseCostumeId({mCostumeID: 210}), 10, "crossover maps to parent base");
        assertEq(CrossoverToggle.baseCostumeId({mCostumeID: 310}), 10, "sub-crossover maps to parent base");
        assertEq(CrossoverToggle.baseCostumeId({mCostumeID: 220}), 20, "second hero crossover maps to its parent");
        assertEq(CrossoverToggle.baseCostumeId({mCostumeID: 999}), 999, "AltSigModeCostume not in mCostumes preserved");
    }
}
""",
            }
            for rel, code in stubs.items():
                p = d / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(code, encoding="utf-8")
            res = subprocess.run(
                [
                    str(haxe_bin),
                    "-cp", str(ROOT / "engine" / "official" / "runtime"),
                    "-cp", str(d),
                    "--main", "TestCrossoverMain",
                    "--interp",
                ],
                capture_output=True,
                text=True,
                env={**__import__("os").environ, "HAXE_STD_PATH": str(haxe_bin.parent / "std")},
            )
            self.assertEqual(res.returncode, 0, f"CrossoverToggle Haxe test failed:\n{res.stdout}\n{res.stderr}")


class TestGameReview(unittest.TestCase):
    def test_no_ffdec_ids_and_platform_wired(self):
        import nc_layer
        for rel, old, new in nc_layer.GAME_PATCHES:
            if "GameReview" in new:
                self.assertNotIn("var_", old, f"FFDec var_ in GameReview anchor for {rel}")
                self.assertNotIn("method_", old, f"FFDec method_ in GameReview anchor for {rel}")
                self.assertNotIn("var_", new, f"FFDec var_ in GameReview replacement for {rel}")
                self.assertNotIn("method_", new, f"FFDec method_ in GameReview replacement for {rel}")
        platform = (ROOT / "engine" / "official" / "runtime" / "bh" / "platform" / "Platform.hx").read_text(encoding="utf-8")
        self.assertIn("GameReview.init", platform)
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

    def test_game_review_fold_store_and_naming_haxe_interp(self):
        haxe_bin = next((p for p in (
            ROOT / ".tools" / "haxe" / "haxe",
            ROOT / ".tools" / "haxe" / "haxe.exe",
        ) if p.exists()), None)
        if haxe_bin is None:
            self.skipTest("haxe binary not found in .tools/haxe")

        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            store_dir = d / "store"
            stubs = {
                "port/runtime/services/Launch.hx": "package port.runtime.services; class Launch { public static function storageDirectory():String return \"\"; }",
                "TestGameReviewMain.hx": f"""
import bh.platform.GameReviewData;
import bh.platform.GameReviewMoments;
import bh.platform.GameReviewAnalyzer;
import bh.platform.GameReviewRecorder;

class TestGameReviewMain {{
    static function assertEq(actual:Dynamic, expected:Dynamic, label:String):Void {{
        if (actual != expected) throw label + ": expected " + expected + ", got " + actual;
    }}

    static function main():Void {{
        // 1. Dodge direction 3x3 grid + opposing-bit cancellation
        assertEq(GameReviewData.dodgeDirectionIndex(1 | 4), 0, "UL = 0");
        assertEq(GameReviewData.dodgeDirectionIndex(1), 1, "U = 1");
        assertEq(GameReviewData.dodgeDirectionIndex(1 | 8), 2, "UR = 2");
        assertEq(GameReviewData.dodgeDirectionIndex(4), 3, "L = 3");
        assertEq(GameReviewData.dodgeDirectionIndex(0), 4, "Spot = 4");
        assertEq(GameReviewData.dodgeDirectionIndex(8), 5, "R = 5");
        assertEq(GameReviewData.dodgeDirectionIndex(2 | 4), 6, "DL = 6");
        assertEq(GameReviewData.dodgeDirectionIndex(2), 7, "D = 7");
        assertEq(GameReviewData.dodgeDirectionIndex(2 | 8), 8, "DR = 8");
        assertEq(GameReviewData.dodgeDirectionIndex(1 | 2 | 4 | 8), 4, "opposing bits cancel to Spot = 4");

        // 2. Attack label resolution
        var l1 = GameReviewRecorder.resolveLabel("HammerNair", "Hammer", 4, false, true);
        assertEq(l1.name, "Hammer Neutral Air", "slot 4 Hammer -> Hammer Neutral Air");
        assertEq(l1.weaponKey, "Hammer", "weaponKey Hammer");
        var l2 = GameReviewRecorder.resolveLabel("", "RocketLance", 0, true, false);
        assertEq(l2.name, "Rocket Lance Throw", "throw RocketLance -> Rocket Lance Throw");
        assertEq(l2.weaponKey, "RocketLance", "weaponKey RocketLance");
        var l3 = GameReviewRecorder.resolveLabel("KatarSlight", "", 0, false, false);
        assertEq(l3.name, "Katar Side Light", "heuristic KatarSlight");
        assertEq(l3.weaponKey, "Katar", "heuristic weaponKey Katar");
        var l4 = GameReviewRecorder.resolveLabel("UnarmedNlight", "Unarmed", 1, false, false);
        assertEq(l4.name, "Unarmed Neutral Light", "unarmed label");
        assertEq(l4.weaponKey, "", "unarmed has empty weaponKey");

        // 3. Full 1v1 timeline with multi-hit, true combo, string, counter-hit break, clash, KO, and rollback
        var fold = new GameReviewFold();
        var s1 = fold.slotFor(1);
        var s2 = fold.slotFor(2);
        assertEq(s1, 0, "slot 1");
        assertEq(s2, 1, "slot 2");

        var roster:Array<GameReviewRosterEntry> = [
            {{entId: 1, userId: 101, name: "Scarlet", team: 0, isLocal: true, legendId: 9, legendName: "Scarlet", portrait: "Scarlet", portraitFile: ""}},
            {{entId: 2, userId: 202, name: "Ember", team: 0, isLocal: false, legendId: 22, legendName: "Ember", portrait: "Ember", portraitFile: ""}}
        ];

        // 4 ticks: p1 airborne on 2, wall on 1; p2 airborne on 1, wall on 0
        fold.recordTick(1000, 3, 1, 1);
        fold.recordTick(1016, 3, 3, 0);
        fold.recordTick(1032, 3, 0, 0);
        fold.recordTick(1048, 3, 0, 0);

        fold.recordDodge(1016, 1, 4, true); // p1 air left dodge
        fold.recordDodge(1032, 2, 0, false); // p2 ground spot dodge
        fold.recordDash(1032, 2);
        fold.recordJump(1032, 1);
        fold.recordClash(1048, 1, 2);
        fold.recordClash(1048, 2, 1); // duplicate reverse-pair in same tick must be deduplicated

        // Multi-hit move (seq 1) should count as 1 hit with summed damage
        fold.recordPowerUse(1064, 1, "Hammer_Neutral Air", "Hammer Neutral Air", "Hammer", 1);
        fold.recordHit(1080, 1, 2, 10.0, false, "Hammer_Neutral Air", "Hammer Neutral Air", "Hammer", 1, false);
        fold.recordHit(1096, 1, 2, 12.0, true, "Hammer_Neutral Air", "Hammer Neutral Air", "Hammer", 1, false);

        // Follow-up true combo (seq 2 while stunned) -> true combo 2 hits, 38 dmg (10+12+16)
        fold.recordPowerUse(1150, 1, "Hammer_Side Air", "Hammer Side Air", "Hammer", 2);
        fold.recordHit(1166, 1, 2, 16.0, true, "Hammer_Side Air", "Hammer Side Air", "Hammer", 2, false);

        // Delayed follow-up within 1500ms while not stunned -> extends string to 3 hits, 58 dmg
        fold.recordPowerUse(1600, 1, "Hammer_Down Heavy", "Hammer Down Heavy", "Hammer", 3);
        fold.recordHit(1616, 1, 2, 20.0, false, "Hammer_Down Heavy", "Hammer Down Heavy", "Hammer", 3, false);

        // Rollback test: record bogus event at tick 2000 then roll back to 1700
        fold.recordDash(2000, 1);
        fold.recordHit(2016, 2, 1, 99.0, false, "Katar_Side Light", "Katar Side Light", "Katar", 99, false);
        fold.recordTick(2016, 3, 3, 3);
        fold.rollback(1700);

        // Victim KOs after Hammer Down Heavy
        fold.recordKill(1800, 2, 1);
        // Self-KO for p1
        fold.recordKill(2200, 1, 0);

        var m = fold.build("STOCK", "Brawlhaven", false, roster, 1000);
        assertEq(m.durationMs, 1200, "duration 2200 - 1000 = 1200ms");
        assertEq(m.players.length, 2, "2 players");

        var p1 = m.players[0];
        var p2 = m.players[1];
        assertEq(p1.damageDealt, 58, "p1 damage dealt");
        assertEq(p2.damageTaken, 58, "p2 damage taken");
        assertEq(p1.damageTaken, 0, "rolled back hit removed from p1 damageTaken");
        assertEq(p1.kos, 1, "p1 kos");
        assertEq(p2.falls, 1, "p2 falls");
        assertEq(p2.selfKos, 0, "p2 selfKos");
        assertEq(p1.falls, 1, "p1 falls");
        assertEq(p1.selfKos, 1, "p1 selfKos");
        assertEq(p1.dodges, 1, "p1 dodges");
        assertEq(p1.airDodges, 1, "p1 airDodges");
        assertEq(p1.dodgeGrid[3], 1, "p1 left dodge cell");
        assertEq(p2.dodgeGrid[4], 1, "p2 spot dodge cell");
        assertEq(p2.dashes, 1, "p2 dashes (bogus p1 dash rolled back)");
        assertEq(p1.dashes, 0, "p1 dashes rolled back");
        assertEq(p1.jumps, 1, "p1 jumps");
        assertEq(p1.airPct, 50, "p1 2/4 air = 50%");
        assertEq(p1.wallPct, 25, "p1 1/4 wall = 25%");
        assertEq(p1.clashes, 1, "p1 clash");
        assertEq(p2.clashes, 1, "p2 clash");
        assertEq(p1.trueCombos, 1, "p1 1 true combo");
        assertEq(p1.bestComboHits, 2, "p1 best true combo 2 hits");
        assertEq(p1.bestComboDamage, 38, "p1 best true combo 38 dmg");
        assertEq(p1.strings, 1, "p1 1 string");
        assertEq(p1.bestStringHits, 3, "p1 best string 3 hits");
        assertEq(p1.bestStringDamage, 58, "p1 best string 58 dmg");

        // KO attribution on p2's last killer attack (Hammer Down Heavy)
        var foundDHeavy = false;
        for (a in p1.attacks) {{
            if (a.key == "Hammer_Down Heavy") {{
                foundDHeavy = true;
                assertEq(a.kos, 1, "Hammer Down Heavy credited with 1 KO");
                assertEq(a.hits, 1, "Hammer Down Heavy 1 hit");
                assertEq(a.damage, 20, "Hammer Down Heavy 20 dmg");
            }}
            if (a.key == "Hammer_Neutral Air") {{
                assertEq(a.hits, 1, "multi-hit Nair deduplicated to 1 hit");
                assertEq(a.damage, 22, "multi-hit Nair summed to 22 dmg");
            }}
        }}
        assertEq(foundDHeavy, true, "found Hammer Down Heavy");

        // Damage curve KO marker check on p2
        var koMarker = false;
        for (pt in p2.damageCurve) {{
            if (pt.isKO && pt.damage == 58) koMarker = true;
        }}
        assertEq(koMarker, true, "p2 damage curve has KO marker at 58 dmg");

        // KO points carry the killer and the attack (Game Review damage tab KO cards)
        var koPt:GameReviewDamagePoint = null;
        for (pt in p2.damageCurve) if (pt.isKO) koPt = pt;
        assertEq(koPt.killerEnt, 1, "p2 KO point credits entId 1");
        assertEq(koPt.attack, "Hammer Down Heavy", "p2 KO point attack name");
        var selfPt:GameReviewDamagePoint = null;
        for (pt in p1.damageCurve) if (pt.isKO) selfPt = pt;
        assertEq(selfPt.killerEnt, 0, "p1 self-KO point has killerEnt 0");
        assertEq(selfPt.attack, "", "p1 self-KO point has no attack");

        // 4. 4-player teams friendly-fire exclusion
        var f4 = new GameReviewFold();
        f4.slotFor(1); f4.slotFor(2); f4.slotFor(3); f4.slotFor(4);
        var r4:Array<GameReviewRosterEntry> = [
            {{entId: 1, userId: 1, name: "A", team: 1, isLocal: true, legendId: 1, legendName: "Bodvar", portrait: "", portraitFile: ""}},
            {{entId: 2, userId: 2, name: "B", team: 1, isLocal: false, legendId: 2, legendName: "Cassidy", portrait: "", portraitFile: ""}},
            {{entId: 3, userId: 3, name: "C", team: 2, isLocal: false, legendId: 3, legendName: "Orion", portrait: "", portraitFile: ""}},
            {{entId: 4, userId: 4, name: "D", team: 2, isLocal: false, legendId: 4, legendName: "Lord Vraxx", portrait: "", portraitFile: ""}}
        ];
        f4.recordTick(100, 15, 0, 0);
        // Teammate hit should not count as damageDealt for attacker or combo, but victim still takes damage
        f4.recordHit(116, 1, 2, 15.0, false, "Sword_Side Light", "Sword Side Light", "Sword", 1, false);
        f4.recordHit(132, 1, 3, 20.0, false, "Sword_Side Light", "Sword Side Light", "Sword", 2, false);
        var m4 = f4.build("STOCK", "Mammoth Fortress", true, r4, 100);
        assertEq(m4.players.length, 4, "4 players");
        assertEq(m4.players[0].damageDealt, 20, "team friendly-fire excluded from attacker damageDealt");
        assertEq(m4.players[1].damageTaken, 15, "teammate still records damageTaken");

        // 5. Actions per second (popcount, formatDecimal, even & odd medians, partial-second exclusion, rollback)
        assertEq(GameReviewData.popcount(0), 0, "popcount(0)");
        assertEq(GameReviewData.popcount(0x3FDF), 13, "popcount(0x3FDF)");
        assertEq(GameReviewData.formatDecimal(5.0, false), "5", "formatDecimal 5.0 no force");
        assertEq(GameReviewData.formatDecimal(5.0, true), "5.0", "formatDecimal 5.0 forced");
        assertEq(GameReviewData.formatDecimal(4.67, false), "4.7", "formatDecimal rounding");

        // 4 full seconds + 250ms trailing partial second: buckets [2, 8, 4, 6]
        var fAps = new GameReviewFold();
        fAps.slotFor(1); fAps.slotFor(2);
        fAps.recordTick(1000, 3, 0, 0);
        fAps.recordInputPresses(1100, 1, 2); // sec 0 -> 2
        fAps.recordInputPresses(2100, 1, 5);
        fAps.recordInputPresses(2500, 1, 3); // sec 1 -> 8
        fAps.recordInputPresses(3200, 1, 4); // sec 2 -> 4
        fAps.recordInputPresses(4400, 1, 6); // sec 3 -> 6
        fAps.recordInputPresses(5100, 1, 99); // bogus rollback press
        fAps.rollback(5050);
        fAps.recordInputPresses(5150, 1, 1); // trailing partial second (4250ms total -> 4 full secs)
        fAps.recordTick(5250, 3, 0, 0);
        var mAps = fAps.build("STOCK", "Brawlhaven", false, roster, 1000);
        var pAps = mAps.players[0];
        assertEq(pAps.apsPeak, 8, "APS even peak");
        assertEq(pAps.apsLowest, 2, "APS even lowest (partial second excluded)");
        assertEq(pAps.apsAvg, 5.0, "APS even average");
        assertEq(pAps.apsMedian, 5.0, "APS even median (4+6)/2");

        // Odd-length match (3 full seconds): buckets [1, 9, 4]
        var fOdd = new GameReviewFold();
        fOdd.slotFor(1); fOdd.slotFor(2);
        fOdd.recordTick(1000, 3, 0, 0);
        fOdd.recordInputPresses(1100, 1, 1); // sec 0 -> 1
        fOdd.recordInputPresses(2200, 1, 9); // sec 1 -> 9
        fOdd.recordInputPresses(3300, 1, 4); // sec 2 -> 4
        fOdd.recordTick(4000, 3, 0, 0);
        var mOdd = fOdd.build("STOCK", "Brawlhaven", false, roster, 1000);
        assertEq(mOdd.players[0].apsPeak, 9, "APS odd peak");
        assertEq(mOdd.players[0].apsLowest, 1, "APS odd lowest");
        assertEq(mOdd.players[0].apsAvg, 4.7, "APS odd avg 14/3 = 4.7");
        assertEq(mOdd.players[0].apsMedian, 4.0, "APS odd median = 4");

        // 6. JSON round-trip & GameReviewStore persistence
        GameReviewStore.dirOverride = __JSON_DIR__;
        GameReviewStore.clearCache();
        var replayName = "[2026-12-06] Scarlet vs Ember (1).replay";
        assertEq(GameReviewStore.has(replayName), false, "no sidecar yet");
        var saved = GameReviewStore.save(replayName, mAps);
        assertEq(saved, true, "sidecar saved");
        GameReviewStore.clearCache();
        assertEq(GameReviewStore.has(replayName), true, "sidecar exists after cache clear");
        var loaded = GameReviewStore.load(replayName);
        assertEq(loaded != null, true, "loaded non-null");
        assertEq(loaded.players[0].apsPeak, 8, "loaded p1 apsPeak");
        assertEq(loaded.players[0].apsAvg, 5.0, "loaded p1 apsAvg");
        assertEq(loaded.players[0].apsMedian, 5.0, "loaded p1 apsMedian");
        assertEq(loaded.players[0].apsLowest, 2, "loaded p1 apsLowest");
        m.players[0].apiElo = 2150;
        m.players[0].apiPeakElo = 2210;
        m.players[0].apiTier = "VALHALLAN";
        var saved1 = GameReviewStore.save(replayName, m);
        assertEq(saved1, true, "sidecar overwritten");
        GameReviewStore.clearCache();
        loaded = GameReviewStore.load(replayName);
        assertEq(loaded.players[0].apiElo, 2150, "loaded p1 apiElo");
        assertEq(loaded.players[0].apiPeakElo, 2210, "loaded p1 apiPeakElo");
        assertEq(loaded.players[0].apiTier, "VALHALLAN", "loaded p1 apiTier");
        assertEq(loaded.players[1].apiElo, 0, "loaded p2 unset apiElo defaults 0");
        assertEq(loaded.players[1].apiTier, "", "loaded p2 unset apiTier defaults empty");
        assertEq(loaded.players[0].damageDealt, 58, "loaded p1 damageDealt");
        assertEq(loaded.players[0].bestStringHits, 3, "loaded p1 bestStringHits");
        assertEq(loaded.players[0].dodgeGrid[3], 1, "loaded p1 dodgeGrid");
        assertEq(loaded.players[1].damageCurve.length, m.players[1].damageCurve.length, "loaded curve length");
        var loadedKo:GameReviewDamagePoint = null;
        for (pt in loaded.players[1].damageCurve) if (pt.isKO) loadedKo = pt;
        assertEq(loadedKo.killerEnt, 1, "loaded KO point killer");
        assertEq(loadedKo.attack, "Hammer Down Heavy", "loaded KO point attack");
        var plain = new GameReviewDamagePoint(5, 10, false);
        assertEq(plain.killerEnt, -1, "non-KO point has unknown killer");

        // 7. v3 event serialization + v1/v2 backward-compatibility + <200 KB 1v1 size
        assertEq(loaded.version, GameReviewMatch.VERSION, "v3 sidecar version");
        assertEq(loaded.events.length > 0, true, "v3 sidecar preserves events");
        var hasInputEv = false;
        for (ev in loaded.events) if (ev.kind == GameReviewData.EV_INPUT) hasInputEv = true;
        assertEq(hasInputEv, false, "EV_INPUT excluded from v3 events");

        var v1Json = '{{"version":1,"mode":"STOCK","mapName":"Brawlhaven","durationMs":60000,"isTeams":false,"savedAt":0,"replayFile":"old.replay","players":[{{"entId":1,"userId":101,"name":"Scarlet","team":1,"isLocal":true,"damageCurve":[{{"t":0,"d":0,"k":false}},{{"t":30000,"d":120,"k":true,"ke":2,"a":"Bow Dlight"}}],"attacks":[]}},{{"entId":2,"userId":202,"name":"Ember","team":2,"isLocal":false,"damageCurve":[{{"t":0,"d":0,"k":false}},{{"t":60000,"d":0,"k":false}}],"attacks":[]}}]}}';
        var v1Loaded = GameReviewData.fromJson(v1Json);
        assertEq(v1Loaded != null, true, "v1 sidecar parses");
        assertEq(v1Loaded.version, 1, "v1 version preserved");
        assertEq(v1Loaded.events.length, 0, "v1 events empty");
        var v1Moments = GameReviewMoments.fromMatch(v1Loaded);
        assertEq(v1Moments.length, 1, "v1 fallback extracts KO moment");
        assertEq(v1Moments[0].type, GameReviewMoments.MOMENT_KO, "v1 fallback moment type");

        var bigFold = new GameReviewFold();
        bigFold.slotFor(1); bigFold.slotFor(2);
        for (i in 0...200) {{
            var t = 1000 + i * 850;
            bigFold.recordHit(t, 1, 2, 12.0, false, "SwordSlight", "Sword Side Light", "Sword", i, false);
            bigFold.recordDodge(t + 100, 2, 4, true);
            bigFold.recordDash(t + 200, 1);
            bigFold.recordJump(t + 300, 2);
            bigFold.recordPowerUse(t + 400, 1, "SwordSlight", "Sword Side Light", "Sword", i);
        }}
        bigFold.recordKill(180000, 2, 1);
        var bigMatch = bigFold.build("STOCK", "Brawlhaven", false, roster, 1000);
        var bigJson = GameReviewData.toJson(bigMatch);
        assertEq(bigJson.length < 200000, true, "typical 1v1 v2 sidecar < 200 KB");

        // 8. Pure key-moment detection on synthetic timeline
        var synthEvents:Array<GameReviewEvent> = [
            // 3-hit true combo (56 dmg) + damage swing >= 50 in < 5s
            {{kind: GameReviewData.EV_HIT, tick: 2000, entA: 1, entB: 2, dirMask: 0, airborne: false, wasStunned: false, damage: 18.0, seq: 1, isThrow: false, atkKey: "A", atkName: "Sword Dlight", weaponKey: "Sword"}},
            {{kind: GameReviewData.EV_HIT, tick: 2300, entA: 1, entB: 2, dirMask: 0, airborne: false, wasStunned: true, damage: 18.0, seq: 2, isThrow: false, atkKey: "B", atkName: "Sword Sair", weaponKey: "Sword"}},
            {{kind: GameReviewData.EV_HIT, tick: 2600, entA: 1, entB: 2, dirMask: 0, airborne: true, wasStunned: true, damage: 20.0, seq: 3, isThrow: false, atkKey: "C", atkName: "Sword Recovery", weaponKey: "Sword"}},
            // Low-damage KO at 56 dmg
            {{kind: GameReviewData.EV_KILL, tick: 4000, entA: 2, entB: 1, dirMask: 0, airborne: true, wasStunned: false, damage: 0.0, seq: 0, isThrow: false, atkKey: "", atkName: "", weaponKey: ""}},
            // Missed KO: ent 2 reaches 160 dmg at 10000 and is only KO'd at 25000 (survived 15s >= 10s)
            {{kind: GameReviewData.EV_HIT, tick: 10000, entA: 1, entB: 2, dirMask: 0, airborne: false, wasStunned: false, damage: 160.0, seq: 4, isThrow: false, atkKey: "D", atkName: "Sword Nlight", weaponKey: "Sword"}},
            {{kind: GameReviewData.EV_KILL, tick: 25000, entA: 2, entB: 1, dirMask: 0, airborne: false, wasStunned: false, damage: 0.0, seq: 0, isThrow: false, atkKey: "", atkName: "", weaponKey: ""}}
        ];
        var moments = GameReviewMoments.detect(synthEvents, m.players, 30000);
        var hasLowKo = false;
        var hasKo = false;
        var hasCombo = false;
        var hasSwing = false;
        var hasMissed = false;
        var prevTick = -1;
        for (mo in moments) {{
            assertEq(mo.tick >= prevTick, true, "moments sorted by tick");
            prevTick = mo.tick;
            assertEq(mo.explanation != "", true, "moment has explanation");
            assertEq(mo.players.length > 0, true, "moment has players");
            if (mo.type == GameReviewMoments.MOMENT_LOW_DMG_KO) hasLowKo = true;
            if (mo.type == GameReviewMoments.MOMENT_KO) hasKo = true;
            if (mo.type == GameReviewMoments.MOMENT_LONGEST_COMBO) hasCombo = true;
            if (mo.type == GameReviewMoments.MOMENT_DAMAGE_SWING) hasSwing = true;
            if (mo.type == GameReviewMoments.MOMENT_MISSED_KO) hasMissed = true;
        }}
        assertEq(hasLowKo, true, "detected low-dmg KO");
        assertEq(hasKo, true, "detected normal KO");
        assertEq(hasCombo, true, "detected longest combo");
        assertEq(hasSwing, true, "detected damage swing");
        assertEq(hasMissed, true, "detected missed KO");

        // 9. Chess.com-style GameReviewAnalyzer (ratings, Opening, 2v2 blackhole, accuracy & Elo)
        var am = new GameReviewMatch();
        am.isTeams = false;
        am.durationMs = 45000;
        var p1 = new GameReviewPlayer(); p1.entId = 1; p1.name = "Alpha"; p1.team = 1; p1.kos = 2;
        var p2 = new GameReviewPlayer(); p2.entId = 2; p2.name = "Beta"; p2.team = 2; p2.selfKos = 1;
        am.players = [p1, p2];
        am.events = [
            // Alpha neutral win -> EXCELLENT (Opening)
            {{kind: GameReviewData.EV_HIT, tick: 4000, entA: 1, entB: 2, dirMask: 0, airborne: false, wasStunned: false, damage: 26.0, seq: 1, isThrow: false, atkKey: "S1", atkName: "Sword Side Light", weaponKey: "Sword"}},
            // Airborne wasted dodge by Beta (no threat, outside pressure window) -> INACCURACY
            {{kind: GameReviewData.EV_DODGE, tick: 5600, entA: 2, entB: 0, dirMask: 0, airborne: true, wasStunned: false, damage: 0.0, seq: 0, isThrow: false, atkKey: "", atkName: "", weaponKey: "", threat: false, offStage: false}},
            // Beta dodge read by Alpha -> BRILLIANT
            {{kind: GameReviewData.EV_DODGE, tick: 7000, entA: 2, entB: 0, dirMask: 4, airborne: true, wasStunned: false, damage: 0.0, seq: 0, isThrow: false, atkKey: "", atkName: "", weaponKey: "", threat: true, offStage: false}},
            {{kind: GameReviewData.EV_HIT, tick: 7350, entA: 1, entB: 2, dirMask: 0, airborne: true, wasStunned: false, damage: 24.0, seq: 2, isThrow: false, atkKey: "S2", atkName: "Sword Neutral Air", weaponKey: "Sword"}},
            // Beta useless weapon throw followed by getting punished while unarmed -> BLUNDER
            {{kind: GameReviewData.EV_POWER_USE, tick: 12000, entA: 2, entB: 0, dirMask: 0, airborne: false, wasStunned: false, damage: 0.0, seq: 1, isThrow: true, atkKey: "T1", atkName: "Throw", weaponKey: "Bow", threat: false, offStage: false, hitLanded: false}},
            {{kind: GameReviewData.EV_HIT, tick: 12600, entA: 1, entB: 2, dirMask: 0, airborne: false, wasStunned: false, damage: 15.0, seq: 5, isThrow: false, atkKey: "S5", atkName: "Sword Down Air", weaponKey: "Sword"}},
            // Beta fights the air (3 consecutive whiffs) -> whiff_burst INACCURACY
            {{kind: GameReviewData.EV_POWER_USE, tick: 14000, entA: 2, entB: 0, dirMask: 0, airborne: false, wasStunned: false, damage: 0.0, seq: 2, isThrow: false, atkKey: "B2", atkName: "Bow Side Light", weaponKey: "Bow", hitLanded: false}},
            {{kind: GameReviewData.EV_POWER_USE, tick: 14600, entA: 2, entB: 0, dirMask: 0, airborne: false, wasStunned: false, damage: 0.0, seq: 3, isThrow: false, atkKey: "B3", atkName: "Bow Neutral Light", weaponKey: "Bow", hitLanded: false}},
            {{kind: GameReviewData.EV_POWER_USE, tick: 15200, entA: 2, entB: 0, dirMask: 0, airborne: false, wasStunned: false, damage: 0.0, seq: 4, isThrow: false, atkKey: "B4", atkName: "Bow Down Light", weaponKey: "Bow", hitLanded: false}},
            // Alpha Gravity Cancel (dodge at 16000 -> nsig at 16040 -> hits Beta whose dodge was burned at 14200? Put dodge at 14800)
            {{kind: GameReviewData.EV_DODGE, tick: 14800, entA: 2, entB: 0, dirMask: 8, airborne: false, wasStunned: false, damage: 0.0, seq: 0, isThrow: false, atkKey: "", atkName: "", weaponKey: "", threat: true}},
            {{kind: GameReviewData.EV_DODGE, tick: 16000, entA: 1, entB: 0, dirMask: 0, airborne: true, wasStunned: false, damage: 0.0, seq: 0, isThrow: false, atkKey: "", atkName: "", weaponKey: "", threat: true}},
            {{kind: GameReviewData.EV_POWER_USE, tick: 16040, entA: 1, entB: 0, dirMask: 0, airborne: true, wasStunned: false, damage: 0.0, seq: 6, isThrow: false, atkKey: "S6", atkName: "Sword Neutral Heavy", weaponKey: "Sword", hitLanded: true}},
            {{kind: GameReviewData.EV_HIT, tick: 16200, entA: 1, entB: 2, dirMask: 0, airborne: true, wasStunned: false, damage: 26.0, seq: 6, isThrow: false, atkKey: "S6", atkName: "Sword Neutral Heavy", weaponKey: "Sword"}},
            // Alpha whiffs in threat range, Beta gets sub-optimal 10 dmg punish -> GOOD
            {{kind: GameReviewData.EV_POWER_USE, tick: 18000, entA: 1, entB: 0, dirMask: 0, airborne: false, wasStunned: false, damage: 0.0, seq: 3, isThrow: false, atkKey: "S3", atkName: "Sword Down Light", weaponKey: "Sword", threat: true, offStage: false, hitLanded: false}},
            {{kind: GameReviewData.EV_HIT, tick: 18300, entA: 2, entB: 1, dirMask: 0, airborne: false, wasStunned: false, damage: 10.0, seq: 2, isThrow: false, atkKey: "B1", atkName: "Bow Neutral Light", weaponKey: "Bow"}},
            // Alpha KO at 120 dmg -> BEST
            {{kind: GameReviewData.EV_HIT, tick: 25000, entA: 1, entB: 2, dirMask: 0, airborne: false, wasStunned: false, damage: 80.0, seq: 4, isThrow: false, atkKey: "S4", atkName: "Sword Side Heavy", weaponKey: "Sword"}},
            {{kind: GameReviewData.EV_KILL, tick: 25500, entA: 2, entB: 1, dirMask: 0, airborne: true, wasStunned: false, damage: 0.0, seq: 0, isThrow: false, atkKey: "", atkName: "", weaponKey: "", offStage: false}},
            // Beta SD -> BLUNDER
            {{kind: GameReviewData.EV_KILL, tick: 35000, entA: 2, entB: 0, dirMask: 0, airborne: true, wasStunned: false, damage: 0.0, seq: 0, isThrow: false, atkKey: "", atkName: "", weaponKey: "", offStage: true}}
        ];
        var rep = GameReviewAnalyzer.analyze(am, "Lin Fei");
        assertEq(rep.actions.length >= 6, true, "analyzer rated actions");
        var seenRules = new Map<String, Bool>();
        var anyOpening = false;
        for (a in rep.actions) {{
            seenRules.set(a.rule, true);
            if (a.isOpening) anyOpening = true;
            assertEq(a.coachLine != "", true, "action has coachLine");
        }}
        assertEq(anyOpening, true, "opening tagged");
        assertEq(seenRules.exists("wasted_dodge"), true, "detected wasted_dodge");
        assertEq(seenRules.exists("dodge_read"), true, "detected dodge_read");
        assertEq(seenRules.exists("useless_throw"), true, "detected useless_throw");
        assertEq(seenRules.exists("whiff_burst"), true, "detected whiff_burst");
        assertEq(seenRules.exists("gc_punish") || seenRules.exists("gc_hit"), true, "detected GC punish/hit");
        assertEq(seenRules.exists("suboptimal_punish"), true, "detected suboptimal_punish");
        assertEq(seenRules.exists("self_destruct"), true, "detected self_destruct");
        var s1 = rep.byEnt.get(1);
        var s2 = rep.byEnt.get(2);
        assertEq(s1.accuracy > s2.accuracy, true, "winner accuracy higher");
        assertEq(s1.estElo > s2.estElo, true, "winner estElo higher");

        // 2v2 Team Combo & Blackhole test
        var tMatch = new GameReviewMatch();
        tMatch.isTeams = true;
        tMatch.durationMs = 20000;
        var t1 = new GameReviewPlayer(); t1.entId = 1; t1.name = "P1"; t1.team = 1;
        var t2 = new GameReviewPlayer(); t2.entId = 2; t2.name = "P2"; t2.team = 1;
        var t3 = new GameReviewPlayer(); t3.entId = 3; t3.name = "Opp"; t3.team = 2;
        tMatch.players = [t1, t2, t3];
        tMatch.events = [
            {{kind: GameReviewData.EV_HIT, tick: 2000, entA: 1, entB: 3, dirMask: 0, airborne: false, wasStunned: false, damage: 20.0, seq: 1, isThrow: false, atkKey: "A", atkName: "Spear Slight", weaponKey: "Spear"}},
            {{kind: GameReviewData.EV_HIT, tick: 2400, entA: 2, entB: 3, dirMask: 0, airborne: false, wasStunned: true, damage: 20.0, seq: 1, isThrow: false, atkKey: "B", atkName: "Sword Nlight", weaponKey: "Sword"}},
            {{kind: GameReviewData.EV_HIT, tick: 2800, entA: 1, entB: 3, dirMask: 0, airborne: false, wasStunned: true, damage: 20.0, seq: 2, isThrow: false, atkKey: "C", atkName: "Spear Dlight", weaponKey: "Spear"}},
            {{kind: GameReviewData.EV_HIT, tick: 3200, entA: 2, entB: 3, dirMask: 0, airborne: false, wasStunned: true, damage: 25.0, seq: 2, isThrow: false, atkKey: "D", atkName: "Sword Sair", weaponKey: "Sword"}}
        ];
        var tRep = GameReviewAnalyzer.analyze(tMatch, "Lin Fei");
        var sawTeam = false;
        var sawBlackhole = false;
        for (a in tRep.actions) {{
            if (a.rule == "team_combo") sawTeam = true;
            if (a.rule == "blackhole") sawBlackhole = true;
        }}
        assertEq(sawTeam || sawBlackhole, true, "2v2 team combo / blackhole detected");

        // 10. Evaluation rule gap coverage: passive missed dodge punish, grounded wasted dodge,
        // predictable_dodge severity escalation, and kill-percent punish context.
        var em = new GameReviewMatch();
        em.isTeams = false;
        em.durationMs = 45000;
        var ep1 = new GameReviewPlayer(); ep1.entId = 1; ep1.name = "Hero"; ep1.team = 1;
        var ep2 = new GameReviewPlayer(); ep2.entId = 2; ep2.name = "Foe"; ep2.team = 2;
        em.players = [ep1, ep2];
        em.events = [
            // Initial contact so grace period ends before our test events
            {{kind: GameReviewData.EV_HIT, tick: 2000, entA: 1, entB: 2, dirMask: 0, airborne: false, wasStunned: false, damage: 15.0, seq: 1, isThrow: false, atkKey: "A1", atkName: "Sword Side Light", weaponKey: "Sword"}},
            // Grounded spot-dodge out of threat/pressure -> wasted_dodge
            {{kind: GameReviewData.EV_DODGE, tick: 5000, entA: 2, entB: 0, dirMask: 0, airborne: false, wasStunned: false, damage: 0.0, seq: 0, isThrow: false, atkKey: "", atkName: "", weaponKey: "", threat: false, offStage: false}},
            // Close threat dodge where Hero fails to swing at all -> unpunished_dodge (R_INACCURACY)
            {{kind: GameReviewData.EV_DODGE, tick: 9000, entA: 2, entB: 0, dirMask: 8, airborne: false, wasStunned: false, damage: 0.0, seq: 0, isThrow: false, atkKey: "", atkName: "", weaponKey: "", threat: true, offStage: false}},
            // Close threat dodge where Hero swings and whiffs -> unpunished_dodge (R_MISTAKE)
            {{kind: GameReviewData.EV_DODGE, tick: 13000, entA: 2, entB: 0, dirMask: 4, airborne: false, wasStunned: false, damage: 0.0, seq: 0, isThrow: false, atkKey: "", atkName: "", weaponKey: "", threat: true, offStage: false}},
            {{kind: GameReviewData.EV_POWER_USE, tick: 13300, entA: 1, entB: 0, dirMask: 0, airborne: false, wasStunned: false, damage: 0.0, seq: 2, isThrow: false, atkKey: "A2", atkName: "Sword Down Light", weaponKey: "Sword", threat: true, hitLanded: false}},
            // On-stage light predictable dodge -> R_INACCURACY
            {{kind: GameReviewData.EV_DODGE, tick: 16000, entA: 2, entB: 0, dirMask: 4, airborne: false, wasStunned: false, damage: 0.0, seq: 0, isThrow: false, atkKey: "", atkName: "", weaponKey: "", threat: true, offStage: false}},
            {{kind: GameReviewData.EV_HIT, tick: 16300, entA: 1, entB: 2, dirMask: 0, airborne: false, wasStunned: false, damage: 14.0, seq: 3, isThrow: false, atkKey: "A3", atkName: "Sword Neutral Light", weaponKey: "Sword"}},
            // Off-stage predictable dodge read that KOs Foe (stock 1) -> R_BLUNDER
            {{kind: GameReviewData.EV_DODGE, tick: 19000, entA: 2, entB: 0, dirMask: 2, airborne: true, wasStunned: false, damage: 0.0, seq: 0, isThrow: false, atkKey: "", atkName: "", weaponKey: "", threat: true, offStage: true}},
            {{kind: GameReviewData.EV_HIT, tick: 19300, entA: 1, entB: 2, dirMask: 0, airborne: true, wasStunned: false, damage: 22.0, seq: 4, isThrow: false, atkKey: "A4", atkName: "Sword Ground Pound", weaponKey: "Sword"}},
            {{kind: GameReviewData.EV_KILL, tick: 19900, entA: 2, entB: 1, dirMask: 0, airborne: true, wasStunned: false, damage: 0.0, seq: 0, isThrow: false, atkKey: "", atkName: "", weaponKey: "", offStage: true}},
            // Fresh stock after respawn grace (> 19900 + 3200 = 23100): build Foe to 130 dmg, Hero whiffs? No, Hero hits 130, Foe whiffs -> Hero lands non-killing 22 dmg light -> suboptimal_punish
            {{kind: GameReviewData.EV_HIT, tick: 25000, entA: 1, entB: 2, dirMask: 0, airborne: false, wasStunned: false, damage: 130.0, seq: 5, isThrow: false, atkKey: "A5", atkName: "Sword Down Light", weaponKey: "Sword"}},
            {{kind: GameReviewData.EV_POWER_USE, tick: 28000, entA: 2, entB: 0, dirMask: 0, airborne: false, wasStunned: false, damage: 0.0, seq: 6, isThrow: false, atkKey: "B1", atkName: "Bow Side Heavy", weaponKey: "Bow", threat: true, offStage: false, hitLanded: false}},
            {{kind: GameReviewData.EV_HIT, tick: 28300, entA: 1, entB: 2, dirMask: 0, airborne: false, wasStunned: false, damage: 22.0, seq: 6, isThrow: false, atkKey: "A6", atkName: "Sword Side Light", weaponKey: "Sword"}},
            // Later, Foe at 152 dmg whiffs again; Hero punishes with 18 dmg Recovery that kills -> optimal_punish (R_BEST)
            {{kind: GameReviewData.EV_POWER_USE, tick: 32000, entA: 2, entB: 0, dirMask: 0, airborne: false, wasStunned: false, damage: 0.0, seq: 7, isThrow: false, atkKey: "B2", atkName: "Bow Down Heavy", weaponKey: "Bow", threat: true, offStage: false, hitLanded: false}},
            {{kind: GameReviewData.EV_HIT, tick: 32300, entA: 1, entB: 2, dirMask: 0, airborne: true, wasStunned: false, damage: 18.0, seq: 7, isThrow: false, atkKey: "A7", atkName: "Sword Recovery", weaponKey: "Sword"}},
            {{kind: GameReviewData.EV_KILL, tick: 32900, entA: 2, entB: 1, dirMask: 0, airborne: true, wasStunned: false, damage: 0.0, seq: 0, isThrow: false, atkKey: "", atkName: "", weaponKey: "", offStage: true}}
        ];
        var eRep = GameReviewAnalyzer.analyze(em, "Lin Fei");
        var sawGroundWaste = false;
        var sawPassiveMiss = false;
        var sawWhiffMiss = false;
        var sawLightPred = false;
        var sawFatalOffPred = false;
        var sawKillPctSubopt = false;
        var sawKillOpt = false;
        for (a in eRep.actions) {{
            if (a.rule == "wasted_dodge" && a.tick == 5000) sawGroundWaste = true;
            if (a.rule == "unpunished_dodge" && a.tick == 9000 && a.rating == GameReviewAnalyzer.R_INACCURACY) sawPassiveMiss = true;
            if (a.rule == "unpunished_dodge" && a.tick == 13000 && a.rating == GameReviewAnalyzer.R_MISTAKE) sawWhiffMiss = true;
            if (a.rule == "predictable_dodge" && a.tick == 16000 && a.rating == GameReviewAnalyzer.R_INACCURACY) sawLightPred = true;
            if (a.rule == "predictable_dodge" && a.tick == 19000 && a.rating == GameReviewAnalyzer.R_BLUNDER) sawFatalOffPred = true;
            if (a.rule == "suboptimal_punish" && a.tick == 28300 && a.rating == GameReviewAnalyzer.R_GOOD) sawKillPctSubopt = true;
            if (a.rule == "optimal_punish" && a.tick == 32300 && a.rating == GameReviewAnalyzer.R_BEST) sawKillOpt = true;
        }}
        assertEq(sawGroundWaste, true, "grounded spot-dodge flagged as wasted_dodge");
        assertEq(sawPassiveMiss, true, "passive missed dodge punish flagged as INACCURACY");
        assertEq(sawWhiffMiss, true, "whiffed missed dodge punish flagged as MISTAKE");
        assertEq(sawLightPred, true, "on-stage light predictable_dodge is INACCURACY");
        assertEq(sawFatalOffPred, true, "off-stage KO predictable_dodge escalates to BLUNDER");
        assertEq(sawKillPctSubopt, true, "non-killing 22 dmg poke at 130% flagged as suboptimal_punish");
        assertEq(sawKillOpt, true, "18 dmg killing recovery whiff punish rated BEST optimal_punish");
    }}
}}
""",
            }
            stubs["TestGameReviewMain.hx"] = stubs["TestGameReviewMain.hx"].replace(
                "__JSON_DIR__", __import__("json").dumps(str(store_dir))
            )
            for rel, code in stubs.items():
                p = d / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(code, encoding="utf-8")
            res = subprocess.run(
                [
                    str(haxe_bin),
                    "-cp", str(ROOT / "engine" / "official" / "runtime"),
                    "-cp", str(d),
                    "--main", "TestGameReviewMain",
                    "--interp",
                ],
                capture_output=True,
                text=True,
                env={**__import__("os").environ, "HAXE_STD_PATH": str(haxe_bin.parent / "std")},
            )
            self.assertEqual(res.returncode, 0, f"GameReview Haxe test failed:\n{res.stdout}\n{res.stderr}")


class TestBenchmarkSuite(unittest.TestCase):
    def test_frametime_stats_and_csv_parsers(self) -> None:
        from benchmarks import stats

        # 99 frames at 4.0ms (250 FPS) + 1 frame at 20.0ms => total=416ms, avg=4.16ms (240.38 FPS), 1% low=50.0 FPS
        fts = [4.0] * 99 + [20.0]
        res = stats.compute_frametime_stats(fts)
        self.assertEqual(res["frame_count"], 100)
        self.assertAlmostEqual(res["avg_fps"], 240.38, places=1)
        self.assertAlmostEqual(res["one_percent_low_fps"], 50.0, places=2)
        self.assertAlmostEqual(res["point_one_percent_low_fps"], 50.0, places=2)
        self.assertEqual(res["hitches_gt_25ms"], 0)
        self.assertEqual(stats.compute_frametime_stats([])["frame_count"], 0)

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            mh = d / "mh.csv"
            mh.write_text(
                "os,cpu,gpu,ram,kernel,driver,cpuscheduler\n"
                "Linux,Ryzen 7,RX 6800 XT,32GB,7.3,Mesa,none\n"
                "fps,frametime,cpu_load,gpu_load,ram,vram,process_rss\n"
                "60,250.0,10.0,20.0,8.0,1.0,200.0\n"
                "240,4.16,12.0,30.0,8.0,1.1,210.0\n"
                "240,4.17,14.0,32.0,8.0,1.1,212.0\n"
                "200,5.00,16.0,34.0,8.0,1.1,214.0\n",
                encoding="utf-8",
            )
            parsed_mh = stats.parse_mangohud_csv(mh, warmup_s=0.25)
            self.assertEqual(parsed_mh["warmup_trimmed_frames"], 1)
            self.assertEqual(parsed_mh["frame_count"], 3)
            self.assertEqual(parsed_mh["metadata"]["gpu"], "RX 6800 XT")
            self.assertAlmostEqual(parsed_mh["mangohud_cpu_load_avg"], 14.0, places=2)

            db = d / "dopamine.csv"
            db.write_text(
                "elapsed_ms,frametime_ms,game_ms,render_ms\n"
                "500.0,10.0,1.0,1.0\n"
                "1500.0,4.0,0.05,0.08\n"
                "1504.0,4.0,0.07,0.12\n",
                encoding="utf-8",
            )
            parsed_db = stats.parse_dopamine_bench_csv(db, warmup_s=1.0)
            self.assertEqual(parsed_db["frame_count"], 2)
            self.assertAlmostEqual(parsed_db["avg_fps"], 250.0, places=1)
            self.assertAlmostEqual(parsed_db["game_ms_avg"], 0.06, places=3)

            pm = d / "presentmon.csv"
            pm.write_text(
                "\ufeffApplication,ProcessID,MsBetweenPresents,Dropped\n"
                "Brawlhalla.exe,100,16.67,0\n"
                "Brawlhalla.exe,100,NA,0\n"
                "Brawlhalla.exe,100,4.16,0\n"
                "Brawlhalla.exe,100,4.16,0\n",
                encoding="utf-8",
            )
            parsed_pm = stats.parse_presentmon_csv(pm, warmup_s=0.017)
            self.assertEqual(parsed_pm["frame_count"], 2)
            self.assertAlmostEqual(parsed_pm["frametime_p50_ms"], 4.16, places=2)

    def test_presentmon_summarizer_and_process_sampler(self) -> None:
        from benchmarks import bench_suite, stats

        r_pm = stats.build_run_record(
            run_id="pm1", client="official_flags", client_label="Official Windows (-setfps 240 -triplebuffer -noeac)",
            scene="menu", run_index=1, launch_flags=["-setfps", "240", "-triplebuffer", "-noeac"],
            host={"os": "Windows"}, config={"fps_cap": 240, "vsync": False},
            metrics={
                "presentmon": {
                    "avg_fps": 239.9, "one_percent_low_fps": 180.0, "point_one_percent_low_fps": 120.0,
                    "frametime_avg_ms": 4.17, "frametime_p95_ms": 4.40, "frametime_p99_ms": 4.80,
                },
                "internal": {
                    "avg_fps": 100.0, "one_percent_low_fps": 90.0, "point_one_percent_low_fps": 80.0,
                    "frametime_avg_ms": 10.0, "frametime_p95_ms": 11.0, "frametime_p99_ms": 12.0,
                },
                "proc_rss_avg_mb": 420.0, "proc_cpu_avg_pct": 4.5,
            },
        )
        r_kbd = stats.build_run_record(
            run_id="lat_k", client="dopaminebh", client_label="DopamineBH Native (dx11)",
            scene="input_keyboard", run_index=1, launch_flags=[], host={"os": "Windows"},
            config={"fps_cap": 240, "vsync": False},
            metrics={"device_type": "sendinput", "valid_trials": 40, "total_trials": 40,
                     "median_ms": 22.1, "mean_ms": 22.4, "p95_ms": 28.5, "max_ms": 31.0, "stddev_ms": 3.2},
        )
        win_pad_line = (
            '2026-12-08 13:11:50 input timing (ms, median/95%/longest): pad "XInput controller": '
            "58 changes, updates every 79.1/83.3/83.3, to game read 0.1/0.1/0.1 (58), "
            "to present 0.9/1.4/3.3; keys: no presses; frames every 4.1/4.1/19.4, present 0.1/0.4/6.6, vsync off\n"
        )
        win_pad_it = stats.parse_input_timing_log(win_pad_line)
        self.assertEqual(len(win_pad_it), 1)
        self.assertEqual(win_pad_it[0]["pad_to_present_ms"], {"p50": 0.9, "p95": 1.4, "max": 3.3})

        r_pad = stats.build_run_record(
            run_id="lat_p", client="dopaminebh", client_label="DopamineBH Native (dx11)",
            scene="input_controller", run_index=1, launch_flags=[], host={"os": "Windows"},
            config={"fps_cap": 240, "vsync": False},
            metrics={"device_type": "vgamepad", "valid_trials": 39, "total_trials": 40,
                     "median_ms": 20.5, "mean_ms": 20.8, "p95_ms": 26.1, "max_ms": 29.4, "stddev_ms": 2.9,
                     "internal_input_timing": win_pad_it},
        )
        md = stats.summarize_runs([r_pm, r_kbd, r_pad])
        self.assertIn("239.9", md)
        self.assertNotIn("100.0", md)
        self.assertIn("Keyboard (SendInput)", md)
        self.assertIn("Controller (ViGEmBus virtual Xbox 360)", md)
        self.assertIn("OS Injection to Frame Capture", md)
        self.assertIn("0.9 / 1.4", md)

        # Sample a live child process via ProcessTreeSampler on current OS.
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1.5)"])
        try:
            sampler = bench_suite.ProcessTreeSampler(proc.pid, interval_s=0.1)
            sampler.start()
            import time
            time.sleep(0.5)
            m = sampler.stop()
        finally:
            proc.wait(timeout=5.0)
        self.assertGreaterEqual(m["samples"], 1)
        self.assertGreater(m.get("proc_rss_avg_mb", 0.0), 0.0)

    def test_log_parsers_input_latency_and_summarizer(self) -> None:
        from benchmarks import stats

        boot_txt = (
            "2026-12-07 19:00:00 boot: main menu reached at frame 600, 6210 ms after the first frame\n"
            "2026-12-07 19:00:20 input timing (ms, median/95%/longest): "
            'pad "Xbox 360": 120 changes, updates every 4.0/8.0/16.0, to game read 1.5/3.5/5.0 (40), '
            "to present 6.5/10.5/14.0; keys: 40 presses, to present 5.0/9.0/12.5; "
            "frames every 4.2/4.5/6.0, present 0.1/0.2/0.5, vsync off\n"
            "2026-12-07 19:00:30 dopamine perf: 240.0 FPS | avg 4.17 ms | p95 4.30 ms | p99 4.50 ms | max 5.20 ms | hitches(>25ms)=0\n"
            "2026-12-07 19:00:31 p2p: session stopped (rollbacks=3, deepest=2, waits=0, desyncs=0, ping=31ms, delay=0f)\n"
        )
        it = stats.parse_input_timing_log(boot_txt)
        self.assertEqual(len(it), 1)
        self.assertEqual(it[0]["key_presses"], 40)
        self.assertEqual(it[0]["key_to_present_ms"]["p50"], 5.0)
        self.assertEqual(it[0]["pad_to_read_ms"]["p95"], 3.5)

        p2p = stats.parse_p2p_log(boot_txt)
        self.assertEqual(p2p["boot_to_menu_ms"], 6210)
        self.assertEqual(p2p["p2p"]["rollbacks"], 3)
        self.assertEqual(p2p["p2p"]["ping_ms"], 31)
        self.assertEqual(p2p["dopamine_perf"]["fps"], 240.0)

        # Synthetic 250 Hz frame stream (4000 us step) with 2 presses + 1 missing trial
        frame_ts = [float(i * 4000) for i in range(600)]
        diffs = [0.2 if i % 2 == 0 else 0.1 for i in range(600)]
        press1_us = 400_000.0  # frame 100; response at frame 103 (412_000 us => 12.0 ms)
        diffs[103] = 18.0
        diffs[104] = 12.0
        press2_us = 1_200_000.0  # frame 300; single-frame strong impulse at frame 304 (16.0 ms)
        diffs[304] = 24.0
        press3_us = 2_000_000.0  # no response
        lat = stats.detect_input_latencies(frame_ts, diffs, [press1_us, press2_us, press3_us])
        self.assertEqual(lat["total_trials"], 3)
        self.assertEqual(lat["valid_trials"], 2)
        self.assertEqual(lat["dropped_trials"], 1)
        self.assertAlmostEqual(lat["median_ms"], 14.0, places=2)
        self.assertAlmostEqual(lat["min_ms"], 12.0, places=2)
        self.assertAlmostEqual(lat["max_ms"], 16.0, places=2)

        r1 = stats.build_run_record(
            run_id="r1", client="dopaminebh", client_label="DopamineBH", scene="menu", run_index=1,
            launch_flags=[], host={}, config={"fps_cap": 240, "vsync": False},
            metrics={"mangohud": {"avg_fps": 240.0, "one_percent_low_fps": 220.0, "point_one_percent_low_fps": 190.0,
                                  "frametime_avg_ms": 4.17, "frametime_p95_ms": 4.30, "frametime_p99_ms": 4.50},
                     "startup_to_main_menu_ms": 6210.0, "proc_rss_avg_mb": 310.5, "proc_cpu_avg_pct": 3.2},
        )
        md = stats.summarize_runs([r1])
        self.assertIn("Main Menu Idle", md)
        self.assertIn("DopamineBH", md)
        self.assertIn("240.0", md)

    def test_launch_env_disable_mods_micro_cli_and_bench_driver_hygiene(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            info = paths.InstallInfo(
                root_dir=d, resources_dir=d, swf_path=d / "BrawlhallaAir.swf",
                swf_sha256="0" * 64, swf_size=100, game_version="11.01.17529",
                platform_kind="linux-steam", has_steam_air=True, has_sound_engine=True,
            )
            env = dopamine.build_launch_env(
                info, d / "storage", d / "client", dict(dopamine.DEFAULT_CONFIG),
                offline=True, seconds=None, shots=None, log_file=d / "boot.txt",
                disable_mods=True, extra_env={"DOPAMINE_BENCH_WARMUP": "2.0"},
            )
            self.assertNotIn("DOPAMINE_MODS_DIR", env)
            self.assertEqual(env["DOPAMINE_BENCH_WARMUP"], "2.0")

            micro_json = d / "micro.json"
            res = subprocess.run(
                [sys.executable, str(ROOT / "dopamine.py"), "bench", "--micro", "--check", "--max-p50-us", "500", "--json", str(micro_json)],
                cwd=ROOT, capture_output=True, text=True,
            )
            self.assertEqual(res.returncode, 0, f"micro bench failed:\n{res.stdout}\n{res.stderr}")
            data = json.loads(micro_json.read_text(encoding="utf-8"))
            self.assertEqual(data["schema_version"], 1)
            self.assertIn("pacer_120hz", data["micro"])
            self.assertIn("pacer_240hz", data["micro"])
            self.assertIn("udp_ringbuffer", data["micro"])

        bench_driver = (ROOT / "engine" / "official" / "runtime" / "bh" / "platform" / "BenchDriver.hx").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"\b(?:var|method|Class)_\d+\b", bench_driver))
        platform_hx = (ROOT / "engine" / "official" / "runtime" / "bh" / "platform" / "Platform.hx").read_text(encoding="utf-8")
        self.assertIn("BenchDriver.init", platform_hx)
        self.assertTrue((ROOT / ".github" / "workflows" / "benchmark-ci.yml").is_file())

    def test_udp_impairment_proxy_delivery_and_loss(self) -> None:
        import socket
        import time
        from benchmarks import bench_suite

        # Bind two receiver sockets and relay packets through _UdpImpairmentProxy.
        rx_a = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        rx_b = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            rx_a.bind(("127.0.0.1", 0))
            rx_b.bind(("127.0.0.1", 0))
        except PermissionError:
            rx_a.close()
            rx_b.close()
            self.skipTest("UDP loopback blocked in sandbox")
        rx_a.settimeout(1.0)
        rx_b.settimeout(1.0)
        port_a = rx_a.getsockname()[1]
        port_b = rx_b.getsockname()[1]

        proxy = bench_suite._UdpImpairmentProxy(
            host_port=port_a, guest_port=port_b,
            proxy_for_host_port=0, proxy_for_guest_port=0,
            delay_ms=1.0, jitter_ms=0.0, loss_pct=0.0, corr_pct=0.0,
        )
        proxy.start()
        try:
            tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            for i in range(10):
                tx.sendto(f"pkt-{i}".encode("ascii"), ("127.0.0.1", proxy.proxy_for_host_port))
            got = [rx_b.recvfrom(64)[0] for _ in range(10)]
            self.assertEqual(len(got), 10)
            tx.close()
        finally:
            st = proxy.stop()
            rx_a.close()
            rx_b.close()
        self.assertEqual(st["packets"], 10)
        self.assertEqual(st["packets_dropped"], 0)

        proxy_loss = bench_suite._UdpImpairmentProxy(
            host_port=port_a, guest_port=port_b,
            proxy_for_host_port=0, proxy_for_guest_port=0,
            delay_ms=0.0, jitter_ms=0.0, loss_pct=50.0, corr_pct=0.0, seed=42,
        )
        dropped = sum(1 for _ in range(200) if proxy_loss._should_drop())
        proxy_loss._s_h2g.close()
        proxy_loss._s_g2h.close()
        self.assertTrue(70 <= dropped <= 130, f"unexpected 50% drop count: {dropped}")

        rx_ctrl = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        rx_ctrl.bind(("127.0.0.1", 0))
        rx_ctrl.settimeout(1.0)
        proxy_ctrl = bench_suite._UdpImpairmentProxy(
            host_port=port_a, guest_port=rx_ctrl.getsockname()[1],
            proxy_for_host_port=0, proxy_for_guest_port=0,
            delay_ms=0.0, jitter_ms=0.0, loss_pct=100.0, corr_pct=0.0,
        )
        proxy_ctrl.start()
        try:
            tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            tx.sendto(b"\x00ctrl", ("127.0.0.1", proxy_ctrl.proxy_for_host_port))
            tx.sendto(b"\x01pkt", ("127.0.0.1", proxy_ctrl.proxy_for_host_port))
            self.assertEqual(rx_ctrl.recvfrom(64)[0], b"\x00ctrl")
            tx.close()
        finally:
            st_ctrl = proxy_ctrl.stop()
            rx_ctrl.close()
        self.assertEqual(st_ctrl["packets_forwarded"], 1)
        self.assertEqual(st_ctrl["packets_dropped"], 1)

        # Sending to an unbound port must not crash _rx_loop via Windows ICMP ConnectionResetError.
        unbound = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        unbound.bind(("127.0.0.1", 0))
        unbound_port = unbound.getsockname()[1]
        unbound.close()
        rx_ok = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        rx_ok.bind(("127.0.0.1", 0))
        rx_ok.settimeout(1.0)
        proxy_res = bench_suite._UdpImpairmentProxy(
            host_port=rx_ok.getsockname()[1], guest_port=unbound_port,
            proxy_for_host_port=0, proxy_for_guest_port=0,
            delay_ms=0.0, jitter_ms=0.0, loss_pct=0.0, corr_pct=0.0,
        )
        proxy_res.start()
        try:
            tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            tx.sendto(b"\x00hello-unbound", ("127.0.0.1", proxy_res.proxy_for_host_port))
            import time
            time.sleep(0.05)
            tx.sendto(b"\x00still-alive", ("127.0.0.1", proxy_res.proxy_for_guest_port))
            self.assertEqual(rx_ok.recvfrom(64)[0], b"\x00still-alive")
            tx.close()
        finally:
            proxy_res.stop()
            rx_ok.close()

    def test_macos_helpers_and_summarizer(self) -> None:
        from benchmarks import bench_suite, stats

        self.assertEqual(bench_suite._macos_key_code("KEY_SPACE"), 0x31)
        self.assertEqual(bench_suite._macos_key_code("KEY_J"), 0x26)
        with self.assertRaises(ValueError):
            bench_suite._macos_key_code("KEY_NONEXISTENT")

        r_xc = stats.build_run_record(
            run_id="xc_r1", client="official_flags", client_label="Official macOS (-setfps 240)",
            scene="menu", run_index=1, launch_flags=["-setfps", "240"], host={"os": "Darwin"},
            config={"fps_cap": 240, "vsync": False},
            metrics={
                "xctrace": {
                    "avg_fps": 239.4, "one_percent_low_fps": 140.0, "point_one_percent_low_fps": 95.0,
                    "frametime_avg_ms": 4.18, "frametime_p95_ms": 5.5, "frametime_p99_ms": 6.8,
                },
                "proc_rss_avg_mb": 1400.0, "proc_cpu_avg_pct": 8.0,
            },
        )
        r_kbd = stats.build_run_record(
            run_id="mac_k", client="dopaminebh", client_label="DopamineBH Native (metal)",
            scene="input_keyboard", run_index=1, launch_flags=[], host={"os": "Darwin"},
            config={"fps_cap": 240, "vsync": False},
            metrics={"device_type": "keyboard", "valid_trials": 40, "total_trials": 40,
                     "median_ms": 18.2, "mean_ms": 18.5, "p95_ms": 24.0, "max_ms": 26.5, "stddev_ms": 2.4},
        )
        r_pad = stats.build_run_record(
            run_id="mac_p", client="dopaminebh", client_label="DopamineBH Native (metal)",
            scene="input_controller", run_index=1, launch_flags=[], host={"os": "Darwin"},
            config={"fps_cap": 240, "vsync": False},
            metrics={"device_type": "iohid", "valid_trials": 38, "total_trials": 40,
                     "median_ms": 19.1, "mean_ms": 19.4, "p95_ms": 25.2, "max_ms": 28.0, "stddev_ms": 2.7},
        )
        md = stats.summarize_runs([r_xc, r_kbd, r_pad])
        self.assertIn("239.4", md)
        self.assertIn("Keyboard (CGEvent)", md)
        self.assertIn("Wired USB Controller (IOHID)", md)
        self.assertIn("OS Injection to Screen Capture", md)

        if sys.platform == "darwin":
            host = bench_suite.collect_host_info()
            self.assertEqual(host["compositor"], "Quartz")
            self.assertTrue(host.get("cpu_model"))
            self.assertGreater((host.get("monitor") or {}).get("refresh_hz", 0), 0)


class TestTrainingSettingsPersistence(unittest.TestCase):
    def test_training_settings_persistence_and_online_isolation_in_haxe(self) -> None:
        haxe_bin = ROOT / ".tools" / "haxe" / ("haxe.exe" if sys.platform == "win32" else "haxe")
        if not haxe_bin.exists():
            self.skipTest("portable haxe not installed")

        sys.path.insert(0, str(ROOT / "engine" / "tools"))
        import nc_layer  # type: ignore

        stm_patches = [new for rel, _old, new in nc_layer.GAME_PATCHES if rel == "ScreenTrainingMenu.hx"]
        self.assertTrue(any("Hooks.trainingStarting.fire1(this)" in p for p in stm_patches))
        self.assertTrue(any("Hooks.trainingRowChanged.fire2(this,param1)" in p for p in stm_patches))

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            storage_dir = d / "storage"
            storage_dir.mkdir(parents=True, exist_ok=True)
            stubs = {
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
                "TestTrainingSettingsMain.hx": """
import bh.platform.DummyDrift;
import bh.platform.DummyRecovery;
import bh.platform.Hooks;
import bh.platform.ModSettings;
import bh.platform.OnlineTraining;
import bh.platform.Platform;
import bh.platform.TrainingSettings;
import bh.platform.net.P2PSession;
import bh.platform.net.TrainingSync;

class FakeScreen {
    public var var_12992:Bool = false;
    public var var_8694:Bool = false;
    public var var_15222:Bool = false;
    public var var_863:Bool = false;
    public var var_15724:Bool = false;
    public var var_904:Bool = false;
    public var var_2848:Bool = true;
    public var var_1685:UInt = 0;
    public var var_13060:UInt = 0;
    public var var_1079:UInt = 0;
    public var var_12820:UInt = 0;
    public var var_10648:UInt = 0;
    public var var_3068:Int = 0;
    public var var_2845:Bool = false;
    public var var_8162:Bool = false;
    public var var_11971:Bool = false;
    public var spawnRefreshCalls:Int = 0;
    public var owner:Dynamic;

    public function new() {
        var self = this;
        owner = {mItemManager: {method_2267: function():Void self.spawnRefreshCalls++}};
    }
    public function method_2973(_r:Dynamic, _d:Int):Bool return true;
    public function method_602(_r:Dynamic):Void {}
    public function method_7868():Void {}
    public function method_2229():Void {}
    public function method_5041():Void {}
    public function method_1050():Void {}
    public function method_3680():Void {}
    public function UpdateValuesFromExternalSource(_r:Dynamic):Void {}
    public function method_7548(_r:Dynamic):Void {}
    public function ForceUpdate():Void {}
    public function Refresh():Void {}
}

class TestTrainingSettingsMain {
    static function assertEq(a:Dynamic, b:Dynamic, msg:String):Void {
        if (a != b) throw msg + ": expected " + Std.string(b) + ", got " + Std.string(a);
    }

    static function row(tag:String, index:Int):Dynamic {
        return {var_5222: {tag: tag, index: index}};
    }

    static function main():Void {
        var mode = Sys.getEnv("DOPAMINE_TEST_MODE");
        TrainingSettings.init();
        var s = new FakeScreen();

        if (mode == "missing") {
            assertEq(OnlineTraining.teamDamage, true, "default teamDamage is true when file missing");
            Hooks.trainingStarting.fire1(s);
            assertEq(s.var_12992, false, "ShowDamage stays default");
            assertEq(s.var_2848, true, "ItemsToggle stays default");
            assertEq(s.var_1685, 0, "Bot_Difficulty stays default");
            assertEq(s.var_8162, false, "PositionReset stays false");
        } else if (mode == "write") {
            s.var_12992 = true;
            Hooks.trainingRowChanged.fire2(s, row("Player_ShowDamage", 6));
            s.var_8694 = true;
            Hooks.trainingRowChanged.fire2(s, row("Player_ShowImpulse", 7));
            s.var_15222 = true;
            Hooks.trainingRowChanged.fire2(s, row("Player_ShowStun", 8));
            s.var_863 = true;
            Hooks.trainingRowChanged.fire2(s, row("Player_ShowHitboxes", 9));
            s.var_15724 = true;
            Hooks.trainingRowChanged.fire2(s, row("Player_ShowHurtBoxes", 10));
            s.var_904 = true;
            Hooks.trainingRowChanged.fire2(s, row("Player_ShowSpawnPoints", 11));
            s.var_2848 = false;
            Hooks.trainingRowChanged.fire2(s, row("Player_ItemsToggle", 12));
            s.var_1685 = 7;
            s.var_13060 = 4;
            Hooks.trainingRowChanged.fire2(s, row("Bot_Difficulty", 18));
            Hooks.trainingRowChanged.fire2(s, row("Bot_Constraint", 19));
            s.var_1079 = 5;
            Hooks.trainingRowChanged.fire2(s, row("Bot_ReactionDodge", 20));
            s.var_12820 = 3;
            Hooks.trainingRowChanged.fire2(s, row("Bot_ReactionJump", 21));
            s.var_10648 = 6;
            Hooks.trainingRowChanged.fire2(s, row("Bot_ReactionAttack", 22));
            s.var_3068 = 140;
            Hooks.trainingRowChanged.fire2(s, row("Bot_SetDamage", 23));
            s.var_2845 = true;
            Hooks.trainingRowChanged.fire2(s, row("Bot_HealthResetToggle", 24));
            s.var_11971 = true;
            Hooks.trainingRowChanged.fire2(s, row("Bot_ResetMode", 26));

            // Excluded rows must never be persisted
            s.var_8162 = true;
            Hooks.trainingRowChanged.fire2(s, row("Bot_PositionResetToggle", 25));
            Hooks.trainingRowChanged.fire2(s, row("Bot_ControlBot", 13));
            Hooks.trainingRowChanged.fire2(s, row("Player_SpawnWeapon", 4));
            Hooks.trainingRowChanged.fire2(s, row("Player_GameModeType", 0));

            TrainingSync.setTeamDamage(false);
            DummyDrift.mode = 3;
            DummyRecovery.mode = 2;
        } else if (mode == "reload") {
            assertEq(OnlineTraining.teamDamage, false, "teamDamage persisted across restart");
            Hooks.trainingStarting.fire1(s);
            assertEq(s.var_12992, true, "Player_ShowDamage restored");
            assertEq(s.var_8694, true, "Player_ShowImpulse restored");
            assertEq(s.var_15222, true, "Player_ShowStun restored");
            assertEq(s.var_863, true, "Player_ShowHitboxes restored");
            assertEq(s.var_15724, true, "Player_ShowHurtBoxes restored");
            assertEq(s.var_904, true, "Player_ShowSpawnPoints restored");
            assertEq(s.spawnRefreshCalls, 1, "ShowSpawnPoints triggers ItemManager refresh");
            assertEq(s.var_2848, false, "Player_ItemsToggle restored");
            assertEq(s.var_1685, 7, "Bot_Difficulty restored");
            assertEq(s.var_13060, 4, "Bot_Constraint restored");
            assertEq(s.var_1079, 5, "Bot_ReactionDodge restored");
            assertEq(s.var_12820, 3, "Bot_ReactionJump restored");
            assertEq(s.var_10648, 6, "Bot_ReactionAttack restored");
            assertEq(s.var_3068, 140, "Bot_SetDamage restored");
            assertEq(s.var_2845, true, "Bot_HealthResetToggle restored");
            assertEq(s.var_11971, true, "Bot_ResetMode restored");
            assertEq(s.var_8162, false, "Bot_PositionResetToggle excluded from persistence");
            assertEq(DummyDrift.mode, 3, "DummyDrift persisted");
            assertEq(DummyRecovery.mode, 2, "DummyRecovery persisted");

            // Guest receiving Host's settings online must NOT overwrite Guest's saved file
            var guestCore:Dynamic = {mGameSettings: {mFlags: (0 : UInt)}};
            ScreenManager.owner = guestCore;
            ScreenManager.screenTrainingMenu = s;
            OnlineTraining.active = true;
            OnlineTraining.localSlot = 1;
            TrainingSync.init();
            // Simulate Guest receiving Host CMD_TEAM_DAMAGE(1), CMD_DRIFT(6), CMD_RECOVERY(4), CMD_SETTING(Bot_SetDamage=0)
            (P2PSession.onSimCommand)(10, 0, 1, TrainingSync.CMD_TEAM_DAMAGE, 1, 0, false);
            (P2PSession.onSimCommand)(10, 0, 2, TrainingSync.CMD_DRIFT, 6, 0, false);
            (P2PSession.onSimCommand)(10, 0, 3, TrainingSync.CMD_RECOVERY, 4, 0, false);
            assertEq(OnlineTraining.teamDamage, true, "Guest live teamDamage reflects Host");
            assertEq(DummyDrift.mode, 6, "Guest live DummyDrift reflects Host");
            assertEq(DummyRecovery.mode, 4, "Guest live DummyRecovery reflects Host");
            // Local change while OnlineTraining.active (e.g. from applied sync) must not write vanilla
            s.var_3068 = 0;
            Hooks.trainingRowChanged.fire2(s, row("Bot_SetDamage", 23));
        } else if (mode == "verify_guest_untouched") {
            assertEq(OnlineTraining.teamDamage, false, "Guest teamDamage on disk stayed false");
            assertEq(DummyDrift.mode, 3, "Guest DummyDrift on disk stayed 3");
            assertEq(DummyRecovery.mode, 2, "Guest DummyRecovery on disk stayed 2");
            Hooks.trainingStarting.fire1(s);
            assertEq(s.var_3068, 140, "Guest Bot_SetDamage on disk stayed 140");
        } else if (mode == "corrupt") {
            assertEq(OnlineTraining.teamDamage, true, "corrupt JSON falls back to teamDamage=true");
            Hooks.trainingStarting.fire1(s);
            assertEq(s.var_12992, false, "corrupt JSON leaves defaults");
            var sawLog = false;
            for (l in Platform.logs) if (l.indexOf("mod settings unreadable") >= 0) sawLog = true;
            assertEq(sawLog, true, "corrupt JSON logs error");
        } else if (mode == "unknown_and_oob") {
            assertEq(OnlineTraining.teamDamage, true, "invalid teamDamage bool ignored -> true");
            Hooks.trainingStarting.fire1(s);
            assertEq(s.var_12992, false, "out-of-range bool 99 ignored");
            assertEq(s.var_1685, 0, "negative Bot_Difficulty ignored");
            assertEq(s.var_13060, 0, "out-of-range Bot_Constraint ignored");
            assertEq(s.var_3068, 0, "out-of-range Bot_SetDamage 900 ignored");
            assertEq(s.var_12820, 0, "wrong-type Bot_ReactionJump ignored");
            assertEq(s.var_11971, true, "valid bool Bot_ResetMode=true applied");
            // Saving a change preserves unknown keys
            s.var_12992 = true;
            Hooks.trainingRowChanged.fire2(s, row("Player_ShowDamage", 6));
            var saved:Dynamic = ModSettings.value("training");
            assertEq(Reflect.field(saved.vanilla, "Unknown_Future_Row"), 42, "unknown key preserved");
        }
    }
}
""",
            }
            for rel, code in stubs.items():
                p = d / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(code, encoding="utf-8")

            def run_mode(mode: str) -> None:
                res = subprocess.run(
                    [
                        str(haxe_bin),
                        "-cp", str(ROOT / "engine" / "official" / "runtime"),
                        "-cp", str(d),
                        "--macro", "allowPackage('flash')",
                        "--main", "TestTrainingSettingsMain",
                        "--interp",
                    ],
                    capture_output=True,
                    text=True,
                    env={**os.environ, "HAXE_STD_PATH": str(haxe_bin.parent / "std"), "DOPAMINE_TEST_MODE": mode},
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
