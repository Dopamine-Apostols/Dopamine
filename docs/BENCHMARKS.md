# Measured Performance

End-to-end native compilation, C/Python/Rust test suites, live hardware-GPU execution, Wwise audio, and real Steam Online login have been verified on **Windows (`x86_64`)**, **Linux (`x86_64`)**, and **Apple Silicon macOS (`arm64`)**.

Compact per-run `.json` summaries are tracked in Git under `benchmarks/results/`; raw per-frame and per-trial `.csv` captures are gitignored and archived as `dopamine-benchmarks-raw-csv.tar.gz` in the [`benchmarks-raw` GitHub Release](https://github.com/Dopamine-Apostols/Dopamine/releases/tag/benchmarks-raw).

## Linux `x86_64` Side-by-Side Comparison (DopamineBH vs Official Client)

Measured on **CachyOS (`Linux 7.3.5-2-cachyos`)**, **AMD Ryzen 7 5700X**, **AMD Radeon RX 6800 XT**, **Hyprland (`wayland`)**, **AOC Q27G42XE (`2560x1440 @ 180 Hz`)**, **V-Sync OFF**, mods disabled, `perfOverlay=off`, target cap **240 FPS** (Official Stock uses its default 60 FPS cap). See [BENCHMARK_PROTOCOL.md](BENCHMARK_PROTOCOL.md), JSON summaries in [benchmarks/results/linux-rx6800xt/](../benchmarks/results/linux-rx6800xt/), and raw CSV captures in the [`benchmarks-raw` GitHub Release](https://github.com/Dopamine-Apostols/Dopamine/releases/tag/benchmarks-raw).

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
- **Platform scope**: **Linux**, **Windows**, and **macOS** side-by-side comparisons against Official are published above and below (the bottom tables record earlier DopamineBH-only native baselines across all three OSes).

## Windows `x86_64` Side-by-Side Comparison (DopamineBH vs Official Client)

Measured on **Windows 11 Pro 25H2 (Build 26200)** inside a **VMware VM** on **AMD Ryzen 7 5700X** (**3 vCPUs**, **6.5 GB RAM**), **VMware SVGA 3D**, **DWM**, **`\\.\DISPLAY1` (`2224x1273 @ 60 Hz`, `scale=1.0`)**, **V-Sync OFF**, mods disabled, `perfOverlay=off`, target cap **240 FPS** (Official Stock uses its default 60 FPS cap). See [BENCHMARK_PROTOCOL.md](BENCHMARK_PROTOCOL.md), JSON summaries in [benchmarks/results/windows-vmware-svga3d/](../benchmarks/results/windows-vmware-svga3d/), and raw CSV captures in the [`benchmarks-raw` GitHub Release](https://github.com/Dopamine-Apostols/Dopamine/releases/tag/benchmarks-raw).

### Main Menu Idle (`3 x 30 s`)

| Client | Runs | Avg FPS | 1% Low FPS | 0.1% Low FPS | Avg / p95 / p99 Frame Time (ms) | Startup (ms) | Match Load (ms) | Process RSS (MiB) | CPU (%) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **DopamineBH Native (dx11)** | 3 | 238.9 | 73.0 | 46.3 | 4.19 / 6.87 / 11.87 | 24013 | -- | 988.9 | 19.8 |
| **Official Windows (`-setfps 240 -triplebuffer -noeac`)** | 3 | 184.8 | 18.3 | 10.1 | 5.41 / 15.62 / 36.82 | -- | -- | 1707.8 | 28.5 |
| **Official Windows (Stock)** | 3 | 57.4 | 18.1 | 11.1 | 17.44 / 29.38 / 43.21 | -- | -- | 1763.7 | 26.4 |

### 1v1 Replay Playback (`[11.01] SmallFortressof (1)`, `3 x 30 s`)

| Client | Runs | Avg FPS | 1% Low FPS | 0.1% Low FPS | Avg / p95 / p99 Frame Time (ms) | Startup (ms) | Match Load (ms) | Process RSS (MiB) | CPU (%) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **DopamineBH Native (dx11)** | 3 | 233.5 | 56.3 | 30.1 | 4.29 / 9.15 / 13.91 | 25628 | 543 | 1071.0 | 20.7 |
| **Official Windows (`-setfps 240 -triplebuffer -noeac`)** | 3 | 226.2 | 55.8 | 40.1 | 4.42 / 11.10 / 15.47 | -- | -- | 2340.2 | 33.7 |
| **Official Windows (Stock)** | 3 | 58.8 | 23.3 | 18.6 | 17.01 / 29.25 / 37.19 | -- | -- | 2333.1 | 23.9 |

### End-to-End Input Latency (`40` Trials per Run, `\\.\DISPLAY1 @ 60 Hz`)

| Input Type | Client | Trials (Valid/Total) | Median (ms) | Mean (ms) | p95 (ms) | Max (ms) | Stddev (ms) | Internal `InputTiming` p50/p95 (ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Keyboard (`SendInput`) | **DopamineBH Native (dx11)** | 39/40 | 23.14 | 22.68 | 31.49 | 33.43 | 5.10 | 3.9 / 4.9 |
| Keyboard (`SendInput`) | **Official Windows (`-setfps 240 -triplebuffer -noeac`)** | 40/40 | 41.31 | 44.51 | 53.97 | 136.41 | 15.80 | -- |
| Keyboard (`SendInput`) | **Official Windows (Stock)** | 39/40 | 25.12 | 27.06 | 44.12 | 47.50 | 8.52 | -- |
| Controller (`ViGEmBus` virtual Xbox 360) | **DopamineBH Native (dx11)** | 40/40 | 21.27 | 23.73 | 35.96 | 108.16 | 14.96 | 0.9 / 1.4 |
| Controller (`ViGEmBus` virtual Xbox 360) | **Official Windows (`-setfps 240 -triplebuffer -noeac`)** | 40/40 | 40.71 | 45.40 | 58.49 | 122.12 | 17.63 | -- |
| Controller (`ViGEmBus` virtual Xbox 360) | **Official Windows (Stock)** | 40/40 | 29.69 | 35.78 | 103.85 | 114.83 | 23.96 | -- |

### P2P Rollback Network Under Injected Impairment

| Profile | Backend | Netem Rule | Host/Guest Ping (ms) | Delay (f) | Guest Rollbacks / Deepest / Waits | Desyncs | Avg FPS | 1% Low FPS | Captured Pkts (Loss %) | Jitter (ms) |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `baseline` | proxy | `none` | 29 / 37 | 1 / 2 | 2 / 6 / 124 | 0 | 114.5 | 9.8 | 3250 (0.00%) | 10.01 |
| `wan_30ms` | proxy | `delay 30ms 3ms distribution normal` | 88 / 78 | 1 / 2 | 2 / 7 / 120 | 0 | 118.5 | 11.3 | 3091 (0.00%) | 10.08 |
| `loss_2pct` | proxy | `delay 30ms 3ms loss 2%` | 81 / 80 | 2 / 1 | 0 / 0 / 225 | 0 | 146.4 | 20.8 | 3504 (1.94%) | 9.73 |
| `loss_5pct` | proxy | `delay 30ms 5ms loss 5% 25%` | 76 / 88 | 2 / 1 | 2 / 5 / 240 | 0 | 138.3 | 19.1 | 3472 (4.75%) | 9.71 |

### Native C Frame Pacer & UDP Ringbuffer Micro-Benchmarks (`micro_windows.json`)

| Metric | Measured Result |
| --- | --- |
| 120 Hz Frame Pacer (`120` samples) | `p50 = 0.320 us`, `p95 = 57.174 us`, `p99 = 396.987 us`, `max = 1098.709 us` |
| 240 Hz Frame Pacer (`240` samples) | `p50 = 0.124 us`, `p95 = 12.398 us`, `p99 = 266.193 us`, `max = 1035.104 us` |
| UDP Ringbuffer (`128` pkts, `0` dropped) | `enqueue_to_pop p50/p95 = 0.30 / 8.50 us`, `send_to_pop p50/p95 = 58.80 / 546.90 us`, `jitter = 14.668 ms` |

### Protocol & Methodology Caveats

- **Virtual machine hardware**: Measured inside a Windows 11 Pro 25H2 VMware VM allocated 3 vCPUs, 6.5 GB RAM, and a virtualized `VMware SVGA 3D` display adapter (`2224x1273 @ 60 Hz`). Single-process menu/replay runs hit ~234–239 FPS on DopamineBH, whereas running two simultaneous Direct3D 11 processes during local P2P loopback saturated the 3 vCPUs (`~115–146 FPS` vs `240.0 FPS` on 16-thread Linux bare metal).
- **External frame pacing (`PresentMonAPI2`)**: Captured out-of-process via unprivileged `PresentMonAPI2Loader.dll` connected to `PresentMonSharedService` (`MsBetweenPresents`) rather than Elevated PresentMon CLI; verified exact frame-for-frame agreement with `DopaminePerf`.
- **Replay scene**: Uses a local current-patch 1v1 replay (`[11.01] SmallFortressof (1).replay`); `.replay` assets remain local and uncommitted.
- **Input latency capture (`mss` BitBlt + `--roi auto_probe`)**: Captures a tight `160x140` ROI locked automatically onto P1 Bödvar via a single calibration press (`--roi auto_probe`, avoiding random left/right Training Mode spawns, HUD bars, and Valkyrie sidekicks) using `mss` BitBlt at `~62.3 Hz` (`~16 ms` frame quantization) with `QueryPerformanceCounter` (`time.perf_counter_ns()`) timestamps. Keyboard runs inject `KEY_J` via Win32 `SendInput` and controller runs inject `BTN_WEST` (`X`) onto a pre-launched `ViGEmBus` (`vgamepad`) virtual Xbox 360 controller — both triggering the identical unarmed Neutral Light Attack (because the host's Official `bhKeybinds.sol` maps `Space` to Dodge). Note that Official's `-triplebuffer` competitive flag adds ~1 display refresh (`41.3 / 40.7 ms` vs Stock `25.1 / 29.7 ms`) on a 60 Hz display while DopamineBH delivers the lowest median latency (`23.1 / 21.3 ms`) without triple-buffer queueing.
- **P2P network test**: Runs DopamineBH's local two-process training loopback through `_UdpImpairmentProxy` (preserving `CONTROL=0` handshake packets while impairing `INPUT`/`PING` packets); Official servers are not probed due to ToS/ban risk.
- **Official startup / load timing**: Reported as `--` because the closed-source Official client emits no internal boot/match-load telemetry markers.

---

## Apple Silicon macOS (`arm64`) Side-by-Side Comparison (DopamineBH vs Official Client)

Measured on **macOS 27.0.1 (`26A434`, Darwin 27.0.0)**, **Apple M1 Max (`arm64`, 10 cores)**, **Quartz (`aqua`)**, **Built-in Liquid Retina XDR Display (`CGDisplay-1`, `3456x2234 @ 120.0 Hz`, `scale=2.0`)**, **V-Sync OFF**, mods disabled, `perfOverlay=off`, target cap **240 FPS** (Official Stock uses its default 60 FPS cap). Note that the Steam macOS Official binary (`Brawlhalla.app/Contents/MacOS/Brawlhalla`) ships as **single-arch `x86_64`** and executes under **Rosetta 2** translation, whereas DopamineBH runs **natively on `arm64` (`Metal`)**. See [BENCHMARK_PROTOCOL.md](BENCHMARK_PROTOCOL.md), JSON summaries in [benchmarks/results/macos-m1max/](../benchmarks/results/macos-m1max/), and raw CSV captures in the [`benchmarks-raw` GitHub Release](https://github.com/Dopamine-Apostols/Dopamine/releases/tag/benchmarks-raw).

### Main Menu Idle (`3 x 30 s`)

| Client | Runs | Avg FPS | 1% Low FPS | 0.1% Low FPS | Avg / p95 / p99 Frame Time (ms) | Startup (ms) | Match Load (ms) | Process RSS (MiB) | CPU (%) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **DopamineBH Native (metal)** | 3 | 231.4 | 60.7 | 46.9 | 4.32 / 7.70 / 13.68 | 35739 | -- | 781.6 | 5.6 |
| **Official macOS (`-setfps 240 -triplebuffer -noeac`, Rosetta 2)** | 3 | 112.1 | 52.4 | 36.1 | 8.92 / 15.24 / 17.04 | -- | -- | 1657.1 | 5.0 |
| **Official macOS (Stock, Rosetta 2)** | 3 | 110.4 | 51.5 | 36.2 | 9.06 / 16.72 / 17.11 | -- | -- | 1744.1 | 5.1 |

### 1v1 Replay Playback (`[11.02] MammothFortress (1)`, `3 x 30 s`)

| Client | Runs | Avg FPS | 1% Low FPS | 0.1% Low FPS | Avg / p95 / p99 Frame Time (ms) | Startup (ms) | Match Load (ms) | Process RSS (MiB) | CPU (%) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **DopamineBH Native (metal)** | 3 | 221.2 | 75.2 | 38.7 | 4.59 / 7.03 / 9.56 | 37039 | 422 | 827.1 | 5.8 |
| **Official macOS (`-setfps 240 -triplebuffer -noeac`, Rosetta 2)** | 3 | 119.2 | 41.2 | 22.4 | 8.40 / 13.77 / 16.94 | -- | -- | 1460.2 | 11.6 |
| **Official macOS (Stock, Rosetta 2)** | 3 | 115.8 | 46.8 | 28.9 | 8.64 / 16.55 / 16.95 | -- | -- | 1693.2 | 11.5 |

### End-to-End Input Latency (`40` Trials per Run, `CGDisplay-1 @ 120 Hz`)

| Input Type | Client | Trials (Valid/Total) | Median (ms) | Mean (ms) | p95 (ms) | Max (ms) | Stddev (ms) | Internal `InputTiming` p50/p95 (ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Keyboard (`CGEvent`) | **DopamineBH Native (metal)** | 38/40 | 29.06 | 29.12 | 44.23 | 73.71 | 10.23 | 1.4 / 3.9 |
| Keyboard (`CGEvent`) | **Official macOS (`-setfps 240 -triplebuffer -noeac`, Rosetta 2)** | 39/40 | 44.36 | 49.21 | 110.50 | 183.27 | 24.93 | -- |
| Keyboard (`CGEvent`) | **Official macOS (Stock, Rosetta 2)** | 38/40 | 46.68 | 55.27 | 132.53 | 232.71 | 33.93 | -- |

### P2P Rollback Network Under Injected Impairment (`11.01.17529` baseline)

| Profile | Backend | Netem Rule | Host/Guest Ping (ms) | Delay (f) | Guest Rollbacks / Deepest / Waits | Desyncs | Avg FPS | 1% Low FPS | Captured Pkts (Loss %) | Jitter (ms) |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `baseline` | proxy | `none` | 32 / 6 | 2 / 0 | 0 / 0 / 47 | 0 | 123.7 | 42.3 | 5315 (0.00%) | 5.24 |
| `wan_30ms` | proxy | `delay 30ms 3ms distribution normal` | 64 / 66 | 1 / 2 | 2 / 3 / 77 | 0 | 119.9 | 101.4 | 5471 (0.00%) | 4.45 |
| `loss_2pct` | proxy | `delay 30ms 3ms loss 2%` | 65 / 67 | 1 / 2 | 2 / 3 / 65 | 0 | 119.9 | 99.1 | 5443 (1.93%) | 5.48 |
| `loss_5pct` | proxy | `delay 30ms 5ms loss 5% 25%` | 64 / 66 | 1 / 2 | 2 / 2 / 80 | 0 | 119.9 | 101.7 | 5482 (4.65%) | 5.23 |

### Native C Frame Pacer & UDP Ringbuffer Micro-Benchmarks (`micro_macos.json`)

| Metric | Measured Result |
| --- | --- |
| 120 Hz Frame Pacer (`120` samples) | `p50 = 0.116 us`, `p95 = 0.774 us`, `p99 = 0.780 us`, `max = 0.860 us` |
| 240 Hz Frame Pacer (`240` samples) | `p50 = 0.097 us`, `p95 = 0.214 us`, `p99 = 0.290 us`, `max = 0.523 us` |
| UDP Ringbuffer (`128` pkts, `0` dropped) | `enqueue_to_pop p50/p95 = 0.25 / 0.46 us`, `send_to_pop p50/p95 = 90.25 / 138.67 us`, `jitter = 14.662 ms` |

### Protocol & Methodology Caveats

- **Architecture asymmetry (Rosetta 2)**: Official macOS Brawlhalla (`Brawlhalla.app/Contents/MacOS/Brawlhalla`) is a single-architecture `x86_64` Mach-O binary running under Rosetta 2, whereas DopamineBH is compiled natively for `arm64` (`Metal`). Official's cold boot to Main Menu took ~60–70 s under Rosetta 2 (`--autostart-s 70`), vs ~35.7 s on DopamineBH.
- **External frame pacing (`xctrace` `Metal System Trace`)**: Official macOS frame times are measured via `xcrun xctrace record --template "Metal System Trace"` (`display-surface-queue` WindowServer swap timestamps), while DopamineBH reports its exact internal `BenchDriver` swap times (`231.4` / `221.2 FPS`). Note that `display-surface-queue` reflects display-wide WindowServer swaps capped by the 120 Hz ProMotion panel (`~110–119 FPS` for both Stock and `-setfps 240 -triplebuffer`), so `-setfps 240` does not exceed 120 Hz on the macOS display queue.
- **Input latency (`ScreenCaptureKit` + `CGEventPost`)**: Captures `CGDisplay-1` via `ScreenCaptureKit` (`native/macos/sc_capture.m`) at `~95.8–107.4 Hz` using `CLOCK_UPTIME_RAW` (matching Python `time.monotonic_ns()` / `mach_absolute_time`), with `KEY_J` injected via `CGEventPost`. Both `DopamineBH` (`29.06 ms` median) and Official (`44.36 ms` Flags / `46.68 ms` Stock) share the exact same capture pipeline.
- **Controller input latency omitted on macOS**: macOS has no built-in unprivileged virtual gamepad driver (unlike Linux `uinput` or Windows `ViGEmBus`), and the attached wired USB Xbox Series X controller (`PDP Afterglow Wave Wired Controller White for Xbox Series X`, GIP protocol) is not exposed by macOS `IOHID` or `SDL2` (`SDL_NumJoysticks() == 0`) without a third-party DriverKit/kext.
- **P2P network loopback**: The `11.01.17529` baseline passed all 4 profiles (`5,315–5,482` packets, `0` desyncs). After Steam updated Brawlhalla mid-session to `11.02.96325`, `PeerTraining.bindEntities` hit an unbridged `var_7849` field shift (`Can't cast Class_126 to i32`), which is tracked separately from `#26`.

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
