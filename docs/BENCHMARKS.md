# Measured Performance

End-to-end native compilation, C/Python/Rust test suites, live hardware-GPU execution, Wwise audio, and real Steam Online login have been verified on **Windows (`x86_64`)**, **Linux (`x86_64`)**, and **Apple Silicon macOS (`arm64`)**.

## Linux `x86_64` Side-by-Side Comparison (DopamineBH vs Official Client)

Measured on **CachyOS (`Linux 7.3.5-2-cachyos`)**, **AMD Ryzen 7 5700X**, **AMD Radeon RX 6800 XT**, **Hyprland (`wayland`)**, **AOC Q27G42XE (`2560x1440 @ 180 Hz`)**, **V-Sync OFF**, mods disabled, `perfOverlay=off`, target cap **240 FPS** (Official Stock uses its default 60 FPS cap). See [BENCHMARK_PROTOCOL.md](BENCHMARK_PROTOCOL.md) and raw JSON/CSV artifacts in [benchmarks/results/linux-rx6800xt/](../benchmarks/results/linux-rx6800xt/).

### Main Menu Idle (`3 x 30 s`)

| Client | Runs | Avg FPS | 1% Low FPS | 0.1% Low FPS | Avg / p95 / p99 Frame Time (ms) | Startup (ms) | Match Load (ms) | Process RSS (MiB) | CPU (%) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **DopamineBH Native (opengl)** | 3 | 240.0 | 193.4 | 147.6 | 4.17 / 4.41 / 4.76 | 13777 | -- | 900.9 | 2.4 |
| **Official Proton (`-setfps 240 -triplebuffer -noeac`)** | 3 | 240.0 | 154.1 | 107.2 | 4.17 / 5.62 / 5.80 | -- | -- | 1960.8 | 5.8 |
| **Official Proton (Stock)** | 3 | 60.0 | 51.9 | 47.4 | 16.67 / 17.87 / 18.16 | -- | -- | 1951.9 | 5.0 |

### 1v1 Replay Playback (`[11.01] MishimaDojo (17)`, `3 x 30 s`)

| Client | Runs | Avg FPS | 1% Low FPS | 0.1% Low FPS | Avg / p95 / p99 Frame Time (ms) | Startup (ms) | Match Load (ms) | Process RSS (MiB) | CPU (%) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **DopamineBH Native (opengl)** | 3 | 239.9 | 154.6 | 93.3 | 4.17 / 4.57 / 5.48 | 13844 | 210 | 959.0 | 2.9 |
| **Official Proton (`-setfps 240 -triplebuffer -noeac`)** | 3 | 237.1 | 85.4 | 48.8 | 4.22 / 6.13 / 7.55 | -- | -- | 2111.5 | 6.5 |
| **Official Proton (Stock)** | 3 | 56.7 | 8.8 | 1.8 | 17.63 / 19.27 / 23.58 | -- | -- | 2085.3 | 4.9 |

### End-to-End Input Latency (`40` Trials per Run, `DP-1 @ 180 Hz`)

