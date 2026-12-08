#!/usr/bin/env python3
"""DopamineBH Linux & cross-platform benchmark orchestrator."""
from __future__ import annotations

import argparse
import csv
import heapq
import json
import math
import os
import platform
import random
import re
import select
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import dopamine
from benchmarks import stats
from pipeline import paths, platforms

DEFAULT_OFFICIAL_FLAGS = ["-setfps", "240", "-triplebuffer", "-noeac"]

NETEM_PROFILES: dict[str, list[str]] = {
    "baseline": [],
    "wan_30ms": ["delay", "30ms", "3ms", "distribution", "normal"],
    "loss_2pct": ["delay", "30ms", "3ms", "loss", "2%"],
    "loss_5pct": ["delay", "30ms", "5ms", "loss", "5%", "25%"],
}

PROXY_PROFILE_PARAMS: dict[str, tuple[float, float, float, float]] = {
    "baseline": (0.0, 0.0, 0.0, 0.0),
    "wan_30ms": (30.0, 3.0, 0.0, 0.0),
    "loss_2pct": (30.0, 3.0, 2.0, 0.0),
    "loss_5pct": (30.0, 5.0, 5.0, 25.0),
}


def collect_host_info() -> dict[str, Any]:
    info: dict[str, Any] = {
        "os": platform.system(),
        "kernel": platform.release(),
        "arch": platform.machine(),
        "cpu_count": os.cpu_count() or 1,
        "compositor": os.environ.get("XDG_CURRENT_DESKTOP") or os.environ.get("DESKTOP_SESSION") or "",
        "session_type": os.environ.get("XDG_SESSION_TYPE") or "",
    }
    os_rel = Path("/etc/os-release")
    if os_rel.is_file():
        for line in os_rel.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("PRETTY_NAME="):
                info["os_pretty"] = line.split("=", 1)[1].strip().strip('"')
                break
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.is_file():
        for line in cpuinfo.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.lower().startswith("model name"):
                info["cpu_model"] = line.split(":", 1)[1].strip()
                break
    if shutil.which("lspci"):
        try:
            out = subprocess.check_output(["lspci"], text=True, stderr=subprocess.DEVNULL)
            for line in out.splitlines():
                if any(k in line for k in ("VGA compatible controller", "3D controller", "Display controller")):
                    info["gpu"] = line.split(":", 2)[-1].strip()
                    break
        except Exception:
            pass
    if shutil.which("hyprctl") and os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        try:
            mons = json.loads(subprocess.check_output(["hyprctl", "monitors", "-j"], text=True, stderr=subprocess.DEVNULL))
            focused = next((m for m in mons if m.get("focused")), mons[0] if mons else None)
            if focused:
                info["monitor"] = {
                    "name": focused.get("name"),
                    "width": focused.get("width"),
                    "height": focused.get("height"),
                    "refresh_hz": round(float(focused.get("refreshRate", 0)), 2),
                    "scale": focused.get("scale"),
                }
        except Exception:
            pass
    return info


class ProcessTreeSampler:
    """Sample process-tree RSS (MiB) and normalized CPU% from Linux /proc."""

    def __init__(
        self,
        root_pid: int | None = None,
        *,
        match_names: tuple[str, ...] = (),
        interval_s: float = 0.5,
    ) -> None:
        self.root_pid = root_pid
        self.match_names = tuple(m.lower() for m in match_names)
        self.interval_s = interval_s
        self._stop_ev = threading.Event()
        self._thread: threading.Thread | None = None
        self._clk_tck = float(os.sysconf("SC_CLK_TCK")) if hasattr(os, "sysconf") else 100.0
        self._cpu_count = float(os.cpu_count() or 1)
        self._prev_ticks: dict[int, int] = {}
        self._prev_wall: float | None = None
        self.rss_samples_mb: list[float] = []
        self.cpu_samples_pct: list[float] = []

    def start(self) -> None:
        if not Path("/proc").is_dir():
            return
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _collect_pids(self) -> set[int]:
        children: dict[int, list[int]] = {}
        matched: set[int] = set()
        for entry in Path("/proc").iterdir():
            if not entry.name.isdigit():
                continue
            pid = int(entry.name)
            if pid == os.getpid():
                continue
            try:
                stat_txt = (entry / "stat").read_text(encoding="utf-8", errors="replace")
                rparen = stat_txt.rfind(")")
                if rparen < 0:
                    continue
                comm = stat_txt[stat_txt.find("(") + 1:rparen].lower()
                fields = stat_txt[rparen + 2:].split()
                ppid = int(fields[1])
                children.setdefault(ppid, []).append(pid)
                if self.match_names:
                    cmd = (entry / "cmdline").read_bytes().replace(b"\x00", b" ").decode("utf-8", errors="replace").lower()
                    if any(m in comm or m in cmd for m in self.match_names):
                        matched.add(pid)
            except OSError:
                continue

        pids: set[int] = set(matched)
        if self.root_pid is not None and Path(f"/proc/{self.root_pid}").exists():
            stack = [self.root_pid]
            while stack:
                cur = stack.pop()
                if cur in pids:
                    continue
                pids.add(cur)
                stack.extend(children.get(cur, ()))
        return pids

    def _sample_once(self) -> None:
        pids = self._collect_pids()
        if not pids:
            return
        now = time.monotonic()
        total_rss_kb = 0
        cur_ticks: dict[int, int] = {}
        for pid in pids:
            try:
                status_txt = Path(f"/proc/{pid}/status").read_text(encoding="utf-8", errors="replace")
                for line in status_txt.splitlines():
                    if line.startswith("VmRSS:"):
                        total_rss_kb += int(line.split()[1])
                        break
                stat_txt = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
                fields = stat_txt[stat_txt.rfind(")") + 2:].split()
                cur_ticks[pid] = int(fields[11]) + int(fields[12])
            except (OSError, ValueError, IndexError):
                continue

        if total_rss_kb > 0:
            self.rss_samples_mb.append(total_rss_kb / 1024.0)
        if self._prev_wall is not None:
            dt = now - self._prev_wall
            if dt > 0.05:
                d_ticks = 0
                for pid, ticks in cur_ticks.items():
                    prev = self._prev_ticks.get(pid)
                    if prev is not None and ticks >= prev:
                        d_ticks += ticks - prev
                pct = 100.0 * (d_ticks / self._clk_tck) / (dt * self._cpu_count)
                self.cpu_samples_pct.append(min(100.0, max(0.0, pct)))
        self._prev_ticks = cur_ticks
        self._prev_wall = now

    def _run(self) -> None:
        while not self._stop_ev.is_set():
            self._sample_once()
            self._stop_ev.wait(self.interval_s)

    def stop(self) -> dict[str, Any]:
        self._stop_ev.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        out: dict[str, Any] = {"samples": len(self.rss_samples_mb)}
        if self.rss_samples_mb:
            out["proc_rss_avg_mb"] = round(sum(self.rss_samples_mb) / len(self.rss_samples_mb), 2)
            out["proc_rss_peak_mb"] = round(max(self.rss_samples_mb), 2)
        if self.cpu_samples_pct:
            out["proc_cpu_avg_pct"] = round(sum(self.cpu_samples_pct) / len(self.cpu_samples_pct), 2)
            out["proc_cpu_peak_pct"] = round(max(self.cpu_samples_pct), 2)
        return out


def _find_mangohud_csv(mh_dir: Path, *, require_finished: bool = False) -> Path | None:
    if not mh_dir.is_dir():
        return None
    cands = [
        p for p in mh_dir.glob("*.csv")
        if p.is_file() and not p.name.endswith("_summary.csv") and p.stat().st_size > 0
    ]
    if require_finished:
        cands = [p for p in cands if (p.parent / f"{p.stem}_summary.csv").is_file()]
    if not cands:
        return None
    return max(cands, key=lambda p: p.stat().st_mtime)


