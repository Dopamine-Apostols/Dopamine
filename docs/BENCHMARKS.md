# Measured Performance

End-to-end native compilation, C/Python/Rust test suites, live 120 FPS hardware-GPU execution, Wwise audio, and real Steam Online login have been verified on **Windows (`x86_64`, Direct3D 11 `hldx` + in-process Wwise `SoundEngineExtension.dll` + `steam_api64.dll`)**, **Linux (`x86_64`, OpenGL 4.6 on Wayland + Winelib Wine64 Wwise + `steamclient.so`)**, and **Apple Silicon macOS (`arm64`, Metal/OpenGL 4.1 + out-of-process Wwise helper + `libsteam_api.dylib`)**.

## Windows `x86_64` Native (Direct3D 11, MSYS2 CLANG64 LLVM)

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

## Linux `x86_64` Native (CachyOS / Arch, AMD Radeon RX 6800 XT, Mesa 26.3.1, Wayland)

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

## Apple M1 Max, macOS ARM64 Native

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
