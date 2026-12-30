"""Tests for DopamineBH opt-in anonymous telemetry client, collector, and DopaminePerf histogram."""
from __future__ import annotations

import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import dopamine
from pipeline import telemetry
from pipeline.tests import _helpers

ROOT = _helpers.ROOT
RUNTIME = ROOT / "engine" / "official" / "runtime"
COLLECTOR_PATH = ROOT / "infra" / "telemetry-collector" / "collector.py"


def _load_collector_module():
    spec = importlib.util.spec_from_file_location("dopamine_telemetry_collector", COLLECTOR_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _sample_valid_payload(**overrides) -> dict:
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


class TestTelemetrySchemaAndSanitization(unittest.TestCase):
    def test_client_and_collector_schemas_are_identical(self) -> None:
        collector = _load_collector_module()
        self.assertEqual(telemetry.SCHEMA_SPEC, collector.SCHEMA_SPEC)
        self.assertEqual(telemetry.MAX_PAYLOAD_BYTES, collector.MAX_PAYLOAD_BYTES)
        self.assertEqual(telemetry.MIN_SESSION_SEC, collector.MIN_SESSION_SEC)
        self.assertEqual(telemetry.MIN_SESSION_FRAMES, collector.MIN_SESSION_FRAMES)

    def test_default_config_is_opt_out(self) -> None:
        self.assertIs(dopamine.DEFAULT_CONFIG["telemetryOptIn"], False)

    def test_validate_payload_accepts_valid_and_rejects_pii_or_bad_types(self) -> None:
        ok, reason = telemetry.validate_payload(_sample_valid_payload())
        self.assertTrue(ok, reason)

        # Reject any unexpected/PII keys
        for bad_key in ("steamId", "username", "ip", "gamePath", "replayId"):
            bad = _sample_valid_payload()
            bad[bad_key] = "secret"
            ok, _ = telemetry.validate_payload(bad)
            self.assertFalse(ok, f"should reject extra key {bad_key}")

        # Reject missing key
        missing = _sample_valid_payload()
        del missing["renderer"]
        self.assertFalse(telemetry.validate_payload(missing)[0])

        # Reject file paths or emails in string fields
        for bad_str in ("/home/alice/gpu", r"C:\Users\bob", "alice@example.com", "line1\nline2"):
            self.assertFalse(telemetry.validate_payload(_sample_valid_payload(gpuFamily=bad_str))[0])

        # Reject bool masquerading as int
        self.assertFalse(telemetry.validate_payload(_sample_valid_payload(cpuCores=True))[0])

        # Reject NaN / Inf / out-of-range
        self.assertFalse(telemetry.validate_payload(_sample_valid_payload(fpsAvg=float("nan")))[0])
        self.assertFalse(telemetry.validate_payload(_sample_valid_payload(fpsAvg=float("inf")))[0])
        self.assertFalse(telemetry.validate_payload(_sample_valid_payload(sessionSec=12.0))[0])
        self.assertFalse(telemetry.validate_payload(_sample_valid_payload(totalFrames=100))[0])

    def test_hardware_sanitization_strips_noise_and_paths(self) -> None:
        self.assertEqual(
            telemetry.sanitize_cpu_family("AMD Ryzen 7 7800X3D 8-Core Processor"),
            "AMD Ryzen 7 7800X3D",
        )
        self.assertEqual(
            telemetry.sanitize_cpu_family("13th Gen Intel(R) Core(TM) i7-13700K CPU @ 3.40GHz"),
            "13th Gen Intel Core i7-13700K",
        )
        vendor, fam = telemetry.sanitize_gpu_family(
            "Advanced Micro Devices, Inc. [AMD/ATI] Navi 21 [Radeon RX 6800/6800 XT / 6900 XT] (rev c1)"
        )
        self.assertEqual(vendor, "AMD")
        self.assertIn("Radeon RX 6800", fam)
        self.assertNotIn("/", fam)
        self.assertNotIn("rev", fam)

        vendor2, fam2 = telemetry.sanitize_gpu_family("NVIDIA GeForce RTX 4070 SUPER")
        self.assertEqual(vendor2, "NVIDIA")
        self.assertEqual(fam2, "NVIDIA GeForce RTX 4070 SUPER")

    def test_build_payload_prefers_session_stats_and_falls_back_to_rolling(self) -> None:
        hw = {
            "os": "linux",
            "osVersion": "arch",
            "arch": "x86_64",
            "packaging": "native",
            "cpuFamily": "AMD Ryzen 7 7800X3D",
            "cpuCores": 16,
            "gpuVendor": "AMD",
            "gpuFamily": "Radeon RX 6800 XT",
        }
        cfg = dict(dopamine.DEFAULT_CONFIG, telemetryOptIn=True, fpsCap=120, renderer="opengl")
        telem_with_session = {
            "renderer": "opengl",
            "uptimeSec": 180.0,
            "totalFrames": 21600,
            "fps": 60.0,  # quit-screen rolling FPS
            "onePercentLowFps": 58.0,
            "p50Ms": 16.6,
            "p95Ms": 17.0,
            "p99Ms": 18.0,
            "maxMs": 19.0,
            "hitches": 0,
            "rssMb": 300.0,
            "cpuPercent": 5.0,
            "gpuPercent": 8.0,
            "session": {
                "frames": 21500,
                "fpsAvg": 119.5,
                "onePercentLowFps": 95.0,
                "avgMs": 8.37,
                "p50Ms": 8.35,
                "p95Ms": 8.75,
                "p99Ms": 10.25,
                "maxMs": 32.4,
                "hitches": 4,
                "rssMbPeak": 465.2,
                "cpuPercentAvg": 22.1,
                "gpuPercentAvg": 31.5,
            },
        }
        payload = telemetry.build_payload(
            telem_with_session,
            cfg,
            brawlhalla_version="11.02.96325",
            root=ROOT,
            data_root=ROOT,
            mods_active=False,
            host_info=hw,
        )
        ok, reason = telemetry.validate_payload(payload)
        self.assertTrue(ok, reason)
        self.assertEqual(payload["fpsAvg"], 119.5)
        self.assertEqual(payload["rssMbPeak"], 465.2)
        self.assertEqual(payload["hitches"], 4)

        # Older client JSON without `session` falls back to rolling top-level fields
        legacy = dict(telem_with_session)
        del legacy["session"]
        legacy_payload = telemetry.build_payload(
            legacy,
            cfg,
            brawlhalla_version="11.02.96325",
            root=ROOT,
            data_root=ROOT,
            mods_active=True,
            host_info=hw,
        )
        ok, reason = telemetry.validate_payload(legacy_payload)
        self.assertTrue(ok, reason)
        self.assertEqual(legacy_payload["fpsAvg"], 60.0)
        self.assertEqual(legacy_payload["rssMbPeak"], 300.0)
        self.assertTrue(legacy_payload["modsActive"])


class TestTelemetryGating(unittest.TestCase):
    def test_gating_rules(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            telem_path = Path(td) / "dopamine-telemetry.json"
            telem_path.write_text("{}", encoding="utf-8")
            mtime = telem_path.stat().st_mtime_ns
            cfg_off = dict(dopamine.DEFAULT_CONFIG, telemetryOptIn=False)
            cfg_on = dict(dopamine.DEFAULT_CONFIG, telemetryOptIn=True)

            # Default off -> never submits
            self.assertFalse(
                telemetry.should_submit(
                    cfg_off, online_mode="official", seconds_arg=None,
                    telem_path=telem_path, pre_launch_mtime_ns=None,
                )
            )
            # Offline mode -> never submits even if opted in
            self.assertFalse(
                telemetry.should_submit(
                    cfg_on, online_mode="offline", seconds_arg=None,
                    telem_path=telem_path, pre_launch_mtime_ns=None,
                )
            )
            # Timed smoke run -> never submits
            self.assertFalse(
                telemetry.should_submit(
                    cfg_on, online_mode="official", seconds_arg=20.0,
                    telem_path=telem_path, pre_launch_mtime_ns=None,
                )
            )
            # Stale telemetry file (unchanged mtime) -> never submits
            self.assertFalse(
                telemetry.should_submit(
                    cfg_on, online_mode="official", seconds_arg=None,
                    telem_path=telem_path, pre_launch_mtime_ns=mtime,
                )
            )
            # Opted in + fresh file + official/p2p -> eligible
            self.assertTrue(
                telemetry.should_submit(
                    cfg_on, online_mode="official", seconds_arg=None,
                    telem_path=telem_path, pre_launch_mtime_ns=mtime - 1,
                )
            )
            self.assertTrue(
                telemetry.should_submit(
                    cfg_on, online_mode="p2p", seconds_arg=None,
                    telem_path=telem_path, pre_launch_mtime_ns=None,
                )
            )
            # Kill switch env var disables submission
            with mock.patch.dict(os.environ, {"DOPAMINE_TELEMETRY_URL": "off"}):
                self.assertIsNone(telemetry.resolve_endpoint_url())
                self.assertFalse(
                    telemetry.should_submit(
                        cfg_on, online_mode="official", seconds_arg=None,
                        telem_path=telem_path, pre_launch_mtime_ns=None,
                    )
                )

    def test_send_payload_refuses_http_by_default_and_fails_silently(self) -> None:
        payload = _sample_valid_payload()
        self.assertFalse(telemetry.send_payload(payload, url="http://127.0.0.1:1/v1/telemetry"))
        self.assertFalse(telemetry.send_payload(payload, url="https://127.0.0.1:1/v1/telemetry", timeout=0.2))

    def test_cli_send_file_always_unlinks_temp_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "payload.json"
            p.write_text(json.dumps(_sample_valid_payload()), encoding="utf-8")
            with mock.patch.dict(os.environ, {"DOPAMINE_TELEMETRY_URL": "off"}):
                rc = telemetry._cli(["--send-file", str(p)])
            self.assertEqual(rc, 0)
            self.assertFalse(p.exists())


class TestCollectorEndToEnd(unittest.TestCase):
    def setUp(self) -> None:
        self._no_proxy = mock.patch.dict(
            os.environ,
            {"NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost"},
        )
        self._no_proxy.start()
        self.collector = _load_collector_module()
        self.td = tempfile.TemporaryDirectory()
        self.db_path = Path(self.td.name) / "telemetry.db"
        self.store = self.collector.TelemetryStore(self.db_path)
        self.limiter = self.collector.EphemeralRateLimiter(max_requests=2, window_sec=3600.0)
        self.server = self.collector.TelemetryHTTPServer(("127.0.0.1", 0), self.store, self.limiter)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.store.close()
        self.td.cleanup()
        self._no_proxy.stop()

    def _url(self, path: str) -> str:
        return f"http://127.0.0.1:{self.port}{path}"

    def _raw_post(self, body: bytes, *, headers: dict[str, str] | None = None) -> int:
        hdrs = {"Content-Type": "application/json"}
        if headers:
            hdrs.update(headers)
        req = urllib.request.Request(self._url("/v1/telemetry"), data=body, method="POST", headers=hdrs)
        try:
            with urllib.request.urlopen(req, timeout=2.0) as resp:
                return resp.status
        except urllib.error.HTTPError as e:
            code = e.code
            e.close()
            return code

    def test_healthz_valid_post_validation_and_rate_limit(self) -> None:
        # 1. Health endpoint
        with urllib.request.urlopen(self._url("/healthz"), timeout=2.0) as resp:
            self.assertEqual(resp.status, 200)
            self.assertEqual(json.loads(resp.read())["status"], "ok")

        # 2. Invalid Content-Type -> 415
        self.assertEqual(self._raw_post(b"{}", headers={"Content-Type": "text/plain"}), 415)

        # 3. Oversized payload -> 413 (before rate-limit slot consumed)
        self.assertEqual(self._raw_post(b"x" * 2049), 413)

        # 4. Valid POST via client sender -> 202 and stored in SQLite
        sent = telemetry.send_payload(
            _sample_valid_payload(),
            url=self._url("/v1/telemetry"),
            timeout=2.0,
            allow_http=True,
        )
        self.assertTrue(sent)

        # 5. Extra PII field -> 400 (uses 2nd rate-limit slot)
        bad = _sample_valid_payload()
        bad["steamId"] = "76561198000000000"
        self.assertEqual(self._raw_post(json.dumps(bad).encode("utf-8")), 400)

        # 6. 3rd request from same IP hits rate limit -> 429
        self.assertEqual(self._raw_post(json.dumps(_sample_valid_payload()).encode("utf-8")), 429)

        # 7. Different forwarded IP gets its own bucket -> 202
        self.assertEqual(
            self._raw_post(
                json.dumps(_sample_valid_payload(os="macos", arch="arm64", renderer="metal", gpuVendor="Apple")).encode("utf-8"),
                headers={"CF-Connecting-IP": "198.51.100.42"},
            ),
            202,
        )

        # 8. Verify DB rows and zero IP persistence
        conn = sqlite3.connect(str(self.db_path))
        rows = conn.execute("SELECT os, renderer, fps_avg, received_day FROM sessions ORDER BY id").fetchall()
        cols = [r[1] for r in conn.execute("PRAGMA table_info(sessions)").fetchall()]
        conn.close()
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0][:3], ("linux", "opengl", 119.9))
        self.assertEqual(rows[1][:3], ("macos", "metal", 119.9))
        self.assertRegex(rows[0][3], r"^\d{4}-\d{2}-\d{2}$")
        for forbidden in ("ip", "client_ip", "user_agent", "steam_id"):
            self.assertNotIn(forbidden, cols)
        raw_db_bytes = self.db_path.read_bytes()
        self.assertNotIn(b"198.51.100.42", raw_db_bytes)
        self.assertNotIn(b"127.0.0.1", raw_db_bytes)

    def test_query_helper_runs_against_db(self) -> None:
        self.store.insert(_sample_valid_payload())
        query_script = ROOT / "infra" / "telemetry-collector" / "query.py"
        res = subprocess.run([sys.executable, str(query_script), str(self.db_path)], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("Total sessions: 1", res.stdout)
        self.assertIn("opengl", res.stdout)

    def test_discord_webhook_receives_embed_async_without_blocking(self) -> None:
        from http.server import BaseHTTPRequestHandler, HTTPServer

        received: list[dict] = []
        done = threading.Event()

        class _HookHandler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                del format, args

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length)
                received.append(json.loads(body.decode("utf-8")))
                self.send_response(204)
                self.end_headers()
                done.set()

        hook_srv = HTTPServer(("127.0.0.1", 0), _HookHandler)
        hook_port = hook_srv.server_address[1]
        hook_thread = threading.Thread(target=hook_srv.serve_forever, daemon=True)
        hook_thread.start()

        notifier = self.collector.DiscordNotifier(
            f"http://127.0.0.1:{hook_port}/webhook",
            timeout=2.0,
            min_interval_sec=0.0,
            allow_http=True,
        )
        self.server.notifier = notifier
        try:
            # Verify HTTP-only URL is rejected by default in production
            self.assertFalse(self.collector.DiscordNotifier("http://example.com/hook").enabled)
            self.assertTrue(notifier.enabled)

            sent = telemetry.send_payload(
                _sample_valid_payload(),
                url=self._url("/v1/telemetry"),
                timeout=2.0,
                allow_http=True,
            )
            self.assertTrue(sent)
            self.assertTrue(done.wait(timeout=3.0), "Discord webhook was not invoked")
            self.assertEqual(len(received), 1)
            embed = received[0]["embeds"][0]
            self.assertIn("DopamineBH v0.9.9", embed["title"])
            blob = json.dumps(embed)
            self.assertIn("119.9 FPS", blob)
            self.assertIn("Radeon RX 6800 XT", blob)
            self.assertNotIn("127.0.0.1", blob)
        finally:
            self.server.notifier = None
            notifier.close()
            hook_srv.shutdown()
            hook_srv.server_close()