def _write_mangohud_config(mh_dir: Path, *, autostart_s: int, duration_s: int) -> Path:
    cfg_path = mh_dir / "mangohud.conf"
    cfg_path.write_text(
        "\n".join([
            f"output_folder={mh_dir}",
            "log_interval=0",
            f"autostart_log={max(0, autostart_s)}",
            f"log_duration={max(1, duration_s)}",
            "preset=1",
            "log_versioning",
        ]) + "\n",
        encoding="utf-8",
    )
    return cfg_path


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


# ------------------------------------------------------------------ Subcommand: micro


def run_micro_bench(
    *,
    json_out: Path | None = None,
    check: bool = False,
    max_p50_us: float = 250.0,
) -> dict[str, Any]:
    test_bin = dopamine._ensure_native_test_binary()
    if test_bin is None or not test_bin.is_file():
        raise RuntimeError("Failed to build native test_native binary")
    raw = subprocess.check_output([str(test_bin), "--bench-json"], cwd=ROOT, text=True)
    micro = json.loads(raw)
    payload = {
        "schema_version": 1,
        "host": collect_host_info(),
        "micro": micro,
    }
    if json_out is not None:
        _write_json(json_out, payload)

    p120 = micro["pacer_120hz"]
    p240 = micro["pacer_240hz"]
    udp = micro["udp_ringbuffer"]
    udp_str = (
        "skipped"
        if udp["skipped"]
        else f"{udp['packets_in']}pkts drop={udp['dropped']} s2p_p50={udp['send_to_pop_p50_us']:.2f}us"
    )
    print(
        f"micro: 120Hz p50={p120['p50_us']:.2f}us p95={p120['p95_us']:.2f}us max={p120['max_us']:.2f}us | "
        f"240Hz p50={p240['p50_us']:.2f}us p95={p240['p95_us']:.2f}us max={p240['max_us']:.2f}us | "
        f"UDP {udp_str}"
    )

    if check:
        if p120["p50_us"] > max_p50_us:
            raise RuntimeError(f"120Hz pacer p50 {p120['p50_us']} us exceeded limit {max_p50_us} us")
        if p240["p50_us"] > max_p50_us:
            raise RuntimeError(f"240Hz pacer p50 {p240['p50_us']} us exceeded limit {max_p50_us} us")
        if not udp.get("skipped") and udp.get("dropped", 0) != 0:
            raise RuntimeError(f"UDP ringbuffer dropped {udp.get('dropped')} packets")
    return payload


def cmd_micro(args: argparse.Namespace) -> int:
    try:
        run_micro_bench(json_out=args.json, check=args.check, max_p50_us=args.max_p50_us)
        return 0
    except Exception as e:
        print(f"MICRO BENCH FAILED: {e}", file=sys.stderr)
        return 1


# ------------------------------------------------------------------ Subcommand: dopamine


def run_dopamine_bench(args: argparse.Namespace) -> list[dict[str, Any]]:
    client_dir = (args.out or (ROOT / "build" / "client")).resolve()
    plat = platforms.current()
    bin_path = client_dir / plat.client_binary_name
    if not bin_path.is_file():
        raise FileNotFoundError(f"Client binary not built ({bin_path}). Run: python3 dopamine.py build")

    installs = paths.find_installs(args.game)
    if not installs:
        raise FileNotFoundError("No Brawlhalla installation found. Pass --game <path>.")
    info = installs[0]

    replay_path: Path | None = None
    if args.scene == "replay":
        if not args.replay:
            raise ValueError("--replay PATH is required when --scene replay")
        replay_path = Path(args.replay).resolve()
        if not replay_path.is_file():
            raise FileNotFoundError(f"Replay file not found: {replay_path}")

    out_dir = Path(args.out_dir).resolve()
    raw_dir = out_dir / "raw"
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_dir.mkdir(parents=True, exist_ok=True)
    host = collect_host_info()
    records: list[dict[str, Any]] = []

    for run_idx in range(1, args.runs + 1):
        run_id = f"dopaminebh_{args.scene}_r{run_idx}"
        storage = raw_dir / f"{run_id}_storage"
        if storage.exists():
            shutil.rmtree(storage)
        storage.mkdir(parents=True)

        cfg = dopamine.load_config()
        if args.renderer:
            cfg["renderer"] = args.renderer
        cfg["fpsCap"] = args.fps
        cfg["vsync"] = False
        cfg["perfOverlay"] = args.overlay
        if getattr(args, "overlay_pos", None):
            cfg["perfOverlayPos"] = args.overlay_pos
        if args.audio_mode:
            cfg["audioMode"] = args.audio_mode
        dopamine.write_engine_json(storage, cfg)

        bench_csv = raw_dir / f"{run_id}_internal.csv"
        markers_json = raw_dir / f"{run_id}_markers.json"
        log_file = storage / "boot.txt"
        mh_dir = raw_dir / f"{run_id}_mh"
        mh_autostart = 20 if args.scene == "menu" else 22
        effective_warmup = float(args.warmup)
        if args.mangohud:
            effective_warmup = max(effective_warmup, 14.0)
        extra_env: dict[str, str] = {
            "DOPAMINE_BENCH_CSV": str(bench_csv),
            "DOPAMINE_BENCH_MARKERS": str(markers_json),
            "DOPAMINE_BENCH_WARMUP": str(effective_warmup),
            "DOPAMINE_BENCH_DURATION": str(args.duration),
        }
        if replay_path is not None:
            extra_env["DOPAMINE_BENCH_REPLAY"] = str(replay_path)

        if args.mangohud:
            if mh_dir.exists():
                shutil.rmtree(mh_dir)
            mh_dir.mkdir(parents=True)
            mh_conf = _write_mangohud_config(
                mh_dir,
                autostart_s=mh_autostart,
                duration_s=max(1, int(args.duration) + 4),
            )
            extra_env["MANGOHUD_CONFIGFILE"] = str(mh_conf)

        env = dopamine.build_launch_env(
            info,
            storage,
            client_dir,
            cfg,
            offline=True,
            seconds=None,
            shots=None,
            log_file=log_file,
            disable_mods=not args.with_mods,
            extra_env=extra_env,
        )
        cmd = [str(bin_path)]
        if args.mangohud and shutil.which("mangohud"):
            cmd = ["mangohud", "--dlsym", *cmd]
        cmd = plat.wrap_launch_cmd(cmd, cfg)

        print(f"[{run_idx}/{args.runs}] Launching DopamineBH ({args.scene}, fps={args.fps}, mods={'on' if args.with_mods else 'off'})...", flush=True)
        t0 = time.monotonic()
        proc = subprocess.Popen(cmd, cwd=client_dir, env=env)
        sampler = ProcessTreeSampler(proc.pid)
        sampler.start()
        try:
            rc = proc.wait(timeout=args.duration + effective_warmup + 180.0)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            rc = 124
        finally:
            proc_metrics = sampler.stop()
        wall_s = round(time.monotonic() - t0, 2)
        if rc != 0:
            raise RuntimeError(f"DopamineBH exited with code {rc} (see {log_file})")

        markers = json.loads(markers_json.read_text(encoding="utf-8")) if markers_json.is_file() else {}
        boot_txt = log_file.read_text(encoding="utf-8", errors="replace") if log_file.is_file() else ""
        telem_file = storage / "dopamine-telemetry.json"
        telemetry = json.loads(telem_file.read_text(encoding="utf-8")) if telem_file.is_file() else {}
        if telem_file.is_file():
            studio_storage = out_dir / "storage"
            studio_storage.mkdir(parents=True, exist_ok=True)
            shutil.copy2(telem_file, studio_storage / "dopamine-telemetry.json")

        metrics: dict[str, Any] = {
            **proc_metrics,
            "wall_time_s": wall_s,
            "startup_to_main_menu_ms": markers.get("startup_to_main_menu_ms"),
            "match_load_ms": markers.get("match_load_ms"),
            "replay_ended_early": markers.get("replay_ended_early", False),
            "telemetry": telemetry,
            "log_summary": stats.parse_p2p_log(boot_txt),
            "internal_input_timing": stats.parse_input_timing_log(boot_txt),
        }
        raw_files: dict[str, str] = {}
        if bench_csv.is_file():
            dst_csv = out_dir / f"{run_id}.csv"
            shutil.copy2(bench_csv, dst_csv)
            raw_files["internal_csv"] = dst_csv.name
            metrics["internal"] = stats.parse_dopamine_bench_csv(dst_csv)

        if args.mangohud:
            mh_csv = _find_mangohud_csv(mh_dir)
            if mh_csv is not None:
                dst_mh = out_dir / f"{run_id}.mangohud.csv"
                shutil.copy2(mh_csv, dst_mh)
                raw_files["mangohud_csv"] = dst_mh.name
                # Trim startup + match load + warmup from MangoHud stream so steady-state matches BenchDriver.
                steady_start_s = (markers.get("startup_to_main_menu_ms") or 0.0) / 1000.0
                if args.scene == "replay" and markers.get("match_load_ms") is not None:
                    steady_start_s += 0.5 + float(markers["match_load_ms"]) / 1000.0
                steady_start_s += float(effective_warmup)
                trim_s = max(0.0, steady_start_s - mh_autostart)
                metrics["mangohud"] = stats.parse_mangohud_csv(dst_mh, warmup_s=trim_s)
            else:
                print(f"  warning: MangoHud CSV not produced in {mh_dir}", file=sys.stderr)

        rec = stats.build_run_record(
            run_id=run_id,
            client="dopaminebh",
            client_label=args.label or f"DopamineBH Native ({cfg['renderer']})",
            scene=args.scene,
            run_index=run_idx,
            launch_flags=[],
            host=host,
            config={
                "fps_cap": args.fps,
                "vsync": False,
                "renderer": cfg["renderer"],
                "mods_enabled": bool(args.with_mods),
                "warmup_s": args.warmup,
                "duration_s": args.duration,
                "game_version": info.game_version,
                "replay": replay_path.name if replay_path else None,
            },
            metrics=metrics,
            raw_files=raw_files,
        )
        _write_json(out_dir / f"{run_id}.json", rec)
        records.append(rec)

        primary = metrics.get("mangohud") or metrics.get("internal") or {}
        print(
            f"  -> {primary.get('avg_fps', '--')} FPS avg | 1% low {primary.get('one_percent_low_fps', '--')} FPS | "
            f"menu {metrics.get('startup_to_main_menu_ms', '--')} ms | load {metrics.get('match_load_ms', '--')} ms | "
            f"RSS {metrics.get('proc_rss_avg_mb', '--')} MiB",
            flush=True,
        )
    return records


