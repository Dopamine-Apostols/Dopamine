# Architecture & Internals

Inspired by and built on top of the MIT-licensed tooling from [Saorax/bifrost](https://github.com/Saorax/bifrost), [Saorax/bh-client](https://github.com/Saorax/bh-client), and [Saorax/bifrost-app](https://github.com/Saorax/bifrost-app), extended with:

- **Native AOT Compilation (`HL/C` + `clang -O2/-O3`)**: Compiles the user's own local `BrawlhallaAir.swf` through AS3 -> Haxe -> Heaps 2.1.0 -> HashLink/C into a standalone native binary (Apple Silicon `arm64`, `x86_64`) instead of running Adobe AIR 33 under Rosetta 2 or HashLink bytecode JIT.
- **Cross-Platform Structural ABC Symbol Bridge (`pipeline/symbol_bridge.py`)**: Automatically bridges reference Windows symbol/alias/version-name/recovered-edit tables onto macOS/other-OS SWF builds of the same patch (e.g. Windows `11.01.36` -> macOS `11.01.17529`) via deterministic ABC class/method/trait structure + monotone DP alignment for OS-specific fields (`7,940/7,943` aliases bridged, `20/20` recovered methods rebuilt).
- **Sub-10us Precision Monotonic Frame Pacer (`native/common/dopamine_perf.c`, `native/<os>/perf_<os>.c`, `DopaminePacer.hx`)**: Replaces HashLink's busy-yield `Sys.sleep(0)` loop with `mach_wait_until` + adaptive timer-coalescing overshoot EMA + `yield` spin tail on macOS (`WaitableTimerEx(HIGH_RESOLUTION)` on Windows, `clock_nanosleep(TIMER_ABSTIME)` on Linux).
- **Apple Silicon P-Core Real-Time QoS**: Pins the main simulation/render loop with `QOS_CLASS_USER_INTERACTIVE` + `THREAD_TIME_CONSTRAINT_POLICY` so macOS never migrates active match frames onto Efficiency cores.
- **Patched HashLink 1.15 Parallel GC (`pipeline/hashlink_patch.py`)**: Cross-platform parallel mark worker pool (up to 8 threads, P-core QoS), configurable heap floor (`HL_GC_MIN_BASE`, default 128 MiB), mid-match manual `System.gc()` deferral, and cross-platform `hl_gc_mark_stats` instrumentation.
- **Direct-Present Fast Path & Zero-Alloc Frame Loop**: Skips redundant fullscreen render-target blit passes when screenshots/flicker checks are inactive, eliminates per-frame `FrameLoop` event/array churn, and reuses `DisplayRenderer` root transform matrices.
- **Dedicated Non-Blocking UDP Receive Ringbuffer (`native/common/dopamine_perf.c`, `UdpEndpoint.hx`)**: Drains match UDP sockets immediately on a high-priority background thread into a lock-free SPSC ringbuffer with 512 KB kernel buffers, DSCP EF (`IP_TOS=0xB8`), and macOS `NET_SERVICE_TYPE_RV`.
- **Zero-Rosetta Apple Silicon, Native Windows & Linux Wine Audio**: Loads Brawlhalla's Windows `SoundEngineExtension.dll` directly in-process on Windows via `Adobe AIR.dll` FRE shim, bridges the `x86_64`-only macOS `SoundEngineExtension.framework` (`native/macos/audio_helper_macos.c`) on Apple Silicon, and bridges the Linux Steam depot's `SoundEngineExtension.dll` (`native/linux/audio_helper_linux_wine.c` via headless Winelib Wine64 over loopback TCP -> PipeWire/PulseAudio) with isolated per-OS backends.
- **Non-Destructive Runtime Mod Loader (`docs/MODS.md`, `ModManager.hx`, `SwfSymbols.hx`, `SwfTimeline.hx`)**: Loads enabled mods from `DOPAMINE_MODS_DIR` (`build/mods-active/`) without touching Steam files — supporting loose asset/SWZ overrides, symbol-level SWF overlaying, BrawlhallaModLoader `.bmod` containers (`FWS`/`CWS` tag 77 metadata + tag 87 `DefineBinaryData` and ZIP `.bmod`), and per-bank Wwise `.bnk`/`.wem` proxying with deterministic ordering and conflict logging.
- **DopamineBH Studio (`launcher/`)**: Per-OS native Rust + `eframe`/`egui` desktop launchers (`launcher/linux/`, `launcher/macos/`, `launcher/windows/` sharing `launcher/core/`) with tailored per-OS aesthetics, OS-exclusive settings (Linux Wayland/X11 SDL driver, Feral GameMode, Wine/Proton overrides; macOS Apple Metal HUD & P-Core QoS; Windows Direct3D 11 & GC worker priority), Steam install discovery, one-click native build with live step progress, non-destructive symlink/junction mod manager (folders and `.bmod` files with metadata summaries), area-chart telemetry, self-updates (`launcher/updater/`), and diagnostics.
- **Official Steam Online Login (`docs/STEAM_ONLINE.md`)**: Reproduces the official `EncryptedAppTicket` from the installed game's SHA-256 attestation (7-file `e m` on macOS; 9-file `e W` + MAC on Linux and Windows), keeps the manifest in sync automatically during `build`, and verifies the Steam library exports (`libsteam_api.dylib`, `steamclient.so`, `steam_api64.dll`) before compiling — `python3 dopamine.py online --ticket` proves the ticket path on any machine.
- **Game Review & Headless Replay Analysis (`GameReview*.hx`, `ReplaySimMain.hx`)**: Records live match events by `mEntID`, resolves `PowerType` names dynamically, detects key moments (`GameReviewMoments`), renders an interactive timeline in `GameReviewPanel`, and exposes `python3 dopamine.py replay-sim <replay> <out>` to run saved `.replay` files headlessly through `GameReviewRecorder`.

## Repository Layout

```text
DopamineBH/
  dopamine.py            # Unified OS-agnostic CLI (doctor, setup, build, run, bench, replay-sim, test, launcher, installer, updater, clean)
  docs/                  # Setup, architecture, mods, benchmarks, and Steam Online documentation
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
    installer_flatpak.py # Linux Flatpak bundle staging, hygiene checks, and flatpak-builder wrapper
    paths.py             # Cross-platform install inspection & Flatpak read-only/writable path split
    symbol_bridge.py     # Structural ABC symbol/alias/recovered-edit bridge
    toolchain.py         # Portable Haxe/HashLink/Heaps/JRE/FFDec bootstrapper
    tests/               # Modular unit & Haxe --interp suites (test_*.py + fixtures/*.hx)
  packaging/
    flatpak/             # Linux Flatpak manifest, .desktop, AppStream metainfo, icon, and wrappers
  engine/                # MIT-licensed Heaps 2.1.0 Flash layer, runtime services, optimization overlays, name-only symbol maps
  launcher/              # Dedicated per-OS Rust Studio workspace
    core/                # Shared theme, widgets, config I/O, task runner, updater client, and PlatformLauncher trait
    linux/               # Linux launcher (dopamine-studio-linux): Wayland/X11, GameMode, Wine64 Wwise settings
    macos/               # macOS launcher (dopamine-studio-macos): Apple Metal HUD, P-Core QoS, Rosetta Wwise settings
    windows/             # Windows launcher (dopamine-studio-windows): Direct3D 11, Win32 1ms timer, GC priority
    updater/             # Standalone GitHub Release updater (DopamineBH-Updater-*)
    installer-linux/     # Self-contained Linux GUI/CLI Setup binary (DopamineBH-Setup-linux-x86_64)
    installer-macos/     # Self-contained macOS GUI/CLI Setup .dmg (DopamineBH-Setup-macos-arm64.dmg)
    installer-windows/   # Self-contained Windows GUI/CLI Setup .exe (DopamineBH-Setup-x64.exe)
  THIRD_PARTY_LICENSES.md
```

## Cross-Platform Isolation Rules

To prevent changes on one OS from breaking another:
- Put **all OS-specific C code** strictly in `native/macos/`, `native/linux/`, or `native/windows/`. Keep `native/common/` free of OS-specific branches and shared contracts (`dopamine_ane.h`, `dopamine_perf.h`, `dopamine_ipc.h`) stable.
- Put **all OS-specific compiler/linker flags, helper builds, Steam paths, and launch env vars** strictly in `pipeline/platforms/{macos,linux,windows}.py`.
- Put **all OS-specific Rust launcher UI, paths, defaults, and exclusive settings** strictly in `launcher/{macos,linux,windows}/src/main.rs` (keeping `launcher/core/` OS-agnostic).
- Always run `python3 dopamine.py test` after edits; `TestPlatformIsolation` verifies source presence and backend invariants for all three OSes on every host.

## Copyright / Hygiene Policy

This repository contains zero decompiled Ubisoft/Blue Mammoth Games source code, game assets, `.swf`, `.swz`, `.bnk`, `.hl`, or compiled binaries. All conversion runs strictly locally on your machine from your own legal Steam installation of Brawlhalla into gitignored `build/`.

## Disclaimer & Risk Notice

- **Official Server / Anti-Cheat Policy**: DopamineBH replaces the Adobe AIR runtime with a locally built native client. Using any modified or unofficial client on official Ubisoft/Blue Mammoth Games matchmaking servers may violate the Brawlhalla Code of Conduct / Terms of Service and carries account ban risk. Offline training, local benchmarks, and custom/private servers are isolated with `--offline`.
- **Credits & Licenses**: Licensed under the MIT License ([LICENSE](../LICENSE)). See [THIRD_PARTY_LICENSES.md](../THIRD_PARTY_LICENSES.md) for full attributions to Saorax (`bifrost`, `bh-client`, `bifrost-app`), HashLink, Heaps, OpenFL/Lime, and `stb_image_write.h`.
