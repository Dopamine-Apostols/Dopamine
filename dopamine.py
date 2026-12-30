#!/usr/bin/env python3
"""DopamineBH unified CLI: setup, doctor, build, run, bench, test, clean."""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipeline import build_client, paths, platforms, telemetry, toolchain

_PLAT = platforms.current()

DEFAULT_CONFIG = {
    "renderer": _PLAT.default_renderer,
    "displayMode": "game",
    "vsync": False,
    "fpsCap": 120,
    "precisionPacer": True,
    "directPresent": True,
    "pcoreQos": True,
    "gcMinBaseMb": 128,
    "gcDeferInMatch": True,
    "fastNet": True,
    "audioMode": _PLAT.default_audio_mode,
    "perfOverlay": "off",
    "perfOverlayPos": "top-left",
    "onlineMode": "official",
    "offlineMode": False,
    "telemetryOptIn": False,
    "extraArgs": [],
    "linux": {
        "sdlVideoDriver": "auto",
        "preferDedicatedGpu": True,
        "gamemode": False,
        "wineBinary": "",
        "winePrefix": "",
    },
    "macos": {
        "metalHud": False,
    },
    "windows": {
        "gcThreadPriority": "normal",
    },
}


def data_root() -> Path:
    return paths.data_root(ROOT)


def config_path() -> Path:
    return data_root() / "build" / "dopamine-config.json"


def load_config() -> dict:
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    p = config_path()
    if p.exists():
        try:
            loaded = json.loads(p.read_text(encoding="utf-8"))
            for key in ("linux", "macos", "windows"):
                if isinstance(loaded.get(key), dict):
                    cfg[key].update(loaded.pop(key))
            has_online_mode = "onlineMode" in loaded
            cfg.update(loaded)
            if not has_online_mode and cfg.get("offlineMode"):
                cfg["onlineMode"] = "offline"
        except Exception as exc:
            print(f"Warning: failed to parse {p} ({exc}); using default config.", file=sys.stderr)
    return cfg


def save_config(cfg: dict) -> None:
    p = config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")


def write_engine_json(storage: Path, cfg: dict) -> None:
    storage.mkdir(parents=True, exist_ok=True)
    engine_cfg = {
        "renderer": cfg.get("renderer", _PLAT.default_renderer),
        "displayMode": cfg.get("displayMode", "game"),
        "vsync": bool(cfg.get("vsync", False)),
        "fpsCap": cfg.get("fpsCap", 120),
        "fullscreenMode": "borderless",
    }
    (storage / "engine.json").write_text(json.dumps(engine_cfg, indent=2) + "\n", encoding="utf-8")


def resolve_online_mode(cfg: dict, *, offline: bool = False, online_mode: str | None = None) -> str:
    if online_mode in ("official", "p2p", "offline"):
        return online_mode
    if offline:
        return "offline"
    cfg_mode = str(cfg.get("onlineMode", "")).strip().lower()
    if cfg_mode in ("official", "p2p", "offline"):
        return cfg_mode
    return "offline" if cfg.get("offlineMode", False) else "official"