def cmd_dopamine(args: argparse.Namespace) -> int:
    run_dopamine_bench(args)
    return 0


# ------------------------------------------------------------------ Subcommand: official (Steam/Proton)


def _find_steam_root(game_dir: Path) -> Path | None:
    for parent in game_dir.resolve().parents:
        if (parent / "steamapps").is_dir():
            return parent
    for cand in platforms.current().steam_roots():
        if (cand / "steamapps").is_dir():
            return cand
    return None


def _find_proton_binary(steam_root: Path, compatdata: Path) -> Path | None:
    cfg_info = compatdata / "config_info"
    if cfg_info.is_file():
        for line in cfg_info.read_text(encoding="utf-8", errors="replace").splitlines():
            p = Path(line.strip())
            if p.is_dir():
                for sub in (p / "proton", p.parent / "proton"):
                    if sub.is_file():
                        return sub
    for base in (
        steam_root / "steamapps" / "common",
        Path.home() / ".local" / "share" / "Steam" / "compatibilitytools.d",
        Path.home() / ".steam" / "steam" / "compatibilitytools.d",
    ):
        if base.is_dir():
            cands = sorted(base.glob("Proton*/proton"), reverse=True)
            if cands:
                return cands[0]
    return None


def _kill_proton_prefix(proton: Path, compatdata: Path, proc: subprocess.Popen[Any] | None = None) -> None:
    """Terminate a Proton launch group and its lingering Wine prefix processes cleanly."""
    if proc is not None and proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except (ProcessLookupError, OSError):
            pass
        try:
            proc.wait(timeout=4.0)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, OSError):
                pass
            try:
                proc.wait(timeout=4.0)
            except subprocess.TimeoutExpired:
                pass
    wineserver = proton.parent / "files" / "bin" / "wineserver"
    if wineserver.is_file():
        ws_env = {**os.environ, "WINEPREFIX": str(compatdata / "pfx")}
        for flag in ("-k", "-w"):
            try:
                subprocess.run(
                    [str(wineserver), flag],
                    env=ws_env,
                    timeout=10.0,
                    check=False,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            except subprocess.TimeoutExpired:
                pass


def cmd_official(args: argparse.Namespace) -> int:
    installs = paths.find_installs(args.game)
    if not installs and args.launch_mode != "attach":
        raise FileNotFoundError("No Steam Brawlhalla installation found. Pass --game <path>.")
    info = installs[0] if installs else None
    launch_flags = list(DEFAULT_OFFICIAL_FLAGS) if args.profile == "flags" else []
    client_key = f"official_{args.profile}"
    client_label = args.label or (
        "Official Proton (Stock)" if args.profile == "stock" else "Official Proton (-setfps 240 -triplebuffer -noeac)"
    )

    out_dir = Path(args.out_dir).resolve()
    raw_dir = out_dir / "raw"
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_dir.mkdir(parents=True, exist_ok=True)
    host = collect_host_info()

    total_end = args.start_run_index + args.runs
    for run_idx in range(args.start_run_index, total_end):
        run_id = f"{client_key}_{args.scene}_r{run_idx}"
        mh_dir = raw_dir / f"{run_id}_mh"
        if mh_dir.exists():
            shutil.rmtree(mh_dir)
        mh_dir.mkdir(parents=True)
        mh_conf = _write_mangohud_config(mh_dir, autostart_s=args.autostart_s, duration_s=int(args.duration + args.warmup))

        if args.launch_mode == "attach":
            print(
                f"[{run_idx}/{args.runs}] Attach mode: launch Official Brawlhalla via Steam with:\n"
                f"  MANGOHUD=1 MANGOHUD_CONFIGFILE='{mh_conf}' %command% {' '.join(launch_flags)}\n"
                f"Waiting for MangoHud CSV in {mh_dir}...",
                flush=True,
            )
            sampler = ProcessTreeSampler(match_names=("brawlhalla", "wineserver"))
            sampler.start()
            deadline = time.monotonic() + args.autostart_s + args.duration + args.warmup + 180.0
            mh_csv = None
            try:
                while time.monotonic() < deadline:
                    mh_csv = _find_mangohud_csv(mh_dir, require_finished=True)
                    if mh_csv is not None:
                        time.sleep(0.5)
                        break
                    time.sleep(0.5)
            finally:
                proc_metrics = sampler.stop()
            if mh_csv is None:
                mh_csv = _find_mangohud_csv(mh_dir, require_finished=False)
            if mh_csv is None:
                raise TimeoutError(f"Timed out waiting for MangoHud CSV in {mh_dir}")
        else:
            assert info is not None
            steam_root = _find_steam_root(info.root_dir)
            if steam_root is None:
                raise RuntimeError("Could not locate Steam root containing steamapps/")
            compatdata = steam_root / "steamapps" / "compatdata" / "291550"
            proton = Path(args.proton) if args.proton else _find_proton_binary(steam_root, compatdata)
            if proton is None or not proton.is_file():
                raise FileNotFoundError("Could not locate Proton binary; pass --proton PATH or use --launch-mode attach")
            exe = info.root_dir / ("Brawlhalla.exe" if "-noeac" in launch_flags else "BrawlhallaEAC.exe")
            if not exe.is_file():
                exe = info.root_dir / "Brawlhalla.exe"
            _kill_proton_prefix(proton, compatdata, None)
            env = dict(os.environ)
            env["STEAM_COMPAT_DATA_PATH"] = str(compatdata)
            env["STEAM_COMPAT_CLIENT_INSTALL_PATH"] = str(steam_root)
            env["SteamAppId"] = "291550"
            env["SteamGameId"] = "291550"
            env["MANGOHUD"] = "1"
            env["MANGOHUD_CONFIGFILE"] = str(mh_conf)
            cmd = [str(proton), "run", str(exe), *launch_flags]
            print(f"[{run_idx}/{args.runs}] Launching Official Proton ({args.profile}, {args.scene})...", flush=True)
            proc = subprocess.Popen(cmd, cwd=info.root_dir, env=env, start_new_session=True)
            sampler = ProcessTreeSampler(proc.pid, match_names=("brawlhalla", "wineserver"))
            sampler.start()
            mh_csv = None
            deadline = time.monotonic() + args.autostart_s + args.duration + args.warmup + 45.0
            try:
                while time.monotonic() < deadline:
                    mh_csv = _find_mangohud_csv(mh_dir, require_finished=True)
                    if mh_csv is not None:
                        time.sleep(0.5)
                        break
                    if proc.poll() is not None:
                        mh_csv = _find_mangohud_csv(mh_dir, require_finished=False)
                        break
                    time.sleep(0.5)
            finally:
                _kill_proton_prefix(proton, compatdata, proc)
                proc_metrics = sampler.stop()
            if mh_csv is None:
                mh_csv = _find_mangohud_csv(mh_dir, require_finished=False)
            if mh_csv is None:
                raise RuntimeError(f"Official Proton run did not produce MangoHud CSV in {mh_dir}")

        dst_mh = out_dir / f"{run_id}.csv"
        shutil.copy2(mh_csv, dst_mh)
        mh_stats = stats.parse_mangohud_csv(dst_mh, warmup_s=args.warmup)
        rec = stats.build_run_record(
            run_id=run_id,
            client=client_key,
            client_label=client_label,
            scene=args.scene,
            run_index=run_idx,
            launch_flags=launch_flags,
            host=host,
            config={
                "fps_cap": 240 if args.profile == "flags" else 60,
                "vsync": False,
                "warmup_s": args.warmup,
                "duration_s": args.duration,
                "autostart_s": args.autostart_s,
                "game_version": info.game_version if info else "unknown",
            },
            metrics={
                **proc_metrics,
                "mangohud": mh_stats,
            },
            raw_files={"mangohud_csv": dst_mh.name},
        )
        _write_json(out_dir / f"{run_id}.json", rec)
        print(
            f"  -> {mh_stats['avg_fps']} FPS avg | 1% low {mh_stats['one_percent_low_fps']} FPS | "
            f"RSS {proc_metrics.get('proc_rss_avg_mb', '--')} MiB",
            flush=True,
        )
    return 0


# ------------------------------------------------------------------ Subcommand: input-latency


def _resolve_monitor_and_fps(monitor: str, capture_fps: int) -> tuple[str, int, int, int]:
    """Return (monitor_name, fps, width, height)."""
    if shutil.which("hyprctl") and os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        mons = json.loads(subprocess.check_output(["hyprctl", "monitors", "-j"], text=True))
        target = next((m for m in mons if monitor == "auto" and m.get("focused")), None)
        if target is None and monitor != "auto":
            target = next((m for m in mons if m.get("name") == monitor), None)
        if target is None and mons:
            target = mons[0]
        if target is not None:
            hz = capture_fps if capture_fps > 0 else max(60, int(round(float(target.get("refreshRate", 180)))))
            return str(target["name"]), hz, int(target["width"]), int(target["height"])
    if monitor == "auto":
        raise RuntimeError("Could not auto-detect Wayland monitor; pass --monitor and --capture-fps explicitly")
    return monitor, (capture_fps if capture_fps > 0 else 180), 1920, 1080


def _read_gsr_first_frame_ts(ts_path: Path) -> tuple[float, float]:
    """Parse `<monotonic_us> <realtime_us>` written by `gpu-screen-recorder -write-first-frame-ts yes`."""
    lines = [ln.strip() for ln in ts_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    for ln in lines:
        parts = ln.split()
        if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
            return float(parts[0]), float(parts[1])
    raise ValueError(f"Could not parse GSR timestamp file: {ts_path}")


def _extract_frame_pts_us(mkv_path: Path, first_mono_us: float) -> list[float]:
    out = subprocess.check_output(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "packet=pts_time", "-of", "csv=p=0",
            str(mkv_path),
        ],
        text=True,
    )
    pts_s = [float(ln.strip()) for ln in out.splitlines() if ln.strip() and ln.strip() != "N/A"]
    if not pts_s:
        raise RuntimeError(f"ffprobe found 0 video frames in {mkv_path}")
    t0 = pts_s[0]
    return [first_mono_us + (t - t0) * 1_000_000.0 for t in pts_s]


def _compute_video_diffs(
    mkv_path: Path,
    frame_ts_us: list[float],
    press_ts_us: list[float],
    *,
    roi: str | None,
    src_w: int,
    src_h: int,
) -> tuple[list[float], dict[str, Any]]:
    import numpy as np  # type: ignore

    if roi:
        m = re.fullmatch(r"(\d+)x(\d+)\+(\d+)\+(\d+)", roi.strip())
        if not m:
            raise ValueError(f"Invalid --roi '{roi}', expected WxH+X+Y")
        rw, rh, rx, ry = (int(m.group(i)) for i in range(1, 5))
        vf = f"crop={rw}:{rh}:{rx}:{ry}"
        vw, vh = rw, rh
        roi_info: dict[str, Any] = {"mode": "explicit", "roi": roi}
    else:
        vw, vh = 640, max(180, int(round(640 * src_h / max(1, src_w))) & ~1)
        vf = f"scale={vw}:{vh}"
        roi_info = {"mode": "auto_grid", "grid": "16x9", "scale": f"{vw}x{vh}"}

    proc = subprocess.Popen(
        [
            "ffmpeg", "-v", "error", "-i", str(mkv_path),
            "-vf", vf, "-f", "rawvideo", "-pix_fmt", "gray", "-",
        ],
        stdout=subprocess.PIPE,
    )
    assert proc.stdout is not None
    frame_bytes = vw * vh
    diffs: list[float] = []
    tile_diffs: list[Any] = []
    prev_arr = None
    grid_x, grid_y = 16, 9
    tw, th = vw // grid_x, vh // grid_y

    try:
        while True:
            buf = proc.stdout.read(frame_bytes)
            if len(buf) < frame_bytes:
                break
            arr = np.frombuffer(buf, dtype=np.uint8).reshape((vh, vw)).astype(np.int16)
            if prev_arr is None:
                diffs.append(0.0)
                if not roi:
                    tile_diffs.append(np.zeros((grid_y, grid_x), dtype=np.float32))
            else:
                abs_diff = np.abs(arr - prev_arr)
                if roi:
                    diffs.append(float(abs_diff.mean()))
                else:
                    cropped = abs_diff[: grid_y * th, : grid_x * tw]
                    grid = cropped.reshape((grid_y, th, grid_x, tw)).mean(axis=(1, 3))
                    tile_diffs.append(grid)
            prev_arr = arr
    finally:
        proc.stdout.close()
        rc = proc.wait()
        if rc != 0:
            raise RuntimeError(f"ffmpeg failed decoding {mkv_path} (exit {rc})")

    n = min(len(frame_ts_us), len(diffs) if roi else len(tile_diffs))
    frame_ts_us[:] = frame_ts_us[:n]
    if roi:
        return diffs[:n], roi_info

    # Select the tile with the strongest response in [t_press + 4ms, t_press + 120ms] over idle baseline.
    stack = np.stack(tile_diffs[:n], axis=0)  # (N, 9, 16)
    ts_arr = np.asarray(frame_ts_us[:n], dtype=np.float64)
    resp_mask = np.zeros(n, dtype=bool)
    base_mask = np.zeros(n, dtype=bool)
    for t_p in press_ts_us:
        resp_mask |= (ts_arr >= t_p + 4_000.0) & (ts_arr <= t_p + 120_000.0)
        base_mask |= (ts_arr >= t_p - 150_000.0) & (ts_arr <= t_p)
    resp_energy = stack[resp_mask].mean(axis=0) if resp_mask.any() else stack.mean(axis=0)
    base_energy = stack[base_mask].mean(axis=0) if base_mask.any() else np.zeros((grid_y, grid_x))
    score = resp_energy - base_energy
    # Exclude top HUD strip (row 0) and bottom edge (row 8) if interior tiles have signal.
    interior = score[1:8, 1:15]
    iy, ix = np.unravel_index(int(np.argmax(interior)), interior.shape)
    by, bx = iy + 1, ix + 1
    roi_info["selected_tile"] = [int(bx), int(by)]
    # Average a 2x2 neighborhood centered on the active tile for sub-tile sensitivity.
    y0, y1 = max(0, by - 1), min(grid_y, by + 2)
    x0, x1 = max(0, bx - 1), min(grid_x, bx + 2)
    series = stack[:, y0:y1, x0:x1].max(axis=(1, 2)).tolist()
    return [float(x) for x in series], roi_info


def _build_uinput(device_type: str, key_name: str, button_name: str):
    from evdev import AbsInfo, UInput, ecodes  # type: ignore

    if device_type == "keyboard":
        code = getattr(ecodes, key_name)
        ui = UInput({ecodes.EV_KEY: sorted(set(range(1, 120)) | {int(code)})}, name="DopamineBH-Bench-Kbd")
        return ui, int(code)
    caps = {
        ecodes.EV_KEY: [
            ecodes.BTN_SOUTH, ecodes.BTN_EAST, ecodes.BTN_NORTH, ecodes.BTN_WEST,
            ecodes.BTN_TL, ecodes.BTN_TR, ecodes.BTN_SELECT, ecodes.BTN_START,
            ecodes.BTN_THUMBL, ecodes.BTN_THUMBR,
        ],
        ecodes.EV_ABS: [
            (ecodes.ABS_X, AbsInfo(value=0, min=-32768, max=32767, fuzz=16, flat=128, resolution=0)),
            (ecodes.ABS_Y, AbsInfo(value=0, min=-32768, max=32767, fuzz=16, flat=128, resolution=0)),
            (ecodes.ABS_RX, AbsInfo(value=0, min=-32768, max=32767, fuzz=16, flat=128, resolution=0)),
            (ecodes.ABS_RY, AbsInfo(value=0, min=-32768, max=32767, fuzz=16, flat=128, resolution=0)),
            (ecodes.ABS_Z, AbsInfo(value=0, min=0, max=255, fuzz=0, flat=0, resolution=0)),
            (ecodes.ABS_RZ, AbsInfo(value=0, min=0, max=255, fuzz=0, flat=0, resolution=0)),
            (ecodes.ABS_HAT0X, AbsInfo(value=0, min=-1, max=1, fuzz=0, flat=0, resolution=0)),
            (ecodes.ABS_HAT0Y, AbsInfo(value=0, min=-1, max=1, fuzz=0, flat=0, resolution=0)),
        ],
    }
    code = getattr(ecodes, button_name)
    ui = UInput(caps, name="Microsoft X-Box 360 pad", bustype=0x03, vendor=0x045E, product=0x028E, version=0x0110)
    return ui, int(code)


def cmd_input_latency(args: argparse.Namespace) -> int:
    if not shutil.which("gpu-screen-recorder") or not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise RuntimeError("gpu-screen-recorder, ffmpeg, and ffprobe are required for input-latency capture")

    monitor, cap_fps, src_w, src_h = _resolve_monitor_and_fps(args.monitor, args.capture_fps)
    out_dir = Path(args.out_dir).resolve()
    raw_dir = out_dir / "raw"
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_dir.mkdir(parents=True, exist_ok=True)
    scene = "input_keyboard" if args.device_type == "keyboard" else "input_controller"
    run_id = args.run_id or f"{args.client}_{scene}_r1"

    tmp_dir = ROOT / "build" / "bench" / "capture"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    mkv_path = tmp_dir / f"{run_id}.mkv"
    ts_path = tmp_dir / f"{run_id}.mkv.ts"
    for p in (mkv_path, ts_path):
        if p.exists():
            p.unlink()

    press_ts_us: list[float] = []
    ui = None
    try:
        from evdev import InputDevice, ecodes  # type: ignore

        if args.device_type == "gamepad" and args.evdev_path:
            ui = InputDevice(str(args.evdev_path))
            ev_code = int(getattr(ecodes, args.button))
            settle = min(args.settle_s, 1.0)
            print(f"Injecting onto existing virtual gamepad ({args.evdev_path}); waiting {settle:.1f}s...", flush=True)
            time.sleep(settle)
        elif args.device_type in ("keyboard", "gamepad"):
            ui, ev_code = _build_uinput(args.device_type, args.key, args.button)
            print(f"Created virtual {args.device_type} ({ui.device.path}); waiting {args.settle_s:.1f}s for window/SDL focus...", flush=True)
            time.sleep(args.settle_s)
        else:
            if not args.evdev_path:
                raise ValueError("--evdev-path is required when --device-type evdev")
            ev_code = getattr(ecodes, args.button if args.button else args.key)

        gsr_cmd = [
            "gpu-screen-recorder",
            "-w", monitor,
            "-f", str(cap_fps),
            "-fm", "vfr",
            "-c", "mkv",
            "-q", "ultra",
            "-cursor", "no",
            "-write-first-frame-ts", "yes",
            "-o", str(mkv_path),
        ]
        print(f"Recording {monitor} @ {cap_fps} Hz via gpu-screen-recorder for {args.trials} trials...", flush=True)
        gsr = subprocess.Popen(gsr_cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        try:
            # Wait for first-frame timestamp file so GSR is actively capturing before trial 1.
            wait_deadline = time.monotonic() + 10.0
            while not ts_path.is_file() and time.monotonic() < wait_deadline:
                if gsr.poll() is not None:
                    out = gsr.stdout.read() if gsr.stdout else ""
                    raise RuntimeError(f"gpu-screen-recorder exited early: {out}")
                time.sleep(0.05)
            if not ts_path.is_file():
                raise TimeoutError(f"gpu-screen-recorder did not create {ts_path}")
            time.sleep(0.5)

            if args.device_type in ("keyboard", "gamepad"):
                assert ui is not None
                rng = random.Random(20261207)
                for i in range(1, args.trials + 1):
                    wait = max(0.35, args.interval + rng.uniform(-args.jitter, args.jitter))
                    time.sleep(wait)
                    t_ns = time.clock_gettime_ns(time.CLOCK_MONOTONIC)
                    ui.write(ecodes.EV_KEY, ev_code, 1)
                    ui.syn()
                    press_ts_us.append(t_ns / 1000.0)
                    time.sleep(0.08)
                    ui.write(ecodes.EV_KEY, ev_code, 0)
                    ui.syn()
                    if i % 10 == 0 or i == args.trials:
                        print(f"  trial {i}/{args.trials}", flush=True)
            else:
                dev = InputDevice(str(args.evdev_path))
                first_mono_us, first_rt_us = _read_gsr_first_frame_ts(ts_path)
                mono_minus_rt_us = first_mono_us - first_rt_us
                print(f"Tap target input on {dev.name} ({args.trials} presses)...", flush=True)
                for ev in dev.read_loop():
                    if ev.type == ecodes.EV_KEY and ev.value == 1 and ev.code == ev_code:
                        rt_us = ev.sec * 1_000_000.0 + ev.usec
                        press_ts_us.append(rt_us + mono_minus_rt_us)
                        print(f"  captured press {len(press_ts_us)}/{args.trials}", flush=True)
                        if len(press_ts_us) >= args.trials:
                            break
            time.sleep(0.4)
        finally:
            gsr.send_signal(signal.SIGINT)
            try:
                gsr.wait(timeout=10.0)
            except subprocess.TimeoutExpired:
                gsr.kill()
                gsr.wait()
    finally:
        if ui is not None:
            ui.close()

    first_mono_us, _ = _read_gsr_first_frame_ts(ts_path)
    frame_ts_us = _extract_frame_pts_us(mkv_path, first_mono_us)
    frame_diffs, roi_info = _compute_video_diffs(
        mkv_path, frame_ts_us, press_ts_us, roi=args.roi, src_w=src_w, src_h=src_h
    )
    latency = stats.detect_input_latencies(frame_ts_us, frame_diffs, press_ts_us)

    # Write per-trial CSV
    trial_csv = out_dir / f"{run_id}.csv"
    with trial_csv.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["trial", "press_ts_us", "response_ts_us", "latency_ms", "threshold", "peak_diff", "status"])
        w.writeheader()
        w.writerows(latency["trials"])

    metrics: dict[str, Any] = {
        **{k: v for k, v in latency.items() if k != "trials"},
        "capture_fps": cap_fps,
        "captured_frames": len(frame_ts_us),
        "device_type": args.device_type,
        "roi": roi_info,
    }
    if args.boot_log and Path(args.boot_log).is_file():
        metrics["internal_input_timing"] = stats.parse_input_timing_log(
            Path(args.boot_log).read_text(encoding="utf-8", errors="replace")
        )

    rec = stats.build_run_record(
        run_id=run_id,
        client=args.client,
        client_label=args.client_label or args.client,
        scene=scene,
        run_index=1,
        launch_flags=[],
        host=collect_host_info(),
        config={
            "fps_cap": args.fps_cap,
            "vsync": False,
            "capture_monitor": monitor,
            "capture_fps": cap_fps,
            "trials": args.trials,
        },
        metrics=metrics,
        raw_files={"trials_csv": trial_csv.name},
    )
    _write_json(out_dir / f"{run_id}.json", rec)
    print(
        f"input-latency ({args.client}, {args.device_type}): valid {latency['valid_trials']}/{latency['total_trials']} | "
        f"median={latency['median_ms']} ms | mean={latency['mean_ms']} ms | p95={latency['p95_ms']} ms | max={latency['max_ms']} ms",
        flush=True,
    )

    if not args.keep_video:
        mkv_path.unlink(missing_ok=True)
        ts_path.unlink(missing_ok=True)
    return 0


# ------------------------------------------------------------------ Subcommand: net-loopback


def _parse_tcpdump_udp(pcap: Path) -> dict[str, Any]:
    if not pcap.is_file() or not shutil.which("tcpdump"):
        return {}
    out = subprocess.check_output(["tcpdump", "-tt", "-nn", "-q", "-r", str(pcap)], text=True, stderr=subprocess.DEVNULL)
    ts: list[float] = []
    for line in out.splitlines():
        parts = line.split()
        if parts:
            try:
                ts.append(float(parts[0]))
            except ValueError:
                pass
    if len(ts) < 2:
        return {"packets": len(ts)}
    gaps_ms = sorted((ts[i] - ts[i - 1]) * 1000.0 for i in range(1, len(ts)))
    mean_gap = sum(gaps_ms) / len(gaps_ms)
    jitter = sum(abs(g - mean_gap) for g in gaps_ms) / len(gaps_ms)
    return {
        "packets": len(ts),
        "mean_gap_ms": round(mean_gap, 3),
        "p95_gap_ms": round(stats.percentile_sorted(gaps_ms, 0.95), 3),
        "max_gap_ms": round(gaps_ms[-1], 3),
        "inter_packet_jitter_ms": round(jitter, 3),
    }


class _UdpImpairmentProxy:
    """Unprivileged bidirectional UDP relay injecting Gaussian delay/jitter and correlated loss."""

    def __init__(
        self,
        *,
        host_port: int = 27901,
        guest_port: int = 27902,
        proxy_for_host_port: int = 27911,
        proxy_for_guest_port: int = 27912,
        delay_ms: float = 0.0,
        jitter_ms: float = 0.0,
        loss_pct: float = 0.0,
        corr_pct: float = 0.0,
        seed: int = 20261207,
    ) -> None:
        self.delay_ms = delay_ms
        self.jitter_ms = jitter_ms
        self.drop_prob = max(0.0, min(1.0, loss_pct / 100.0))
        self.corr = max(0.0, min(1.0, corr_pct / 100.0))
        self._rng = random.Random(seed)
        self._last_drop = False
        self._stop = threading.Event()
        self._cv = threading.Condition()
        self._heap: list[tuple[float, int, socket.socket, tuple[str, int], bytes]] = []
        self._seq = 0
        self._recv_ts: list[float] = []
        self.packets_seen = 0
        self.packets_forwarded = 0
        self.packets_dropped = 0

        self._s_h2g = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._s_h2g.bind(("127.0.0.1", proxy_for_host_port))
        self._s_h2g.setblocking(False)
        self._s_g2h = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._s_g2h.bind(("127.0.0.1", proxy_for_guest_port))
        self._s_g2h.setblocking(False)
        self.proxy_for_host_port = self._s_h2g.getsockname()[1]
        self.proxy_for_guest_port = self._s_g2h.getsockname()[1]
        self._host_addr = ("127.0.0.1", host_port)
        self._guest_addr = ("127.0.0.1", guest_port)
        self._rx_thread = threading.Thread(target=self._rx_loop, daemon=True)
        self._tx_thread = threading.Thread(target=self._tx_loop, daemon=True)

    def start(self) -> None:
        self._rx_thread.start()
        self._tx_thread.start()

    def _should_drop(self) -> bool:
        if self.drop_prob <= 0.0:
            return False
        p = self.corr + (1.0 - self.corr) * self.drop_prob if self._last_drop else (1.0 - self.corr) * self.drop_prob
        self._last_drop = self._rng.random() < p
        return self._last_drop

    def _rx_loop(self) -> None:
        socks = (self._s_h2g, self._s_g2h)
        while not self._stop.is_set():
            readable, _, _ = select.select(socks, (), (), 0.05)
            now = time.monotonic()
            for s in readable:
                while True:
                    try:
                        data, _ = s.recvfrom(4096)
                    except BlockingIOError:
                        break
                    except OSError:
                        return
                    self.packets_seen += 1
                    self._recv_ts.append(now)
                    # Keep NcTrainLink CONTROL=0 packets reliable (like Steam Sockets) so loss presets test P2P GAME=1 frames cleanly.
                    is_control = len(data) > 0 and data[0] == 0
                    if not is_control and self._should_drop():
                        self.packets_dropped += 1
                        continue
                    d_ms = self.delay_ms + (self._rng.gauss(0.0, self.jitter_ms) if self.jitter_ms > 0.0 else 0.0)
                    deliver_at = now + max(0.0, d_ms) / 1000.0
                    dst = self._guest_addr if s is self._s_h2g else self._host_addr
                    tx_sock = self._s_g2h if s is self._s_h2g else self._s_h2g
                    with self._cv:
                        self._seq += 1
                        heapq.heappush(self._heap, (deliver_at, self._seq, tx_sock, dst, data))
                        self._cv.notify()

    def _tx_loop(self) -> None:
        while not self._stop.is_set():
            with self._cv:
                while not self._heap and not self._stop.is_set():
                    self._cv.wait(timeout=0.05)
                if self._stop.is_set() and not self._heap:
                    break
                if not self._heap:
                    continue
                due = self._heap[0][0]
                now = time.monotonic()
                if due > now:
                    self._cv.wait(timeout=due - now)
                    continue
                _, _, tx_sock, dst, data = heapq.heappop(self._heap)
            try:
                tx_sock.sendto(data, dst)
                self.packets_forwarded += 1
            except OSError:
                pass

    def stop(self) -> dict[str, Any]:
        self._stop.set()
        with self._cv:
            self._cv.notify_all()
        self._rx_thread.join(timeout=2.0)
        self._tx_thread.join(timeout=2.0)
        self._s_h2g.close()
        self._s_g2h.close()
        res: dict[str, Any] = {
            "packets": self.packets_seen,
            "packets_forwarded": self.packets_forwarded,
            "packets_dropped": self.packets_dropped,
            "observed_loss_pct": round(100.0 * self.packets_dropped / self.packets_seen, 2) if self.packets_seen else 0.0,
        }
        if len(self._recv_ts) >= 2:
            gaps_ms = sorted((self._recv_ts[i] - self._recv_ts[i - 1]) * 1000.0 for i in range(1, len(self._recv_ts)))
            mean_gap = sum(gaps_ms) / len(gaps_ms)
            jitter = sum(abs(g - mean_gap) for g in gaps_ms) / len(gaps_ms)
            res.update({
                "mean_gap_ms": round(mean_gap, 3),
                "p95_gap_ms": round(stats.percentile_sorted(gaps_ms, 0.95), 3),
                "max_gap_ms": round(gaps_ms[-1], 3),
                "inter_packet_jitter_ms": round(jitter, 3),
            })
        return res


def cmd_net_loopback(args: argparse.Namespace) -> int:
    client_dir = (args.out or (ROOT / "build" / "client")).resolve()
    plat = platforms.current()
    bin_path = client_dir / plat.client_binary_name
    if not bin_path.is_file():
        raise FileNotFoundError(f"Client binary not built ({bin_path}). Run: python3 dopamine.py build")
    installs = paths.find_installs(args.game)
    if not installs:
        raise FileNotFoundError("No Brawlhalla installation found. Pass --game <path>.")
    info = installs[0]

    mode = args.netem_mode
    if mode == "auto":
        has_sudo_tc = (
            not args.no_netem
            and bool(shutil.which("tc"))
            and subprocess.run(["sudo", "-n", "true"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
        )
        mode = "tc" if has_sudo_tc else "proxy"

    out_dir = Path(args.out_dir).resolve()
    raw_dir = out_dir / "raw"
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_dir.mkdir(parents=True, exist_ok=True)
    host = collect_host_info()
    total_seconds = float(args.duration) + 20.0

    for idx, profile in enumerate(args.profiles, start=1):
        if profile not in NETEM_PROFILES:
            raise ValueError(f"Unknown netem profile '{profile}' (valid: {list(NETEM_PROFILES)})")
        netem_args = NETEM_PROFILES[profile]
        d_ms, jit_ms, loss_pct, corr_pct = PROXY_PROFILE_PARAMS[profile]
        run_id = f"dopaminebh_net_loopback_{profile}"
        pcap_path = raw_dir / f"{run_id}.pcap"
        if pcap_path.exists():
            pcap_path.unlink()

        storage_host = raw_dir / f"{run_id}_host_storage"
        storage_guest = raw_dir / f"{run_id}_guest_storage"
        for st in (storage_host, storage_guest):
            if st.exists():
                shutil.rmtree(st)
            st.mkdir(parents=True)

        cfg = dopamine.load_config()
        cfg["fpsCap"] = 240
        cfg["vsync"] = False
        cfg["perfOverlay"] = "off"
        cfg["audioMode"] = "muted"
        dopamine.write_engine_json(storage_host, cfg)
        dopamine.write_engine_json(storage_guest, cfg)

        host_csv = raw_dir / f"{run_id}_host.csv"
        guest_csv = raw_dir / f"{run_id}_guest.csv"

        proxy: _UdpImpairmentProxy | None = None
        if mode == "proxy" and not args.no_netem:
            proxy = _UdpImpairmentProxy(
                delay_ms=d_ms, jitter_ms=jit_ms, loss_pct=loss_pct, corr_pct=corr_pct
            )
            host_udp_spec = f"27901:{proxy.proxy_for_host_port}:host"
            guest_udp_spec = f"27902:{proxy.proxy_for_guest_port}:guest"
        else:
            host_udp_spec = "27901:27902:host"
            guest_udp_spec = "27902:27901:guest"

        env_host = dopamine.build_launch_env(
            info, storage_host, client_dir, cfg,
            offline=True, seconds=total_seconds, shots=None, log_file=storage_host / "boot.txt",
            disable_mods=True,
            extra_env={
                "DOPAMINE_TRAIN_UDP": host_udp_spec,
                "DOPAMINE_TRAIN_AUTO": "1",
                "DOPAMINE_BENCH_CSV": str(host_csv),
            },
        )
        env_guest = dopamine.build_launch_env(
            info, storage_guest, client_dir, cfg,
            offline=True, seconds=total_seconds, shots=None, log_file=storage_guest / "boot.txt",
            disable_mods=True,
            extra_env={
                "DOPAMINE_TRAIN_UDP": guest_udp_spec,
                "DOPAMINE_TRAIN_AUTO": "1",
                "DOPAMINE_BENCH_CSV": str(guest_csv),
            },
        )

        netem_active = False
        tcpdump_proc: subprocess.Popen[bytes] | None = None
        cap_stats: dict[str, Any] = {}
        try:
            if proxy is not None:
                proxy.start()
            elif mode == "tc" and netem_args and not args.no_netem:
                subprocess.run(
                    ["sudo", "tc", "qdisc", "replace", "dev", args.iface, "root", "netem", *netem_args],
                    check=True,
                )
                netem_active = True

            if mode == "tc" and shutil.which("tcpdump") and not args.no_pcap:
                tcpdump_proc = subprocess.Popen(
                    ["sudo", "tcpdump", "-i", args.iface, "-nn", "-U", "-w", str(pcap_path), "udp", "and", "(port", "27901", "or", "port", "27902)"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )

            micro = run_micro_bench(check=False)
            print(f"[{idx}/{len(args.profiles)}] Running net-loopback profile '{profile}' ({mode}: {' '.join(netem_args) or 'none'}) for {total_seconds:.0f}s...", flush=True)
            p_host = subprocess.Popen([str(bin_path)], cwd=client_dir, env=env_host)
            time.sleep(0.5)
            p_guest = subprocess.Popen([str(bin_path)], cwd=client_dir, env=env_guest)
            rc_h = p_host.wait(timeout=total_seconds + 60.0)
            rc_g = p_guest.wait(timeout=total_seconds + 60.0)
            if rc_h != 0 or rc_g != 0:
                raise RuntimeError(f"Loopback peer failed (host={rc_h}, guest={rc_g})")
        finally:
            if proxy is not None:
                cap_stats = proxy.stop()
            if tcpdump_proc is not None:
                subprocess.run(["sudo", "kill", "-INT", str(tcpdump_proc.pid)], stderr=subprocess.DEVNULL)
                try:
                    tcpdump_proc.wait(timeout=5.0)
                except subprocess.TimeoutExpired:
                    tcpdump_proc.kill()
            if netem_active:
                subprocess.run(["sudo", "tc", "qdisc", "del", "dev", args.iface, "root"], check=False, stderr=subprocess.DEVNULL)

        host_boot = (storage_host / "boot.txt").read_text(encoding="utf-8", errors="replace")
        guest_boot = (storage_guest / "boot.txt").read_text(encoding="utf-8", errors="replace")
        host_log = stats.parse_p2p_log(host_boot)
        guest_log = stats.parse_p2p_log(guest_boot)
        host_frame_stats = stats.parse_dopamine_bench_csv(host_csv, warmup_s=20.0) if host_csv.is_file() else {}
        if not cap_stats and pcap_path.is_file():
            cap_stats = _parse_tcpdump_udp(pcap_path)

        dst_csv = out_dir / f"{run_id}.csv"
        if host_csv.is_file():
            shutil.copy2(host_csv, dst_csv)

        rec = stats.build_run_record(
            run_id=run_id,
            client="dopaminebh",
            client_label="DopamineBH P2P Loopback",
            scene="net_loopback",
            run_index=idx,
            launch_flags=[],
            host=host,
            config={
                "fps_cap": 240,
                "vsync": False,
                "profile": profile,
                "netem_args": " ".join(netem_args),
                "impairment_backend": "none" if args.no_netem else ("tc_netem" if mode == "tc" else "proxy"),
                "duration_s": args.duration,
            },
            metrics={
                "profile": profile,
                "netem_args": " ".join(netem_args),
                "impairment_backend": "none" if args.no_netem else ("tc_netem" if mode == "tc" else "proxy"),
                "host_p2p": host_log.get("p2p", {}),
                "guest_p2p": guest_log.get("p2p", {}),
                "host_perf": host_log.get("dopamine_perf", {}),
                "host_one_percent_low_fps": host_frame_stats.get("one_percent_low_fps"),
                "host_frametime_stats": host_frame_stats,
                "capture": cap_stats,
                "udp_ringbuffer_micro": micro["micro"]["udp_ringbuffer"],
            },
            raw_files={"host_csv": dst_csv.name} if dst_csv.is_file() else {},
        )
        _write_json(out_dir / f"{run_id}.json", rec)
        hp = rec["metrics"]["host_p2p"]
        print(
            f"  -> ping={hp.get('ping_ms', '--')}ms delay={hp.get('input_delay_frames', '--')}f "
            f"rollbacks={hp.get('rollbacks', '--')} deepest={hp.get('deepest_rollback', '--')} "
            f"desyncs={hp.get('desyncs', '--')} pkts={cap_stats.get('packets', '--')}",
            flush=True,
        )
        pcap_path.unlink(missing_ok=True)
    return 0


# ------------------------------------------------------------------ Subcommand: summarize


def cmd_summarize(args: argparse.Namespace) -> int:
    in_dir = Path(args.dir).resolve()
    records: list[dict[str, Any]] = []
    for p in sorted(in_dir.glob("*.json")):
        try:
            obj = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(obj, dict) and obj.get("schema_version") == 1 and "scene" in obj and "metrics" in obj:
            records.append(obj)
    md = stats.summarize_runs(records)
    print(md)
    if args.out_md:
        Path(args.out_md).write_text(md, encoding="utf-8")
    return 0


# ------------------------------------------------------------------ CLI


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="bench_suite", description="DopamineBH benchmark suite")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_m = sub.add_parser("micro", help="Run native C pacer & UDP ringbuffer micro-benchmark")
    p_m.add_argument("--json", type=Path, default=None)
    p_m.add_argument("--check", action="store_true")
    p_m.add_argument("--max-p50-us", type=float, default=250.0)

    p_d = sub.add_parser("dopamine", help="Benchmark DopamineBH client (menu or fixed replay)")
    p_d.add_argument("--scene", choices=("menu", "replay"), default="menu")
    p_d.add_argument("--replay", type=Path, default=None)
    p_d.add_argument("--runs", type=int, default=1)
    p_d.add_argument("--duration", type=float, default=30.0)
    p_d.add_argument("--warmup", type=float, default=2.0)
    p_d.add_argument("--fps", type=int, default=240)
    p_d.add_argument("--renderer", choices=("metal", "opengl", "dx11", "dx12", "vulkan"), default=None)
    p_d.add_argument("--overlay", choices=("off", "compact", "full"), default="off")
    p_d.add_argument("--audio-mode", default=None)
    p_d.add_argument("--with-mods", action="store_true")
    p_d.add_argument("--mangohud", action="store_true")
    p_d.add_argument("--game", type=Path, default=None)
    p_d.add_argument("--out", type=Path, default=None)
    p_d.add_argument("--out-dir", type=Path, default=ROOT / "build" / "bench")
    p_d.add_argument("--label", default=None)

    p_o = sub.add_parser("official", help="Benchmark Official Brawlhalla via Proton/MangoHud")
    p_o.add_argument("--profile", choices=("stock", "flags"), default="stock")
    p_o.add_argument("--scene", choices=("menu", "replay"), default="menu")
    p_o.add_argument("--launch-mode", choices=("proton", "attach"), default="proton")
    p_o.add_argument("--proton", type=Path, default=None)
    p_o.add_argument("--runs", type=int, default=1)
    p_o.add_argument("--start-run-index", type=int, default=1)
    p_o.add_argument("--duration", type=float, default=30.0)
    p_o.add_argument("--warmup", type=float, default=5.0)
    p_o.add_argument("--autostart-s", type=int, default=15)
    p_o.add_argument("--game", type=Path, default=None)
    p_o.add_argument("--out-dir", type=Path, default=ROOT / "build" / "bench")
    p_o.add_argument("--label", default=None)

    p_i = sub.add_parser("input-latency", help="Measure end-to-end keyboard/controller latency via GSR + uinput/evdev")
    p_i.add_argument("--client", required=True)
    p_i.add_argument("--client-label", default=None)
    p_i.add_argument("--device-type", choices=("keyboard", "gamepad", "evdev"), required=True)
    p_i.add_argument("--evdev-path", type=Path, default=None)
    p_i.add_argument("--key", default="KEY_SPACE")
    p_i.add_argument("--button", default="BTN_SOUTH")
    p_i.add_argument("--trials", type=int, default=40)
    p_i.add_argument("--interval", type=float, default=1.2)
    p_i.add_argument("--jitter", type=float, default=0.35)
    p_i.add_argument("--settle-s", type=float, default=3.0)
    p_i.add_argument("--monitor", default="auto")
    p_i.add_argument("--capture-fps", type=int, default=0)
    p_i.add_argument("--fps-cap", type=int, default=240)
    p_i.add_argument("--roi", default=None)
    p_i.add_argument("--boot-log", type=Path, default=None)
    p_i.add_argument("--keep-video", action="store_true")
    p_i.add_argument("--out-dir", type=Path, default=ROOT / "build" / "bench")
    p_i.add_argument("--run-id", default=None)

    p_n = sub.add_parser("net-loopback", help="Benchmark DopamineBH P2P rollback under tc netem / proxy impairment")
    p_n.add_argument("--duration", type=float, default=20.0)
    p_n.add_argument("--profiles", nargs="+", default=list(NETEM_PROFILES.keys()))
    p_n.add_argument("--netem-mode", choices=("auto", "proxy", "tc"), default="auto")
    p_n.add_argument("--iface", default="lo")
    p_n.add_argument("--no-netem", action="store_true")
    p_n.add_argument("--no-pcap", action="store_true")
    p_n.add_argument("--game", type=Path, default=None)
    p_n.add_argument("--out", type=Path, default=None)
    p_n.add_argument("--out-dir", type=Path, default=ROOT / "build" / "bench")

    p_s = sub.add_parser("summarize", help="Render Markdown comparison tables from run JSON files")
    p_s.add_argument("--dir", type=Path, required=True)
    p_s.add_argument("--out-md", type=Path, default=None)

    args = ap.parse_args(argv)
    dispatch = {
        "micro": cmd_micro,
        "dopamine": cmd_dopamine,
        "official": cmd_official,
        "input-latency": cmd_input_latency,
        "net-loopback": cmd_net_loopback,
        "summarize": cmd_summarize,
    }
    return dispatch[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
