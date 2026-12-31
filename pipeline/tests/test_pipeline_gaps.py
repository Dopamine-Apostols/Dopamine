"""Targeted unit tests closing coverage gaps across telemetry, toolchain, platform backends, and collector."""
from __future__ import annotations

import contextlib
import ctypes
import hashlib
import importlib.util
import io
import json
import os
import queue
import socket
import ssl
import sys
import tarfile
import tempfile
import threading
import types
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from unittest import mock

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import dopamine
from pipeline import paths, platforms, telemetry, toolchain
from pipeline.platforms import linux as linux_plat
from pipeline.platforms import macos as macos_plat
from pipeline.platforms import windows as windows_plat
from pipeline.platforms.base import LaunchBlocked
from pipeline.tests import _helpers

ROOT = _helpers.ROOT
COLLECTOR_PATH = ROOT / "infra" / "telemetry-collector" / "collector.py"

setUpModule = _helpers.pin_drm_gpus
tearDownModule = _helpers.unpin_drm_gpus


def _load_collector_module():
    spec = importlib.util.spec_from_file_location("dopamine_telemetry_collector_gaps", COLLECTOR_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _sample_payload(**overrides) -> dict:
    base = {
        "schemaVersion": 1,
        "dopamineVersion": "0.9.9",
        "brawlhallaVersion": "11.02.96325",
        "os": "linux",
        "osVersion": "arch",
        "arch": "x86_64",
        "packaging": "native",
        "cpuFamily": "AMD Ryzen 7 7800X3D",
        "cpuCores": 16,
        "gpuVendor": "AMD",
        "gpuFamily": "Radeon RX 6800 XT",
        "renderer": "opengl",
        "audioMode": "async-helper",
        "displayMode": "game",
        "fpsCap": 120,
        "vsync": False,
        "precisionPacer": True,
        "directPresent": True,
        "gcDeferInMatch": True,
        "modsActive": False,
        "sessionSec": 600.5,
        "totalFrames": 72000,
        "fpsAvg": 119.9,
        "fpsOnePercentLow": 102.4,
        "frameMsP50": 8.33,
        "frameMsP95": 8.61,
        "frameMsP99": 9.42,
        "frameMsMax": 24.1,
        "hitches": 2,
        "rssMbPeak": 412.5,
        "cpuPercentAvg": 18.4,
        "gpuPercentAvg": 27.0,
    }
    base.update(overrides)
    return base


class _FakeHTTPResponse(io.BytesIO):
    def __init__(self, data: bytes = b"", status: int = 200) -> None:
        super().__init__(data)
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def _make_fake_winreg(values: dict[str, object] | None = None, *, open_err: Exception | None = None):
    vals = values or {}

    class _FakeKey:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def _open_key(_hkey, _subkey):
        if open_err is not None:
            raise open_err
        return _FakeKey()

    def _query_value(_key, name):
        if name not in vals:
            raise OSError(f"missing value {name}")
        return vals[name], 1

    mod = types.ModuleType("winreg")
    mod.HKEY_LOCAL_MACHINE = 0x80000002  # type: ignore[attr-defined]
    mod.HKEY_CURRENT_USER = 0x80000001  # type: ignore[attr-defined]
    mod.OpenKey = _open_key  # type: ignore[attr-defined]
    mod.QueryValueEx = _query_value  # type: ignore[attr-defined]
    return mod


# ============================================================================
# 1. pipeline/telemetry.py
# ============================================================================


class TestTelemetryGaps(unittest.TestCase):
    def test_validate_payload_all_error_branches(self) -> None:
        ok, msg = telemetry.validate_payload(["not", "a", "dict"])
        self.assertFalse(ok)
        self.assertIn("JSON object", msg)

        self.assertFalse(telemetry.validate_payload(_sample_payload(vsync="true"))[0])
        self.assertFalse(telemetry.validate_payload(_sample_payload(os="freebsd"))[0])
        self.assertFalse(telemetry.validate_payload(_sample_payload(dopamineVersion=""))[0])
        self.assertFalse(telemetry.validate_payload(_sample_payload(dopamineVersion="1.0/bad"))[0])

        with mock.patch.object(telemetry, "MAX_PAYLOAD_BYTES", 32):
            ok, msg = telemetry.validate_payload(_sample_payload())
            self.assertFalse(ok)
            self.assertIn("exceeds", msg)

    def test_sanitizers_edge_cases(self) -> None:
        self.assertEqual(telemetry.sanitize_token(123, default="fallback"), "fallback")  # type: ignore[arg-type]
        self.assertEqual(telemetry.sanitize_token("///:::", default="def"), "def")
        self.assertEqual(telemetry.sanitize_token("a b c", allow_space=False), "a-b-c")

        self.assertEqual(telemetry.sanitize_cpu_family(""), "unknown")
        self.assertEqual(telemetry.sanitize_cpu_family(None), "unknown")  # type: ignore[arg-type]

        self.assertEqual(telemetry.sanitize_gpu_family("Intel(R) UHD Graphics 630")[0], "Intel")
        self.assertEqual(telemetry.sanitize_gpu_family("Apple M3 Max")[0], "Apple")
        self.assertEqual(telemetry.sanitize_gpu_family("Matrox G200eW")[0], "Other")
        self.assertEqual(telemetry.sanitize_gpu_family(""), ("Unknown", "unknown"))
        v, fam = telemetry.sanitize_gpu_family("VGA [AMD/ATI] Generic", vendor_hint="AMD")
        self.assertEqual(v, "AMD")
        self.assertIn("Generic", fam)

    def test_detect_dopamine_version_sources_and_fallbacks(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "root"
            data_root = Path(td) / "data"
            root.mkdir()
            data_root.mkdir()

            # Missing both -> unknown
            self.assertEqual(telemetry.detect_dopamine_version(root, data_root), "unknown")

            # Fallback to Cargo.toml
            cargo = root / "launcher" / "Cargo.toml"
            cargo.parent.mkdir(parents=True)
            cargo.write_text('[workspace.package]\nversion = "v1.4.2"\n', encoding="utf-8")
            self.assertEqual(telemetry.detect_dopamine_version(root, data_root), "1.4.2")

            # Corrupt version stamp falls through to Cargo.toml
            stamp = data_root / "build" / "dopamine-version.json"
            stamp.parent.mkdir(parents=True)
            stamp.write_text("{corrupt", encoding="utf-8")
            self.assertEqual(telemetry.detect_dopamine_version(root, data_root), "1.4.2")

            # Valid version stamp wins
            stamp.write_text(json.dumps({"tag": "v2.0.1"}), encoding="utf-8")
            self.assertEqual(telemetry.detect_dopamine_version(root, data_root), "2.0.1")

            # Cargo read failure returns unknown when stamp missing
            stamp.unlink()
            with mock.patch.object(Path, "read_text", side_effect=OSError("denied")):
                self.assertEqual(telemetry.detect_dopamine_version(root, data_root), "unknown")

    def test_detect_os_version_all_platforms(self) -> None:
        with mock.patch.object(sys, "platform", "linux"):
            with mock.patch.object(Path, "is_file", return_value=True), \
                    mock.patch.object(Path, "read_text", return_value='ID=ubuntu\nVERSION_ID="24.04"\n'):
                self.assertEqual(telemetry.detect_os_version(), "ubuntu-24.04")
            with mock.patch.object(Path, "is_file", return_value=True), \
                    mock.patch.object(Path, "read_text", return_value="ID=arch\n"):
                self.assertEqual(telemetry.detect_os_version(), "arch")
            with mock.patch.object(Path, "is_file", return_value=True), \
                    mock.patch.object(Path, "read_text", side_effect=OSError("no access")):
                self.assertEqual(telemetry.detect_os_version(), "linux")

        with mock.patch.object(sys, "platform", "darwin"):
            with mock.patch("subprocess.check_output", return_value="15.3.1\n"):
                self.assertEqual(telemetry.detect_os_version(), "15.3")
            with mock.patch("subprocess.check_output", return_value="15\n"):
                self.assertEqual(telemetry.detect_os_version(), "15")
            with mock.patch("subprocess.check_output", side_effect=OSError("no sw_vers")):
                self.assertEqual(telemetry.detect_os_version(), "unknown")

        with mock.patch.object(sys, "platform", "win32"):
            wr11 = _make_fake_winreg({"CurrentBuild": "22631", "DisplayVersion": "23H2"})
            with mock.patch.dict(sys.modules, {"winreg": wr11}):
                self.assertEqual(telemetry.detect_os_version(), "11-23H2")

            wr10 = _make_fake_winreg({"CurrentBuild": "19045"})
            with mock.patch.dict(sys.modules, {"winreg": wr10}):
                self.assertEqual(telemetry.detect_os_version(), "10")

            wr_fail = _make_fake_winreg(open_err=OSError("denied"))
            with mock.patch.dict(sys.modules, {"winreg": wr_fail}), \
                    mock.patch("platform.release", return_value="10"):
                self.assertEqual(telemetry.detect_os_version(), "10")

        with mock.patch.object(sys, "platform", "freebsd14"):
            self.assertEqual(telemetry.detect_os_version(), "unknown")

    def test_detect_hardware_info_linux_macos_windows(self) -> None:
        fake_lin = platforms.get_platform("Linux", "x86_64")
        gpu = linux_plat.DrmGpu("card1", "0000:01:00.0", "10DE:28A0", "nvidia", True)

        # Linux with DRM GPU + lspci -s
        with mock.patch.object(sys, "platform", "linux"), \
                mock.patch.object(platforms, "current", return_value=fake_lin), \
                mock.patch.object(paths, "is_flatpak", return_value=True), \
                mock.patch.object(telemetry, "detect_os_version", return_value="arch"), \
                mock.patch.object(Path, "is_file", return_value=True), \
                mock.patch.object(Path, "read_text", return_value="model name\t: AMD Ryzen 9 7950X 16-Core Processor\n"), \
                mock.patch.object(linux_plat, "list_drm_gpus", return_value=[gpu]), \
                mock.patch.object(linux_plat, "pick_dedicated_gpu", return_value=gpu), \
                mock.patch("shutil.which", return_value="/usr/bin/lspci"), \
                mock.patch("subprocess.check_output", return_value="01:00.0 VGA: NVIDIA [GeForce RTX 4070] (rev a1)\n"):
            hw = telemetry.detect_hardware_info({"linux": {"preferDedicatedGpu": True}})
        self.assertEqual(hw["os"], "linux")
        self.assertEqual(hw["packaging"], "flatpak")
        self.assertEqual(hw["gpuVendor"], "NVIDIA")
        self.assertEqual(hw["gpuFamily"], "GeForce RTX 4070")
        self.assertEqual(hw["cpuFamily"], "AMD Ryzen 9 7950X")

        # Linux fallback without lspci -> uses driver + pci_id
        with mock.patch.object(sys, "platform", "linux"), \
                mock.patch.object(platforms, "current", return_value=fake_lin), \
                mock.patch.object(paths, "is_flatpak", return_value=False), \
                mock.patch.object(telemetry, "detect_os_version", return_value="arch"), \
                mock.patch.object(Path, "is_file", return_value=True), \
                mock.patch.object(Path, "read_text", side_effect=OSError("no proc")), \
                mock.patch.object(linux_plat, "list_drm_gpus", return_value=[gpu]), \
                mock.patch.object(linux_plat, "pick_dedicated_gpu", return_value=None), \
                mock.patch("shutil.which", return_value=None):
            hw2 = telemetry.detect_hardware_info()
        self.assertEqual(hw2["gpuFamily"], "nvidia 10DE-28A0")

        # Linux fallback to plain lspci when list_drm_gpus raises
        with mock.patch.object(sys, "platform", "linux"), \
                mock.patch.object(platforms, "current", return_value=fake_lin), \
                mock.patch.object(paths, "is_flatpak", return_value=False), \
                mock.patch.object(telemetry, "detect_os_version", return_value="arch"), \
                mock.patch.object(Path, "is_file", return_value=False), \
                mock.patch.object(linux_plat, "list_drm_gpus", side_effect=RuntimeError("boom")), \
                mock.patch("shutil.which", return_value="/usr/bin/lspci"), \
                mock.patch("subprocess.check_output", return_value="00:02.0 VGA compatible controller: Intel UHD Graphics 770\n"):
            hw3 = telemetry.detect_hardware_info()
        self.assertEqual(hw3["gpuVendor"], "Intel")
        self.assertIn("UHD Graphics 770", hw3["gpuFamily"])

        # macOS Apple Silicon
        fake_mac = platforms.get_platform("Darwin", "arm64")
        with mock.patch.object(sys, "platform", "darwin"), \
                mock.patch.object(platforms, "current", return_value=fake_mac), \
                mock.patch.object(paths, "is_flatpak", return_value=False), \
                mock.patch.object(telemetry, "detect_os_version", return_value="15.3"), \
                mock.patch("subprocess.check_output", return_value="Apple M2 Max\n"):
            hw_mac = telemetry.detect_hardware_info()
        self.assertEqual(hw_mac["os"], "macos")
        self.assertEqual(hw_mac["arch"], "arm64")
        self.assertEqual(hw_mac["gpuVendor"], "Apple")
        self.assertEqual(hw_mac["gpuFamily"], "Apple M2 Max")

        # macOS sysctl error
        with mock.patch.object(sys, "platform", "darwin"), \
                mock.patch.object(platforms, "current", return_value=fake_mac), \
                mock.patch.object(paths, "is_flatpak", return_value=False), \
                mock.patch.object(telemetry, "detect_os_version", return_value="unknown"), \
                mock.patch("subprocess.check_output", side_effect=OSError("no sysctl")):
            hw_mac_err = telemetry.detect_hardware_info()
        self.assertEqual(hw_mac_err["cpuFamily"], "unknown")

        # Windows with winreg + ctypes.windll.user32.EnumDisplayDevicesW
        fake_win = platforms.get_platform("Windows", "AMD64")
        wr_cpu = _make_fake_winreg({"ProcessorNameString": "Intel(R) Core(TM) i7-13700K"})

        def _fake_enum(_dev, _idx, dd_ref, _flags):
            dd_ref._obj.DeviceString = "NVIDIA GeForce RTX 4080"
            return 1

        fake_windll = types.SimpleNamespace(
            user32=types.SimpleNamespace(EnumDisplayDevicesW=_fake_enum)
        )
        with mock.patch.object(sys, "platform", "win32"), \
                mock.patch.object(platforms, "current", return_value=fake_win), \
                mock.patch.object(paths, "is_flatpak", return_value=False), \
                mock.patch.object(telemetry, "detect_os_version", return_value="11-23H2"), \
                mock.patch.dict(sys.modules, {"winreg": wr_cpu}), \
                mock.patch.object(ctypes, "windll", fake_windll, create=True):
            hw_win = telemetry.detect_hardware_info()
        self.assertEqual(hw_win["os"], "windows")
        self.assertEqual(hw_win["cpuFamily"], "Intel Core i7-13700K")
        self.assertEqual(hw_win["gpuVendor"], "NVIDIA")
        self.assertIn("RTX 4080", hw_win["gpuFamily"])

    def test_resolve_endpoint_clamps_and_build_payload_fallbacks(self) -> None:
        with mock.patch.dict(os.environ, {"DOPAMINE_TELEMETRY_URL": "https://custom.example/v1/telemetry"}):
            self.assertEqual(telemetry.resolve_endpoint_url(), "https://custom.example/v1/telemetry")

        self.assertEqual(telemetry._clamp_float("bad", 0.0, 10.0, 1, default=2.5), 2.5)
        self.assertEqual(telemetry._clamp_float(float("nan"), 0.0, 10.0, 1, default=1.0), 1.0)
        self.assertEqual(telemetry._clamp_int("bad", 0, 10, default=7), 7)

        hw = {
            "os": "linux",
            "osVersion": "arch",
            "arch": "x86_64",
            "packaging": "native",
            "cpuFamily": "Test CPU",
            "cpuCores": 8,
            "gpuVendor": "AMD",
            "gpuFamily": "RX 7800 XT",
        }
        cfg = {"renderer": "bogus", "audioMode": "bogus", "displayMode": "bogus", "fpsCap": 240}
        payload = telemetry.build_payload(
            {"renderer": "invalid", "uptimeSec": 120.0, "totalFrames": 1000},
            cfg,
            brawlhalla_version="11.02",
            root=ROOT,
            data_root=ROOT,
            mods_active=False,
            host_info=hw,
        )
        self.assertEqual(payload["renderer"], platforms.current().default_renderer)
        self.assertEqual(payload["audioMode"], platforms.current().default_audio_mode)
        self.assertEqual(payload["displayMode"], "game")

    def test_find_curl_certifi_and_send_payload_ssl_fallbacks(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            sys_root = Path(td)
            curl_exe = sys_root / "System32" / "curl.exe"
            curl_exe.parent.mkdir(parents=True)
            curl_exe.write_bytes(b"")
            with mock.patch("platform.system", return_value="Windows"), \
                    mock.patch.dict(os.environ, {"SystemRoot": str(sys_root)}):
                self.assertEqual(telemetry._find_curl(), str(curl_exe))
            curl_exe.unlink()
            with mock.patch("platform.system", return_value="Windows"), \
                    mock.patch.dict(os.environ, {"SystemRoot": str(sys_root)}), \
                    mock.patch("shutil.which", side_effect=[None, "/usr/bin/curl"]):
                self.assertEqual(telemetry._find_curl(), "/usr/bin/curl")
            with mock.patch("platform.system", return_value="Linux"), \
                    mock.patch("shutil.which", return_value="/usr/bin/curl"):
                self.assertEqual(telemetry._find_curl(), "/usr/bin/curl")

        # _urlopen_certifi with missing and present certifi
        req = urllib.request.Request("https://example.invalid/v1/telemetry")
        with mock.patch.dict(sys.modules, {"certifi": None}):
            self.assertIsNone(telemetry._urlopen_certifi(req, 1.0))

        fake_certifi = types.ModuleType("certifi")
        fake_certifi.where = lambda: "/tmp/cacert.pem"  # type: ignore[attr-defined]
        with mock.patch.dict(sys.modules, {"certifi": fake_certifi}), \
                mock.patch("ssl.create_default_context", return_value=mock.Mock()) as m_ctx, \
                mock.patch("urllib.request.urlopen", return_value=_FakeHTTPResponse(status=202)):
            resp = telemetry._urlopen_certifi(req, 1.0)
            self.assertIsNotNone(resp)
            m_ctx.assert_called_once_with(cafile="/tmp/cacert.pem")

        # send_payload disabled / invalid payload
        with mock.patch.dict(os.environ, {"DOPAMINE_TELEMETRY_URL": "off"}):
            self.assertFalse(telemetry.send_payload(_sample_payload()))
        self.assertFalse(telemetry.send_payload({"bad": True}, url="https://example.invalid/v1/telemetry"))

        # send_payload SSL error -> certifi succeeds
        ssl_err = urllib.error.URLError(ssl.SSLCertVerificationError(1, "verify failed"))
        with mock.patch("urllib.request.urlopen", side_effect=ssl_err), \
                mock.patch.object(telemetry, "_urlopen_certifi", return_value=_FakeHTTPResponse(status=202)):
            self.assertTrue(telemetry.send_payload(_sample_payload(), url="https://example.invalid/v1/telemetry"))

        # send_payload SSL error -> certifi raises -> curl succeeds / fails / raises
        with mock.patch("urllib.request.urlopen", side_effect=ssl_err), \
                mock.patch.object(telemetry, "_urlopen_certifi", side_effect=RuntimeError("certifi fail")), \
                mock.patch.object(telemetry, "_find_curl", return_value="/usr/bin/curl"), \
                mock.patch("subprocess.run", return_value=mock.Mock(returncode=0)):
            self.assertTrue(telemetry.send_payload(_sample_payload(), url="https://example.invalid/v1/telemetry"))

        with mock.patch("urllib.request.urlopen", side_effect=ssl_err), \
                mock.patch.object(telemetry, "_urlopen_certifi", return_value=None), \
                mock.patch.object(telemetry, "_find_curl", return_value="/usr/bin/curl"), \
                mock.patch("subprocess.run", side_effect=OSError("curl crashed")):
            self.assertFalse(telemetry.send_payload(_sample_payload(), url="https://example.invalid/v1/telemetry"))

        # send_payload non-URLError exception
        with mock.patch("urllib.request.urlopen", side_effect=TimeoutError("timed out")):
            self.assertFalse(telemetry.send_payload(_sample_payload(), url="https://example.invalid/v1/telemetry"))

    def test_should_submit_has_active_mods_spawn_maybe_and_cli(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cfg_on = dict(dopamine.DEFAULT_CONFIG, telemetryOptIn=True)

            # Missing file and stat OSError
            missing = root / "missing.json"
            self.assertFalse(
                telemetry.should_submit(cfg_on, online_mode="official", seconds_arg=None,
                                        telem_path=missing, pre_launch_mtime_ns=None)
            )
            existing = root / "telem.json"
            existing.write_text("{}", encoding="utf-8")
            with mock.patch.object(Path, "is_file", return_value=True), \
                    mock.patch.object(Path, "stat", side_effect=OSError("stat fail")):
                self.assertFalse(
                    telemetry.should_submit(cfg_on, online_mode="official", seconds_arg=None,
                                            telem_path=existing, pre_launch_mtime_ns=1)
                )

            # _has_active_mods
            self.assertFalse(telemetry._has_active_mods(root))
            mods_dir = root / "build" / "mods-active"
            mods_dir.mkdir(parents=True)
            (mods_dir / ".keep").write_text("", encoding="utf-8")
            self.assertFalse(telemetry._has_active_mods(root))
            (mods_dir / "skin.mod").write_text("x", encoding="utf-8")
            self.assertTrue(telemetry._has_active_mods(root))
            with mock.patch.object(Path, "iterdir", side_effect=OSError("perm")):
                self.assertFalse(telemetry._has_active_mods(root))

            # spawn_detached_sender invalid payload
            self.assertFalse(telemetry.spawn_detached_sender({"bad": 1}, root=root))

            # spawn_detached_sender POSIX & Windows success + Popen error cleanup
            spawned_files: list[Path] = []

            def _fake_popen(cmd, **kwargs):
                spawned_files.append(Path(cmd[-1]))
                return mock.Mock()

            with mock.patch.object(sys, "platform", "linux"), \
                    mock.patch("subprocess.Popen", side_effect=_fake_popen) as m_popen:
                self.assertTrue(
                    telemetry.spawn_detached_sender(
                        _sample_payload(), root=root, url="https://example.invalid/v1/telemetry"
                    )
                )
                self.assertTrue(m_popen.call_args.kwargs.get("start_new_session"))
                self.assertEqual(
                    m_popen.call_args.kwargs["env"]["DOPAMINE_TELEMETRY_URL"],
                    "https://example.invalid/v1/telemetry",
                )
            for p in spawned_files:
                p.unlink(missing_ok=True)
            spawned_files.clear()

            with mock.patch.object(sys, "platform", "win32"), \
                    mock.patch("subprocess.Popen", side_effect=_fake_popen) as m_popen:
                self.assertTrue(telemetry.spawn_detached_sender(_sample_payload(), root=root))
                self.assertIn("creationflags", m_popen.call_args.kwargs)
            for p in spawned_files:
                p.unlink(missing_ok=True)

            created_before = list(Path(tempfile.gettempdir()).glob("dopamine-telem-*.json"))
            with mock.patch("subprocess.Popen", side_effect=OSError("spawn failed")):
                self.assertFalse(telemetry.spawn_detached_sender(_sample_payload(), root=root))
            created_after = list(Path(tempfile.gettempdir()).glob("dopamine-telem-*.json"))
            self.assertEqual(len(created_after), len(created_before))

            # maybe_submit_session paths
            self.assertFalse(
                telemetry.maybe_submit_session(
                    telem_path=existing, cfg=dict(dopamine.DEFAULT_CONFIG, telemetryOptIn=False),
                    online_mode="official", seconds_arg=None, pre_launch_mtime_ns=None,
                    brawlhalla_version="11.02", root=root, data_root=root,
                )
            )
            existing.write_text("[]", encoding="utf-8")
            self.assertFalse(
                telemetry.maybe_submit_session(
                    telem_path=existing, cfg=cfg_on, online_mode="official", seconds_arg=None,
                    pre_launch_mtime_ns=None, brawlhalla_version="11.02", root=root, data_root=root,
                )
            )
            existing.write_text(json.dumps({"uptimeSec": 5.0, "totalFrames": 10}), encoding="utf-8")
            self.assertFalse(
                telemetry.maybe_submit_session(
                    telem_path=existing, cfg=cfg_on, online_mode="official", seconds_arg=None,
                    pre_launch_mtime_ns=None, brawlhalla_version="11.02", root=root, data_root=root,
                )
            )
            existing.write_text(
                json.dumps({"uptimeSec": 120.0, "totalFrames": 7200, "fps": 60.0}),
                encoding="utf-8",
            )
            with mock.patch.object(telemetry, "build_payload", return_value=_sample_payload()), \
                    mock.patch.object(telemetry, "spawn_detached_sender", return_value=True) as m_spawn:
                self.assertTrue(
                    telemetry.maybe_submit_session(
                        telem_path=existing, cfg=cfg_on, online_mode="official", seconds_arg=None,
                        pre_launch_mtime_ns=None, brawlhalla_version="11.02", root=root, data_root=root,
                        disable_mods=False,
                    )
                )
                m_spawn.assert_called_once()

            existing.write_text("{broken json", encoding="utf-8")
            self.assertFalse(
                telemetry.maybe_submit_session(
                    telem_path=existing, cfg=cfg_on, online_mode="official", seconds_arg=None,
                    pre_launch_mtime_ns=None, brawlhalla_version="11.02", root=root, data_root=root,
                )
            )

            # _cli with corrupt JSON and unlink OSError
            bad_file = root / "bad.json"
            bad_file.write_text("{corrupt", encoding="utf-8")
            self.assertEqual(telemetry._cli(["--send-file", str(bad_file)]), 0)
            self.assertFalse(bad_file.exists())

            bad_file.write_text("{}", encoding="utf-8")
            with mock.patch.object(Path, "unlink", side_effect=OSError("locked")):
                self.assertEqual(telemetry._cli(["--send-file", str(bad_file)]), 0)


# ============================================================================
# 2. pipeline/toolchain.py
# ============================================================================


class TestToolchainGaps(unittest.TestCase):
    def test_find_curl_certifi_fetch_bytes_and_download_branches(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            curl_exe = root / "System32" / "curl.exe"
            curl_exe.parent.mkdir(parents=True)
            curl_exe.write_bytes(b"")
            with mock.patch("platform.system", return_value="Windows"), \
                    mock.patch.dict(os.environ, {"SystemRoot": str(root)}):
                self.assertEqual(toolchain._find_curl(), str(curl_exe))
            curl_exe.unlink()
            with mock.patch("platform.system", return_value="Windows"), \
                    mock.patch.dict(os.environ, {"SystemRoot": str(root)}), \
                    mock.patch("shutil.which", side_effect=[None, "/usr/bin/curl"]):
                self.assertEqual(toolchain._find_curl(), "/usr/bin/curl")
            with mock.patch("platform.system", return_value="Linux"), \
                    mock.patch("shutil.which", return_value="/usr/bin/curl"):
                self.assertEqual(toolchain._find_curl(), "/usr/bin/curl")

            # _urlopen_certifi
            req = urllib.request.Request("https://example.invalid/file")
            with mock.patch.dict(sys.modules, {"certifi": None}):
                self.assertIsNone(toolchain._urlopen_certifi(req, 10))
            fake_certifi = types.ModuleType("certifi")
            fake_certifi.where = lambda: "/tmp/ca.pem"  # type: ignore[attr-defined]
            with mock.patch.dict(sys.modules, {"certifi": fake_certifi}), \
                    mock.patch("ssl.create_default_context", return_value=mock.Mock()), \
                    mock.patch("urllib.request.urlopen", return_value=_FakeHTTPResponse(b"hello")):
                resp = toolchain._urlopen_certifi(req, 10)
                self.assertIsNotNone(resp)

            # _fetch_bytes direct success, certifi fallback, and curl missing re-raise
            with mock.patch("urllib.request.urlopen", return_value=_FakeHTTPResponse(b"direct")):
                self.assertEqual(toolchain._fetch_bytes("https://example.invalid/a"), b"direct")

            ssl_err = urllib.error.URLError(ssl.SSLCertVerificationError(1, "bad cert"))
            with mock.patch("urllib.request.urlopen", side_effect=ssl_err), \
                    mock.patch.object(toolchain, "_urlopen_certifi", return_value=_FakeHTTPResponse(b"via-certifi")):
                self.assertEqual(toolchain._fetch_bytes("https://example.invalid/a"), b"via-certifi")

            with mock.patch("urllib.request.urlopen", side_effect=ssl_err), \
                    mock.patch.object(toolchain, "_urlopen_certifi", side_effect=urllib.error.URLError("still bad")), \
                    mock.patch.object(toolchain, "_find_curl", return_value=None):
                with self.assertRaises(urllib.error.URLError):
                    toolchain._fetch_bytes("https://example.invalid/a")

            # _download cache hit, stale cache mismatch, non-SSL error, certifi success, curl missing
            payload = b"cached-payload"
            good_hash = hashlib.sha256(payload).hexdigest()
            dst = root / "dl" / "item.bin"
            dst.parent.mkdir(parents=True)
            dst.write_bytes(payload)
            with mock.patch("urllib.request.urlopen") as m_open:
                self.assertEqual(toolchain._download("https://example.invalid/item", dst, sha256=good_hash), dst)
                m_open.assert_not_called()

            # Stale cache mismatch -> re-downloads
            dst.write_bytes(b"corrupt-cache")
            with mock.patch("urllib.request.urlopen", return_value=_FakeHTTPResponse(payload)), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(toolchain._download("https://example.invalid/item", dst, sha256=good_hash), dst)
            self.assertEqual(dst.read_bytes(), payload)

            # Non-SSL URLError re-raises
            dst2 = root / "dl" / "neterr.bin"
            with mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("offline")), \
                    contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(urllib.error.URLError):
                    toolchain._download("https://example.invalid/item", dst2, sha256=good_hash)

            # SSL error -> certifi fallback succeeds
            dst3 = root / "dl" / "certifi.bin"
            with mock.patch("urllib.request.urlopen", side_effect=ssl_err), \
                    mock.patch.object(toolchain, "_urlopen_certifi", return_value=_FakeHTTPResponse(payload)), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(toolchain._download("https://example.invalid/item", dst3, sha256=good_hash), dst3)

            # SSL error -> certifi fails + no curl -> re-raises
            dst4 = root / "dl" / "nocurl.bin"
            with mock.patch("urllib.request.urlopen", side_effect=ssl_err), \
                    mock.patch.object(toolchain, "_urlopen_certifi", side_effect=urllib.error.URLError("nope")), \
                    mock.patch.object(toolchain, "_find_curl", return_value=None), \
                    contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(urllib.error.URLError):
                    toolchain._download("https://example.invalid/item", dst4, sha256=good_hash)

    def test_paths_shims_env_and_archive_edge_cases(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td) / "tools"
            tdir.mkdir()
            with mock.patch.object(toolchain, "TOOLS", tdir):
                self.assertEqual(toolchain.tools_dir(), tdir)
                self.assertEqual(toolchain.ffdec_jar(), tdir / "ffdec" / "ffdec.jar")
                self.assertEqual(toolchain.haxelib_dir("heaps"), tdir / "haxelib" / "heaps" / "2,1,0")

                # java_bin: local exists vs system fallback vs missing
                jre_bin = tdir / "jre" / platforms.current().jre_bin_rel()
                with mock.patch("shutil.which", return_value="/usr/bin/java"):
                    self.assertEqual(toolchain.java_bin(), Path("/usr/bin/java"))
                with mock.patch("shutil.which", return_value=None):
                    self.assertEqual(toolchain.java_bin(), jre_bin)
                jre_bin.parent.mkdir(parents=True, exist_ok=True)
                jre_bin.write_bytes(b"")
                self.assertEqual(toolchain.java_bin(), jre_bin)

                # ensure_haxelib_shim on POSIX and Windows
                with mock.patch("platform.system", return_value="Linux"):
                    bdir = toolchain.ensure_haxelib_shim()
                    self.assertTrue((bdir / "haxelib").is_file())
                with mock.patch("platform.system", return_value="Windows"):
                    bdir = toolchain.ensure_haxelib_shim()
                    self.assertTrue((bdir / "haxelib.cmd").is_file())

                env = toolchain.haxe_env({"CUSTOM_KEY": "42"})
                self.assertEqual(env["CUSTOM_KEY"], "42")
                self.assertIn("HAXE_STD_PATH", env)

            # _safe_extract_path errors
            dest = Path(td) / "extract"
            dest.mkdir()
            with self.assertRaises(ValueError):
                toolchain._safe_extract_path(dest.resolve(), Path("../escape"), "../escape")
            with mock.patch.object(Path, "is_relative_to", return_value=False):
                with self.assertRaises(ValueError):
                    toolchain._safe_extract_path(dest.resolve(), Path("ok.txt"), "ok.txt")

            # _extract_zip_strip1: empty zip, directory entries, no common top dir
            empty_zip = Path(td) / "empty.zip"
            with zipfile.ZipFile(empty_zip, "w"):
                pass
            toolchain._extract_zip_strip1(empty_zip, dest / "empty")

            flat_zip = Path(td) / "flat.zip"
            with zipfile.ZipFile(flat_zip, "w") as zf:
                zf.writestr("dir1/", "")
                zf.writestr("dir1/a.txt", b"aaa")
                zf.writestr("dir2/b.txt", b"bbb")
            toolchain._extract_zip_strip1(flat_zip, dest / "flat")
            self.assertEqual((dest / "flat" / "dir1" / "a.txt").read_bytes(), b"aaa")
            self.assertEqual((dest / "flat" / "dir2" / "b.txt").read_bytes(), b"bbb")

            # _extract_tar_strip1: empty tar, dir + file + valid relative symlink + absolute symlink error
            empty_tar = Path(td) / "empty.tar.gz"
            with tarfile.open(empty_tar, "w:gz"):
                pass
            toolchain._extract_tar_strip1(empty_tar, dest / "tempty")

            good_tar = Path(td) / "good.tar.gz"
            with tarfile.open(good_tar, "w:gz") as tf:
                d_info = tarfile.TarInfo("top/sub")
                d_info.type = tarfile.DIRTYPE
                tf.addfile(d_info)

                f_data = b"hello-tar"
                f_info = tarfile.TarInfo("top/sub/file.txt")
                f_info.size = len(f_data)
                f_info.mode = 0o644
                tf.addfile(f_info, io.BytesIO(f_data))

                s_info = tarfile.TarInfo("top/sub/link.txt")
                s_info.type = tarfile.SYMTYPE
                s_info.linkname = "file.txt"
                tf.addfile(s_info)

                other = tarfile.TarInfo("other/ignored.txt")
                other.size = 1
                tf.addfile(other, io.BytesIO(b"x"))

            tar_dest = dest / "tgood"
            toolchain._extract_tar_strip1(good_tar, tar_dest)
            self.assertEqual((tar_dest / "sub" / "file.txt").read_bytes(), b"hello-tar")
            self.assertFalse((tar_dest / "ignored.txt").exists())
            # Extract again to hit existing symlink overwrite branch on POSIX
            toolchain._extract_tar_strip1(good_tar, tar_dest)

            abs_sym_tar = Path(td) / "abssym.tar.gz"
            with tarfile.open(abs_sym_tar, "w:gz") as tf:
                first = tarfile.TarInfo("top/ok.txt")
                first.size = 2
                tf.addfile(first, io.BytesIO(b"ok"))
                sym = tarfile.TarInfo("top/abs")
                sym.type = tarfile.SYMTYPE
                sym.linkname = "/etc/passwd"
                tf.addfile(sym)
            with self.assertRaises(ValueError):
                toolchain._extract_tar_strip1(abs_sym_tar, dest / "tabs")

    def test_ensure_ui_fonts_missing_weights_and_ensure_haxe_toolchain_doctor(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tdir = root / "tools"
            dl_dir = tdir / "downloads"
            fonts = tdir / "fonts" / "bespoke-sans"

            # Bespoke zip missing expected weights
            incomplete_zip = root / "incomplete.zip"
            with zipfile.ZipFile(incomplete_zip, "w") as zf:
                zf.writestr("Bespoke/BespokeSans-Regular.otf", b"reg")

            def _dl_incomplete(_url, dst, sha256=None):
                del sha256
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(incomplete_zip.read_bytes())
                return dst

            with mock.patch.object(toolchain, "BESPOKE_DIR", fonts), \
                    mock.patch.object(toolchain, "DOWNLOADS", dl_dir), \
                    mock.patch.object(toolchain, "_download", side_effect=_dl_incomplete), \
                    contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertIsNone(toolchain.ensure_ui_fonts())
            self.assertIn("did not contain the expected weights", out.getvalue())

            # Helper zip/tar builders for ensure_toolchain
            def _make_fake_download(url: str, dst: Path, sha256: str | None = None) -> Path:
                del url, sha256
                dst.parent.mkdir(parents=True, exist_ok=True)
                if dst.name.endswith(".zip"):
                    with zipfile.ZipFile(dst, "w") as zf:
                        if "haxe-" in dst.name:
                            zf.writestr("haxe-4.3.7/haxe.exe", b"exe")
                        elif "temurin" in dst.name:
                            zf.writestr("jdk-21/bin/java.exe", b"java")
                        elif "ffdec" in dst.name:
                            zf.writestr("ffdec.jar", b"jar")
                        else:
                            zf.writestr("pkg/haxelib.json", b"{}")
                else:
                    with tarfile.open(dst, "w:gz") as tf:
                        data = b"int gc;"
                        info = tarfile.TarInfo("top/src/gc.c")
                        info.size = len(data)
                        tf.addfile(info, io.BytesIO(data))
                return dst

            adoptium_meta = json.dumps([
                {"binary": {"package": {"link": "https://example.invalid/jre.tar.gz", "checksum": "a" * 64}}}
            ]).encode("utf-8")

            # Linux ensure_toolchain path
            lin_tools = root / "lin_tools"
            lin_plat = platforms.get_platform("Linux", "x86_64")

            def _fake_tar_run(cmd, check=False):
                del check
                dest_dir = Path(cmd[cmd.index("-C") + 1])
                if dest_dir.name == "haxe":
                    (dest_dir / "haxe").write_bytes(b"bin")
                elif dest_dir.name == "hashlink-src":
                    (dest_dir / "src").mkdir(parents=True, exist_ok=True)
                    (dest_dir / "src" / "gc.c").write_bytes(b"gc")
                elif dest_dir.name == "jre":
                    (dest_dir / "bin").mkdir(parents=True, exist_ok=True)
                    (dest_dir / "bin" / "java").write_bytes(b"java")
                return mock.Mock(returncode=0)

            with mock.patch.object(toolchain, "TOOLS", lin_tools), \
                    mock.patch.object(toolchain, "DOWNLOADS", lin_tools / "downloads"), \
                    mock.patch.object(platforms, "current", return_value=lin_plat), \
                    mock.patch("platform.system", return_value="Linux"), \
                    mock.patch("platform.machine", return_value="x86_64"), \
                    mock.patch("shutil.which", return_value=None), \
                    mock.patch.object(toolchain, "_download", side_effect=_make_fake_download), \
                    mock.patch.object(toolchain, "_fetch_bytes", return_value=adoptium_meta), \
                    mock.patch("subprocess.run", side_effect=_fake_tar_run):
                res = toolchain.ensure_toolchain()
            self.assertTrue(res["haxe"].exists())
            self.assertTrue(res["ffdec"].exists())
            self.assertTrue((res["hashlink_src"] / "src" / "gc.c").exists())

            # Windows ensure_toolchain path (zip haxe, _extract_tar_strip1 hashlink, hldx, zip JRE)
            win_tools = root / "win_tools"
            win_plat = platforms.get_platform("Windows", "AMD64")
            with mock.patch.object(toolchain, "TOOLS", win_tools), \
                    mock.patch.object(toolchain, "DOWNLOADS", win_tools / "downloads"), \
                    mock.patch.object(platforms, "current", return_value=win_plat), \
                    mock.patch("platform.system", return_value="Windows"), \
                    mock.patch("platform.machine", return_value="arm64"), \
                    mock.patch("shutil.which", return_value=None), \
                    mock.patch.object(toolchain, "_download", side_effect=_make_fake_download), \
                    mock.patch.object(toolchain, "_fetch_bytes", return_value=adoptium_meta):
                res_w = toolchain.ensure_toolchain()
            self.assertTrue(res_w["haxe"].exists())
            self.assertTrue((win_tools / "haxelib" / "hldx" / "1,15,0").is_dir())
            self.assertTrue((win_tools / "jre" / "bin" / "java.exe").is_file())

            # doctor() with haxe present (success + failure) and clang fallback
            with mock.patch.object(toolchain, "TOOLS", lin_tools), \
                    mock.patch.object(toolchain, "BESPOKE_DIR", lin_tools / "fonts"), \
                    mock.patch.object(platforms, "current", return_value=lin_plat), \
                    mock.patch("subprocess.check_output", return_value="4.3.7\n"), \
                    mock.patch("shutil.which", side_effect=lambda name: None if name == "clang" else "/usr/bin/cc"):
                doc = toolchain.doctor()
            self.assertEqual(doc["haxe_version"], "4.3.7")
            self.assertEqual(doc["clang"], "/usr/bin/cc")

            with mock.patch.object(toolchain, "TOOLS", lin_tools), \
                    mock.patch.object(toolchain, "BESPOKE_DIR", lin_tools / "fonts"), \
                    mock.patch.object(platforms, "current", return_value=lin_plat), \
                    mock.patch("subprocess.check_output", side_effect=OSError("bad haxe")):
                doc_err = toolchain.doctor()
            self.assertIsNone(doc_err["haxe_version"])


# ============================================================================
# 3. pipeline/platforms/macos.py
# ============================================================================


class TestMacOSPlatformGaps(unittest.TestCase):
    def test_brew_helpers_compilers_paths_and_flags(self) -> None:
        with mock.patch.object(Path, "exists", return_value=True):
            self.assertEqual(macos_plat._brew_root(), "/opt/homebrew")
            self.assertEqual(macos_plat._brew_prefix("sdl2"), Path("/opt/homebrew/opt/sdl2"))
        with mock.patch.object(Path, "exists", return_value=False):
            self.assertEqual(macos_plat._brew_root(), "/usr/local")
            self.assertIsNone(macos_plat._brew_prefix("sdl2"))

        mac_arm = platforms.get_platform("Darwin", "arm64")
        mac_x64 = platforms.get_platform("Darwin", "x86_64")
        self.assertEqual(mac_arm.c_compiler(), "clang")
        self.assertEqual(mac_arm.cxx_compiler(), "clang++")
        self.assertEqual(mac_arm.haxe_archive_name("4.3.7"), "haxe-4.3.7-osx.tar.gz")
        self.assertEqual(mac_arm.jre_bin_rel(), Path("Contents") / "Home" / "bin" / "java")
        self.assertTrue(str(mac_arm.default_data_dir()).endswith("DopamineBH"))
        self.assertTrue(any("Steam" in str(p) for p in mac_arm.steam_roots()))
        self.assertIn("SDL2", mac_arm.sdl2_cflags()[0])

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("DOPAMINE_PORTABLE_BUILD", None)
            self.assertIn("-mcpu=native", mac_arm.hashlink_base_flags(Path("/tmp/hl"), "arm64"))
            self.assertNotIn("-mcpu=native", mac_x64.hashlink_base_flags(Path("/tmp/hl"), "x86_64"))
            self.assertIn("-mcpu=native", mac_arm.native_compile_flags(Path("/tmp/hl"), Path("/tmp/nat")))
            self.assertIn("-mcpu=native", mac_arm.hlc_compile_flags(Path("/tmp/c"), Path("/tmp/hl"), "clang"))
            self.assertNotIn("-mcpu=native", mac_x64.native_compile_flags(Path("/tmp/hl"), Path("/tmp/nat")))
            self.assertNotIn("-mcpu=native", mac_x64.hlc_compile_flags(Path("/tmp/c"), Path("/tmp/hl"), "clang"))

        with mock.patch.dict(os.environ, {"DOPAMINE_PORTABLE_BUILD": "1"}):
            self.assertNotIn("-mcpu=native", mac_arm.hashlink_base_flags(Path("/tmp/hl"), "arm64"))
            self.assertNotIn("-mcpu=native", mac_arm.native_compile_flags(Path("/tmp/hl"), Path("/tmp/nat")))
            self.assertNotIn("-mcpu=native", mac_arm.hlc_compile_flags(Path("/tmp/c"), Path("/tmp/hl"), "clang"))

        self.assertIn("-fobjc-arc", mac_arm.test_native_flags(Path("/tmp/nat")))

    def test_build_native_helpers_link_flags_and_launch_env(self) -> None:
        mac = platforms.get_platform("Darwin", "arm64")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            out_dir = root / "out"
            native_dir = root / "native"
            cmds: list[list[str]] = []

            def _run(cmd: list[str], cwd: Path | None = None):
                del cwd
                cmds.append(cmd)
                out_file = Path(cmd[cmd.index("-o") + 1])
                out_file.parent.mkdir(parents=True, exist_ok=True)
                out_file.write_bytes(b"mach-o")

            helpers = mac.build_native_helpers(out_dir, native_dir, _run, cwd=root)
            self.assertEqual(len(cmds), 2)
            self.assertIn("fre_shim", helpers)
            self.assertIn("audio_helper", helpers)
            self.assertIn("-dynamiclib", cmds[0])
            self.assertIn("x86_64", cmds[1])

            # link_flags picks up built Adobe AIR_64 and brew opt lib dirs
            fake_brew_pkg = root / "brew" / "opt" / "sdl2"
            (fake_brew_pkg / "lib").mkdir(parents=True)
            with mock.patch.object(macos_plat, "_brew_prefix", side_effect=lambda p: fake_brew_pkg if p == "sdl2" else None):
                lflags = mac.link_flags(out_dir)
            self.assertIn(str(helpers["fre_shim"]), lflags)
            self.assertIn(f"-L{fake_brew_pkg / 'lib'}", lflags)

            # launch_env_extras with SteamAir framework present and non-metal renderer
            res_dir = root / "resources"
            steam_fw = (
                res_dir / "META-INF" / "AIR" / "extensions" / "SteamAir"
                / "META-INF" / "ANE" / "MacOS-x86-64" / "SteamAir.framework"
            )
            steam_fw.mkdir(parents=True)
            env = {"DYLD_FALLBACK_LIBRARY_PATH": "/existing/lib"}
            mac.launch_env_extras(
                res_dir, out_dir, env, offline=False,
                cfg={"renderer": "opengl", "macos": {"metalHud": True}},
            )
            self.assertIn(str(steam_fw), env["DYLD_FALLBACK_LIBRARY_PATH"])
            self.assertIn("/existing/lib", env["DYLD_FALLBACK_LIBRARY_PATH"])
            self.assertNotIn("MTL_HUD_ENABLED", env)


# ============================================================================
# 4. pipeline/platforms/windows.py
# ============================================================================


class TestWindowsPlatformGaps(unittest.TestCase):
    def test_clang64_find_tool_sysroot_and_steam_roots(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            mingw = root / "clang64"
            bin_dir = mingw / "bin"
            (mingw / "include").mkdir(parents=True)
            (mingw / "lib").mkdir(parents=True)
            bin_dir.mkdir(parents=True)
            clang_exe = bin_dir / "clang.exe"
            clang_exe.write_bytes(b"")

            with mock.patch.dict(os.environ, {"MINGW_PREFIX": str(mingw)}):
                self.assertEqual(windows_plat._clang64_bin(), bin_dir)

            with mock.patch.dict(os.environ, {"CUSTOM_TOOL": "/custom/clang"}):
                self.assertEqual(windows_plat._find_tool("CUSTOM_TOOL", ("clang",), "clang"), "/custom/clang")

            with mock.patch.dict(os.environ, {"MINGW_PREFIX": str(mingw)}, clear=False), \
                    mock.patch("shutil.which", return_value=None):
                os.environ.pop("TEST_NO_ENV", None)
                self.assertEqual(
                    windows_plat._find_tool("TEST_NO_ENV", ("clang",), "fallback"),
                    str(clang_exe),
                )
                self.assertEqual(
                    windows_plat._find_tool("TEST_NO_ENV", ("missing",), "fallback"),
                    "fallback",
                )

            win = platforms.get_platform("Windows", "AMD64")
            with mock.patch.object(win, "c_compiler", return_value=str(clang_exe)):
                self.assertEqual(win._sysroot_dir(), mingw)
            with mock.patch.object(win, "c_compiler", return_value="clang"), \
                    mock.patch.object(windows_plat, "_clang64_bin", return_value=bin_dir):
                self.assertEqual(win._sysroot_dir(), mingw)
            with mock.patch.object(win, "c_compiler", return_value="clang"), \
                    mock.patch.object(windows_plat, "_clang64_bin", return_value=None):
                self.assertIsNone(win._sysroot_dir())

            # steam_roots on win32 (winreg hit + winreg OSError) and non-win32
            wr = _make_fake_winreg({"SteamPath": r"D:\Games\Steam"})
            with mock.patch.object(sys, "platform", "win32"), \
                    mock.patch.dict(sys.modules, {"winreg": wr}):
                roots = win.steam_roots()
            self.assertEqual(roots[0], Path(r"D:\Games\Steam"))

            wr_err = _make_fake_winreg(open_err=OSError("no key"))
            with mock.patch.object(sys, "platform", "win32"), \
                    mock.patch.dict(sys.modules, {"winreg": wr_err}):
                self.assertEqual(len(win.steam_roots()), 2)

    def test_flags_helpers_link_flags_and_launch_env(self) -> None:
        win = platforms.get_platform("Windows", "AMD64")
        self.assertTrue(win.cxx_compiler())
        self.assertTrue(win.archiver())
        self.assertEqual(win.haxe_archive_name("4.3.7"), "haxe-4.3.7-win64.zip")
        self.assertEqual(win.jre_bin_rel(), Path("bin") / "java.exe")
        self.assertEqual(win.sdl2_cflags(), [])
        self.assertEqual(win.hashlink_ui_sources(Path("/tmp/hl")), [Path("/tmp/hl/libs/ui/ui_win.c")])
        self.assertTrue(str(win.default_data_dir()).endswith("DopamineBH"))
        self.assertIn("-lws2_32", win.test_native_flags(Path("/tmp/nat")))

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sysroot = root / "sysroot"
            lib_dir = sysroot / "lib"
            lib_dir.mkdir(parents=True)
            (sysroot / "include").mkdir()

            with mock.patch.object(win, "_sysroot_dir", return_value=sysroot), \
                    mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("DOPAMINE_PORTABLE_BUILD", None)
                bf = win.hashlink_base_flags(Path("/tmp/hl"), "x86_64")
                self.assertIn("-march=native", bf)
                self.assertIn(f"-I{sysroot / 'include'}", bf)
                self.assertIn("-march=native", win.native_compile_flags(Path("/tmp/hl"), Path("/tmp/nat")))
                self.assertIn("-Wno-everything", win.hlc_compile_flags(Path("/tmp/c"), Path("/tmp/hl"), "clang"))
                self.assertIn("-w", win.hlc_compile_flags(Path("/tmp/c"), Path("/tmp/hl"), "gcc"))

            with mock.patch.dict(os.environ, {"DOPAMINE_PORTABLE_BUILD": "1", "DOPAMINE_KEEP_SYMBOLS": "1"}):
                self.assertNotIn("-march=native", win.hashlink_base_flags(Path("/tmp/hl"), "x86_64"))
                self.assertNotIn("-march=native", win.native_compile_flags(Path("/tmp/hl"), Path("/tmp/nat")))
                self.assertNotIn("-march=native", win.hlc_compile_flags(Path("/tmp/c"), Path("/tmp/hl"), "clang"))
                self.assertNotIn("-Wl,--strip-all", win.link_prefix_flags())

            # build_native_helpers
            out_dir = root / "out"
            cmds: list[list[str]] = []

            def _run(cmd: list[str], cwd: Path | None = None):
                del cwd
                cmds.append(cmd)

            helpers = win.build_native_helpers(out_dir, root / "native", _run, cwd=root)
            self.assertEqual(len(cmds), 1)
            self.assertEqual(helpers["fre_shim"], out_dir / "Adobe AIR.dll")
            self.assertEqual(helpers["fre_implib"], out_dir / "libAdobeAIR.dll.a")

            # link_flags: implib vs dll fallback, and static vs dynamic sysroot libs
            (out_dir / "Adobe AIR.dll").write_bytes(b"dll")
            with mock.patch.object(win, "_sysroot_dir", return_value=sysroot):
                dyn_flags = win.link_flags(out_dir)
            self.assertIn(str(out_dir / "Adobe AIR.dll"), dyn_flags)
            self.assertIn("-lpng", dyn_flags)
            self.assertIn("-lc++", dyn_flags)

            (out_dir / "libAdobeAIR.dll.a").write_bytes(b"implib")
            for name in ("libpng.a", "libz.a", "libturbojpeg.a", "libuv.a", "libc++.a"):
                (lib_dir / name).write_bytes(b"a")
            with mock.patch.object(win, "_sysroot_dir", return_value=sysroot):
                stat_flags = win.link_flags(out_dir)
            self.assertIn(str(out_dir / "libAdobeAIR.dll.a"), stat_flags)
            self.assertIn("-Wl,--allow-multiple-definition", stat_flags)
            self.assertIn("-Wl,-Bstatic", stat_flags)

            # launch_env_extras with _clang64_bin and below-normal priority
            env: dict[str, str] = {}
            with mock.patch.object(windows_plat, "_clang64_bin", return_value=sysroot / "bin"):
                win.launch_env_extras(
                    root, out_dir, env, offline=True,
                    cfg={"windows": {"gcThreadPriority": "below-normal"}},
                )
            self.assertIn(str(sysroot / "bin"), env["PATH"])
            self.assertEqual(env["HL_GC_THREAD_PRIORITY"], "-1")


# ============================================================================
# 5. pipeline/platforms/linux.py
# ============================================================================


class TestLinuxPlatformGaps(unittest.TestCase):
    def test_brew_flatpak_lib_and_tool_discovery(self) -> None:
        with mock.patch.object(paths, "is_flatpak", return_value=True):
            self.assertEqual(linux_plat._system_lib_dirs()[0], Path("/app/lib"))

        with tempfile.TemporaryDirectory() as td:
            brew = Path(td) / "brew"
            (brew / "bin").mkdir(parents=True)
            (brew / "lib" / "pkgconfig").mkdir(parents=True)
            (brew / "share" / "pkgconfig").mkdir(parents=True)
            (brew / "opt" / "libpng" / "lib" / "pkgconfig").mkdir(parents=True)
            (brew / "opt" / "libpng" / "include").mkdir(parents=True)
            (brew / "opt" / "libpng" / "lib").mkdir(parents=True, exist_ok=True)
            (brew / "include").mkdir(parents=True)
            tool = brew / "bin" / "mytool"
            tool.write_text("#!/bin/sh\n", encoding="utf-8")
            tool.chmod(0o755)

            with mock.patch.dict(os.environ, {"HOMEBREW_PREFIX": str(brew), "PKG_CONFIG_PATH": "/existing/pc"}):
                self.assertEqual(linux_plat._linuxbrew_root(), brew)
                self.assertEqual(linux_plat._linuxbrew_opt("libpng"), brew / "opt" / "libpng")
                pc_env = linux_plat._linuxbrew_pkgconfig_env()
                self.assertIn(str(brew / "lib" / "pkgconfig"), pc_env["PKG_CONFIG_PATH"])
                self.assertIn(str(brew / "opt" / "libpng" / "lib" / "pkgconfig"), pc_env["PKG_CONFIG_PATH"])

                with mock.patch("shutil.which", return_value=None):
                    self.assertEqual(linux_plat._find_tool("mytool"), str(tool))
                    self.assertIsNone(linux_plat._find_tool("nonexistent_tool_xyz"))

            # When no brew exists
            with mock.patch.object(linux_plat, "_linuxbrew_root", return_value=None):
                self.assertIsNone(linux_plat._linuxbrew_opt("libpng"))

            # _system_linkable_lib & _find_system_versioned_so
            fake_syslib = Path(td) / "syslib"
            fake_syslib.mkdir()
            (fake_syslib / "libGL.so.1").write_bytes(b"so")
            with mock.patch.object(linux_plat, "_system_lib_dirs", return_value=(fake_syslib,)):
                self.assertFalse(linux_plat._system_linkable_lib("GL"))
                self.assertEqual(linux_plat._find_system_versioned_so("libGL.so.1"), fake_syslib / "libGL.so.1")
                self.assertIsNone(linux_plat._find_system_versioned_so("libMissing.so.0"))

            # Flatpak pkgconfig branch
            orig_is_dir = Path.is_dir
            with mock.patch.object(paths, "is_flatpak", return_value=True), \
                    mock.patch.object(linux_plat, "_linuxbrew_root", return_value=None), \
                    mock.patch.object(Path, "is_dir", lambda self_p: self_p.as_posix().startswith("/app/") or orig_is_dir(self_p)):
                fp_env = linux_plat._linuxbrew_pkgconfig_env()
                self.assertIn(str(Path("/app/lib/pkgconfig")), fp_env["PKG_CONFIG_PATH"])

    def test_flatpak_steam_guard_probe_policy_messages_and_actions(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            home = root / "home"
            home.mkdir()
            runtime_dir = root / "run"
            runtime_dir.mkdir()

            # _current_flatpak_app_id
            self.assertEqual(linux_plat._current_flatpak_app_id({"FLATPAK_ID": "org.test.App"}), "org.test.App")
            fp_info = root / "flatpak-info"
            self.assertIsNone(linux_plat._current_flatpak_app_id({}, flatpak_info=fp_info))
            fp_info.write_text("[Application]\nname=io.dopamine.BH\n", encoding="utf-8")
            self.assertEqual(linux_plat._current_flatpak_app_id({}, flatpak_info=fp_info), "io.dopamine.BH")
            fp_info.write_text("[Runtime]\nname=org.freedesktop.Platform\n", encoding="utf-8")
            self.assertEqual(linux_plat._current_flatpak_app_id({}, flatpak_info=fp_info), "flatpak")

            # _resolve_steam_client_lib
            self.assertEqual(
                linux_plat._resolve_steam_client_lib({"DOPAMINE_BH_STEAM_SO": "/custom/steamclient.so"}, home),
                Path("/custom/steamclient.so"),
            )
            self.assertIsNone(linux_plat._resolve_steam_client_lib({}, None))
            self.assertIsNone(linux_plat._resolve_steam_client_lib({}, home))
            fp_lib = home / ".var/app" / linux_plat.FLATPAK_STEAM_APP_ID / ".local/share/Steam/linux64/steamclient.so"
            fp_lib.parent.mkdir(parents=True)
            fp_lib.write_bytes(b"so")
            self.assertEqual(linux_plat._resolve_steam_client_lib({}, home), fp_lib)

            # _pid_namespace_of error path
            self.assertIsNone(linux_plat._pid_namespace_of(999999999))

            # _flatpak_steam_pid_namespaces: missing dir, bad json, other app, live Steam
            self.assertEqual(linux_plat._flatpak_steam_pid_namespaces(runtime_dir), [])
            fp_dir = runtime_dir / ".flatpak"
            (fp_dir / "bad").mkdir(parents=True)
            (fp_dir / "bad" / "info").write_text("name=com.valvesoftware.Steam\n", encoding="utf-8")
            (fp_dir / "bad" / "bwrapinfo.json").write_text("{broken", encoding="utf-8")

            (fp_dir / "other").mkdir()
            (fp_dir / "other" / "info").write_text("name=org.other.App\n", encoding="utf-8")
            (fp_dir / "other" / "bwrapinfo.json").write_text('{"pid-namespace": 100, "child-pid": 1}', encoding="utf-8")

            (fp_dir / "steam").mkdir()
            (fp_dir / "steam" / "info").write_text("[Application]\nname=com.valvesoftware.Steam\n", encoding="utf-8")
            (fp_dir / "steam" / "bwrapinfo.json").write_text('{"pid-namespace": 4242, "child-pid": 777}', encoding="utf-8")
            with mock.patch.object(linux_plat, "_pid_namespace_of", side_effect=lambda p: 4242 if p == 777 else 1111):
                self.assertEqual(linux_plat._flatpak_steam_pid_namespaces(runtime_dir), [4242])

            # _resolve_host_steam_helper
            client_dir = root / "client"
            client_dir.mkdir()
            helper = client_dir / "dopamine-steam-helper"
            self.assertIsNone(linux_plat._resolve_host_steam_helper({}, client_dir))
            helper.write_text("#!/bin/sh\n", encoding="utf-8")
            helper.chmod(0o755)
            with mock.patch("shutil.which", return_value=None):
                self.assertIsNone(linux_plat._resolve_host_steam_helper({}, client_dir))
                self.assertEqual(
                    linux_plat._resolve_host_steam_helper({"DOPAMINE_STEAM_HELPER_DIRECT": "1"}, client_dir),
                    helper,
                )
            with mock.patch("shutil.which", return_value="/usr/bin/flatpak-spawn"):
                self.assertEqual(linux_plat._resolve_host_steam_helper({}, client_dir), helper)

            # probe_steam_client inside own Flatpak sandbox with host helper
            with mock.patch.object(linux_plat, "_pid_namespace_of", side_effect=lambda p: 4242 if p == 777 else 1111), \
                    mock.patch("shutil.which", return_value="/usr/bin/flatpak-spawn"):
                probe = linux_plat.probe_steam_client(
                    {
                        "HOME": str(home),
                        "XDG_RUNTIME_DIR": str(runtime_dir),
                        "FLATPAK_ID": "io.dopamine.BH",
                    },
                    client_dir=client_dir,
                )
            self.assertTrue(probe.lib_is_flatpak)
            self.assertTrue(probe.flatpak_steam_running)
            self.assertTrue(probe.flatpak_pid_isolated)
            self.assertTrue(probe.self_pid_isolated)
            self.assertEqual(probe.host_steam_helper, helper)

            # Policy matrix + message generation + _apply_flatpak_steam_action
            p_fp_iso = linux_plat.SteamClientProbe(fp_lib, True, True, True)
            self.assertEqual(linux_plat.flatpak_steam_policy(p_fp_iso, "official"), "offline")
            self.assertEqual(linux_plat.flatpak_steam_policy(p_fp_iso, "p2p"), "abort")

            p_self_helper_fp_stopped = linux_plat.SteamClientProbe(
                fp_lib, True, False, False, "io.dopamine.BH", True, helper
            )
            self.assertEqual(linux_plat.flatpak_steam_policy(p_self_helper_fp_stopped, "official"), "warn")

            p_self_helper_ok = linux_plat.SteamClientProbe(
                Path("/usr/lib/steamclient.so"), False, False, False, "io.dopamine.BH", True, helper
            )
            self.assertEqual(linux_plat.flatpak_steam_policy(p_self_helper_ok, "official"), "proceed")

            p_self_no_helper_lib = linux_plat.SteamClientProbe(
                Path("/usr/lib/steamclient.so"), False, False, False, "io.dopamine.BH", True, None
            )
            self.assertEqual(linux_plat.flatpak_steam_policy(p_self_no_helper_lib, "official"), "offline")
            self.assertEqual(linux_plat.flatpak_steam_policy(p_self_no_helper_lib, "p2p"), "abort")

            p_self_no_lib = linux_plat.SteamClientProbe(None, False, False, False, "io.dopamine.BH", True, None)
            self.assertEqual(linux_plat.flatpak_steam_policy(p_self_no_lib, "official"), "warn")

            p_fp_lib_stopped = linux_plat.SteamClientProbe(fp_lib, True, False, False)
            self.assertEqual(linux_plat.flatpak_steam_policy(p_fp_lib_stopped, "official"), "warn")

            p_native = _helpers.native_steam_probe()
            self.assertEqual(linux_plat.flatpak_steam_policy(p_native, "official"), "proceed")

            # Verify all 4 message branches and actions
            self.assertIn("dopamine-steam-helper", linux_plat._flatpak_steam_message(p_self_no_helper_lib))
            self.assertIn("no accessible steamclient.so", linux_plat._flatpak_steam_message(p_self_no_lib))
            self.assertIn("flatpak kill", linux_plat._flatpak_steam_message(p_fp_iso))
            self.assertIn("not running", linux_plat._flatpak_steam_message(p_fp_lib_stopped))

            env: dict[str, str] = {}
            linux_plat._apply_flatpak_steam_action("proceed", p_native, env)
            self.assertEqual(env, {})
            with contextlib.redirect_stderr(io.StringIO()) as err:
                linux_plat._apply_flatpak_steam_action("warn", p_fp_lib_stopped, env)
            self.assertIn("steam guard:", err.getvalue())

            with contextlib.redirect_stderr(io.StringIO()):
                linux_plat._apply_flatpak_steam_action("offline", p_fp_iso, env)
            self.assertEqual(env["DOPAMINE_ONLINE_MODE"], "offline")
            self.assertEqual(env["DOPAMINE_STEAM_P2P"], "0")

            with self.assertRaises(LaunchBlocked):
                linux_plat._apply_flatpak_steam_action("abort", p_fp_iso, env)
            with self.assertRaises(ValueError):
                linux_plat._apply_flatpak_steam_action("invalid", p_fp_iso, env)

    def test_hybrid_gpu_discovery_and_prime_offload(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sysfs = root / "sys"
            udev = root / "udev"
            # Missing dirs return empty
            self.assertEqual(_helpers.REAL_LIST_DRM_GPUS(sysfs, udev), [])

            drm = sysfs / "class" / "drm"
            # card0: Intel iGPU
            c0 = drm / "card0"
            (c0 / "device").mkdir(parents=True)
            (c0 / "device" / "uevent").write_text(
                "DRIVER=i915\nPCI_CLASS=30000\nPCI_ID=8086:A7A0\nPCI_SLOT_NAME=0000:00:02.0\n",
                encoding="utf-8",
            )
            (c0 / "dev").write_text("226:0\n", encoding="utf-8")

            # card1: AMD dGPU tagged by switcheroo
            c1 = drm / "card1"
            (c1 / "device").mkdir(parents=True)
            (c1 / "device" / "uevent").write_text(
                "DRIVER=amdgpu\nPCI_CLASS=30200\nPCI_ID=1002:744C\nPCI_SLOT_NAME=0000:03:00.0\n",
                encoding="utf-8",
            )
            (c1 / "dev").write_text("226:1\n", encoding="utf-8")

            # card2: non-PCI simpledrm (skipped)
            c2 = drm / "card2"
            (c2 / "device").mkdir(parents=True)
            (c2 / "device" / "uevent").write_text("DRIVER=simpledrm\n", encoding="utf-8")

            # card3: NVIDIA dGPU + duplicate slot card4
            c3 = drm / "card3"
            (c3 / "device").mkdir(parents=True)
            (c3 / "device" / "uevent").write_text(
                "DRIVER=nvidia\nPCI_CLASS=30200\nPCI_ID=10DE:28A0\nPCI_SLOT_NAME=0000:01:00.0\n",
                encoding="utf-8",
            )
            (c3 / "dev").write_text("226:3\n", encoding="utf-8")

            tag_dir = udev / "tags" / linux_plat.SWITCHEROO_DISCRETE_TAG
            tag_dir.mkdir(parents=True)
            if os.name == "nt":
                # ':' is an NTFS Alternate Data Stream separator on Windows; mock tag_dir.iterdir()
                orig_iterdir = Path.iterdir
                fake_tags = [mock.Mock(name="c226:1"), mock.Mock(name="+drm:card0-DP-1")]
                fake_tags[0].name = "c226:1"
                fake_tags[1].name = "+drm:card0-DP-1"

                def _iterdir(p: Path):
                    if p == tag_dir:
                        return iter(fake_tags)
                    return orig_iterdir(p)

                with mock.patch.object(Path, "iterdir", _iterdir):
                    gpus = _helpers.REAL_LIST_DRM_GPUS(sysfs, udev)
            else:
                (tag_dir / "c226:1").write_text("", encoding="utf-8")
                (tag_dir / "+drm:card0-DP-1").write_text("", encoding="utf-8")
                gpus = _helpers.REAL_LIST_DRM_GPUS(sysfs, udev)
            self.assertEqual([g.card for g in gpus], ["card0", "card1", "card3"])
            self.assertEqual(gpus[0].vendor_name, "Intel")
            self.assertEqual(gpus[1].vendor_name, "AMD")
            self.assertEqual(gpus[2].vendor_name, "NVIDIA")
            self.assertEqual(
                linux_plat.DrmGpu("card9", "0000:05:00.0", "1234:5678", "xe", True).vendor_name,
                "PCI 1234",
            )

            # _is_discrete_gpu Intel Arc vs untagged amdgpu
            self.assertTrue(linux_plat._is_discrete_gpu("xe", "0000:03:00.0", "", set()))
            self.assertFalse(linux_plat._is_discrete_gpu("amdgpu", "0000:03:00.0", "", set()))

            # pick_dedicated_gpu
            self.assertIsNone(linux_plat.pick_dedicated_gpu([gpus[0]]))
            self.assertIsNone(linux_plat.pick_dedicated_gpu([gpus[1], gpus[2]]))
            chosen = linux_plat.pick_dedicated_gpu(gpus)
            self.assertEqual(chosen, gpus[2])  # min slot 0000:01:00.0

            # prime_offload_env NVIDIA vs Mesa
            self.assertEqual(linux_plat.prime_offload_env(gpus[2])["__GLX_VENDOR_LIBRARY_NAME"], "nvidia")
            self.assertEqual(linux_plat.prime_offload_env(gpus[1])["DRI_PRIME"], "pci-0000_03_00_0")

            # _apply_gpu_offload branches
            env_off: dict[str, str] = {}
            linux_plat._apply_gpu_offload(env_off, prefer_dedicated=False)
            self.assertEqual(env_off, {})

            env_preset = {"DRI_PRIME": "1"}
            with contextlib.redirect_stdout(io.StringIO()) as out:
                linux_plat._apply_gpu_offload(env_preset, prefer_dedicated=True)
            self.assertIn("keeping the GPU", out.getvalue())

            env_hybrid: dict[str, str] = {}
            with mock.patch.object(linux_plat, "list_drm_gpus", return_value=[gpus[0], gpus[1]]), \
                    contextlib.redirect_stdout(io.StringIO()) as out:
                linux_plat._apply_gpu_offload(env_hybrid, prefer_dedicated=True)
            self.assertEqual(env_hybrid["DRI_PRIME"], "pci-0000_03_00_0")
            self.assertIn("PRIME render offload", out.getvalue())

    def test_flags_wine_helper_shims_linker_and_launch_extras(self) -> None:
        lin = platforms.get_platform("Linux", "x86_64")
        self.assertTrue(lin.cxx_compiler())
        self.assertTrue(str(lin.default_data_dir()).endswith("DopamineBH"))
        self.assertEqual(lin.haxe_archive_name("4.3.7"), "haxe-4.3.7-linux64.tar.gz")
        self.assertEqual(lin.jre_bin_rel(), Path("bin") / "java")
        self.assertEqual(lin.link_prefix_flags(), [])
        self.assertIn("-D_GNU_SOURCE", lin.test_native_flags(Path("/tmp/nat")))

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            brew = root / "brew"
            (brew / "include" / "SDL2").mkdir(parents=True)
            (brew / "opt" / "libpng" / "include").mkdir(parents=True)
            (brew / "opt" / "libpng" / "lib").mkdir(parents=True)
            (brew / "opt" / "sdl2-compat" / "include" / "SDL2").mkdir(parents=True)

            # hashlink_base_flags & native_compile_flags with flatpak + brew
            orig_is_dir = Path.is_dir
            with mock.patch.object(paths, "is_flatpak", return_value=True), \
                    mock.patch.object(linux_plat, "_linuxbrew_root", return_value=brew), \
                    mock.patch.object(Path, "is_dir", lambda p: p.as_posix() in ("/app/include", "/app/lib") or orig_is_dir(p)):
                bf = lin.hashlink_base_flags(root / "hl", "x86_64")
                self.assertIn("-I/app/include", bf)
                self.assertIn(str(brew / "include"), bf)
                self.assertIn(str(brew / "opt" / "libpng" / "include"), bf)
                nf = lin.native_compile_flags(root / "hl", root / "nat")
                self.assertIn("-I/app/include", nf)
                self.assertIn(str(brew / "include"), nf)

            # sdl2_cflags: pkg-config error -> fallback to brew SDL2 + gcc -Wno-int-conversion
            with mock.patch.object(linux_plat, "_find_tool", return_value="/usr/bin/pkg-config"), \
                    mock.patch("subprocess.check_output", side_effect=OSError("no pkg-config")), \
                    mock.patch.object(paths, "is_flatpak", return_value=False), \
                    mock.patch.object(linux_plat, "_linuxbrew_root", return_value=brew), \
                    mock.patch.object(lin, "c_compiler", return_value="gcc"), \
                    mock.patch.object(Path, "is_dir", lambda p: False if p.as_posix() == "/usr/include/SDL2" else orig_is_dir(p)):
                cflags = lin.sdl2_cflags()
            self.assertIn(f"-I{brew / 'include' / 'SDL2'}", cflags)
            self.assertIn(f"-I{brew / 'include'}", cflags)
            self.assertIn("-Wno-int-conversion", cflags)

            # sdl2_cflags: no candidates exist -> ultimate /usr/include/SDL2 fallback
            with mock.patch.object(linux_plat, "_find_tool", return_value=None), \
                    mock.patch.object(paths, "is_flatpak", return_value=True), \
                    mock.patch.object(linux_plat, "_linuxbrew_root", return_value=None), \
                    mock.patch.object(lin, "c_compiler", return_value="clang"), \
                    mock.patch.object(Path, "is_dir", return_value=False):
                self.assertEqual(lin.sdl2_cflags(), ["-I/usr/include/SDL2"])

            # _build_wine_audio_helper: mingw_gcc path, missing compilers path, and Flatpak host-bridge path
            nat_dir = root / "native"
            (nat_dir / "common").mkdir(parents=True)
            (nat_dir / "linux").mkdir(parents=True)
            for rel in ("bhfre.h", "dopamine_ipc.h", "dopamine_fre.c"):
                (nat_dir / "common" / rel).write_text("/* stub */\n", encoding="utf-8")
            for rel in ("audio_helper_linux_wine.c", "dopamine_air.spec"):
                (nat_dir / "linux" / rel).write_text("/* stub */\n", encoding="utf-8")

            cmds: list[list[str]] = []

            def _fake_run(cmd: list[str], cwd: Path | None = None):
                del cwd
                cmds.append(cmd)
                if "-o" in cmd:
                    out_p = Path(cmd[cmd.index("-o") + 1])
                    out_p.parent.mkdir(parents=True, exist_ok=True)
                    out_p.write_bytes(b"bin")
                    if out_p.name == "dopamine_air.dll":
                        (out_p.parent / "dopamine_air.dll.so").write_bytes(b"so")

            out_mingw = root / "out_mingw"
            (out_mingw / "wine-audio").mkdir(parents=True)
            stale = out_mingw / "wine-audio" / "DopamineBH-Audio.exe.so"
            stale.write_bytes(b"stale")
            with mock.patch.object(linux_plat, "_find_tool", side_effect=lambda n: "/usr/bin/x86_64-w64-mingw32-gcc" if n == "x86_64-w64-mingw32-gcc" else None):
                wrapper = lin._build_wine_audio_helper(out_mingw, nat_dir, _fake_run, cwd=root)
            self.assertEqual(wrapper, out_mingw / "dopamine-audio-helper")
            self.assertFalse(stale.exists())
            self.assertEqual(len(cmds), 2)

            # No compilers anywhere -> None
            with mock.patch.object(linux_plat, "_find_tool", return_value=None), \
                    mock.patch.object(paths, "is_flatpak", return_value=False), \
                    contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertIsNone(lin._build_wine_audio_helper(root / "out_none", nat_dir, _fake_run, cwd=root))
            self.assertIn("skipping Linux Wwise audio helper", out.getvalue())

            # Flatpak host-bridge with winegcc + winebuild
            cmds.clear()
            out_fp = root / "out_fp"
            probe_res = mock.Mock(returncode=0, stdout="/usr/bin/winegcc\n/usr/bin/winebuild\n\n")
            with mock.patch.object(linux_plat, "_find_tool", return_value=None), \
                    mock.patch.object(paths, "is_flatpak", return_value=True), \
                    mock.patch("shutil.which", return_value="/usr/bin/flatpak-spawn"), \
                    mock.patch("subprocess.run", return_value=probe_res):
                wrapper_fp = lin._build_wine_audio_helper(out_fp, nat_dir, _fake_run, cwd=root)
            self.assertEqual(wrapper_fp, out_fp / "dopamine-audio-helper")
            self.assertEqual(cmds[0][:2], ["/usr/bin/flatpak-spawn", "--host"])
            self.assertFalse((out_fp / "wine-audio" / "_src").exists())

            # _ensure_host_so_shims and link_flags
            self.assertIsNone(lin._ensure_host_so_shims(root / "nonexistent"))
            out_link = root / "out_link"
            out_link.mkdir()
            (out_link / "libAdobeAIR.so").write_bytes(b"so")
            sys_so = root / "sys_so"
            sys_so.mkdir()
            (sys_so / "libGL.so.1").write_bytes(b"gl")
            (sys_so / "libSDL2-2.0.so.0").write_bytes(b"sdl")

            if sys.platform != "win32":
                with mock.patch.object(linux_plat, "_system_linkable_lib", return_value=False), \
                        mock.patch.object(linux_plat, "_find_system_versioned_so", side_effect=lambda s: sys_so / s if (sys_so / s).exists() else None), \
                        mock.patch.object(paths, "is_flatpak", return_value=True), \
                        mock.patch.object(linux_plat, "_linuxbrew_root", return_value=brew), \
                        mock.patch.object(Path, "is_dir", lambda p: p.as_posix() == "/app/lib" or orig_is_dir(p)), \
                        mock.patch.dict(os.environ, {"DOPAMINE_KEEP_SYMBOLS": "1", "DOPAMINE_PORTABLE_BUILD": "1"}):
                    lflags = lin.link_flags(out_link)
                    # Call _ensure_host_so_shims again to cover symlink replacement
                    self.assertIsNotNone(lin._ensure_host_so_shims(out_link))
                self.assertIn(str(out_link / "libAdobeAIR.so"), lflags)
                self.assertIn("-L/app/lib", lflags)
                self.assertIn(f"-L{out_link / '.sys-libs'}", lflags)
                self.assertIn(f"-L{brew / 'opt' / 'libpng' / 'lib'}", lflags)
                self.assertNotIn("-Wl,--strip-all", lflags)

            # _linker_supports_pack_relr OSError
            with mock.patch("subprocess.run", side_effect=OSError("no cc")):
                self.assertFalse(lin._linker_supports_pack_relr())

            # launch_env_extras sets DOPAMINE_STEAM_HELPER when self_pid_isolated + host_steam_helper
            helper_p = root / "dopamine-steam-helper"
            iso_probe = linux_plat.SteamClientProbe(
                Path("/usr/lib/steamclient.so"), False, False, False, "io.dopamine.BH", True, helper_p
            )
            env: dict[str, str] = {}
            with mock.patch.object(linux_plat, "probe_steam_client", return_value=iso_probe):
                lin.launch_env_extras(root, root, env, offline=False, cfg={})
            self.assertEqual(env["DOPAMINE_STEAM_HELPER"], str(helper_p))

            # wrap_launch_cmd with gamemode on/off
            with mock.patch("shutil.which", return_value="/usr/bin/gamemoderun"):
                self.assertEqual(
                    lin.wrap_launch_cmd(["./DopamineBH"], {"linux": {"gamemode": True}}),
                    ["/usr/bin/gamemoderun", "./DopamineBH"],
                )
            with mock.patch("shutil.which", return_value=None):
                self.assertEqual(
                    lin.wrap_launch_cmd(["./DopamineBH"], {"linux": {"gamemode": True}}),
                    ["./DopamineBH"],
                )
            self.assertEqual(lin.wrap_launch_cmd(["./DopamineBH"], {"linux": {"gamemode": False}}), ["./DopamineBH"])


# ============================================================================
# 6. infra/telemetry-collector/collector.py
# ============================================================================


class TestCollectorGaps(unittest.TestCase):
    def setUp(self) -> None:
        self._no_proxy = mock.patch.dict(
            os.environ,
            {"NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost"},
        )
        self._no_proxy.start()
        self.collector = _load_collector_module()

    def tearDown(self) -> None:
        self._no_proxy.stop()

    def test_validate_payload_and_rate_limiter_rotation_and_eviction(self) -> None:
        c = self.collector
        self.assertFalse(c.validate_payload("not-a-dict")[0])
        missing = _sample_payload()
        del missing["os"]
        self.assertFalse(c.validate_payload(missing)[0])
        self.assertFalse(c.validate_payload(_sample_payload(vsync="no"))[0])
        self.assertFalse(c.validate_payload(_sample_payload(cpuCores=0))[0])
        self.assertFalse(c.validate_payload(_sample_payload(fpsAvg=float("nan")))[0])
        self.assertFalse(c.validate_payload(_sample_payload(renderer="bogus"))[0])
        self.assertFalse(c.validate_payload(_sample_payload(dopamineVersion=""))[0])
        self.assertFalse(c.validate_payload(_sample_payload(cpuFamily="bad/path"))[0])

        # Rate limiter: salt rotation after 24h, stale eviction, hard oldest eviction, sliding window pop
        rl = c.EphemeralRateLimiter(max_requests=1, window_sec=10.0, max_keys=100)
        t0 = rl._salt_born + 1.0
        for i in range(100):
            ok, retry = rl.allow(f"client-{i}", now=t0 + i * 0.01)
            self.assertTrue(ok)
            self.assertEqual(retry, 0)

        # 101st active key forces hard oldest eviction
        ok, _ = rl.allow("client-active-overflow", now=t0 + 2.0)
        self.assertTrue(ok)
        self.assertEqual(len(rl._buckets), 100)

        # Advance past window -> stale eviction clears old keys
        ok, _ = rl.allow("client-after-window", now=t0 + 20.0)
        self.assertTrue(ok)
        self.assertEqual(len(rl._buckets), 1)

        # Sliding window pop on same key after window passes
        ok, _ = rl.allow("client-after-window", now=t0 + 35.0)
        self.assertTrue(ok)

        # Advance >= 86400s -> rotates salt and clears buckets
        old_salt = rl._salt
        ok, _ = rl.allow("client-after-day", now=rl._salt_born + 86401.0)
        self.assertTrue(ok)
        self.assertNotEqual(rl._salt, old_salt)
        self.assertEqual(len(rl._buckets), 1)

    def test_discord_notifier_edge_cases_and_retries(self) -> None:
        c = self.collector

        # Disabled notifier
        disabled = c.DiscordNotifier("")
        self.assertFalse(disabled.enabled)
        self.assertFalse(disabled.enqueue(_sample_payload()))
        disabled.close()

        # Enabled notifier with mocked urlopen and sleep (no real network)
        with mock.patch("time.sleep") as m_sleep:
            notifier = c.DiscordNotifier(
                "https://discord.example/api/webhooks/1/tok",
                timeout=1.0,
                max_queue=1,
                min_interval_sec=0.1,
            )
            try:
                # 429 with valid Retry-After triggers retry
                hdrs = {"Retry-After": "1.0"}
                err_429 = urllib.error.HTTPError(
                    notifier.webhook_url, 429, "Too Many Requests", hdrs, io.BytesIO(b"")  # type: ignore[arg-type]
                )
                with mock.patch("urllib.request.urlopen", side_effect=[err_429, _FakeHTTPResponse(status=204)]) as m_open:
                    notifier._post_once(b"{}")
                self.assertEqual(m_open.call_count, 2)
                m_sleep.assert_called_with(1.0)

                # 429 with unparseable Retry-After is swallowed
                err_429_bad = urllib.error.HTTPError(
                    notifier.webhook_url, 429, "Too Many Requests", {"Retry-After": "nan-val"}, io.BytesIO(b"")  # type: ignore[arg-type]
                )
                with mock.patch("urllib.request.urlopen", side_effect=err_429_bad):
                    notifier._post_once(b"{}")

                # Generic exception is swallowed
                with mock.patch("urllib.request.urlopen", side_effect=OSError("net down")):
                    notifier._post_once(b"{}")

                # Queue full returns False on enqueue and is ignored on close
                with mock.patch.object(notifier._queue, "put_nowait", side_effect=queue.Full):
                    self.assertFalse(notifier.enqueue(_sample_payload()))

                # Exercise worker loop error handling + min_interval sleep
                with mock.patch.object(c, "build_discord_webhook_body", side_effect=RuntimeError("fmt fail")):
                    self.assertTrue(notifier.enqueue(_sample_payload()))
                    notifier._queue.join()
            finally:
                notifier.close()

        # close() when queue is full on sentinel put
        fake_thread = mock.Mock()
        disabled._thread = fake_thread
        with mock.patch.object(disabled._queue, "put_nowait", side_effect=queue.Full):
            disabled.close(timeout=0.1)
        fake_thread.join.assert_called_once()

    def test_http_handler_error_paths_and_main(self) -> None:
        c = self.collector
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "collector.db"
            store = c.TelemetryStore(db_path)
            limiter = c.EphemeralRateLimiter(max_requests=50, window_sec=3600.0)
            srv = c.TelemetryHTTPServer(("127.0.0.1", 0), store, limiter, trust_proxy_headers=True)
            port = srv.server_address[1]
            th = threading.Thread(target=srv.serve_forever, daemon=True)
            th.start()
            try:
                def _raw_http(request_bytes: bytes) -> str:
                    with socket.create_connection(("127.0.0.1", port), timeout=2.0) as sock:
                        sock.sendall(request_bytes)
                        sock.shutdown(socket.SHUT_WR)
                        chunks: list[bytes] = []
                        while data := sock.recv(4096):
                            chunks.append(data)
                        return b"".join(chunks).decode("utf-8", errors="replace")

                # GET unknown -> 404
                self.assertIn("404", _raw_http(b"GET /nope HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n"))

                # POST unknown -> 404
                self.assertIn("404", _raw_http(b"POST /nope HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n"))

                # Missing Content-Length -> 411
                self.assertIn(
                    "411",
                    _raw_http(
                        b"POST /v1/telemetry HTTP/1.1\r\nHost: localhost\r\n"
                        b"Content-Type: application/json\r\nConnection: close\r\n\r\n"
                    ),
                )

                # Invalid Content-Length -> 400
                self.assertIn(
                    "400",
                    _raw_http(
                        b"POST /v1/telemetry HTTP/1.1\r\nHost: localhost\r\n"
                        b"Content-Type: application/json\r\nContent-Length: abc\r\nConnection: close\r\n\r\n"
                    ),
                )

                # Truncated body -> 400
                self.assertIn(
                    "400",
                    _raw_http(
                        b"POST /v1/telemetry HTTP/1.1\r\nHost: localhost\r\n"
                        b"Content-Type: application/json\r\nContent-Length: 50\r\nConnection: close\r\n\r\n{}"
                    ),
                )

                # Invalid JSON + NaN JSON constant -> 400
                bad_json = b'{"fpsAvg": NaN}'
                self.assertIn(
                    "400",
                    _raw_http(
                        f"POST /v1/telemetry HTTP/1.1\r\nHost: localhost\r\n"
                        f"Content-Type: application/json\r\nX-Forwarded-For: 203.0.113.5, 10.0.0.1\r\n"
                        f"Content-Length: {len(bad_json)}\r\nConnection: close\r\n\r\n".encode()
                        + bad_json
                    ),
                )

                # Store insert failure -> 500
                good_body = json.dumps(_sample_payload()).encode("utf-8")
                with mock.patch.object(store, "insert", side_effect=RuntimeError("disk full")):
                    resp_500 = _raw_http(
                        f"POST /v1/telemetry HTTP/1.1\r\nHost: localhost\r\n"
                        f"Content-Type: application/json\r\nContent-Length: {len(good_body)}\r\n"
                        f"Connection: close\r\n\r\n".encode()
                        + good_body
                    )
                self.assertIn("500", resp_500)

                # trust_proxy_headers=False ignores X-Forwarded-For
                srv.trust_proxy_headers = False
                resp_202 = _raw_http(
                    f"POST /v1/telemetry HTTP/1.1\r\nHost: localhost\r\n"
                    f"Content-Type: application/json\r\nX-Forwarded-For: 198.51.100.99\r\n"
                    f"Content-Length: {len(good_body)}\r\nConnection: close\r\n\r\n".encode()
                    + good_body
                )
                self.assertIn("202", resp_202)
            finally:
                srv.shutdown()
                srv.server_close()
                store.close()

            # main() lifecycle with mocked signal & serve_forever
            captured_handlers: list = []

            def _fake_signal(_sig, handler):
                captured_handlers.append(handler)

            def _fake_serve_forever(self_srv):
                # Trigger registered SIGTERM handler cleanly to cover _stop()
                if captured_handlers:
                    captured_handlers[0](15, None)

            main_db = Path(td) / "main.db"
            with mock.patch.dict(
                os.environ,
                {
                    "TELEMETRY_HOST": "127.0.0.1",
                    "TELEMETRY_PORT": "0",
                    "TELEMETRY_DB": str(main_db),
                    "TELEMETRY_RATE_LIMIT": "10",
                    "TELEMETRY_RATE_WINDOW": "60",
                    "TRUST_PROXY_HEADERS": "0",
                    "DISCORD_WEBHOOK_URL": "",
                },
            ), mock.patch("signal.signal", side_effect=_fake_signal), \
                    mock.patch.object(c.TelemetryHTTPServer, "serve_forever", _fake_serve_forever), \
                    contextlib.redirect_stdout(io.StringIO()) as out:
                rc = c.main()
            self.assertEqual(rc, 0)
            self.assertIn("dopamine-telemetry listening", out.getvalue())


if __name__ == "__main__":
    unittest.main()