def build_launch_env(info: paths.InstallInfo, storage: Path, client_dir: Path, cfg: dict,
                     *, offline: bool, seconds: float | None, shots: list[str] | None, log_file: Path,
                     plat: platforms.PlatformBackend | None = None,
                     online_mode: str | None = None,
                     open_online_training: bool = False,
                     disable_mods: bool = False,
                     extra_env: dict[str, str] | None = None) -> dict[str, str]:
    backend = plat or platforms.current()
    env = dict(os.environ)
    env["BH_PORT_APP_DIR"] = str(info.resources_dir)
    env["BH_PORT_STORAGE_DIR"] = str(storage)
    env["BH_PORT_LOG"] = str(log_file)
    env["BH_PORT_FPS_CAP"] = str(cfg.get("fpsCap", 120))
    env["DOPAMINE_RENDERER"] = str(cfg.get("renderer", backend.default_renderer))
    env["DOPAMINE_PACER"] = "1" if cfg.get("precisionPacer", True) else "0"
    if not cfg.get("precisionPacer", True):
        env["DOPAMINE_PACING"] = "off"
    env["DOPAMINE_DIRECT_PRESENT"] = "1" if cfg.get("directPresent", True) else "0"
    env["DOPAMINE_QOS"] = "1" if cfg.get("pcoreQos", True) else "0"
    env["DOPAMINE_REALTIME_QOS"] = "1" if cfg.get("pcoreQos", True) else "0"
    env["DOPAMINE_GC_DEFER"] = "1" if cfg.get("gcDeferInMatch", True) else "0"
    env["DOPAMINE_FAST_NET"] = "1" if cfg.get("fastNet", True) else "0"
    env["DOPAMINE_OVERLAY"] = str(cfg.get("perfOverlay", "off"))
    env["DOPAMINE_OVERLAY_POS"] = str(cfg.get("perfOverlayPos", "top-left"))
    env["HL_GC_MIN_BASE"] = str(int(cfg.get("gcMinBaseMb", 128)) * 1024 * 1024)
    env["HL_GC_THREADS"] = str(min(8, max(2, (os.cpu_count() or 4) // 2)))

    mode = resolve_online_mode(cfg, offline=offline, online_mode=online_mode)
    env["DOPAMINE_ONLINE_MODE"] = mode
    if open_online_training:
        env["DOPAMINE_OPEN_ONLINE_TRAINING"] = "1"
    if mode == "official":
        env["DOPAMINE_STEAM_P2P"] = "1"
    elif mode == "p2p":
        env["BH_PORT_OFFLINE"] = "1"
        env["DOPAMINE_OFFLINE"] = "1"
        env["DOPAMINE_STEAM_P2P"] = "1"
    else:
        env["BH_PORT_OFFLINE"] = "1"
        env["DOPAMINE_OFFLINE"] = "1"
        env["DOPAMINE_STEAM_P2P"] = "0"
    effective_offline = mode == "offline"
    if cfg.get("audioMode") == "muted":
        env["DOPAMINE_MUTE_AUDIO"] = "1"
    helper = client_dir / "dopamine-audio-helper"
    if helper.exists() and cfg.get("audioMode") != "muted":
        env["DOPAMINE_AUDIO_HELPER"] = str(helper)
    if seconds is not None and seconds > 0:
        env["BH_PORT_SECONDS"] = str(seconds)
    if shots:
        abs_shots = []
        for s in shots:
            if "@" in s:
                p_part, f_part = s.rsplit("@", 1)
                abs_shots.append(f"{Path(p_part).resolve()}@{f_part}")
            else:
                abs_shots.append(str(Path(s).resolve()))
        env["BH_PORT_SHOTS"] = ",".join(abs_shots)

    # Active mods override folder (non-destructive overlay read by runtime if configured)
    mods_dir = data_root() / "build" / "mods-active"
    if disable_mods:
        env.pop("DOPAMINE_MODS_DIR", None)
    elif mods_dir.is_dir():
        env["DOPAMINE_MODS_DIR"] = str(mods_dir)

    # Local UI art (ui-assets/, never committed): the Match Stats background
    ui_dir = paths.ui_assets_dir(ROOT)
    if ui_dir is not None:
        env["DOPAMINE_UI_DIR"] = str(ui_dir)

    backend.launch_env_extras(info.resources_dir, client_dir, env, offline=effective_offline, cfg=cfg)
    if extra_env:
        env.update(extra_env)
    return env


def cmd_steam_doctor(args: argparse.Namespace) -> int:
    from pipeline import steam_attest
    return steam_attest.doctor(args.game, write=args.write, ticket=args.ticket, build=args.build)


def cmd_doctor(args: argparse.Namespace) -> int:
    doc = toolchain.doctor()
    installs = paths.find_installs(args.game)
    droot = data_root()
    client_bin = droot / "build" / "client" / platforms.current().client_binary_name
    report = {
        "flatpak": paths.is_flatpak(),
        "app_root": str(ROOT),
        "data_root": str(droot),
        "toolchain": doc,
        "installs": [
            {
                "version": i.game_version,
                "platform": i.platform_kind,
                "resources": str(i.resources_dir),
                "swf_sha256": i.swf_sha256,
                "steam_air": i.has_steam_air,
                "sound_engine": i.has_sound_engine,
            }
            for i in installs
        ],
        "client_binary": str(client_bin) if client_bin.exists() else None,
        "client_size_mb": round(client_bin.stat().st_size / (1024 * 1024), 2) if client_bin.exists() else None,
    }
    print(json.dumps(report, indent=2))
    return 0


def cmd_setup(args: argparse.Namespace) -> int:
    if getattr(args, "haxe_only", False):
        hb = toolchain.ensure_haxe()
        toolchain.ensure_haxelib_shim()
        print("Haxe ready:", hb)
        return 0
    res = toolchain.ensure_toolchain()
    toolchain.ensure_haxelib_shim()
    toolchain.ensure_ui_fonts()
    print("Toolchain ready:", {k: str(v) for k, v in res.items()})
    return 0


def cmd_build(args: argparse.Namespace) -> int:
    if getattr(args, "helpers_only", False):
        out = (args.out or (data_root() / "build" / "client")).resolve()
        helpers = build_client.build_native_helpers(out)
        print("Native helpers ready:", {k: str(v) for k, v in helpers.items()})
        return 0
    try:
        build_client.build_all(game_dir=args.game, work_dir=args.work, out_dir=args.out, force=args.force)
        return 0
    except build_client.BuildError as e:
        print(f"BUILD FAILED: {e}", file=sys.stderr)
        return 1


def cmd_run(args: argparse.Namespace) -> int:
    droot = data_root()
    client_dir = (args.out or (droot / "build" / "client")).resolve()
    bin_path = client_dir / platforms.current().client_binary_name
    if not bin_path.exists():
        print(f"Client binary not built yet ({bin_path}). Run: python3 dopamine.py build", file=sys.stderr)
        return 1
    installs = paths.find_installs(args.game)
    if not installs:
        print("No Brawlhalla installation found. Pass --game <path>.", file=sys.stderr)
        return 1
    info = installs[0]
    cfg = load_config()
    if getattr(args, "renderer", None) is not None:
        cfg["renderer"] = args.renderer
    if args.fps is not None:
        cfg["fpsCap"] = args.fps
    if args.vsync is not None:
        cfg["vsync"] = args.vsync
    if getattr(args, "overlay", None) is not None:
        cfg["perfOverlay"] = args.overlay
    if getattr(args, "overlay_pos", None) is not None:
        cfg["perfOverlayPos"] = args.overlay_pos
    storage = (args.storage or (droot / "build" / "storage")).resolve()
    write_engine_json(storage, cfg)
    log_file = storage / "boot.txt"
    if log_file.exists():
        log_file.unlink()

    req_mode = getattr(args, "mode", None)
    if getattr(args, "p2p", False):
        req_mode = "p2p"
    effective_mode = resolve_online_mode(cfg, offline=args.offline, online_mode=req_mode)
    try:
        env = build_launch_env(
            info, storage, client_dir, cfg,
            offline=args.offline, online_mode=req_mode,
            open_online_training=getattr(args, "online_training", False),
            seconds=args.seconds, shots=args.shots, log_file=log_file,
        )
    except platforms.LaunchBlocked as e:
        print(str(e), file=sys.stderr, flush=True)
        return 2
    cmd = [str(bin_path)] + list(cfg.get("extraArgs", [])) + (args.extra or [])
    cmd = platforms.current().wrap_launch_cmd(cmd, cfg)
    telem = storage / "dopamine-telemetry.json"
    pre_telem_mtime_ns = telem.stat().st_mtime_ns if telem.is_file() else None
    print(f"Launching {bin_path.name} ({platform.machine()}) against {info.resources_dir}", flush=True)
    t0 = time.monotonic()
    try:
        rc = subprocess.call(cmd, cwd=client_dir, env=env, timeout=(args.seconds + 45) if args.seconds else None)
    except subprocess.TimeoutExpired:
        print(f"Timed out after {args.seconds + 45}s", file=sys.stderr)
        rc = 124
    print(f"Exited with code {rc} in {time.monotonic() - t0:.1f}s (log: {log_file})", flush=True)
    if telem.exists():
        print("Telemetry:", telem.read_text(encoding="utf-8").strip(), flush=True)
    telemetry.maybe_submit_session(
        telem_path=telem,
        cfg=cfg,
        online_mode=effective_mode,
        seconds_arg=args.seconds,
        pre_launch_mtime_ns=pre_telem_mtime_ns,
        brawlhalla_version=info.game_version,
        root=ROOT,
        data_root=droot,
    )
    return rc


def cmd_bench(args: argparse.Namespace) -> int:
    from benchmarks import bench_suite

    if args.micro:
        try:
            bench_suite.run_micro_bench(json_out=args.json, check=args.check, max_p50_us=args.max_p50_us)
            return 0
        except Exception as e:
            print(f"MICRO BENCH FAILED: {e}", file=sys.stderr)
            return 1

    duration = args.duration if args.duration is not None else (args.seconds if args.seconds is not None else 30.0)
    scene = "replay" if args.replay else "menu"
    ns = argparse.Namespace(
        scene=scene,
        replay=args.replay,
        runs=args.runs,
        duration=duration,
        warmup=args.warmup,
        fps=args.fps,
        renderer=args.renderer,
        overlay=args.overlay or "off",
        overlay_pos=args.overlay_pos,
        audio_mode=args.audio_mode,
        with_mods=args.with_mods,
        mangohud=args.mangohud,
        presentmon=args.presentmon,
        game=args.game,
        out=args.out,
        out_dir=args.out_dir or (data_root() / "build" / "bench"),
        label=None,
    )
    try:
        bench_suite.run_dopamine_bench(ns)
        return 0
    except Exception as e:
        print(f"BENCHMARK FAILED: {e}", file=sys.stderr)
        return 1


def _find_llvm_tool(plat: platforms.PlatformBackend, name: str) -> list[str] | None:
    if found := shutil.which(name):
        return [found]
    if plat.name == "macos":
        res = subprocess.run(["xcrun", "--find", name], capture_output=True, text=True)
        if res.returncode == 0 and res.stdout.strip():
            return [res.stdout.strip()]
    elif plat.name == "windows":
        cc = Path(shutil.which(plat.c_compiler()) or plat.c_compiler())
        cand = cc.parent / f"{name}{plat.exe_suffix}"
        if cand.is_file():
            return [str(cand)]
    return None


def _ensure_native_test_binary(coverage: bool | None = None) -> Path | None:
    plat = platforms.current()
    native_dir = ROOT / "native"
    sources = plat.native_test_sources(native_dir)
    if not all(s.is_file() for s in sources):
        return None
    use_cov = (os.environ.get("DOPAMINE_COVERAGE") == "1") if coverage is None else coverage
    test_dir = data_root() / "build" / "native-test"
    test_dir.mkdir(parents=True, exist_ok=True)
    test_bin = test_dir / f"test_native{plat.exe_suffix}"
    mode_file = test_dir / ".cov-mode"
    want_mode = "1" if use_cov else "0"
    cur_mode = mode_file.read_text(encoding="utf-8").strip() if mode_file.is_file() else None
    headers = list((native_dir / "common").glob("*.h")) + list((native_dir / plat.name).glob("*.h"))
    newest_src = max(p.stat().st_mtime for p in sources + headers)
    if not test_bin.exists() or test_bin.stat().st_mtime < newest_src or cur_mode != want_mode:
        cc = plat.c_compiler()
        cmd = [cc, *[str(s) for s in sources], "-o", str(test_bin), *plat.test_native_flags(native_dir)]
        if use_cov:
            cmd.extend(["-fprofile-instr-generate", "-fcoverage-mapping"])
        res = subprocess.run(cmd, cwd=ROOT)
        if res.returncode != 0:
            return None
        mode_file.write_text(want_mode, encoding="utf-8")
    return test_bin


def cmd_replay_sim(args: argparse.Namespace) -> int:
    replay = Path(args.replay).resolve()
    if not replay.exists():
        print(f"Replay not found: {replay}", file=sys.stderr)
        return 1
    out_file = Path(args.out).resolve()
    droot = data_root()
    client_dir = (args.client_dir or (droot / "build" / "client")).resolve()
    work_dir = (args.work or (droot / "build" / "work")).resolve()
    installs = paths.find_installs(args.game)
    if not installs:
        print("No Brawlhalla installation found. Pass --game <path>.", file=sys.stderr)
        return 1
    info = installs[0]
    storage = (args.storage or (droot / "build" / "storage")).resolve()
    cfg = load_config()
    write_engine_json(storage, cfg)
    try:
        bin_path = build_client.build_replay_sim(work_dir=work_dir, out_dir=client_dir, force=args.rebuild)
        env = build_launch_env(
            info, storage, client_dir, cfg,
            offline=True, seconds=None, shots=None, log_file=storage / "replay-sim-boot.txt",
        )
    except (build_client.BuildError, platforms.LaunchBlocked) as e:
        print(f"REPLAY-SIM FAILED: {e}", file=sys.stderr)
        return 1
    env["BH_PORT_NO_SOUND"] = "1"
    return subprocess.call([str(bin_path), str(replay), str(out_file)], cwd=client_dir, env=env)


def _export_c_coverage(plat: platforms.PlatformBackend, test_bin: Path, cov_dir: Path) -> int:
    profraws = sorted(cov_dir.glob("native-*.profraw"))
    profdata = cov_dir / "native.profdata"
    llvm_profdata = _find_llvm_tool(plat, "llvm-profdata")
    llvm_cov = _find_llvm_tool(plat, "llvm-cov")
    if not profraws or not llvm_profdata or not llvm_cov:
        print("=== FAILED collecting C coverage (missing profraw or llvm-profdata/llvm-cov) ===", file=sys.stderr, flush=True)
        return 1
    merge_rc = subprocess.call([*llvm_profdata, "merge", "-sparse", *(str(p) for p in profraws), "-o", str(profdata)], cwd=ROOT)
    if merge_rc != 0:
        return merge_rc
    res = subprocess.run(
        [
            *llvm_cov, "export", "-format=lcov",
            f"-instr-profile={profdata}",
            r"-ignore-filename-regex=native[/\\]tests[/\\]",
            str(test_bin),
        ],
        cwd=ROOT,
        capture_output=True,
    )
    if res.returncode != 0:
        sys.stderr.write(res.stderr.decode("utf-8", errors="replace"))
        return res.returncode
    out_lcov = cov_dir / "c.lcov"
    out_lcov.write_bytes(res.stdout)
    print(f"C coverage written: {out_lcov}", flush=True)
    return 0


def cmd_test(args: argparse.Namespace) -> int:
    rc = 0
    use_cov = bool(getattr(args, "coverage", False)) or os.environ.get("DOPAMINE_COVERAGE") == "1"
    cov_dir = data_root() / "build" / "coverage"
    if use_cov:
        cov_dir.mkdir(parents=True, exist_ok=True)

    # 1. Native C unit tests (auto-rebuilt if sources changed)
    test_bin = _ensure_native_test_binary(coverage=use_cov)
    if test_bin is not None and test_bin.exists():
        print("=== Running native C test suite ===", flush=True)
        c_env = os.environ.copy()
        if use_cov:
            for old in cov_dir.glob("native-*.profraw"):
                old.unlink(missing_ok=True)
            c_env["LLVM_PROFILE_FILE"] = str(cov_dir / "native-%p.profraw")
        c_rc = subprocess.call([str(test_bin)], cwd=ROOT, env=c_env)
        rc |= c_rc
        if use_cov and c_rc == 0:
            rc |= _export_c_coverage(platforms.current(), test_bin, cov_dir)
    else:
        print("=== FAILED building native C test suite ===", file=sys.stderr, flush=True)
        rc |= 1

    # 2. Python pipeline tests
    py_tests = ROOT / "pipeline" / "tests"
    if py_tests.is_dir():
        print("=== Running Python pipeline test suite ===", flush=True)
        if use_cov:
            if importlib.util.find_spec("coverage") is None:
                print("=== FAILED: Python 'coverage' package not installed (pip install coverage) ===", file=sys.stderr, flush=True)
                rc |= 1
            else:
                py_env = os.environ.copy()
                py_env["COVERAGE_FILE"] = str(cov_dir / ".coverage")
                py_env.pop("DOPAMINE_COVERAGE", None)
                py_rc = subprocess.call(
                    [sys.executable, "-m", "coverage", "run", "-m", "unittest", "discover", "-s", "pipeline/tests"],
                    cwd=ROOT, env=py_env,
                )
                rc |= py_rc
                if py_rc == 0:
                    xml_out = cov_dir / "python.xml"
                    xml_rc = subprocess.call(
                        [sys.executable, "-m", "coverage", "xml", "-o", str(xml_out)],
                        cwd=ROOT, env=py_env,
                    )
                    rc |= xml_rc
                    if xml_rc == 0:
                        print(f"Python coverage written: {xml_out}", flush=True)
        else:
            rc |= subprocess.call([sys.executable, "-m", "unittest", "discover", "-s", "pipeline/tests"], cwd=ROOT)

    # 3. Rust OS launcher workspace tests (core + linux + macos + windows)
    if (ROOT / "launcher" / "Cargo.toml").exists():
        if not shutil.which("cargo"):
            print(
                "=== FAILED: 'cargo' not found on PATH; cannot run Rust launcher workspace tests ===",
                file=sys.stderr,
                flush=True,
            )
            rc |= 1
        else:
            print("=== Running Rust launcher workspace tests ===", flush=True)
            if use_cov:
                chk = subprocess.run(["cargo", "llvm-cov", "--version"], capture_output=True)
                if chk.returncode != 0:
                    print("=== FAILED: 'cargo-llvm-cov' not installed (cargo install cargo-llvm-cov) ===", file=sys.stderr, flush=True)
                    rc |= 1
                else:
                    lcov_out = cov_dir / "rust.lcov"
                    rust_rc = subprocess.call(
                        ["cargo", "llvm-cov", "--workspace", "--lcov", "--output-path", str(lcov_out)],
                        cwd=ROOT / "launcher",
                    )
                    rc |= rust_rc
                    if rust_rc == 0:
                        print(f"Rust coverage written: {lcov_out}", flush=True)
            else:
                rc |= subprocess.call(["cargo", "test", "--workspace"], cwd=ROOT / "launcher")
    return 0 if rc == 0 else 1


def cmd_launcher(args: argparse.Namespace) -> int:
    launcher_dir = ROOT / "launcher"
    if not (launcher_dir / "Cargo.toml").exists():
        print(f"Launcher workspace not found at {launcher_dir}", file=sys.stderr)
        return 1
    plat = platforms.current()
    crate = plat.launcher_crate_name
    bin_path = launcher_dir / "target" / "release" / plat.launcher_binary_name
    if args.rebuild or not bin_path.exists():
        if not shutil.which("cargo"):
            print("cargo not found; install Rust to build DopamineBH Studio.", file=sys.stderr)
            return 1
        print(f"Building {crate} (release)...", flush=True)
        rc = subprocess.call(["cargo", "build", "--release", "-p", crate], cwd=launcher_dir)
        if rc != 0:
            return rc
    toolchain.ensure_ui_fonts()
    if args.build_only:
        print(f"Launcher ready: {bin_path}", flush=True)
        return 0
    return subprocess.call([str(bin_path)], cwd=ROOT)


def cmd_installer(args: argparse.Namespace) -> int:
    plat = platforms.current()
    fmt = getattr(args, "format", "native")
    try:
        if fmt == "flatpak":
            from pipeline import installer_flatpak
            installer_flatpak.build_flatpak_bundle(
                ROOT,
                out_bundle=args.out,
                rebuild_launcher=not args.no_rebuild_launcher,
                install_deps_from=getattr(args, "install_deps_from", None),
            )
        elif plat.name == "linux":
            from pipeline import installer_linux
            installer_linux.build_linux_installer(
                ROOT,
                out_bin=args.out,
                rebuild_launcher=not args.no_rebuild_launcher,
            )
        elif plat.name == "macos":
            from pipeline import installer_macos
            installer_macos.build_macos_installer(
                ROOT,
                out_dmg=args.out,
                rebuild_launcher=not args.no_rebuild_launcher,
            )
        elif plat.name == "windows":
            from pipeline import installer_windows
            installer_windows.build_windows_installer(
                ROOT,
                out_exe=args.out,
                rebuild_launcher=not args.no_rebuild_launcher,
            )
        else:
            raise RuntimeError(
                f"Self-contained installer packaging is not implemented for {plat.name} yet "
                "(supported hosts: Linux, macOS, Windows)."
            )
        return 0
    except Exception as e:
        print(f"INSTALLER BUILD FAILED: {e}", file=sys.stderr)
        return 1


def cmd_updater(args: argparse.Namespace) -> int:
    launcher_dir = ROOT / "launcher"
    if not (launcher_dir / "updater" / "Cargo.toml").exists():
        print(f"Updater crate not found at {launcher_dir / 'updater'}", file=sys.stderr)
        return 1
    cargo = shutil.which("cargo")
    if not cargo:
        print("cargo not found; install Rust to build DopamineBH Updater.", file=sys.stderr)
        return 1
    plat = platforms.current()
    print(f"Building dopamine-updater (release) for {plat.name}/{plat.arch_tag}...", flush=True)
    rc = subprocess.call([cargo, "build", "--release", "-p", "dopamine-updater"], cwd=launcher_dir)
    if rc != 0:
        return rc
    built = launcher_dir / "target" / "release" / f"dopamine-updater{plat.exe_suffix}"
    if not built.is_file():
        print(f"Expected updater binary not found at {built}", file=sys.stderr)
        return 1
    dest = (args.out or (ROOT / "dist" / plat.updater_asset_name)).resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(built, dest)
    if platform.system() != "Windows":
        dest.chmod(0o755)
    if platform.system() == "Darwin":
        codesign = shutil.which("codesign")
        if not codesign:
            print("codesign not found; Xcode Command Line Tools required on macOS.", file=sys.stderr)
            return 1
        if subprocess.call([codesign, "--force", "--sign", "-", str(dest)]) != 0:
            return 1
        if subprocess.call([codesign, "--verify", "--strict", str(dest)]) != 0:
            return 1
    size_mb = dest.stat().st_size / (1024 * 1024)
    print(f"Updater ready: {dest} ({size_mb:.2f} MB)", flush=True)
    return 0


def _bump_workspace_version(cargo_toml: Path, version: str) -> None:
    clean = version.lstrip("vV")
    if not re.fullmatch(r"\d+\.\d+\.\d+", clean):
        raise ValueError(f"Version must be X.Y.Z (got {version!r})")
    text = cargo_toml.read_text(encoding="utf-8")
    updated, n = re.subn(r'(?m)^(version\s*=\s*")[^"]+(")', rf"\g<1>{clean}\g<2>", text, count=1)
    if n != 1:
        raise ValueError(f"Could not find workspace version in {cargo_toml}")
    cargo_toml.write_text(updated, encoding="utf-8")


def _bump_metainfo_version(metainfo_xml: Path, version: str, *, date: str | None = None) -> None:
    clean = version.lstrip("vV")
    if not re.fullmatch(r"\d+\.\d+\.\d+", clean):
        raise ValueError(f"Version must be X.Y.Z (got {version!r})")
    if not metainfo_xml.is_file():
        return
    release_date = date or time.strftime("%Y-%m-%d")
    text = metainfo_xml.read_text(encoding="utf-8")
    first_rel = re.search(r'(<release\s+version=")([^"]+)("\s+date=")[^"]+(")', text)
    if first_rel is None:
        raise ValueError(f"Could not find <release version=... date=...> in {metainfo_xml}")
    if first_rel.group(2) == clean:
        updated = (
            text[:first_rel.start()]
            + f"{first_rel.group(1)}{clean}{first_rel.group(3)}{release_date}{first_rel.group(4)}"
            + text[first_rel.end():]
        )
    else:
        updated, n = re.subn(
            r"(<releases>\s*\n?)",
            rf'\g<1>    <release version="{clean}" date="{release_date}" />\n',
            text,
            count=1,
        )
        if n != 1:
            raise ValueError(f"Could not find <releases> element in {metainfo_xml}")
    metainfo_xml.write_text(updated, encoding="utf-8", newline="\n")


def cmd_release(args: argparse.Namespace) -> int:
    def git(*gargs: str) -> str:
        res = subprocess.run(["git", *gargs], cwd=ROOT, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"git {' '.join(gargs)} failed: {res.stderr.strip() or res.stdout.strip()}")
        return res.stdout.strip()

    try:
        version = args.version.lstrip("vV")
        if not re.fullmatch(r"\d+\.\d+\.\d+", version):
            raise ValueError(f"Version must be X.Y.Z (got {args.version!r})")
        tag = f"v{version}"

        branch = git("rev-parse", "--abbrev-ref", "HEAD")
        if branch != "main":
            raise RuntimeError(f"Release must run on 'main' (currently on '{branch}').")
        if git("status", "--porcelain"):
            raise RuntimeError("Working tree is dirty. Commit or stash changes first.")

        git("fetch", "origin", "main", "--tags")
        if git("rev-parse", "HEAD") != git("rev-parse", "origin/main"):
            raise RuntimeError("Local 'main' is not in sync with 'origin/main'. Pull or push first.")
        if subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"refs/tags/{tag}"], cwd=ROOT).returncode == 0:
            raise RuntimeError(f"Tag '{tag}' already exists.")

        cargo_toml = ROOT / "launcher" / "Cargo.toml"
        metainfo_xml = ROOT / "packaging" / "flatpak" / "io.github.dopamine_apostols.DopamineBH.metainfo.xml"
        _bump_workspace_version(cargo_toml, version)
        _bump_metainfo_version(metainfo_xml, version)
        if cmd_test(args) != 0:
            subprocess.run(
                [
                    "git",
                    "checkout",
                    "--",
                    "launcher/Cargo.toml",
                    "launcher/Cargo.lock",
                    "packaging/flatpak/io.github.dopamine_apostols.DopamineBH.metainfo.xml",
                ],
                cwd=ROOT,
            )
            raise RuntimeError("Test suite failed; reverted version bump.")

        git(
            "add",
            "launcher/Cargo.toml",
            "launcher/Cargo.lock",
            "packaging/flatpak/io.github.dopamine_apostols.DopamineBH.metainfo.xml",
        )
        if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=ROOT).returncode != 0:
            git("commit", "-m", f"chore: release {tag}")
        git("tag", "-a", tag, "-m", f"Release {tag}")
        git("push", "origin", "main", tag)
        print(f"Released {tag}. GitHub Actions will build and publish the release.")
        return 0
    except Exception as e:
        print(f"RELEASE FAILED: {e}", file=sys.stderr)
        return 1