class TestDopaminePerfHaxeSessionHistogram(unittest.TestCase):
    def test_dopamine_perf_session_histogram_haxe_interp(self) -> None:
        haxe_bin = _helpers.find_haxe_bin()
        if haxe_bin is None:
            self.skipTest("Portable Haxe not installed in .tools/haxe")
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            storage = tmp / "storage"
            storage.mkdir()
            _helpers.write_files(
                tmp,
                {
                    "port/engine/BootLog.hx": "package port.engine;\nclass BootLog { public static function log(m:String):Void {} }\n",
                    "port/engine/Display.hx": 'package port.engine;\nclass Display { public static var renderer:String = "opengl"; }\n',
                    "TestDopaminePerfMain.hx": _helpers.load_fixture("TestDopaminePerfMain.hx"),
                },
            )
            res = _helpers.run_haxe_interp(
                haxe_bin,
                "TestDopaminePerfMain",
                [tmp, RUNTIME],
                allow_flash=False,
                extra_env={"DOPAMINE_TEST_STORAGE": str(storage)},
            )
            self.assertEqual(res.returncode, 0, f"stdout:\n{res.stdout}\nstderr:\n{res.stderr}")
            self.assertIn("PASS:", res.stdout)


if __name__ == "__main__":
    unittest.main()
