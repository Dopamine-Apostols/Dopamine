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
- **Zero-Rosetta Apple Silicon, Native Windows & Linux Wine Audio**: Loads Brawlhalla's Windows `SoundEngineExtension.dll` directly in-process on Windows via `Adobe AIR.dll` FRE shim, bridges the `x86_64`-only macOS `SoundEngineExtension.framework` (`native/macos/audio_helper_macos.c`) on Apple Silicon, and bridges the Linux Steam depot's `SoundEngineExtension.dll` (`native/linux/audio_helper_linux_wine.c` via headless Winelib Wine64 over loopback TCP -> PipeWire/PulseAudio) with isolated per-OS backends.
- **DopamineBH Studio (`launcher/`)**: Per-OS native Rust + `eframe`/`egui` desktop launchers (`launcher/linux/`, `launcher/macos/`, `launcher/windows/` sharing `launcher/core/`) with tailored per-OS aesthetics, OS-exclusive settings (Linux Wayland/X11 SDL driver, Feral GameMode, Wine/Proton overrides; macOS Apple Metal HUD & P-Core QoS; Windows Direct3D 11 & GC worker priority), Steam install discovery, one-click native build with live step progress, non-destructive symlink/junction mod overrides, area-chart telemetry, and diagnostics.

- **Official Steam Online Login (`docs/STEAM_ONLINE.md`)**: Reproduces the official `EncryptedAppTicket` from the installed game's SHA-256 attestation (7-file `e m` on macOS; 9-file `e W` + MAC on Linux and Windows), keeps the manifest in sync automatically during `build`, and verifies the Steam library exports (`libsteam_api.dylib`, `steamclient.so`, `steam_api64.dll`) before compiling — one command (`python3 dopamine.py online --ticket`) proves the ticket path on any machine.

## Measured Performance

### Windows `x86_64` Native (Direct3D 11, MSYS2 CLANG64 LLVM)

Measured locally on native Windows 11 `x86_64` against Steam Brawlhalla `11.01.17529` (Direct3D 11 `hldx`, 120 Hz target cap, vsync off, both offline and live Steam Online + 4-player Stage3D gameplay):

| Metric | Measured Result |
| --- | --- |
| Architecture | Native `x86_64` PE standalone (`25.3 MB` client + `19.5 KB` `Adobe AIR.dll`, `4.7 MB` Studio launcher; zero MSYS2 runtime DLLs) |
| 120 Hz Frame Pacer Micro-Benchmark (`test_native`) | `p50 = 0.1 us`, `p95 = 0.2 us`, `max = 13.8-56.5 us` |
| Steady-State Live Menu FPS (offline & online) | `120.0 FPS` (`avg 8.33-8.35 ms`, `p50 8.33-8.34 ms`, `p95 8.54-11.59 ms`, `p99 9.27-15.43 ms`) |
| Live 4-Player Stage3D Match Gameplay (`4,807` frames) | `114.9-120.0 FPS` (`avg 8.33-8.71 ms`, `p50 8.31 ms`, `479,675` GPU draws, `2,460` GPU vector draws) |
| Asset Ingestion | `678 SWFs` (`86,676` symbol classes) parsed in `1.35-1.62 s` (`0 ms` main-thread inflate, `1.26-1.51 s` across 2 workers) |
| Audio / ANE Handling | Full in-process Wwise `SoundEngineExtension.dll` (`19/19` banks loaded `= 1`: menu, announcer, movement, UI, stage music, weapon & legend SFX) + live `DnaManager.dll` |
| Steam Online Attestation | Live Brawlhalla server login via native `steam_api64.dll` (`e W` 9-file + `GetBestInterface`/`GetIfEntry` MAC, `314 B` userdata -> `465 B` ticket) |
| Uncaught Exceptions | `0` |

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
    windows/             # Windows launcher (dopamine-studio-windows): Direct3D 11, Win32 1ms timer, GC priority
    installer-linux/     # Self-contained Linux GUI/CLI Setup binary (DopamineBH-Setup-linux-x86_64)
    installer-macos/     # Self-contained macOS GUI/CLI Setup .dmg (DopamineBH-Setup-macos-arm64.dmg)
    installer-windows/   # Self-contained Windows GUI/CLI Setup .exe (DopamineBH-Setup-x64.exe)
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