def cmd_clean(args: argparse.Namespace) -> int:
    droot = data_root()
    targets = [droot / "build" / "work", droot / "build" / "client"]
    if args.all:
        targets.append(droot / "build")
    for t in targets:
        if t.exists():
            shutil.rmtree(t)
            print(f"Removed {t}")
    return 0


def main(argv: list[str] | None = None) -> int:
    # Ensure piped stdout/stderr on Windows always emit UTF-8 (avoiding cp1252 bytes like 0xA7 for '§'
    # or UnicodeEncodeError when launched from DopamineBH Studio or redirected logs).
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, "reconfigure"):
            try:
                _stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    ap = argparse.ArgumentParser(prog="dopamine", description="DopamineBH high-performance native Brawlhalla client")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_doc = sub.add_parser("doctor", help="Inspect toolchain, game install, and build status")
    p_doc.add_argument("--game", type=Path, default=None)

    for _name, _help in (
        ("steam-doctor", "Verify/update the SteamAir attestation manifest and produce a real ticket"),
        ("online", "Alias for steam-doctor"),
    ):
        p = sub.add_parser(_name, help=_help)
        p.add_argument("--game", type=Path, default=None)
        p.add_argument("--write", action="store_true",
                       help="rewrite DS_FILES in native/common/dopamine_steam.c when the install changed")
        p.add_argument("--ticket", action="store_true", help="build and run the standalone ticket tool")
        p.add_argument("--build", action="store_true", help="rebuild the client after updating the manifest")

    p_setup = sub.add_parser("setup", help="Download portable toolchain into .tools/")
    p_setup.add_argument(
        "--haxe-only",
        action="store_true",
        help="Only fetch portable Haxe and haxelib shim (skip HashLink, Heaps, JRE, FFDec, and fonts)",
    )

    p_bld = sub.add_parser("build", help="Convert local BrawlhallaAir.swf and compile native AOT binary")
    p_bld.add_argument("--game", type=Path, default=None)
    p_bld.add_argument("--work", type=Path, default=None)
    p_bld.add_argument("--out", type=Path, default=None)
    p_bld.add_argument("--force", action="store_true")
    p_bld.add_argument(
        "--helpers-only",
        action="store_true",
        help="Rebuild only native helpers (FRE shim, Steam helper, and audio helper) without recompiling the client",
    )

    p_run = sub.add_parser("run", help="Launch built DopamineBH native client")
    p_run.add_argument("--game", type=Path, default=None)
    p_run.add_argument("--out", type=Path, default=None)
    p_run.add_argument("--storage", type=Path, default=None)
    p_run.add_argument("--offline", action="store_true", help="Alias for --mode offline")
    p_run.add_argument("--p2p", action="store_true", help="Alias for --mode p2p (P2P Online Training without BMG servers)")
    p_run.add_argument("--mode", choices=("official", "p2p", "offline"), default=None,
                       help="Network mode: official (BMG + P2P), p2p (Steam P2P only), offline (no network)")
    p_run.add_argument("--online-training", action="store_true",
                       help="Open the 2v2 Online Training panel automatically on the Main Menu")
    p_run.add_argument("--seconds", type=float, default=None)
    p_run.add_argument("--shots", nargs="*", default=None)
    p_run.add_argument("--fps", type=int, default=None)
    p_run.add_argument("--vsync", action=argparse.BooleanOptionalAction, default=None)
    p_run.add_argument("--renderer", choices=("metal", "opengl", "dx11", "dx12", "vulkan"), default=None)
    p_run.add_argument("--overlay", choices=("off", "compact", "full"), default=None)
    p_run.add_argument("--overlay-pos", choices=("top-left", "top-right", "bottom-left", "bottom-right"), default=None)
    p_run.add_argument("extra", nargs="*")

    p_bench = sub.add_parser("bench", help="Run offline frame-time & native micro-benchmarks")
    p_bench.add_argument("--micro", action="store_true", help="Run native C pacer & UDP ringbuffer micro-benchmark")
    p_bench.add_argument("--json", type=Path, default=None, help="Output JSON path for --micro")
    p_bench.add_argument("--check", action="store_true", help="Fail if --micro exceeds latency/drop thresholds")
    p_bench.add_argument("--max-p50-us", type=float, default=250.0, help="Max allowed p50 wakeup error (us) for --check")
    p_bench.add_argument("--replay", type=Path, default=None, help="Path to local .replay file for fixed 1v1 match bench")
    p_bench.add_argument("--runs", type=int, default=1)
    p_bench.add_argument("--duration", type=float, default=None, help="Steady-state capture seconds after warmup (default: 30)")
    p_bench.add_argument("--warmup", type=float, default=2.0)
    p_bench.add_argument("--seconds", type=float, default=None, help="Legacy alias for --duration")
    p_bench.add_argument("--fps", type=int, default=240)
    p_bench.add_argument("--renderer", choices=("metal", "opengl", "dx11", "dx12", "vulkan"), default=None)
    p_bench.add_argument("--overlay", choices=("off", "compact", "full"), default="off")
    p_bench.add_argument("--overlay-pos", choices=("top-left", "top-right", "bottom-left", "bottom-right"), default=None)
    p_bench.add_argument("--audio-mode", default=None)
    p_bench.add_argument("--mangohud", action="store_true", help="Wrap run with MangoHud external CSV capture (Linux)")
    p_bench.add_argument("--presentmon", action="store_true", help="Capture external PresentMon CSV via PresentMonSharedService (Windows)")
    p_bench.add_argument("--with-mods", action="store_true", help="Keep active mods enabled during benchmark")
    p_bench.add_argument("--game", type=Path, default=None)
    p_bench.add_argument("--out", type=Path, default=None)
    p_bench.add_argument("--out-dir", type=Path, default=None)

    p_test = sub.add_parser("test", help="Run C, Python, and Rust test suites")
    p_test.add_argument("--coverage", action="store_true", help="Collect C, Python, and Rust coverage into build/coverage/")

    p_rsim = sub.add_parser("replay-sim", help="Simulate a saved .replay headlessly and export Game Review JSON/JSONL")
    p_rsim.add_argument("replay", type=Path, help="Path to .replay file")
    p_rsim.add_argument("out", type=Path, help="Output .json (GameReviewMatch) or .jsonl path")
    p_rsim.add_argument("--game", type=Path, default=None)
    p_rsim.add_argument("--work", type=Path, default=None)
    p_rsim.add_argument("--client-dir", type=Path, default=None)
    p_rsim.add_argument("--storage", type=Path, default=None)
    p_rsim.add_argument("--rebuild", action="store_true", help="Force rebuild of the replay-sim binary")

    p_lch = sub.add_parser("launcher", help="Build and launch the OS-specific DopamineBH Studio GUI")
    p_lch.add_argument("--build-only", action="store_true", help="Compile launcher binary without opening GUI")
    p_lch.add_argument("--rebuild", action="store_true", help="Force cargo release rebuild before launching")

    p_inst = sub.add_parser(
        "installer",
        help="Build self-contained OS installer or Linux Flatpak bundle (Linux: dist/DopamineBH-Setup-linux-x86_64 or --format flatpak -> dist/DopamineBH-linux-x86_64.flatpak, macOS: dist/DopamineBH-Setup-macos-<arch>.dmg, Windows: dist/DopamineBH-Setup-x64.exe)",
    )
    p_inst.add_argument(
        "--format",
        choices=("native", "flatpak"),
        default="native",
        help="Packaging format: 'native' OS installer (default) or 'flatpak' single-file Linux .flatpak bundle",
    )
    p_inst.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Output installer/bundle path (default: dist/DopamineBH-Setup-linux-x86_64 or dist/DopamineBH-linux-x86_64.flatpak on Linux, dist/DopamineBH-Setup-macos-<arch>.dmg on macOS, dist/DopamineBH-Setup-x64.exe on Windows)",
    )
    p_inst.add_argument(
        "--no-rebuild-launcher",
        action="store_true",
        help="Reuse existing release Studio binary instead of rebuilding",
    )
    p_inst.add_argument(
        "--install-deps-from",
        default=None,
        help="Optional Flatpak remote name passed to flatpak-builder --install-deps-from (e.g. flathub)",
    )

    p_upd = sub.add_parser(
        "updater",
        help="Build standalone OS updater binary (Linux: dist/DopamineBH-Updater-linux-x86_64, macOS: dist/DopamineBH-Updater-macos-<arch>, Windows: dist/DopamineBH-Updater-windows-x64.exe)",
    )
    p_upd.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Output updater binary path (defaults to dist/<OS updater asset name>)",
    )

    p_rel = sub.add_parser("release", help="Bump version, run tests, commit, tag vX.Y.Z, and push to trigger CI release")
    p_rel.add_argument("version", help="Semver version to release (e.g. 0.5.0)")

    p_cln = sub.add_parser("clean", help="Remove local build work artifacts")
    p_cln.add_argument("--all", action="store_true")

    args = ap.parse_args(argv)
    dispatch = {
        "doctor": cmd_doctor,
        "steam-doctor": cmd_steam_doctor,
        "online": cmd_steam_doctor,
        "setup": cmd_setup,
        "build": cmd_build,
        "run": cmd_run,
        "bench": cmd_bench,
        "replay-sim": cmd_replay_sim,
        "test": cmd_test,
        "launcher": cmd_launcher,
        "installer": cmd_installer,
        "updater": cmd_updater,
        "release": cmd_release,
        "clean": cmd_clean,
    }
    return dispatch[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
