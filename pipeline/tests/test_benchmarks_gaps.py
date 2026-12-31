"""Targeted unit tests closing coverage gaps in benchmarks/stats.py and benchmarks/bench_suite.py."""
from __future__ import annotations

import argparse
import ctypes
import io
import json
import os
import signal
import struct
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from benchmarks import bench_suite, stats
from pipeline import paths
from pipeline.tests import _helpers

setUpModule = _helpers.pin_drm_gpus
tearDownModule = _helpers.unpin_drm_gpus


def _make_install_info(root: Path, game_version: str = "11.01.17529") -> paths.InstallInfo:
    return paths.InstallInfo(
        root_dir=root,
        resources_dir=root,
        swf_path=root / "BrawlhallaAir.swf",
        swf_sha256="0" * 64,
        swf_size=100,
        game_version=game_version,
        platform_kind="linux-steam",
        has_steam_air=True,
        has_sound_engine=True,
    )


def _make_fake_numpy() -> types.ModuleType:
    """Minimal pure-Python numpy shim supporting the array ops in bench_suite video/ROI code."""
    np_mod = types.ModuleType("numpy")
    np_mod.uint8 = int
    np_mod.int16 = int
    np_mod.float32 = float
    np_mod.float64 = float

    class _FakeArray:
        def __init__(self, data: Any, shape: tuple[int, ...] | None = None) -> None:
            self._data = data
            if shape is not None:
                self.shape = tuple(shape)
            else:
                self.shape = self._infer_shape(data)

        @staticmethod
        def _infer_shape(obj: Any) -> tuple[int, ...]:
            dims: list[int] = []
            cur = obj
            while isinstance(cur, list):
                dims.append(len(cur))
                cur = cur[0] if cur else None
            return tuple(dims)

        @staticmethod
        def _flatten(obj: Any) -> list[Any]:
            if not isinstance(obj, list):
                return [obj]
            out: list[Any] = []
            for item in obj:
                out.extend(_FakeArray._flatten(item))
            return out

        @staticmethod
        def _reshape_flat(flat: list[Any], shape: tuple[int, ...]) -> Any:
            if len(shape) == 1:
                return flat[: shape[0]]
            stride = 1
            for d in shape[1:]:
                stride *= d
            return [
                _FakeArray._reshape_flat(flat[i * stride : (i + 1) * stride], shape[1:])
                for i in range(shape[0])
            ]

        @staticmethod
        def _map_unary(obj: Any, fn: Any) -> Any:
            if isinstance(obj, list):
                return [_FakeArray._map_unary(x, fn) for x in obj]
            return fn(obj)

        @staticmethod
        def _map_binary(a: Any, b: Any, fn: Any) -> Any:
            if isinstance(a, list) and isinstance(b, list):
                return [_FakeArray._map_binary(x, y, fn) for x, y in zip(a, b)]
            if isinstance(a, list):
                return [_FakeArray._map_binary(x, b, fn) for x in a]
            if isinstance(b, list):
                return [_FakeArray._map_binary(a, y, fn) for y in b]
            return fn(a, b)

        def reshape(self, *shape: Any) -> _FakeArray:
            shp = shape[0] if len(shape) == 1 and isinstance(shape[0], tuple) else shape
            flat = self._flatten(self._data)
            return _FakeArray(self._reshape_flat(flat, tuple(shp)), tuple(shp))

        def astype(self, dtype: Any) -> _FakeArray:
            return _FakeArray(self._map_unary(self._data, dtype), self.shape)

        def __sub__(self, other: Any) -> _FakeArray:
            b = other._data if isinstance(other, _FakeArray) else other
            return _FakeArray(self._map_binary(self._data, b, lambda x, y: x - y), self.shape)

        def __ge__(self, other: Any) -> _FakeArray:
            return _FakeArray(self._map_unary(self._data, lambda x: x >= other), self.shape)

        def __le__(self, other: Any) -> _FakeArray:
            return _FakeArray(self._map_unary(self._data, lambda x: x <= other), self.shape)

        def __and__(self, other: _FakeArray) -> _FakeArray:
            return _FakeArray(self._map_binary(self._data, other._data, lambda x, y: bool(x and y)), self.shape)

        def __ior__(self, other: _FakeArray) -> _FakeArray:
            self._data = self._map_binary(self._data, other._data, lambda x, y: bool(x or y))
            return self

        def any(self) -> bool:
            return any(self._flatten(self._data))

        def tolist(self) -> Any:
            return self._data

        def _slice_recursive(self, obj: Any, idx: tuple[Any, ...]) -> Any:
            if not idx:
                return obj
            head, *tail = idx
            if isinstance(head, _FakeArray):
                return [item for item, keep in zip(obj, head._data) if keep]
            if isinstance(head, slice):
                return [self._slice_recursive(item, tuple(tail)) for item in obj[head]]
            return self._slice_recursive(obj[head], tuple(tail))

        def __getitem__(self, idx: Any) -> Any:
            if isinstance(idx, _FakeArray):
                sel = [item for item, keep in zip(self._data, idx._data) if keep]
                return _FakeArray(sel)
            if not isinstance(idx, tuple):
                idx = (idx,)
            res = self._slice_recursive(self._data, idx)
            if isinstance(res, list):
                return _FakeArray(res)
            return res

        def mean(self, axis: Any = None) -> Any:
            if axis is None:
                flat = self._flatten(self._data)
                return float(sum(flat) / len(flat)) if flat else 0.0
            if axis == 0:
                n = len(self._data)
                if len(self.shape) == 3:
                    h, w = self.shape[1], self.shape[2]
                    out = [
                        [sum(self._data[t][r][c] for t in range(n)) / n for c in range(w)]
                        for r in range(h)
                    ]
                    return _FakeArray(out, (h, w))
                return _FakeArray([sum(row[i] for row in self._data) / n for i in range(self.shape[1])])
            if axis == 2 and len(self.shape) == 3:
                h, w, ch = self.shape
                out = [
                    [sum(self._data[r][c]) / ch for c in range(w)]
                    for r in range(h)
                ]
                return _FakeArray(out, (h, w))
            if axis == (1, 3) and len(self.shape) == 4:
                gy, th, gx, tw = self.shape
                denom = th * tw
                out = [
                    [
                        sum(self._data[r][dy][c][dx] for dy in range(th) for dx in range(tw)) / denom
                        for c in range(gx)
                    ]
                    for r in range(gy)
                ]
                return _FakeArray(out, (gy, gx))
            raise NotImplementedError(f"axis={axis}, shape={self.shape}")

        def max(self, axis: Any = None) -> Any:
            if axis == (1, 2) and len(self.shape) == 3:
                return _FakeArray(
                    [max(self._flatten(frame)) for frame in self._data],
                    (self.shape[0],),
                )
            return max(self._flatten(self._data))

    def _frombuffer(buf: bytes, dtype: Any = int) -> _FakeArray:
        vals = [dtype(b) for b in buf]
        return _FakeArray(vals, (len(vals),))

    def _asarray(seq: Any, dtype: Any = float) -> _FakeArray:
        if isinstance(seq, _FakeArray):
            return seq.astype(dtype)
        vals = _FakeArray._map_unary(list(seq), dtype)
        return _FakeArray(vals)

    def _zeros(shape: Any, dtype: Any = float) -> _FakeArray:
        if isinstance(shape, int):
            return _FakeArray([dtype(0) for _ in range(shape)], (shape,))
        total = 1
        for d in shape:
            total *= d
        return _FakeArray(_FakeArray._reshape_flat([dtype(0)] * total, tuple(shape)), tuple(shape))

    def _stack(arrays: list[_FakeArray], axis: int = 0) -> _FakeArray:
        assert axis == 0
        data = [a._data for a in arrays]
        return _FakeArray(data, (len(arrays),) + arrays[0].shape)

    def _abs(arr: _FakeArray) -> _FakeArray:
        return _FakeArray(_FakeArray._map_unary(arr._data, abs), arr.shape)

    def _argmax(arr: _FakeArray) -> int:
        flat = arr._flatten(arr._data)
        best_i = 0
        best_v = flat[0]
        for i, v in enumerate(flat):
            if v > best_v:
                best_v = v
                best_i = i
        return best_i

    def _unravel_index(idx: int, shape: tuple[int, int]) -> tuple[int, int]:
        return divmod(int(idx), shape[1])

    np_mod.ndarray = _FakeArray
    np_mod.frombuffer = _frombuffer
    np_mod.asarray = _asarray
    np_mod.zeros = _zeros
    np_mod.stack = _stack
    np_mod.abs = _abs
    np_mod.argmax = _argmax
    np_mod.unravel_index = _unravel_index
    return np_mod