| Input Type | Client | Trials (Valid/Total) | Median (ms) | Mean (ms) | p95 (ms) | Max (ms) | Stddev (ms) | Internal `InputTiming` p50/p95 (ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Keyboard (`uinput`) | **DopamineBH Native (opengl)** | 40/40 | 29.97 | 30.85 | 38.65 | 44.85 | 5.64 | 4.1 / 4.4 |
| Keyboard (`uinput`) | **Official Proton (`-setfps 240 -triplebuffer -noeac`)** | 40/40 | 59.32 | 59.73 | 69.01 | 69.50 | 4.53 | -- |
| Keyboard (`uinput`) | **Official Proton (Stock)** | 40/40 | 65.59 | 65.48 | 73.36 | 76.58 | 5.07 | -- |
| Controller (`uinput` virtual Xbox 360) | **DopamineBH Native (opengl)** | 40/40 | 31.33 | 31.57 | 39.25 | 42.66 | 5.13 | -- |
| Controller (`uinput` virtual Xbox 360) | **Official Proton (`-setfps 240 -triplebuffer -noeac`)** | 40/40 | 28.76 | 28.89 | 35.88 | 39.28 | 4.67 | -- |
| Controller (`uinput` virtual Xbox 360) | **Official Proton (Stock)** | 40/40 | 36.52 | 36.30 | 44.23 | 44.74 | 4.82 | -- |

### P2P Rollback Network Under Injected Impairment

| Profile | Backend | Netem Rule | Host/Guest Ping (ms) | Delay (f) | Guest Rollbacks / Deepest / Waits | Desyncs | Avg FPS | 1% Low FPS | Captured Pkts (Loss %) | Jitter (ms) |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `baseline` | proxy | `none` | 4 / 4 | 0 / 1 | 2 / 1 / 84 | 0 | 240.0 | 221.9 | 3495 (0.00%) | 5.29 |
| `wan_30ms` | proxy | `delay 30ms 3ms distribution normal` | 64 / 64 | 1 / 1 | 2 / 2 / 114 | 0 | 240.0 | 221.7 | 3434 (0.00%) | 3.17 |
| `loss_2pct` | proxy | `delay 30ms 3ms loss 2%` | 62 / 61 | 1 / 2 | 2 / 2 / 82 | 0 | 240.0 | 220.2 | 3463 (1.88%) | 5.23 |
| `loss_5pct` | proxy | `delay 30ms 5ms loss 5% 25%` | 59 / 65 | 1 / 2 | 2 / 2 / 83 | 0 | 240.0 | 222.1 | 3446 (4.73%) | 5.47 |

### Native C Frame Pacer & UDP Ringbuffer Micro-Benchmarks (`micro_linux.json`)

| Metric | Measured Result |
| --- | --- |
| 120 Hz Frame Pacer (`120` samples) | `p50 = 0.081 us`, `p95 = 0.165 us`, `p99 = 0.209 us`, `max = 399.828 us` |
| 240 Hz Frame Pacer (`240` samples) | `p50 = 0.086 us`, `p95 = 0.145 us`, `p99 = 0.331 us`, `max = 369.656 us` |
| UDP Ringbuffer (`128` pkts, `0` dropped) | `enqueue_to_pop p50/p95 = 0.23 / 0.29 us`, `send_to_pop p50/p95 = 10.43 / 17.80 us`, `jitter = 14.663 ms` |

### Protocol & Methodology Caveats

- **Replay scene**: uses a local current-patch Crew Battle replay (`[11.01] MishimaDojo (17).replay`, 1v1 active fighters at a time, `07:42` duration); `.replay` assets remain local and uncommitted.
- **Controller latency**: uses a pre-launched `uinput` virtual Xbox 360 gamepad (`0x045e:0x028e`) injected identically across all clients via OS-to-KMS-frame capture, omitting ~1-4 ms physical switch debounce and USB polling (making client-to-client deltas exact).
- **Trial cadence**: input latency trials use `2.0 s +/- 0.3 s` (`1.7-2.3 s`) uniform jitter so a full Brawlhalla jump + landing + dust cloud clears before each `[t_press - 150 ms, t_press]` baseline window.
- **P2P network test**: runs DopamineBH's local two-process training loopback through an unprivileged userspace UDP proxy (`_UdpImpairmentProxy`) that keeps `CONTROL=0` handshake packets reliable while impairing `INPUT`/`PING` packets; Official servers are not probed due to ToS/ban risk.
- **Official startup / load timing**: reported as `--` because the closed-source Official client emits no internal boot/match-load telemetry markers.
- **Platform scope**: Windows and macOS side-by-side comparisons against Official are deferred to follow-up commits; the tables below record DopamineBH-only native baselines across all three OSes.

---

## Windows `x86_64` Native (Direct3D 11, MSYS2 CLANG64 LLVM — DopamineBH-only baseline)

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

## Linux `x86_64` Native (CachyOS / Arch, AMD Radeon RX 6800 XT, Mesa 26.3.1, Wayland — DopamineBH-only 120 Hz baseline)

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

## Apple M1 Max, macOS ARM64 Native (DopamineBH-only baseline)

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
