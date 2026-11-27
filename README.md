# DopamineBH

High-performance, cross-platform native client and desktop launcher for Brawlhalla, built to eliminate Adobe AIR / Rosetta 2 overhead, frame-pacing jitter, GC stop-the-world hitches, and network packet-drain stalls.

Inspired by and built on top of the MIT-licensed tooling from [Saorax/bifrost](https://github.com/Saorax/bifrost), [Saorax/bh-client](https://github.com/Saorax/bh-client), and [Saorax/bifrost-app](https://github.com/Saorax/bifrost-app), extended with:

- **Native AOT Compilation (`HL/C` + `clang -O2/-O3`)**: Compiles the user's own local `BrawlhallaAir.swf` through AS3 -> Haxe -> Heaps 2.1.0 -> HashLink/C into a standalone native binary (Apple Silicon `arm64`, x86_64) instead of running Adobe AIR 33 under Rosetta 2 or HashLink bytecode JIT.
- **Cross-Platform Structural ABC Symbol Bridge (`pipeline/symbol_bridge.py`)**: Automatically bridges reference Windows symbol/alias/version-name/recovered-edit tables onto macOS/other-OS SWF builds of the same patch (e.g. Windows `11.01.36` -> macOS `11.01.17529`) via deterministic ABC class/method/trait structure + monotone DP alignment for OS-specific fields (`7,940/7,943` aliases bridged, `20/20` recovered methods rebuilt).
- **Sub-10us Precision Monotonic Frame Pacer (`native/common/dopamine_perf.c`, `native/<os>/perf_<os>.c`, `DopaminePacer.hx`)**: Replaces HashLink's busy-yield `Sys.sleep(0)` loop with `mach_wait_until` + adaptive timer-coalescing overshoot EMA + `yield` spin tail on macOS (`WaitableTimerEx(HIGH_RESOLUTION)` on Windows, `clock_nanosleep(TIMER_ABSTIME)` on Linux).
- **Apple Silicon P-Core Real-Time QoS**: Pins the main simulation/render loop with `QOS_CLASS_USER_INTERACTIVE` + `THREAD_TIME_CONSTRAINT_POLICY` so macOS never migrates active match frames onto Efficiency cores.
- **Patched HashLink 1.15 Parallel GC (`pipeline/hashlink_patch.py`)**: Cross-platform parallel mark worker pool (up to 8 threads, P-core QoS), configurable heap floor (`HL_GC_MIN_BASE`, default 128 MiB), mid-match manual `System.gc()` deferral, and cross-platform `hl_gc_mark_stats` instrumentation.
- **Direct-Present Fast Path & Zero-Alloc Frame Loop**: Skips redundant fullscreen render-target blit passes when screenshots/flicker checks are inactive, eliminates per-frame `FrameLoop` event/array churn, and reuses `DisplayRenderer` root transform matrices.
- **Dedicated Non-Blocking UDP Receive Ringbuffer (`native/common/dopamine_perf.c`, `UdpEndpoint.hx`)**: Drains match UDP sockets immediately on a high-priority background thread into a lock-free SPSC ringbuffer with 512 KB kernel buffers, DSCP EF (`IP_TOS=0xB8`), and macOS `NET_SERVICE_TYPE_RV`.
- **Zero-Rosetta Apple Silicon & Linux Wine Audio Bridge**: Loads Brawlhalla's native `arm64` `SteamAir.framework` in-process via a universal (`arm64` + `x86_64`) `Adobe AIR_64` FRE ABI shim (`native/common/dopamine_fre.c`), while bridging the `x86_64`-only macOS `SoundEngineExtension.framework` (`native/macos/audio_helper_macos.c`) and the Linux Steam depot's Windows `SoundEngineExtension.dll` (`native/linux/audio_helper_linux_wine.c` via headless Winelib Wine64 over loopback TCP -> PipeWire/PulseAudio) with isolated per-OS helpers.
- **DopamineBH Studio (`launcher/`)**: Per-OS native Rust + `eframe`/`egui` desktop launchers (`launcher/linux/`, `launcher/macos/`, `launcher/windows/` sharing `launcher/core/`) with tailored per-OS aesthetics, OS-exclusive settings (Linux Wayland/X11 SDL driver, Feral GameMode, Wine/Proton overrides; macOS Apple Metal HUD & P-Core QoS; Windows Win32 1ms timer & GC worker priority), Steam install discovery, one-click native build with live step progress, non-destructive symlink mod overrides, area-chart telemetry, and diagnostics.

- **Official Steam Online Login (`docs/STEAM_ONLINE.md`)**: Reproduces the official `EncryptedAppTicket` from the installed game's 7-file SHA-256 attestation, keeps the manifest in sync automatically during `build`, and verifies the Steam library exports before compiling — one command (`python3 dopamine.py online --ticket`) proves the ticket path on any machine.

## Measured Performance

### Linux `x86_64` Native (CachyOS / Arch, AMD Radeon RX 6800 XT, Mesa 26.3.1, Wayland)

Measured locally against Steam Brawlhalla `11.01.17529` (offline live Main Menu, OpenGL 4.6 Core Profile on native Wayland, 120 Hz target cap, vsync off):

| Metric | Measured Result |
| --- | --- |
| Architecture | Native `x86_64` ELF PIE (`32.3 MB` client, `11 MB` stripped Studio launcher) |
| 120 Hz Frame Pacer Micro-Benchmark (`test_native`) | `p50 = 0.1 us`, `p95 = 0.1 us`, `max = 0.1-0.3 us` |
| Steady-State Live Menu FPS (`8,970` frames / `2,400`-frame snapshot) | `120.0 FPS` (`avg 8.33 ms`, `p50 8.33 ms`, `p95 8.40-8.50 ms`, `p99 8.50-8.82 ms`, `max 8.83-8.98 ms`) |
| Per-Frame CPU Game + GPU Render Cost (120 frames) | `~0.04 ms` game + `~0.05 ms` render (`~99%` idle headroom at 120 FPS) |
| Asset Ingestion | `678 SWFs` (`86,676` symbol classes) parsed in `0.73 s` (`0 ms` main-thread inflate, `824-861 ms` across 2 workers) |
| Audio / ANE Handling | Full Wwise `SoundEngineExtension.dll` audio via headless Winelib Wine64 helper (`48 kHz` PipeWire/PulseAudio) + safe offline `SteamAir` / mute fallback |
| Uncaught Exceptions | `0` |

### Apple M1 Max, macOS ARM64 Native

Measured locally against Brawlhalla `11.01.17529` (offline live Main Menu, OpenGL 4.1 Metal-backed driver, 120 Hz target cap, vsync off):

| Metric | Measured Result |
| --- | --- |
| Architecture | Native `arm64` Mach-O (22.6 MB, zero Rosetta in game process) |
| 120 Hz Frame Pacer Micro-Benchmark (`test_native`) | `p50 = 0.4 us`, `p95 = 1.1 us`, `max = 1.5 us` |
| Steady-State Live Menu FPS (7,980 frames) | `120.1 FPS` (`avg 8.33 ms`, `p50 8.33 ms`, `p95 9.90 ms`, `p99 11.04 ms`, `max 15.25 ms`) |
| Per-Frame CPU Game + GPU Render Cost (120 frames) | `~0.23 ms` game + `~0.28 ms` render (`~95%` idle headroom at 120 FPS) |
| Asset Ingestion | `678 SWFs` (`86,676` symbol classes) parsed in `2.54 s` (`0 ms` main-thread inflate, `935 ms` across 2 workers) |
| Wwise Audio Banks Loaded via Out-of-Process Helper | `Init.bnk`, `PC_Movement.bnk`, `VOX_Announcer.bnk`, `UI.bnk`, `WEP_Explosion.bnk` |
| Uncaught Exceptions Across 7,980 Frames | `0` |

## Repository Layout

```text
DopamineBH/
  dopamine.py            # Unified OS-agnostic CLI (doctor, setup, build, run, bench, test, clean)
  native/
    common/              # OS-agnostic C core: bhfre.h, dopamine_ipc.h, FRE shim, pacer/UDP core, HL ANE glue
    macos/               # macOS-only C backend: Mach clock/QoS, SteamAir probe, pipe x86_64 Wwise helper
    linux/               # Linux-only C backend: clock_nanosleep, loopback TCP Winelib Wine64 Wwise helper + .spec
    windows/             # Windows-only C backend: QPC/WaitableTimerEx, Win32 LoadLibrary/desktop hooks
    tests/test_native.c  # C unit + IPC codec + 120Hz pacer jitter + live ANE integration tests
  pipeline/
    platforms/           # Per-OS build, link, helper, Steam discovery, and launch env backends (macos.py, linux.py, windows.py)
    build_client.py      # OS-agnostic AOT build orchestrator
    hashlink_patch.py    # Cross-platform HashLink 1.15 parallel GC patcher
    paths.py             # Cross-platform install inspection
    symbol_bridge.py     # Structural ABC symbol/alias/recovered-edit bridge
    toolchain.py         # Portable Haxe/HashLink/Heaps/JRE/FFDec bootstrapper
    tests/test_pipeline.py
  engine/                # MIT-licensed Heaps 2.1.0 Flash layer, runtime services, optimization overlays, name-only symbol maps
  launcher/              # Dedicated per-OS Rust Studio workspace
    core/                # Shared theme, widgets, config I/O, task runner, and PlatformLauncher trait
    linux/               # Linux launcher (dopamine-studio-linux): Wayland/X11, GameMode, Wine64 Wwise settings
    macos/               # macOS launcher (dopamine-studio-macos): Apple Metal HUD, P-Core QoS, Rosetta Wwise settings
    windows/             # Windows launcher (dopamine-studio-windows): Direct3D 11/12, Win32 1ms timer, GC priority
  THIRD_PARTY_LICENSES.md
```

### Cross-Platform Isolation Rules

To prevent changes on one OS from breaking another:
- Put **all OS-specific C code** strictly in `native/macos/`, `native/linux/`, or `native/windows/`. Keep `native/common/` free of OS-specific branches and shared contracts (`dopamine_ane.h`, `dopamine_perf.h`, `dopamine_ipc.h`) stable.
- Put **all OS-specific compiler/linker flags, helper builds, Steam paths, and launch env vars** strictly in `pipeline/platforms/{macos,linux,windows}.py`.
- Put **all OS-specific Rust launcher UI, paths, defaults, and exclusive settings** strictly in `launcher/{macos,linux,windows}/src/main.rs` (keeping `launcher/core/` OS-agnostic).
- Always run `python3 dopamine.py test` after edits; `TestPlatformIsolation` verifies source presence and backend invariants for all three OSes on every host.

**Copyright / Hygiene Policy**: This repository contains zero decompiled Ubisoft/Blue Mammoth Games source code, game assets, `.swf`, `.swz`, `.bnk`, `.hl`, or compiled binaries. All conversion runs strictly locally on your machine from your own legal Steam installation of Brawlhalla into gitignored `build/`.

## Prerequisites

- A legal Steam installation of Brawlhalla (tested with `11.01.17529` on Linux Steam and macOS Steam).
- Python 3.11+, Clang/LLVM (or GCC) C & C++ toolchain, `pkg-config`, and Rust (`cargo`) to build `DopamineBH Studio`.
- **Linux system packages**:
  - **Arch / CachyOS**: `clang gcc pkgconf python git rust sdl2 libglvnd libpng libjpeg-turbo libuv zlib libxkbcommon openssl fontconfig libxcb ttf-dejavu` (+ optional `wine` for Wwise game audio)
  - **Debian / Ubuntu**: `clang gcc g++ pkg-config python3 git cargo libsdl2-dev libgl-dev libpng-dev libturbojpeg0-dev libuv1-dev zlib1g-dev libxcb-render0-dev libxcb-shape0-dev libxcb-xfixes0-dev libxkbcommon-dev libssl-dev libfontconfig1-dev fonts-dejavu-core` (+ optional `wine wine64-tools` for Wwise game audio)
  - **Fedora**: `clang gcc gcc-c++ pkgconf-pkg-config python3 git cargo SDL2-devel mesa-libGL-devel libpng-devel turbojpeg-devel libuv-devel zlib-devel libxcb-devel libxkbcommon-devel openssl-devel fontconfig-devel dejavu-sans-fonts` (+ optional `wine wine-devel` for Wwise game audio)
  - Note: Native Wayland OpenGL works out of the box; if a compositor has SDL2/Wayland context issues, run with `SDL_VIDEODRIVER=x11`.
- **macOS (Homebrew)**: `sdl2-compat` (or `sdl2`), `libpng`, `jpeg-turbo`, `libuv`, `zlib`.

## Quickstart

```bash
# 1. Bootstrap portable Haxe 4.3.7, HashLink 1.15 source, Heaps 2.1.0, JRE 21, and FFDec into .tools/
python3 dopamine.py setup
python3 dopamine.py doctor

# 2. Convert your local BrawlhallaAir.swf and compile the native AOT binary into build/client/DopamineBH
python3 dopamine.py build

# 3. Run an isolated offline smoke/benchmark run (writes telemetry to build/bench/storage/dopamine-telemetry.json)
python3 dopamine.py bench --seconds 35 --fps 120

# 4. Launch the client normally (or pass --offline for isolated saves & blocked network)
python3 dopamine.py run

# 5. Build and launch the OS-specific DopamineBH Studio GUI
python3 dopamine.py launcher

# 6. Run C, Python, and Rust test suites
python3 dopamine.py test
```

## Disclaimer & Risk Notice

- **Official Server / Anti-Cheat Policy**: DopamineBH replaces the Adobe AIR runtime with a locally built native client. Using any modified or unofficial client on official Ubisoft/Blue Mammoth Games matchmaking servers may violate the Brawlhalla Code of Conduct / Terms of Service and carries account ban risk. Offline training, local benchmarks, and custom/private servers are isolated with `--offline`.
- **Platform Testing Status**: End-to-end native compilation, C/Python/Rust test suites, and live 120 FPS hardware-GPU execution have been verified on **Linux (`x86_64`, OpenGL 4.6 on Wayland)** and **Apple Silicon macOS (`arm64`, OpenGL 4.1 + out-of-process Wwise helper)**. Windows (`dx11`/`dx12`) code paths are implemented across `native/`, `pipeline/`, and `launcher/`, and are pending native host verification.

## Credits & Licenses

Licensed under the MIT License (`LICENSE`). See `THIRD_PARTY_LICENSES.md` for full attributions to Saorax (`bifrost`, `bh-client`, `bifrost-app`), HashLink, Heaps, OpenFL/Lime, and `stb_image_write.h`.