class TestStatsGaps(unittest.TestCase):
    """Covers edge cases and missed branches in benchmarks/stats.py."""

    def test_percentile_and_trim_warmup_edge_cases(self) -> None:
        self.assertEqual(stats.percentile_sorted([], 0.95), 0.0)
        self.assertEqual(stats.percentile_sorted([4.2], 0.99), 4.2)
        kept, trimmed = stats._trim_warmup([4.0, 5.0, 6.0], 0.0)
        self.assertEqual(kept, [0, 1, 2])
        self.assertEqual(trimmed, 0)

    def test_csv_parsers_error_and_malformed_rows(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)

            # MangoHud: missing frametime column raises ValueError
            mh_bad = d / "mh_bad.csv"
            mh_bad.write_text("fps,cpu_load\n60,10.0\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                stats.parse_mangohud_csv(mh_bad)

            # MangoHud: short row, bad float, <= 0, NaN, bad optional column
            mh_dirty = d / "mh_dirty.csv"
            mh_dirty.write_text(
                "fps,frametime,cpu_load\n"
                "only_one_col\n"
                "60,not_a_float,10.0\n"
                "60,-1.0,10.0\n"
                "60,nan,10.0\n"
                "240,4.0,bad_load\n"
                "240,4.0,15.0\n",
                encoding="utf-8",
            )
            parsed = stats.parse_mangohud_csv(mh_dirty, warmup_s=0.0)
            self.assertEqual(parsed["frame_count"], 2)
            self.assertAlmostEqual(parsed["mangohud_cpu_load_avg"], 15.0, places=2)

            # Dopamine bench CSV: missing header and invalid rows
            db_bad = d / "db_bad.csv"
            db_bad.write_text("elapsed_ms,other\n10,20\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                stats.parse_dopamine_bench_csv(db_bad)

            db_dirty = d / "db_dirty.csv"
            db_dirty.write_text(
                "elapsed_ms,frametime_ms,game_ms,render_ms\n"
                "bad,4.0,0.5,0.5\n"
                "2000.0,5.0,1.0,1.5\n",
                encoding="utf-8",
            )
            parsed_db = stats.parse_dopamine_bench_csv(db_dirty, warmup_s=0.0)
            self.assertEqual(parsed_db["frame_count"], 1)
            self.assertAlmostEqual(parsed_db["render_ms_avg"], 1.5, places=3)

            # PresentMon CSV: empty, missing column, and FrameTime fallback column
            pm_empty = d / "pm_empty.csv"
            pm_empty.write_text("", encoding="utf-8")
            with self.assertRaises(ValueError):
                stats.parse_presentmon_csv(pm_empty)

            pm_bad = d / "pm_bad.csv"
            pm_bad.write_text("Application,Dropped\nGame.exe,0\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                stats.parse_presentmon_csv(pm_bad)

            pm_ft = d / "pm_ft.csv"
            pm_ft.write_text("Application,FrameTime\nGame.exe,4.0\nGame.exe,5.0\n", encoding="utf-8")
            parsed_pm = stats.parse_presentmon_csv(pm_ft)
            self.assertEqual(parsed_pm["frame_count"], 2)
            self.assertAlmostEqual(parsed_pm["frametime_avg_ms"], 4.5, places=2)

    def test_parse_xctrace_xml(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            xml_path = Path(td) / "trace.xml"
            # Timestamps in ns: 0ms, 10ms, 14ms, 18ms, plus bad text & a 6000ms gap
            xml_path.write_text(
                "<trace-query-result><node><row><start-time>14000000</start-time></row>"
                "<row><start-time>not-an-int</start-time></row>"
                "<row><start-time>0</start-time></row>"
                "<row><start-time>10000000</start-time></row>"
                "<row><start-time>18000000</start-time></row>"
                "<row><start-time>7000000000</start-time></row>"
                "</node></trace-query-result>",
                encoding="utf-8",
            )
            st_dict, kept_ft = stats.parse_xctrace_xml(xml_path, warmup_s=0.010)
            self.assertEqual(st_dict["warmup_trimmed_frames"], 1)
            self.assertEqual(kept_ft, [4.0, 4.0])
            self.assertAlmostEqual(st_dict["avg_fps"], 250.0, places=1)

    def test_parse_input_timing_na_and_detect_latencies_edge_cases(self) -> None:
        line = (
            '2026-12-08 13:11:50 input timing (ms, median/95%/longest): pad "Pad": '
            "0 changes, updates every n/a, to game read n/a (0), to present n/a; "
            "keys: no presses; frames every 4.0/4.2/5.0, present 0.1/0.2/0.3, vsync on\n"
        )
        entries = stats.parse_input_timing_log(line)
        self.assertEqual(len(entries), 1)
        self.assertTrue(entries[0]["vsync"])
        self.assertIsNone(entries[0]["pad_updates_ms"])
        self.assertIsNone(entries[0]["pad_to_present_ms"])

        with self.assertRaises(ValueError):
            stats.detect_input_latencies([1.0, 2.0], [0.1], [1.0])

        # Press before any baseline frames and no response => all dropped (mean_ms None)
        res = stats.detect_input_latencies([500_000.0, 504_000.0], [0.1, 0.1], [100_000.0])
        self.assertEqual(res["valid_trials"], 0)
        self.assertEqual(res["dropped_trials"], 1)
        self.assertIsNone(res["mean_ms"])
        self.assertIsNone(res["stddev_ms"])

    def test_summarize_runs_all_scenes_and_os_device_variants(self) -> None:
        self.assertEqual(stats.summarize_runs([]), "_No benchmark runs found._\n")

        # Replay scene with internal-only fallback (no mangohud/presentmon/xctrace)
        r_replay = stats.build_run_record(
            run_id="rep1", client="dopaminebh", client_label="DopamineBH Native",
            scene="replay", run_index=1, launch_flags=[], host={"os": "Linux"},
            config={},
            metrics={
                "internal": {
                    "avg_fps": 240.0, "one_percent_low_fps": 210.0, "point_one_percent_low_fps": 180.0,
                    "frametime_avg_ms": 4.17, "frametime_p95_ms": 4.30, "frametime_p99_ms": 4.60,
                },
                "match_load_ms": 1150.0,
            },
        )
        # Linux keyboard with internal key_to_present_ms + Windows/Darwin device_type branches
        r_lin_k = stats.build_run_record(
            run_id="lk", client="dopaminebh", client_label="DopamineBH Linux",
            scene="input_keyboard", run_index=1, launch_flags=[], host={"os": "Linux"},
            config={},
            metrics={
                "device_type": "keyboard", "valid_trials": 10, "total_trials": 10,
                "median_ms": 12.5, "mean_ms": 12.6, "p95_ms": 15.0, "max_ms": 16.0, "stddev_ms": 1.1,
                "internal_input_timing": [{"key_to_present_ms": {"p50": 4.2, "p95": 6.8, "max": 9.0}}],
            },
        )
        md_lin = stats.summarize_runs([r_replay, r_lin_k])
        self.assertIn("1v1 Replay Playback", md_lin)
        self.assertIn("OS Injection to KMS Frame Capture", md_lin)
        self.assertIn("Keyboard (uinput)", md_lin)
        self.assertIn("4.2 / 6.8", md_lin)

        # Windows raw "keyboard"/"gamepad" + Darwin raw "gamepad" device mapping
        r_win_k = stats.build_run_record(
            run_id="wk", client="c", client_label="WinK", scene="input_keyboard", run_index=1,
            launch_flags=[], host={"os": "Windows"}, config={},
            metrics={"device_type": "keyboard", "valid_trials": 5, "total_trials": 5, "median_ms": 15.0},
        )
        r_win_g = stats.build_run_record(
            run_id="wg", client="c", client_label="WinG", scene="input_controller", run_index=1,
            launch_flags=[], host={"os": "Windows"}, config={},
            metrics={"device_type": "gamepad", "valid_trials": 5, "total_trials": 5, "median_ms": 16.0},
        )
        r_mac_g = stats.build_run_record(
            run_id="mg", client="c", client_label="MacG", scene="input_controller", run_index=1,
            launch_flags=[], host={"os": "Darwin"}, config={},
            metrics={"device_type": "gamepad", "valid_trials": 5, "total_trials": 5, "median_ms": 17.0},
        )
        md_dev = stats.summarize_runs([r_win_k, r_win_g, r_mac_g])
        self.assertIn("Keyboard (SendInput)", md_dev)
        self.assertIn("Controller (ViGEmBus virtual Xbox 360)", md_dev)
        self.assertIn("Controller (virtual HID)", md_dev)

        # net_loopback records (full + fallback to host_perf / empty capture)
        r_net_full = stats.build_run_record(
            run_id="net1", client="dopaminebh", client_label="P2P", scene="net_loopback", run_index=1,
            launch_flags=[], host={"os": "Linux"}, config={},
            metrics={
                "profile": "loss_2pct",
                "impairment_backend": "proxy",
                "netem_args": "delay 30ms 3ms loss 2%",
                "host_p2p": {"ping_ms": 30, "input_delay_frames": 1, "rollbacks": 2, "deepest_rollback": 1, "waits": 0, "desyncs": 0},
                "guest_p2p": {"ping_ms": 31, "input_delay_frames": 1, "rollbacks": 5, "deepest_rollback": 2, "waits": 1, "desyncs": 0},
                "host_frametime_stats": {"avg_fps": 239.8},
                "host_one_percent_low_fps": 195.2,
                "capture": {"packets": 1200, "observed_loss_pct": 1.95, "inter_packet_jitter_ms": 2.41},
            },
        )
        r_net_min = stats.build_run_record(
            run_id="net2", client="dopaminebh", client_label="P2P", scene="net_loopback", run_index=2,
            launch_flags=[], host={"os": "Linux"}, config={},
            metrics={
                "profile": "baseline",
                "impairment_backend": "none",
                "netem_args": "",
                "host_p2p": {},
                "guest_p2p": {},
                "host_perf": {"fps": 240.0},
                "capture": {},
            },
        )
        md_net = stats.summarize_runs([r_net_full, r_net_min])
        self.assertIn("P2P Rollback Network Under Injected Impairment", md_net)
        self.assertIn("loss_2pct", md_net)
        self.assertIn("5 / 2 / 1", md_net)
        self.assertIn("1200 (1.95%)", md_net)
        self.assertIn("240.0", md_net)


class TestHostInfoAndDesktopHelpers(unittest.TestCase):
    """Covers _win32_* desktop helpers and collect_host_info across Linux, macOS, and Windows."""

    def test_win32_desktop_helpers(self) -> None:
        with mock.patch.object(sys, "platform", "linux"):
            self.assertTrue(bench_suite._win32_is_default_desktop())
            self.assertIsNone(bench_suite._win32_startupinfo())
            bench_suite._win32_attach_input_desktop()

        # Simulate win32 non-default desktop ("Winlogon") vs default desktop ("Default")
        def _make_windll(desk_name: str) -> Any:
            class _U32:
                attached_desk: Any = None

                def GetThreadDesktop(self, tid: int) -> int:
                    return 42

                def GetUserObjectInformationW(self, h: int, idx: int, buf: Any, sz: int, needed: Any) -> int:
                    buf.value = desk_name
                    return 1

                def OpenInputDesktop(self, flags: int, inherit: bool, access: int) -> int:
                    return 99

                def SetThreadDesktop(self, hdesk: int) -> int:
                    self.attached_desk = hdesk
                    return 1

            class _K32:
                def GetCurrentThreadId(self) -> int:
                    return 7

            return types.SimpleNamespace(user32=_U32(), kernel32=_K32())

        with mock.patch.object(sys, "platform", "win32"):
            with mock.patch.object(ctypes, "windll", _make_windll("Default"), create=True):
                self.assertTrue(bench_suite._win32_is_default_desktop())
                self.assertIsNone(bench_suite._win32_startupinfo())

            wd = _make_windll("Winlogon")
            with mock.patch.object(ctypes, "windll", wd, create=True):
                self.assertFalse(bench_suite._win32_is_default_desktop())

                class _FakeSI:
                    lpDesktop = ""

                with mock.patch.object(subprocess, "STARTUPINFO", _FakeSI, create=True):
                    si = bench_suite._win32_startupinfo()
                    self.assertIsNotNone(si)
                    self.assertEqual(si.lpDesktop, r"WinSta0\Default")

                bench_suite._win32_attach_input_desktop()
                self.assertEqual(wd.user32.attached_desk, 99)

            # Exception path returns True safely
            bad_wd = types.SimpleNamespace(
                user32=types.SimpleNamespace(GetThreadDesktop=mock.Mock(side_effect=OSError("boom"))),
                kernel32=types.SimpleNamespace(GetCurrentThreadId=mock.Mock(return_value=1)),
            )
            with mock.patch.object(ctypes, "windll", bad_wd, create=True):
                self.assertTrue(bench_suite._win32_is_default_desktop())

    def test_collect_host_info_linux(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            fake_os_rel = d / "os-release"
            fake_os_rel.write_text('NAME="Arch"\nPRETTY_NAME="Arch Linux"\n', encoding="utf-8")
            fake_cpu = d / "cpuinfo"
            fake_cpu.write_text("processor\t: 0\nmodel name\t: AMD Ryzen 7 7800X3D\n", encoding="utf-8")

            real_path = Path

            def _path_factory(arg: Any) -> Path:
                if str(arg) == "/etc/os-release":
                    return fake_os_rel
                if str(arg) == "/proc/cpuinfo":
                    return fake_cpu
                return real_path(arg)

            def _fake_check_output(cmd: list[str], **kwargs: Any) -> str:
                if cmd == ["lspci"]:
                    return "03:00.0 VGA compatible controller: AMD Radeon RX 6800 XT\n"
                if cmd == ["hyprctl", "monitors", "-j"]:
                    return json.dumps([
                        {"name": "DP-1", "width": 2560, "height": 1440, "refreshRate": 179.996, "scale": 1.0, "focused": True}
                    ])
                raise AssertionError(f"unexpected cmd {cmd}")

            with mock.patch.object(sys, "platform", "linux"), \
                 mock.patch.object(bench_suite, "Path", side_effect=_path_factory), \
                 mock.patch.object(bench_suite.shutil, "which", return_value="/usr/bin/tool"), \
                 mock.patch.object(bench_suite.subprocess, "check_output", side_effect=_fake_check_output), \
                 mock.patch.dict(os.environ, {"HYPRLAND_INSTANCE_SIGNATURE": "sig1", "XDG_CURRENT_DESKTOP": "Hyprland"}):
                info = bench_suite.collect_host_info()
            self.assertEqual(info["os_pretty"], "Arch Linux")
            self.assertEqual(info["cpu_model"], "AMD Ryzen 7 7800X3D")
            self.assertEqual(info["gpu"], "AMD Radeon RX 6800 XT")
            self.assertEqual(info["monitor"]["name"], "DP-1")
            self.assertEqual(info["monitor"]["refresh_hz"], 180.0)

    def test_collect_host_info_darwin(self) -> None:
        class _FakeCG:
            CGMainDisplayID = mock.Mock(return_value=1)
            CGDisplayCopyDisplayMode = mock.Mock(return_value=1234)
            CGDisplayModeGetPixelWidth = mock.Mock(return_value=3024)
            CGDisplayModeGetPixelHeight = mock.Mock(return_value=1964)
            CGDisplayModeGetRefreshRate = mock.Mock(return_value=120.0)
            CGDisplayPixelsWide = mock.Mock(return_value=1512)

        def _fake_out(cmd: list[str], **kwargs: Any) -> str:
            if cmd == ["sw_vers", "-productVersion"]:
                return "15.3\n"
            if cmd == ["sw_vers", "-buildVersion"]:
                return "24D60\n"
            if cmd == ["sysctl", "-n", "machdep.cpu.brand_string"]:
                return "Apple M3 Pro\n"
            raise OSError("unused")

        with mock.patch.object(sys, "platform", "darwin"), \
             mock.patch.object(bench_suite.subprocess, "check_output", side_effect=_fake_out), \
             mock.patch.object(ctypes, "CDLL", return_value=_FakeCG()):
            info = bench_suite.collect_host_info()
        self.assertEqual(info["compositor"], "Quartz")
        self.assertEqual(info["os_pretty"], "macOS 15.3 (24D60)")
        self.assertEqual(info["cpu_model"], "Apple M3 Pro")
        self.assertEqual(info["monitor"]["scale"], 2.0)
        self.assertEqual(info["monitor"]["refresh_hz"], 120.0)

        # Fallback when commands & CoreGraphics fail
        with mock.patch.object(sys, "platform", "darwin"), \
             mock.patch.object(bench_suite.subprocess, "check_output", side_effect=OSError("no cmd")), \
             mock.patch.object(ctypes, "CDLL", side_effect=OSError("no cg")):
            info_fb = bench_suite.collect_host_info()
        self.assertTrue(info_fb["os_pretty"].startswith("macOS "))
        self.assertNotIn("monitor", info_fb)

    def test_collect_host_info_win32(self) -> None:
        fake_winreg = types.ModuleType("winreg")
        fake_winreg.HKEY_LOCAL_MACHINE = 1

        class _FakeKey:
            def __init__(self, subkey: str) -> None:
                self.subkey = subkey

            def __enter__(self) -> _FakeKey:
                return self

            def __exit__(self, *args: Any) -> None:
                return None

        vals = {
            "ProductName": "Windows 10 Pro",
            "CurrentBuild": "26100",
            "DisplayVersion": "24H2",
            "ProcessorNameString": "AMD Ryzen 9 7950X",
        }
        def _open_key(_root: Any, subkey: str) -> _FakeKey:
            return _FakeKey(subkey)

        def _query_val(_k: Any, name: str) -> tuple[str, int]:
            return (vals[name], 1)

        fake_winreg.OpenKey = _open_key
        fake_winreg.QueryValueEx = _query_val

        class _FakeU32:
            def EnumDisplayDevicesW(self, _dev: Any, _idx: int, dd_ptr: Any, _flags: int) -> int:
                dd = dd_ptr._obj
                dd.DeviceName = r"\\.\DISPLAY1"
                dd.DeviceString = "NVIDIA GeForce RTX 4090"
                return 1

            def EnumDisplaySettingsW(self, _dev: Any, _mode: int, buf: Any) -> int:
                struct.pack_into("IIII", buf, 172, 2560, 1440, 0, 240)
                return 1

            def GetDpiForSystem(self) -> int:
                return 144

        with mock.patch.object(sys, "platform", "win32"), \
             mock.patch.dict(sys.modules, {"winreg": fake_winreg}), \
             mock.patch.object(ctypes, "windll", types.SimpleNamespace(user32=_FakeU32()), create=True):
            info = bench_suite.collect_host_info()
        self.assertEqual(info["compositor"], "DWM")
        self.assertEqual(info["os_pretty"], "Windows 11 Pro 24H2 (Build 26100)")
        self.assertEqual(info["cpu_model"], "AMD Ryzen 9 7950X")
        self.assertEqual(info["gpu"], "NVIDIA GeForce RTX 4090")
        self.assertEqual(info["monitor"]["refresh_hz"], 240.0)
        self.assertEqual(info["monitor"]["scale"], 1.5)


class TestProcessTreeSamplerGaps(unittest.TestCase):
    """Covers ProcessTreeSampler on Linux fake procfs, Windows (psutil + ctypes), and Darwin."""

    def test_linux_proc_tree_and_cpu_delta(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            proc_root = Path(td) / "proc"
            for pid, ppid, comm, cmd, rss_kb, utime, stime in (
                (1000, 1, "parent", b"parent\x00", 10240, 100, 20),
                (1001, 1000, "child", b"brawlhalla\x00", 20480, 50, 10),
                (1002, 1, "brawlhalla_ext", b"brawlhalla --flag\x00", 5120, 10, 5),
            ):
                pdir = proc_root / str(pid)
                pdir.mkdir(parents=True)
                # fields after ") ": state ppid pgrp session tty tpgid flags minflt cminflt majflt cmajflt utime stime
                stat_tail = f"S {ppid} 1 1 0 0 0 0 0 0 0 {utime} {stime} 0 0"
                (pdir / "stat").write_text(f"{pid} ({comm}) {stat_tail}\n", encoding="utf-8")
                (pdir / "cmdline").write_bytes(cmd)
                (pdir / "status").write_text(f"Name:\t{comm}\nVmRSS:\t{rss_kb} kB\n", encoding="utf-8")
            (proc_root / "not_a_pid").mkdir()

            real_path = Path

            def _path_factory(arg: Any) -> Path:
                s = str(arg)
                if s == "/proc":
                    return proc_root
                if s.startswith("/proc/"):
                    return proc_root / s[len("/proc/") :]
                return real_path(arg)

            sampler = bench_suite.ProcessTreeSampler(root_pid=1000, match_names=("brawlhalla",), interval_s=0.01)
            sampler._clk_tck = 100.0
            sampler._cpu_count = 4.0

            mono_vals = iter([10.0, 11.0])
            with mock.patch.object(bench_suite, "Path", side_effect=_path_factory), \
                 mock.patch.object(bench_suite.time, "monotonic", side_effect=lambda: next(mono_vals)):
                sampler._sample_once()
                # Advance CPU ticks by 40 ticks (0.4s across 4 cores over 1.0s => 10%)
                (proc_root / "1000" / "stat").write_text(
                    "1000 (parent) S 1 1 1 0 0 0 0 0 0 0 130 30 0 0\n", encoding="utf-8"
                )
                sampler._sample_once()

            res = sampler.stop()
            self.assertEqual(res["samples"], 2)
            self.assertAlmostEqual(res["proc_rss_avg_mb"], 35.0, places=2)
            self.assertAlmostEqual(res["proc_cpu_avg_pct"], 10.0, places=1)

            # No /proc directory on linux skips starting thread
            with mock.patch.object(sys, "platform", "linux"), \
                 mock.patch.object(bench_suite, "Path", return_value=Path(td) / "missing_proc"):
                s2 = bench_suite.ProcessTreeSampler(root_pid=1)
                s2.start()
                self.assertIsNone(s2._thread)

    def test_win32_sampler_psutil_and_ctypes_fallback(self) -> None:
        # 1) psutil branch
        class _FakeProc:
            def __init__(self, pid: int, name: str, rss: int, cpu_u: float, children: list[_FakeProc] = ()) -> None:
                self.pid = pid
                self._name = name
                self._rss = rss
                self._cpu_u = cpu_u
                self._children = list(children)
                self.info = {"pid": pid, "name": name}

            def is_running(self) -> bool:
                return True

            def children(self, recursive: bool = True) -> list[_FakeProc]:
                return list(self._children)

            def oneshot(self) -> Any:
                return self

            def __enter__(self) -> _FakeProc:
                return self

            def __exit__(self, *args: Any) -> None:
                return None

            def memory_info(self) -> Any:
                return types.SimpleNamespace(rss=self._rss)

            def cpu_times(self) -> Any:
                return types.SimpleNamespace(user=self._cpu_u, system=0.0)

        ch = _FakeProc(201, "child.exe", 10 * 1024 * 1024, 1.0)
        root = _FakeProc(200, "root.exe", 20 * 1024 * 1024, 2.0, [ch])
        extra = _FakeProc(202, "Brawlhalla.exe", 30 * 1024 * 1024, 3.0)

        fake_psutil = types.ModuleType("psutil")
        fake_psutil.NoSuchProcess = type("NoSuchProcess", (Exception,), {})
        fake_psutil.AccessDenied = type("AccessDenied", (Exception,), {})
        fake_psutil.ZombieProcess = type("ZombieProcess", (Exception,), {})
        fake_psutil.Process = mock.Mock(return_value=root)
        fake_psutil.process_iter = mock.Mock(return_value=[extra])

        sampler = bench_suite.ProcessTreeSampler(root_pid=200, match_names=("brawlhalla",))
        sampler._cpu_count = 2.0
        mono = iter([100.0, 101.0])
        with mock.patch.dict(sys.modules, {"psutil": fake_psutil}), \
             mock.patch.object(bench_suite.time, "monotonic", side_effect=lambda: next(mono)):
            sampler._sample_once_win32()
            root._cpu_u = 2.5
            sampler._sample_once_win32()
        res = sampler.stop()
        self.assertAlmostEqual(res["proc_rss_avg_mb"], 60.0, places=2)
        self.assertAlmostEqual(res["proc_cpu_avg_pct"], 25.0, places=1)

        # 2) ctypes fallback when psutil raises ImportError
        entries = [(300, 1, "root.exe"), (301, 300, "brawlhalla.exe")]
        idx_ref = [0]
        tick_ref = [10_000_000]  # 1.0s in 100ns units

        class _FakeK32:
            def CreateToolhelp32Snapshot(self, _flags: int, _pid: int) -> int:
                return 77

            def Process32FirstW(self, _snap: int, pe_ptr: Any) -> int:
                idx_ref[0] = 0
                pid, ppid, exe = entries[0]
                pe_ptr._obj.th32ProcessID = pid
                pe_ptr._obj.th32ParentProcessID = ppid
                pe_ptr._obj.szExeFile = exe
                return 1

            def Process32NextW(self, _snap: int, pe_ptr: Any) -> int:
                idx_ref[0] += 1
                if idx_ref[0] >= len(entries):
                    return 0
                pid, ppid, exe = entries[idx_ref[0]]
                pe_ptr._obj.th32ProcessID = pid
                pe_ptr._obj.th32ParentProcessID = ppid
                pe_ptr._obj.szExeFile = exe
                return 1

            def CloseHandle(self, _h: int) -> int:
                return 1

            def OpenProcess(self, _acc: int, _inh: bool, pid: int) -> int:
                return 500 + pid

            def GetProcessTimes(self, _h: int, _c: Any, _e: Any, fk: Any, fu: Any) -> int:
                fk._obj.dwLowDateTime = tick_ref[0]
                fu._obj.dwLowDateTime = 0
                return 1

        class _FakePsapi:
            def GetProcessMemoryInfo(self, _h: int, pmc_ptr: Any, _cb: int) -> int:
                pmc_ptr._obj.WorkingSetSize = 16 * 1024 * 1024
                return 1

        class _FILETIME(ctypes.Structure):
            _fields_ = [("dwLowDateTime", ctypes.c_uint32), ("dwHighDateTime", ctypes.c_uint32)]

        fake_wintypes = types.SimpleNamespace(
            DWORD=ctypes.c_uint32,
            HANDLE=ctypes.c_void_p,
            FILETIME=_FILETIME,
        )
        sampler2 = bench_suite.ProcessTreeSampler(root_pid=300, match_names=("brawlhalla",))
        sampler2._cpu_count = 2.0
        mono2 = iter([200.0, 201.0])
        with mock.patch.dict(sys.modules, {"psutil": None}), \
             mock.patch.object(ctypes, "wintypes", fake_wintypes, create=True), \
             mock.patch.dict(sys.modules, {"ctypes.wintypes": fake_wintypes}), \
             mock.patch.object(ctypes, "windll", types.SimpleNamespace(kernel32=_FakeK32(), psapi=_FakePsapi()), create=True), \
             mock.patch.object(bench_suite.time, "monotonic", side_effect=lambda: next(mono2)):
            sampler2._sample_once_win32()
            tick_ref[0] = 12_000_000  # +0.2s per pid => +0.4s across 2 pids / 2 cores => 20%
            sampler2._sample_once_win32()
        res2 = sampler2.stop()
        self.assertAlmostEqual(res2["proc_rss_avg_mb"], 32.0, places=2)
        self.assertAlmostEqual(res2["proc_cpu_avg_pct"], 20.0, places=1)

    def test_darwin_sampler_and_run_dispatch(self) -> None:
        cpu_ns = [1_000_000_000]

        class _FakeLibproc:
            def proc_listpids(self, _t: int, _ti: int, buf: Any, _sz: int) -> int:
                buf[0] = 400
                buf[1] = 401
                return 2 * ctypes.sizeof(ctypes.c_int)

            def proc_pidinfo(self, pid: int, _flav: int, _arg: int, bsd_ptr: Any, sz: int) -> int:
                bsd = bsd_ptr._obj
                bsd.pbsi_pid = pid
                bsd.pbsi_ppid = 1 if pid == 400 else 400
                bsd.pbsi_comm = b"Brawlhalla" if pid == 400 else b"worker"
                return sz

            def proc_pidpath(self, pid: int, pbuf: Any, _sz: int) -> int:
                pbuf.value = b"/Applications/Brawlhalla.app"
                return len(pbuf.value)

            def proc_pid_rusage(self, pid: int, _flav: int, ri_ptr: Any) -> int:
                ri = ri_ptr._obj
                ri.ri_resident_size = 50 * 1024 * 1024
                ri.ri_user_time = cpu_ns[0]
                ri.ri_system_time = 0
                return 0

        class _FakeLibc:
            def mach_timebase_info(self, tb_ptr: Any) -> int:
                tb_ptr._obj.numer = 1
                tb_ptr._obj.denom = 1
                return 0

        def _fake_cdll(path: str) -> Any:
            return _FakeLibproc() if "libproc" in path else _FakeLibc()

        sampler = bench_suite.ProcessTreeSampler(root_pid=400, match_names=("brawlhalla",))
        sampler._cpu_count = 2.0
        mono = iter([50.0, 51.0])
        with mock.patch.object(ctypes, "CDLL", side_effect=_fake_cdll), \
             mock.patch.object(bench_suite.time, "monotonic", side_effect=lambda: next(mono)):
            sampler._sample_once_darwin()
            cpu_ns[0] = 1_250_000_000  # +0.25s * 2 pids / 2 cores => 25%
            sampler._sample_once_darwin()
        res = sampler.stop()
        self.assertAlmostEqual(res["proc_rss_avg_mb"], 100.0, places=2)
        self.assertAlmostEqual(res["proc_cpu_avg_pct"], 25.0, places=1)

        # Verify _run dispatches according to sys.platform
        for plat, method_name in (("win32", "_sample_once_win32"), ("darwin", "_sample_once_darwin"), ("linux", "_sample_once")):
            s = bench_suite.ProcessTreeSampler(root_pid=1, interval_s=0.01)

            def _stop_after_one(inst: Any = s) -> None:
                inst._stop_ev.set()

            with mock.patch.object(sys, "platform", plat), \
                 mock.patch.object(s, method_name, side_effect=_stop_after_one) as m_fn:
                s._run()
                self.assertEqual(m_fn.call_count, 1)


class TestMangoHudJsonAndPresentMon(unittest.TestCase):
    """Covers MangoHud config/discovery, JSON writing, and PresentMon helpers/service capture."""

    def test_mangohud_and_json_helpers(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            self.assertIsNone(bench_suite._find_mangohud_csv(d / "missing"))
            mh_dir = d / "mh"
            mh_dir.mkdir()
            self.assertIsNone(bench_suite._find_mangohud_csv(mh_dir))

            (mh_dir / "empty.csv").write_text("", encoding="utf-8")
            (mh_dir / "run1_summary.csv").write_text("summary\n", encoding="utf-8")
            r1 = mh_dir / "run1.csv"
            r1.write_text("frametime\n4.0\n", encoding="utf-8")
            r2 = mh_dir / "run2.csv"
            r2.write_text("frametime\n4.1\n", encoding="utf-8")
            os.utime(r1, (1000, 1000))
            os.utime(r2, (2000, 2000))

            self.assertEqual(bench_suite._find_mangohud_csv(mh_dir), r2)
            self.assertEqual(bench_suite._find_mangohud_csv(mh_dir, require_finished=True), r1)

            cfg = bench_suite._write_mangohud_config(mh_dir, autostart_s=-5, duration_s=0)
            txt = cfg.read_text(encoding="utf-8")
            self.assertIn("autostart_log=0", txt)
            self.assertIn("log_duration=1", txt)
            self.assertIn(f"output_folder={mh_dir}", txt)

            out_j = d / "nested" / "out.json"
            bench_suite._write_json(out_j, {"ok": True})
            self.assertEqual(json.loads(out_j.read_text(encoding="utf-8")), {"ok": True})

    def test_presentmon_finders_wait_and_kill_win32(self) -> None:
        with mock.patch.object(Path, "is_file", return_value=False):
            self.assertIsNone(bench_suite._find_presentmon_dll())
        with mock.patch.object(Path, "is_file", return_value=True):
            self.assertIsNotNone(bench_suite._find_presentmon_dll())

        with mock.patch.object(bench_suite.shutil, "which", return_value="/bin/PresentMon"):
            self.assertEqual(bench_suite._find_presentmon_cli(), Path("/bin/PresentMon"))
        with mock.patch.object(bench_suite.shutil, "which", return_value=None), \
             mock.patch.object(Path, "is_dir", return_value=False):
            self.assertIsNone(bench_suite._find_presentmon_cli())
        with mock.patch.object(bench_suite.shutil, "which", return_value=None), \
             mock.patch.object(Path, "is_dir", return_value=True), \
             mock.patch.object(Path, "glob", return_value=[Path("PresentMon-2.6.exe")]):
            self.assertEqual(bench_suite._find_presentmon_cli(), Path("PresentMon-2.6.exe"))

        # _wait_for_win32_pid: child match, root match, process_iter match, timeout
        class _P:
            def __init__(self, pid: int, name: str, children: list[_P] = ()) -> None:
                self.pid = pid
                self._name = name
                self._children = list(children)
                self.info = {"pid": pid, "name": name}
                self.terminated = False
                self.killed = False

            def is_running(self) -> bool:
                return True

            def name(self) -> str:
                return self._name

            def children(self, recursive: bool = True) -> list[_P]:
                return list(self._children)

            def terminate(self) -> None:
                self.terminated = True

            def kill(self) -> None:
                self.killed = True

        fake_psutil = types.ModuleType("psutil")
        fake_psutil.NoSuchProcess = type("NoSuchProcess", (Exception,), {})
        fake_psutil.AccessDenied = type("AccessDenied", (Exception,), {})
        child_p = _P(501, "Brawlhalla.exe")
        root_p = _P(500, "BrawlhallaEAC.exe", [child_p])
        fake_psutil.Process = mock.Mock(return_value=root_p)
        fake_psutil.process_iter = mock.Mock(return_value=[child_p])
        fake_psutil.wait_procs = mock.Mock(return_value=([], [child_p]))

        with mock.patch.dict(sys.modules, {"psutil": fake_psutil}):
            self.assertEqual(bench_suite._wait_for_win32_pid(500, ("Brawlhalla.exe",), timeout_s=1.0), 501)
            root_p._children = []
            root_p._name = "Brawlhalla.exe"
            self.assertEqual(bench_suite._wait_for_win32_pid(500, ("Brawlhalla.exe",), timeout_s=1.0), 500)
            self.assertEqual(bench_suite._wait_for_win32_pid(None, ("Brawlhalla.exe",), timeout_s=1.0), 501)

        # Timeout returns root_pid
        fake_psutil.process_iter = mock.Mock(return_value=[])
        mono = iter([0.0, 0.1, 2.0])
        with mock.patch.dict(sys.modules, {"psutil": fake_psutil}), \
             mock.patch.object(bench_suite.time, "monotonic", side_effect=lambda: next(mono)), \
             mock.patch.object(bench_suite.time, "sleep"):
            self.assertEqual(bench_suite._wait_for_win32_pid(None, ("Missing.exe",), timeout_s=1.0), None)

        # _kill_win32_processes: non-win32 no-op, win32 psutil, win32 ImportError fallback
        with mock.patch.object(sys, "platform", "linux"):
            bench_suite._kill_win32_processes(None, ("Brawlhalla.exe",))

        fake_proc = mock.Mock(pid=500)
        fake_proc.poll.return_value = None
        fake_psutil.process_iter = mock.Mock(return_value=[child_p])
        with mock.patch.object(sys, "platform", "win32"), \
             mock.patch.dict(sys.modules, {"psutil": fake_psutil}):
            bench_suite._kill_win32_processes(fake_proc, ("Brawlhalla.exe",))
        self.assertTrue(root_p.terminated)
        self.assertTrue(child_p.killed)

        with mock.patch.object(sys, "platform", "win32"), \
             mock.patch.dict(sys.modules, {"psutil": None}), \
             mock.patch.object(bench_suite.subprocess, "run") as m_run:
            bench_suite._kill_win32_processes(fake_proc, ("Brawlhalla.exe",))
        self.assertEqual(m_run.call_count, 2)

    def test_presentmon_service_capture_lifecycle_and_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            csv_path = Path(td) / "pm.csv"

            with mock.patch.object(bench_suite, "_find_presentmon_dll", return_value=None):
                with self.assertRaises(FileNotFoundError):
                    bench_suite._PresentMonServiceCapture(123, "App.exe", csv_path)

            # Build fake PresentMon DLL producing 2 binary frame blobs
            blob_size = 32  # offsets: t=0(8B), bp=8(8B), ft=16(8B), dr=24(1B), pm=28(4B)
            consumed = [False]

            class _FakePmDll:
                def __init__(self, fail_step: str = "") -> None:
                    self.fail_step = fail_step
                    self.closed = False
                    self.freed = False
                    self.stopped = False

                def pmOpenSession(self, sess_ref: Any) -> int:
                    if self.fail_step == "open":
                        return 1
                    sess_ref._obj.value = 111
                    return 0

                def pmRegisterFrameQuery(self, _sess: Any, q_ref: Any, elems: Any, _n: int, bsz_ref: Any) -> int:
                    if self.fail_step == "register":
                        return 2
                    q_ref._obj.value = 222
                    offsets = (0, 8, 16, 24, 28)
                    for elem, off in zip(elems, offsets):
                        elem.dataOffset = off
                    bsz_ref._obj.value = blob_size
                    return 0

                def pmStartTrackingProcess(self, _sess: Any, _pid: Any) -> int:
                    return 3 if self.fail_step == "track" else 0

                def pmConsumeFrames(self, _q: Any, _pid: Any, buf: Any, n_ref: Any) -> int:
                    if consumed[0]:
                        n_ref._obj.value = 0
                        return 0
                    consumed[0] = True
                    f1 = struct.pack("<dddBxxxI", 1.0, 4.16, 2.5, 0, 1)
                    f2 = struct.pack("<dddBxxxI", 1.00416, 4.17, 2.6, 1, 2)
                    payload = f1 + f2
                    for i, b in enumerate(payload):
                        buf[i] = b
                    n_ref._obj.value = 2
                    return 0

                def pmFlushFrames(self, _sess: Any, _pid: Any) -> int:
                    return 0

                def pmStopTrackingProcess(self, _sess: Any, _pid: Any) -> int:
                    self.stopped = True
                    return 0

                def pmFreeFrameQuery(self, _q: Any) -> int:
                    self.freed = True
                    return 0

                def pmCloseSession(self, _sess: Any) -> int:
                    self.closed = True
                    return 0

            with mock.patch.object(bench_suite, "_find_presentmon_dll", return_value=Path("/fake/pm.dll")):
                for fail_step in ("open", "register", "track"):
                    dll = _FakePmDll(fail_step=fail_step)
                    with mock.patch.object(ctypes, "CDLL", return_value=dll):
                        cap = bench_suite._PresentMonServiceCapture(123, "App.exe", csv_path)
                        with self.assertRaises(RuntimeError):
                            cap.start()

                dll_ok = _FakePmDll()
                with mock.patch.object(ctypes, "CDLL", return_value=dll_ok):
                    cap = bench_suite._PresentMonServiceCapture(123, "App.exe", csv_path)
                    cap.start()
                    # Wait briefly for worker thread to drain the 2 synthetic frames
                    cap._stop_ev.wait(0.05)
                    rows = cap.stop()
                self.assertEqual(rows, 2)
                self.assertTrue(dll_ok.stopped and dll_ok.freed and dll_ok.closed)
                parsed = stats.parse_presentmon_csv(csv_path)
                self.assertEqual(parsed["frame_count"], 2)
                self.assertAlmostEqual(parsed["frametime_min_ms"], 4.16, places=2)


class TestMicroAndDopamineSubcommands(unittest.TestCase):
    """Covers micro and dopamine subcommand runners and error paths."""

    def test_run_micro_bench_and_cmd_micro(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            fake_bin = d / "test_native"
            fake_bin.write_text("", encoding="utf-8")
            json_out = d / "micro.json"

            good_micro = {
                "pacer_120hz": {"p50_us": 12.0, "p95_us": 25.0, "max_us": 50.0},
                "pacer_240hz": {"p50_us": 10.0, "p95_us": 22.0, "max_us": 45.0},
                "udp_ringbuffer": {"skipped": False, "packets_in": 1000, "dropped": 0, "send_to_pop_p50_us": 3.5},
            }

            # Missing binary raises
            with mock.patch.object(bench_suite.dopamine, "_ensure_native_test_binary", return_value=None):
                with self.assertRaises(RuntimeError):
                    bench_suite.run_micro_bench()

            with mock.patch.object(bench_suite.dopamine, "_ensure_native_test_binary", return_value=fake_bin), \
                 mock.patch.object(bench_suite, "collect_host_info", return_value={"os": "Linux"}), \
                 mock.patch.object(bench_suite.subprocess, "check_output", return_value=json.dumps(good_micro)):
                rc = bench_suite.cmd_micro(argparse.Namespace(json=json_out, check=True, max_p50_us=100.0))
                self.assertEqual(rc, 0)
                self.assertTrue(json_out.is_file())

            # Check failures: 120Hz p50, 240Hz p50, UDP drops
            bad_120 = json.loads(json.dumps(good_micro))
            bad_120["pacer_120hz"]["p50_us"] = 300.0
            bad_240 = json.loads(json.dumps(good_micro))
            bad_240["pacer_240hz"]["p50_us"] = 300.0
            bad_udp = json.loads(json.dumps(good_micro))
            bad_udp["udp_ringbuffer"]["dropped"] = 2

            for payload in (bad_120, bad_240, bad_udp):
                with mock.patch.object(bench_suite.dopamine, "_ensure_native_test_binary", return_value=fake_bin), \
                     mock.patch.object(bench_suite, "collect_host_info", return_value={"os": "Linux"}), \
                     mock.patch.object(bench_suite.subprocess, "check_output", return_value=json.dumps(payload)):
                    self.assertEqual(
                        bench_suite.cmd_micro(argparse.Namespace(json=None, check=True, max_p50_us=250.0)),
                        1,
                    )

            # Skipped UDP prints cleanly
            skip_udp = json.loads(json.dumps(good_micro))
            skip_udp["udp_ringbuffer"]["skipped"] = True
            with mock.patch.object(bench_suite.dopamine, "_ensure_native_test_binary", return_value=fake_bin), \
                 mock.patch.object(bench_suite, "collect_host_info", return_value={"os": "Linux"}), \
                 mock.patch.object(bench_suite.subprocess, "check_output", return_value=json.dumps(skip_udp)):
                res = bench_suite.run_micro_bench(check=True)
                self.assertTrue(res["micro"]["udp_ringbuffer"]["skipped"])

    def test_run_dopamine_bench_validation_menu_replay_and_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            client_dir = d / "client"
            client_dir.mkdir()
            plat = bench_suite.platforms.current()
            bin_path = client_dir / plat.client_binary_name
            out_dir = d / "out"
            game_dir = d / "game"
            game_dir.mkdir()
            info = _make_install_info(game_dir)

            def _make_args(**overrides: Any) -> argparse.Namespace:
                base = dict(
                    scene="menu", replay=None, runs=1, duration=5.0, warmup=1.0, fps=240,
                    renderer="opengl", overlay="compact", overlay_pos="top-left", audio_mode="muted",
                    with_mods=False, mangohud=False, presentmon=False, game=game_dir,
                    out=client_dir, out_dir=out_dir, label=None,
                )
                base.update(overrides)
                return argparse.Namespace(**base)

            # Missing binary
            with self.assertRaises(FileNotFoundError):
                bench_suite.run_dopamine_bench(_make_args())

            bin_path.write_text("", encoding="utf-8")

            # Missing install
            with mock.patch.object(bench_suite.paths, "find_installs", return_value=[]):
                with self.assertRaises(FileNotFoundError):
                    bench_suite.run_dopamine_bench(_make_args())

            # Replay scene without --replay or missing file
            with mock.patch.object(bench_suite.paths, "find_installs", return_value=[info]):
                with self.assertRaises(ValueError):
                    bench_suite.run_dopamine_bench(_make_args(scene="replay", replay=None))
                with self.assertRaises(FileNotFoundError):
                    bench_suite.run_dopamine_bench(_make_args(scene="replay", replay=d / "missing.replay"))

            # Happy path: replay + MangoHud + telemetry + boot log
            replay_file = d / "match.replay"
            replay_file.write_bytes(b"replay")

            class _FakeProc:
                pid = 999

                def __init__(self, rc: int = 0, timeout: bool = False) -> None:
                    self._rc = rc
                    self._timeout = timeout
                    self.killed = False

                def wait(self, timeout: float | None = None) -> int:
                    if self._timeout and not self.killed:
                        raise subprocess.TimeoutExpired(["bin"], timeout or 1.0)
                    return self._rc

                def kill(self) -> None:
                    self.killed = True

            def _fake_popen(cmd: list[str], cwd: Any, env: dict[str, str], startupinfo: Any = None) -> _FakeProc:
                Path(env["DOPAMINE_BENCH_CSV"]).write_text(
                    "elapsed_ms,frametime_ms,game_ms,render_ms\n100.0,4.16,0.5,0.6\n104.2,4.17,0.5,0.6\n",
                    encoding="utf-8",
                )
                Path(env["DOPAMINE_BENCH_MARKERS"]).write_text(
                    json.dumps({"startup_to_main_menu_ms": 5000.0, "match_load_ms": 1200.0}),
                    encoding="utf-8",
                )
                storage_dir = Path(env["DOPAMINE_BENCH_MARKERS"]).parent / "dopaminebh_replay_r1_storage"
                (storage_dir / "boot.txt").write_text(
                    "boot: main menu reached at frame 300, 5000 ms\n", encoding="utf-8"
                )
                (storage_dir / "dopamine-telemetry.json").write_text(json.dumps({"frames": 100}), encoding="utf-8")
                if "MANGOHUD_CONFIGFILE" in env:
                    mh_dir = Path(env["MANGOHUD_CONFIGFILE"]).parent
                    (mh_dir / "mh_run.csv").write_text("fps,frametime\n240,4.16\n240,4.17\n", encoding="utf-8")
                return _FakeProc(0)

            fake_sampler = mock.Mock()
            fake_sampler.stop.return_value = {"samples": 3, "proc_rss_avg_mb": 250.0, "proc_cpu_avg_pct": 5.0}

            with mock.patch.object(bench_suite.paths, "find_installs", return_value=[info]), \
                 mock.patch.object(bench_suite, "collect_host_info", return_value={"os": "Linux"}), \
                 mock.patch.object(bench_suite.dopamine, "load_config", return_value=dict(bench_suite.dopamine.DEFAULT_CONFIG)), \
                 mock.patch.object(bench_suite.dopamine, "write_engine_json"), \
                 mock.patch.object(bench_suite.dopamine, "build_launch_env", side_effect=lambda *a, **kw: dict(kw.get("extra_env") or {})), \
                 mock.patch.object(bench_suite.shutil, "which", return_value="/usr/bin/mangohud"), \
                 mock.patch.object(bench_suite.subprocess, "Popen", side_effect=_fake_popen), \
                 mock.patch.object(bench_suite, "ProcessTreeSampler", return_value=fake_sampler):
                rc = bench_suite.cmd_dopamine(_make_args(scene="replay", replay=replay_file, mangohud=True))
            self.assertEqual(rc, 0)
            rec_path = out_dir / "dopaminebh_replay_r1.json"
            self.assertTrue(rec_path.is_file())
            rec = json.loads(rec_path.read_text(encoding="utf-8"))
            self.assertIn("mangohud", rec["metrics"])
            self.assertIn("internal", rec["metrics"])
            self.assertTrue((out_dir / "storage" / "dopamine-telemetry.json").is_file())

            # Windows PresentMon path + missing MangoHud CSV warning
            def _fake_pm_cap(pid: int, name: str, pm_csv: Path) -> Any:
                pm_csv.write_text("Application,MsBetweenPresents\nApp.exe,4.16\nApp.exe,4.17\n", encoding="utf-8")
                m = mock.Mock()
                m.stop.return_value = 2
                return m

            with mock.patch.object(sys, "platform", "win32"), \
                 mock.patch.object(bench_suite, "_win32_startupinfo", return_value=None), \
                 mock.patch.object(bench_suite.paths, "find_installs", return_value=[info]), \
                 mock.patch.object(bench_suite, "collect_host_info", return_value={"os": "Windows"}), \
                 mock.patch.object(bench_suite.dopamine, "load_config", return_value=dict(bench_suite.dopamine.DEFAULT_CONFIG)), \
                 mock.patch.object(bench_suite.dopamine, "write_engine_json"), \
                 mock.patch.object(bench_suite.dopamine, "build_launch_env", side_effect=lambda *a, **kw: dict(kw.get("extra_env") or {})), \
                 mock.patch.object(bench_suite.subprocess, "Popen", return_value=_FakeProc(0)), \
                 mock.patch.object(bench_suite, "ProcessTreeSampler", return_value=fake_sampler), \
                 mock.patch.object(bench_suite, "_PresentMonServiceCapture", side_effect=_fake_pm_cap):
                recs = bench_suite.run_dopamine_bench(_make_args(presentmon=True))
            self.assertIn("presentmon", recs[0]["metrics"])

            # TimeoutExpired -> kills process and raises RuntimeError
            with mock.patch.object(bench_suite.paths, "find_installs", return_value=[info]), \
                 mock.patch.object(bench_suite, "collect_host_info", return_value={"os": "Linux"}), \
                 mock.patch.object(bench_suite.dopamine, "load_config", return_value=dict(bench_suite.dopamine.DEFAULT_CONFIG)), \
                 mock.patch.object(bench_suite.dopamine, "write_engine_json"), \
                 mock.patch.object(bench_suite.dopamine, "build_launch_env", side_effect=lambda *a, **kw: dict(kw.get("extra_env") or {})), \
                 mock.patch.object(bench_suite.subprocess, "Popen", return_value=_FakeProc(timeout=True)), \
                 mock.patch.object(bench_suite, "ProcessTreeSampler", return_value=fake_sampler):
                with self.assertRaises(RuntimeError):
                    bench_suite.run_dopamine_bench(_make_args())


class TestOfficialSubcommandAndHelpers(unittest.TestCase):
    """Covers Steam/Proton helpers and official subcommand across Linux, Windows, and macOS."""

    def test_steam_proton_helpers(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td).resolve()
            steam_root = d / "Steam"
            game_dir = steam_root / "steamapps" / "common" / "Brawlhalla"
            game_dir.mkdir(parents=True)
            self.assertEqual(bench_suite._find_steam_root(game_dir), steam_root)

            # Fallback to platforms.current().steam_roots()
            orphan = d / "orphan"
            orphan.mkdir()
            with mock.patch.object(bench_suite.platforms, "current", return_value=mock.Mock(steam_roots=lambda: [steam_root])):
                self.assertEqual(bench_suite._find_steam_root(orphan), steam_root)
            with mock.patch.object(bench_suite.platforms, "current", return_value=mock.Mock(steam_roots=lambda: [])):
                self.assertIsNone(bench_suite._find_steam_root(orphan))

            # _find_proton_binary via config_info and via steamapps/common
            compat = steam_root / "steamapps" / "compatdata" / "291550"
            compat.mkdir(parents=True)
            proton_dir = steam_root / "steamapps" / "common" / "Proton 9.0"
            (proton_dir / "files" / "bin").mkdir(parents=True)
            proton_bin = proton_dir / "proton"
            proton_bin.write_text("#!/bin/sh\n", encoding="utf-8")
            wineserver = proton_dir / "files" / "bin" / "wineserver"
            wineserver.write_text("#!/bin/sh\n", encoding="utf-8")

            self.assertEqual(bench_suite._find_proton_binary(steam_root, compat), proton_bin)
            (compat / "config_info").write_text(f"{proton_dir / 'files'}\n", encoding="utf-8")
            self.assertEqual(bench_suite._find_proton_binary(steam_root, compat), proton_bin)

            # _kill_proton_prefix handles SIGTERM timeout -> SIGKILL + wineserver -k/-w
            fake_proc = mock.Mock(pid=777)
            fake_proc.poll.return_value = None
            fake_proc.wait.side_effect = [subprocess.TimeoutExpired(["p"], 4.0), 0]
            with mock.patch.object(os, "killpg", create=True) as m_killpg, \
                 mock.patch.object(signal, "SIGKILL", getattr(signal, "SIGKILL", 9), create=True), \
                 mock.patch.object(bench_suite.subprocess, "run") as m_run:
                bench_suite._kill_proton_prefix(proton_bin, compat, fake_proc)
            self.assertEqual(m_killpg.call_count, 2)
            self.assertEqual(m_run.call_count, 2)

    def test_cmd_official_linux_proton_and_attach(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            steam_root = d / "Steam"
            game_dir = steam_root / "steamapps" / "common" / "Brawlhalla"
            game_dir.mkdir(parents=True)
            (game_dir / "Brawlhalla.exe").write_text("", encoding="utf-8")
            proton_bin = steam_root / "steamapps" / "common" / "Proton 9" / "proton"
            proton_bin.parent.mkdir(parents=True)
            proton_bin.write_text("", encoding="utf-8")
            out_dir = d / "out"
            info = _make_install_info(game_dir)

            def _make_args(**overrides: Any) -> argparse.Namespace:
                base = dict(
                    profile="flags", scene="menu", launch_mode="proton", proton=None,
                    runs=1, start_run_index=1, duration=5.0, warmup=0.0, autostart_s=1,
                    game=game_dir, out_dir=out_dir, label=None,
                )
                base.update(overrides)
                return argparse.Namespace(**base)

            # Missing install in non-attach mode raises
            with mock.patch.object(bench_suite.paths, "find_installs", return_value=[]):
                with self.assertRaises(FileNotFoundError):
                    bench_suite.cmd_official(_make_args())

            # Linux proton happy path
            fake_sampler = mock.Mock()
            fake_sampler.stop.return_value = {"samples": 2, "proc_rss_avg_mb": 512.0}

            def _fake_popen(cmd: list[str], cwd: Any, env: dict[str, str], start_new_session: bool = True) -> Any:
                mh_dir = Path(env["MANGOHUD_CONFIGFILE"]).parent
                (mh_dir / "game.csv").write_text("fps,frametime\n240,4.16\n240,4.17\n", encoding="utf-8")
                (mh_dir / "game_summary.csv").write_text("ok\n", encoding="utf-8")
                p = mock.Mock(pid=888)
                p.poll.return_value = 0
                return p

            with mock.patch.object(sys, "platform", "linux"), \
                 mock.patch.object(bench_suite.paths, "find_installs", return_value=[info]), \
                 mock.patch.object(bench_suite, "collect_host_info", return_value={"os": "Linux"}), \
                 mock.patch.object(bench_suite, "_kill_proton_prefix"), \
                 mock.patch.object(bench_suite, "ProcessTreeSampler", return_value=fake_sampler), \
                 mock.patch.object(bench_suite.subprocess, "Popen", side_effect=_fake_popen), \
                 mock.patch.object(bench_suite.time, "sleep"):
                rc = bench_suite.cmd_official(_make_args())
            self.assertEqual(rc, 0)
            self.assertTrue((out_dir / "official_flags_menu_r1.json").is_file())

            # Linux attach mode happy path (pre-seeded CSV via side effect on _find_mangohud_csv)
            mh_seed = d / "seed_mh.csv"
            mh_seed.write_text("fps,frametime\n60,16.67\n60,16.67\n", encoding="utf-8")
            with mock.patch.object(sys, "platform", "linux"), \
                 mock.patch.object(bench_suite.paths, "find_installs", return_value=[]), \
                 mock.patch.object(bench_suite, "collect_host_info", return_value={"os": "Linux"}), \
                 mock.patch.object(bench_suite, "ProcessTreeSampler", return_value=fake_sampler), \
                 mock.patch.object(bench_suite, "_find_mangohud_csv", return_value=mh_seed), \
                 mock.patch.object(bench_suite.time, "sleep"):
                rc2 = bench_suite.cmd_official(_make_args(profile="stock", launch_mode="attach"))
            self.assertEqual(rc2, 0)
            self.assertTrue((out_dir / "official_stock_menu_r1.json").is_file())

    def test_cmd_official_windows_native_and_attach(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            game_dir = d / "game"
            game_dir.mkdir()
            (game_dir / "Brawlhalla.exe").write_text("", encoding="utf-8")
            out_dir = d / "out"
            info = _make_install_info(game_dir)

            def _make_args(**overrides: Any) -> argparse.Namespace:
                base = dict(
                    profile="flags", scene="menu", launch_mode="native", proton=None,
                    runs=1, start_run_index=1, duration=2.0, warmup=0.0, autostart_s=0,
                    game=game_dir, out_dir=out_dir, label=None,
                )
                base.update(overrides)
                return argparse.Namespace(**base)

            def _fake_pm(pid: int, name: str, pm_csv: Path) -> Any:
                pm_csv.write_text("Application,MsBetweenPresents\nBrawlhalla.exe,4.16\nBrawlhalla.exe,4.17\n", encoding="utf-8")
                m = mock.Mock()
                m.stop.return_value = 2
                return m

            fake_sampler = mock.Mock()
            fake_sampler.stop.return_value = {"samples": 2, "proc_rss_avg_mb": 400.0}

            with mock.patch.object(sys, "platform", "win32"), \
                 mock.patch.object(bench_suite, "_win32_startupinfo", return_value=None), \
                 mock.patch.object(bench_suite.paths, "find_installs", return_value=[info]), \
                 mock.patch.object(bench_suite, "collect_host_info", return_value={"os": "Windows"}), \
                 mock.patch.object(bench_suite, "_kill_win32_processes"), \
                 mock.patch.object(bench_suite, "_wait_for_win32_pid", return_value=321), \
                 mock.patch.object(bench_suite, "ProcessTreeSampler", return_value=fake_sampler), \
                 mock.patch.object(bench_suite, "_PresentMonServiceCapture", side_effect=_fake_pm), \
                 mock.patch.object(bench_suite.subprocess, "Popen", return_value=mock.Mock(pid=320)), \
                 mock.patch.object(bench_suite.time, "sleep"):
                self.assertEqual(bench_suite.cmd_official(_make_args()), 0)
                self.assertEqual(bench_suite.cmd_official(_make_args(launch_mode="attach", profile="stock")), 0)

            self.assertTrue((out_dir / "official_flags_menu_r1.json").is_file())
            self.assertTrue((out_dir / "official_stock_menu_r1.json").is_file())

            # Attach timeout raises TimeoutError
            with mock.patch.object(sys, "platform", "win32"), \
                 mock.patch.object(bench_suite.paths, "find_installs", return_value=[]), \
                 mock.patch.object(bench_suite, "collect_host_info", return_value={"os": "Windows"}), \
                 mock.patch.object(bench_suite, "_wait_for_win32_pid", return_value=None):
                with self.assertRaises(TimeoutError):
                    bench_suite.cmd_official(_make_args(launch_mode="attach"))

    def test_cmd_official_macos_native_and_attach(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            game_dir = d / "game"
            exe = game_dir / "Brawlhalla.app" / "Contents" / "MacOS" / "Brawlhalla"
            exe.parent.mkdir(parents=True)
            exe.write_text("", encoding="utf-8")
            out_dir = d / "out"
            info = _make_install_info(game_dir)

            def _make_args(**overrides: Any) -> argparse.Namespace:
                base = dict(
                    profile="stock", scene="menu", launch_mode="native", proton=None,
                    runs=1, start_run_index=1, duration=2.0, warmup=0.0, autostart_s=1,
                    game=game_dir, out_dir=out_dir, label=None,
                )
                base.update(overrides)
                return argparse.Namespace(**base)

            def _fake_check_output(cmd: list[str], **kwargs: Any) -> str:
                if cmd[0] == "file":
                    return "Mach-O 64-bit executable x86_64"
                if cmd[0] == "pgrep":
                    return "654\n"
                raise AssertionError(cmd)

            def _fake_run(cmd: list[str], **kwargs: Any) -> Any:
                if cmd[:3] == ["xcrun", "xctrace", "record"]:
                    Path(cmd[cmd.index("--output") + 1]).mkdir(parents=True, exist_ok=True)
                    return mock.Mock(returncode=0)
                if cmd[:3] == ["xcrun", "xctrace", "export"]:
                    xml_out = Path(cmd[cmd.index("--output") + 1])
                    xml_out.write_text(
                        "<r><row><start-time>0</start-time></row>"
                        "<row><start-time>4000000</start-time></row>"
                        "<row><start-time>8000000</start-time></row></r>",
                        encoding="utf-8",
                    )
                    return mock.Mock(returncode=0)
                return mock.Mock(returncode=0)

            fake_sampler = mock.Mock()
            fake_sampler.stop.return_value = {"samples": 2, "proc_rss_avg_mb": 900.0, "proc_cpu_avg_pct": 6.5}
            fake_proc = mock.Mock(pid=650)

            with mock.patch.object(sys, "platform", "darwin"), \
                 mock.patch.object(bench_suite.paths, "find_installs", return_value=[info]), \
                 mock.patch.object(bench_suite, "collect_host_info", return_value={"os": "Darwin"}), \
                 mock.patch.object(bench_suite.shutil, "which", return_value="/usr/bin/xcrun"), \
                 mock.patch.object(bench_suite.subprocess, "check_output", side_effect=_fake_check_output), \
                 mock.patch.object(bench_suite.subprocess, "run", side_effect=_fake_run), \
                 mock.patch.object(bench_suite.subprocess, "Popen", return_value=fake_proc), \
                 mock.patch.object(bench_suite, "ProcessTreeSampler", return_value=fake_sampler), \
                 mock.patch.object(bench_suite.time, "sleep"):
                self.assertEqual(bench_suite.cmd_official(_make_args()), 0)
                self.assertEqual(bench_suite.cmd_official(_make_args(launch_mode="attach", profile="flags")), 0)

            rec = json.loads((out_dir / "official_stock_menu_r1.json").read_text(encoding="utf-8"))
            self.assertEqual(rec["config"]["client_arch"], "x86_64")
            self.assertIn("xctrace", rec["metrics"])
            self.assertAlmostEqual(rec["metrics"]["xctrace"]["avg_fps"], 250.0, places=1)

            # Missing binary raises FileNotFoundError
            with mock.patch.object(sys, "platform", "darwin"):
                with self.assertRaises(FileNotFoundError):
                    bench_suite._run_official_macos(_make_args(), None, [], "official_stock", "lbl", out_dir, out_dir / "raw", {})

            # Export failure & no-xcrun fallback still produce valid JSON without crashing
            with mock.patch.object(sys, "platform", "darwin"), \
                 mock.patch.object(bench_suite.paths, "find_installs", return_value=[info]), \
                 mock.patch.object(bench_suite, "collect_host_info", return_value={"os": "Darwin"}), \
                 mock.patch.object(bench_suite.shutil, "which", return_value=None), \
                 mock.patch.object(bench_suite.subprocess, "check_output", side_effect=_fake_check_output), \
                 mock.patch.object(bench_suite.subprocess, "run", return_value=mock.Mock(returncode=0)), \
                 mock.patch.object(bench_suite.subprocess, "Popen", return_value=fake_proc), \
                 mock.patch.object(bench_suite, "ProcessTreeSampler", return_value=fake_sampler), \
                 mock.patch.object(bench_suite.time, "sleep"):
                self.assertEqual(bench_suite.cmd_official(_make_args(autostart_s=0)), 0)


class TestInputLatencyAndHelpers(unittest.TestCase):
    """Covers monitor resolution, video diffing, uinput/Win32/macOS helpers, and input-latency runners."""

    def test_monitor_gsr_ffprobe_and_key_helpers(self) -> None:
        # _resolve_monitor_and_fps on win32, darwin, hyprland, explicit linux, auto error
        with mock.patch.object(sys, "platform", "win32"), \
             mock.patch.object(bench_suite, "collect_host_info", return_value={"monitor": {"name": "MON1", "width": 2560, "height": 1440, "refresh_hz": 240.0}}):
            self.assertEqual(bench_suite._resolve_monitor_and_fps("auto", 0), ("MON1", 240, 2560, 1440))
        with mock.patch.object(sys, "platform", "darwin"), \
             mock.patch.object(bench_suite, "collect_host_info", return_value={}):
            self.assertEqual(bench_suite._resolve_monitor_and_fps("auto", 0), ("CGDisplay-main", 120, 1920, 1080))

        mons_json = json.dumps([
            {"name": "HDMI-1", "width": 1920, "height": 1080, "refreshRate": 144.0, "focused": False},
            {"name": "DP-1", "width": 2560, "height": 1440, "refreshRate": 180.0, "focused": True},
        ])
        with mock.patch.object(sys, "platform", "linux"), \
             mock.patch.object(bench_suite.shutil, "which", return_value="/usr/bin/hyprctl"), \
             mock.patch.dict(os.environ, {"HYPRLAND_INSTANCE_SIGNATURE": "sig"}), \
             mock.patch.object(bench_suite.subprocess, "check_output", return_value=mons_json):
            self.assertEqual(bench_suite._resolve_monitor_and_fps("auto", 0), ("DP-1", 180, 2560, 1440))
            self.assertEqual(bench_suite._resolve_monitor_and_fps("HDMI-1", 120), ("HDMI-1", 120, 1920, 1080))

        with mock.patch.object(sys, "platform", "linux"), \
             mock.patch.object(bench_suite.shutil, "which", return_value=None):
            self.assertEqual(bench_suite._resolve_monitor_and_fps("DP-2", 0), ("DP-2", 180, 1920, 1080))
            with self.assertRaises(RuntimeError):
                bench_suite._resolve_monitor_and_fps("auto", 0)

        # _read_gsr_first_frame_ts & _extract_frame_pts_us
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            ts_f = d / "a.ts"
            ts_f.write_text("# header\n1000000 2000000\n", encoding="utf-8")
            self.assertEqual(bench_suite._read_gsr_first_frame_ts(ts_f), (1000000.0, 2000000.0))
            ts_bad = d / "bad.ts"
            ts_bad.write_text("not numbers\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                bench_suite._read_gsr_first_frame_ts(ts_bad)

            with mock.patch.object(bench_suite.subprocess, "check_output", return_value="N/A\n1.000\n1.004\n1.008\n"):
                pts = bench_suite._extract_frame_pts_us(d / "v.mkv", 500_000.0)
            self.assertEqual(pts, [500_000.0, 504_000.0, 508_000.0])
            with mock.patch.object(bench_suite.subprocess, "check_output", return_value="N/A\n"):
                with self.assertRaises(RuntimeError):
                    bench_suite._extract_frame_pts_us(d / "v.mkv", 500_000.0)

        # Win32 key/button resolution & SendInput
        self.assertEqual(bench_suite._resolve_win32_vk("KEY_SPACE"), 0x20)
        self.assertEqual(bench_suite._resolve_win32_vk("0x41"), 0x41)
        with self.assertRaises(ValueError):
            bench_suite._resolve_win32_vk("KEY_INVALID")

        fake_vg = types.SimpleNamespace(
            XUSB_BUTTON=types.SimpleNamespace(
                XUSB_GAMEPAD_A=1, XUSB_GAMEPAD_B=2, XUSB_GAMEPAD_X=4, XUSB_GAMEPAD_Y=8
            )
        )
        self.assertEqual(bench_suite._resolve_win32_xusb_button(fake_vg, "BTN_SOUTH"), 1)
        self.assertEqual(bench_suite._resolve_win32_xusb_button(fake_vg, "BTN_WEST"), 4)
        with self.assertRaises(ValueError):
            bench_suite._resolve_win32_xusb_button(fake_vg, "BTN_NOPE")

        fake_wintypes = types.SimpleNamespace(
            LONG=ctypes.c_long, DWORD=ctypes.c_uint32, WORD=ctypes.c_uint16
        )
        u32_ok = types.SimpleNamespace(MapVirtualKeyW=lambda vk, t: 57, SendInput=lambda n, p, sz: 1)
        u32_fail = types.SimpleNamespace(MapVirtualKeyW=lambda vk, t: 57, SendInput=lambda n, p, sz: 0)
        with mock.patch.object(ctypes, "wintypes", fake_wintypes, create=True), \
             mock.patch.dict(sys.modules, {"ctypes.wintypes": fake_wintypes}), \
             mock.patch.object(ctypes, "GetLastError", return_value=5, create=True):
            with mock.patch.object(ctypes, "windll", types.SimpleNamespace(user32=u32_ok), create=True):
                bench_suite._win32_send_vk(0x20, True)
                bench_suite._win32_send_vk(0x20, False)
            with mock.patch.object(ctypes, "windll", types.SimpleNamespace(user32=u32_fail), create=True):
                with self.assertRaises(OSError):
                    bench_suite._win32_send_vk(0x20, True)

        # _macos_send_key
        fake_cg = mock.Mock()
        fake_cg.CGEventCreateKeyboardEvent.return_value = 999
        fake_cf = mock.Mock()
        try:
            with mock.patch.object(ctypes, "CDLL", side_effect=[fake_cg, fake_cf]):
                bench_suite._macos_send_key(0x31, True)
            fake_cg.CGEventPost.assert_called_once_with(0, 999)
            fake_cf.CFRelease.assert_called_once_with(999)

            fake_cg.CGEventCreateKeyboardEvent.return_value = 0
            with self.assertRaises(RuntimeError):
                bench_suite._macos_send_key(0x31, False)
        finally:
            for attr in ("_cg", "_cf"):
                if hasattr(bench_suite._macos_send_key, attr):
                    delattr(bench_suite._macos_send_key, attr)

        # _build_uinput (keyboard & gamepad)
        def _abs_info(**kw: Any) -> dict[str, Any]:
            return kw

        def _make_uinput(caps: Any, **kw: Any) -> Any:
            return types.SimpleNamespace(caps=caps, kw=kw)

        fake_evdev = types.ModuleType("evdev")
        fake_evdev.AbsInfo = _abs_info
        fake_evdev.ecodes = types.SimpleNamespace(
            EV_KEY=1, EV_ABS=3, KEY_SPACE=57, BTN_SOUTH=304, BTN_EAST=305, BTN_NORTH=307,
            BTN_WEST=308, BTN_TL=310, BTN_TR=311, BTN_SELECT=314, BTN_START=315,
            BTN_THUMBL=317, BTN_THUMBR=318, ABS_X=0, ABS_Y=1, ABS_RX=3, ABS_RY=4,
            ABS_Z=2, ABS_RZ=5, ABS_HAT0X=16, ABS_HAT0Y=17,
        )
        fake_evdev.UInput = _make_uinput
        with mock.patch.dict(sys.modules, {"evdev": fake_evdev}):
            ui_k, code_k = bench_suite._build_uinput("keyboard", "KEY_SPACE", "BTN_SOUTH")
            self.assertEqual(code_k, 57)
            self.assertEqual(ui_k.kw["name"], "DopamineBH-Bench-Kbd")
            ui_g, code_g = bench_suite._build_uinput("gamepad", "KEY_SPACE", "BTN_SOUTH")
            self.assertEqual(code_g, 304)
            self.assertIn("X-Box 360", ui_g.kw["name"])

    def test_compute_video_diffs_explicit_roi_and_auto_grid(self) -> None:
        fake_np = _make_fake_numpy()
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            mkv = d / "clip.mkv"
            mkv.write_bytes(b"")

            # Invalid ROI format
            with mock.patch.dict(sys.modules, {"numpy": fake_np}):
                with self.assertRaises(ValueError):
                    bench_suite._compute_video_diffs(mkv, [0.0], [], roi="bad_roi", src_w=1920, src_h=1080)

            # Explicit ROI (4x4 = 16 bytes/frame, 3 frames: 0 -> 0 -> 20)
            raw_frames = bytes([0] * 16 + [0] * 16 + [20] * 16)
            fake_proc = mock.Mock()
            fake_proc.stdout = io.BytesIO(raw_frames)
            fake_proc.wait.return_value = 0
            ts = [0.0, 4000.0, 8000.0]
            with mock.patch.dict(sys.modules, {"numpy": fake_np}), \
                 mock.patch.object(bench_suite.subprocess, "Popen", return_value=fake_proc):
                diffs, roi_info = bench_suite._compute_video_diffs(
                    mkv, ts, [4000.0], roi="4x4+0+0", src_w=1920, src_h=1080
                )
            self.assertEqual(roi_info["mode"], "explicit")
            self.assertEqual(diffs, [0.0, 0.0, 20.0])

            # Non-zero ffmpeg exit raises
            bad_proc = mock.Mock()
            bad_proc.stdout = io.BytesIO(b"")
            bad_proc.wait.return_value = 1
            with mock.patch.dict(sys.modules, {"numpy": fake_np}), \
                 mock.patch.object(bench_suite.subprocess, "Popen", return_value=bad_proc):
                with self.assertRaises(RuntimeError):
                    bench_suite._compute_video_diffs(mkv, [0.0], [], roi="4x4+0+0", src_w=1920, src_h=1080)

    def test_ensure_sc_capture_bin(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            fake_root = d / "repo"
            src = fake_root / "native" / "macos" / "sc_capture.m"
            with mock.patch.object(bench_suite, "ROOT", fake_root), \
                 mock.patch.object(bench_suite.paths, "build_root", return_value=d / "build"):
                with self.assertRaises(FileNotFoundError):
                    bench_suite._ensure_sc_capture_bin()

                src.parent.mkdir(parents=True)
                src.write_text("// objc", encoding="utf-8")

                def _fake_clang(cmd: list[str], check: bool = True) -> None:
                    Path(cmd[cmd.index("-o") + 1]).write_text("bin", encoding="utf-8")

                with mock.patch.object(bench_suite.subprocess, "run", side_effect=_fake_clang) as m_run:
                    out1 = bench_suite._ensure_sc_capture_bin()
                    self.assertTrue(out1.is_file())
                    self.assertEqual(m_run.call_count, 1)
                    # Second call hits mtime cache without re-running clang
                    out2 = bench_suite._ensure_sc_capture_bin()
                    self.assertEqual(out1, out2)
                    self.assertEqual(m_run.call_count, 1)

    def test_cmd_input_latency_linux_modes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            out_dir = d / "out"
            build_dir = d / "build"
            boot_log = d / "boot.txt"
            boot_log.write_text(
                "2026-12-07 19:00:20 input timing (ms, median/95%/longest): "
                "keys: 2 presses, to present 4.0/6.0/8.0; frames every 4.0/4.1/4.5, present 0.1/0.2/0.3, vsync off\n",
                encoding="utf-8",
            )

            def _make_args(**overrides: Any) -> argparse.Namespace:
                base = dict(
                    client="dopaminebh", client_label="DopamineBH", device_type="keyboard",
                    evdev_path=None, vpad_port=None, key="KEY_SPACE", button="BTN_SOUTH",
                    trials=2, interval=0.5, jitter=0.0, settle_s=0.0, monitor="DP-1",
                    capture_fps=180, fps_cap=240, roi="10x10+0+0", boot_log=boot_log,
                    keep_video=False, out_dir=out_dir, run_id=None,
                )
                base.update(overrides)
                return argparse.Namespace(**base)

            # Missing required tools
            with mock.patch.object(sys, "platform", "linux"), \
                 mock.patch.object(bench_suite.shutil, "which", return_value=None):
                with self.assertRaises(RuntimeError):
                    bench_suite.cmd_input_latency(_make_args())

            # Fake evdev + GSR + ffprobe/diffs
            fake_evdev = types.ModuleType("evdev")
            fake_evdev.ecodes = types.SimpleNamespace(EV_KEY=1, KEY_SPACE=57, BTN_SOUTH=304)

            class _FakeUI:
                device = types.SimpleNamespace(path="/dev/input/event99")
                name = "Fake Pad"

                def write(self, *args: Any) -> None:
                    return None

                def syn(self) -> None:
                    return None

                def close(self) -> None:
                    return None

                def read_loop(self) -> list[Any]:
                    return [
                        types.SimpleNamespace(type=1, value=1, code=304, sec=2, usec=10_000),
                        types.SimpleNamespace(type=1, value=1, code=304, sec=2, usec=210_000),
                    ]

            fake_evdev.InputDevice = mock.Mock(side_effect=lambda _p: _FakeUI())

            def _fake_gsr_popen(cmd: list[str], **kwargs: Any) -> Any:
                mkv = Path(cmd[cmd.index("-o") + 1])
                mkv.write_bytes(b"mkv")
                Path(f"{mkv}.ts").write_text("1000000 2000000\n", encoding="utf-8")
                p = mock.Mock()
                p.poll.return_value = None
                p.wait.return_value = 0
                return p

            clock_vals = iter([1_010_000_000, 1_210_000_000, 1_010_000_000, 1_210_000_000])
            frame_ts = [1_000_000.0 + i * 10_000.0 for i in range(30)]
            frame_diffs = [0.1] * 30
            frame_diffs[2] = 20.0   # 1_020_000 => 10ms after press 1 (1_010_000)
            frame_diffs[22] = 20.0  # 1_220_000 => 10ms after press 2 (1_210_000)

            with mock.patch.object(sys, "platform", "linux"), \
                 mock.patch.dict(sys.modules, {"evdev": fake_evdev}), \
                 mock.patch.object(bench_suite.paths, "build_root", return_value=build_dir), \
                 mock.patch.object(bench_suite.shutil, "which", return_value="/usr/bin/tool"), \
                 mock.patch.object(bench_suite, "_resolve_monitor_and_fps", return_value=("DP-1", 180, 1920, 1080)), \
                 mock.patch.object(bench_suite, "_build_uinput", return_value=(_FakeUI(), 57)), \
                 mock.patch.object(bench_suite, "_extract_frame_pts_us", side_effect=lambda *a: list(frame_ts)), \
                 mock.patch.object(bench_suite, "_compute_video_diffs", return_value=(list(frame_diffs), {"mode": "explicit"})), \
                 mock.patch.object(bench_suite, "collect_host_info", return_value={"os": "Linux"}), \
                 mock.patch.object(bench_suite.subprocess, "Popen", side_effect=_fake_gsr_popen), \
                 mock.patch.object(bench_suite.time, "clock_gettime_ns", side_effect=lambda _c: next(clock_vals), create=True), \
                 mock.patch.object(bench_suite.time, "CLOCK_MONOTONIC", 1, create=True), \
                 mock.patch.object(bench_suite.time, "sleep"):
                self.assertEqual(bench_suite.cmd_input_latency(_make_args(device_type="keyboard")), 0)
                self.assertEqual(
                    bench_suite.cmd_input_latency(_make_args(device_type="gamepad", evdev_path=Path("/dev/input/event1"), run_id="gp1")),
                    0,
                )
                self.assertEqual(
                    bench_suite.cmd_input_latency(_make_args(device_type="evdev", evdev_path=Path("/dev/input/event2"), run_id="ev1")),
                    0,
                )
                # Missing --evdev-path for evdev raises ValueError
                with self.assertRaises(ValueError):
                    bench_suite.cmd_input_latency(_make_args(device_type="evdev", evdev_path=None))

            rec = json.loads((out_dir / "dopaminebh_input_keyboard_r1.json").read_text(encoding="utf-8"))
            self.assertEqual(rec["metrics"]["valid_trials"], 2)
            self.assertAlmostEqual(rec["metrics"]["median_ms"], 10.0, places=1)
            self.assertTrue((out_dir / "gp1.json").is_file())
            self.assertTrue((out_dir / "ev1.json").is_file())

    def test_run_input_latency_macos(self) -> None:
        fake_np = _make_fake_numpy()
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            out_dir = d / "out"
            build_dir = d / "build"
            boot_log = d / "boot.txt"
            boot_log.write_text(
                "2026-12-07 19:00:20 input timing (ms, median/95%/longest): "
                "keys: 2 presses, to present 3.0/5.0/7.0; frames every 4.0/4.1/4.5, present 0.1/0.2/0.3, vsync off\n",
                encoding="utf-8",
            )

            def _make_args(**overrides: Any) -> argparse.Namespace:
                base = dict(
                    client="dopaminebh", client_label="DopamineBH macOS", device_type="keyboard",
                    evdev_path=None, vpad_port=None, key="KEY_SPACE", button="BTN_SOUTH",
                    trials=2, interval=0.5, jitter=0.0, settle_s=0.0, monitor="auto",
                    capture_fps=120, fps_cap=240, roi="100x100+0+0", boot_log=boot_log,
                    keep_video=False, out_dir=out_dir, run_id="mac_k1",
                )
                base.update(overrides)
                return argparse.Namespace(**base)

            def _fake_sc_popen(cmd: list[str], **kwargs: Any) -> Any:
                out_csv = Path(cmd[cmd.index("--out") + 1])
                has_roi = "--roi" in cmd
                lines = []
                for i in range(30):
                    ts = 1_000_000.0 + i * 10_000.0
                    spike = i in (2, 22)
                    if has_roi:
                        lines.append(f"{ts},{20.0 if spike else 0.1}")
                    else:
                        tiles = ["0.1"] * 144
                        if spike:
                            tiles[4 * 16 + 8] = "25.0"  # interior tile (8, 4)
                        lines.append(f"{ts}," + ",".join(tiles))
                out_csv.write_text("\n".join(lines) + "\n", encoding="utf-8")
                p = mock.Mock()
                p.stdout = io.StringIO("READY 120\n")
                p.stderr = io.StringIO("")
                p.wait.return_value = 0
                return p

            mono_ns = iter([1_010_000_000, 1_210_000_000, 1_010_000_000, 1_210_000_000])
            with mock.patch.object(sys, "platform", "darwin"), \
                 mock.patch.dict(sys.modules, {"numpy": fake_np}), \
                 mock.patch.object(bench_suite.paths, "build_root", return_value=build_dir), \
                 mock.patch.object(bench_suite, "_resolve_monitor_and_fps", return_value=("CGDisplay-1", 120, 1920, 1080)), \
                 mock.patch.object(bench_suite, "_ensure_sc_capture_bin", return_value=d / "sc_capture"), \
                 mock.patch.object(bench_suite, "_macos_send_key"), \
                 mock.patch.object(bench_suite, "_macos_wait_iohid_presses", return_value=[1_010_000.0, 1_210_000.0]), \
                 mock.patch.object(bench_suite, "collect_host_info", return_value={"os": "Darwin"}), \
                 mock.patch.object(bench_suite.subprocess, "Popen", side_effect=_fake_sc_popen), \
                 mock.patch.object(bench_suite.time, "monotonic_ns", side_effect=lambda: next(mono_ns)), \
                 mock.patch.object(bench_suite.time, "sleep"):
                self.assertEqual(bench_suite.cmd_input_latency(_make_args()), 0)
                self.assertEqual(bench_suite.cmd_input_latency(_make_args(roi=None, run_id="mac_grid")), 0)
                self.assertEqual(bench_suite.cmd_input_latency(_make_args(device_type="iohid", run_id="mac_p1")), 0)

                # Invalid ROI and unsupported device_type
                with self.assertRaises(ValueError):
                    bench_suite.cmd_input_latency(_make_args(roi="invalid"))
                with self.assertRaises(RuntimeError):
                    bench_suite.cmd_input_latency(_make_args(device_type="gamepad"))

                # ScreenCaptureKit startup failure (no READY line)
                bad_sc = mock.Mock()
                bad_sc.stdout = io.StringIO("ERR permission denied\n")
                bad_sc.stderr = io.StringIO("denied")
                bad_sc.wait.return_value = 1
                with mock.patch.object(bench_suite.subprocess, "Popen", return_value=bad_sc):
                    with self.assertRaises(RuntimeError):
                        bench_suite.cmd_input_latency(_make_args(run_id="mac_err"))

            rec = json.loads((out_dir / "mac_k1.json").read_text(encoding="utf-8"))
            self.assertEqual(rec["metrics"]["device_type"], "cgevent")
            self.assertEqual(rec["metrics"]["valid_trials"], 2)
            rec_grid = json.loads((out_dir / "mac_grid.json").read_text(encoding="utf-8"))
            self.assertEqual(rec_grid["metrics"]["roi"]["selected_tile"], [8, 4])
            self.assertEqual(rec_grid["metrics"]["valid_trials"], 2)
            rec_p = json.loads((out_dir / "mac_p1.json").read_text(encoding="utf-8"))
            self.assertEqual(rec_p["metrics"]["device_type"], "iohid")

    def test_win32_probe_roi_and_input_latency_windows(self) -> None:
        fake_np = _make_fake_numpy()
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            out_dir = d / "out"
            build_dir = d / "build"
            boot_log = d / "boot.txt"
            boot_log.write_text(
                "2026-12-07 19:00:20 input timing (ms, median/95%/longest): "
                "keys: 2 presses, to present 3.0/5.0/7.0; frames every 4.0/4.1/4.5, present 0.1/0.2/0.3, vsync off\n",
                encoding="utf-8",
            )

            # _win32_probe_roi on tiny 64x64 virtual screen
            probe_calls = [0]

            class _ProbeMSS:
                def __enter__(self) -> _ProbeMSS:
                    return self

                def __exit__(self, *args: Any) -> None:
                    return None

                def grab(self, box: dict[str, int]) -> Any:
                    probe_calls[0] += 1
                    w, h = box["width"], box["height"]
                    val = 180 if probe_calls[0] > 15 else 10
                    return types.SimpleNamespace(size=(w, h), width=w, height=h, bgra=bytes([val] * (w * h * 4)))

            fake_probe_mss = types.ModuleType("mss")
            fake_probe_mss.MSS = _ProbeMSS
            triggered = [False]
            with mock.patch.dict(sys.modules, {"numpy": fake_np, "mss": fake_probe_mss}), \
                 mock.patch.object(bench_suite, "_win32_attach_input_desktop"), \
                 mock.patch.object(bench_suite.time, "sleep"):
                gbox, rinfo = bench_suite._win32_probe_roi(64, 64, lambda: triggered.__setitem__(0, True))
            self.assertTrue(triggered[0])
            self.assertEqual(rinfo["mode"], "auto_probe")
            self.assertIn("width", gbox)

            def _make_args(**overrides: Any) -> argparse.Namespace:
                base = dict(
                    client="dopaminebh", client_label="DopamineBH Win", device_type="keyboard",
                    evdev_path=None, vpad_port=None, key="KEY_SPACE", button="BTN_SOUTH",
                    trials=2, interval=0.5, jitter=0.0, settle_s=0.0, monitor="auto",
                    capture_fps=240, fps_cap=240, roi="4x4+0+0", boot_log=boot_log,
                    keep_video=False, out_dir=out_dir, run_id="win_k1",
                )
                base.update(overrides)
                return argparse.Namespace(**base)

            frame_counter = [0]

            class _FakeMSS:
                monitors = [{}, {"left": 0, "top": 0, "width": 4, "height": 4}]

                def __enter__(self) -> _FakeMSS:
                    return self

                def __exit__(self, *args: Any) -> None:
                    return None

                def grab(self, box: dict[str, int]) -> Any:
                    frame_counter[0] += 1
                    w, h = box["width"], box["height"]
                    val = 200 if frame_counter[0] % 4 == 0 else 10
                    bgra = bytes([val] * (w * h * 4))
                    return types.SimpleNamespace(size=(w, h), width=w, height=h, bgra=bgra)

            fake_mss = types.ModuleType("mss")
            fake_mss.MSS = _FakeMSS

            fake_vg = types.ModuleType("vgamepad")
            fake_vg.XUSB_BUTTON = types.SimpleNamespace(
                XUSB_GAMEPAD_A=1, XUSB_GAMEPAD_B=2, XUSB_GAMEPAD_X=4, XUSB_GAMEPAD_Y=8
            )
            fake_vg.VX360Gamepad = mock.Mock(side_effect=mock.Mock)

            class _FakeVpadFile:
                def __init__(self) -> None:
                    self._t = 1_000_000_000

                def write(self, _s: str) -> None:
                    self._t += 50_000_000

                def flush(self) -> None:
                    return None

                def readline(self) -> str:
                    return f"{self._t}\n"

                def close(self) -> None:
                    return None

            class _FakeVpadSock:
                def makefile(self, *_a: Any, **_kw: Any) -> _FakeVpadFile:
                    return _FakeVpadFile()

                def close(self) -> None:
                    return None

            xi_seq = iter([0, 0x1000, 0, 0x1000, 0])

            class _FakeXInput:
                def XInputGetState(self, _slot: int, buf: Any) -> int:
                    btns = next(xi_seq, 0)
                    packed = struct.pack("<IH", 1, btns)
                    for i, b in enumerate(packed):
                        buf[i] = b
                    return 0

            with mock.patch.object(sys, "platform", "win32"), \
                 mock.patch.dict(sys.modules, {"numpy": fake_np, "mss": fake_mss, "vgamepad": fake_vg}), \
                 mock.patch.object(bench_suite.paths, "build_root", return_value=build_dir), \
                 mock.patch.object(bench_suite, "_resolve_monitor_and_fps", return_value=(r"\\.\DISPLAY1", 240, 1920, 1080)), \
                 mock.patch.object(bench_suite, "_win32_attach_input_desktop"), \
                 mock.patch.object(bench_suite, "_win32_send_vk"), \
                 mock.patch.object(bench_suite, "_win32_probe_roi", return_value=({"left": 0, "top": 0, "width": 4, "height": 4}, {"mode": "auto_probe", "selected_tile": [1, 1], "probe_score": 12.0})), \
                 mock.patch.object(bench_suite, "collect_host_info", return_value={"os": "Windows"}), \
                 mock.patch.object(bench_suite.socket, "create_connection", return_value=_FakeVpadSock()), \
                 mock.patch.object(ctypes, "windll", types.SimpleNamespace(xinput1_4=_FakeXInput()), create=True), \
                 mock.patch.object(bench_suite.time, "sleep"):
                self.assertEqual(bench_suite.cmd_input_latency(_make_args(device_type="keyboard", roi="auto_probe", run_id="win_k1")), 0)
                self.assertEqual(bench_suite.cmd_input_latency(_make_args(device_type="gamepad", run_id="win_g1")), 0)
                self.assertEqual(bench_suite.cmd_input_latency(_make_args(device_type="gamepad", vpad_port=45678, run_id="win_vp1")), 0)
                self.assertEqual(bench_suite.cmd_input_latency(_make_args(device_type="xinput", run_id="win_xi1")), 0)

                # Invalid ROI and unsupported device type
                with self.assertRaises(ValueError):
                    bench_suite.cmd_input_latency(_make_args(roi="bad"))
                with self.assertRaises(ValueError):
                    bench_suite.cmd_input_latency(_make_args(device_type="iohid"))

            rec_k = json.loads((out_dir / "win_k1.json").read_text(encoding="utf-8"))
            self.assertEqual(rec_k["metrics"]["device_type"], "sendinput")
            rec_g = json.loads((out_dir / "win_g1.json").read_text(encoding="utf-8"))
            self.assertEqual(rec_g["metrics"]["device_type"], "vgamepad")
            self.assertTrue((out_dir / "win_vp1.json").is_file())
            rec_xi = json.loads((out_dir / "win_xi1.json").read_text(encoding="utf-8"))
            self.assertEqual(rec_xi["metrics"]["device_type"], "xinput")
            self.assertEqual(rec_xi["metrics"]["total_trials"], 2)


class TestNetLoopbackProxyAndCli(unittest.TestCase):
    """Covers _parse_tcpdump_udp, _UdpImpairmentProxy edge cases, cmd_net_loopback, cmd_summarize, and main()."""

    def test_parse_tcpdump_udp_and_proxy_edge_cases(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            self.assertEqual(bench_suite._parse_tcpdump_udp(d / "missing.pcap"), {})
            pcap = d / "cap.pcap"
            pcap.write_bytes(b"pcap")

            with mock.patch.object(bench_suite.shutil, "which", return_value="/usr/bin/tcpdump"):
                with mock.patch.object(bench_suite.subprocess, "check_output", return_value="100.000 IP a > b\n"):
                    self.assertEqual(bench_suite._parse_tcpdump_udp(pcap), {"packets": 1})
                with mock.patch.object(
                    bench_suite.subprocess,
                    "check_output",
                    return_value="bad line\n100.000 IP a > b\n100.016 IP b > a\n100.036 IP a > b\n",
                ):
                    parsed = bench_suite._parse_tcpdump_udp(pcap)
                self.assertEqual(parsed["packets"], 3)
                self.assertAlmostEqual(parsed["mean_gap_ms"], 18.0, places=2)
                self.assertAlmostEqual(parsed["inter_packet_jitter_ms"], 2.0, places=2)

        # _UdpImpairmentProxy: correlated drop & zero drop_prob
        try:
            p = bench_suite._UdpImpairmentProxy(
                host_port=0, guest_port=0, proxy_for_host_port=0, proxy_for_guest_port=0,
                delay_ms=2.0, jitter_ms=0.5, loss_pct=0.0, corr_pct=0.0,
            )
        except PermissionError:
            self.skipTest("UDP loopback blocked in sandbox")
        try:
            self.assertFalse(p._should_drop())
            p.drop_prob = 0.5
            p.corr = 0.5
            drops = [p._should_drop() for _ in range(50)]
            self.assertTrue(any(drops) and not all(drops))
        finally:
            p._s_h2g.close()
            p._s_g2h.close()

    def test_cmd_net_loopback_proxy_and_tc_modes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            client_dir = d / "client"
            client_dir.mkdir()
            plat = bench_suite.platforms.current()
            bin_path = client_dir / plat.client_binary_name
            out_dir = d / "out"
            game_dir = d / "game"
            game_dir.mkdir()
            info = _make_install_info(game_dir)

            def _make_args(**overrides: Any) -> argparse.Namespace:
                base = dict(
                    duration=2.0, profiles=["wan_30ms"], netem_mode="proxy", iface="lo",
                    no_netem=False, no_pcap=False, game=game_dir, out=client_dir, out_dir=out_dir,
                )
                base.update(overrides)
                return argparse.Namespace(**base)

            # Missing binary & missing install & unknown profile
            with self.assertRaises(FileNotFoundError):
                bench_suite.cmd_net_loopback(_make_args())
            bin_path.write_text("", encoding="utf-8")
            with mock.patch.object(bench_suite.paths, "find_installs", return_value=[]):
                with self.assertRaises(FileNotFoundError):
                    bench_suite.cmd_net_loopback(_make_args())
            with mock.patch.object(bench_suite.paths, "find_installs", return_value=[info]), \
                 mock.patch.object(bench_suite, "collect_host_info", return_value={"os": "Linux"}):
                with self.assertRaises(ValueError):
                    bench_suite.cmd_net_loopback(_make_args(profiles=["unknown_profile"]))

            # Happy path in proxy mode + tc mode
            def _fake_popen(cmd: list[str], **kwargs: Any) -> Any:
                env = kwargs.get("env") or {}
                if "DOPAMINE_BENCH_CSV" in env:
                    csv_p = Path(env["DOPAMINE_BENCH_CSV"])
                    csv_p.write_text("elapsed_ms,frametime_ms,game_ms,render_ms\n60000.0,4.16,0.5,0.6\n60004.2,4.17,0.5,0.6\n", encoding="utf-8")
                    role = "host" if env["DOPAMINE_TRAIN_UDP"].endswith(":host") else "guest"
                    boot_p = csv_p.parent / f"dopaminebh_net_loopback_{env.get('_PROF', 'wan_30ms')}_{role}_storage" / "boot.txt"
                    if boot_p.parent.is_dir():
                        boot_p.write_text(
                            "p2p: session stopped (rollbacks=2, deepest=1, waits=0, desyncs=0, ping=30ms, delay=1f)\n"
                            "dopamine perf: 240.0 FPS | avg 4.17 ms | p95 4.30 ms | p99 4.50 ms | max 5.00 ms | hitches(>25ms)=0\n",
                            encoding="utf-8",
                        )
                p = mock.Mock(pid=900)
                p.wait.return_value = 0
                return p

            fake_proxy = mock.Mock(proxy_for_host_port=27911, proxy_for_guest_port=27912)
            fake_proxy.stop.return_value = {"packets": 200, "observed_loss_pct": 0.0, "inter_packet_jitter_ms": 1.2}
            fake_micro = {"micro": {"udp_ringbuffer": {"skipped": False, "dropped": 0}}}

            def _fake_build_env(info_a: Any, storage: Path, *args: Any, **kwargs: Any) -> dict[str, str]:
                (storage / "boot.txt").write_text(
                    "p2p: session stopped (rollbacks=2, deepest=1, waits=0, desyncs=0, ping=30ms, delay=1f)\n",
                    encoding="utf-8",
                )
                return dict(kwargs.get("extra_env") or {})

            with mock.patch.object(bench_suite.paths, "find_installs", return_value=[info]), \
                 mock.patch.object(bench_suite, "collect_host_info", return_value={"os": "Linux"}), \
                 mock.patch.object(bench_suite.dopamine, "load_config", return_value=dict(bench_suite.dopamine.DEFAULT_CONFIG)), \
                 mock.patch.object(bench_suite.dopamine, "write_engine_json"), \
                 mock.patch.object(bench_suite.dopamine, "build_launch_env", side_effect=_fake_build_env), \
                 mock.patch.object(bench_suite, "_UdpImpairmentProxy", return_value=fake_proxy), \
                 mock.patch.object(bench_suite, "run_micro_bench", return_value=fake_micro), \
                 mock.patch.object(bench_suite.subprocess, "Popen", side_effect=_fake_popen), \
                 mock.patch.object(bench_suite.time, "sleep"):
                rc = bench_suite.cmd_net_loopback(_make_args())
            self.assertEqual(rc, 0)
            rec = json.loads((out_dir / "dopaminebh_net_loopback_wan_30ms.json").read_text(encoding="utf-8"))
            self.assertEqual(rec["metrics"]["impairment_backend"], "proxy")
            self.assertEqual(rec["metrics"]["host_p2p"]["ping_ms"], 30)

            # auto -> tc mode with mocked sudo tc/tcpdump
            with mock.patch.object(sys, "platform", "linux"), \
                 mock.patch.object(bench_suite.paths, "find_installs", return_value=[info]), \
                 mock.patch.object(bench_suite, "collect_host_info", return_value={"os": "Linux"}), \
                 mock.patch.object(bench_suite.dopamine, "load_config", return_value=dict(bench_suite.dopamine.DEFAULT_CONFIG)), \
                 mock.patch.object(bench_suite.dopamine, "write_engine_json"), \
                 mock.patch.object(bench_suite.dopamine, "build_launch_env", side_effect=_fake_build_env), \
                 mock.patch.object(bench_suite.shutil, "which", return_value="/usr/sbin/tc"), \
                 mock.patch.object(bench_suite.subprocess, "run", return_value=mock.Mock(returncode=0)) as m_run, \
                 mock.patch.object(bench_suite, "run_micro_bench", return_value=fake_micro), \
                 mock.patch.object(bench_suite.subprocess, "Popen", side_effect=_fake_popen), \
                 mock.patch.object(bench_suite.time, "sleep"):
                rc_tc = bench_suite.cmd_net_loopback(_make_args(netem_mode="auto", profiles=["loss_2pct"]))
            self.assertEqual(rc_tc, 0)
            self.assertGreaterEqual(m_run.call_count, 3)

            # Peer failure raises RuntimeError
            bad_proc = mock.Mock(pid=901)
            bad_proc.wait.return_value = 1
            with mock.patch.object(bench_suite.paths, "find_installs", return_value=[info]), \
                 mock.patch.object(bench_suite, "collect_host_info", return_value={"os": "Linux"}), \
                 mock.patch.object(bench_suite.dopamine, "load_config", return_value=dict(bench_suite.dopamine.DEFAULT_CONFIG)), \
                 mock.patch.object(bench_suite.dopamine, "write_engine_json"), \
                 mock.patch.object(bench_suite.dopamine, "build_launch_env", side_effect=_fake_build_env), \
                 mock.patch.object(bench_suite, "run_micro_bench", return_value=fake_micro), \
                 mock.patch.object(bench_suite.subprocess, "Popen", return_value=bad_proc), \
                 mock.patch.object(bench_suite.time, "sleep"):
                with self.assertRaises(RuntimeError):
                    bench_suite.cmd_net_loopback(_make_args(no_netem=True))

    def test_cmd_summarize_and_cli_main_routing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            rec = stats.build_run_record(
                run_id="r1", client="dopaminebh", client_label="DopamineBH", scene="menu", run_index=1,
                launch_flags=[], host={"os": "Linux"}, config={},
                metrics={"internal": {"avg_fps": 240.0, "one_percent_low_fps": 220.0, "point_one_percent_low_fps": 200.0,
                                      "frametime_avg_ms": 4.17, "frametime_p95_ms": 4.3, "frametime_p99_ms": 4.5}},
            )
            (d / "r1.json").write_text(json.dumps(rec), encoding="utf-8")
            (d / "corrupt.json").write_text("{not json", encoding="utf-8")
            (d / "other.json").write_text(json.dumps({"schema_version": 2}), encoding="utf-8")
            out_md = d / "summary.md"

            rc = bench_suite.cmd_summarize(argparse.Namespace(dir=d, out_md=out_md))
            self.assertEqual(rc, 0)
            md = out_md.read_text(encoding="utf-8")
            self.assertIn("Main Menu Idle", md)
            self.assertIn("240.0", md)

            # Verify CLI main() parses and routes all 6 subcommands
            cases = [
                (["micro", "--check", "--max-p50-us", "150"], "cmd_micro"),
                (["dopamine", "--scene", "menu", "--runs", "2", "--fps", "120", "--mangohud"], "cmd_dopamine"),
                (["official", "--profile", "flags", "--launch-mode", "attach"], "cmd_official"),
                (["input-latency", "--client", "dopaminebh", "--device-type", "keyboard", "--trials", "5"], "cmd_input_latency"),
                (["net-loopback", "--profiles", "baseline", "--netem-mode", "proxy"], "cmd_net_loopback"),
                (["summarize", "--dir", str(d), "--out-md", str(out_md)], "cmd_summarize"),
            ]
            for argv, target in cases:
                with mock.patch.object(bench_suite, target, return_value=0) as m_fn:
                    self.assertEqual(bench_suite.main(argv), 0)
                    self.assertEqual(m_fn.call_count, 1)


if __name__ == "__main__":
    unittest.main()
