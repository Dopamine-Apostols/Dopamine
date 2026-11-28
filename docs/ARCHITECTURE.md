# Architecture & Technical Overview

## Core Components

- **Native AOT Compilation (`HL/C` + `clang -O2/-O3`)**: Compiles the user's own local `BrawlhallaAir.swf` through AS3 -> Haxe -> Heaps 2.1.0 -> HashLink/C into a standalone native binary (Apple Silicon `arm64`, `x86_64`) instead of running Adobe AIR 33 under Rosetta 2 or HashLink bytecode JIT.
- **Cross-Platform Structural ABC Symbol Bridge (`pipeline/symbol_bridge.py`)**: Bridges reference Windows symbol/alias/version-name/recovered-edit tables onto macOS/other-OS SWF builds of the same patch (e.g., Windows `11.01.36` -> macOS `11.01.17529`) via deterministic ABC class/method/trait structure and monotone DP alignment for OS-specific fields (`7,940/7,943` aliases bridged, `20/20` recovered methods rebuilt).
- **Sub-10us Precision Monotonic Frame Pacer (`native/common/dopamine_perf.c`, `native/<os>/perf_<os>.c`, `DopaminePacer.hx`)**: Replaces HashLink's busy-yield `Sys.sleep(0)` loop with `mach_wait_until` + adaptive timer-coalescing overshoot EMA + `yield` spin tail on macOS, `WaitableTimerEx(HIGH_RESOLUTION)` on Windows, and `clock_nanosleep(TIMER_ABSTIME)` on Linux.
- **Apple Silicon P-Core Real-Time QoS**: Pins the main simulation/render loop with `QOS_CLASS_USER_INTERACTIVE` + `THREAD_TIME_CONSTRAINT_POLICY` so macOS does not migrate active match frames onto Efficiency cores.
- **Patched HashLink 1.15 Parallel GC (`pipeline/hashlink_patch.py`)**: Cross-platform parallel mark worker pool (up to 8 threads, P-core QoS), configurable heap floor (`HL_GC_MIN_BASE`, default 128 MiB), mid-match manual `System.gc()` deferral, and cross-platform `hl_gc_mark_stats` instrumentation.
- **Direct-Present Fast Path & Zero-Alloc Frame Loop**: Skips redundant fullscreen render-target blit passes when screenshots/flicker checks are inactive, eliminates per-frame `FrameLoop` event/array churn, and reuses `DisplayRenderer` root transform matrices.
- **Dedicated Non-Blocking UDP Receive Ringbuffer (`native/common/dopamine_perf.c`, `UdpEndpoint.hx`)**: Drains match UDP sockets on a high-priority background thread into a lock-free SPSC ringbuffer with 512 KB kernel buffers, DSCP EF (`IP_TOS=0xB8`), and macOS `NET_SERVICE_TYPE_RV`.
- **Per-OS Wwise Audio Backends**:
  - **Windows**: Loads `SoundEngineExtension.dll` directly in-process via the `Adobe AIR.dll` FRE shim.
  - **macOS (Apple Silicon)**: Bridges the `x86_64`-only `SoundEngineExtension.framework` out-of-process (`native/macos/audio_helper_macos.c`).
  - **Linux**: Bridges the Steam depot's `SoundEngineExtension.dll` (`native/linux/audio_helper_linux_wine.c`) via headless Winelib Wine64 over loopback TCP -> PipeWire/PulseAudio.
- **DopamineBH Studio (`launcher/`)**: Per-OS native Rust + `eframe`/`egui` desktop launchers (`launcher/linux/`, `launcher/macos/`, `launcher/windows/` sharing `launcher/core/`) with OS-specific settings (Linux Wayland/X11 SDL driver, Feral GameMode, Wine/Proton overrides; macOS Apple Metal HUD & P-Core QoS; Windows Direct3D 11 & GC worker priority), Steam install discovery, one-click native build with live step progress, non-destructive symlink/junction mod overrides, telemetry charts, diagnostics, and self-updating via `launcher/updater/`.
- **Official Steam Online Login (`docs/STEAM_ONLINE.md`)**: Reproduces the official `EncryptedAppTicket` from the installed game's SHA-256 attestation (7-file `e m` on macOS; 9-file `e W` + MAC on Linux and Windows), syncs the manifest during `build`, and verifies Steam library exports (`libsteam_api.dylib`, `steamclient.so`, `steam_api64.dll`) before compiling.

---

## Repository Layout

```text
DopamineBH/
  dopamine.py            # Unified OS-agnostic CLI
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
    steam_attest.py      # Automatic SteamAir attestation manifest sync & symbol verification
    symbol_bridge.py     # Structural ABC symbol/alias/recovered-edit bridge
    toolchain.py         # Portable Haxe/HashLink/Heaps/JRE/FFDec bootstrapper
    tests/test_pipeline.py
  engine/                # MIT-licensed Heaps 2.1.0 Flash layer, runtime services, optimization overlays, name-only symbol maps
  launcher/              # Dedicated per-OS Rust Studio workspace
    core/                # Shared theme, widgets, config I/O, task runner, update checker, PlatformLauncher trait
    linux/               # Linux launcher (dopamine-studio-linux)
    macos/               # macOS launcher (dopamine-studio-macos)
    windows/             # Windows launcher (dopamine-studio-windows)
    updater/             # Standalone cross-platform updater binary (dopamine-updater)
    installer-linux/     # Self-contained Linux GUI/CLI Setup binary (DopamineBH-Setup-linux-x86_64)
    installer-macos/     # Self-contained macOS GUI/CLI Setup .dmg (DopamineBH-Setup-macos-arm64.dmg)
    installer-windows/   # Self-contained Windows GUI/CLI Setup .exe (DopamineBH-Setup-x64.exe)
  docs/                  # Detailed documentation
  THIRD_PARTY_LICENSES.md
```

---

## Cross-Platform Isolation Rules

To prevent changes on one OS from breaking another:

- Put **all OS-specific C code** strictly in `native/macos/`, `native/linux/`, or `native/windows/`. Keep `native/common/` free of OS-specific branches and shared contracts (`dopamine_ane.h`, `dopamine_perf.h`, `dopamine_ipc.h`) stable.
- Put **all OS-specific compiler/linker flags, helper builds, Steam paths, and launch env vars** strictly in `pipeline/platforms/{macos,linux,windows}.py`.
- Put **all OS-specific Rust launcher UI, paths, defaults, and exclusive settings** strictly in `launcher/{macos,linux,windows}/src/main.rs` (keeping `launcher/core/` OS-agnostic).
- Always run `python3 dopamine.py test` after edits; `TestPlatformIsolation` verifies source presence and backend invariants for all three OSes on every host.

**Copyright / Hygiene Policy**: This repository contains zero decompiled Ubisoft/Blue Mammoth Games source code, game assets, `.swf`, `.swz`, `.bnk`, `.hl`, or compiled binaries. All conversion runs strictly locally on your machine from your own legal Steam installation of Brawlhalla into gitignored `build/`.