- A legal Steam installation of Brawlhalla (tested with `11.01.17529` on Windows Steam, Linux Steam, and macOS Steam).
- Python 3.11+, Clang/LLVM (or GCC) C & C++ toolchain, and Rust (`cargo`) to build `DopamineBH Studio`.
- **Windows (`x86_64`, MSYS2 CLANG64 — no admin required)**:
  - **One-Click Installer**: Build or run `dist/DopamineBH-Setup-x64.exe` (`python dopamine.py installer`). The self-contained Setup wizard installs **DopamineBH Studio** into `%LOCALAPPDATA%\DopamineBH`, automatically installs Python 3.12 (user scope) and MSYS2 CLANG64 + static HashLink libraries if missing, bootstraps the portable `.tools/` toolchain (`dopamine.py setup`), creates Start Menu & Desktop shortcuts, and registers a per-user uninstaller — with zero administrator privileges required. Supports headless CLI flags (`DopamineBH-Setup-x64.exe --silent --dir <path>`).
  - **Manual Setup**:
    1. Install Python 3.11+ (`winget install Python.Python.3.12`) and MSYS2 (`winget install MSYS2.MSYS2`).
    2. Install the CLANG64 LLVM toolchain and static HashLink dependencies in an MSYS2 shell (or `C:\msys64\usr\bin\bash.exe -lc`):
       ```bash
       pacman -S --needed --noconfirm mingw-w64-clang-x86_64-clang mingw-w64-clang-x86_64-lld mingw-w64-clang-x86_64-llvm mingw-w64-clang-x86_64-libpng mingw-w64-clang-x86_64-libjpeg-turbo mingw-w64-clang-x86_64-libuv mingw-w64-clang-x86_64-zlib
       ```
    3. Add `C:\msys64\clang64\bin` to your User `PATH`.
    4. For building `DopamineBH Studio` from source, install Rust (`rustup`) with the matching LLVM target: `rustup default stable-x86_64-pc-windows-gnullvm`.
    5. DirectX 11 (`d3d11`, `dxgi`, `d3dcompiler`) and Windows SDK import libraries are bundled with MSYS2 CLANG64; `DopamineBH.exe` links `libpng`, `libturbojpeg`, `libuv`, `zlib`, and `libc++` statically so it runs standalone alongside `Adobe AIR.dll`.
- **Linux (`x86_64`)**:
  - **One-Click Installer**: Build or run `dist/DopamineBH-Setup-linux-x86_64` (`python3 dopamine.py installer`). The self-contained Setup wizard installs **DopamineBH Studio** into `$XDG_DATA_HOME/DopamineBH` (default `~/.local/share/DopamineBH`), detects your distro (`pacman` / `apt-get` / `dnf`) and installs missing C/C++/SDL2/HashLink packages (plus optional Wine for Wwise game audio) via `pkexec`/`sudo`, bootstraps the portable `.tools/` toolchain (`dopamine.py setup`), installs `~/.local/bin/dopamine-studio`, Application Menu & Desktop `.desktop` entries, and writes `<install_dir>/uninstall-dopaminebh.sh`. Supports headless CLI flags (`./dist/DopamineBH-Setup-linux-x86_64 --silent --dir <path>`).
  - **Manual System Packages**:
    - **Arch / CachyOS**: `clang gcc pkgconf python git rust sdl2 libglvnd libpng libjpeg-turbo libuv zlib libxkbcommon openssl fontconfig libxcb ttf-dejavu` (+ optional `wine` for Wwise game audio)
    - **Debian / Ubuntu**: `clang gcc g++ pkg-config python3 git cargo libsdl2-dev libgl-dev libpng-dev libturbojpeg0-dev libuv1-dev zlib1g-dev libxcb-render0-dev libxcb-shape0-dev libxcb-xfixes0-dev libxkbcommon-dev libssl-dev libfontconfig1-dev fonts-dejavu-core` (+ optional `wine wine64-tools` for Wwise game audio)
    - **Fedora**: `clang gcc gcc-c++ pkgconf-pkg-config python3 git cargo SDL2-devel mesa-libGL-devel libpng-devel turbojpeg-devel libuv-devel zlib-devel libxcb-devel libxkbcommon-devel openssl-devel fontconfig-devel dejavu-sans-fonts` (+ optional `wine wine-devel` for Wwise game audio)
    - Note: Native Wayland OpenGL works out of the box; if a compositor has SDL2/Wayland context issues, run with `SDL_VIDEODRIVER=x11`.
