# Benchmark Protocol

This document defines the reproducible measurement protocol used to compare **DopamineBH** against the **Official Brawlhalla client** across startup/load times, FPS & frame pacing, memory/CPU usage, input latency, and packet-loss behavior.

---

## 1. Fairness & Control Rules

Every published run must enforce identical conditions across both clients on the same machine during the same session:

- **Display & Sync**: Native monitor resolution and refresh rate, **V-Sync OFF**, target cap **240 FPS** (for DopamineBH and Official Competitive Flags; Official Stock is additionally measured at its default 60 FPS cap).
- **Mods & Overlays**: `DOPAMINE_MODS_DIR` unset (`--with-mods` disabled) and DopamineBH `perfOverlay=off` (`DOPAMINE_OVERLAY=off`) so frame times reflect vanilla game assets without debug UI overhead.
- **External Measurement**: Frame times and resource usage are measured externally from the OS/driver layer (`MangoHud` on Linux, `PresentMon` via `PresentMonAPI2Loader.dll` / `PresentMonSharedService` on Windows, `MetalHUD` / `Instruments` on macOS) and OS process-tree samplers (`/proc` on Linux; `psutil` / Win32 Toolhelp32 on Windows) so both clients are evaluated on equal footing. Internal `DopaminePerf` / `InputTiming` metrics are recorded alongside as diagnostic cross-checks.
- **Repetitions**: **3 runs x 30 seconds** steady-state capture per scene (`menu` and `replay`), discarding the startup and warmup window (`>= 2s` on DopamineBH, `>= 5s` on Official Proton / Official Windows).
- **Asset Hygiene**: `.replay` files, intermediate `.mkv` screen captures, and raw `.csv` frame-time/trial logs stay out of Git (`.gitignore` excludes `*.replay`, `build/`, and `benchmarks/results/**/*.csv`). Only compact `.json` summaries are committed under `benchmarks/results/<machine>/`; raw `.csv` captures are archived as `dopamine-benchmarks-raw-csv.tar.gz` in the [`benchmarks-raw` GitHub Release](https://github.com/Dopamine-Apostols/Dopamine/releases/tag/benchmarks-raw).

Every run JSON records the exact environment metadata (`os`, `kernel`, `cpu_model`, `gpu`, `compositor`, `monitor.width/height/refresh_hz`, `game_version`, `fps_cap`, `vsync`, `launch_flags`).

---

## 2. Client Configurations

| Client Profile | Runtime | Launch Flags / Config |
| --- | --- | --- |
| **DopamineBH Native** | Compiled `HL/C` + Heaps 2.1.0 (`Metal` on macOS, `OpenGL` on Linux, `Direct3D 11 hldx` on Windows) | `fpsCap=240`, `vsync=false`, `precisionPacer=true`, `directPresent=true`, `pcoreQos=true`, `gcDeferInMatch=true`, `fastNet=true`, mods disabled |
| **Official (Stock)** | Native Windows `Brawlhalla.exe` (or Steam Proton on Linux) | Default Steam launch options (60 FPS cap) |
| **Official (Flags)** | Native Windows `Brawlhalla.exe` (or Steam Proton on Linux) | `-setfps 240 -triplebuffer -noeac` (note: game source parses single-`p` `-triplebuffer`) |

---

## 3. Scenes & Measurement Methods

### A. Micro-Benchmark (C Frame Pacer & UDP Ringbuffer)

Verifies the OS-independent C runtime primitives (`dopamine_sleep_until_ns`, `dopamine_udp_open`/`pop`) without requiring a GPU or Steam install:

- **120 Hz & 240 Hz Frame Pacer**: `120` intervals at `8,333,333 ns` and `240` intervals at `4,166,667 ns`; records absolute wakeup error (`p50`, `p95`, `p99`, `max` in microseconds).
- **UDP Ringbuffer**: `128` timestamped 64-byte packets spaced `2 ms` apart over `127.0.0.1`; measures enqueue-to-pop and send-to-pop latency (`p50`, `p95`, `max` us), dropped count, and inter-arrival jitter.

```bash
python3 dopamine.py bench --micro --check --json build/bench/micro.json
```

### B. Startup, Main Menu Idle & 1v1 Replay FPS / Frame Pacing

- **Scene `menu`**: Cold launch to `ScreenMainMenu`, wait warmup, then capture 30 seconds of idle Main Menu rendering.
  - DopamineBH uses `BenchDriver` (`DOPAMINE_BENCH_MARKERS` + `DOPAMINE_BENCH_CSV`) to time `startup_to_main_menu_ms` (`DopaminePerf.startedAt` -> `ScreenMainMenu.isActive`), reset the buffer after warmup, and flush exact steady-state frames.
  - External `MangoHud` captures swapchain frametimes (`avg_fps = 1000 / mean(frametime)`, `1% low = 1000 / mean(slowest ceil(0.01*N))`, `0.1% low`, `p50`/`p95`/`p99`/`max`, hitches `> 25 ms`).
  - `ProcessTreeSampler` polls `/proc` at 2 Hz across the entire process tree (e.g., `DopamineBH` + Wine audio helper, or `Proton` + `Brawlhalla.exe` + `wineserver`) to report average/peak RSS (MiB) and normalized CPU %.
- **Scene `replay`**: Same local current-patch 1v1 `.replay` file played for 30 seconds steady-state (after match load + warmup).
  - DopamineBH loads the `.replay` automatically via `BenchDriver` (`core.ReplaySelected`) and records `match_load_ms` (`ReplaySelected` call -> live match controls active).
  - Official client runs the exact same `.replay` file from the in-game Replays menu with MangoHud `autostart_log` / `log_duration` (use `--start-run-index N` when resuming single-run manual/automated iterations).

Single-command DopamineBH execution:

```bash
# Linux (MangoHud)
python3 dopamine.py bench --replay /path/to/match.replay --runs 3 --duration 30 --fps 240 --mangohud

# Windows (PresentMonAPI2)
python dopamine.py bench --replay C:\path\to\match.replay --runs 3 --duration 30 --fps 240 --presentmon
```

### C. Keyboard & Controller Input Latency

Measures relative OS-to-framebuffer latency across **40 randomized-phase trials** (`2.0 s +/- 0.3 s` uniform jitter — `1.7-2.3 s` spacing clears a full jump + landing animation before each baseline window without aliasing against the 60 Hz simulation tick or monitor refresh):

1. Open **Training Mode** on **Small Brawlhalla Haven** (1v1, default Bödvar, bot idle/stationary).
2. Capture backend:
   - **Linux**: `benchmarks/bench_suite.py input-latency` starts `gpu-screen-recorder` at native monitor Hz (`-fm vfr -q ultra -write-first-frame-ts yes`), aligns `ffprobe` PTS against the monotonic `.ts` anchor, and diffs decoded frames.
   - **Windows** (must run on the interactive `WinSta0\Default` desktop so `SendInput` and screen capture target the visible game window): `benchmarks/bench_suite.py input-latency` captures via `mss` BitBlt with monotonic `QueryPerformanceCounter` (`time.perf_counter_ns()`) timestamps. Passing `--roi auto_probe` fires 1 uncounted calibration press across a `32x8` stage band (excluding HUD and hovering Valkyries) to lock a tight `160x140` ROI onto P1 regardless of left/right spawn or camera zoom.
3. Wait `3.0 s` for focus/enumeration (or `1.0 s` when injecting onto a pre-launched controller via `--evdev-path` / `--vpad-port`), then either:
   - **Keyboard**:
     - **Linux**: injects `KEY_SPACE` (Jump) via `evdev.UInput` advertising the full AT keycap range (`1..119` so `udev` sets `ID_INPUT_KEYBOARD=1` and Wayland/Hyprland attaches it) and logs exact `CLOCK_MONOTONIC` press timestamps (`t_press_us`).
     - **Windows**: injects via Win32 `SendInput` (e.g. `KEY_SPACE` or `KEY_J`) and logs exact `QueryPerformanceCounter` timestamps.
   - **Controller (`uinput` / `ViGEmBus` virtual Xbox 360 or wired USB)**:
     - **Linux**: injects `BTN_SOUTH` onto an emulated Xbox 360 `evdev.UInput` device (`vendor=0x045e, product=0x028e`) — or pre-launched gamepad via `--device-type gamepad --evdev-path /dev/input/eventX` — or captures passive hardware timestamps via `--device-type evdev --evdev-path /dev/input/eventX`.
     - **Windows**: injects `BTN_SOUTH` or `BTN_WEST` onto a pre-launched `ViGEmBus` (`vgamepad`) virtual Xbox 360 gamepad via `--device-type gamepad --vpad-port PORT` (created before game launch so XInput binds cleanly), or captures passive physical XInput slot-0 hardware presses via `--device-type xinput`.
4. Compute per-frame RGB/grayscale `mean(|frame[t] - frame[t-1]|)` over the active legend region (explicit `--roi WxH+X+Y`, Windows `--roi auto_probe`, or automatic `16x9` `auto_grid` excluding HUD bars).
5. For each press `t_press`, compute the pre-press baseline noise floor over `[t_press - 150 ms, t_press]` (`max(3.0, base_max * 1.35, base_mean + 6 * base_std)`) and find the first frame in `[t_press + 1 ms, t_press + 250 ms]` exceeding threshold (confirmed by amplitude `>= 1.5 * threshold` or sustained on `k + 1`).
6. On DopamineBH, cross-check against `InputTiming` (`boot.txt`: `key_to_present` and `pad_to_read` / `pad_to_present`).

**Scope limitation**: Software injection + OS framebuffer capture omits physical USB HID switch/polling latency (~1-8 ms) and monitor pixel scanout/response time (~2-8 ms). Both clients share the same pipeline on the same display, making the **delta** exact. For absolute wall-to-photon numbers, substitute hardware capture (`--device-type evdev` on Linux or `--device-type xinput` on Windows) with a high-speed camera or LDAT/photodiode.

```bash
# Linux
python3 benchmarks/bench_suite.py input-latency \
  --client dopaminebh --device-type keyboard --key KEY_SPACE --trials 40 --interval 2.0 --jitter 0.3
python3 benchmarks/bench_suite.py input-latency \
  --client dopaminebh --device-type gamepad --evdev-path /dev/input/eventX --button BTN_SOUTH --trials 40 --interval 2.0 --jitter 0.3

# Windows (interactive WinSta0\Default terminal)
python benchmarks/bench_suite.py input-latency --client dopaminebh --device-type keyboard --key KEY_J --roi auto_probe --trials 40
python benchmarks/bench_suite.py input-latency --client dopaminebh --device-type gamepad --button BTN_WEST --vpad-port PORT --roi auto_probe --trials 40
```

### D. Network & Packet Loss (`tc netem` / Userspace UDP Proxy)

Avoids connecting an unofficial client to Ubisoft/BMG matchmaking servers (Terms of Service / ban risk noted in [README.md](../README.md)) while testing the real game rollback netcode and native UDP ringbuffer under controlled impairment:

1. Run DopamineBH's local 2-instance P2P training loopback (`DOPAMINE_TRAIN_UDP`, `DOPAMINE_TRAIN_AUTO=1`, offline, mods off) plus `test_native --bench-json`.
2. Apply network impairment via either `--netem-mode tc` (`tc qdisc ... netem` on `lo` + `tcpdump`, Linux with `sudo`) or `--netem-mode proxy` (unprivileged cross-platform userspace UDP relay `_UdpImpairmentProxy` injecting Gaussian delay/jitter and correlated loss; automatic default on Windows and unprivileged Linux):
   - `baseline`: no impairment
   - `wan_30ms`: `delay 30ms 3ms distribution normal`
   - `loss_2pct`: `delay 30ms 3ms loss 2%`
   - `loss_5pct`: `delay 30ms 5ms loss 5% 25%`
3. Record packet count and inter-packet jitter (from `tcpdump` in `tc` mode or `_UdpImpairmentProxy` counters on `SIO_UDP_CONNRESET`-safe UDP sockets).
4. Collect `P2PSession` metrics (`ping_ms`, `input_delay_frames`, `rollbacks`, `deepest_rollback`, `waits`, `desyncs`), `DopaminePerf` FPS / 1% low FPS, and native UDP ringbuffer stats.

```bash
python3 benchmarks/bench_suite.py net-loopback --duration 20 --out-dir benchmarks/results/linux-rx6800xt
python benchmarks/bench_suite.py net-loopback --duration 20 --out-dir benchmarks/results/windows-<gpu-slug>
```

*(Manual official-server alternative, optional and out-of-band due to ToS risk: join an empty Custom 1v1 Room on both clients on dedicated test accounts against the same server region while running `tc netem` on the active NIC + `tcpdump` on the game UDP port and visually logging rubber-band/rollback occurrences.)*

---

## 4. Cross-OS Tool Matrix

| Metric | Linux (Implemented) | Windows (Implemented) | macOS (Implemented) |
| --- | --- | --- | --- |
| Frame Time / FPS | `MangoHud` (`log_interval=0`) | `PresentMonAPI2Loader.dll` / `PresentMonSharedService` (`MsBetweenPresents`) | `xcrun xctrace` (`Metal System Trace` / `display-surface-queue`) + `BenchDriver` |
| Input Latency | `evdev` (`UInput`) + `gpu-screen-recorder` KMS | `SendInput` / `ViGEmBus` (`vgamepad`) + `mss` BitBlt (`QueryPerformanceCounter`, `--roi auto_probe`) | `CGEventPost` / `IOHIDManager` + `ScreenCaptureKit` (`sc_capture.m`, `CLOCK_UPTIME_RAW`) |
| Network Impairment | `tc qdisc ... netem` + `tcpdump` / `_UdpImpairmentProxy` | `_UdpImpairmentProxy` (userspace UDP relay) | `_UdpImpairmentProxy` (userspace UDP relay; `dnctl`/`pfctl` requires `sudo`) |
| Process RSS / CPU | `/proc/<pid>` tree sampler | `psutil` / Win32 Toolhelp32 process tree sampler | `libproc` (`proc_listpids`, `proc_pid_rusage`) tree sampler |

*(macOS note: `CGEventPost` requires **Accessibility** permission and `ScreenCaptureKit` requires **Screen Recording** permission for the terminal/host app.)*

---

## 5. Results Format

Each run writes a compact `<out_dir>/<run_id>.json` summary (`schema_version: 1`) paired with raw `.csv` samples (`frametime_ms` or per-trial `latency_ms`). Only `.json` summaries are committed under `benchmarks/results/<machine>/`; raw `.csv` captures are gitignored locally and archived as `dopamine-benchmarks-raw-csv.tar.gz` in the [`benchmarks-raw` GitHub Release](https://github.com/Dopamine-Apostols/Dopamine/releases/tag/benchmarks-raw).

Summaries are aggregated directly from the tracked `.json` files with:

```bash
python3 benchmarks/bench_suite.py summarize --dir benchmarks/results/linux-rx6800xt
python benchmarks/bench_suite.py summarize --dir benchmarks/results/windows-<gpu-slug>
```
