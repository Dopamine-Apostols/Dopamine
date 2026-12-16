"""Tests for the DopamineBH benchmark suite, parsers, UDP impairment proxy, and macOS helpers."""
from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
import json
import re
import subprocess
import tempfile
import unittest

import dopamine
from pipeline import paths
from pipeline.tests import _helpers

ROOT = _helpers.ROOT
setUpModule = _helpers.pin_drm_gpus
tearDownModule = _helpers.unpin_drm_gpus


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


if __name__ == "__main__":
    unittest.main()