- **macOS (`arm64` Apple Silicon / `x86_64` Intel — no admin required)**:
  - **One-Click Installer**: Build or open `dist/DopamineBH-Setup-macos-arm64.dmg` (`python3 dopamine.py installer`) and run `Install DopamineBH Studio.app`. The self-contained Setup wizard installs **DopamineBH Studio.app** into `~/Applications/DopamineBH Studio.app` (or `/Applications`), ad-hoc signs the bundle, verifies Xcode CLT / Homebrew / Python 3.11+ / native HashLink libraries (`sdl2-compat`, `libpng`, `jpeg-turbo`, `libuv`, `zlib`) and optional Rosetta 2 (for the out-of-process `x86_64` Wwise audio helper), and bootstraps the portable `.tools/` toolchain (`dopamine.py setup`). Supports headless CLI flags (`DopamineBH-Setup-macos --silent --dir <path>`).
  - **Manual Setup (Homebrew)**: `brew install python@3.12 sdl2-compat libpng jpeg-turbo libuv zlib` (plus Xcode Command Line Tools via `xcode-select --install`, and optional Rosetta 2 via `softwareupdate --install-rosetta` on Apple Silicon for Wwise audio).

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

# 6. Package the self-contained OS installer into dist/
#    Linux   -> dist/DopamineBH-Setup-linux-x86_64
#    macOS   -> dist/DopamineBH-Setup-macos-arm64.dmg (or -x86_64.dmg on Intel)
#    Windows -> dist/DopamineBH-Setup-x64.exe
python3 dopamine.py installer

# 7. Run C, Python, and Rust test suites
python3 dopamine.py test
```

## Disclaimer & Risk Notice

- **Official Server / Anti-Cheat Policy**: DopamineBH replaces the Adobe AIR runtime with a locally built native client. Using any modified or unofficial client on official Ubisoft/Blue Mammoth Games matchmaking servers may violate the Brawlhalla Code of Conduct / Terms of Service and carries account ban risk. Offline training, local benchmarks, and custom/private servers are isolated with `--offline`.
- **Platform Testing Status**: End-to-end native compilation, C/Python/Rust test suites, live 120 FPS hardware-GPU execution, Wwise audio, and real Steam Online login have been verified on **Windows (`x86_64`, Direct3D 11 `hldx` + in-process Wwise `SoundEngineExtension.dll` + `steam_api64.dll`)**, **Linux (`x86_64`, OpenGL 4.6 on Wayland + Winelib Wine64 Wwise + `steamclient.so`)**, and **Apple Silicon macOS (`arm64`, Metal/OpenGL 4.1 + out-of-process Wwise helper + `libsteam_api.dylib`)**.

## Credits & Licenses

Licensed under the MIT License (`LICENSE`). See `THIRD_PARTY_LICENSES.md` for full attributions to Saorax (`bifrost`, `bh-client`, `bifrost-app`), HashLink, Heaps, OpenFL/Lime, and `stb_image_write.h`.
